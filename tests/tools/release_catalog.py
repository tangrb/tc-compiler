#!/usr/bin/env python3
"""Load and validate the TC release catalog and its immutable git bindings."""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
import acceptance  # noqa: E402
import review_evidence_check  # noqa: E402

CASE_ID = "TC-RELEASE-CATALOG-0001"
CATALOG_PATH = ROOT / "docs" / "releases" / "trains.json"
SCHEMA_PATH = ROOT / "docs" / "gates" / "schemas" / "release-catalog.schema.json"
VERSION_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")
COMMIT_RE = re.compile(r"[0-9a-f]{40}\Z")
TRAIN_RE = re.compile(r"R[0-9]+\Z")
GATE_RE = re.compile(r"G[0-9]+[a-z]?\Z")
RELEASE_TAG_RE = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+\Z")
GATE_TAG_RE = re.compile(
    r"gate-v[0-9]+\.[0-9]+\.[0-9]+"
    r"(?:-g[a-z0-9]+)?(?:-(?:corrective-[1-9][0-9]*|r[1-9][0-9]*))?\Z")
PHASE_SPEC_RE = re.compile(
    r"docs/plans/TC-PhaseSpec-[0-9]+\.[0-9]+\.[0-9]+\.json\Z")


class ReleaseCatalogError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ReleaseCatalogError(message)


def exact_fields(value: object, expected: set[str], label: str) -> dict:
    require(isinstance(value, dict), f"{label} must be an object")
    require(set(value) == expected, f"{label} has invalid fields")
    return value


def string_value(value: object, label: str) -> str:
    require(isinstance(value, str) and bool(value), f"{label} must be a nonempty string")
    return value


def commit_value(value: object, label: str, *, nullable: bool = False) -> str | None:
    if value is None and nullable:
        return None
    require(isinstance(value, str) and COMMIT_RE.fullmatch(value) is not None,
            f"{label} must be a full lowercase commit SHA")
    return value


def status_value(value: object, allowed: set[str], label: str) -> str:
    require(isinstance(value, str) and value in allowed, f"{label} has invalid status")
    return value


def version_at_least(value: str, target: str) -> bool:
    return tuple(int(part) for part in value.split(".")) >= tuple(
        int(part) for part in target.split("."))


def validate_gate_tag(tag: object, version: str, gate_id: str, label: str) -> str:
    require(isinstance(tag, str) and GATE_TAG_RE.fullmatch(tag) is not None,
            f"{label} has invalid gate tag")
    require(not (version_at_least(version, "0.0.54") and "-corrective-" in tag),
            f"{label} cannot use a corrective tag from 0.0.54 onward")
    if gate_id == "G15":
        prefixes = (f"gate-v{version}",)
    else:
        prefixes = (f"gate-v{version}-{gate_id.lower()}",)
    require(any(tag == prefix or tag.startswith(prefix + "-corrective-") or
                tag.startswith(prefix + "-r") for prefix in prefixes),
            f"{label} does not match phase/gate identity")
    return tag


def validate_evidence_ref(value: object, label: str, *, nullable: bool = False) -> dict | None:
    if value is None and nullable:
        return None
    evidence = exact_fields(value, {"schema", "workflow", "run_id", "event", "ref",
                                    "artifact", "path", "sha256"}, label)
    require(evidence["schema"] == "tc-gate-evidence-ref-v1",
            f"{label} has invalid schema")
    string_value(evidence["workflow"], f"{label}.workflow")
    require(type(evidence["run_id"]) is int and evidence["run_id"] >= 1,
            f"{label}.run_id must be positive")
    require(evidence["event"] in {"push", "workflow_dispatch"},
            f"{label}.event is invalid")
    string_value(evidence["ref"], f"{label}.ref")
    string_value(evidence["artifact"], f"{label}.artifact")
    try:
        acceptance.relative_path_parts(evidence["path"])
    except acceptance.AcceptanceError as exc:
        raise ReleaseCatalogError(f"{label}.path is invalid: {exc}") from exc
    require(isinstance(evidence["sha256"], str) and
            re.fullmatch(r"[0-9a-f]{64}", evidence["sha256"]) is not None,
            f"{label}.sha256 is invalid")
    return evidence


