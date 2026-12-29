#!/usr/bin/env python3
"""Create and validate the fail-closed G16c evidence bundle."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import acceptance  # noqa: E402
import acceptance_bundle  # noqa: E402
import review_evidence_check  # noqa: E402

import frontend_performance_baseline as baseline
import frontend_performance_contract as contract
import frontend_performance_reports as reports
import frontend_performance_thresholds as thresholds

ROOT = Path(__file__).resolve().parents[2]
PHASE_SPEC = ROOT / "docs/plans/TC-PhaseSpec-0.0.53.json"
MANIFEST = ROOT / "tests/fixtures/frontend_performance/manifest.json"
SCHEMA = ROOT / "docs/gates/schemas/g16c-evidence.schema.json"
PHASES = ("B0", "B1", "B2", "B3", "Bfc")
REPORT_KINDS = ("deterministic_core", "observational_full")
TAG_RE = re.compile(r"gate-v0\.0\.53-g16c(?:-corrective-[1-9][0-9]*)?\Z")
G16C_HOST_INCLUDE = r"^frontend\.performance_(scale|time|final|source_files)$"
ASAN_TESTS = {
    "toolchain.frontend_performance_contract",
    "toolchain.frontend_performance_fixtures",
    "toolchain.frontend_performance_evidence",
    "frontend.performance_unit", "frontend.unit", "sem.unit", "ct.unit",
    "ir.unit", "aot.unit", "oom.unit", "frontend.memory_lifecycle",
    "adversarial.frontend_performance", "adversarial.frontend_local_index",
    "adversarial.frontend_member_index", "adversarial.frontend_source_file",
}


class EvidenceError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path) -> str:
    try:
        return sha256_bytes(path.read_bytes())
    except OSError as exc:
        raise EvidenceError(f"cannot hash {path}: {exc}") from exc


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def write_json(path: Path, payload: object) -> str:
    data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    atomic_write(path, data)
    return sha256_bytes(data)


def copy_artifact(source: Path, target: Path) -> str:
    require(source.is_file() and not source.is_symlink(), f"invalid artifact: {source}")
    data = source.read_bytes()
    require(bool(data), f"empty artifact: {source}")
    atomic_write(target, data)
    return sha256_bytes(data)


def evidence_file(root: Path, relative: str, label: str) -> Path:
    try:
        safe = contract.safe_relative(relative, label)
    except contract.ContractError as exc:
        raise EvidenceError(str(exc)) from exc
    path = root.joinpath(*safe.split("/"))
    require(path.is_file() and not path.is_symlink(), f"missing {label}: {path}")
    return path


def git_output(arguments: list[str]) -> str:
    result = subprocess.run(["git", *arguments], cwd=ROOT, text=True,
                            capture_output=True, check=False)
    require(result.returncode == 0, f"git {' '.join(arguments)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def committed_source_tree_sha256(commit: str) -> str:
    contract.commit(commit, "evidence commit")
    paths = git_output(["ls-tree", "-r", "--name-only", commit, "--",
                        "CMakeLists.txt", "src", "tests/CMakeLists.txt"]).splitlines()
    selected = ["CMakeLists.txt", "src/CMakeLists.txt", "tests/CMakeLists.txt"]
    selected += sorted(
        path for path in paths
        if path.startswith("src/") and
        (Path(path).suffix in {".c", ".h", ".S"} or
         Path(path).name == "CMakeLists.txt"))
    digest = hashlib.sha256()
    for path in selected:
        data = subprocess.run(["git", "show", f"{commit}:{path}"], cwd=ROOT,
                              capture_output=True, check=False)
        require(data.returncode == 0, f"cannot read committed source {path}")
        digest.update(path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(data.stdout)
        digest.update(b"\0")
    return digest.hexdigest()


def annotated_tag_commit(tag: str) -> str:
    require(isinstance(tag, str) and TAG_RE.fullmatch(tag) is not None,
            "invalid G16c rollback tag")
    require(git_output(["cat-file", "-t", tag]) == "tag",
            "rollback tag must be annotated")
    return git_output(["rev-parse", f"{tag}^{{commit}}"])


def validate_build(build_dir: Path, *, stats: bool) -> None:
    require(baseline.cmake_value(build_dir, "CMAKE_BUILD_TYPE") == "Release",
            f"{build_dir}: evidence requires Release")
    require((baseline.cmake_value(build_dir, "TC_FRONTEND_MEMORY_STATS") == "ON") is stats,
            f"{build_dir}: evidence statistics mode mismatch")
    require((build_dir / "src/driver/tc-aot").is_file(),
            f"{build_dir}: tc-aot is missing")


def report_source(reports_dir: Path, phase: str, kind: str, fixture_id: str,
                  phase_spec: dict) -> Path:
    if phase == "B0":
        key = "deterministic" if kind == "deterministic_core" else "observational"
        return ROOT / phase_spec["measurement"]["baseline_reports"][fixture_id][key]["path"]
    return reports_dir / phase / kind / reports.report_name(fixture_id, kind)


def validate_schema(payload: dict) -> None:
    schema = contract.load_json(SCHEMA)
    try:
        review_evidence_check.validate(payload, schema)
    except review_evidence_check.EvidenceError as exc:
        raise EvidenceError(str(exc)) from exc


def artifact_ref(root: Path, path: Path) -> dict:
    return {"path": path.relative_to(root).as_posix(), "sha256": file_sha256(path)}


def copy_provenance(args: argparse.Namespace, output_dir: Path, phase_spec: dict,
                    fixtures: dict, commit: str) -> tuple[dict, str, str]:
    directory = output_dir / "provenance"
    copy_artifact(PHASE_SPEC, directory / "TC-PhaseSpec-0.0.53.json")
    copy_artifact(MANIFEST, directory / "fixture-manifest.json")
    copy_artifact(ROOT / "tests/tools/frontend_performance_fixtures.py",
                  directory / "frontend_performance_fixtures.py")
    for name, path in contract.SCHEMAS.items():
        copy_artifact(path, directory / "schemas" / f"{name}.json")
    toolchain_hash = copy_artifact(args.build_dir / "tc-toolchain.json",
                                   directory / "tc-toolchain.json")
    candidate_hash = copy_artifact(args.build_dir / "src/driver/tc-aot",
                                   directory / "candidate.bin")
    time_hash = copy_artifact(args.time_build_dir / "src/driver/tc-aot",
                              directory / "candidate-time.bin")
    baseline_hashes = {}
    for kind, key in (("deterministic_core", "deterministic"),
                      ("observational_full", "observational")):
        hashes = set()
        for fixture_id in fixtures:
            reference = phase_spec["measurement"]["baseline_reports"][fixture_id][key]
            report = contract.load_json(ROOT / reference["path"])
            hashes.add(report["build"]["binary_sha256"])
        require(len(hashes) == 1, f"B0 {kind} reports do not share one binary identity")
        baseline_hashes[kind] = hashes.pop()
    baseline_hash = baseline_hashes["deterministic_core"]
    baseline_time_hash = baseline_hashes["observational_full"]
    write_json(directory / "baseline-binary.sha256",
               {"schema": "tc-g16c-baseline-binary-v1", "sha256": baseline_hash})
    write_json(directory / "baseline-time-binary.sha256",
               {"schema": "tc-g16c-baseline-binary-v1",
                "sha256": baseline_time_hash})
    provenance = {
        "phase_spec_schema_sha256": file_sha256(contract.SCHEMAS["phase_spec"]),
        "performance_report_schema_sha256": file_sha256(
            contract.SCHEMAS["performance_report"]),
        "fixture_manifest_sha256": file_sha256(MANIFEST),
        "fixture_manifest_schema_sha256": file_sha256(
            contract.SCHEMAS["fixture_manifest"]),
        "fixture_generator_sha256": file_sha256(
            ROOT / "tests/tools/frontend_performance_fixtures.py"),
        "gate_evidence_schema_sha256": file_sha256(SCHEMA),
        "toolchain_manifest_sha256": toolchain_hash,
        "measurement_script_sha256": file_sha256(
            ROOT / "tests/tools/frontend_performance_baseline.py"),
        "baseline_binary_sha256": baseline_hash,
        "candidate_binary_sha256": candidate_hash,
        "source_tree_sha256": baseline.source_tree_sha256(),
        "validator_sha256": file_sha256(Path(__file__)),
        "toolchain_manifest_path": "provenance/tc-toolchain.json",
        "candidate_binary_path": "provenance/candidate.bin",
        "worktree_dirty": bool(git_output(["status", "--porcelain"])),
    }
    write_json(directory / "identity.json", {
        "schema": "tc-g16c-provenance-v1", "commit": commit,
        "time_binary_sha256": time_hash,
        "baseline_time_binary_sha256": baseline_time_hash, **provenance,
    })
    return provenance, candidate_hash, time_hash


def copy_measurements(args: argparse.Namespace, output_dir: Path,
                      phase_spec: dict, fixtures: dict, manifest_hash: str,
                      commit: str, provenance: dict, candidate_hash: str,
                      time_hash: str) -> tuple[list[dict], list[dict], dict]:
    measurements = []
    threshold_results = {}
    loaded = {}
    for phase in PHASES:
        for kind in REPORT_KINDS:
            for fixture_id in sorted(fixtures):
                source = report_source(args.reports_dir, phase, kind, fixture_id,
                                       phase_spec)
                report = contract.validate_report(contract.load_json(source), fixtures,
                                                  manifest_hash)
                require(report["phase"] == phase and
                        report["fixture_id"] == fixture_id and
                        report["report_kind"] == kind,
                        f"measurement identity mismatch: {source}")
                expected_commit = phase_spec["freeze"]["commit"] if phase == "B0" else commit
                require(report["build"]["commit"] == expected_commit,
                        f"measurement commit mismatch: {source}")
                require(report["build"]["toolchain_manifest_sha256"] ==
                        provenance["toolchain_manifest_sha256"],
                        f"measurement toolchain mismatch: {source}")
                require(report["build"]["measurement_script_sha256"] ==
                        provenance["measurement_script_sha256"],
                        f"measurement script mismatch: {source}")
                require(report["fixture_manifest_sha256"] == manifest_hash,
                        f"measurement fixture manifest mismatch: {source}")
                if phase == "B0":
                    identity = contract.load_json(output_dir / "provenance/identity.json")
                    if kind == "deterministic_core":
                        binary_hash = provenance["baseline_binary_sha256"]
                        binary_path = "provenance/baseline-binary.sha256"
                        contract.validate_b0_model(report)
                    else:
                        binary_hash = identity["baseline_time_binary_sha256"]
                        binary_path = "provenance/baseline-time-binary.sha256"
                else:
                    require(report["build"]["source_tree_sha256"] ==
                            provenance["source_tree_sha256"],
                            f"measurement source tree mismatch: {source}")
                    require(args.allow_dirty or report["build"]["worktree_dirty"] is False,
                            f"candidate measurement used a dirty worktree: {source}")
                    if kind == "deterministic_core":
                        binary_hash = candidate_hash
                        binary_path = "provenance/candidate.bin"
                    else:
                        binary_hash = time_hash
                        binary_path = "provenance/candidate-time.bin"
                require(report["build"]["binary_sha256"] == binary_hash,
                        f"measurement binary mismatch: {source}")
                target = output_dir / "evidence/measurements" / phase / kind / \
                    reports.report_name(fixture_id, kind)
                digest = copy_artifact(source, target)
                descriptor = {
                    "phase": phase, "fixture_id": fixture_id,
                    "profile": report["build"]["profile"], "report_kind": kind,
                    "path": target.relative_to(output_dir).as_posix(),
                    "sha256": digest, "report_schema": "tc-frontend-performance-v1",
                    "commit": expected_commit,
                    "source_tree_sha256": report["build"]["source_tree_sha256"],
                    "binary_path": binary_path, "binary_sha256": binary_hash,
                    "raw_sample_count": report["sampling"]["repeats"],
                }
                measurements.append(descriptor)
                loaded[(phase, kind, fixture_id)] = (target, report)
                b0 = None
                if phase == "Bfc" and fixture_id == "FP-SMALL":
                    key = "deterministic" if kind == "deterministic_core" else "observational"
                    b0 = contract.load_json(ROOT / phase_spec["measurement"]
                                            ["baseline_reports"][fixture_id][key]["path"])
                for result in thresholds.evaluate(report, phase_spec, target, b0):
                    require(result["id"] not in threshold_results,
                            f"duplicate threshold {result['id']}")
                    result["evidence"]["path"] = target.relative_to(output_dir).as_posix()
                    threshold_results[result["id"]] = result
    expected_thresholds = set(phase_spec["metrics"]["frozen_thresholds"]["G16c"])
    require(set(threshold_results) == expected_thresholds,
            f"threshold set differs: {sorted(expected_thresholds - set(threshold_results))}")
    thresholds.require_all_pass(list(threshold_results.values()))
    return measurements, [threshold_results[key] for key in sorted(threshold_results)], loaded


def measurement_host_matrix(loaded: dict, phase_spec: dict) -> dict:
    expected = phase_spec["measurement"]["host_matrix"]
    observed = set()
    for (_, _, _), (_, report) in loaded.items():
        build = report["build"]
        observed.add((build["host_arch"], build["host_bitness"], build["os"]))
    require(len(observed) == 1, "measurement host matrix is inconsistent")
    host_arch, bitness, os_name = observed.pop()
    require(host_arch == expected["host_arch"] and
            bitness == expected["bitness"] and os_name == expected["os"],
            "measurement host matrix differs from PhaseSpec")
    return dict(expected)


def acceptance_report_dir(args: argparse.Namespace, phase: str) -> Path:
    if args.acceptance_dir is not None:
        return args.acceptance_dir.resolve()
    return getattr(args, f"{phase}_report_dir").resolve()


def validate_host_acceptance(host: dict, build_dir: Path, commit: str) -> None:
    identity = host["identity"]
    require(identity.get("schema") == acceptance.SCHEMA,
            "host ctest: unsupported acceptance identity schema")
    require(identity.get("head") == commit,
            "host ctest: acceptance commit does not match evidence commit")
    require(identity.get("worktree") == acceptance.worktree_fingerprint(),
            "host ctest: acceptance worktree identity does not match")
    require(identity.get("phase") == "ctest", "host ctest: acceptance phase is not ctest")
    require(identity.get("shard_count") == 1, "host ctest: expected exactly one shard")
    require(identity.get("evidence_shards") == 0,
            "host ctest: evidence shards are not valid for host-only tests")
    require(identity.get("base") is None, "host ctest: unexpected base revision")
    require(identity.get("selection") == {
        "include": [G16C_HOST_INCLUDE], "exclude": [], "labels": [],
    }, "host ctest: selection is not the isolated G16c host-only test set")
    build_dir = build_dir.resolve()
    expected_identity = {
        "toolchain_sha256": acceptance_bundle.sha256_file(build_dir / "tc-toolchain.json"),
        "cmake_cache_sha256": acceptance_bundle.sha256_file(build_dir / "CMakeCache.txt"),
        "build_artifacts_sha256": acceptance.build_fingerprint(build_dir),
    }
    for field, expected in expected_identity.items():
        require(identity.get(field) == expected,
                f"host ctest: {field} does not match the macOS build artifact")


def discover_acceptance(args: argparse.Namespace,
                        commit: str) -> tuple[dict[str, dict], dict | None]:
    discovered = {}
    content = None
    for phase in ("ctest", "gates", "closeout"):
        value = acceptance_bundle.discover_phase(acceptance_report_dir(args, phase),
                                                 phase)
        identity = value["identity"]
        require(identity.get("head") == commit,
                f"{phase}: acceptance commit does not match evidence commit")
        current = acceptance_bundle.content_identity(identity)
        if content is None:
            content = current
        else:
            require(current == content, f"{phase}: acceptance content identity differs")
        discovered[phase] = value
    host = None
    if args.host_ctest_report_dir is not None:
        host = acceptance_bundle.discover_phase(args.host_ctest_report_dir.resolve(),
                                                "ctest")
        validate_host_acceptance(host, args.build_dir, commit)
        host_ids = {record["id"] for record in host["records"]}
        require(host_ids == set(acceptance_bundle.G16C_HOST_CTEST_IDS),
                "host ctest: expected the complete host-only test set")
        core_ids = {record["id"] for record in discovered["ctest"]["records"]}
        require(not (host_ids & core_ids),
                "host ctest: host-only tests duplicate core ctest evidence")
    return discovered, host


def test_command(record: dict) -> str:
    command = record.get("command")
    if isinstance(command, list) and command and all(isinstance(item, str) for item in command):
        return " ".join(command)
    if isinstance(command, str) and command:
        return command
    return f"ctest -R '^{re.escape(record['id'])}$' --output-on-failure"


def copy_acceptance(args: argparse.Namespace, output_dir: Path, commit: str,
                    discovered: dict[str, dict],
                    host_ctest: dict | None = None) -> tuple[list[dict], dict, list[dict]]:
    tests = []
    artifacts = []
    record_index = {}
    for phase in ("ctest", "gates"):
        source_dir = acceptance_report_dir(args, phase)
        if phase == "ctest" and host_ctest is not None:
            copied = acceptance_bundle.copy_evidence(
                discovered[phase]["records"], source_dir, output_dir, phase)
            copied += acceptance_bundle.copy_evidence(
                host_ctest["records"], args.host_ctest_report_dir.resolve(),
                output_dir, phase, namespace="host")
        else:
            copied = acceptance_bundle.copy_evidence(
                discovered[phase]["records"], source_dir, output_dir, phase)
        require(len({record["id"] for record in copied}) == len(copied),
                f"{phase}: duplicate acceptance record")
        for record in copied:
            evidence = record["evidence"]
            if "junit" in evidence:
                path, digest = evidence["junit"], evidence["junit_sha256"]
            else:
                path, digest = evidence["log"], evidence["log_sha256"]
            require(record["status"] == acceptance.PASSED,
                    f"{phase}/{record['id']}: non-passing acceptance record")
            tests.append({"name": record["id"], "command": test_command(record),
                          "result": "pass", "evidence": path, "sha256": digest})
            record_index[record["id"]] = {"path": path, "sha256": digest}
        summary = {
            "schema": "tc-g16c-test-summary-v1", "phase": phase, "commit": commit,
            "records": [{"id": record["id"], "kind": record["kind"],
                         "status": record["status"], "evidence": record["evidence"]}
                        for record in copied],
        }
        summary_path = output_dir / "evidence/tests" / f"{phase}.json"
        summary_hash = write_json(summary_path, summary)
        summary_name = "ctest.full_regression" if phase == "ctest" else \
            "ctest.adversarial"
        summary_reference = {"path": summary_path.relative_to(output_dir).as_posix(),
                             "sha256": summary_hash}
        tests.append({"name": summary_name, "command": f"acceptance phase {phase}",
                      "result": "pass", "evidence": summary_reference["path"],
                      "sha256": summary_reference["sha256"]})
        record_index[summary_name] = summary_reference
        artifacts.append(artifact_ref(output_dir, summary_path))

    closeout_records = acceptance_bundle.copy_evidence(
        discovered["closeout"]["records"], acceptance_report_dir(args, "closeout"),
        output_dir, "closeout")
    require(len(closeout_records) == 51, "closeout must contain exactly 51 records")
    require(all(record["status"] == acceptance.PASSED for record in closeout_records),
            "closeout contains non-passing records")
    closeout = {
        "schema": "tc-g16c-closeout-v1", "commit": commit,
        "records": [{"id": record["id"], "status": record["status"],
                     "evidence": record["evidence"]} for record in closeout_records],
    }
    closeout_path = output_dir / "evidence/closeout.json"
    closeout_hash = write_json(closeout_path, closeout)
    closeout_reference = {"path": closeout_path.relative_to(output_dir).as_posix(),
                          "sha256": closeout_hash}
    tests.append({"name": "closeout", "command": "python3 tests/closeout.py",
                  "result": "pass", "evidence": closeout_reference["path"],
                  "sha256": closeout_reference["sha256"]})
    record_index["closeout"] = closeout_reference
    artifacts.append(artifact_ref(output_dir, closeout_path))
    return tests, record_index, artifacts


def copy_mutations(args: argparse.Namespace, output_dir: Path,
                   phase_spec: dict, commit: str) -> tuple[list[dict], list[dict]]:
    summary_path = args.mutations_dir / "mutations.json"
    summary = contract.load_json(summary_path)
    require(summary.get("schema") == "tc-g16c-mutations-v1" and
            summary.get("result") == "pass" and summary.get("commit") == commit,
            "invalid mutation summary")
    expected = [item["id"] for item in phase_spec["adversarial_mutations"]]
    records = summary.get("mutations")
    require(isinstance(records, list) and [item.get("id") for item in records] == expected,
            "mutation set differs from PhaseSpec")
    mutations = []
    artifacts = []
    for item in records:
        require(item.get("killed") is True, f"{item['id']}: mutation was not killed")
        source = evidence_file(args.mutations_dir, item["evidence"],
                               f"{item['id']} evidence")
        require(file_sha256(source) == item["sha256"], f"{item['id']}: evidence hash drifted")
        payload = contract.load_json(source)
        require(payload.get("schema") == "tc-g16c-mutation-v1" and
                payload.get("id") == item["id"] and payload.get("killed") is True and
                payload.get("expected_failure") == item["expected_failure"],
                f"{item['id']}: mutation evidence identity drifted")
        target = output_dir / "evidence/mutations" / f"{item['id']}.json"
        digest = copy_artifact(source, target)
        mutations.append({"id": item["id"], "target": item["target"],
                          "test": item["test"],
                          "expected_failure": item["expected_failure"],
                          "killed": True,
                          "evidence": target.relative_to(output_dir).as_posix(),
                          "sha256": digest})
        artifacts.append(artifact_ref(output_dir, target))
    return mutations, artifacts


def copy_conditional(output_dir: Path, phase_spec: dict,
                     loaded: dict) -> tuple[list[dict], list[dict]]:
    item = phase_spec["conditional_items"][0]
    require(item["id"] == "streaming_lexer", "unexpected conditional item")
    references = []
    for fixture_id in ("FP-COMMENT-05", "FP-COMMENT-40"):
        path, _ = loaded[("B0", "deterministic_core", fixture_id)]
        references.append(artifact_ref(output_dir, path))
    payload = {
        "schema": "tc-g16c-conditional-v1", "id": "streaming_lexer",
        "status": "not_applicable", "reason": item["not_started_record"],
        "counts_as_delivered_capability": False, "evidence": references,
    }
    path = output_dir / "evidence/conditional/streaming-lexer.json"
    digest = write_json(path, payload)
    return ([{"id": "streaming_lexer", "status": "not_applicable",
              "evidence": path.relative_to(output_dir).as_posix(), "sha256": digest}],
            [artifact_ref(output_dir, path)])


def copy_asan(args: argparse.Namespace, output_dir: Path) -> tuple[dict, dict, list[dict]]:
    require(args.asan_log is not None and args.asan_junit is not None,
            "ASan/UBSan log and JUnit evidence are required")
    log_source = args.asan_log
    junit_source = args.asan_junit
    require(log_source.is_file() and not log_source.is_symlink() and
            log_source.stat().st_size > 0, "invalid ASan/UBSan log")
    log_text = log_source.read_text(encoding="utf-8", errors="replace")
    require("100% tests passed" in log_text and "***Failed" not in log_text and
            "ERROR: AddressSanitizer" not in log_text and
            "runtime error:" not in log_text,
            "ASan/UBSan log does not record a clean passing run")
    for name in sorted(ASAN_TESTS):
        require(re.search(rf"\bTest\s+#\d+:\s+{re.escape(name)}\b", log_text) is not None,
                f"ASan/UBSan log is missing {name}")
    actual = validate_junit(junit_source)
    require(actual == ASAN_TESTS, "ASan/UBSan JUnit test set differs")
    target_dir = output_dir / "evidence/asan"
    log_target = target_dir / "ctest.log"
    junit_target = target_dir / "junit.xml"
    log_hash = copy_artifact(log_source, log_target)
    junit_hash = copy_artifact(junit_source, junit_target)
    manifest = args.asan_build_dir / "tc-toolchain.json"
    manifest_hash = copy_artifact(manifest, target_dir / "tc-toolchain.json")
    cache = args.asan_build_dir / "CMakeCache.txt"
    cache_hash = copy_artifact(cache, target_dir / "CMakeCache.txt")
    identity = {
        "schema": "tc-g16c-asan-v1",
        "tests": sorted(ASAN_TESTS),
        "toolchain_manifest_sha256": manifest_hash,
        "cmake_cache_sha256": cache_hash,
        "log_sha256": log_hash,
        "junit_sha256": junit_hash,
    }
    identity_target = target_dir / "identity.json"
    identity_hash = write_json(identity_target, identity)
    test = {"name": "ctest.asan_ubsan",
            "command": "ctest --test-dir .tmp/build-asan --output-on-failure",
            "result": "pass", "evidence": junit_target.relative_to(output_dir).as_posix(),
            "sha256": junit_hash}
    reference = {"path": identity_target.relative_to(output_dir).as_posix(),
                 "sha256": identity_hash}
    artifacts = [artifact_ref(output_dir, log_target),
                 artifact_ref(output_dir, junit_target),
                 artifact_ref(output_dir, target_dir / "tc-toolchain.json"),
                 artifact_ref(output_dir, target_dir / "CMakeCache.txt"),
                 artifact_ref(output_dir, identity_target)]
    return test, reference, artifacts


def copy_final(args: argparse.Namespace, output_dir: Path, commit: str,
               fixtures: dict, threshold_results: list[dict]) -> list[dict]:
    source = args.reports_dir / "Bfc" / "final.json"
    payload = contract.load_json(source)
    require(payload.get("schema") == "tc-frontend-performance-final-v1" and
            payload.get("phase") == "Bfc" and payload.get("commit") == commit and
            payload.get("result") == "pass", "invalid Bfc final report")
    require([item.get("id") for item in payload.get("fixtures", [])] == sorted(fixtures),
            "Bfc final fixture set differs")
    require(len(payload.get("pairs", [])) == len(fixtures),
            "Bfc final pair set is incomplete")
    require({item.get("category") for item in payload.get("fits", [])} ==
            {"TOP", "FUN", "STRUCT", "CALL", "CTLOCAL", "SWITCH", "LONGID",
             "COMMENT", "IMPORT"}, "Bfc scale fit categories are incomplete")
    expected = {item["id"]: item for item in threshold_results
                if item["phase"] == "Bfc"}
    observed = {item["id"]: item for item in payload.get("threshold_results", [])}
    require(set(observed) == set(expected), "Bfc final threshold set differs")
    for key in expected:
        require(observed[key]["result"] == expected[key]["result"] and
                observed[key]["observed"] == expected[key]["observed"],
                f"Bfc final threshold drifted: {key}")
    copy_artifact(source, output_dir / "evidence/final-source.json")
    for fixture in payload["fixtures"]:
        fixture_id = fixture["id"]
        for kind, key in (("deterministic_core", "deterministic"),
                          ("observational_full", "observational")):
            measured = output_dir / "evidence/measurements/Bfc" / kind / \
                reports.report_name(fixture_id, kind)
            fixture[key] = {"path": measured.relative_to(output_dir).as_posix(),
                            "sha256": file_sha256(measured)}
    for result in payload["threshold_results"]:
        measured = output_dir / "evidence/measurements/Bfc" / \
            result["evidence"]["path"].split("/")[-2] / \
            Path(result["evidence"]["path"]).name
        result["evidence"] = {"path": measured.relative_to(output_dir).as_posix(),
                              "sha256": file_sha256(measured)}
    target = output_dir / "evidence/final.json"
    write_json(target, payload)
    return [artifact_ref(output_dir, target)]


AC_TEST_MAP = {
    "G16c-AC01": ["toolchain.frontend_performance_contract",
                  "toolchain.frontend_performance_fixtures"],
    "G16c-AC02": ["frontend.performance_unit", "sem.unit",
                  "adversarial.frontend_member_index"],
    "G16c-AC03": ["frontend.performance_unit", "sem.unit", "ir.unit",
                  "adversarial.frontend_local_index"],
    "G16c-AC04": ["frontend.performance_unit", "ct.unit", "ir.unit",
                  "adversarial.frontend_member_index"],
    "G16c-AC05": ["frontend.performance_source_files",
                  "toolchain.frontend_performance_fixtures",
                  "adversarial.frontend_source_file"],
    "G16c-AC06": ["frontend.performance_scale", "frontend.performance_final"],
    "G16c-AC07": ["frontend.performance_scale", "frontend.performance_final"],
    "G16c-AC08": ["frontend.performance_time", "frontend.performance_final"],
    "G16c-AC09": ["ctest.full_regression", "determinism.s1", "t2.debug",
                  "vm.gdb.semantics", "ctest.asan_ubsan"],
    "G16c-AC10": ["adversarial.frontend_performance",
                  "adversarial.frontend_performance_mutations"],
    "G16c-AC11": ["ctest.full_regression", "ctest.adversarial", "closeout",
                  "release.s10_audit", "docs.cleanup", "ctest.asan_ubsan"],
    "G16c-AC12": ["toolchain.frontend_performance_evidence"],
}


def build_acceptance(phase_spec: dict, record_index: dict, measurements: list[dict],
                     threshold_results: list[dict], mutations: list[dict],
                     final_refs: list[dict], tag_ref: dict | None) -> list[dict]:
    criteria = {item["id"]: item for item in phase_spec["acceptance_criteria"]}
    acceptance_records = []
    for identifier in sorted(AC_TEST_MAP):
        criterion = criteria[identifier]
        refs = []
        for name in AC_TEST_MAP[identifier]:
            require(name in record_index, f"{identifier}: missing test evidence {name}")
            refs.append(record_index[name])
        if identifier in {"G16c-AC06", "G16c-AC07", "G16c-AC08"}:
            refs.extend(item["evidence"] for item in threshold_results)
            refs.extend(final_refs)
        if identifier == "G16c-AC05":
            refs.extend({"path": item["path"], "sha256": item["sha256"]}
                        for item in measurements
                        if item["phase"] == "B3" and
                        item["fixture_id"] == "FP-IMPORT-256")
        if identifier == "G16c-AC10":
            refs.extend({"path": item["evidence"], "sha256": item["sha256"]}
                        for item in mutations)
        if identifier == "G16c-AC12" and tag_ref is not None:
            refs.append(tag_ref)
        unique = {}
        for ref in refs:
            require(isinstance(ref, dict) and set(ref) == {"path", "sha256"},
                    f"{identifier}: malformed evidence reference")
            unique[(ref["path"], ref["sha256"])] = ref
        require(bool(unique), f"{identifier}: no evidence")
        acceptance_records.append({
            "id": identifier, "result": "pass",
            "oracles": criterion["oracles"],
            "evidence": [unique[key] for key in sorted(unique)],
        })
    return acceptance_records


def closeout_payload(output_dir: Path) -> dict:
    return contract.load_json(output_dir / "evidence/closeout.json")


def collect_artifacts(output_dir: Path) -> list[dict]:
    artifacts = []
    for path in sorted(output_dir.rglob("*")):
        if path.is_file() and not path.is_symlink() and path.name != "evidence.json":
            artifacts.append(artifact_ref(output_dir, path))
    require(bool(artifacts), "evidence bundle has no artifacts")
    return artifacts


def generate(args: argparse.Namespace) -> dict:
    validate_build(args.build_dir, stats=True)
    validate_build(args.time_build_dir, stats=False)
    commit = git_output(["rev-parse", "HEAD"])
    require(commit == args.commit, "evidence commit is not HEAD")
    dirty = bool(git_output(["status", "--porcelain"]))
    require(not dirty or args.allow_dirty,
            "evidence generation requires a clean worktree")
    phase_spec = contract.load_json(PHASE_SPEC)
    manifest = contract.load_json(MANIFEST)
    fixtures = contract.validate_manifest(manifest, ROOT / ".tmp/frontend_performance")
    manifest_hash = contract.file_sha256(MANIFEST)
    contract.validate_phase_spec(phase_spec, fixtures, manifest_hash)
    require(phase_spec["status"] == "frozen", "G16c evidence requires frozen PhaseSpec")
    output_dir = args.output_dir.resolve()
    try:
        output_dir.relative_to((ROOT / ".tmp").resolve())
    except ValueError as exc:
        raise EvidenceError("evidence output must remain beneath .tmp/") from exc
    require(not output_dir.exists() or not any(output_dir.iterdir()),
            "evidence output directory must be new or empty")
    output_dir.mkdir(parents=True, exist_ok=True)

    provenance, candidate_hash, time_hash = copy_provenance(
        args, output_dir, phase_spec, fixtures, commit)
    measurements, threshold_results, loaded = copy_measurements(
        args, output_dir, phase_spec, fixtures, manifest_hash, commit,
        provenance, candidate_hash, time_hash)
    final_refs = copy_final(args, output_dir, commit, fixtures, threshold_results)
    discovered, host_ctest = discover_acceptance(args, commit)
    tests, record_index, test_artifacts = copy_acceptance(
        args, output_dir, commit, discovered, host_ctest)
    mutations, mutation_artifacts = copy_mutations(args, output_dir, phase_spec,
                                                 commit)
    conditional_items, conditional_artifacts = copy_conditional(
        output_dir, phase_spec, loaded)
    asan_test, asan_reference, asan_artifacts = copy_asan(args, output_dir)
    tests.append(asan_test)
    record_index[asan_test["name"]] = asan_reference

    tag_ref = None
    rollback_tag = None
    if args.rollback_tag is not None:
        require(annotated_tag_commit(args.rollback_tag) == commit,
                "rollback tag does not point at the evidence commit")
        rollback_tag = args.rollback_tag
        tag_path = output_dir / "provenance/gate-tag.json"
        tag_hash = write_json(tag_path, {
            "schema": "tc-g16c-tag-v1", "tag": rollback_tag,
            "commit": commit, "annotated": True,
        })
        tag_ref = {"path": tag_path.relative_to(output_dir).as_posix(),
                   "sha256": tag_hash}
    acceptance_records = build_acceptance(
        phase_spec, record_index, measurements, threshold_results, mutations,
        final_refs, tag_ref)
    if rollback_tag is None or dirty:
        for item in acceptance_records:
            if item["id"] == "G16c-AC12":
                item["result"] = "fail"
    names = [item["name"] for item in tests]
    require(len(names) == len(set(names)), "duplicate test evidence name")
    payload = {
        "schema": "tc-g16c-evidence-v1", "gate": "G16c",
        "generated_at": args.generated_at or datetime.now(timezone.utc).isoformat(),
        "commit": commit, "phase_spec_sha256": file_sha256(PHASE_SPEC),
        "provenance": provenance,
        "host_matrix": measurement_host_matrix(loaded, phase_spec),
        "fixtures": [{"id": item["id"], "source_bytes": item["source_bytes"],
                      "sha256": item["sha256"]}
                     for item in sorted(manifest["fixtures"], key=lambda value: value["id"])],
        "measurements": measurements,
        "threshold_results": threshold_results,
        "tests": tests,
        "acceptance": acceptance_records,
        "adversarial_mutations": mutations,
        "closeout": closeout_payload(output_dir),
        "conditional_items": conditional_items,
        "artifacts": collect_artifacts(output_dir),
        "rollback_tag": None if dirty else rollback_tag,
        "decision": {"result": "pass" if rollback_tag is not None and not dirty else "fail",
                     "reason": "all G16c evidence validated"
                     if rollback_tag is not None and not dirty else
                     "annotated rollback tag not supplied" if rollback_tag is None else
                     "evidence was generated from a dirty worktree"},
    }
    validate_schema(payload)
    evidence_path = output_dir / "evidence.json"
    write_json(evidence_path, payload)
    return {"output": str(evidence_path), "decision": payload["decision"]["result"],
            "measurements": len(measurements), "tests": len(tests),
            "mutations": len(mutations)}


def validate_ref(root: Path, reference: dict, label: str) -> Path:
    require(isinstance(reference, dict) and set(reference) == {"path", "sha256"},
            f"{label}: malformed artifact reference")
    path = evidence_file(root, reference["path"], label)
    require(file_sha256(path) == reference["sha256"], f"{label}: hash mismatch")
    return path


def validate_junit(path: Path) -> set[str]:
    require(path.suffix.lower() == ".xml", f"test evidence is not JUnit: {path}")
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise EvidenceError(f"invalid JUnit {path}: {exc}") from exc
    require(root.tag in {"testsuite", "testsuites"}, f"invalid JUnit root: {path}")
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    require(bool(suites) and all(not suite.findall("testsuite") for suite in suites),
            f"invalid JUnit suite shape: {path}")
    cases = root.findall(".//testcase")
    require(bool(cases), f"JUnit has no testcases: {path}")
    names = [case.get("name") for case in cases]
    require(all(isinstance(name, str) and name for name in names) and
            len(names) == len(set(names)), f"JUnit testcase names are invalid: {path}")
    for suite in suites:
        for attribute in ("tests", "failures", "errors", "skipped", "disabled"):
            value = suite.get(attribute, "0")
            require(re.fullmatch(r"[0-9]+", value) is not None,
                    f"invalid JUnit {attribute}: {path}")
        require(int(suite.get("tests", "0")) == len(suite.findall("testcase")) and
                int(suite.get("failures", "0")) == 0 and
                int(suite.get("errors", "0")) == 0 and
                int(suite.get("skipped", "0")) == 0 and
                int(suite.get("disabled", "0")) == 0,
                f"JUnit summary is not fully passing: {path}")
    for case in cases:
        require(not case.findall("failure") and not case.findall("error") and
                not case.findall("skipped") and not case.findall("disabled"),
                f"JUnit contains a non-passing testcase: {path}")
    return set(names)


def validate_test_summary(path: Path, root: Path,
                          expected_commit: str | None = None) -> set[str]:
    payload = contract.load_json(path)
    if expected_commit is not None:
        require(payload.get("commit") == expected_commit,
                f"test summary commit drifted: {path}")
    require(payload.get("schema") == "tc-g16c-test-summary-v1" and
            isinstance(payload.get("records"), list) and payload["records"],
            f"invalid test summary: {path}")
    names = set()
    for record in payload["records"]:
        require(record.get("status") == acceptance.PASSED and
                isinstance(record.get("id"), str) and record["id"] not in names,
                f"invalid test summary record: {path}")
        names.add(record["id"])
        evidence = record.get("evidence")
        require(isinstance(evidence, dict), f"missing test summary evidence: {path}")
        for key, hash_key in (("log", "log_sha256"), ("junit", "junit_sha256")):
            if key not in evidence:
                continue
            target = evidence_file(root, evidence[key], "test summary evidence")
            require(file_sha256(target) == evidence[hash_key],
                    f"test summary evidence hash mismatch: {target}")
            if key == "junit":
                validate_junit(target)
    return names


def validate_asan(output_dir: Path) -> None:
    identity = contract.load_json(output_dir / "evidence/asan/identity.json")
    require(identity.get("schema") == "tc-g16c-asan-v1" and
            identity.get("tests") == sorted(ASAN_TESTS),
            "ASan/UBSan identity is invalid")
    for key, relative in (("toolchain_manifest_sha256",
                           "evidence/asan/tc-toolchain.json"),
                          ("cmake_cache_sha256", "evidence/asan/CMakeCache.txt"),
                          ("log_sha256", "evidence/asan/ctest.log"),
                          ("junit_sha256", "evidence/asan/junit.xml")):
        path = evidence_file(output_dir, relative, key)
        require(file_sha256(path) == identity[key], f"ASan/UBSan {key} drifted")
    log = (output_dir / "evidence/asan/ctest.log").read_text(
        encoding="utf-8", errors="replace")
    require("100% tests passed" in log and "***Failed" not in log and
            "ERROR: AddressSanitizer" not in log and "runtime error:" not in log,
            "ASan/UBSan log is not clean")
    for name in sorted(ASAN_TESTS):
        require(re.search(rf"\bTest\s+#\d+:\s+{re.escape(name)}\b", log) is not None,
                f"ASan/UBSan log is missing {name}")
    require(validate_junit(output_dir / "evidence/asan/junit.xml") == ASAN_TESTS,
            "ASan/UBSan JUnit test set drifted")


def validate_bundle(output_dir: Path, *, require_gate_tag: bool = True) -> dict:
    output_dir = output_dir.resolve()
    payload = contract.load_json(output_dir / "evidence.json")
    validate_schema(payload)
    phase_spec = contract.load_json(PHASE_SPEC)
    manifest = contract.load_json(MANIFEST)
    fixtures = contract.validate_manifest(manifest, ROOT / ".tmp/frontend_performance")
    manifest_hash = contract.file_sha256(MANIFEST)
    contract.validate_phase_spec(phase_spec, fixtures, manifest_hash)
    commit = payload["commit"]
    ancestor = subprocess.run(
        ["git", "merge-base", "--is-ancestor", commit, "HEAD"], cwd=ROOT,
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=False)
    require(ancestor.returncode == 0,
            "evidence commit is not an ancestor of the validated checkout")
    require(payload["phase_spec_sha256"] == file_sha256(PHASE_SPEC),
            "PhaseSpec hash drifted")
    host = payload["host_matrix"]
    require(host == phase_spec["measurement"]["host_matrix"],
            "host matrix identity drifted")
    provenance = payload["provenance"]
    require(provenance["fixture_manifest_sha256"] == manifest_hash,
            "fixture manifest identity drifted")
    require(provenance["validator_sha256"] == file_sha256(Path(__file__)),
            "validator hash drifted")
    require(provenance["source_tree_sha256"] ==
            committed_source_tree_sha256(commit),
            "source tree identity drifted")
    if payload["decision"]["result"] == "pass":
        require(provenance["worktree_dirty"] is False,
                "passing evidence provenance records a dirty worktree")
    identity = contract.load_json(output_dir / "provenance/identity.json")
    require(identity.get("commit") == commit, "provenance commit drifted")
    require(file_sha256(evidence_file(output_dir, "provenance/candidate-time.bin",
                                      "time candidate binary")) ==
            identity.get("time_binary_sha256"), "time candidate binary drifted")
    for key, path_key in (("toolchain_manifest_sha256", "toolchain_manifest_path"),
                          ("candidate_binary_sha256", "candidate_binary_path")):
        path = evidence_file(output_dir, provenance[path_key], key)
        require(file_sha256(path) == provenance[key], f"{key} drifted")
    for key, relative in (
            ("phase_spec_schema_sha256", "provenance/schemas/phase_spec.json"),
            ("performance_report_schema_sha256",
             "provenance/schemas/performance_report.json"),
            ("fixture_manifest_schema_sha256",
             "provenance/schemas/fixture_manifest.json"),
            ("fixture_generator_sha256", "provenance/frontend_performance_fixtures.py"),
            ("gate_evidence_schema_sha256", "provenance/schemas/gate_evidence.json")):
        path = evidence_file(output_dir, relative, key)
        require(file_sha256(path) == provenance[key], f"{key} drifted")

    listed = set()
    for reference in payload["artifacts"]:
        path = validate_ref(output_dir, reference, "bundle artifact")
        relative = path.relative_to(output_dir).as_posix()
        require(relative != "evidence.json" and relative not in listed,
                f"duplicate or invalid bundle artifact: {relative}")
        listed.add(relative)
    actual = {path.relative_to(output_dir).as_posix()
              for path in output_dir.rglob("*")
              if path.is_file() and not path.is_symlink() and path.name != "evidence.json"}
    require(actual == listed, "bundle artifact file set is incomplete")

    require([item["id"] for item in payload["fixtures"]] == sorted(fixtures),
            "evidence fixture set differs")
    for item in payload["fixtures"]:
        fixture = fixtures[item["id"]]
        require(item["source_bytes"] == fixture["source_bytes"] and
                item["sha256"] == fixture["sha256"],
                f"evidence fixture identity drifted: {item['id']}")

    measurements = {}
    threshold_results = {}
    for item in payload["measurements"]:
        key = (item["phase"], item["fixture_id"], item["profile"], item["report_kind"])
        require(key not in measurements, f"duplicate measurement: {key}")
        measurements[key] = item
        path = validate_ref(output_dir, {"path": item["path"], "sha256": item["sha256"]},
                            "measurement")
        report = contract.validate_report(contract.load_json(path), fixtures,
                                          manifest_hash)
        require(report["phase"] == item["phase"] and
                report["fixture_id"] == item["fixture_id"] and
                report["build"]["profile"] == item["profile"] and
                report["report_kind"] == item["report_kind"],
                f"measurement descriptor mismatch: {path}")
        require(report["build"]["commit"] == item["commit"] and
                report["build"]["source_tree_sha256"] == item["source_tree_sha256"] and
                report["build"]["binary_sha256"] == item["binary_sha256"] and
                report["sampling"]["repeats"] == item["raw_sample_count"],
                f"measurement identity mismatch: {path}")
        expected_commit = phase_spec["freeze"]["commit"] if item["phase"] == "B0" else commit
        require(item["commit"] == expected_commit, f"measurement commit drifted: {path}")
        if item["phase"] == "B0":
            identity = contract.load_json(output_dir / "provenance/identity.json")
            expected_baseline = provenance["baseline_binary_sha256"] \
                if item["report_kind"] == "deterministic_core" else \
                identity["baseline_time_binary_sha256"]
            require(item["binary_sha256"] == expected_baseline,
                    f"baseline binary identity drifted: {path}")
            baseline_record = evidence_file(
                output_dir, item["binary_path"], "baseline binary record")
            require(contract.load_json(baseline_record)["sha256"] == expected_baseline,
                    f"baseline binary record drifted: {path}")
            if item["report_kind"] == "deterministic_core":
                contract.validate_b0_model(report)
        else:
            require(report["build"]["source_tree_sha256"] ==
                    provenance["source_tree_sha256"],
                    f"candidate measurement identity drifted: {path}")
            if payload["decision"]["result"] == "pass":
                require(report["build"]["worktree_dirty"] is False,
                        f"passing measurement used a dirty worktree: {path}")
            expected_binary = provenance["candidate_binary_sha256"] \
                if item["report_kind"] == "deterministic_core" else \
                contract.load_json(output_dir / "provenance/identity.json")[
                    "time_binary_sha256"]
            require(item["binary_sha256"] == expected_binary,
                    f"candidate binary identity drifted: {path}")
            binary_file = evidence_file(output_dir, item["binary_path"],
                                        "candidate binary")
            require(file_sha256(binary_file) == expected_binary,
                    f"candidate binary path drifted: {path}")
        b0 = None
        if item["phase"] == "Bfc" and item["fixture_id"] == "FP-SMALL":
            baseline_key = "deterministic" if item["report_kind"] == "deterministic_core" \
                else "observational"
            b0 = contract.load_json(ROOT / phase_spec["measurement"]["baseline_reports"]
                                    [item["fixture_id"]][baseline_key]["path"])
        for result in thresholds.evaluate(report, phase_spec, path, b0):
            require(result["id"] not in threshold_results,
                    f"duplicate threshold result: {result['id']}")
            result["evidence"]["path"] = path.relative_to(output_dir).as_posix()
            threshold_results[result["id"]] = result
    expected_keys = {(phase, fixture_id, "aarch64-linux-user", kind)
                     for phase in PHASES for fixture_id in fixtures
                     for kind in REPORT_KINDS}
    require(set(measurements) == expected_keys, "measurement matrix is incomplete")
    require(set(threshold_results) ==
            set(phase_spec["metrics"]["frozen_thresholds"]["G16c"]),
            "threshold result set is incomplete")
    require([item["id"] for item in payload["threshold_results"]] ==
            sorted(threshold_results), "threshold result order or set differs")
    for item in payload["threshold_results"]:
        expected = threshold_results[item["id"]]
        require(item == expected, f"threshold result drifted: {item['id']}")
    thresholds.require_all_pass(list(threshold_results.values()))

    final_path = evidence_file(output_dir, "evidence/final.json", "Bfc final report")
    final_report = contract.load_json(final_path)
    require(final_report.get("schema") == "tc-frontend-performance-final-v1" and
            final_report.get("commit") == commit and final_report.get("result") == "pass" and
            len(final_report.get("pairs", [])) == len(fixtures),
            "Bfc final report is invalid")
    require([item.get("id") for item in final_report.get("fixtures", [])] ==
            sorted(fixtures), "Bfc final fixture set differs")
    for fixture in final_report["fixtures"]:
        expected_fixture = fixtures[fixture["id"]]
        require(fixture["source_bytes"] == expected_fixture["source_bytes"] and
                fixture["sha256"] == expected_fixture["sha256"],
                f"Bfc final fixture identity drifted: {fixture['id']}")
        validate_ref(output_dir, fixture["deterministic"],
                     f"Bfc final {fixture['id']} deterministic")
        validate_ref(output_dir, fixture["observational"],
                     f"Bfc final {fixture['id']} observational")
    require({item.get("category") for item in final_report.get("fits", [])} ==
            {"TOP", "FUN", "STRUCT", "CALL", "CTLOCAL", "SWITCH", "LONGID",
             "COMMENT", "IMPORT"}, "Bfc final scale fits are incomplete")
    final_thresholds = {item["id"]: item for item in final_report["threshold_results"]}
    expected_final = {key: value for key, value in threshold_results.items()
                      if value["phase"] == "Bfc"}
    require(set(final_thresholds) == set(expected_final),
            "Bfc final threshold set differs")
    for key, expected in expected_final.items():
        observed = final_thresholds[key]
        require(observed["result"] == expected["result"] and
                observed["observed"] == expected["observed"],
                f"Bfc final threshold drifted: {key}")
        validate_ref(output_dir, observed["evidence"],
                     f"Bfc final threshold {key}")

    test_names = set()
    for item in payload["tests"]:
        require(item["name"] not in test_names, f"duplicate test evidence: {item['name']}")
        test_names.add(item["name"])
        require(item["result"] == "pass", f"non-passing test evidence: {item['name']}")
        path = evidence_file(output_dir, item["evidence"], "test evidence")
        require(file_sha256(path) == item["sha256"], f"test evidence hash drifted: {item['name']}")
        if path.suffix.lower() == ".xml":
            validate_junit(path)
    required_tests = {name for names in AC_TEST_MAP.values() for name in names}
    require(required_tests <= test_names,
            f"missing required test evidence: {sorted(required_tests - test_names)}")
    ctest_names = validate_test_summary(output_dir / "evidence/tests/ctest.json",
                                        output_dir, commit)
    gate_names = validate_test_summary(output_dir / "evidence/tests/gates.json",
                                       output_dir, commit)
    require(ctest_names and gate_names, "acceptance summaries are empty")
    require(ctest_names | gate_names <= test_names,
            "test array does not retain every acceptance record")
    validate_asan(output_dir)

    criteria = {item["id"]: item for item in phase_spec["acceptance_criteria"]}
    require([item["id"] for item in payload["acceptance"]] == sorted(criteria),
            "acceptance criterion set differs")
    for item in payload["acceptance"]:
        require(item["oracles"] == criteria[item["id"]]["oracles"],
                f"acceptance criterion oracle drifted: {item['id']}")
        if payload["decision"]["result"] == "pass":
            require(item["result"] == "pass",
                    f"acceptance criterion failed: {item['id']}")
        require(bool(item["evidence"]), f"acceptance criterion has no evidence: {item['id']}")
        for reference in item["evidence"]:
            validate_ref(output_dir, reference, f"{item['id']} evidence")
        if payload["decision"]["result"] == "pass" and item["id"] == "G16c-AC12":
            require(any(reference["path"] == "provenance/gate-tag.json"
                        for reference in item["evidence"]),
                    "G16c-AC12 passing evidence lacks the gate-tag artifact")

    expected_mutations = [item["id"] for item in phase_spec["adversarial_mutations"]]
    require([item["id"] for item in payload["adversarial_mutations"]] == expected_mutations,
            "mutation evidence set differs")
    for item in payload["adversarial_mutations"]:
        require(item["killed"] is True, f"mutation not killed: {item['id']}")
        path = validate_ref(output_dir, {"path": item["evidence"],
                                         "sha256": item["sha256"]}, "mutation evidence")
        mutation = contract.load_json(path)
        require(mutation.get("schema") == "tc-g16c-mutation-v1" and
                mutation.get("id") == item["id"] and mutation.get("killed") is True and
                mutation.get("commit") == commit and
                mutation.get("target") == item["target"] and
                mutation.get("test") == item["test"] and
                mutation.get("expected_failure") == item["expected_failure"],
                f"mutation evidence drifted: {item['id']}")

    closeout = payload["closeout"]
    require(closeout["schema"] == "tc-g16c-closeout-v1" and
            closeout["commit"] == commit and len(closeout["records"]) == 51,
            "closeout evidence is invalid")
    closeout_ids = set()
    for record in closeout["records"]:
        require(record["id"] not in closeout_ids and record["status"] == "passed",
                "closeout records are duplicated or non-passing")
        closeout_ids.add(record["id"])
        evidence = record["evidence"]
        for key, hash_key in (("log", "log_sha256"), ("junit", "junit_sha256")):
            if key not in evidence:
                continue
            path = evidence_file(output_dir, evidence[key], "closeout evidence")
            require(file_sha256(path) == evidence[hash_key],
                    f"closeout evidence hash drifted: {path}")
            if key == "junit":
                validate_junit(path)

    require(len(payload["conditional_items"]) == 1 and
            payload["conditional_items"][0]["id"] == "streaming_lexer" and
            payload["conditional_items"][0]["status"] == "not_applicable",
            "conditional item decision is invalid")
    conditional = payload["conditional_items"][0]
    conditional_path = evidence_file(output_dir, conditional["evidence"],
                                     "conditional evidence")
    require(file_sha256(conditional_path) == conditional["sha256"],
            "conditional evidence hash drifted")
    conditional_payload = contract.load_json(conditional_path)
    require(conditional_payload.get("status") == "not_applicable" and
            conditional_payload.get("counts_as_delivered_capability") is False,
            "conditional evidence decision drifted")
    for reference in conditional_payload.get("evidence", []):
        validate_ref(output_dir, reference, "conditional measurement")

    if payload["decision"]["result"] == "pass":
        require(payload["rollback_tag"] is not None,
                "passing evidence requires a rollback tag")
        require(annotated_tag_commit(payload["rollback_tag"]) == commit,
                "rollback tag does not point at the evidence commit")
    else:
        require(payload["rollback_tag"] is None,
                "failed evidence must not carry a rollback tag")
    if require_gate_tag:
        require(payload["decision"]["result"] == "pass",
                "G16c evidence decision is not pass")
    return {"decision": payload["decision"]["result"],
            "measurements": len(measurements), "tests": len(test_names),
            "mutations": len(payload["adversarial_mutations"]),
            "closeout": len(closeout_ids)}


def selftest() -> dict:
    phase_spec = contract.load_json(PHASE_SPEC)
    require(set(AC_TEST_MAP) == {item["id"] for item in phase_spec["acceptance_criteria"]},
            "acceptance test map is incomplete")
    schema = {"type": "object", "properties": {
        "nullable": {"type": ["string", "null"]},
        "items": {"type": "array", "maxItems": 1},
    }}
    review_evidence_check.validate({"nullable": None, "items": []}, schema)
    try:
        review_evidence_check.validate({"nullable": "ok", "items": [1, 2]}, schema)
    except review_evidence_check.EvidenceError:
        pass
    else:
        raise EvidenceError("selftest accepted maxItems violation")
    checks = 1
    with tempfile.TemporaryDirectory(prefix="g16c-evidence-selftest-",
                                     dir=ROOT / ".tmp") as temporary:
        root = Path(temporary)
        expected_host = phase_spec["measurement"]["host_matrix"]
        valid_loaded = {
            ("B0", "deterministic_core", "FP-SMALL"): (
                root / "report.json",
                {"build": {"host_arch": expected_host["host_arch"],
                           "host_bitness": expected_host["bitness"],
                           "os": expected_host["os"]}},
            )
        }
        require(measurement_host_matrix(valid_loaded, phase_spec) == expected_host,
                "valid measurement host matrix was rejected")
        bad_loaded = {
            ("B0", "deterministic_core", "FP-SMALL"): (
                root / "report.json",
                {"build": {"host_arch": "x86_64", "host_bitness": 64,
                           "os": "Linux"}},
            )
        }
        try:
            measurement_host_matrix(bad_loaded, phase_spec)
        except EvidenceError:
            pass
        else:
            raise EvidenceError("selftest accepted a mismatched measurement host matrix")
        checks += 2
        junit = root / "passing.xml"
        junit.write_text('<testsuite tests="1" failures="0" errors="0" '
                         'skipped="0" disabled="0"><testcase name="ok"/></testsuite>',
                         encoding="utf-8")
        require(validate_junit(junit) == {"ok"}, "valid JUnit was rejected")
        checks += 1
        for name, body in (
                ("skip", '<testsuite tests="1" failures="0" errors="0" skipped="1" '
                         'disabled="0"><testcase name="bad"><skipped/></testcase></testsuite>'),
                ("failure", '<testsuite tests="1" failures="1" errors="0" skipped="0" '
                            'disabled="0"><testcase name="bad"><failure/></testcase></testsuite>'),
                ("count", '<testsuite tests="2" failures="0" errors="0" skipped="0" '
                          'disabled="0"><testcase name="bad"/></testsuite>')):
            path = root / f"{name}.xml"
            path.write_text(body, encoding="utf-8")
            try:
                validate_junit(path)
            except EvidenceError:
                checks += 1
            else:
                raise EvidenceError(f"selftest accepted {name} JUnit")
        artifact = root / "artifact.bin"
        artifact.write_bytes(b"evidence")
        reference = {"path": "artifact.bin", "sha256": file_sha256(artifact)}
        require(validate_ref(root, reference, "selftest") == artifact,
                "valid artifact reference was rejected")
        checks += 1
        for bad in ({"path": "../escape", "sha256": reference["sha256"]},
                    {"path": "artifact.bin", "sha256": "0" * 64}):
            try:
                validate_ref(root, bad, "selftest")
            except EvidenceError:
                checks += 1
            else:
                raise EvidenceError("selftest accepted invalid artifact reference")
        summary = root / "summary.json"
        write_json(summary, {"schema": "tc-g16c-test-summary-v1", "records": [
            {"id": "ok", "kind": "ctest", "status": acceptance.PASSED,
             "evidence": {"log": "passing.xml", "log_sha256": file_sha256(junit)}}]})
        require(validate_test_summary(summary, root) == {"ok"},
                "valid test summary was rejected")
        checks += 1
        mutant = contract.load_json(summary)
        mutant["records"][0]["status"] = acceptance.FAILED
        write_json(summary, mutant)
        try:
            validate_test_summary(summary, root)
        except EvidenceError:
            checks += 1
        else:
            raise EvidenceError("selftest accepted failed test summary")

        commit = git_output(["rev-parse", "HEAD"])
        identity = {
            "head": commit, "worktree": "b" * 64,
            "build_dir": str(root / "build"),
            "toolchain_sha256": "c" * 64,
            "cmake_cache_sha256": "d" * 64,
            "build_artifacts_sha256": "e" * 64, "base": None,
        }
        host_build = root / "host-build"
        host_build.mkdir()
        (host_build / "tc-toolchain.json").write_text(
            json.dumps({"schema": 1, "tools": {"clang": "/opt/homebrew/bin/clang"}}),
            encoding="utf-8")
        (host_build / "CMakeCache.txt").write_text(
            "CMAKE_BUILD_TYPE:STRING=Release\n", encoding="utf-8")
        (host_build / "src/driver").mkdir(parents=True)
        (host_build / "src/driver/tc-aot").write_bytes(b"host candidate")
        host_identity = {
            **identity,
            "schema": acceptance.SCHEMA,
            "worktree": acceptance.worktree_fingerprint(),
            "build_dir": str(host_build),
            "toolchain_sha256": acceptance_bundle.sha256_file(
                host_build / "tc-toolchain.json"),
            "cmake_cache_sha256": acceptance_bundle.sha256_file(
                host_build / "CMakeCache.txt"),
            "build_artifacts_sha256": acceptance.build_fingerprint(host_build),
            "evidence_shards": 0,
            "selection": {"include": [G16C_HOST_INCLUDE],
                          "exclude": [], "labels": []},
        }
        ctest_dir = root / "ctest"
        gates_dir = root / "gates"
        closeout_dir = root / "closeout"
        host_dir = root / "host"
        acceptance_bundle.fake_phase(ctest_dir, "ctest", identity,
                                     "frontend.performance_unit", "ctest")
        acceptance_bundle.fake_phase(gates_dir, "gates", identity,
                                     "adversarial.frontend_performance", "ctest")
        acceptance_bundle.fake_phase(closeout_dir, "closeout", identity,
                                     "closeout:fake", "command")
        acceptance_bundle.fake_phase(
            host_dir, "ctest", host_identity, "frontend.performance_scale", "ctest",
            *sorted(acceptance_bundle.G16C_HOST_CTEST_IDS -
                    {"frontend.performance_scale"}))
        acceptance_args = argparse.Namespace(
            acceptance_dir=None, ctest_report_dir=ctest_dir,
            gates_report_dir=gates_dir, closeout_report_dir=closeout_dir,
            host_ctest_report_dir=host_dir, build_dir=host_build)
        discovered, host = discover_acceptance(acceptance_args, commit)
        require(host is not None and
                {record["id"] for record in host["records"]} ==
                set(acceptance_bundle.G16C_HOST_CTEST_IDS),
                "separate host acceptance reports were not merged")
        require("frontend.performance_unit" in
                {record["id"] for record in discovered["ctest"]["records"]},
                "separate core acceptance report was not discovered")
        checks += 1
        bad_host_dir = root / "bad-host"
        bad_identity = dict(host_identity, toolchain_sha256="0" * 64)
        acceptance_bundle.fake_phase(
            bad_host_dir, "ctest", bad_identity, "frontend.performance_scale", "ctest",
            *sorted(acceptance_bundle.G16C_HOST_CTEST_IDS -
                    {"frontend.performance_scale"}))
        acceptance_args.host_ctest_report_dir = bad_host_dir
        try:
            discover_acceptance(acceptance_args, commit)
        except EvidenceError:
            checks += 1
        else:
            raise EvidenceError("selftest accepted a host build identity mismatch")
    return {"acceptance_criteria": len(AC_TEST_MAP), "negative_cases": checks - 1,
            "checks": checks}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_subparsers(dest="mode", required=True)
    generate_parser = mode.add_parser("generate")
    generate_parser.add_argument("--build-dir", required=True, type=Path)
    generate_parser.add_argument("--time-build-dir", required=True, type=Path)
    generate_parser.add_argument("--reports-dir", required=True, type=Path)
    generate_parser.add_argument("--mutations-dir", required=True, type=Path)
    generate_parser.add_argument("--acceptance-dir", type=Path)
    generate_parser.add_argument("--ctest-report-dir", type=Path)
    generate_parser.add_argument("--gates-report-dir", type=Path)
    generate_parser.add_argument("--closeout-report-dir", type=Path)
    generate_parser.add_argument("--host-ctest-report-dir", type=Path)
    generate_parser.add_argument("--asan-build-dir", type=Path,
                                 default=ROOT / ".tmp/build-asan")
    generate_parser.add_argument("--asan-log", type=Path)
    generate_parser.add_argument("--asan-junit", type=Path)
    generate_parser.add_argument("--output-dir", required=True, type=Path)
    generate_parser.add_argument("--commit")
    generate_parser.add_argument("--rollback-tag")
    generate_parser.add_argument("--generated-at")
    generate_parser.add_argument("--allow-dirty", action="store_true")
    verify_parser = mode.add_parser("verify")
    verify_parser.add_argument("--bundle", required=True, type=Path)
    verify_parser.add_argument("--allow-fail", action="store_true")
    verify_parser.add_argument("--repo")
    verify_parser.add_argument("--workflow")
    verify_parser.add_argument("--ref")
    verify_parser.add_argument("--commit")
    verify_parser.add_argument("--require-attestation", action="store_true")
    mode.add_parser("selftest")
    args = parser.parse_args(argv)
    try:
        if args.mode == "selftest":
            result = selftest()
        elif args.mode == "generate":
            if args.acceptance_dir is None:
                require(all(value is not None for value in (
                    args.ctest_report_dir, args.gates_report_dir,
                    args.closeout_report_dir)),
                    "separate ctest, gates and closeout report directories are required")
            else:
                require(all(value is None for value in (
                    args.ctest_report_dir, args.gates_report_dir,
                    args.closeout_report_dir)),
                    "--acceptance-dir cannot be combined with separate report directories")
            args.commit = args.commit or git_output(["rev-parse", "HEAD"])
            result = generate(args)
        else:
            result = validate_bundle(args.bundle, require_gate_tag=not args.allow_fail)
            if args.require_attestation:
                require(all(isinstance(value, str) and value for value in (
                    args.repo, args.workflow, args.ref, args.commit)),
                    "attestation verification requires repo, workflow, ref and commit")
                acceptance_bundle.verify_attestation(
                    args.bundle.resolve() / "evidence.json", repo=args.repo,
                    workflow=args.workflow, ref=args.ref, commit=args.commit)
    except (EvidenceError, contract.ContractError, thresholds.ThresholdError,
            OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"frontend-performance evidence: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
