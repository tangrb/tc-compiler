#!/usr/bin/env python3
"""Validate release gate tags and conditional N/A records from a PhaseSpec."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
import acceptance  # noqa: E402
import release_catalog  # noqa: E402

CASE_ID = "TC-RELEASE-GATE-0001"
COMMIT_RE = re.compile(r"[0-9a-f]{40}\Z")
RELEASE_RE = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.-]+)?\Z")
CATALOG_PATH = release_catalog.CATALOG_PATH


class GateEvidenceError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise GateEvidenceError(message)


def git_output(root: Path, *arguments: str, timeout: int = 30) -> str:
    try:
        result = subprocess.run(["git", *arguments], cwd=root, check=False,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        raise GateEvidenceError(f"cannot run git {' '.join(arguments)}: {exc}") from exc
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise GateEvidenceError(f"git {' '.join(arguments)} failed: {detail}")
    return result.stdout.decode("utf-8").strip()


def release_version(release_tag: str) -> str:
    require(isinstance(release_tag, str) and RELEASE_RE.fullmatch(release_tag) is not None,
            f"invalid release tag {release_tag!r}")
    return release_tag[1:].split("-", 1)[0].split("+", 1)[0]


def validate_phase_spec(payload: object, version: str) -> tuple[list[dict], list[dict]]:
    require(isinstance(payload, dict), "PhaseSpec root must be an object")
    require(payload.get("schema") in {"tc-phase-spec-v1",
                                      "tc-frontend-performance-phase-spec-v1"},
            "unsupported PhaseSpec schema")
    require(payload.get("version") == version, "PhaseSpec version does not match release")
    require(payload.get("status") == "frozen", "release PhaseSpec must be frozen")
    freeze = payload.get("freeze")
    require(isinstance(freeze, dict) and freeze.get("frozen") is True,
            "release PhaseSpec freeze is not active")
    gates = payload.get("gates")
    require(isinstance(gates, list) and bool(gates), "PhaseSpec gates must be a nonempty array")
    gate_ids: set[str] = set()
    gate_tags: set[str] = set()
    tag_pattern = re.compile(
        rf"gate-v{re.escape(version)}(?:-g[a-z0-9]+(?:-corrective-[1-9][0-9]*)?)?\Z")
    id_pattern = re.compile(r"[A-Za-z0-9_-]+\Z")
    for gate in gates:
        require(isinstance(gate, dict), "PhaseSpec gate must be an object")
        gate_id = gate.get("id")
        tag = gate.get("tag")
        require(isinstance(gate_id, str) and id_pattern.fullmatch(gate_id) is not None,
                "gate id must be a safe nonempty identifier")
        require(isinstance(tag, str) and tag_pattern.fullmatch(tag) is not None,
                f"invalid gate tag for {gate_id}: {tag!r}")
        require(gate_id not in gate_ids, f"duplicate gate id {gate_id}")
        require(tag not in gate_tags, f"duplicate gate tag {tag}")
        depends_on = gate.get("depends_on")
        require(isinstance(depends_on, list) and
                all(isinstance(item, str) and item for item in depends_on),
                f"invalid depends_on for {gate_id}")
        gate_ids.add(gate_id)
        gate_tags.add(tag)
    conditional = payload.get("conditional_items", [])
    require(isinstance(conditional, list), "conditional_items must be an array")
    conditional_ids: set[str] = set()
    for item in conditional:
        require(isinstance(item, dict), "conditional item must be an object")
        item_id = item.get("id")
        require(isinstance(item_id, str) and id_pattern.fullmatch(item_id) is not None,
                "conditional item id must be a safe nonempty identifier")
        require(item_id not in conditional_ids, f"duplicate conditional item {item_id}")
        require(isinstance(item.get("not_started_record"), str) and
                item["not_started_record"], f"conditional item {item_id} lacks N/A contract")
        require(item.get("counts_as_delivered_capability") is False,
                f"conditional item {item_id} cannot count as delivered capability")
        conditional_ids.add(item_id)
    return gates, conditional


def validate_na_record(payload: object, version: str, item_id: str,
                       root: Path) -> None:
    require(isinstance(payload, dict), f"N/A record for {item_id} must be an object")
    expected = {"schema", "version", "item", "status", "reason",
                "counts_as_delivered_capability", "evidence"}
    require(set(payload) == expected, f"N/A record for {item_id} has invalid fields")
    require(payload["schema"] == "tc-gate-na-v1", f"N/A record for {item_id} has invalid schema")
    require(payload["version"] == version, f"N/A record for {item_id} has wrong version")
    require(payload["item"] == item_id, f"N/A record identity mismatch for {item_id}")
    require(payload["status"] == "not_applicable",
            f"N/A record for {item_id} is not an explicit not_applicable decision")
    require(isinstance(payload["reason"], str) and payload["reason"].strip(),
            f"N/A record for {item_id} lacks a reason")
    require(payload["counts_as_delivered_capability"] is False,
            f"N/A record for {item_id} cannot count as delivered capability")
    evidence = payload["evidence"]
    require(isinstance(evidence, list) and bool(evidence),
            f"N/A record for {item_id} lacks evidence")
    for relative in evidence:
        try:
            parts = acceptance.relative_path_parts(relative)
            path = root.joinpath(*parts)
            acceptance.file_digest(path)
        except (acceptance.AcceptanceError, TypeError) as exc:
            raise GateEvidenceError(
                f"N/A record for {item_id} has invalid evidence {relative!r}: {exc}") from exc


def verify_many(phase_spec_paths: list[Path], release_tag: str,
                release_commit: str, *, root: Path = ROOT,
                fetch: bool = False) -> dict:
    version = release_version(release_tag)
    require(COMMIT_RE.fullmatch(release_commit) is not None,
            "release commit must be a full lowercase SHA")
    require(bool(phase_spec_paths), "at least one PhaseSpec is required")
    specs = []
    versions = set()
    for phase_spec_path in phase_spec_paths:
        try:
            payload = acceptance.load_json_file(phase_spec_path)
        except acceptance.AcceptanceError as exc:
            raise GateEvidenceError(str(exc)) from exc
        require(isinstance(payload, dict), "PhaseSpec root must be an object")
        spec_version = payload.get("version")
        require(isinstance(spec_version, str) and spec_version not in versions,
                "duplicate or invalid PhaseSpec version")
        versions.add(spec_version)
        gates, conditional = validate_phase_spec(payload, spec_version)
        specs.append((spec_version, gates, conditional))
    require(version in versions,
            f"release version {version} has no PhaseSpec in the train")
    tag_commit = git_output(root, "rev-list", "-n", "1", f"{release_tag}^{{commit}}")
    require(tag_commit == release_commit, "release tag does not point at the release commit")
    verified = []
    for spec_version, gates, _ in specs:
        for gate in gates:
            tag = gate["tag"]
            if fetch:
                git_output(root, "fetch", "--no-tags", "origin",
                           f"+refs/tags/{tag}:refs/tags/{tag}", timeout=120)
            object_type = git_output(root, "cat-file", "-t", f"refs/tags/{tag}")
            require(object_type == "tag", f"gate tag {tag} must be annotated")
            gate_commit = git_output(root, "rev-list", "-n", "1", f"{tag}^{{commit}}")
            require(COMMIT_RE.fullmatch(gate_commit) is not None,
                    f"gate tag {tag} does not resolve to a commit")
            try:
                ancestor = subprocess.run(
                    ["git", "merge-base", "--is-ancestor", gate_commit, release_commit],
                    cwd=root, check=False, stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE, timeout=30)
            except (OSError, subprocess.SubprocessError) as exc:
                raise GateEvidenceError(f"cannot verify gate ancestor {tag}: {exc}") from exc
            require(ancestor.returncode == 0,
                    f"gate tag {tag} is not an ancestor of the release commit")
            verified.append({"version": spec_version, "id": gate["id"],
                             "tag": tag, "commit": gate_commit})
    na_records = []
    for spec_version, _, conditional in specs:
        for item in conditional:
            item_id = item["id"]
            path = root / "docs" / "gates" / f"TC-{spec_version}-{item_id}-NA.json"
            try:
                na_payload = acceptance.load_json_file(path)
            except acceptance.AcceptanceError as exc:
                raise GateEvidenceError(
                    f"missing or invalid N/A record for {spec_version}/{item_id}: {exc}"
                ) from exc
            validate_na_record(na_payload, spec_version, item_id, root)
            na_records.append(f"{spec_version}/{item_id}")
    return {"schema": "tc-release-gate-evidence-v1", "release_tag": release_tag,
            "release_commit": release_commit, "gates": verified,
            "conditional_not_applicable": na_records}


def verify(phase_spec_path: Path, release_tag: str, release_commit: str, *,
           root: Path = ROOT, fetch: bool = False) -> dict:
    result = verify_many([phase_spec_path], release_tag, release_commit,
                         root=root, fetch=fetch)
    result["gates"] = [{key: value for key, value in gate.items()
                        if key != "version"} for gate in result["gates"]]
    result["conditional_not_applicable"] = [
        item.split("/", 1)[1] for item in result["conditional_not_applicable"]]
    return result


def validate_train_catalog_alignment(train: dict, *, root: Path) -> None:
    for phase in train["phases"]:
        relative = phase["phase_spec"]
        require(relative is not None,
                f"train {train['id']} phase {phase['version']} lacks a PhaseSpec")
        try:
            payload = acceptance.load_json_file(root / relative)
        except acceptance.AcceptanceError as exc:
            raise GateEvidenceError(str(exc)) from exc
        gates, _ = validate_phase_spec(payload, phase["version"])
        expected = {(gate["id"], gate["tag"]) for gate in phase["gates"]}
        actual = {(gate["id"], gate["tag"]) for gate in gates}
        require(actual == expected,
                f"catalog and PhaseSpec gate identity drifted for {phase['version']}")


def verify_train(train_id: str, release_tag: str, release_commit: str, *,
                 root: Path = ROOT, fetch: bool = False,
                 catalog_path: Path = CATALOG_PATH) -> dict:
    try:
        catalog = release_catalog.load_catalog(catalog_path, root=root)
    except release_catalog.ReleaseCatalogError as exc:
        raise GateEvidenceError(str(exc)) from exc
    train = release_catalog.find_train(catalog, train_id)
    require(train["release"]["tag"] == release_tag,
            f"train {train_id} does not own release tag {release_tag}")
    validate_train_catalog_alignment(train, root=root)
    paths = [root / phase["phase_spec"] for phase in train["phases"]]
    return verify_many(paths, release_tag, release_commit, root=root, fetch=fetch)


def _git(root: Path, *arguments: str) -> str:
    result = subprocess.run(["git", *arguments], cwd=root, check=False,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=30)
    if result.returncode != 0:
        raise GateEvidenceError(result.stderr.decode("utf-8", "replace").strip())
    return result.stdout.decode("utf-8").strip()


def selftest() -> int:
    (ROOT / ".tmp").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="release-gate-evidence-",
                                     dir=ROOT / ".tmp") as temporary:
        root = Path(temporary)
        _git(root, "init", "-q")
        _git(root, "config", "user.email", "selftest@example.invalid")
        _git(root, "config", "user.name", "TC selftest")
        evidence = root / "docs" / "gates" / "decision.md"
        evidence.parent.mkdir(parents=True)
        evidence.write_text("conditional item not started\n", encoding="utf-8")
        phase_spec = root / "docs" / "plans" / "TC-PhaseSpec-0.0.52.json"
        phase_spec.parent.mkdir(parents=True)
        phase = {
            "schema": "tc-phase-spec-v1", "version": "0.0.52", "status": "frozen",
            "freeze": {"frozen": True},
            "gates": [
                {"id": "G16a", "tag": "gate-v0.0.52-g16a-corrective-1",
                 "depends_on": ["G15"]},
                {"id": "G16b", "tag": "gate-v0.0.52-g16b", "depends_on": ["G16a"]},
            ],
            "conditional_items": [{
                "id": "M4", "not_started_record": "explicit N/A decision",
                "counts_as_delivered_capability": False,
            }],
        }
        phase_spec.write_text(json.dumps(phase), encoding="utf-8")
        na_path = root / "docs" / "gates" / "TC-0.0.52-M4-NA.json"
        na_path.write_text(json.dumps({
            "schema": "tc-gate-na-v1", "version": "0.0.52", "item": "M4",
            "status": "not_applicable", "reason": "budget met without streaming lexer",
            "counts_as_delivered_capability": False,
            "evidence": ["docs/gates/decision.md"],
        }), encoding="utf-8")
        _git(root, "add", ".")
        _git(root, "commit", "-qm", "base")
        first = _git(root, "rev-parse", "HEAD")
        _git(root, "tag", "-a", "gate-v0.0.52-g16a-corrective-1", "-m", "G16a", first)
        (root / "second").write_text("second\n", encoding="utf-8")
        _git(root, "add", "second")
        _git(root, "commit", "-qm", "second")
        second = _git(root, "rev-parse", "HEAD")
        _git(root, "tag", "-a", "gate-v0.0.52-g16b", "-m", "G16b", second)
        (root / "release").write_text("release\n", encoding="utf-8")
        _git(root, "add", "release")
        _git(root, "commit", "-qm", "release")
        release_commit = _git(root, "rev-parse", "HEAD")
        _git(root, "tag", "-a", "v0.0.52", "-m", "release", release_commit)
        release_branch = _git(root, "branch", "--show-current")
        result = verify(phase_spec, "v0.0.52", release_commit, root=root)
        require([gate["commit"] for gate in result["gates"]] == [first, second],
                "valid gate ancestors were not verified")
        require(result["conditional_not_applicable"] == ["M4"],
                "valid conditional N/A record was not verified")

        phase53 = root / "docs" / "plans" / "TC-PhaseSpec-0.0.53.json"
        phase53.write_text(json.dumps({
            "schema": "tc-frontend-performance-phase-spec-v1",
            "version": "0.0.53", "status": "frozen",
            "freeze": {"frozen": True},
            "gates": [{"id": "G16c", "tag": "gate-v0.0.53-g16c",
                       "depends_on": ["G16b"]}],
            "conditional_items": [{
                "id": "streaming_lexer",
                "not_started_record": "not required by frozen B0 evidence",
                "counts_as_delivered_capability": False,
            }],
        }), encoding="utf-8")
        na53 = root / "docs" / "gates" / "TC-0.0.53-streaming_lexer-NA.json"
        na53.write_text(json.dumps({
            "schema": "tc-gate-na-v1", "version": "0.0.53",
            "item": "streaming_lexer", "status": "not_applicable",
            "reason": "B0 control fixtures do not identify Lex/Parse as dominant",
            "counts_as_delivered_capability": False,
            "evidence": ["docs/gates/decision.md"],
        }), encoding="utf-8")
        _git(root, "tag", "-a", "gate-v0.0.53-g16c", "-m", "G16c", first)
        _git(root, "tag", "-a", "v0.0.53", "-m", "release 0.0.53", release_commit)
        train_result = verify_many([phase_spec, phase53], "v0.0.53",
                                   release_commit, root=root)
        require({gate["tag"] for gate in train_result["gates"]} ==
                {"gate-v0.0.52-g16a-corrective-1", "gate-v0.0.52-g16b",
                 "gate-v0.0.53-g16c"},
                "cross-version release train gate set drifted")
        require(train_result["conditional_not_applicable"] ==
                ["0.0.52/M4", "0.0.53/streaming_lexer"],
                "cross-version conditional N/A records were not verified")
        original_na = na_path.read_text(encoding="utf-8")
        invalid_na = json.loads(original_na)
        invalid_na["status"] = "completed"
        na_path.write_text(json.dumps(invalid_na), encoding="utf-8")
        try:
            verify(phase_spec, "v0.0.52", release_commit, root=root)
        except GateEvidenceError as exc:
            require("not_applicable" in str(exc),
                    "invalid conditional N/A status was misclassified")
        else:
            raise GateEvidenceError("invalid conditional N/A status was accepted")
        na_path.unlink()
        try:
            verify(phase_spec, "v0.0.52", release_commit, root=root)
        except GateEvidenceError as exc:
            require("N/A record" in str(exc),
                    "missing conditional N/A record was misclassified")
        else:
            raise GateEvidenceError("missing conditional N/A record was accepted")
        na_path.write_text(original_na, encoding="utf-8")
        original_phase = phase_spec.read_text(encoding="utf-8")
        collision = json.loads(original_phase)
        collision["gates"][1]["tag"] = collision["gates"][0]["tag"]
        phase_spec.write_text(json.dumps(collision), encoding="utf-8")
        try:
            verify(phase_spec, "v0.0.52", release_commit, root=root)
        except GateEvidenceError as exc:
            require("duplicate gate tag" in str(exc),
                    "duplicate gate tag was misclassified")
        else:
            raise GateEvidenceError("duplicate gate tag was accepted")
        phase_spec.write_text(original_phase, encoding="utf-8")
        invalid_tag = json.loads(original_phase)
        invalid_tag["gates"][0]["tag"] = "gate-v0.0.52-g16a-corrective-0"
        phase_spec.write_text(json.dumps(invalid_tag), encoding="utf-8")
        try:
            verify(phase_spec, "v0.0.52", release_commit, root=root)
        except GateEvidenceError as exc:
            require("invalid gate tag" in str(exc),
                    "invalid corrective gate tag was misclassified")
        else:
            raise GateEvidenceError("invalid corrective gate tag was accepted")
        phase_spec.write_text(original_phase, encoding="utf-8")
        _git(root, "checkout", "-qb", "side", first)
        (root / "side").write_text("side\n", encoding="utf-8")
        _git(root, "add", "side")
        _git(root, "commit", "-qm", "side")
        side_commit = _git(root, "rev-parse", "HEAD")
        _git(root, "tag", "-f", "-a", "gate-v0.0.52-g16b", "-m", "moved", side_commit)
        _git(root, "checkout", "-q", release_branch)
        try:
            verify(phase_spec, "v0.0.52", release_commit, root=root)
        except GateEvidenceError as exc:
            require("ancestor" in str(exc), "non-ancestor gate tag failure was misclassified")
        else:
            raise GateEvidenceError("non-ancestor gate tag was accepted")
        _git(root, "tag", "-d", "gate-v0.0.52-g16b")
        _git(root, "tag", "gate-v0.0.52-g16b", second)
        try:
            verify(phase_spec, "v0.0.52", release_commit, root=root)
        except GateEvidenceError as exc:
            require("annotated" in str(exc), "lightweight gate tag failure was misclassified")
        else:
            raise GateEvidenceError("lightweight gate tag was accepted")
        _git(root, "tag", "-d", "gate-v0.0.52-g16b")
        try:
            verify(phase_spec, "v0.0.52", release_commit, root=root)
        except GateEvidenceError:
            pass
        else:
            raise GateEvidenceError("missing gate tag was accepted")
    print(f"{CASE_ID}: release gate evidence selftest passed")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--phase-spec", type=Path)
    source.add_argument("--train")
    parser.add_argument("--catalog", type=Path, default=CATALOG_PATH)
    parser.add_argument("--release-tag")
    parser.add_argument("--release-commit")
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            return selftest()
        if (args.phase_spec is None and args.train is None) or \
                args.release_tag is None or args.release_commit is None:
            parser.error("--phase-spec or --train, --release-tag and "
                         "--release-commit are required")
        try:
            catalog = release_catalog.load_catalog(args.catalog)
        except release_catalog.ReleaseCatalogError as exc:
            raise GateEvidenceError(str(exc)) from exc
        release_catalog.find_release(catalog, args.release_tag)
        if args.train is not None:
            train = release_catalog.find_train(catalog, args.train)
            require(train["release"]["tag"] == args.release_tag,
                    f"train {args.train} does not own release tag {args.release_tag}")
            result = verify_train(args.train, args.release_tag,
                                  args.release_commit, fetch=args.fetch,
                                  catalog_path=args.catalog)
        else:
            result = verify(args.phase_spec, args.release_tag,
                            args.release_commit, fetch=args.fetch)
    except (GateEvidenceError, release_catalog.ReleaseCatalogError) as exc:
        print(f"{CASE_ID}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
