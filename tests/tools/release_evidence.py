#!/usr/bin/env python3
"""Generate and verify the final TC release evidence manifest."""

from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests" / "tools"))
import acceptance  # noqa: E402
import acceptance_bundle  # noqa: E402
import review_evidence_check  # noqa: E402
import gate_evidence  # noqa: E402
import g17_evidence  # noqa: E402
import release_catalog  # noqa: E402
import release_gate_evidence  # noqa: E402

CASE_ID = "TC-RELEASE-EVIDENCE-0001"
CATALOG_PATH = release_catalog.CATALOG_PATH
SCHEMA_PATH = ROOT / "docs" / "gates" / "schemas" / "release-evidence.schema.json"
VERSION_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")
COMMIT_RE = re.compile(r"[0-9a-f]{40}\Z")
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
TRAIN_RE = re.compile(r"R[0-9]+\Z")
GATE_RE = re.compile(r"G[0-9]+[a-z]?\Z")
REPOSITORY_RE = re.compile(r"[^/\s]+/[^/\s]+\Z")


class ReleaseEvidenceError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ReleaseEvidenceError(message)


def exact_fields(value: object, expected: set[str], label: str) -> dict:
    require(isinstance(value, dict), f"{label} must be an object")
    require(set(value) == expected, f"{label} has invalid fields")
    return value


def string_value(value: object, label: str) -> str:
    require(isinstance(value, str) and bool(value), f"{label} must be a nonempty string")
    return value


def commit_value(value: object, label: str) -> str:
    require(isinstance(value, str) and COMMIT_RE.fullmatch(value) is not None,
            f"{label} must be a full lowercase commit SHA")
    return value


def sha256_value(value: object, label: str) -> str:
    require(isinstance(value, str) and SHA256_RE.fullmatch(value) is not None,
            f"{label} must be a lowercase SHA-256")
    return value


def relative_path(value: object, label: str) -> str:
    path = string_value(value, label)
    try:
        acceptance.relative_path_parts(path)
    except acceptance.AcceptanceError as exc:
        raise ReleaseEvidenceError(f"{label} is invalid: {exc}") from exc
    return path


def timestamp_value(value: object, label: str) -> str:
    text = string_value(value, label)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ReleaseEvidenceError(f"{label} is not RFC3339") from exc
    require(parsed.tzinfo is not None, f"{label} must include a timezone")
    return text


def load_json(path: Path) -> object:
    try:
        return acceptance.load_json_file(path)
    except acceptance.AcceptanceError as exc:
        raise ReleaseEvidenceError(str(exc)) from exc


def file_identity(path: Path) -> tuple[str, int]:
    try:
        return acceptance.file_digest(path)
    except acceptance.AcceptanceError as exc:
        raise ReleaseEvidenceError(str(exc)) from exc