def validate_phase_spec(value: object, root: Path, label: str) -> str | None:
    if value is None:
        return None
    require(isinstance(value, str) and PHASE_SPEC_RE.fullmatch(value) is not None,
            f"{label} has invalid PhaseSpec path")
    try:
        parts = acceptance.relative_path_parts(value)
        path = root.joinpath(*parts)
        acceptance.file_digest(path)
    except (acceptance.AcceptanceError, TypeError, OSError) as exc:
        raise ReleaseCatalogError(f"{label} PhaseSpec is not readable: {exc}") from exc
    return value


def validate_catalog(payload: object, *, root: Path = ROOT) -> dict:
    catalog = exact_fields(payload, {"schema", "catalog_revision", "trains"},
                           "release catalog")
    require(catalog["schema"] == "tc-release-catalog-v2",
            "unsupported release catalog schema")
    require(type(catalog["catalog_revision"]) is int and catalog["catalog_revision"] >= 1,
            "catalog_revision must be a positive integer")
    trains = catalog["trains"]
    require(isinstance(trains, list) and bool(trains), "trains must be a nonempty array")

    train_ids: set[str] = set()
    release_tags: set[str] = set()
    phase_versions: set[str] = set()
    gate_ids: set[str] = set()
    gate_tags: set[str] = set()

    for train_index, train_value in enumerate(trains):
        train_label = f"trains[{train_index}]"
        train = exact_fields(train_value, {"id", "status", "release", "phases"}, train_label)
        train_id = string_value(train["id"], f"{train_label}.id")
        require(TRAIN_RE.fullmatch(train_id) is not None, f"{train_label}.id is invalid")
        require(train_id not in train_ids, f"duplicate train {train_id}")
        train_ids.add(train_id)
        train_status = status_value(train["status"], {"planned", "active", "released"},
                                    f"{train_label}.status")

        release_label = f"{train_label}.release"
        release = exact_fields(train["release"], {"version", "tag", "commit"}, release_label)
        release_version = string_value(release["version"], f"{release_label}.version")
        require(VERSION_RE.fullmatch(release_version) is not None,
                f"{release_label}.version is invalid")
        release_tag = string_value(release["tag"], f"{release_label}.tag")
        require(RELEASE_TAG_RE.fullmatch(release_tag) is not None,
                f"{release_label}.tag is invalid")
        require(release_tag == f"v{release_version}",
                f"{release_label}.tag does not match release version")
        require(release_tag not in release_tags, f"duplicate release tag {release_tag}")
        release_tags.add(release_tag)
        release_commit = commit_value(release["commit"], f"{release_label}.commit",
                                      nullable=True)
        if train_status == "released":
            require(release_commit is not None, f"{release_label}.commit is required")
        else:
            require(release_commit is None, f"{release_label}.commit must be null")

        phases = train["phases"]
        require(isinstance(phases, list) and bool(phases),
                f"{train_label}.phases must be a nonempty array")
        for phase_index, phase_value in enumerate(phases):
            phase_label = f"{train_label}.phases[{phase_index}]"
            phase = exact_fields(phase_value, {"version", "status", "phase_spec", "gates"},
                                 phase_label)
            phase_version = string_value(phase["version"], f"{phase_label}.version")
            require(VERSION_RE.fullmatch(phase_version) is not None,
                    f"{phase_label}.version is invalid")
            require(phase_version not in phase_versions,
                    f"duplicate phase version {phase_version}")
            phase_versions.add(phase_version)
            phase_status = status_value(phase["status"], {"planned", "active", "passed"},
                                        f"{phase_label}.status")
            validate_phase_spec(phase["phase_spec"], root, phase_label)

            gates = phase["gates"]
            require(isinstance(gates, list) and bool(gates),
                    f"{phase_label}.gates must be a nonempty array")
            for gate_index, gate_value in enumerate(gates):
                gate_label = f"{phase_label}.gates[{gate_index}]"
                gate = exact_fields(gate_value, {"id", "status", "tag", "commit", "evidence"},
                                    gate_label)
                gate_id = string_value(gate["id"], f"{gate_label}.id")
                require(GATE_RE.fullmatch(gate_id) is not None,
                        f"{gate_label}.id is invalid")
                require(gate_id not in gate_ids, f"duplicate gate {gate_id}")
                gate_ids.add(gate_id)
                gate_status = status_value(
                    gate["status"], {"planned", "active", "passed", "not_applicable"},
                    f"{gate_label}.status")
                if gate_status == "not_applicable":
                    require(gate["tag"] is None and gate["commit"] is None and
                            gate["evidence"] is None,
                            f"{gate_label} N/A gate cannot have a tag, commit or evidence")
                else:
                    gate_tag = validate_gate_tag(gate["tag"], phase_version, gate_id,
                                                 gate_label)
                    if gate_status != "passed":
                        base_tag = f"gate-v{phase_version}" if gate_id == "G15" else \
                            f"gate-v{phase_version}-{gate_id.lower()}"
                        require(gate_tag == base_tag,
                                f"{gate_label} cannot use a revision tag before passing")
                    require(gate_tag not in gate_tags, f"duplicate gate tag {gate_tag}")
                    gate_tags.add(gate_tag)
                gate_commit = commit_value(gate["commit"], f"{gate_label}.commit",
                                           nullable=True)
                if gate_status == "passed":
                    require(gate_commit is not None, f"{gate_label}.commit is required")
                    if gate_id.startswith("G17") or version_at_least(phase_version,
                                                                   "0.0.54"):
                        require(gate["evidence"] is not None,
                                f"{gate_label} requires an evidence reference")
                else:
                    require(gate_commit is None, f"{gate_label}.commit must be null")
                    require(gate["evidence"] is None,
                            f"{gate_label} cannot have evidence before passing or N/A")
                validate_evidence_ref(gate["evidence"], f"{gate_label}.evidence",
                                      nullable=True)
                if phase_status == "passed":
                    require(gate_status in {"passed", "not_applicable"},
                            f"{gate_label} must pass or be N/A when its phase passes")
                if phase_status == "planned":
                    require(gate_status == "planned",
                            f"{gate_label} must be planned when its phase is planned")
                if train_status == "released":
                    require(phase_status == "passed" and
                            gate_status in {"passed", "not_applicable"} and
                            (gate_status == "not_applicable" or gate_commit is not None),
                            f"{gate_label} must pass or be N/A in a released train")
        require(phases[-1]["version"] == release_version,
                f"{train_label} release version must match its final phase")
    return catalog


