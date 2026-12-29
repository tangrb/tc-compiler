#!/usr/bin/env python3
"""Create a fail-closed G16 frontend-memory evidence bundle from real artifacts."""

from __future__ import annotations

import argparse
import ast
import copy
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

import acceptance_bundle  # noqa: E402

from frontend_memory_contract import (
    FIXTURE_MANIFEST,
    PHASE_SPEC,
    ROOT,
    SCHEMAS,
    MUTATION_MAP,
    REQUIRED_MEASUREMENTS,
    STAGE_TAGS,
    ASAN_TESTS,
    ASAN_FIXTURE_SETUPS,
    LONG_BRANCH_TEST,
    ContractError,
    annotated_tag_commit,
    ctest_test_names,
    evidence_file,
    file_sha256,
    gate_tag,
    load_json,
    safe_relative,
    source_tree_sha256,
    validate_closeout_records,
    validate_evidence_build,
    validate_evidence,
    validate_reproducible_report,
    validate_report_thresholds,
    validate_stress_identity,
    validate_stress_report,
    validate_test_artifact,
    validate_mutation_artifact,
    validate_asan_log,
    validate_asan_junit,
    validate_long_branch_log,
    validate_long_branch_junit,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


HOST_TIME_TEST = "frontend.memory_time"
HOST_TIME_INCLUDE = r"^frontend\.memory_time$"
G16C_HOST_INCLUDE = r"^frontend\.performance_(scale|time|final|source_files)$"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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


def copy_artifact(source: Path, target: Path) -> str:
    require(source.is_file() and not source.is_symlink(), f"invalid artifact: {source}")
    data = source.read_bytes()
    require(bool(data), f"empty artifact: {source}")
    atomic_write(target, data)
    return sha256_bytes(data)


def parse_measurement(value: str) -> tuple[str, str, str, Path]:
    match = re.fullmatch(
        r"(B0|B1|B2|B3|Bfa|Bfb):(FM-00|FM-14|FM-15|FM-SMALL)"
        r"(?::(deterministic_core|observational_full))?=(.+)", value)
    require(match is not None, f"invalid measurement: {value}")
    kind, fixture, report_kind, path = match.groups()
    return kind, fixture, report_kind or "deterministic_core", Path(path)


def parse_binary(value: str) -> tuple[str, str, Path]:
    match = re.fullmatch(r"(B1|B2|B3|Bfa|Bfb):(FM-00|FM-14|FM-15|FM-SMALL)=(.+)",
                         value)
    require(match is not None, f"invalid measurement binary: {value}")
    kind, fixture, path = match.groups()
    return kind, fixture, Path(path)


def testcases(path: Path) -> dict[str, ET.Element]:
    require(path.is_file() and not path.is_symlink(), f"invalid JUnit: {path}")
    names = validate_test_artifact(path)
    root = ET.parse(path).getroot()
    result = {}
    for case in root.findall(".//testcase"):
        name = case.get("name")
        require(bool(name) and name not in result, f"duplicate or unnamed testcase: {path}")
        require(not case.findall("failure") and not case.findall("error") and
                not case.findall("skipped") and not case.findall("disabled"),
                f"non-passing testcase {name}: {path}")
        result[name] = case
    require(set(result) == names, f"JUnit extraction differs from validated names: {path}")
    return result


def write_testcase(path: Path, case: ET.Element) -> str:
    suite = ET.Element("testsuite", {"tests": "1", "failures": "0", "errors": "0",
                                     "skipped": "0", "disabled": "0"})
    suite.append(copy.deepcopy(case))
    atomic_write(path, ET.tostring(suite, encoding="utf-8", xml_declaration=True))
    validate_test_artifact(path, expected_name=case.get("name"))
    return file_sha256(path)


def mutation_kill(line: str) -> bool:
    return re.search(r": killed (?:by test|at build)$", line.strip()) is not None


def expected_tests(phase: dict, gate: str) -> set[str]:
    tests = {"ctest.full_regression", "ctest.adversarial", "closeout",
             "release.s10_audit", "docs.cleanup"}
    for criterion in phase["acceptance_criteria"]:
        if criterion["gate"] == gate:
            tests.update(criterion["tests"])
    return tests


def copy_binary(source: Path, target: Path) -> str:
    require(source.is_file() and not source.is_symlink(), f"invalid binary: {source}")
    data = source.read_bytes()
    require(bool(data), f"empty binary: {source}")
    atomic_write(target, data)
    return sha256_bytes(data)


def measurement_binary_artifact(source: Path | None, target: Path, output_dir: Path,
                                key: tuple[str, str],
                                cache: dict[tuple[str, str], tuple[str, str]],
                                baseline_hash: str) -> tuple[str | None, str]:
    if source is None:
        return None, baseline_hash
    if key not in cache:
        digest = copy_binary(source, target)
        cache[key] = (target.relative_to(output_dir).as_posix(), digest)
    return cache[key]


def copy_stress_evidence(source: Path, output_dir: Path) -> dict:
    report = load_json(source)
    target_dir = output_dir / "evidence/supplemental/stress"
    target = target_dir / "frontend-memory-stress.json"
    digest = copy_artifact(source, target)
    measurements = []
    for item in report["fixtures"]:
        relative = safe_relative(item["path"], "stress measurement path")
        measured = evidence_file(source.parent, relative, "stress measurement")
        measurement_target = target_dir / relative
        measurement_digest = copy_artifact(measured, measurement_target)
        measurements.append({
            "fixture_id": item["fixture_id"],
            "path": measurement_target.relative_to(output_dir).as_posix(),
            "sha256": measurement_digest,
        })
    return {
        "path": target.relative_to(output_dir).as_posix(),
        "sha256": digest,
        "measurements": measurements,
    }


def copy_reproducible_evidence(source: Path, output_dir: Path) -> dict:
    report = load_json(source)
    target_dir = output_dir / "evidence/supplemental/reproducible"
    target = target_dir / "reproducible.json"
    digest = copy_artifact(source, target)
    reports = []
    for item in report["reports"]:
        relative = safe_relative(item["path"], "reproducible report path")
        measured = evidence_file(source.parent, relative, "reproducible measurement")
        measurement_target = target_dir / relative
        measurement_digest = copy_artifact(measured, measurement_target)
        reports.append({
            "path": measurement_target.relative_to(output_dir).as_posix(),
            "sha256": measurement_digest,
        })
    return {
        "path": target.relative_to(output_dir).as_posix(),
        "sha256": digest,
        "reports": reports,
    }


def copy_asan_evidence(log: Path, junit: Path, output_dir: Path) -> dict:
    target_dir = output_dir / "evidence/supplemental/asan"
    log_target = target_dir / "ctest.log"
    junit_target = target_dir / "junit.xml"
    return {
        "log": log_target.relative_to(output_dir).as_posix(),
        "log_sha256": copy_artifact(log, log_target),
        "junit": junit_target.relative_to(output_dir).as_posix(),
        "junit_sha256": copy_artifact(junit, junit_target),
    }


def validate_m4_decision(path: Path) -> dict:
    report = load_json(path)
    require(isinstance(report, dict), "M4 decision must be an object")
    require(set(report) == {
        "schema", "id", "status", "reason", "thresholds", "measurements",
        "counts_as_delivered_capability",
    }, "M4 decision fields drifted")
    require(report["schema"] == "tc-g16b-m4-decision-v1", "invalid M4 decision schema")
    require(report["id"] == "M4", "invalid M4 decision id")
    require(report["status"] in {"completed", "not_applicable"},
            "invalid M4 decision status")
    require(isinstance(report["reason"], str) and report["reason"],
            "M4 decision reason is required")
    require(report["counts_as_delivered_capability"] is False,
            "M4 decision cannot count as delivered capability")
    thresholds = report["thresholds"]
    require(isinstance(thresholds, dict) and thresholds, "M4 thresholds are required")
    require(set(thresholds) == {
        "one_mib_cli_arena_peak_bytes_final", "four_mib_budget_bytes",
        "one_mib_frontend_nallocations_max", "four_mib_frontend_nallocations_max",
        "one_mib_driver_preflight_nallocations_max",
        "four_mib_driver_preflight_nallocations_max",
    }, "M4 threshold fields drifted")
    require(all(type(value) is int and value >= 0 for value in thresholds.values()),
            "M4 thresholds must be nonnegative integers")
    measurements = report["measurements"]
    require(isinstance(measurements, list) and len(measurements) == 2,
            "M4 decision needs FM-14 and FM-15 measurements")
    by_fixture = {}
    for item in measurements:
        require(isinstance(item, dict), "M4 measurement must be an object")
        fixture = item.get("fixture_id")
        require(fixture in {"FM-14", "FM-15"} and fixture not in by_fixture,
                "invalid or duplicate M4 measurement fixture")
        for key in ("cli_arena_peak_bytes", "frontend_nallocations",
                    "driver_preflight_nallocations"):
            require(type(item.get(key)) is int and item[key] >= 0,
                    f"invalid M4 measurement {key}")
        for key in ("deterministic_sha256", "observational_sha256"):
            require(isinstance(item.get(key), str) and
                    re.fullmatch(r"[0-9a-f]{64}", item[key]) is not None,
                    f"invalid M4 measurement {key}")
        by_fixture[fixture] = item
    require(set(by_fixture) == {"FM-14", "FM-15"}, "M4 measurement set is incomplete")
    require(by_fixture["FM-14"]["cli_arena_peak_bytes"] <=
            thresholds["one_mib_cli_arena_peak_bytes_final"],
            "M4 FM-14 arena threshold exceeded")
    require(by_fixture["FM-15"]["cli_arena_peak_bytes"] <=
            thresholds["four_mib_budget_bytes"], "M4 FM-15 arena threshold exceeded")
    require(by_fixture["FM-14"]["frontend_nallocations"] <=
            thresholds["one_mib_frontend_nallocations_max"],
            "M4 FM-14 frontend allocation threshold exceeded")
    require(by_fixture["FM-15"]["frontend_nallocations"] <=
            thresholds["four_mib_frontend_nallocations_max"],
            "M4 FM-15 frontend allocation threshold exceeded")
    require(by_fixture["FM-14"]["driver_preflight_nallocations"] <=
            thresholds["one_mib_driver_preflight_nallocations_max"],
            "M4 FM-14 preflight allocation threshold exceeded")
    require(by_fixture["FM-15"]["driver_preflight_nallocations"] <=
            thresholds["four_mib_driver_preflight_nallocations_max"],
            "M4 FM-15 preflight allocation threshold exceeded")
    return report


def validate_m4_decision_measurements(report: dict, measurements: list[dict],
                                      output_dir: Path) -> None:
    by_key = {(item["fixture_id"], item["kind"], item["report_kind"]): item
              for item in measurements}
    for item in report["measurements"]:
        fixture = item["fixture_id"]
        core = by_key[(fixture, "Bfb", "deterministic_core")]
        observational = by_key[(fixture, "Bfb", "observational_full")]
        require(item["deterministic_sha256"] == core["sha256"] and
                item["observational_sha256"] == observational["sha256"],
                f"M4 decision report hash drifted: {fixture}")
        core_report = load_json(evidence_file(output_dir, core["path"],
                                              "M4 deterministic measurement"))
        require(item["cli_arena_peak_bytes"] == core_report["cli_arena_peak_bytes"] and
                item["frontend_nallocations"] == sum(
                    stage["nallocations"]
                    for stage in core_report["stages"].values()) and
                item["driver_preflight_nallocations"] ==
                core_report["driver_preflight"]["nallocations"],
                f"M4 decision measurement drifted: {fixture}")


def copy_m4_decision(source: Path, output_dir: Path,
                     measurements: list[dict]) -> list[dict]:
    report = validate_m4_decision(source)
    validate_m4_decision_measurements(report, measurements, output_dir)
    target = output_dir / "evidence/conditional/M4.json"
    digest = copy_artifact(source, target)
    return [{
        "id": "M4", "status": report["status"],
        "evidence": target.relative_to(output_dir).as_posix(), "sha256": digest,
    }]


def copy_long_branch_evidence(log: Path, junit: Path, output_dir: Path) -> list[dict]:
    target_dir = output_dir / "evidence/tests/long-branch"
    log_target = target_dir / "ctest.log"
    junit_target = target_dir / "junit.xml"
    return [
        {"path": log_target.relative_to(output_dir).as_posix(),
         "sha256": copy_artifact(log, log_target)},
        {"path": junit_target.relative_to(output_dir).as_posix(),
         "sha256": copy_artifact(junit, junit_target)},
    ]


def mutation_records(path: Path) -> dict[str, dict]:
    require(path.is_file() and not path.is_symlink(), f"invalid mutation JSONL: {path}")
    records: dict[str, dict] = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        require(bool(line.strip()), f"empty mutation JSONL record at {line_number}")
        try:
            record = json.loads(line)
        except ValueError as exc:
            raise ValueError(f"invalid mutation JSONL record at {line_number}: {exc}") from exc
        require(isinstance(record, dict) and isinstance(record.get("mutant"), str),
                f"mutation JSONL record has no mutant at {line_number}")
        mutant = record["mutant"]
        require(mutant not in records, f"duplicate mutation JSONL record: {mutant}")
        records[mutant] = record
    require(bool(records), "mutation JSONL is empty")
    return records


def report_records(report_dir: Path, phase: str) -> tuple[dict, list[dict]]:
    import acceptance_bundle
    discovered = acceptance_bundle.discover_phase(report_dir, phase)
    return discovered, discovered["records"]


def record_testcase(record: dict, report_dir: Path) -> ET.Element | None:
    evidence = record.get("evidence")
    if not isinstance(evidence, dict) or "junit" not in evidence:
        return None
    relative = evidence["junit"]
    safe_relative(relative, "acceptance JUnit path")
    path = report_dir / relative
    require(path.is_file() and not path.is_symlink(), f"invalid acceptance JUnit: {path}")
    require(file_sha256(path) == evidence.get("junit_sha256"),
            f"acceptance JUnit hash drifted: {path}")
    root = ET.parse(path).getroot()
    matches = [case for case in root.findall(".//testcase")
               if case.get("name") == record["id"]]
    require(len(matches) == 1, f"acceptance JUnit missing {record['id']}: {path}")
    case = matches[0]
    require(not case.findall("failure") and not case.findall("error") and
            not case.findall("skipped") and not case.findall("disabled"),
            f"acceptance JUnit contains non-passing {record['id']}: {path}")
    return copy.deepcopy(case)


def validate_host_acceptance(report_dir: Path, build_dir: Path, commit: str,
                             expected_ids: set[str], include: str,
                             label: str) -> tuple[dict[str, ET.Element], dict, list[dict]]:
    discovered, records = report_records(report_dir, "ctest")
    identity = discovered.get("identity")
    require(isinstance(identity, dict), "host ctest: acceptance identity is missing")
    require(identity.get("schema") == acceptance_bundle.acceptance.SCHEMA,
            "host ctest: unsupported acceptance identity schema")
    require(identity.get("head") == commit,
            "host ctest: acceptance report commit does not match the evidence commit")
    require(identity.get("worktree") == acceptance_bundle.acceptance.worktree_fingerprint(),
            "host ctest: acceptance worktree identity does not match")
    require(identity.get("phase") == "ctest", "host ctest: acceptance phase is not ctest")
    require(identity.get("shard_count") == 1, "host ctest: expected exactly one shard")
    require(identity.get("evidence_shards") == 0,
            f"host ctest: evidence shards are not valid for the {label}")
    require(identity.get("base") is None, "host ctest: unexpected base revision")
    require(identity.get("selection") == {
        "include": [include], "exclude": [], "labels": [],
    }, f"host ctest: selection is not the isolated {label}")
    build_dir = build_dir.resolve()
    expected_identity = {
        "toolchain_sha256": acceptance_bundle.sha256_file(build_dir / "tc-toolchain.json"),
        "cmake_cache_sha256": acceptance_bundle.sha256_file(build_dir / "CMakeCache.txt"),
        "build_artifacts_sha256": acceptance_bundle.acceptance.build_fingerprint(build_dir),
    }
    for field, expected in expected_identity.items():
        require(identity.get(field) == expected,
                f"host ctest: {field} does not match the macOS build artifact")
    require({record.get("id") for record in records} == set(expected_ids),
            f"host ctest: acceptance record set differs for the {label}")
    require(all(record.get("kind") == "ctest" for record in records),
            f"host ctest: acceptance record kind differs for the {label}")
    cases = {}
    for record in records:
        case = record_testcase(record, report_dir)
        require(case is not None,
                f"host ctest: {record['id']} has no JUnit evidence")
        cases[record["id"]] = case
    return cases, discovered, records


def validate_host_testcase(report_dir: Path, build_dir: Path,
                           commit: str) -> tuple[ET.Element, dict, list[dict]]:
    cases, discovered, records = validate_host_acceptance(
        report_dir, build_dir, commit, {HOST_TIME_TEST}, HOST_TIME_INCLUDE,
        "frontend.memory_time test")
    return cases[HOST_TIME_TEST], discovered, records


def copy_host_acceptance(report_dir: Path, discovered: dict, records: list[dict],
                         output_dir: Path, namespace: str = "") -> list[dict]:
    copied = acceptance_bundle.copy_evidence(
        records, report_dir, output_dir, "host-ctest", namespace=namespace)
    states = sorted(report_dir.glob("*/ctest/shard-*-of-*.json"))
    require(len(states) == 1, "host ctest: expected exactly one acceptance state")
    target_dir = output_dir / "evidence/host-ctest"
    if namespace:
        target_dir /= namespace
    state_target = target_dir / "state.json"
    artifacts = [{
        "path": state_target.relative_to(output_dir).as_posix(),
        "sha256": copy_artifact(states[0], state_target),
    }]
    for record in copied:
        evidence = record["evidence"]
        for key, hash_key in (("log", "log_sha256"), ("junit", "junit_sha256")):
            if key in evidence:
                artifacts.append({"path": evidence[key], "sha256": evidence[hash_key]})
    identity_target = target_dir / "identity.json"
    atomic_write(identity_target, (json.dumps(discovered["identity"], indent=2,
                                              sort_keys=True) + "\n").encode("utf-8"))
    artifacts.append({
        "path": identity_target.relative_to(output_dir).as_posix(),
        "sha256": file_sha256(identity_target),
    })
    return artifacts


def aggregate_testcases(report_dirs: list[tuple[Path, str]],
                        predicate) -> dict[str, ET.Element]:
    result: dict[str, ET.Element] = {}
    for report_dir, phase in report_dirs:
        _, records = report_records(report_dir, phase)
        for record in records:
            if not predicate(record):
                continue
            case = record_testcase(record, report_dir)
            if case is None:
                continue
            name = record["id"]
            if name in result:
                require(ET.tostring(result[name]) == ET.tostring(case),
                        f"conflicting JUnit testcase {name}")
            else:
                result[name] = case
    require(bool(result), "acceptance reports contain no matching JUnit testcases")
    return result


def write_junit(path: Path, cases: dict[str, ET.Element]) -> str:
    suite = ET.Element("testsuite", {
        "tests": str(len(cases)), "failures": "0", "errors": "0",
        "skipped": "0", "disabled": "0",
    })
    for name in sorted(cases):
        suite.append(copy.deepcopy(cases[name]))
    atomic_write(path, ET.tostring(suite, encoding="utf-8", xml_declaration=True))
    validate_test_artifact(path, expected_names=set(cases), exact_names=True)
    return file_sha256(path)


def closeout_testcase_from_reports(report_dir: Path) -> ET.Element:
    discovered, records = report_records(report_dir, "closeout")
    require(len(records) == 51, f"closeout report must contain 51 checks, got {len(records)}")
    require(all(record.get("status") == "passed" for record in records),
            "closeout report contains non-passing checks")
    case = ET.Element("testcase", {"name": "closeout", "classname": "closeout"})
    output = ET.SubElement(case, "system-out")
    output.text = "closeout: acceptance gates verified\ncloseout: 51 checks passed\n"
    return case


def validate_report_identities(report_dirs: list[tuple[Path, str]], commit: str) -> None:
    content_identity = None
    for report_dir, phase in report_dirs:
        discovered, _ = report_records(report_dir, phase)
        identity = discovered.get("identity")
        require(isinstance(identity, dict), f"{phase}: acceptance identity is missing")
        require(identity.get("head") == commit,
                f"{phase}: acceptance report commit does not match the evidence commit")
        current = acceptance_bundle.content_identity(identity)
        if content_identity is None:
            content_identity = current
        else:
            require(current == content_identity,
                    f"{phase}: acceptance content identity differs from ctest")


def structured_closeout(report_dir: Path, output_dir: Path,
                        commit: str) -> tuple[dict, Path]:
    _, records = report_records(report_dir, "closeout")
    require(len(records) == 51, f"closeout report must contain 51 checks, got {len(records)}")
    require(all(record.get("status") == "passed" for record in records),
            "closeout report contains non-passing checks")
    copied = acceptance_bundle.copy_evidence(records, report_dir, output_dir, "closeout")
    payload = {
        "schema": "tc-g16-closeout-v1",
        "commit": commit,
        "records": [{"id": record["id"], "status": record["status"],
                     "evidence": record["evidence"]} for record in copied],
    }
    path = output_dir / "evidence/closeout.json"
    atomic_write(path, (json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    validate_closeout_records(payload, commit, output_dir)
    return payload, path


def acceptance_testcases(report_dirs: list[tuple[Path, str]],
                         expected_names: set[str] | None = None,
                         adversarial_only: bool = False) -> dict[str, ET.Element]:
    result: dict[str, ET.Element] = {}
    for report_dir, phase in report_dirs:
        discovered, records = report_records(report_dir, phase)
        for record in records:
            name = record.get("id")
            if not isinstance(name, str):
                continue
            if adversarial_only and not name.startswith("adversarial."):
                continue
            if expected_names is not None and name not in expected_names:
                continue
            case = record_testcase(record, report_dir)
            if case is None:
                continue
            if name in result:
                require(ET.tostring(result[name]) == ET.tostring(case),
                        f"conflicting acceptance testcase {name}")
            else:
                result[name] = case
    require(bool(result), "acceptance reports contain no matching testcases")
    if expected_names is not None:
        require(expected_names <= set(result),
                f"acceptance reports are missing tests: {sorted(expected_names - set(result))}")
    return result


def generate(args: argparse.Namespace) -> dict:
    validate_evidence_build(args.build_dir)
    phase = load_json(PHASE_SPEC)
    manifest = load_json(FIXTURE_MANIFEST)
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    require(commit == args.commit, "evidence commit is not HEAD")
    status = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True)
    require(not status.strip(), "evidence generation requires a clean worktree")
    require(not args.output_dir.is_symlink(), "evidence output directory cannot be a symlink")
    require(not args.output_dir.exists() or not any(args.output_dir.iterdir()),
            "evidence output directory must be new or empty")
    output_dir = args.output_dir.resolve()
    try:
        output_dir.relative_to((ROOT / ".tmp").resolve())
    except ValueError as exc:
        raise ValueError("evidence output must remain beneath .tmp/") from exc
    output_dir.mkdir(parents=True, exist_ok=True)

    supplied = {}
    for value in args.measurement:
        kind, fixture, report_kind, path = parse_measurement(value)
        key = (fixture, kind, report_kind)
        require(key not in supplied, f"duplicate measurement: {key}")
        supplied[key] = path
    required = REQUIRED_MEASUREMENTS[args.gate]
    required_candidate = {key for key in required if key[1] != "B0"}
    require(set(supplied) == required_candidate,
            f"candidate measurement set differs for {args.gate}")

    supplied_binaries = {}
    for value in args.measurement_binary:
        kind, fixture, path = parse_binary(value)
        key = (fixture, kind)
        require(key not in supplied_binaries, f"duplicate measurement binary: {key}")
        supplied_binaries[key] = path
    required_stage_binaries = {(fixture, kind) for fixture, kind, _ in required
                               if kind in STAGE_TAGS}
    require(set(supplied_binaries) == required_stage_binaries,
            "stage measurement binary set differs from the frozen gate contract")

    toolchain_source = args.toolchain_manifest or args.build_dir / "tc-toolchain.json"
    candidate_source = args.candidate_binary or args.build_dir / "tests/tc_frontend_memory_probe"
    provenance_dir = output_dir / "evidence/provenance"
    toolchain_path = provenance_dir / "tc-toolchain.json"
    candidate_path = provenance_dir / "candidate.bin"
    toolchain_hash = copy_artifact(toolchain_source, toolchain_path)
    candidate_hash = copy_binary(candidate_source, candidate_path)
    baseline_hashes = set()
    for fixture_id in sorted({key[0] for key in required if key[1] == "B0"}):
        for key in ("deterministic", "observational"):
            frozen = load_json(ROOT / phase["measurement"]["baseline_reports"]
                               [fixture_id][key]["path"])
            baseline_hashes.add(frozen["build"]["binary_sha256"])
    require(len(baseline_hashes) == 1,
            "frozen B0 reports do not share one baseline binary identity")
    baseline_hash = baseline_hashes.pop()
    if args.baseline_binary is not None:
        require(file_sha256(args.baseline_binary) == baseline_hash,
                "optional baseline binary differs from the frozen B0 identity")
    expected_iterations = phase["metrics"]["time_policy"]["parameters"]["iterations"]
    require(args.time_iterations == expected_iterations,
            "evidence time iterations differ from PhaseSpec")
    require(args.time_warmup_runs >= 0, "evidence time warmup runs are invalid")
    candidate_time_key = (("FM-00", "Bfa", "observational_full") if args.gate == "G16a"
                          else ("FM-14", "Bfb", "observational_full"))
    candidate_time_path = supplied[candidate_time_key]
    baseline_time_path = ROOT / phase["measurement"]["baseline_reports"][
        candidate_time_key[0]]["observational"]["path"]
    time_sampling = {
        "iterations": args.time_iterations,
        "warmup_runs": args.time_warmup_runs,
        "candidate_report_sha256": file_sha256(candidate_time_path),
        "baseline_report_sha256": file_sha256(baseline_time_path),
    }
    provenance = {
        "memory_report_schema_sha256": file_sha256(SCHEMAS["memory_report"]),
        "gate_evidence_schema_sha256": file_sha256(SCHEMAS["gate_evidence"]),
        "fixture_manifest_sha256": file_sha256(FIXTURE_MANIFEST),
        "fixture_manifest_schema_sha256": file_sha256(SCHEMAS["fixture_manifest"]),
        "phase_spec_schema_sha256": file_sha256(SCHEMAS["phase_spec"]),
        "toolchain_manifest_sha256": toolchain_hash,
        "measurement_script_sha256": file_sha256(ROOT / "tests/tools/frontend_memory_baseline.py"),
        "baseline_binary_sha256": baseline_hash,
        "source_tree_sha256": source_tree_sha256(commit),
        "candidate_binary_sha256": candidate_hash,
        "validator_sha256": file_sha256(ROOT / "tests/tools/frontend_memory_contract.py"),
        "toolchain_manifest_path": toolchain_path.relative_to(output_dir).as_posix(),
        "candidate_binary_path": candidate_path.relative_to(output_dir).as_posix(),
        "time_sampling": time_sampling,
    }

    measurements = []
    binary_cache: dict[tuple[str, str], tuple[str, str]] = {}
    for fixture, kind, report_kind in sorted(required):
        if kind == "B0":
            baseline_key = "deterministic" if report_kind == "deterministic_core" \
                else "observational"
            source = ROOT / phase["measurement"]["baseline_reports"][fixture][baseline_key]["path"]
            binary_source = None
            expected_commit = phase["freeze"]["commit"]
        else:
            source = supplied[(fixture, kind, report_kind)]
            binary_source = candidate_source if kind in {"Bfa", "Bfb"} \
                else supplied_binaries[(fixture, kind)]
            expected_commit = annotated_tag_commit(STAGE_TAGS[kind], kind) \
                if kind in STAGE_TAGS else commit
        report = load_json(source)
        require(report["report_kind"] == report_kind,
                f"report kind mismatch: {fixture}/{kind}")
        require(report["build"]["commit"] == expected_commit,
                f"report commit mismatch: {fixture}/{kind}")
        require(report["build"]["toolchain_manifest_sha256"] == toolchain_hash,
                f"report toolchain mismatch: {fixture}/{kind}")
        if kind != "B0":
            require(report["build"]["source_tree_sha256"] ==
                    source_tree_sha256(expected_commit),
                    f"report source tree mismatch: {fixture}/{kind}")
        binary_key = (fixture, kind)
        binary_target = output_dir / "evidence/binaries" / f"{fixture}-{kind}.bin"
        binary_relative, binary_hash = measurement_binary_artifact(
            binary_source, binary_target, output_dir, binary_key, binary_cache,
            baseline_hash)
        require(report["build"]["binary_sha256"] == binary_hash,
                f"report binary mismatch: {fixture}/{kind}")
        target = output_dir / "evidence/measurements" / \
            f"{fixture}-{kind}-{report_kind}.json"
        digest = copy_artifact(source, target)
        measurements.append({
            "kind": kind, "fixture_id": fixture, "report_kind": report_kind,
            "path": target.relative_to(output_dir).as_posix(),
            "sha256": digest, "report_schema": "tc-frontend-memory-v1",
            "commit": expected_commit,
            "source_tree_sha256": report["build"]["source_tree_sha256"],
            "binary_path": binary_relative, "binary_sha256": binary_hash,
        })
        if kind != "B0":
            b0 = load_json(ROOT / phase["measurement"]["baseline_reports"][fixture]
                           ["deterministic"]["path"])
            validate_report_thresholds(report, phase, b0)

    require(args.ctest_report_dir is not None and args.gates_report_dir is not None and
            args.closeout_report_dir is not None,
            "ctest, gates and closeout acceptance report directories are required")
    report_dirs = [
        (args.ctest_report_dir.resolve(), "ctest"),
        (args.gates_report_dir.resolve(), "gates"),
        (args.closeout_report_dir.resolve(), "closeout"),
    ]
    validate_report_identities(report_dirs, commit)
    require(args.long_branch_log is not None and args.long_branch_junit is not None,
            "long-branch log and JUnit evidence are required")
    validate_long_branch_log(args.long_branch_log)
    validate_long_branch_junit(args.long_branch_junit)
    long_branch_cases = testcases(args.long_branch_junit)
    require(set(long_branch_cases) == {LONG_BRANCH_TEST},
            "long-branch JUnit must contain exactly the required test")
    long_branch_artifacts = copy_long_branch_evidence(
        args.long_branch_log, args.long_branch_junit, output_dir)
    full_cases = aggregate_testcases(
        report_dirs, lambda record: record.get("kind") == "ctest")
    require(LONG_BRANCH_TEST not in full_cases,
            "long-branch evidence must remain isolated from hosted core reports")
    host_artifacts = []
    if args.host_ctest_report_dir is not None:
        host_report_dir = args.host_ctest_report_dir.resolve()
        host_case, host_discovered, host_records = validate_host_testcase(
            host_report_dir, args.build_dir, commit)
        require(HOST_TIME_TEST not in full_cases,
                "host ctest: frontend.memory_time duplicates a Linux testcase")
        full_cases[HOST_TIME_TEST] = host_case
        host_artifacts = copy_host_acceptance(
            host_report_dir, host_discovered, host_records, output_dir)
    g16c_host_dir = getattr(args, "g16c_host_ctest_report_dir", None)
    if g16c_host_dir is not None:
        g16c_host_dir = g16c_host_dir.resolve()
        g16c_cases, g16c_discovered, g16c_records = validate_host_acceptance(
            g16c_host_dir, args.build_dir, commit,
            set(acceptance_bundle.G16C_HOST_CTEST_IDS), G16C_HOST_INCLUDE,
            "G16c host-only test set")
        require(not (set(g16c_cases) & set(full_cases)),
                "host ctest: G16c host-only tests duplicate Linux or memory-time evidence")
        full_cases.update(g16c_cases)
        host_artifacts += copy_host_acceptance(
            g16c_host_dir, g16c_discovered, g16c_records, output_dir,
            namespace="g16c")
    adversarial_cases = aggregate_testcases(
        [report_dirs[1]], lambda record: record.get("id", "").startswith("adversarial."))
    closeout_case = closeout_testcase_from_reports(report_dirs[2][0])
    closeout, closeout_path = structured_closeout(report_dirs[2][0], output_dir, commit)
    tests = []
    for index, name in enumerate(sorted(expected_tests(phase, args.gate))):
        target = output_dir / "evidence/tests" / f"{index:02d}-{re.sub(r'[^A-Za-z0-9_.-]', '_', name)}.xml"
        if name == "ctest.full_regression":
            digest = write_junit(target, full_cases)
        elif name == "ctest.adversarial":
            digest = write_junit(target, adversarial_cases)
        elif name == "closeout":
            digest = write_testcase(target, closeout_case)
        else:
            case = full_cases.get(name, adversarial_cases.get(name,
                                                              long_branch_cases.get(name)))
            require(case is not None, f"missing CTest evidence: {name}")
            digest = write_testcase(target, case)
        tests.append({"name": name, "result": "pass",
                      "evidence": target.relative_to(output_dir).as_posix(), "sha256": digest})

    records = mutation_records(args.mutation_jsonl)
    mutations = []
    for index, label in enumerate(phase["adversarial_mutations"]):
        mutant = MUTATION_MAP[label]
        require(mutant in records, f"mutation was not recorded: {label} ({mutant})")
        target = output_dir / "evidence/mutations" / f"{index:02d}.json"
        atomic_write(target, (json.dumps(records[mutant], sort_keys=True) + "\n").encode(
            "utf-8"))
        validate_mutation_artifact(target, mutant, commit)
        mutations.append({"id": label, "killed": True,
                          "evidence": target.relative_to(output_dir).as_posix(),
                          "sha256": file_sha256(target)})

    candidate_report_key = (("FM-00", "Bfa", "deterministic_core")
                            if args.gate == "G16a"
                            else ("FM-14", "Bfb", "deterministic_core"))
    candidate_report = load_json(supplied[candidate_report_key])
    require(args.asan_junit is not None, "ASan JUnit evidence is required")
    validate_reproducible_report(args.reproducible_report, candidate_hash,
                                 candidate_report,
                                 expected_phase=candidate_report["phase"],
                                 expected_fixture=candidate_report["fixture_id"])
    validate_asan_log(args.asan_log)
    validate_asan_junit(args.asan_junit)
    stress = validate_stress_report(
        args.stress_report,
        evidence={"commit": commit, "provenance": provenance,
                  "measurements": measurements},
        evidence_root=output_dir, phase=phase, manifest=manifest)
    supplemental = {
        "stress": copy_stress_evidence(args.stress_report, output_dir),
        "reproducible": copy_reproducible_evidence(args.reproducible_report, output_dir),
        "asan": copy_asan_evidence(args.asan_log, args.asan_junit, output_dir),
    }
    artifact_sources = [args.baseline_binary, args.mutation_jsonl, toolchain_source]
    artifact_sources = [source for source in artifact_sources if source is not None]
    artifact_sources.extend(args.artifact)
    artifacts = list(host_artifacts) + long_branch_artifacts
    seen = set()
    for index, source in enumerate(artifact_sources):
        require(source.is_file() and not source.is_symlink(), f"invalid artifact: {source}")
        source = source.resolve()
        require(source not in seen, f"duplicate artifact source: {source}")
        seen.add(source)
        target = output_dir / "evidence/artifacts" / f"{index:02d}-{source.name}"
        digest = copy_artifact(source, target)
        artifacts.append({"path": target.relative_to(output_dir).as_posix(), "sha256": digest})

    fixture_ids = {"FM-00", "FM-SMALL"} if args.gate == "G16a" else {"FM-14", "FM-15"}
    fixtures = [{"id": item["id"], "source_bytes": item["source_bytes"],
                 "sha256": item["sha256"]} for item in manifest["fixtures"]
                if item["id"] in fixture_ids]
    generated_at = args.generated_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    conditional_items = copy_m4_decision(args.m4_decision, output_dir, measurements) \
        if args.gate == "G16b" else []
    bundle = {
        "schema": "tc-g16-evidence-v2", "gate": args.gate,
        "generated_at": generated_at, "commit": commit,
        "phase_spec_sha256": file_sha256(PHASE_SPEC),
        "provenance": provenance,
        "fixtures": fixtures, "measurements": measurements, "tests": tests,
        "adversarial_mutations": mutations, "closeout": closeout,
        "conditional_items": conditional_items,
        "artifacts": artifacts, "rollback_tag": gate_tag(phase, args.gate),
        "decision": {"result": "pass", "reason": "all frozen G16 artifacts validated"},
    }
    bundle["supplemental"] = supplemental
    artifacts.append({"path": closeout_path.relative_to(output_dir).as_posix(),
                      "sha256": file_sha256(closeout_path)})
    result = validate_evidence(bundle, phase, expected_tests(phase, args.gate),
                               set(phase["adversarial_mutations"]), evidence_root=output_dir,
                               expected_full_tests=(
                                   ctest_test_names(args.build_dir) -
                                   {"conformance.s10_long_branch"}),
                               expected_adversarial_tests={
                                   name for name in ctest_test_names(args.build_dir)
                                   if name.startswith("adversarial.")})
    bundle_path = output_dir / "g16-evidence.json"
    atomic_write(bundle_path, (json.dumps(bundle, indent=2) + "\n").encode("utf-8"))
    return {"output": str(bundle_path), **result}


def selftest() -> dict:
    phase = load_json(PHASE_SPEC)
    require(set(MUTATION_MAP) == set(phase["adversarial_mutations"]),
            "mutation map does not cover the frozen PhaseSpec")
    mutation_tree = ast.parse((ROOT / "tests/adversarial/mutation_test.py").read_text(
        encoding="utf-8"))
    mutant_names = set()
    for node in ast.walk(mutation_tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and key.value == "name" and \
                        isinstance(value, ast.Constant) and isinstance(value.value, str):
                    mutant_names.add(value.value)
    require(bool(mutant_names) and set(MUTATION_MAP.values()) <= mutant_names,
            "mutation map references unknown mutants")
    require(parse_measurement("Bfa:FM-00=.tmp/report.json") ==
            ("Bfa", "FM-00", "deterministic_core", Path(".tmp/report.json")),
            "measurement parser failed")
    require(parse_measurement(
        "Bfa:FM-00:observational_full=.tmp/report.json") ==
        ("Bfa", "FM-00", "observational_full", Path(".tmp/report.json")),
        "observational measurement parser failed")
    try:
        parse_measurement("../escape")
    except ValueError:
        pass
    else:
        raise ValueError("measurement parser accepted an invalid value")
    require(mutation_kill("di-candidate-omission: killed by test"), "kill parser failed")
    require(not mutation_kill("di-candidate-omission: SURVIVED"), "kill parser accepted survival")
    require("frontend.memory_stress" in expected_tests(phase, "G16a"),
            "G16a test set is missing the stress entry")
    require("frontend.memory_stress" in expected_tests(phase, "G16b"),
            "G16b test set is missing the stress entry")
    with tempfile.TemporaryDirectory(prefix="frontend-evidence-selftest-", dir=ROOT / ".tmp") as tmp:
        root = Path(tmp)
        binary = root / "candidate.bin"
        binary.write_bytes(b"candidate")
        binary_cache = {}
        binary_target = root / "evidence/binaries/FM-00-Bfa.bin"
        binary_artifact = measurement_binary_artifact(
            binary, binary_target, root, ("FM-00", "Bfa"), binary_cache, "a" * 64)
        require(binary_artifact == (
            "evidence/binaries/FM-00-Bfa.bin", sha256_bytes(b"candidate")),
            "measurement binary artifact path was not retained")
        require(measurement_binary_artifact(
            binary, binary_target, root, ("FM-00", "Bfa"), binary_cache,
            "a" * 64) == binary_artifact,
            "measurement binary artifact cache changed identity")
        require(measurement_binary_artifact(
            None, binary_target, root, ("FM-00", "B0"), binary_cache,
            "a" * 64) == (None, "a" * 64),
            "frozen B0 measurement binary identity changed")
        build = root / "build"
        build.mkdir()
        compiler_dir = build / "CMakeFiles/4.4.2"
        compiler_dir.mkdir(parents=True)
        (compiler_dir / "CMakeCCompiler.cmake").write_text(
            'set(CMAKE_C_COMPILER "/usr/bin/clang")\n', encoding="utf-8")
        (build / "tc-toolchain.json").write_text(json.dumps({
            "schema": 1, "tools": {"clang": "/usr/bin/clang"},
        }), encoding="utf-8")
        cache = build / "CMakeCache.txt"
        cache.write_text(
            "CMAKE_BUILD_TYPE:STRING=Release\n"
            "TC_FRONTEND_MEMORY_STATS:BOOL=ON\n"
            "CMAKE_C_FLAGS:STRING=\n", encoding="utf-8")
        validate_evidence_build(build)
        cache.write_text(
            "CMAKE_BUILD_TYPE:STRING=Release\n"
            "TC_FRONTEND_MEMORY_STATS:BOOL=ON\n"
            "CMAKE_C_FLAGS:STRING=-fsanitize=address\n", encoding="utf-8")
        try:
            validate_evidence_build(build)
        except ValueError:
            pass
        else:
            raise ValueError("evidence build check accepted sanitizer flags")
        (build / "tc-toolchain.json").write_text(json.dumps({
            "schema": 1, "tools": {"clang": "/forged/clang"},
        }), encoding="utf-8")
        try:
            validate_evidence_build(build)
        except ValueError:
            pass
        else:
            raise ValueError("evidence build check accepted a compiler identity mismatch")
        passing = root / "pass.xml"
        passing.write_text('<testsuite tests="1" failures="0" skipped="0">'
                           '<testcase name="pass"/></testsuite>', encoding="utf-8")
        require(set(testcases(passing)) == {"pass"}, "JUnit extraction failed")
        failing = root / "fail.xml"
        failing.write_text('<testsuite tests="1" failures="1" skipped="0">'
                           '<testcase name="fail"><failure/></testcase></testsuite>',
                           encoding="utf-8")
        try:
            testcases(failing)
        except (ValueError, ET.ParseError):
            pass
        else:
            raise ValueError("JUnit extraction accepted a failure")
        escaping = root / "escaping-stress.json"
        escaping.write_text(json.dumps({
            "schema": "tc-frontend-memory-stress-v1",
            "fixtures": [{
                "fixture_id": fixture, "path": "../escape.json", "sha256": "0" * 64,
                "cli_arena_peak_bytes": 0, "frontend_nallocations": 0,
                "driver_preflight_nallocations": 0, "thresholds": 0, "warnings": [],
            } for fixture in ("FM-00", "FM-14", "FM-15")],
            "reports": [{}, {}, {}],
        }), encoding="utf-8")
        try:
            validate_stress_report(escaping)
        except ValueError:
            pass
        else:
            raise ValueError("stress report accepted a path escape")
        stress_evidence = {
            "commit": "a" * 40,
            "provenance": {
                "source_tree_sha256": "b" * 64,
                "candidate_binary_sha256": "c" * 64,
                "toolchain_manifest_sha256": "d" * 64,
                "measurement_script_sha256": "e" * 64,
                "fixture_manifest_sha256": "f" * 64,
            },
        }
        stress_report = {
            "phase": "Bfa", "report_kind": "deterministic_core",
            "fixture_id": "FM-00", "fixture_manifest_sha256": "f" * 64,
            "build": {
                "commit": "a" * 40, "source_tree_sha256": "b" * 64,
                "binary_sha256": "c" * 64,
                "toolchain_manifest_sha256": "d" * 64,
                "measurement_script_sha256": "e" * 64,
                "worktree_dirty": False,
            },
        }
        validate_stress_identity(stress_report, "FM-00", stress_evidence)
        stress_report["build"]["binary_sha256"] = "0" * 64
        try:
            validate_stress_identity(stress_report, "FM-00", stress_evidence)
        except ValueError:
            pass
        else:
            raise ValueError("stress identity check accepted a forged binary")
        candidate_report = load_json(
            ROOT / phase["measurement"]["baseline_reports"]["FM-00"]
            ["deterministic"]["path"])
        candidate_report["phase"] = "Bfa"
        report_references = []
        for name in ("a", "b"):
            retained = root / f"reproducible-{name}.json"
            retained.write_text(json.dumps(candidate_report), encoding="utf-8")
            report_references.append({"path": retained.name,
                                      "sha256": file_sha256(retained)})
        candidate_digest = hashlib.sha256(
            json.dumps(candidate_report, sort_keys=True).encode("utf-8")).hexdigest()
        reproducible = root / "reproducible.json"
        reproducible.write_text(json.dumps({
            "schema": "tc-frontend-memory-reproducible-v1", "status": "passed",
            "binary_sha256": "c" * 64,
            "report_sha256": [candidate_digest, candidate_digest], "builds": 2,
            "reports": report_references,
        }), encoding="utf-8")
        validate_reproducible_report(reproducible, "c" * 64, candidate_report)
        forged = json.loads(reproducible.read_text(encoding="utf-8"))
        forged["binary_sha256"] = "0" * 64
        reproducible.write_text(json.dumps(forged), encoding="utf-8")
        try:
            validate_reproducible_report(reproducible, "c" * 64, candidate_report)
        except ValueError:
            pass
        else:
            raise ValueError("reproducible report accepted a forged candidate binary")
        forged["binary_sha256"] = "c" * 64
        forged["report_sha256"] = ["0" * 64, "0" * 64]
        reproducible.write_text(json.dumps(forged), encoding="utf-8")
        try:
            validate_reproducible_report(reproducible, "c" * 64, candidate_report)
        except ValueError:
            pass
        else:
            raise ValueError("reproducible report accepted a different candidate report")
        asan_log = root / "asan.log"
        asan_count = len(ASAN_TESTS)
        asan_text = "".join(
            f"{index}/{asan_count} Test #{index}: {name}  Passed\n"
            for index, name in enumerate(sorted(ASAN_TESTS), 1))
        asan_text += f"100% tests passed, 0 tests failed out of {asan_count}\n"
        asan_log.write_text(asan_text, encoding="utf-8")
        validate_asan_log(asan_log)
        asan_junit = root / "asan.xml"
        cases = "".join(f'<testcase name="{name}"/>' for name in sorted(ASAN_TESTS))
        asan_junit.write_text(
            f'<testsuite tests="{asan_count}" failures="0" errors="0" skipped="0" disabled="0">'
            f'{cases}</testsuite>', encoding="utf-8")
        validate_asan_junit(asan_junit)
        asan_names = sorted(ASAN_TESTS | ASAN_FIXTURE_SETUPS)
        asan_text = "".join(
            f"{index}/{len(asan_names)} Test #{index}: {name}  Passed\n"
            for index, name in enumerate(asan_names, 1))
        asan_text += f"100% tests passed, 0 tests failed out of {len(asan_names)}\n"
        asan_log.write_text(asan_text, encoding="utf-8")
        validate_asan_log(asan_log)
        asan_cases = "".join(f'<testcase name="{name}"/>' for name in asan_names)
        asan_junit.write_text(
            f'<testsuite tests="{len(asan_names)}" failures="0" errors="0" skipped="0" disabled="0">'
            f'{asan_cases}</testsuite>', encoding="utf-8")
        validate_asan_junit(asan_junit)
        asan_junit.write_text(
            f'<testsuite tests="{len(asan_names)}" failures="0" errors="0" skipped="0" disabled="0">'
            f'{cases}<testcase name="unrelated"/></testsuite>', encoding="utf-8")
        try:
            validate_asan_junit(asan_junit)
        except ValueError:
            pass
        else:
            raise ValueError("ASan JUnit accepted an unrelated testcase")
        asan_log.write_text("1/7 tests passed\nERROR: AddressSanitizer: failure\n",
                            encoding="utf-8")
        try:
            validate_asan_log(asan_log)
        except ValueError:
            pass
        else:
            raise ValueError("ASan log accepted a sanitizer failure")
        long_branch_log = root / "long-branch.log"
        long_branch_log.write_text(
            f"1/1 Test #1: {LONG_BRANCH_TEST}  Passed\n"
            "100% tests passed, 0 tests failed out of 1\n", encoding="utf-8")
        validate_long_branch_log(long_branch_log)
        long_branch_junit = root / "long-branch.xml"
        long_branch_junit.write_text(
            '<testsuite tests="1" failures="0" errors="0" skipped="0" disabled="0">'
            f'<testcase name="{LONG_BRANCH_TEST}"/></testsuite>', encoding="utf-8")
        validate_long_branch_junit(long_branch_junit)
        m4_decision = root / "M4.json"
        m4_decision.write_text(json.dumps({
            "schema": "tc-g16b-m4-decision-v1",
            "id": "M4",
            "status": "not_applicable",
            "reason": "selftest",
            "thresholds": phase["metrics"]["frozen_thresholds"]["G16b"],
            "measurements": [{
                "fixture_id": fixture,
                "cli_arena_peak_bytes": 0,
                "frontend_nallocations": 0,
                "driver_preflight_nallocations": 0,
                "deterministic_sha256": "0" * 64,
                "observational_sha256": "0" * 64,
            } for fixture in ("FM-14", "FM-15")],
            "counts_as_delivered_capability": False,
        }), encoding="utf-8")
        validate_m4_decision(m4_decision)
        m4_valid = json.loads(m4_decision.read_text(encoding="utf-8"))
        forged = json.loads(m4_decision.read_text(encoding="utf-8"))
        forged["measurements"][0]["cli_arena_peak_bytes"] = \
            forged["thresholds"]["one_mib_cli_arena_peak_bytes_final"] + 1
        m4_decision.write_text(json.dumps(forged), encoding="utf-8")
        try:
            validate_m4_decision(m4_decision)
        except ValueError:
            pass
        else:
            raise ValueError("M4 decision validator accepted an over-threshold measurement")
        m4_root = root / "m4-evidence"
        m4_root.mkdir()
        m4_measurements = []
        for item in m4_valid["measurements"]:
            fixture = item["fixture_id"]
            core_path = m4_root / f"{fixture}-core.json"
            observational_path = m4_root / f"{fixture}-observational.json"
            core_payload = {
                "cli_arena_peak_bytes": 0,
                "stages": {"lex": {"nallocations": 0}},
                "driver_preflight": {"nallocations": 0},
            }
            core_path.write_text(json.dumps(core_payload), encoding="utf-8")
            observational_path.write_text(json.dumps(core_payload), encoding="utf-8")
            item["deterministic_sha256"] = file_sha256(core_path)
            item["observational_sha256"] = file_sha256(observational_path)
            m4_measurements.extend([
                {"fixture_id": fixture, "kind": "Bfb",
                 "report_kind": "deterministic_core", "path": core_path.name,
                 "sha256": item["deterministic_sha256"]},
                {"fixture_id": fixture, "kind": "Bfb",
                 "report_kind": "observational_full", "path": observational_path.name,
                 "sha256": item["observational_sha256"]},
            ])
        validate_m4_decision_measurements(m4_valid, m4_measurements, m4_root)
        m4_valid["measurements"][0]["deterministic_sha256"] = "0" * 64
        try:
            validate_m4_decision_measurements(m4_valid, m4_measurements, m4_root)
        except ValueError:
            pass
        else:
            raise ValueError("M4 decision validator accepted a drifted report hash")
        long_branch_log.write_text("1/1 tests passed\n", encoding="utf-8")
        try:
            validate_long_branch_log(long_branch_log)
        except ValueError:
            pass
        else:
            raise ValueError("long-branch log accepted an incomplete run")
        mutation = root / "mutation.json"
        mutation.write_text(json.dumps({
            "schema": "tc-g16-mutation-v1", "mutant": "di-candidate-omission",
            "killed": True, "kill_kind": "test", "test_id": "frontend.memory_di",
            "exit_code": 1, "expected_failure": True, "commit": "0" * 40,
            "file": "src/frontend/sem.c", "target": "tc_frontend_memory_probe",
            "command": ["mutation-test"],
        }), encoding="utf-8")
        validate_mutation_artifact(mutation, "di-candidate-omission")
        mutation.write_text("not killed by any test; mutation survived\n",
                            encoding="utf-8")
        try:
            validate_mutation_artifact(mutation)
        except ValueError:
            pass
        else:
            raise ValueError("mutation validator accepted a false kill")
        acceptance = acceptance_bundle.acceptance
        identity = {
            "head": "a" * 40, "worktree": "b" * 64,
            "build_dir": str(root / "build"), "toolchain_sha256": "c" * 64,
            "cmake_cache_sha256": "d" * 64, "build_artifacts_sha256": "e" * 64,
            "base": None,
        }
        for phase, name in (("ctest", "frontend.memory_baseline"),
                            ("gates", "adversarial.frontend_memory")):
            report_dir = root / phase
            report_dir.mkdir()
            log = report_dir / f"{name}.log"
            junit = report_dir / f"{name}.xml"
            log.write_bytes(b"passed\n")
            junit.write_text('<testsuite tests="1" failures="0" skipped="0">'
                             f'<testcase name="{name}"/></testsuite>',
                             encoding="utf-8")
            phase_identity = dict(identity, phase=phase, shard_count=1,
                                  test_jobs=1, selection={})
            identity_hash = acceptance.sha256_bytes(
                acceptance.canonical_json(phase_identity))
            record = acceptance.item_record(
                acceptance.Item(id=name, kind="ctest"), acceptance.PASSED,
                evidence=acceptance.evidence_record(log, report_dir, junit))
            acceptance.write_state(
                acceptance.state_path(report_dir, identity_hash, phase, 0, 1),
                phase_identity, identity_hash, phase, 0, 1,
                acceptance.PASSED, [record])
        aggregated = acceptance_testcases(
            [(root / "ctest", "ctest"), (root / "gates", "gates")],
            expected_names={"frontend.memory_baseline", "adversarial.frontend_memory"})
        require(set(aggregated) == {"frontend.memory_baseline", "adversarial.frontend_memory"},
                "acceptance JUnit aggregation failed")
        host_build = root / "host-build"
        host_build.mkdir()
        (host_build / "tc-toolchain.json").write_text(
            json.dumps({"schema": 1, "tools": {"clang": "/opt/homebrew/bin/clang"}}),
            encoding="utf-8")
        (host_build / "CMakeCache.txt").write_text(
            "CMAKE_BUILD_TYPE:STRING=Release\n", encoding="utf-8")
        (host_build / "src/driver").mkdir(parents=True)
        (host_build / "src/driver/tc").write_bytes(b"host candidate")
        host_report = root / "host-ctest"
        host_report.mkdir()
        host_log = host_report / "frontend.memory_time.log"
        host_junit = host_report / "frontend.memory_time.xml"
        host_log.write_bytes(b"passed\n")
        host_junit.write_text(
            '<testsuite tests="1" failures="0" errors="0" skipped="0" disabled="0">'
            '<testcase name="frontend.memory_time"/></testsuite>', encoding="utf-8")
        host_commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        host_identity = {
            "schema": acceptance.SCHEMA, "head": host_commit,
            "worktree": acceptance.worktree_fingerprint(),
            "build_dir": str(host_build), "toolchain_sha256": acceptance.sha256_file(
                host_build / "tc-toolchain.json"),
            "cmake_cache_sha256": acceptance.sha256_file(host_build / "CMakeCache.txt"),
            "build_artifacts_sha256": acceptance.build_fingerprint(host_build),
            "phase": "ctest", "shard_count": 1, "evidence_shards": 0,
            "test_jobs": 1, "selection": {
                "include": [HOST_TIME_INCLUDE], "exclude": [], "labels": [],
            }, "base": None,
        }
        host_identity_hash = acceptance.sha256_bytes(
            acceptance.canonical_json(host_identity))
        host_record = acceptance.item_record(
            acceptance.Item(id=HOST_TIME_TEST, kind="ctest"), acceptance.PASSED,
            evidence=acceptance.evidence_record(host_log, host_report, host_junit))
        acceptance.write_state(
            acceptance.state_path(host_report, host_identity_hash, "ctest", 0, 1),
            host_identity, host_identity_hash, "ctest", 0, 1,
            acceptance.PASSED, [host_record])
        host_case, host_discovered, host_records = validate_host_testcase(
            host_report, host_build, host_commit)
        require(host_case.get("name") == HOST_TIME_TEST and len(host_records) == 1,
                "isolated host time acceptance validation failed")
        host_output = root / "host-output"
        host_output.mkdir()
        host_artifacts = copy_host_acceptance(
            host_report, host_discovered, host_records, host_output)
        require(len(host_artifacts) == 4 and all(
            file_sha256(host_output / item["path"]) == item["sha256"]
            for item in host_artifacts), "host acceptance artifacts were not retained")
        g16c_host_report = root / "g16c-host-ctest"
        g16c_host_report.mkdir()
        g16c_records = []
        for name in sorted(acceptance_bundle.G16C_HOST_CTEST_IDS):
            log = g16c_host_report / f"{name}.log"
            junit = g16c_host_report / f"{name}.xml"
            log.write_bytes(b"passed\n")
            junit.write_text(
                '<testsuite tests="1" failures="0" errors="0" skipped="0" disabled="0">'
                f'<testcase name="{name}"/></testsuite>', encoding="utf-8")
            g16c_records.append(acceptance.item_record(
                acceptance.Item(id=name, kind="ctest"), acceptance.PASSED,
                evidence=acceptance.evidence_record(log, g16c_host_report, junit)))
        g16c_identity = dict(host_identity, selection={
            "include": [G16C_HOST_INCLUDE], "exclude": [], "labels": [],
        })
        g16c_identity_hash = acceptance.sha256_bytes(
            acceptance.canonical_json(g16c_identity))
        acceptance.write_state(
            acceptance.state_path(g16c_host_report, g16c_identity_hash, "ctest", 0, 1),
            g16c_identity, g16c_identity_hash, "ctest", 0, 1,
            acceptance.PASSED, g16c_records)
        g16c_cases, g16c_discovered, g16c_records = validate_host_acceptance(
            g16c_host_report, host_build, host_commit,
            set(acceptance_bundle.G16C_HOST_CTEST_IDS), G16C_HOST_INCLUDE,
            "G16c host-only test set")
        require(set(g16c_cases) == set(acceptance_bundle.G16C_HOST_CTEST_IDS),
                "isolated G16c host acceptance validation failed")
        g16c_output = root / "g16c-host-output"
        g16c_output.mkdir()
        g16c_artifacts = copy_host_acceptance(
            g16c_host_report, g16c_discovered, g16c_records, g16c_output,
            namespace="g16c")
        require(g16c_artifacts and all(
            file_sha256(g16c_output / item["path"]) == item["sha256"]
            for item in g16c_artifacts), "G16c host acceptance artifacts were not retained")
    return {"mutations": len(MUTATION_MAP), "negative_cases": 10}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gate", choices=("G16a", "G16b"), default="G16a")
    parser.add_argument("--build-dir", type=Path, default=ROOT / ".tmp/build-0.0.52")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--commit", default="")
    parser.add_argument("--measurement", action="append", default=[])
    parser.add_argument("--measurement-binary", action="append", default=[])
    parser.add_argument("--baseline-binary", type=Path,
                        help="optional independent B0 binary identity check")
    parser.add_argument("--candidate-binary", type=Path)
    parser.add_argument("--toolchain-manifest", type=Path)
    parser.add_argument("--ctest-report-dir", type=Path)
    parser.add_argument("--gates-report-dir", type=Path)
    parser.add_argument("--closeout-report-dir", type=Path)
    parser.add_argument("--host-ctest-report-dir", type=Path,
                        help="isolated macOS frontend.memory_time acceptance report")
    parser.add_argument("--g16c-host-ctest-report-dir", type=Path,
                        help="isolated macOS G16c host-only acceptance report")
    parser.add_argument("--mutation-jsonl", type=Path)
    parser.add_argument("--stress-report", type=Path)
    parser.add_argument("--reproducible-report", type=Path)
    parser.add_argument("--asan-log", type=Path)
    parser.add_argument("--asan-junit", type=Path)
    parser.add_argument("--long-branch-log", type=Path)
    parser.add_argument("--long-branch-junit", type=Path)
    parser.add_argument("--m4-decision", type=Path)
    parser.add_argument("--artifact", action="append", type=Path, default=[])
    parser.add_argument("--generated-at")
    parser.add_argument("--time-iterations", type=int)
    parser.add_argument("--time-warmup-runs", type=int, default=0)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            result = selftest()
        else:
            if args.output_dir is None:
                parser.error("--output-dir is required")
            required = ("ctest_report_dir", "gates_report_dir", "closeout_report_dir",
                        "mutation_jsonl", "stress_report", "reproducible_report",
                        "asan_log", "asan_junit")
            for name in required:
                if getattr(args, name) is None:
                    parser.error(f"--{name.replace('_', '-')} is required")
            if not args.commit:
                args.commit = subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
            if args.gate == "G16b" and args.m4_decision is None:
                parser.error("--m4-decision is required for G16b")
            if args.gate == "G16a" and args.m4_decision is not None:
                parser.error("--m4-decision is only valid for G16b")
            if args.time_iterations is None:
                parser.error("--time-iterations is required")
            result = generate(args)
    except (OSError, ValueError, ContractError, ET.ParseError,
            subprocess.SubprocessError, acceptance_bundle.BundleError) as exc:
        print(f"frontend-memory evidence: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