def validate_manifest(payload: object) -> dict:
    try:
        review_evidence_check.validate(payload, load_json(SCHEMA_PATH))
    except review_evidence_check.EvidenceError as exc:
        raise ReleaseEvidenceError(f"release evidence schema validation failed: {exc}") from exc
    manifest = exact_fields(payload, {
        "schema", "train", "release", "repository", "candidate", "gates",
        "runs", "host_matrix", "assembly_host", "artifacts", "created_at",
        "conditional_not_applicable",
    }, "release evidence")
    require(manifest["schema"] == "tc-release-evidence-v2",
            "unsupported release evidence schema")
    train = string_value(manifest["train"], "train")
    require(TRAIN_RE.fullmatch(train) is not None, "train is invalid")
    repository = string_value(manifest["repository"], "repository")
    require(REPOSITORY_RE.fullmatch(repository) is not None, "repository is invalid")
    timestamp_value(manifest["created_at"], "created_at")

    release = exact_fields(manifest["release"], {"version", "tag"}, "release")
    version = string_value(release["version"], "release.version")
    require(VERSION_RE.fullmatch(version) is not None, "release.version is invalid")
    tag = string_value(release["tag"], "release.tag")
    require(tag == f"v{version}", "release.tag does not match release.version")

    candidate = exact_fields(manifest["candidate"], {
        "commit", "worktree_sha256", "toolchain_manifest_sha256",
        "cmake_cache_sha256", "build_artifacts_sha256", "binary_sha256",
    }, "candidate")
    commit_value(candidate["commit"], "candidate.commit")
    for key in ("worktree_sha256", "toolchain_manifest_sha256",
                "cmake_cache_sha256", "build_artifacts_sha256", "binary_sha256"):
        sha256_value(candidate[key], f"candidate.{key}")

    reference_paths: set[str] = set()

    def claim_reference_path(path: str) -> None:
        require(path not in reference_paths, f"duplicate evidence reference path {path}")
        reference_paths.add(path)

    gates = manifest["gates"]
    require(isinstance(gates, list) and bool(gates), "gates must be a nonempty array")
    gate_ids: set[str] = set()
    gate_tags: set[str] = set()
    for index, value in enumerate(gates):
        label = f"gates[{index}]"
        gate = exact_fields(value, {"phase", "gate", "tag", "commit", "evidence"},
                            label)
        phase = string_value(gate["phase"], f"{label}.phase")
        require(VERSION_RE.fullmatch(phase) is not None, f"{label}.phase is invalid")
        gate_id = string_value(gate["gate"], f"{label}.gate")
        require(GATE_RE.fullmatch(gate_id) is not None, f"{label}.gate is invalid")
        require(gate_id not in gate_ids, f"duplicate gate {gate_id}")
        gate_ids.add(gate_id)
        gate_tag = string_value(gate["tag"], f"{label}.tag")
        release_catalog.validate_gate_tag(gate_tag, phase, gate_id, label)
        require(gate_tag not in gate_tags, f"duplicate gate tag {gate_tag}")
        gate_tags.add(gate_tag)
        commit_value(gate["commit"], f"{label}.commit")
        evidence = exact_fields(gate["evidence"], {
            "workflow", "run_id", "event", "ref", "artifact", "path", "sha256",
        }, f"{label}.evidence")
        string_value(evidence["workflow"], f"{label}.evidence.workflow")
        require(type(evidence["run_id"]) is int and evidence["run_id"] >= 1,
                f"{label}.evidence.run_id must be positive")
        require(evidence["event"] in {"push", "workflow_dispatch"},
                f"{label}.evidence.event is invalid")
        string_value(evidence["ref"], f"{label}.evidence.ref")
        string_value(evidence["artifact"], f"{label}.evidence.artifact")
        path = relative_path(evidence["path"], f"{label}.evidence.path")
        claim_reference_path(path)
        sha256_value(evidence["sha256"], f"{label}.evidence.sha256")

    runs = exact_fields(manifest["runs"], {"ci", "asan", "g11"}, "runs")
    for kind in ("ci", "asan", "g11"):
        label = f"runs.{kind}"
        run = exact_fields(runs[kind], {"workflow", "run_id", "event", "ref",
                                        "bundle_path", "bundle_sha256"}, label)
        string_value(run["workflow"], f"{label}.workflow")
        require(type(run["run_id"]) is int and run["run_id"] >= 1,
                f"{label}.run_id must be positive")
        require(run["event"] in {"push", "workflow_dispatch"},
                f"{label}.event is invalid")
        if kind == "g11":
            require(run["event"] == "workflow_dispatch",
                    f"{label}.event must be workflow_dispatch")
        string_value(run["ref"], f"{label}.ref")
        path = relative_path(run["bundle_path"], f"{label}.bundle_path")
        claim_reference_path(path)
        sha256_value(run["bundle_sha256"], f"{label}.bundle_sha256")

    hosts = manifest["host_matrix"]
    require(isinstance(hosts, list) and bool(hosts),
            "host_matrix must be a nonempty array")
    for index, value in enumerate(hosts):
        label = f"host_matrix[{index}]"
        host = exact_fields(value, {"os", "arch", "runner_label", "runner_name",
                                    "workflow", "run_id", "event", "ref",
                                    "toolchain_manifest_sha256", "report_path",
                                    "report_sha256", "test_ids"}, label)
        for key in ("os", "arch", "runner_label", "runner_name", "workflow", "ref"):
            string_value(host[key], f"{label}.{key}")
        require(type(host["run_id"]) is int and host["run_id"] >= 1,
                f"{label}.run_id must be positive")
        require(host["event"] in {"push", "workflow_dispatch"},
                f"{label}.event is invalid")
        sha256_value(host["toolchain_manifest_sha256"],
                     f"{label}.toolchain_manifest_sha256")
        path = relative_path(host["report_path"], f"{label}.report_path")
        claim_reference_path(path)
        sha256_value(host["report_sha256"], f"{label}.report_sha256")
        test_ids = host["test_ids"]
        require(isinstance(test_ids, list) and bool(test_ids),
                f"{label}.test_ids must be a nonempty array")
        require(all(isinstance(item, str) and item for item in test_ids) and
                len(set(test_ids)) == len(test_ids),
                f"{label}.test_ids must be unique nonempty strings")

    na_records = manifest["conditional_not_applicable"]
    require(isinstance(na_records, list), "conditional_not_applicable must be an array")
    na_ids: set[tuple[str, str]] = set()
    for index, value in enumerate(na_records):
        label = f"conditional_not_applicable[{index}]"
        record = exact_fields(value, {"phase", "gate", "path", "sha256"}, label)
        phase = string_value(record["phase"], f"{label}.phase")
        require(VERSION_RE.fullmatch(phase) is not None, f"{label}.phase is invalid")
        gate_id = string_value(record["gate"], f"{label}.gate")
        require(GATE_RE.fullmatch(gate_id) is not None, f"{label}.gate is invalid")
        key = (phase, gate_id)
        require(key not in na_ids, f"duplicate N/A gate {gate_id}")
        na_ids.add(key)
        path = relative_path(record["path"], f"{label}.path")
        claim_reference_path(path)
        sha256_value(record["sha256"], f"{label}.sha256")

    assembly = exact_fields(manifest["assembly_host"], {"os", "arch", "runner_label"},
                            "assembly_host")
    for key in ("os", "arch", "runner_label"):
        string_value(assembly[key], f"assembly_host.{key}")

    artifacts = manifest["artifacts"]
    require(isinstance(artifacts, list) and bool(artifacts),
            "artifacts must be a nonempty array")
    artifact_map: dict[str, dict] = {}
    roles: set[str] = set()
    for index, value in enumerate(artifacts):
        label = f"artifacts[{index}]"
        artifact = exact_fields(value, {"role", "path", "sha256", "size"}, label)
        role = string_value(artifact["role"], f"{label}.role")
        require(role not in roles, f"duplicate artifact role {role}")
        roles.add(role)
        path = relative_path(artifact["path"], f"{label}.path")
        require(path not in artifact_map, f"duplicate artifact path {path}")
        sha256_value(artifact["sha256"], f"{label}.sha256")
        require(type(artifact["size"]) is int and artifact["size"] >= 0,
                f"{label}.size must be nonnegative")
        artifact_map[path] = artifact

    def referenced(path: str, digest: str, label: str) -> None:
        require(path in artifact_map, f"{label} references an unlisted artifact")
        require(artifact_map[path]["sha256"] == digest,
                f"{label} digest does not match its artifact")

    for gate in gates:
        referenced(gate["evidence"]["path"], gate["evidence"]["sha256"],
                   "gate evidence")
    for kind, run in runs.items():
        referenced(run["bundle_path"], run["bundle_sha256"], f"runs.{kind}")
    for host in hosts:
        referenced(host["report_path"], host["report_sha256"], "host report")
    for record in na_records:
        referenced(record["path"], record["sha256"], "N/A record")
    require("candidate-binary" in roles, "candidate-binary artifact is required")
    binary = next(item for item in artifacts if item["role"] == "candidate-binary")
    require(binary["sha256"] == candidate["binary_sha256"],
            "candidate binary digest does not match its artifact")
    return manifest