def load_catalog(path: Path = CATALOG_PATH, *, root: Path = ROOT) -> dict:
    try:
        payload = acceptance.load_json_file(path)
        schema = acceptance.load_json_file(SCHEMA_PATH)
    except acceptance.AcceptanceError as exc:
        raise ReleaseCatalogError(str(exc)) from exc
    try:
        review_evidence_check.validate(payload, schema)
    except review_evidence_check.EvidenceError as exc:
        raise ReleaseCatalogError(f"release catalog schema validation failed: {exc}") from exc
    return validate_catalog(payload, root=root)


def find_train(catalog: dict, train_id: str) -> dict:
    for train in catalog["trains"]:
        if train["id"] == train_id:
            return train
    raise ReleaseCatalogError(f"unknown release train {train_id!r}")


def find_release(catalog: dict, release_tag: str) -> dict:
    for train in catalog["trains"]:
        if train["release"]["tag"] == release_tag:
            return train
    raise ReleaseCatalogError(f"release tag {release_tag!r} is not registered")


def git_output(root: Path, *arguments: str, timeout: int = 120) -> str:
    try:
        result = subprocess.run(["git", *arguments], cwd=root, check=False,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ReleaseCatalogError(f"cannot run git {' '.join(arguments)}: {exc}") from exc
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise ReleaseCatalogError(f"git {' '.join(arguments)} failed: {detail}")
    return result.stdout.decode("utf-8").strip()


def verify_git_bindings(catalog: dict, *, root: Path = ROOT, fetch: bool = False) -> dict:
    verified_gates: list[dict] = []
    verified_releases: list[dict] = []
    for train in catalog["trains"]:
        release = train["release"]
        if train["status"] == "released":
            tag = release["tag"]
            if fetch:
                git_output(root, "fetch", "--no-tags", "origin",
                           f"+refs/tags/{tag}:refs/tags/{tag}")
            require(git_output(root, "cat-file", "-t", f"refs/tags/{tag}") == "tag",
                    f"release tag {tag} must be annotated")
            tagged_commit = git_output(root, "rev-list", "-n", "1", f"{tag}^{{commit}}")
            require(tagged_commit == release["commit"],
                    f"release tag {tag} does not match catalog commit")
            verified_releases.append({"train": train["id"], "tag": tag,
                                      "commit": tagged_commit})
        for phase in train["phases"]:
            for gate in phase["gates"]:
                if gate["status"] != "passed":
                    continue
                tag = gate["tag"]
                if fetch:
                    git_output(root, "fetch", "--no-tags", "origin",
                               f"+refs/tags/{tag}:refs/tags/{tag}")
                require(git_output(root, "cat-file", "-t", f"refs/tags/{tag}") == "tag",
                        f"gate tag {tag} must be annotated")
                tagged_commit = git_output(root, "rev-list", "-n", "1", f"{tag}^{{commit}}")
                require(tagged_commit == gate["commit"],
                        f"gate tag {tag} does not match catalog commit")
                if train["status"] == "released":
                    result = subprocess.run(
                        ["git", "merge-base", "--is-ancestor", tagged_commit,
                         release["commit"]], cwd=root, check=False,
                        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=30)
                    require(result.returncode == 0,
                            f"gate tag {tag} is not an ancestor of {release['tag']}")
                verified_gates.append({"train": train["id"], "gate": gate["id"],
                                       "tag": tag, "commit": tagged_commit})
    return {"gates": verified_gates, "releases": verified_releases}


def summary(catalog: dict) -> dict:
    return {
        "catalog_revision": catalog["catalog_revision"],
        "trains": [{"id": train["id"], "status": train["status"],
                    "release_tag": train["release"]["tag"],
                    "release_commit": train["release"]["commit"],
                    "phases": len(train["phases"])} for train in catalog["trains"]],
    }


def _git(root: Path, *arguments: str) -> str:
    result = subprocess.run(["git", *arguments], cwd=root, check=False,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip())
    return result.stdout.decode("utf-8").strip()


def _base_catalog() -> dict:
    return {
        "schema": "tc-release-catalog-v2",
        "catalog_revision": 1,
        "trains": [
            {
                "id": "R0", "status": "released",
                "release": {"version": "0.0.51", "tag": "v0.0.51", "commit": "a" * 40},
                "phases": [{
                    "version": "0.0.51", "status": "passed", "phase_spec": None,
                    "gates": [{"id": "G15", "status": "passed",
                               "tag": "gate-v0.0.51", "commit": "a" * 40,
                               "evidence": None}],
                }],
            },
            {
                "id": "R2", "status": "active",
                "release": {"version": "0.0.54", "tag": "v0.0.54", "commit": None},
                "phases": [{
                    "version": "0.0.54", "status": "active", "phase_spec": None,
                    "gates": [{"id": "G17a", "status": "planned",
                               "tag": "gate-v0.0.54-g17a", "commit": None,
                               "evidence": None}],
                }],
            },
        ],
    }


def selftest() -> int:
    (ROOT / ".tmp").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="release-catalog-", dir=ROOT / ".tmp") as temporary:
        root = Path(temporary)
        base = _base_catalog()
        validate_catalog(base, root=root)
        require(find_release(base, "v0.0.51")["id"] == "R0", "release lookup failed")
        try:
            find_release(base, "v0.0.53")
        except ReleaseCatalogError:
            pass
        else:
            raise ReleaseCatalogError("unregistered release tag was accepted")

        mutants: list[tuple[str, dict]] = []
        value = copy.deepcopy(base)
        value["trains"].append(copy.deepcopy(value["trains"][0]))
        mutants.append(("duplicate-train", value))
        value = copy.deepcopy(base)
        value["trains"][0]["release"]["tag"] = "v0.0.52"
        mutants.append(("release-tag-mismatch", value))
        value = copy.deepcopy(base)
        value["trains"][0]["phases"][0]["gates"][0]["tag"] = "gate-v0.0.52-g15"
        mutants.append(("gate-tag-mismatch", value))
        value = copy.deepcopy(base)
        value["trains"][0]["phases"][0]["gates"][0]["commit"] = None
        mutants.append(("passed-gate-without-commit", value))
        value = copy.deepcopy(base)
        value["trains"][0]["release"]["commit"] = None
        mutants.append(("released-train-without-commit", value))
        value = copy.deepcopy(base)
        value["trains"][1]["phases"][0]["gates"][0]["commit"] = "b" * 40
        mutants.append(("planned-gate-with-commit", value))
        value = copy.deepcopy(base)
        value["trains"][0]["phases"][0]["gates"][0]["tag"] = "gate-v0.0.51-r1"
        validate_catalog(value, root=root)
        value = copy.deepcopy(base)
        value["trains"][1]["phases"][0]["gates"][0].update({
            "status": "passed", "commit": "b" * 40, "evidence": None})
        mutants.append(("new-passed-gate-without-evidence", value))
        value = copy.deepcopy(base)
        value["trains"][1]["phases"][0]["gates"][0].update({
            "status": "passed", "commit": "b" * 40,
            "tag": "gate-v0.0.54-g17a-corrective-1",
            "evidence": {
                "schema": "tc-gate-evidence-ref-v1",
                "workflow": ".github/workflows/ci.yml", "run_id": 1,
                "event": "workflow_dispatch", "ref": "refs/heads/tc-0.0.54",
                "artifact": "g17a-evidence", "path": "evidence.json",
                "sha256": "c" * 64,
            }})
        mutants.append(("modern-corrective-tag", value))
        value = copy.deepcopy(base)
        value["trains"][1]["phases"][0]["gates"][0].update({
            "status": "passed", "commit": "b" * 40,
            "tag": "gate-v0.0.54-g17a-r1",
            "evidence": {
                "schema": "tc-gate-evidence-ref-v1",
                "workflow": ".github/workflows/ci.yml", "run_id": 1,
                "event": "workflow_dispatch", "ref": "refs/heads/tc-0.0.54",
                "artifact": "g17a-evidence", "path": "evidence.json",
                "sha256": "c" * 64,
            }})
        validate_catalog(value, root=root)
        value = copy.deepcopy(base)
        value["trains"][1]["phases"][0]["gates"][0].update({
            "status": "not_applicable", "tag": None, "commit": None,
            "evidence": None,
        })
        validate_catalog(value, root=root)
        value = copy.deepcopy(base)
        value["trains"][1]["phases"][0]["gates"][0]["tag"] = "gate-v0.0.54"
        mutants.append(("modern-bare-gate-tag", value))
        value = copy.deepcopy(base)
        value["trains"][1]["phases"][0]["gates"][0].update({
            "status": "not_applicable", "tag": "gate-v0.0.54-g17a",
            "commit": None, "evidence": None,
        })
        mutants.append(("na-gate-with-tag", value))
        for name, mutant in mutants:
            try:
                validate_catalog(mutant, root=root)
            except ReleaseCatalogError:
                continue
            raise ReleaseCatalogError(f"negative catalog mutant accepted: {name}")

        _git(root, "init", "-q")
        _git(root, "config", "user.email", "selftest@example.invalid")
        _git(root, "config", "user.name", "TC selftest")
        (root / "base").write_text("base\n", encoding="utf-8")
        _git(root, "add", ".")
        _git(root, "commit", "-qm", "base")
        commit = _git(root, "rev-parse", "HEAD")
        _git(root, "tag", "-a", "gate-v0.0.51", "-m", "G15", commit)
        _git(root, "tag", "-a", "v0.0.51", "-m", "release", commit)
        git_catalog = copy.deepcopy(base)
        git_catalog["trains"][0]["release"]["commit"] = commit
        git_catalog["trains"][0]["phases"][0]["gates"][0]["commit"] = commit
        validate_catalog(git_catalog, root=root)
        verify_git_bindings(git_catalog, root=root)
        _git(root, "tag", "-d", "gate-v0.0.51")
        _git(root, "tag", "gate-v0.0.51", commit)
        try:
            verify_git_bindings(git_catalog, root=root)
        except ReleaseCatalogError as exc:
            require("annotated" in str(exc), "lightweight gate tag was misclassified")
        else:
            raise ReleaseCatalogError("lightweight gate tag was accepted")
    print(f"{CASE_ID}: release catalog selftest passed")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=CATALOG_PATH)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--verify-git", action="store_true")
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--query-train")
    parser.add_argument("--query-release-tag")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            return selftest()
        catalog = load_catalog(args.catalog)
        if args.query_train is not None:
            print(find_release(catalog, args.query_train)["id"])
            return 0
        if args.query_release_tag is not None:
            print(find_train(catalog, args.query_release_tag)["release"]["tag"])
            return 0
        result = summary(catalog)
        if args.verify_git:
            result["git"] = verify_git_bindings(catalog, fetch=args.fetch)
        print(json.dumps(result, sort_keys=True, separators=(",", ":")))
        return 0
    except (ReleaseCatalogError, acceptance.AcceptanceError, OSError) as exc:
        print(f"{CASE_ID}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