def git_output(root: Path, *arguments: str, timeout: int = 120) -> str:
    try:
        result = subprocess.run(["git", *arguments], cwd=root, check=False,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ReleaseEvidenceError(f"cannot run git {' '.join(arguments)}: {exc}") from exc
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise ReleaseEvidenceError(f"git {' '.join(arguments)} failed: {detail}")
    return result.stdout.decode("utf-8").strip()


def verify_git_bindings(manifest: dict, catalog: dict, *, root: Path = ROOT,
                        fetch: bool = False, require_release_tag: bool = False) -> None:
    train = release_catalog.find_train(catalog, manifest["train"])
    candidate = manifest["candidate"]["commit"]
    git_output(root, "cat-file", "-e", f"{candidate}^{{commit}}")
    expected_passed = {(phase["version"], gate["id"]): gate
                       for phase in train["phases"] for gate in phase["gates"]
                       if gate["status"] == "passed"}
    expected_na = {(phase["version"], gate["id"]): gate
                   for phase in train["phases"] for gate in phase["gates"]
                   if gate["status"] == "not_applicable"}
    all_gates = {(phase["version"], gate["id"]): gate
                 for phase in train["phases"] for gate in phase["gates"]}
    require(len(all_gates) == len(expected_passed) + len(expected_na),
            "cannot bind release evidence while a train gate is neither passed nor N/A")
    require(all(gate["commit"] is not None and gate.get("evidence") is not None
                for gate in expected_passed.values()),
            "cannot bind release evidence while a passed train gate lacks evidence")
    actual = {(gate["phase"], gate["gate"]): gate for gate in manifest["gates"]}
    require(set(actual) == set(expected_passed),
            "release evidence gate set differs from catalog")
    actual_na = {(record["phase"], record["gate"]): record
                 for record in manifest["conditional_not_applicable"]}
    require(set(actual_na) == set(expected_na),
            "release evidence N/A set differs from catalog")
    for key, gate in expected_passed.items():
        observed = actual[key]
        require(observed["tag"] == gate["tag"] and observed["commit"] == gate["commit"],
                f"release evidence identity drifted for {key[1]}")
        expected_ref = gate["evidence"]
        observed_ref = observed["evidence"]
        for field in ("workflow", "run_id", "event", "ref", "artifact", "sha256"):
            require(observed_ref[field] == expected_ref[field],
                    f"release evidence reference drifted for {key[1]}")
        tag = gate["tag"]
        if fetch:
            git_output(root, "fetch", "--no-tags", "origin",
                       f"+refs/tags/{tag}:refs/tags/{tag}")
        require(git_output(root, "cat-file", "-t", f"refs/tags/{tag}") == "tag",
                f"gate tag {tag} must be annotated")
        tagged_commit = git_output(root, "rev-list", "-n", "1", f"{tag}^{{commit}}")
        require(tagged_commit == gate["commit"], f"gate tag {tag} commit drifted")
        result = subprocess.run(
            ["git", "merge-base", "--is-ancestor", tagged_commit, candidate],
            cwd=root, check=False, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, timeout=30)
        require(result.returncode == 0, f"gate tag {tag} is not an ancestor of candidate")
    release = train["release"]
    if train["status"] == "released" or require_release_tag:
        tag = release["tag"]
        if fetch:
            git_output(root, "fetch", "--no-tags", "origin",
                       f"+refs/tags/{tag}:refs/tags/{tag}")
        require(git_output(root, "cat-file", "-t", f"refs/tags/{tag}") == "tag",
                f"release tag {tag} must be annotated")
        tagged_commit = git_output(root, "rev-list", "-n", "1", f"{tag}^{{commit}}")
        require(tagged_commit == candidate, f"release tag {tag} does not point at candidate")


def resolve_bundle_path(root: Path, value: str, label: str) -> tuple[Path, str]:
    path = Path(value)
    resolved = path.resolve() if path.is_absolute() else (Path.cwd() / path).resolve()
    try:
        relative = resolved.relative_to(root)
    except ValueError as exc:
        raise ReleaseEvidenceError(f"{label} must remain beneath the bundle root") from exc
    return resolved, relative.as_posix()


def artifact_record(role: str, path: Path, relative: str) -> dict:
    digest, size = file_identity(path)
    return {"role": role, "path": relative, "sha256": digest, "size": size}


def parse_gate_evidence(value: str) -> tuple[str, str, str]:
    parts = value.split(":", 2)
    require(len(parts) == 3 and all(parts), "gate evidence must be phase:gate:path")
    return parts[0], parts[1], parts[2]


def load_host_report(path: Path, *, candidate_commit: str,
                     workflow: str, run_id: int, event: str,
                     ref: str) -> dict:
    report = exact_fields(load_json(path), {
        "schema", "source_commit", "workflow", "run_id", "event", "ref",
        "measurement_host", "test_ids",
    }, "measurement host report")
    require(report["schema"] == "tc-measurement-host-v1",
            "unsupported measurement host report schema")
    require(report["source_commit"] == candidate_commit and
            report["workflow"] == workflow and report["run_id"] == run_id and
            report["event"] == event and report["ref"] == ref,
            "measurement host report provenance drifted")
    host = exact_fields(report["measurement_host"], {
        "os", "arch", "runner_label", "runner_name", "toolchain_manifest_sha256",
    }, "measurement_host")
    for key in ("os", "arch", "runner_label", "runner_name"):
        string_value(host[key], f"measurement_host.{key}")
    sha256_value(host["toolchain_manifest_sha256"],
                 "measurement_host.toolchain_manifest_sha256")
    test_ids = report["test_ids"]
    require(isinstance(test_ids, list) and test_ids and
            all(isinstance(item, str) and item for item in test_ids) and
            len(set(test_ids)) == len(test_ids),
            "measurement host test_ids must be unique and nonempty")
    return report


def write_json_atomic(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".release-evidence-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, sort_keys=True, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def generate_manifest(args: argparse.Namespace) -> dict:
    bundle_root = args.bundle_root.resolve()
    require(bundle_root.is_dir(), "bundle root must be an existing directory")
    output = args.output.resolve()
    try:
        output.relative_to(bundle_root)
    except ValueError as exc:
        raise ReleaseEvidenceError("manifest output must remain beneath the bundle root") from exc
    catalog = release_catalog.load_catalog(args.catalog)
    train = release_catalog.find_train(catalog, args.train)
    require(train["release"]["tag"] == args.release_tag,
            f"train {args.train} does not own release tag {args.release_tag}")
    require(train["status"] in {"active", "released"}, "cannot release a planned train")
    candidate = commit_value(args.candidate_commit, "candidate commit")
    if train["status"] == "released":
        require(train["release"]["commit"] == candidate,
                "released train commit differs from candidate")

    artifacts: list[dict] = []
    binary_path, binary_relative = resolve_bundle_path(
        bundle_root, args.candidate_binary, "candidate binary")
    artifacts.append(artifact_record("candidate-binary", binary_path, binary_relative))

    gates: list[dict] = []
    expected_passed = {(phase["version"], gate["id"]): gate
                       for phase in train["phases"] for gate in phase["gates"]
                       if gate["status"] == "passed"}
    expected_na = {(phase["version"], gate["id"]): gate
                   for phase in train["phases"] for gate in phase["gates"]
                   if gate["status"] == "not_applicable"}
    seen: set[tuple[str, str]] = set()
    for index, value in enumerate(args.gate_evidence):
        phase, gate_id, evidence = parse_gate_evidence(value)
        key = (phase, gate_id)
        require(key in expected_passed,
                f"gate evidence {key} is not a passed catalog gate")
        require(key not in seen, f"duplicate gate evidence for {gate_id}")
        seen.add(key)
        gate = expected_passed[key]
        require(gate["commit"] is not None and gate.get("evidence") is not None,
                f"gate {gate_id} lacks an immutable evidence reference")
        path, relative = resolve_bundle_path(bundle_root, evidence,
                                             f"gate evidence {gate_id}")
        artifact = artifact_record(f"gate-evidence-{gate_id.lower()}", path, relative)
        require(artifact["sha256"] == gate["evidence"]["sha256"],
                f"gate evidence digest drifted for {gate_id}")
        artifacts.append(artifact)
        gates.append({"phase": phase, "gate": gate_id, "tag": gate["tag"],
                      "commit": gate["commit"],
                      "evidence": {key: value for key, value in gate["evidence"].items()
                                   if key != "schema"} | {"path": relative}})
    require(seen == set(expected_passed),
            "gate evidence set does not cover the passed catalog gates")

    na_records: list[dict] = []
    seen_na: set[tuple[str, str]] = set()
    for value in getattr(args, "na_record", None) or []:
        phase, gate_id, evidence = parse_gate_evidence(value)
        key = (phase, gate_id)
        require(key in expected_na, f"N/A record {key} is not a catalog N/A gate")
        require(key not in seen_na, f"duplicate N/A record for {gate_id}")
        seen_na.add(key)
        path, relative = resolve_bundle_path(bundle_root, evidence,
                                             f"N/A record {gate_id}")
        artifact = artifact_record(f"gate-na-{gate_id.lower()}", path, relative)
        artifacts.append(artifact)
        na_records.append({"phase": phase, "gate": gate_id, "path": relative,
                           "sha256": artifact["sha256"]})
    require(seen_na == set(expected_na),
            "N/A record set does not cover the catalog N/A gates")

    runs: dict[str, dict] = {}
    for kind, value, workflow, event in (
        ("ci", args.ci_bundle, args.ci_workflow, args.event),
        ("asan", args.asan_bundle, args.asan_workflow, args.event),
        ("g11", args.g11_bundle, args.g11_workflow,
         getattr(args, "g11_event", "workflow_dispatch")),
    ):
        path, relative = resolve_bundle_path(bundle_root, value, f"{kind} bundle")
        artifact = artifact_record(f"{kind}-bundle", path, relative)
        artifacts.append(artifact)
        runs[kind] = {"workflow": workflow, "run_id": getattr(args, f"{kind}_run_id"),
                      "event": event, "ref": args.ref, "bundle_path": relative,
                      "bundle_sha256": artifact["sha256"]}

    hosts: list[dict] = []
    for index, value in enumerate(args.host_report):
        path, relative = resolve_bundle_path(bundle_root, value,
                                             f"host report {index}")
        artifact = artifact_record(f"host-report-{index}", path, relative)
        artifacts.append(artifact)
        report = load_host_report(
            path, candidate_commit=candidate, workflow=args.ci_workflow,
            run_id=args.ci_run_id, event=args.event, ref=args.ref)
        host = report["measurement_host"]
        hosts.append({"os": host["os"], "arch": host["arch"],
                      "runner_label": host["runner_label"],
                      "runner_name": host["runner_name"],
                      "workflow": report["workflow"], "run_id": report["run_id"],
                      "event": report["event"], "ref": report["ref"],
                      "toolchain_manifest_sha256": host["toolchain_manifest_sha256"],
                      "report_path": relative, "report_sha256": artifact["sha256"],
                      "test_ids": report["test_ids"]})

    manifest = {
        "schema": "tc-release-evidence-v2",
        "train": args.train,
        "release": {"version": train["release"]["version"],
                    "tag": train["release"]["tag"]},
        "repository": args.repository,
        "candidate": {
            "commit": candidate,
            "worktree_sha256": sha256_value(args.candidate_worktree, "candidate worktree"),
            "toolchain_manifest_sha256": sha256_value(
                args.candidate_toolchain, "candidate toolchain"),
            "cmake_cache_sha256": sha256_value(args.candidate_cmake_cache,
                                                "candidate CMake cache"),
            "build_artifacts_sha256": sha256_value(args.candidate_build_artifacts,
                                                    "candidate build artifacts"),
            "binary_sha256": artifacts[0]["sha256"],
        },
        "gates": gates,
        "conditional_not_applicable": na_records,
        "runs": runs,
        "host_matrix": hosts,
        "assembly_host": {"os": args.assembly_os, "arch": args.assembly_arch,
                          "runner_label": args.assembly_runner},
        "artifacts": artifacts,
        "created_at": args.created_at or datetime.now(timezone.utc).isoformat(),
    }
    validate_manifest(manifest)
    write_json_atomic(output, manifest)
    return manifest


def verify_artifacts(manifest: dict, bundle_root: Path) -> None:
    for artifact in manifest["artifacts"]:
        try:
            parts = acceptance.relative_path_parts(artifact["path"])
        except acceptance.AcceptanceError as exc:
            raise ReleaseEvidenceError(str(exc)) from exc
        path = bundle_root.joinpath(*parts)
        digest, size = file_identity(path)
        require(digest == artifact["sha256"],
                f"artifact digest mismatch for {artifact['path']}")
        require(size == artifact["size"], f"artifact size mismatch for {artifact['path']}")


def verify_bundle_references(manifest: dict, bundle_root: Path) -> None:
    for kind in ("ci", "asan"):
        relative = manifest["runs"][kind]["bundle_path"]
        try:
            parts = acceptance.relative_path_parts(relative)
        except acceptance.AcceptanceError as exc:
            raise ReleaseEvidenceError(str(exc)) from exc
        path = bundle_root.joinpath(*parts)
        bundle = validate_acceptance_manifest(load_json(path))
        require(bundle["commit"] == manifest["candidate"]["commit"],
                f"{kind} bundle commit differs from release candidate")
        acceptance_bundle.verify_files(path.parent, bundle)


def verify_manifest(args: argparse.Namespace) -> dict:
    manifest_path = args.manifest.resolve()
    bundle_root = args.bundle_root.resolve() if args.bundle_root else manifest_path.parent
    manifest = validate_manifest(load_json(manifest_path))
    catalog = release_catalog.load_catalog(args.catalog)
    train = release_catalog.find_train(catalog, manifest["train"])
    require(train["release"]["tag"] == manifest["release"]["tag"],
            "manifest release tag differs from catalog")
    require(train["release"]["version"] == manifest["release"]["version"],
            "manifest release version differs from catalog")
    if args.repository is not None:
        require(manifest["repository"] == args.repository,
                "manifest repository differs from expected repository")
    if args.candidate_commit is not None:
        require(manifest["candidate"]["commit"] == args.candidate_commit,
                "manifest candidate commit differs from expected commit")
    verify_git_bindings(manifest, catalog, root=args.git_root or ROOT,
                        fetch=args.fetch, require_release_tag=args.require_release_tag)
    verify_artifacts(manifest, bundle_root)
    verify_bundle_references(manifest, bundle_root)
    ci_run = manifest["runs"]["ci"]
    candidate_bundle_path = bundle_root.joinpath(*acceptance.relative_path_parts(
        ci_run["bundle_path"]))
    candidate_bundle = validate_acceptance_manifest(load_json(candidate_bundle_path))
    host_record_ids = {
        record["id"] for record in candidate_bundle["phases"]["ctest"]["records"]
        if record["id"] in acceptance_bundle.HOST_CTEST_IDS
    }
    reported_host_ids = [item for host in manifest["host_matrix"]
                         for item in host["test_ids"]]
    require(len(reported_host_ids) == len(set(reported_host_ids)),
            "measurement host reports contain duplicate test ids")
    require(set(reported_host_ids) == host_record_ids,
            "measurement host test_ids do not match candidate bundle host records")
    for host in manifest["host_matrix"]:
        report_path = bundle_root.joinpath(*acceptance.relative_path_parts(
            host["report_path"]))
        report = load_host_report(
            report_path, candidate_commit=manifest["candidate"]["commit"],
            workflow=ci_run["workflow"], run_id=ci_run["run_id"],
            event=ci_run["event"], ref=ci_run["ref"])
        measurement = report["measurement_host"]
        for field in ("os", "arch", "runner_label", "runner_name",
                      "toolchain_manifest_sha256"):
            require(host[field] == measurement[field],
                    f"host matrix field {field} does not match its report")
        for field in ("workflow", "run_id", "event", "ref"):
            require(host[field] == report[field],
                    f"host matrix provenance {field} does not match its report")
        require(host["test_ids"] == report["test_ids"],
                "host matrix test_ids do not match its report")
    expected_gates = {(phase["version"], gate["id"]): gate
                      for phase in train["phases"] for gate in phase["gates"]}
    for observed in manifest["gates"]:
        key = (observed["phase"], observed["gate"])
        expected = expected_gates[key]
        evidence_path = bundle_root.joinpath(*acceptance.relative_path_parts(
            observed["evidence"]["path"]))
        gate_evidence.verify(
            observed["gate"], evidence_path.parent,
            expected_commit=expected["commit"], expected_tag=expected["tag"],
            repository=manifest["repository"],
            workflow=observed["evidence"]["workflow"],
            run_id=observed["evidence"]["run_id"],
            event=observed["evidence"]["event"], ref=observed["evidence"]["ref"],
            require_attestation=not getattr(args, "no_gate_attestation", False),
            build_dir=getattr(args, "build_dir", None),
            evidence_name=evidence_path.name,
                phase_spec=getattr(args, "gate_phase_spec", None),
                git_root=getattr(args, "git_root", ROOT))
    for observed in manifest["conditional_not_applicable"]:
        evidence_path = bundle_root.joinpath(*acceptance.relative_path_parts(
            observed["path"]))
        release_gate_evidence.validate_na_record(
            load_json(evidence_path), observed["phase"], observed["gate"],
            args.git_root or ROOT)
    ci = manifest["runs"]["ci"]
    if args.workflow is not None:
        require(ci["workflow"] == args.workflow,
                "manifest CI workflow differs from expected workflow")
    if args.ref is not None:
        require(ci["ref"] == args.ref, "manifest CI ref differs from expected ref")
    if not args.no_attestation:
        acceptance_bundle.verify_attestation(
            manifest_path, repo=manifest["repository"],
            workflow=args.attestation_workflow or args.workflow or ci["workflow"],
            ref=args.attestation_ref or args.ref or ci["ref"],
            commit=manifest["candidate"]["commit"])
    return manifest


def _git(root: Path, *arguments: str) -> str:
    result = subprocess.run(["git", *arguments], cwd=root, check=False,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip())
    return result.stdout.decode("utf-8").strip()


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _expect_failure(call, message: str) -> None:
    try:
        call()
    except (ReleaseEvidenceError, release_catalog.ReleaseCatalogError):
        return
    raise ReleaseEvidenceError(message)


def selftest() -> int:
    gate_evidence.selftest()
    (ROOT / ".tmp").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="release-evidence-", dir=ROOT / ".tmp") as temporary:
        root = Path(temporary)
        _git(root, "init", "-q")
        _git(root, "config", "user.email", "selftest@example.invalid")
        _git(root, "config", "user.name", "TC selftest")
        _write(root / "base", "base\n")
        _git(root, "add", ".")
        _git(root, "commit", "-qm", "base")
        gate_commit = _git(root, "rev-parse", "HEAD")
        spec = g17_evidence.g17_contract.validate_phase_spec(
            g17_evidence.load_json(g17_evidence.PHASE_SPEC_PATH))
        spec["status"] = "frozen"
        spec["freeze"]["frozen"] = True
        spec["freeze"]["commit"] = "a" * 40
        gate_tag = next(gate["tag"] for gate in spec["gates"]
                        if gate["id"] == "G17a")
        _git(root, "tag", "-a", gate_tag, "-m", "G17a", gate_commit)
        _write(root / "candidate", "candidate\n")
        _git(root, "add", ".")
        _git(root, "commit", "-qm", "candidate")
        candidate_commit = _git(root, "rev-parse", "HEAD")

        bundle = root / "bundle"
        bundle.mkdir()
        for name in ("candidate.bin", "g11.json", "host.json"):
            _write(bundle / name, name + "\n")
        _write(bundle / "proof.log", "passed\n")
        sample = g17_evidence._sample(spec, "G17a", bundle)
        sample["commit"] = gate_commit
        sample["provenance"]["run_id"] = 21
        sample["provenance"]["ref"] = "refs/heads/tc-0.0.56"
        _write(bundle / "evidence.json", json.dumps(sample))
        evidence_digest = file_identity(bundle / "evidence.json")[0]
        _write(root / "docs" / "gates" / "decision.md", "G17b not started\n")
        na_record = {
            "schema": "tc-gate-na-v1", "version": "0.0.54", "item": "G17b",
            "status": "not_applicable",
            "reason": "conditional scope was not started",
            "counts_as_delivered_capability": False,
            "evidence": ["docs/gates/decision.md"],
        }
        _write(bundle / "na.json", json.dumps(na_record))
        host_report = {
            "schema": "tc-measurement-host-v1", "source_commit": candidate_commit,
            "workflow": ".github/workflows/ci.yml", "run_id": 11,
            "event": "workflow_dispatch", "ref": "refs/heads/tc-0.0.56",
            "measurement_host": {"os": "macOS", "arch": "arm64",
                                 "runner_label": "macos-15",
                                 "runner_name": "macos-release",
                                 "toolchain_manifest_sha256": "b" * 64},
            "test_ids": ["frontend.memory_time"],
        }
        _write(bundle / "host.json", json.dumps(host_report))
        catalog = {
            "schema": "tc-release-catalog-v2", "catalog_revision": 1,
            "trains": [{
                "id": "R2", "status": "active",
                "release": {"version": "0.0.54", "tag": "v0.0.54", "commit": None},
                "phases": [{
                    "version": "0.0.54", "status": "passed", "phase_spec": None,
                    "gates": [
                        {"id": "G17a", "status": "passed",
                         "tag": gate_tag, "commit": gate_commit,
                         "evidence": {
                             "schema": "tc-gate-evidence-ref-v1",
                             "workflow": ".github/workflows/ci.yml",
                             "run_id": 21, "event": "workflow_dispatch",
                             "ref": "refs/heads/tc-0.0.56",
                             "artifact": "gate-g17a-evidence-bundle",
                             "path": "evidence.json",
                             "sha256": evidence_digest,
                         }},
                        {"id": "G17b", "status": "not_applicable",
                         "tag": None, "commit": None, "evidence": None},
                    ],
                }],
            }],
        }
        catalog_path = root / "catalog.json"
        _write(catalog_path, json.dumps(catalog))
        release_catalog.validate_catalog(catalog, root=root)
        bundle_manifest = {
            "schema": 1, "kind": "tc-acceptance-bundle", "commit": candidate_commit,
            "content_identity": {"head": candidate_commit, "worktree": "a" * 64,
                                 "toolchain_sha256": "b" * 64,
                                 "cmake_cache_sha256": "c" * 64,
                                 "build_artifacts_sha256": "d" * 64},
            "phases": {"ctest": {"records": [{"id": "frontend.memory_time", "evidence": {
                "log": "evidence/ctest/host-0/log"}}]}, "gates": {}},
            "files": [],
        }
        for name in ("ci-bundle", "asan-bundle"):
            _write(bundle / name / "manifest.json", json.dumps(bundle_manifest))
        output = bundle / "release-evidence.json"
        args = argparse.Namespace(
            bundle_root=bundle, output=output, catalog=catalog_path, train="R2",
            release_tag="v0.0.54", candidate_commit=candidate_commit,
            candidate_binary=str(bundle / "candidate.bin"),
            gate_evidence=[f"0.0.54:G17a:{bundle / 'evidence.json'}"],
            na_record=[f"0.0.54:G17b:{bundle / 'na.json'}"],
            ci_bundle=str(bundle / "ci-bundle" / "manifest.json"),
            asan_bundle=str(bundle / "asan-bundle" / "manifest.json"),
            g11_bundle=str(bundle / "g11.json"), ci_run_id=11, asan_run_id=12,
            g11_run_id=13, ci_workflow=".github/workflows/ci.yml",
            asan_workflow=".github/workflows/asan.yml",
            g11_workflow=".github/workflows/gdb-evidence.yml",
            event="workflow_dispatch", ref="refs/heads/tc-0.0.56",
            host_report=[str(bundle / "host.json")],
            assembly_os="Linux", assembly_arch="X64",
            assembly_runner="ubuntu-26.04",
            repository="owner/repo", candidate_worktree="a" * 64,
            candidate_toolchain="b" * 64, candidate_cmake_cache="c" * 64,
            candidate_build_artifacts="d" * 64,
            created_at="2026-12-30T00:00:00Z",
        )
        manifest = generate_manifest(args)
        require(len(manifest["conditional_not_applicable"]) == 1 and
                manifest["conditional_not_applicable"][0]["gate"] == "G17b",
                "N/A gate record was not included in release evidence")
        verify_args = argparse.Namespace(
            manifest=output, bundle_root=bundle, catalog=catalog_path,
            repository="owner/repo", candidate_commit=candidate_commit,
            workflow=".github/workflows/ci.yml",
            ref="refs/heads/tc-0.0.56", fetch=False, git_root=root,
            attestation_workflow=None, attestation_ref=None,
            require_release_tag=False, no_attestation=True,
            no_gate_attestation=True, build_dir=None,
            gate_phase_spec=spec,
        )
        verify_manifest(verify_args)

        changed = copy.deepcopy(manifest)
        changed["host_matrix"][0]["report_path"] = \
            changed["gates"][0]["evidence"]["path"]
        _expect_failure(lambda: validate_manifest(changed),
                        "cross-category duplicate evidence path was accepted")
        changed = copy.deepcopy(manifest)
        changed["host_matrix"][0]["test_ids"] = ["not.a.host.test"]
        _write(output, json.dumps(changed))
        _expect_failure(lambda: verify_manifest(verify_args),
                        "host report test_ids drift was accepted")
        _write(output, json.dumps(manifest))
        changed = copy.deepcopy(manifest)
        changed["conditional_not_applicable"] = []
        _write(output, json.dumps(changed))
        _expect_failure(lambda: verify_manifest(verify_args),
                        "missing N/A gate record was accepted")
        _write(output, json.dumps(manifest))

        _expect_failure(lambda: generate_manifest(argparse.Namespace(**{
            **vars(args), "release_tag": "v0.0.53"})),
            "unregistered release tag was accepted")
        changed = copy.deepcopy(manifest)
        changed["candidate"]["commit"] = "0" * 40
        _write(output, json.dumps(changed))
        _expect_failure(lambda: verify_manifest(verify_args),
                        "candidate commit drift was accepted")
        _write(output, json.dumps(manifest))
        changed = copy.deepcopy(manifest)
        changed["gates"] = []
        _write(output, json.dumps(changed))
        _expect_failure(lambda: verify_manifest(verify_args),
                        "empty gate evidence was accepted")
        _write(output, json.dumps(manifest))
        changed = copy.deepcopy(manifest)
        changed["artifacts"][0]["sha256"] = "0" * 64
        _write(output, json.dumps(changed))
        _expect_failure(lambda: verify_manifest(verify_args),
                        "artifact digest drift was accepted")
        _write(output, json.dumps(manifest))
        _write(bundle / "candidate.bin", "tampered\n")
        _expect_failure(lambda: verify_manifest(verify_args),
                        "artifact content tampering was accepted")
        _write(bundle / "candidate.bin", "candidate.bin\n")
        _git(root, "tag", "-d", gate_tag)
        _git(root, "tag", gate_tag, gate_commit)
        _expect_failure(lambda: verify_manifest(verify_args),
                        "lightweight gate tag was accepted")
    print(f"{CASE_ID}: release evidence create/verify and negative mutations passed")
    return 0


def run_gh(arguments: list[str], *, cwd: Path) -> None:
    try:
        result = subprocess.run(["gh", *arguments], cwd=cwd, check=False,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ReleaseEvidenceError(f"cannot run gh {' '.join(arguments)}: {exc}") from exc
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise ReleaseEvidenceError(f"gh {' '.join(arguments)} failed: {detail}")


def collect_manifest(args: argparse.Namespace) -> dict:
    output = args.output_dir.resolve()
    require(not output.exists() or not any(output.iterdir()),
            "release evidence output directory must be new or empty")
    output.mkdir(parents=True, exist_ok=True)
    catalog = release_catalog.load_catalog(args.catalog)
    train = release_catalog.find_train(catalog, args.train)
    require(train["release"]["tag"] == args.release_tag,
            f"train {args.train} does not own release tag {args.release_tag}")

    downloads = (
        ("candidate-acceptance-bundle", output / "candidate-acceptance-bundle", args.ci_run_id),
        ("asan-acceptance-bundle", output / "asan-acceptance-bundle", args.asan_run_id),
        ("gdb-e2e-evidence", output / "gdb-e2e-evidence", args.g11_run_id),
    )
    for name, destination, run_id in downloads:
        run_gh(["run", "download", str(run_id), "--name", name, "--dir", str(destination)],
               cwd=ROOT)

    gate_specs: list[str] = []
    na_specs: list[str] = []
    for phase in train["phases"]:
        for gate in phase["gates"]:
            if gate["status"] == "not_applicable":
                source = ROOT / "docs" / "gates" / \
                    f"TC-{phase['version']}-{gate['id']}-NA.json"
                payload = load_json(source)
                release_gate_evidence.validate_na_record(
                    payload, phase["version"], gate["id"], ROOT)
                destination = output / f"gate-{gate['id'].lower()}-na.json"
                try:
                    acceptance.copy_evidence_file(
                        source.parent, source.name, file_identity(source)[0], destination)
                except (acceptance.AcceptanceError, OSError) as exc:
                    raise ReleaseEvidenceError(
                        f"cannot copy N/A record for {gate['id']}: {exc}") from exc
                na_specs.append(f"{phase['version']}:{gate['id']}:{destination}")
                continue
            require(gate["status"] == "passed" and gate["commit"] is not None,
                    f"gate {gate['id']} is not passed")
            reference = gate.get("evidence")
            require(isinstance(reference, dict),
                    f"gate {gate['id']} lacks an immutable evidence reference")
            destination = output / f"gate-{gate['id'].lower()}"
            run_gh(["run", "download", str(reference["run_id"]),
                    "--name", reference["artifact"],
                    "--dir", str(destination)], cwd=ROOT)
            try:
                evidence = destination.joinpath(
                    *acceptance.relative_path_parts(reference["path"]))
            except acceptance.AcceptanceError as exc:
                raise ReleaseEvidenceError(
                    f"invalid gate evidence path for {gate['id']}: {exc}") from exc
            require(evidence.is_file(), f"gate evidence file missing for {gate['id']}")
            require(file_identity(evidence)[0] == reference["sha256"],
                    f"gate evidence digest drifted for {gate['id']}")
            gate_specs.append(f"{phase['version']}:{gate['id']}:{evidence}")

    candidate_manifest_path = output / "candidate-acceptance-bundle" / "manifest.json"
    candidate_bundle = validate_acceptance_manifest(load_json(candidate_manifest_path))
    acceptance_bundle.verify_files(candidate_manifest_path.parent, candidate_bundle)
    identity = candidate_bundle["content_identity"]
    require(identity["head"] == args.candidate_commit,
            "candidate bundle commit differs from release candidate")
    host_reports = sorted((output / "candidate-acceptance-bundle").glob("host-report-*.json"))
    require(host_reports, "candidate bundle contains no measurement host reports")

    binary = output / "candidate.bin"
    candidate_binary = Path(args.candidate_binary).resolve()
    binary_digest, _ = file_identity(candidate_binary)
    try:
        acceptance.copy_evidence_file(candidate_binary.parent, candidate_binary.name,
                                      binary_digest, binary)
    except (acceptance.AcceptanceError, OSError) as exc:
        raise ReleaseEvidenceError(f"cannot copy candidate binary: {exc}") from exc

    generate_args = argparse.Namespace(
        bundle_root=output, output=output / "release-evidence.json",
        catalog=args.catalog, train=args.train, release_tag=args.release_tag,
        candidate_commit=args.candidate_commit, repository=args.repository,
        candidate_binary=str(binary), candidate_worktree=identity["worktree"],
        candidate_toolchain=identity["toolchain_sha256"],
        candidate_cmake_cache=identity["cmake_cache_sha256"],
        candidate_build_artifacts=identity["build_artifacts_sha256"],
        gate_evidence=gate_specs,
        na_record=na_specs,
        ci_bundle=str(candidate_manifest_path),
        asan_bundle=str(output / "asan-acceptance-bundle" / "manifest.json"),
        g11_bundle=str(output / "gdb-e2e-evidence" / "result.json"),
        ci_run_id=args.ci_run_id, asan_run_id=args.asan_run_id, g11_run_id=args.g11_run_id,
        ci_workflow=".github/workflows/ci.yml",
        asan_workflow=".github/workflows/asan.yml",
        g11_workflow=".github/workflows/gdb-evidence.yml",
        event="workflow_dispatch", ref=args.ref,
        g11_event="workflow_dispatch",
        host_report=[str(path) for path in host_reports],
        assembly_os=args.assembly_os, assembly_arch=args.assembly_arch,
        assembly_runner=args.assembly_runner,
        created_at=args.created_at,
    )
    asan_manifest_path = output / "asan-acceptance-bundle" / "manifest.json"
    asan_manifest = validate_acceptance_manifest(load_json(asan_manifest_path))
    require(asan_manifest["commit"] == args.candidate_commit,
            "ASan bundle commit differs from release candidate")
    acceptance_bundle.verify_files(asan_manifest_path.parent, asan_manifest)
    return generate_manifest(generate_args)


def validate_acceptance_manifest(payload: object) -> dict:
    manifest = exact_fields(payload, {"schema", "kind", "commit", "content_identity",
                                      "phases", "files"}, "candidate bundle manifest")
    require(manifest["schema"] == 1 and manifest["kind"] == "tc-acceptance-bundle",
            "unsupported candidate bundle manifest")
    commit_value(manifest["commit"], "candidate bundle commit")
    identity = exact_fields(manifest["content_identity"], {
        "head", "worktree", "toolchain_sha256", "cmake_cache_sha256",
        "build_artifacts_sha256",
    }, "candidate bundle content identity")
    require(identity["head"] == manifest["commit"],
            "candidate bundle identity commit mismatch")
    commit_value(identity["head"], "candidate bundle head")
    for key in ("worktree", "toolchain_sha256", "cmake_cache_sha256",
                "build_artifacts_sha256"):
        sha256_value(identity[key], f"candidate bundle {key}")
    phases = manifest["phases"]
    require(isinstance(phases, dict) and {"ctest", "gates"} <= set(phases) and
            set(phases) <= {"ctest", "gates", "closeout"},
            "candidate bundle phases are invalid")
    require(isinstance(phases["ctest"], dict) and isinstance(phases["gates"], dict),
            "candidate bundle phases are invalid")
    records = phases["ctest"].get("records")
    require(isinstance(records, list) and bool(records),
            "candidate bundle ctest records are missing")
    return manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    generate = commands.add_parser("generate")
    generate.add_argument("--bundle-root", type=Path, required=True)
    generate.add_argument("--output", type=Path, required=True)
    generate.add_argument("--catalog", type=Path, default=CATALOG_PATH)
    generate.add_argument("--train", required=True)
    generate.add_argument("--release-tag", required=True)
    generate.add_argument("--candidate-commit", required=True)
    generate.add_argument("--repository", required=True)
    generate.add_argument("--candidate-binary", required=True)
    generate.add_argument("--candidate-worktree", required=True)
    generate.add_argument("--candidate-toolchain", required=True)
    generate.add_argument("--candidate-cmake-cache", required=True)
    generate.add_argument("--candidate-build-artifacts", required=True)
    generate.add_argument("--gate-evidence", action="append", required=True)
    generate.add_argument("--na-record", action="append", default=[])
    generate.add_argument("--ci-bundle", required=True)
    generate.add_argument("--asan-bundle", required=True)
    generate.add_argument("--g11-bundle", required=True)
    generate.add_argument("--ci-run-id", type=int, required=True)
    generate.add_argument("--asan-run-id", type=int, required=True)
    generate.add_argument("--g11-run-id", type=int, required=True)
    generate.add_argument("--ci-workflow", default=".github/workflows/ci.yml")
    generate.add_argument("--asan-workflow", default=".github/workflows/asan.yml")
    generate.add_argument("--g11-workflow", default=".github/workflows/gdb-evidence.yml")
    generate.add_argument("--event", choices=("push", "workflow_dispatch"),
                          default="workflow_dispatch")
    generate.add_argument("--g11-event", choices=("push", "workflow_dispatch"),
                          default="workflow_dispatch")
    generate.add_argument("--ref", required=True)
    generate.add_argument("--host-report", action="append", required=True)
    generate.add_argument("--assembly-os", required=True)
    generate.add_argument("--assembly-arch", required=True)
    generate.add_argument("--assembly-runner", required=True)
    generate.add_argument("--created-at")

    verify = commands.add_parser("verify")
    verify.add_argument("--manifest", type=Path, required=True)
    verify.add_argument("--bundle-root", type=Path)
    verify.add_argument("--catalog", type=Path, default=CATALOG_PATH)
    verify.add_argument("--repository")
    verify.add_argument("--candidate-commit")
    verify.add_argument("--workflow")
    verify.add_argument("--ref")
    verify.add_argument("--attestation-workflow")
    verify.add_argument("--attestation-ref")
    verify.add_argument("--git-root", type=Path)
    verify.add_argument("--fetch", action="store_true")
    verify.add_argument("--require-release-tag", action="store_true")
    verify.add_argument("--no-attestation", action="store_true")
    verify.add_argument("--no-gate-attestation", action="store_true")
    verify.add_argument("--build-dir", type=Path)

    collect = commands.add_parser("collect")
    collect.add_argument("--output-dir", type=Path, required=True)
    collect.add_argument("--catalog", type=Path, default=CATALOG_PATH)
    collect.add_argument("--train", required=True)
    collect.add_argument("--release-tag", required=True)
    collect.add_argument("--candidate-commit", required=True)
    collect.add_argument("--candidate-binary", type=Path, required=True)
    collect.add_argument("--repository", required=True)
    collect.add_argument("--ci-run-id", type=int, required=True)
    collect.add_argument("--asan-run-id", type=int, required=True)
    collect.add_argument("--g11-run-id", type=int, required=True)
    collect.add_argument("--ref", required=True)
    collect.add_argument("--assembly-os", default="Linux")
    collect.add_argument("--assembly-arch", default="X64")
    collect.add_argument("--assembly-runner", default="ubuntu-26.04")
    collect.add_argument("--created-at")

    commands.add_parser("selftest")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "selftest":
            return selftest()
        if args.command == "generate":
            result = generate_manifest(args)
        elif args.command == "collect":
            result = collect_manifest(args)
        else:
            result = verify_manifest(args)
        print(json.dumps({"schema": result["schema"], "train": result["train"],
                          "release_tag": result["release"]["tag"],
                          "candidate": result["candidate"]["commit"]},
                         sort_keys=True, separators=(",", ":")))
        return 0
    except (ReleaseEvidenceError, release_catalog.ReleaseCatalogError,
            acceptance.AcceptanceError, acceptance_bundle.BundleError, OSError) as exc:
        print(f"{CASE_ID}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
