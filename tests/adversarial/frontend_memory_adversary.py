#!/usr/bin/env python3
"""Adversarial checks for 0.0.52 frontend-memory contracts and evidence."""

from __future__ import annotations

import copy
from contextlib import contextmanager
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/tools"))
CONTRACT_PATH = ROOT / "tests/tools/frontend_memory_contract.py"
SPEC = importlib.util.spec_from_file_location("frontend_memory_contract", CONTRACT_PATH)
if SPEC is None or SPEC.loader is None:
    raise SystemExit("cannot load frontend memory contract")
contract = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = contract
SPEC.loader.exec_module(contract)

GATE_PATH = ROOT / "tests/tools/frontend_memory_gate_reports.py"
GATE_SPEC = importlib.util.spec_from_file_location("frontend_memory_gate_reports", GATE_PATH)
if GATE_SPEC is None or GATE_SPEC.loader is None:
    raise SystemExit("cannot load frontend memory gate reports")
gate = importlib.util.module_from_spec(GATE_SPEC)
sys.modules[GATE_SPEC.name] = gate
GATE_SPEC.loader.exec_module(gate)

REPRO_PATH = ROOT / "tests/tools/frontend_memory_reproducible.py"
REPRO_SPEC = importlib.util.spec_from_file_location("frontend_memory_reproducible", REPRO_PATH)
if REPRO_SPEC is None or REPRO_SPEC.loader is None:
    raise SystemExit("cannot load frontend memory reproducible checker")
repro = importlib.util.module_from_spec(REPRO_SPEC)
sys.modules[REPRO_SPEC.name] = repro
REPRO_SPEC.loader.exec_module(repro)

EVIDENCE_PATH = ROOT / "tests/tools/frontend_memory_evidence.py"
EVIDENCE_SPEC = importlib.util.spec_from_file_location(
    "frontend_memory_evidence", EVIDENCE_PATH)
if EVIDENCE_SPEC is None or EVIDENCE_SPEC.loader is None:
    raise SystemExit("cannot load frontend memory evidence generator")
evidence = importlib.util.module_from_spec(EVIDENCE_SPEC)
sys.modules[EVIDENCE_SPEC.name] = evidence
EVIDENCE_SPEC.loader.exec_module(evidence)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def expect_reject(label: str, function, value) -> None:
    try:
        function(value)
    except contract.ContractError:
        return
    raise AssertionError(f"accepted {label}")


def validate_evidence(*args, **kwargs):
    kwargs.setdefault("require_gate_tag", False)
    if len(args) >= 3 and args[2] is not None:
        kwargs.setdefault(
            "expected_full_tests",
            set(args[2]) - {"closeout", "ctest.full_regression", "ctest.adversarial",
                            contract.LONG_BRANCH_TEST},
        )
    return contract.validate_evidence(*args, **kwargs)


def write_host_report(root: Path, identity: dict, *, status: str | None = None,
                      extra_record: bool = False, failing_junit: bool = False) -> Path:
    acceptance = evidence.acceptance_bundle.acceptance
    report_dir = root / "host-ctest"
    report_dir.mkdir(parents=True)
    log = report_dir / "frontend.memory_time.log"
    junit = report_dir / "frontend.memory_time.xml"
    log.write_bytes(b"acceptance completed\n")
    failure = "<failure/>" if failing_junit else ""
    extra = '<testcase name="unrelated"/>' if extra_record else ""
    count = 2 if extra_record else 1
    junit.write_text(
        f'<testsuite tests="{count}" failures="{1 if failing_junit else 0}" '
        f'errors="0" skipped="0" disabled="0">'
        f'<testcase name="frontend.memory_time">{failure}</testcase>{extra}</testsuite>',
        encoding="utf-8")
    observed_status = status or acceptance.PASSED
    record = acceptance.item_record(
        acceptance.Item(id=evidence.HOST_TIME_TEST, kind="ctest"), observed_status,
        evidence=acceptance.evidence_record(log, report_dir, junit))
    records = [record]
    if extra_record:
        records.append(acceptance.item_record(
            acceptance.Item(id="unrelated", kind="ctest"), acceptance.PASSED,
            evidence=acceptance.evidence_record(log, report_dir, junit)))
    identity_hash = acceptance.sha256_bytes(acceptance.canonical_json(identity))
    acceptance.write_state(
        acceptance.state_path(report_dir, identity_hash, "ctest", 0, 1),
        identity, identity_hash, "ctest", 0, 1, observed_status, records)
    return report_dir


def write_g16c_host_report(root: Path, identity: dict, *, status: str | None = None,
                           missing_record: bool = False, extra_record: bool = False,
                           failing_junit: bool = False) -> Path:
    acceptance = evidence.acceptance_bundle.acceptance
    report_dir = root / "g16c-host-ctest"
    report_dir.mkdir(parents=True)
    names = sorted(evidence.acceptance_bundle.G16C_HOST_CTEST_IDS)
    if missing_record:
        names = names[:-1]
    records = []
    for index, name in enumerate(names):
        log = report_dir / f"{name}.log"
        junit = report_dir / f"{name}.xml"
        log.write_bytes(b"acceptance completed\n")
        failure = "<failure/>" if failing_junit and index == 0 else ""
        junit.write_text(
            '<testsuite tests="1" failures="1" errors="0" skipped="0" disabled="0">'
            f'<testcase name="{name}">{failure}</testcase></testsuite>',
            encoding="utf-8")
        records.append(acceptance.item_record(
            acceptance.Item(id=name, kind="ctest"), acceptance.PASSED,
            evidence=acceptance.evidence_record(log, report_dir, junit)))
    if extra_record:
        name = "unrelated"
        log = report_dir / f"{name}.log"
        junit = report_dir / f"{name}.xml"
        log.write_bytes(b"acceptance completed\n")
        junit.write_text(
            '<testsuite tests="1" failures="0" errors="0" skipped="0" disabled="0">'
            f'<testcase name="{name}"/></testsuite>', encoding="utf-8")
        records.append(acceptance.item_record(
            acceptance.Item(id=name, kind="ctest"), acceptance.PASSED,
            evidence=acceptance.evidence_record(log, report_dir, junit)))
    observed_status = status or acceptance.PASSED
    identity_hash = acceptance.sha256_bytes(acceptance.canonical_json(identity))
    acceptance.write_state(
        acceptance.state_path(report_dir, identity_hash, "ctest", 0, 1),
        identity, identity_hash, "ctest", 0, 1, observed_status, records)
    return report_dir


def host_evidence_checks() -> int:
    acceptance = evidence.acceptance_bundle.acceptance
    checks = 0
    with tempfile.TemporaryDirectory(prefix="frontend-host-evidence-",
                                     dir=ROOT / ".tmp") as temporary:
        root = Path(temporary)
        build = root / "build"
        build.mkdir()
        (build / "tc-toolchain.json").write_text(
            json.dumps({"schema": 1, "tools": {"clang": "/opt/homebrew/bin/clang"}}),
            encoding="utf-8")
        (build / "CMakeCache.txt").write_text(
            "CMAKE_BUILD_TYPE:STRING=Release\n", encoding="utf-8")
        (build / "src/driver").mkdir(parents=True)
        (build / "src/driver/tc").write_bytes(b"candidate")
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        identity = {
            "schema": acceptance.SCHEMA, "head": commit,
            "worktree": acceptance.worktree_fingerprint(), "build_dir": str(build),
            "toolchain_sha256": acceptance.sha256_file(build / "tc-toolchain.json"),
            "cmake_cache_sha256": acceptance.sha256_file(build / "CMakeCache.txt"),
            "build_artifacts_sha256": acceptance.build_fingerprint(build),
            "phase": "ctest", "shard_count": 1, "evidence_shards": 0,
            "test_jobs": 1, "selection": {
                "include": [evidence.HOST_TIME_INCLUDE], "exclude": [], "labels": [],
            }, "base": None,
        }

        def reject(label: str, report_dir: Path) -> None:
            nonlocal checks
            try:
                evidence.validate_host_testcase(report_dir, build, commit)
            except (ValueError, RuntimeError, OSError, ET.ParseError):
                checks += 1
            else:
                raise AssertionError(f"accepted {label}")

        valid = write_host_report(root / "valid", identity)
        case, _, records = evidence.validate_host_testcase(valid, build, commit)
        require(case.get("name") == evidence.HOST_TIME_TEST and len(records) == 1,
                "valid isolated host time evidence was rejected")
        checks += 1
        reject("missing host acceptance report", root / "missing")
        for label, field, value in (
                ("host commit mismatch", "head", "0" * 40),
                ("host worktree mismatch", "worktree", "0" * 64),
                ("host toolchain mismatch", "toolchain_sha256", "0" * 64),
                ("host CMake cache mismatch", "cmake_cache_sha256", "0" * 64),
                ("host build artifact mismatch", "build_artifacts_sha256", "0" * 64)):
            mutated = dict(identity, **{field: value})
            reject(label, write_host_report(root / label.replace(" ", "-"), mutated))
        wrong_selection = dict(identity, selection={
            "include": [".*"], "exclude": [], "labels": [],
        })
        reject("broad host acceptance selection",
               write_host_report(root / "broad-selection", wrong_selection))
        reject("extra host acceptance record",
               write_host_report(root / "extra-record", identity, extra_record=True))
        reject("failed host acceptance state",
               write_host_report(root / "failed-state", identity,
                                 status=acceptance.FAILED))
        reject("failing host JUnit",
               write_host_report(root / "failed-junit", identity, failing_junit=True))

        g16c_identity = dict(identity, selection={
            "include": [evidence.G16C_HOST_INCLUDE], "exclude": [], "labels": [],
        })

        def reject_g16c(label: str, report_dir: Path) -> None:
            nonlocal checks
            try:
                evidence.validate_host_acceptance(
                    report_dir, build, commit,
                    set(evidence.acceptance_bundle.G16C_HOST_CTEST_IDS),
                    evidence.G16C_HOST_INCLUDE, "G16c host-only test set")
            except (ValueError, RuntimeError, OSError, ET.ParseError):
                checks += 1
            else:
                raise AssertionError(f"accepted {label}")

        valid_g16c = write_g16c_host_report(root / "valid-g16c", g16c_identity)
        g16c_cases, _, g16c_records = evidence.validate_host_acceptance(
            valid_g16c, build, commit,
            set(evidence.acceptance_bundle.G16C_HOST_CTEST_IDS),
            evidence.G16C_HOST_INCLUDE, "G16c host-only test set")
        require(set(g16c_cases) == set(evidence.acceptance_bundle.G16C_HOST_CTEST_IDS) and
                len(g16c_records) == len(evidence.acceptance_bundle.G16C_HOST_CTEST_IDS),
                "valid isolated G16c host evidence was rejected")
        checks += 1
        reject_g16c("missing G16c host acceptance report", root / "missing-g16c")
        for label, field, value in (
                ("G16c host commit mismatch", "head", "0" * 40),
                ("G16c host worktree mismatch", "worktree", "0" * 64),
                ("G16c host toolchain mismatch", "toolchain_sha256", "0" * 64),
                ("G16c host CMake cache mismatch", "cmake_cache_sha256", "0" * 64),
                ("G16c host build artifact mismatch", "build_artifacts_sha256", "0" * 64)):
            mutated = dict(g16c_identity, **{field: value})
            reject_g16c(label, write_g16c_host_report(
                root / label.replace(" ", "-"), mutated))
        wrong_g16c_selection = dict(g16c_identity, selection={
            "include": [".*"], "exclude": [], "labels": [],
        })
        reject_g16c("broad G16c host acceptance selection",
                    write_g16c_host_report(root / "broad-g16c-selection",
                                           wrong_g16c_selection))
        reject_g16c("missing G16c host acceptance record",
                    write_g16c_host_report(root / "missing-g16c-record",
                                           g16c_identity, missing_record=True))
        reject_g16c("extra G16c host acceptance record",
                    write_g16c_host_report(root / "extra-g16c-record",
                                           g16c_identity, extra_record=True))
        reject_g16c("failed G16c host acceptance state",
                    write_g16c_host_report(root / "failed-g16c-state",
                                           g16c_identity, status=acceptance.FAILED))
        reject_g16c("failing G16c host JUnit",
                    write_g16c_host_report(root / "failed-g16c-junit",
                                           g16c_identity, failing_junit=True))
    return checks


@contextmanager
def mutated_files(changes: list[tuple[Path, bytes]]):
    originals = [(path, path.read_bytes()) for path, _ in changes]
    try:
        for path, data in changes:
            path.write_bytes(data)
        yield
    finally:
        for path, data in originals:
            path.write_bytes(data)


def valid_report(manifest: dict) -> dict:
    zero = {"requested": 0, "reserved": 0, "live": 0, "peak": 0,
            "copied": 0, "nallocations": 0}
    return {
        "schema": "tc-frontend-memory-v1", "report_kind": "deterministic_core",
        "phase": "B0", "fixture_id": "FM-00",
        "source": {"display_path": "fm-00.tc", "bytes": 524288,
                   "sha256": manifest["fixtures"][0]["sha256"]},
        "build": {
            "commit": "0" * 40, "build_type": "Release",
            "clang_version": "clang version 0", "host_arch": "arm64",
            "os": "Darwin", "profile": "aarch64-linux-user", "checked": False,
            "optimization_level": "O3", "toolchain_manifest_sha256": "0" * 64,
            "measurement_script_sha256": "0" * 64, "binary_sha256": "0" * 64,
            "source_tree_sha256": "0" * 64, "worktree_dirty": True,
            "stats_build": True,
        },
        "fixture_manifest_sha256": contract.file_sha256(contract.FIXTURE_MANIFEST),
        "driver_preflight": {"requested": 0, "peak": 0, "lines_scanned": 0,
                             "nallocations": 0},
        "stages": {name: dict(zero) for name in contract.STAGES},
        "vectors": {
            "tokens": {"count": 0, "chunks": 0, "growths": 0, "copied_bytes": 0},
            "parse_body": {"count": 0, "chunks": 0, "growths": 0, "copied_bytes": 0},
            "parse_other": {"count": 0, "chunks": 0, "growths": 0, "copied_bytes": 0},
            "parse_args": {"count": 0, "inline_hits": 0, "spills": 0, "copied_bytes": 0},
        },
        "sem_di": {"candidate_locals": 0, "blocks": 0, "pool_bytes": 0,
                   "linear_fast_path": False},
        "struct_sizes": {
            "TcToken": 104, "TcSpan": 24, "TcParseValue": 144,
            "TcParseType": 104, "TcParseArg": 184, "TcParseInstr": 192,
            "TcParseConstInit": 224, "TcParseStmt": 568,
            "TcParseFunc": 264, "TcType": 32, "TcInstr": 112,
            "TcDiagnostic": 88,
        },
        "cli_arena_peak_bytes": 0, "builder_copied_bytes": 0,
    }


def valid_supplemental() -> dict:
    return {
        "stress": {
            "path": "evidence/stress.json", "sha256": "0" * 64,
            "measurements": [
                {"fixture_id": fixture, "path": f"evidence/stress-{fixture}.json",
                 "sha256": "0" * 64}
                for fixture in ("FM-00", "FM-14", "FM-15")
            ],
        },
        "reproducible": {
            "path": "evidence/reproducible.json", "sha256": "0" * 64,
            "reports": [
                {"path": f"evidence/reproducible-{name}.json", "sha256": "0" * 64}
                for name in ("a", "b")
            ],
        },
        "asan": {
            "log": "evidence/asan.log", "log_sha256": "0" * 64,
            "junit": "evidence/asan.xml", "junit_sha256": "0" * 64,
        },
    }


def valid_evidence(phase: dict, manifest: dict, gate: str = "G16a") -> dict:
    tests = expected_tests(phase, gate)
    mutations = set(phase["adversarial_mutations"][:2])
    fixtures = [item for item in manifest["fixtures"]
                if item["id"] in ({"FM-00", "FM-SMALL"} if gate == "G16a"
                                  else {"FM-14", "FM-15"})]
    commit = contract.git_output(["rev-parse", "HEAD"], "adversary HEAD")
    baseline = contract.load_json(
        ROOT / phase["measurement"]["baseline_reports"]["FM-00"]["deterministic"]["path"])
    measurements = []
    for fixture_id, kind, report_kind in sorted(contract.REQUIRED_MEASUREMENTS[gate]):
        if kind == "B0":
            measurement_commit = phase["freeze"]["commit"]
            measurement_source = baseline["build"]["source_tree_sha256"]
        else:
            measurement_commit = contract.annotated_tag_commit(
                contract.STAGE_TAGS[kind], kind) if kind in contract.STAGE_TAGS else commit
            measurement_source = contract.source_tree_sha256(measurement_commit)
        measurements.append({
            "kind": kind, "fixture_id": fixture_id, "report_kind": report_kind,
            "path": f"evidence/{fixture_id}-{kind}-{report_kind}.json",
            "sha256": "0" * 64, "report_schema": "tc-frontend-memory-v1",
            "commit": measurement_commit, "source_tree_sha256": measurement_source,
            "binary_path": f"evidence/{fixture_id}-{kind}-{report_kind}.bin",
            "binary_sha256": "0" * 64,
        })
    return {
        "schema": "tc-g16-evidence-v2", "gate": gate,
        "generated_at": "2026-12-20T00:00:00Z", "commit": commit,
        "phase_spec_sha256": contract.file_sha256(contract.PHASE_SPEC),
        "provenance": {
            "memory_report_schema_sha256": contract.file_sha256(contract.SCHEMAS["memory_report"]),
            "gate_evidence_schema_sha256": contract.file_sha256(contract.SCHEMAS["gate_evidence"]),
            "fixture_manifest_sha256": contract.file_sha256(contract.FIXTURE_MANIFEST),
            "fixture_manifest_schema_sha256": contract.file_sha256(
                contract.SCHEMAS["fixture_manifest"]),
            "phase_spec_schema_sha256": contract.file_sha256(contract.SCHEMAS["phase_spec"]),
            "toolchain_manifest_sha256": "0" * 64,
            "measurement_script_sha256": contract.file_sha256(
                ROOT / "tests/tools/frontend_memory_baseline.py"),
            "baseline_binary_sha256": "0" * 64,
            "source_tree_sha256": contract.source_tree_sha256(commit),
            "candidate_binary_sha256": "0" * 64,
            "validator_sha256": contract.file_sha256(contract.CONTRACT_PATH)
                if hasattr(contract, "CONTRACT_PATH") else contract.file_sha256(
                    ROOT / "tests/tools/frontend_memory_contract.py"),
            "toolchain_manifest_path": "evidence/toolchain.json",
            "candidate_binary_path": "evidence/candidate.bin",
            "time_sampling": {
                "iterations": phase["metrics"]["time_policy"]["parameters"]["iterations"],
                "warmup_runs": 0,
                "candidate_report_sha256": "0" * 64,
                "baseline_report_sha256": "0" * 64,
            },
        },
        "fixtures": [{"id": item["id"], "source_bytes": item["source_bytes"],
                      "sha256": item["sha256"]} for item in fixtures],
        "measurements": measurements,
        "tests": [{"name": name, "result": "pass", "evidence": f"evidence/{name}.xml",
                   "sha256": "0" * 64}
                  for name in sorted(tests)],
        "adversarial_mutations": [
            {"id": name, "killed": True, "evidence": f"evidence/{name}.log",
             "sha256": "0" * 64}
            for name in sorted(mutations)
        ],
        "closeout": {
            "schema": "tc-g16-closeout-v1",
            "commit": commit,
            "records": [
                {"id": f"closeout:{index}", "status": "passed",
                 "evidence": {"log": f"evidence/closeout/{index}.log",
                              "log_sha256": "0" * 64}}
                for index in range(51)
            ],
        },
        "supplemental": valid_supplemental(),
        "conditional_items": [] if gate == "G16a" else [
            {"id": "M4", "status": "not_applicable", "evidence": "evidence/M4.json",
             "sha256": "0" * 64}
        ],
        "artifacts": [{"path": "evidence/bundle.json", "sha256": "0" * 64}],
        "rollback_tag": contract.gate_tag(phase, gate),
        "decision": {"result": "pass", "reason": "adversarial selftest"},
    }


def expected_tests(phase: dict, gate: str) -> set[str]:
    tests = {"ctest.full_regression", "ctest.adversarial", "closeout",
             "release.s10_audit", "docs.cleanup"}
    for criterion in phase["acceptance_criteria"]:
        if criterion["gate"] == gate:
            tests.update(criterion["tests"])
    return tests


def main() -> int:
    phase = contract.load_json(contract.PHASE_SPEC)
    manifest = contract.load_json(contract.FIXTURE_MANIFEST)
    contract.validate_phase_spec(phase)
    contract.validate_manifest(manifest)
    checks = 0

    require(gate.formal_time_enabled(True, False),
            "formal time mode is disabled for a non-sanitizer build")
    require(not gate.formal_time_enabled(True, True),
            "sanitizer build enabled formal wall-clock time mode")
    require(not gate.formal_time_enabled(False, False),
            "baseline mode enabled formal wall-clock time mode")
    checks += 3
    require(gate.report_repeat("observational_full", 2, 5, True) == 1 and
            gate.report_repeat("observational_full", 2, 5, False) == 5 and
            gate.report_repeat("deterministic_core", 2, 5, True) == 1,
            "sanitizer report repeat policy drifted")
    checks += 1
    with tempfile.TemporaryDirectory(prefix="frontend-time-sanitizer-",
                                     dir=ROOT / ".tmp") as tmp:
        with mock.patch.object(gate, "uses_sanitizer", return_value=True), \
             mock.patch.object(gate.subprocess, "run") as run:
            require(gate.main(["--build-dir", tmp, "--output-dir",
                               str(Path(tmp) / "out"), "--time-only"]) == 0 and
                    not run.called,
                    "sanitizer time-only mode executed wall-clock reports")
        checks += 1
    gate.require_time_iterations(phase, phase["metrics"]["time_policy"]["parameters"]["iterations"])
    try:
        gate.require_time_iterations(phase, 4)
    except RuntimeError:
        checks += 1
    else:
        raise AssertionError("accepted a time iteration count that differs from PhaseSpec")

    with tempfile.TemporaryDirectory(prefix="frontend-reproducible-", dir=ROOT / ".tmp") as tmp:
        build = Path(tmp)
        (build / "tc-toolchain.json").write_text(json.dumps(
            {"tools": {"clang": sys.executable}}), encoding="utf-8")
        (build / "CMakeCache.txt").write_text(
            "CMAKE_CACHE_MAJOR_VERSION:INTERNAL=4\n"
            "CMAKE_CACHE_MINOR_VERSION:INTERNAL=4\n"
            "CMAKE_CACHE_PATCH_VERSION:INTERNAL=2\n"
            "CMAKE_BUILD_TYPE:STRING=Release\n"
            "CMAKE_C_FLAGS:STRING=\n"
            "CMAKE_C_FLAGS_RELEASE:STRING=-O3 -DNDEBUG\n"
            "CMAKE_EXE_LINKER_FLAGS:STRING=\n"
            "CMAKE_EXE_LINKER_FLAGS_RELEASE:STRING=\n"
            "TC_ENABLE_AOT_TESTS:BOOL=ON\n"
            "TC_FRONTEND_MEMORY_STATS:BOOL=ON\n", encoding="utf-8")
        compiler_dir = build / "CMakeFiles" / "4.4.2"
        compiler_dir.mkdir(parents=True)
        (compiler_dir / "CMakeCCompiler.cmake").write_text(
            f'set(CMAKE_C_COMPILER "{sys.executable}")\n', encoding="utf-8")
        config = repro.candidate_build_config(build)
        require(config["CMAKE_C_COMPILER"] == sys.executable and
                config["TC_FRONTEND_MEMORY_STATS"] == "ON",
                "reproducible checker did not read the candidate configuration")
        candidate = build / "probe.bin"
        candidate.write_bytes(b"candidate")
        candidate_report = {"schema": "candidate"}
        repro.require_candidate_match(candidate, candidate_report,
                                      repro.digest(candidate), candidate_report)
        checks += 1
        try:
            repro.require_candidate_match(candidate, candidate_report,
                                          "0" * 64, candidate_report)
        except ValueError:
            checks += 1
        else:
            raise AssertionError("accepted a reproducible probe that differs from the candidate")

    mutant = copy.deepcopy(phase)
    mutant["status"] = "frozen"
    mutant["freeze"]["frozen"] = True
    mutant["freeze"]["commit"] = "0" * 40
    mutant["metrics"]["frozen_thresholds"] = {"G16a": None, "G16b": None}
    expect_reject("frozen without thresholds", contract.validate_phase_spec, mutant)
    checks += 1
    mutant = copy.deepcopy(phase)
    mutant["measurement"]["baseline_reports"]["FM-00"]["deterministic"]["path"] = "../escape"
    expect_reject("baseline path escape", contract.validate_phase_spec, mutant)
    checks += 1
    mutant = copy.deepcopy(phase)
    mutant["metrics"]["time_policy"]["parameters"]["fail_pct"] = 5
    expect_reject("invalid time band", contract.validate_phase_spec, mutant)
    checks += 1

    report = valid_report(manifest)
    observational = copy.deepcopy(report)
    observational.update({"report_kind": "observational_full",
                          "process_peak_rss_bytes": 1, "wall_time_ns": 1,
                          "user_time_ns": 1, "system_time_ns": 1})
    contract.validate_report(observational)
    mutant = copy.deepcopy(observational)
    mutant.pop("process_peak_rss_bytes")
    expect_reject("observational without RSS", contract.validate_report, mutant)
    checks += 1
    mutant = copy.deepcopy(report)
    mutant["stages"]["sem"]["peak"] = 10
    expect_reject("CLI peak below stage", contract.validate_report, mutant)
    checks += 1
    mutant = copy.deepcopy(report)
    mutant["build"]["profile"] = "riscv32-baremetal"
    expect_reject("report profile drift", lambda value: contract.validate_report_profile(
        value, phase), mutant)
    checks += 1
    baseline = copy.deepcopy(report)
    baseline["stages"]["lex"]["copied"] = 50
    baseline["stages"]["parse"]["copied"] = 50
    baseline["builder_copied_bytes"] = 100
    b1 = copy.deepcopy(report)
    b1["phase"] = "B1"
    b1["stages"]["lex"]["copied"] = 25
    b1["stages"]["parse"]["copied"] = 25
    b1["builder_copied_bytes"] = 50
    b1["struct_sizes"]["TcParseArg"] = 184
    b1["struct_sizes"]["TcParseConstInit"] = 224
    b1["struct_sizes"]["TcParseStmt"] = 568
    contract.validate_report_thresholds(b1, phase, baseline)
    mutant = copy.deepcopy(b1)
    mutant["struct_sizes"]["TcParseStmt"] = 569
    expect_reject("struct size threshold", lambda value: contract.validate_report_thresholds(
        value, phase, baseline), mutant)
    checks += 1
    small = next(item for item in manifest["fixtures"] if item["id"] == "FM-SMALL")
    small_baseline = copy.deepcopy(report)
    small_baseline["fixture_id"] = "FM-SMALL"
    small_baseline["source"] = {"display_path": small["path"],
                                "bytes": small["source_bytes"],
                                "sha256": small["sha256"]}
    small_baseline["cli_arena_peak_bytes"] = 100
    small_baseline["struct_sizes"]["TcParseArg"] = 184
    small_baseline["struct_sizes"]["TcParseConstInit"] = 224
    small_baseline["struct_sizes"]["TcParseStmt"] = 568
    small_final = copy.deepcopy(small_baseline)
    small_final["phase"] = "Bfa"
    contract.validate_report_thresholds(small_final, phase, small_baseline)
    mutant = copy.deepcopy(small_final)
    mutant["cli_arena_peak_bytes"] = 101
    expect_reject("small-program memory regression", lambda value: \
        contract.validate_report_thresholds(value, phase, small_baseline), mutant)
    checks += 1
    small_time_baseline = copy.deepcopy(small_baseline)
    small_time_baseline.update({"report_kind": "observational_full",
                                "process_peak_rss_bytes": 1, "wall_time_ns": 1000,
                                "user_time_ns": 1, "system_time_ns": 1})
    small_time_final = copy.deepcopy(small_final)
    small_time_final.update({"report_kind": "observational_full",
                             "process_peak_rss_bytes": 1, "wall_time_ns": 100000000,
                             "user_time_ns": 1, "system_time_ns": 1})
    expect_reject("compile-time failure band", lambda value: \
        contract.validate_report_thresholds(
            value, phase, small_baseline, small_time_baseline), small_time_final)
    checks += 1
    contract.validate_report_thresholds(
        small_time_final, phase, small_baseline, small_time_baseline,
        check_time=False)
    checks += 1
    sanitizer_memory = copy.deepcopy(small_time_final)
    sanitizer_memory["cli_arena_peak_bytes"] = 101
    expect_reject("sanitizer memory threshold", lambda value: \
        contract.validate_report_thresholds(
            value, phase, small_baseline, small_time_baseline,
            check_time=False), sanitizer_memory)
    checks += 1

    baseline_pair = phase["measurement"]["baseline_reports"]["FM-00"]
    frozen_baseline = contract.load_json(ROOT / baseline_pair["deterministic"]["path"])
    time_report = copy.deepcopy(report)
    time_report["phase"] = "Bfa"
    time_report["report_kind"] = "observational_full"
    time_report["build"]["toolchain_manifest_sha256"] = \
        frozen_baseline["build"]["toolchain_manifest_sha256"]
    time_report["build"]["measurement_script_sha256"] = \
        frozen_baseline["build"]["measurement_script_sha256"]
    time_report.update({"process_peak_rss_bytes": 1, "wall_time_ns": 10000000000,
                        "user_time_ns": 1, "system_time_ns": 1})
    with tempfile.TemporaryDirectory(prefix="frontend-time-gate-", dir=ROOT / ".tmp") as tmp:
        time_path = Path(tmp) / "time.json"
        time_path.write_text(json.dumps(time_report), encoding="utf-8")
        gate.validate_core_report(time_path, "FM-00", check_time=False,
                                  require_baseline_identity=False)
        expect_reject("formal time gate fail-open", lambda value: \
            gate.validate_core_report(value, "FM-00", check_time=True,
                                      require_baseline_identity=True), time_path)
        checks += 1

    tests = expected_tests(phase, "G16a")
    mutations = set(phase["adversarial_mutations"][:2])
    g16a = valid_evidence(phase, manifest, "G16a")
    validate_evidence(g16a, phase, tests, mutations)
    with mock.patch.object(contract, "annotated_tag_commit", return_value=g16a["commit"]):
        contract.validate_rollback_tag_binding(g16a, require_gate_tag=True)
    with mock.patch.object(contract, "annotated_tag_commit", return_value="0" * 40):
        expect_reject("rollback tag is not the evidence commit", lambda value: \
            contract.validate_rollback_tag_binding(value, require_gate_tag=True), g16a)
    checks += 2
    mutant = copy.deepcopy(g16a)
    mutant["provenance"]["time_sampling"]["iterations"] = 4
    expect_reject("evidence time iteration drift", lambda value: \
        validate_evidence(value, phase, tests, mutations), mutant)
    checks += 1
    mutant = copy.deepcopy(g16a)
    mutant["rollback_tag"] = "gate-v0.0.52-g16a"
    expect_reject("stale G16a rollback tag", lambda value: \
        validate_evidence(value, phase, tests, mutations), mutant)
    checks += 1
    mutant = copy.deepcopy(g16a)
    mutant["rollback_tag"] = "gate-v0.0.52-g16b-corrective-1"
    expect_reject("wrong-gate corrective rollback tag", lambda value: \
        validate_evidence(value, phase, tests, mutations), mutant)
    checks += 1
    mutant = copy.deepcopy(g16a)
    mutant["fixtures"] = [item for item in mutant["fixtures"] if item["id"] != "FM-SMALL"]
    expect_reject("G16a without small-program fixture", lambda value: \
        validate_evidence(value, phase, tests, mutations), mutant)
    checks += 1
    evidence = valid_evidence(phase, manifest, "G16b")
    g16b_tests = expected_tests(phase, "G16b")
    validate_evidence(evidence, phase, g16b_tests, mutations,
                               require_gate_tag=False)
    mutant = copy.deepcopy(evidence)
    mutant.pop("supplemental")
    expect_reject("G16b without typed supplemental evidence", lambda value: \
        validate_evidence(value, phase, g16b_tests, mutations), mutant)
    checks += 1
    mutant = copy.deepcopy(evidence)
    mutant["artifacts"][0]["fixture_id"] = "FM-14"
    expect_reject("artifact with supplemental-only field", lambda value: \
        validate_evidence(value, phase, g16b_tests, mutations), mutant)
    checks += 1
    supplemental_root = ROOT / ".tmp"
    supplemental_measurements = {
        ("FM-14", "Bfb", "deterministic_core"): {
            "phase": "Bfb", "fixture_id": "FM-14",
        }
    }
    with mock.patch.object(contract, "evidence_file",
                           return_value=supplemental_root / "unused"), \
         mock.patch.object(contract, "file_sha256", return_value="0" * 64), \
         mock.patch.object(contract, "validate_stress_report", return_value={}), \
         mock.patch.object(contract, "validate_reproducible_report") as reproducible, \
         mock.patch.object(contract, "validate_asan_log"), \
         mock.patch.object(contract, "validate_asan_junit"):
        contract.validate_supplemental(evidence, phase, manifest, supplemental_root,
                                       supplemental_measurements)
        require(reproducible.call_args.kwargs.get("expected_phase") == "Bfb" and
                reproducible.call_args.kwargs.get("expected_fixture") == "FM-14",
                "G16b supplemental reproducible evidence used the wrong candidate")
        checks += 1
        try:
            contract.validate_supplemental(evidence, phase, manifest,
                                           supplemental_root, {})
        except contract.ContractError:
            checks += 1
        else:
            raise AssertionError(
                "accepted G16b supplemental evidence without Bfb/FM-14")
    mutant = copy.deepcopy(evidence)
    mutant["conditional_items"] = []
    expect_reject("G16b without M4 decision", lambda value: validate_evidence(
        value, phase, g16b_tests, mutations), mutant)
    checks += 1
    mutant = copy.deepcopy(evidence)
    mutant["fixtures"] = [item for item in mutant["fixtures"] if item["id"] != "FM-15"]
    expect_reject("G16b without four MiB fixture", lambda value: validate_evidence(
        value, phase, g16b_tests, mutations), mutant)
    checks += 1
    mutant = copy.deepcopy(evidence)
    mutant["measurements"].append(copy.deepcopy(mutant["measurements"][0]))
    expect_reject("duplicate measurement", lambda value: validate_evidence(
        value, phase, g16b_tests, mutations), mutant)
    checks += 1
    mutant = copy.deepcopy(evidence)
    mutant["measurements"] = [
        item for item in mutant["measurements"]
        if not (item["fixture_id"] == "FM-15" and item["kind"] == "Bfb")
    ]
    expect_reject("G16b missing per-fixture Bfb", lambda value: validate_evidence(
        value, phase, g16b_tests, mutations), mutant)
    checks += 1
    mutant = copy.deepcopy(evidence)
    mutant["tests"] = mutant["tests"][:1]
    expect_reject("incomplete test evidence", lambda value: validate_evidence(
        value, phase, g16b_tests, mutations), mutant)
    checks += 1
    mutant = copy.deepcopy(evidence)
    mutant["generated_at"] = "2026-99-99T00:00:00Z"
    expect_reject("invalid evidence timestamp", lambda value: validate_evidence(
        value, phase, g16b_tests, mutations), mutant)
    checks += 1
    mutant = copy.deepcopy(evidence)
    mutant["tests"][0]["sha256"] = "bad"
    expect_reject("invalid test evidence hash", lambda value: validate_evidence(
        value, phase, g16b_tests, mutations), mutant)
    checks += 1

    with tempfile.TemporaryDirectory(prefix="frontend-evidence-", dir=ROOT / ".tmp") as tmp:
        root = Path(tmp)
        measurement = root / "measurement.json"
        measurement.write_bytes(b"not-json")
        try:
            contract.validate_measurement_artifact(
                measurement, evidence["measurements"][0], phase, evidence, manifest,
                contract.FIXTURE_MANIFEST)
        except contract.ContractError:
            checks += 1
        else:
            raise AssertionError("accepted invalid measurement content")
        test_evidence = root / "test.xml"
        test_evidence.write_bytes(b"not-xml")
        try:
            contract.validate_test_artifact(test_evidence)
        except contract.ContractError:
            checks += 1
        else:
            raise AssertionError("accepted invalid test evidence content")
        mutation_evidence = root / "mutation.log"
        mutation_evidence.write_bytes(b"not-killed")
        try:
            contract.validate_mutation_artifact(mutation_evidence)
        except contract.ContractError:
            checks += 1
        else:
            raise AssertionError("accepted invalid mutation evidence content")

        bundle = copy.deepcopy(g16a)
        fixture_by_id = {item["id"]: item for item in manifest["fixtures"]}
        synthetic_phase = copy.deepcopy(phase)
        baseline_payloads: dict[tuple[str, str], dict] = {}
        for fixture_id in ("FM-00", "FM-SMALL"):
            fixture = fixture_by_id[fixture_id]
            for report_kind, key in (("deterministic_core", "deterministic"),
                                     ("observational_full", "observational")):
                report = valid_report(manifest)
                report["fixture_id"] = fixture_id
                report["report_kind"] = report_kind
                report["source"] = {"display_path": fixture["path"],
                                    "bytes": fixture["source_bytes"],
                                    "sha256": fixture["sha256"]}
                report["stages"]["lex"]["copied"] = 50
                report["stages"]["parse"]["copied"] = 50
                report["builder_copied_bytes"] = 100
                report["cli_arena_peak_bytes"] = 100
                report["build"]["commit"] = phase["freeze"]["commit"]
                report["build"]["worktree_dirty"] = True
                report["build"]["binary_sha256"] = hashlib.sha256(b"baseline").hexdigest()
                if report_kind == "observational_full":
                    report.update({"process_peak_rss_bytes": 1, "wall_time_ns": 1000,
                                   "user_time_ns": 1, "system_time_ns": 1})
                baseline_payloads[(fixture_id, report_kind)] = report
                relative = root / "baseline" / f"{fixture_id}-{report_kind}.json"
                relative.parent.mkdir(parents=True, exist_ok=True)
                relative.write_text(json.dumps(report), encoding="utf-8")
                synthetic_phase["measurement"]["baseline_reports"][fixture_id][key] = {
                    "path": relative.relative_to(ROOT).as_posix(),
                    "sha256": hashlib.sha256(relative.read_bytes()).hexdigest(),
                }
        synthetic_phase_path = root / "phase-spec.json"
        synthetic_phase_path.write_text(json.dumps(synthetic_phase), encoding="utf-8")
        bundle["phase_spec_sha256"] = hashlib.sha256(
            synthetic_phase_path.read_bytes()).hexdigest()
        bundle["provenance"]["baseline_binary_sha256"] = hashlib.sha256(b"baseline").hexdigest()
        bundle["provenance"]["candidate_binary_sha256"] = hashlib.sha256(b"candidate").hexdigest()
        measurement_reports: dict[tuple[str, str, str], dict] = {}
        for path_key, data in (("toolchain_manifest_path", b"{}"),
                               ("candidate_binary_path", b"candidate")):
            path = root / bundle["provenance"][path_key]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        bundle["provenance"]["toolchain_manifest_sha256"] = hashlib.sha256(b"{}").hexdigest()
        for item in bundle["measurements"]:
            fixture = fixture_by_id[item["fixture_id"]]
            if item["kind"] == "B0":
                report = copy.deepcopy(baseline_payloads[(item["fixture_id"],
                                                          item["report_kind"])])
                binary = b"baseline"
            else:
                report = valid_report(manifest)
                binary = b"candidate" if item["kind"] == "Bfa" else \
                    f"{item['kind']}-{item['fixture_id']}".encode("utf-8")
                if item["kind"] == "Bfa" and item["report_kind"] == "observational_full":
                    core = measurement_reports[(item["fixture_id"], "Bfa",
                                                "deterministic_core")]
                    report = copy.deepcopy(core)
                    report.update({"report_kind": "observational_full",
                                   "process_peak_rss_bytes": 1, "wall_time_ns": 1000,
                                   "user_time_ns": 1, "system_time_ns": 1})
            measurement_reports[(item["fixture_id"], item["kind"],
                                 item["report_kind"])] = report
            report["phase"] = item["kind"]
            report["fixture_id"] = item["fixture_id"]
            report["report_kind"] = item["report_kind"]
            if item["kind"] != "B0":
                report["stages"]["lex"]["copied"] = 25
                report["stages"]["parse"]["copied"] = 25
                report["builder_copied_bytes"] = 50
                report["cli_arena_peak_bytes"] = 0
            report["source"] = {"display_path": fixture["path"],
                                "bytes": fixture["source_bytes"],
                                "sha256": fixture["sha256"]}
            report["fixture_manifest_sha256"] = bundle["provenance"]["fixture_manifest_sha256"]
            report["build"]["measurement_script_sha256"] = bundle["provenance"]["measurement_script_sha256"]
            report["build"]["toolchain_manifest_sha256"] = bundle["provenance"]["toolchain_manifest_sha256"]
            report["build"]["commit"] = item["commit"]
            report["build"]["source_tree_sha256"] = item["source_tree_sha256"]
            report["build"]["binary_sha256"] = hashlib.sha256(binary).hexdigest()
            report["build"]["worktree_dirty"] = item["kind"] == "B0"
            item["binary_sha256"] = report["build"]["binary_sha256"]
            if item["kind"] == "B0":
                item["binary_path"] = None
            else:
                binary_path = root / item["binary_path"]
                binary_path.parent.mkdir(parents=True, exist_ok=True)
                binary_path.write_bytes(binary)
            path = root / item["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(report), encoding="utf-8")
            item["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            if item["kind"] == "B0":
                baseline_payloads[(item["fixture_id"], item["report_kind"])] = \
                    copy.deepcopy(report)
        for (fixture_id, report_kind), report in baseline_payloads.items():
            key = "deterministic" if report_kind == "deterministic_core" else "observational"
            relative = root / "baseline" / f"{fixture_id}-{report_kind}.json"
            relative.write_text(json.dumps(report), encoding="utf-8")
            synthetic_phase["measurement"]["baseline_reports"][fixture_id][key] = {
                "path": relative.relative_to(ROOT).as_posix(),
                "sha256": hashlib.sha256(relative.read_bytes()).hexdigest(),
            }
        candidate_time_item = next(
            item for item in bundle["measurements"]
            if (item["fixture_id"], item["kind"], item["report_kind"]) ==
            ("FM-00", "Bfa", "observational_full"))
        bundle["provenance"]["time_sampling"]["candidate_report_sha256"] = \
            candidate_time_item["sha256"]
        baseline_time_relative = synthetic_phase["measurement"]["baseline_reports"][
            "FM-00"]["observational"]["path"]
        bundle["provenance"]["time_sampling"]["baseline_report_sha256"] = \
            hashlib.sha256((ROOT / baseline_time_relative).read_bytes()).hexdigest()
        synthetic_phase_path.write_text(json.dumps(synthetic_phase), encoding="utf-8")
        bundle["phase_spec_sha256"] = hashlib.sha256(
            synthetic_phase_path.read_bytes()).hexdigest()
        stress_dir = root / "evidence/supplemental/stress"
        stress_dir.mkdir(parents=True, exist_ok=True)
        stress_fixtures = []
        stress_reports = []
        for fixture_id in ("FM-00", "FM-14", "FM-15"):
            fixture = fixture_by_id[fixture_id]
            if fixture_id == "FM-00":
                baseline = copy.deepcopy(baseline_payloads[
                    (fixture_id, "deterministic_core")])
            else:
                baseline = valid_report(manifest)
                baseline["fixture_id"] = fixture_id
                baseline["source"] = {"display_path": fixture["path"],
                                      "bytes": fixture["source_bytes"],
                                      "sha256": fixture["sha256"]}
                baseline["stages"]["lex"]["copied"] = 50
                baseline["stages"]["parse"]["copied"] = 50
                baseline["builder_copied_bytes"] = 100
                baseline["cli_arena_peak_bytes"] = 100
                baseline["build"]["toolchain_manifest_sha256"] = \
                    bundle["provenance"]["toolchain_manifest_sha256"]
                baseline["build"]["measurement_script_sha256"] = \
                    bundle["provenance"]["measurement_script_sha256"]
                baseline["build"]["binary_sha256"] = hashlib.sha256(b"baseline").hexdigest()
                baseline_path = root / "baseline" / f"{fixture_id}-stress-baseline.json"
                baseline_path.write_text(json.dumps(baseline), encoding="utf-8")
                synthetic_phase["measurement"]["baseline_reports"][fixture_id][
                    "deterministic"] = {
                        "path": baseline_path.relative_to(ROOT).as_posix(),
                        "sha256": hashlib.sha256(baseline_path.read_bytes()).hexdigest(),
                    }
            if fixture_id == "FM-00":
                report = copy.deepcopy(measurement_reports[
                    (fixture_id, "Bfa", "deterministic_core")])
            else:
                report = valid_report(manifest)
                report["phase"] = "Bfa"
                report["fixture_id"] = fixture_id
                report["source"] = copy.deepcopy(baseline["source"])
                report["build"]["commit"] = bundle["commit"]
                report["build"]["source_tree_sha256"] = \
                    bundle["provenance"]["source_tree_sha256"]
                report["build"]["binary_sha256"] = \
                    bundle["provenance"]["candidate_binary_sha256"]
                report["build"]["toolchain_manifest_sha256"] = \
                    bundle["provenance"]["toolchain_manifest_sha256"]
                report["build"]["measurement_script_sha256"] = \
                    bundle["provenance"]["measurement_script_sha256"]
                report["build"]["worktree_dirty"] = False
                report["stages"]["lex"]["copied"] = 25
                report["stages"]["parse"]["copied"] = 25
                report["builder_copied_bytes"] = 50
            thresholds = contract.validate_report_thresholds(report, synthetic_phase, baseline)
            report_path = stress_dir / f"frontend-memory-stress-{fixture_id}.json"
            report_path.write_text(json.dumps(report), encoding="utf-8")
            stress_reports.append(report)
            stress_fixtures.append({
                "fixture_id": fixture_id, "path": report_path.name,
                "sha256": hashlib.sha256(report_path.read_bytes()).hexdigest(),
                "cli_arena_peak_bytes": report["cli_arena_peak_bytes"],
                "frontend_nallocations": sum(
                    stage["nallocations"] for stage in report["stages"].values()),
                "driver_preflight_nallocations": report["driver_preflight"]["nallocations"],
                "thresholds": thresholds["thresholds"],
                "warnings": thresholds["warnings"],
            })
        stress_path = stress_dir / "frontend-memory-stress.json"
        stress_path.write_text(json.dumps({
            "schema": "tc-frontend-memory-stress-v1",
            "fixtures": stress_fixtures, "reports": stress_reports,
        }), encoding="utf-8")
        reproducible_dir = root / "evidence/supplemental/reproducible"
        reproducible_dir.mkdir(parents=True, exist_ok=True)
        candidate_report = measurement_reports[("FM-00", "Bfa", "deterministic_core")]
        candidate_digest = hashlib.sha256(
            json.dumps(candidate_report, sort_keys=True).encode("utf-8")).hexdigest()
        reproducible_reports = []
        for name in ("a", "b"):
            report_path = reproducible_dir / f"core-{name}.json"
            report_path.write_text(json.dumps(candidate_report), encoding="utf-8")
            reproducible_reports.append({
                "path": report_path.name,
                "sha256": hashlib.sha256(report_path.read_bytes()).hexdigest(),
            })
        reproducible_path = reproducible_dir / "reproducible.json"
        reproducible_path.write_text(json.dumps({
            "schema": "tc-frontend-memory-reproducible-v1", "status": "passed",
            "binary_sha256": bundle["provenance"]["candidate_binary_sha256"],
            "report_sha256": [candidate_digest, candidate_digest],
            "builds": 2, "reports": reproducible_reports,
        }), encoding="utf-8")
        asan_dir = root / "evidence/supplemental/asan"
        asan_dir.mkdir(parents=True, exist_ok=True)
        asan_count = len(contract.ASAN_TESTS)
        asan_log = asan_dir / "ctest.log"
        asan_log.write_text("".join(
            f"{index}/{asan_count} Test #{index}: {name}  Passed\n"
            for index, name in enumerate(sorted(contract.ASAN_TESTS), 1)) +
            f"100% tests passed, 0 tests failed out of {asan_count}\n", encoding="utf-8")
        asan_junit = asan_dir / "junit.xml"
        asan_cases = "".join(f'<testcase name="{name}"/>'
                             for name in sorted(contract.ASAN_TESTS))
        asan_junit.write_text(
            f'<testsuite tests="{asan_count}" failures="0" errors="0" skipped="0" disabled="0">'
            f'{asan_cases}</testsuite>', encoding="utf-8")
        bundle["supplemental"] = {
            "stress": {
                "path": stress_path.relative_to(root).as_posix(),
                "sha256": hashlib.sha256(stress_path.read_bytes()).hexdigest(),
                "measurements": [{
                    "fixture_id": item["fixture_id"],
                    "path": (stress_dir / item["path"]).relative_to(root).as_posix(),
                    "sha256": item["sha256"],
                } for item in stress_fixtures],
            },
            "reproducible": {
                "path": reproducible_path.relative_to(root).as_posix(),
                "sha256": hashlib.sha256(reproducible_path.read_bytes()).hexdigest(),
                "reports": [{
                    "path": (reproducible_dir / item["path"]).relative_to(root).as_posix(),
                    "sha256": item["sha256"],
                } for item in reproducible_reports],
            },
            "asan": {
                "log": asan_log.relative_to(root).as_posix(),
                "log_sha256": hashlib.sha256(asan_log.read_bytes()).hexdigest(),
                "junit": asan_junit.relative_to(root).as_posix(),
                "junit_sha256": hashlib.sha256(asan_junit.read_bytes()).hexdigest(),
            },
        }
        synthetic_phase_path.write_text(json.dumps(synthetic_phase), encoding="utf-8")
        bundle["phase_spec_sha256"] = hashlib.sha256(
            synthetic_phase_path.read_bytes()).hexdigest()
        for item in bundle["tests"]:
            path = root / item["evidence"]
            path.parent.mkdir(parents=True, exist_ok=True)
            if item["name"] == "ctest.full_regression":
                names = sorted(tests - {"closeout", "ctest.full_regression",
                                        "ctest.adversarial", contract.LONG_BRANCH_TEST})
            elif item["name"] == "ctest.adversarial":
                names = sorted(name for name in tests if name.startswith("adversarial."))
            else:
                names = [item["name"]]
            cases = "".join(f'<testcase name="{name}"/>' for name in names)
            junit = (f'<testsuite tests="{len(names)}" failures="0" errors="0" skipped="0" '
                     f'disabled="0">{cases}</testsuite>')
            path.write_text(junit, encoding="utf-8")
            item["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        for item in bundle["adversarial_mutations"]:
            path = root / item["evidence"]
            path.parent.mkdir(parents=True, exist_ok=True)
            mutation = {"schema": "tc-g16-mutation-v1",
                        "mutant": contract.MUTATION_MAP[item["id"]], "killed": True,
                        "kill_kind": "test", "test_id": "frontend.memory_di",
                        "exit_code": 1, "expected_failure": True,
                        "commit": bundle["commit"], "file": "src/frontend/sem.c",
                        "target": "tc_frontend_memory_probe",
                        "command": ["mutation-test", item["id"]]}
            path.write_text(json.dumps(mutation), encoding="utf-8")
            item["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        for item in bundle["artifacts"]:
            path = root / item["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"artifact")
            item["sha256"] = hashlib.sha256(b"artifact").hexdigest()
        for record in bundle["closeout"]["records"]:
            path = root / record["evidence"]["log"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"closeout passed\n")
            record["evidence"]["log_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        validate_evidence(bundle, synthetic_phase, tests, mutations,
                                   evidence_root=root, phase_spec_path=synthetic_phase_path)
        checks += 1
        time_hash_drift = copy.deepcopy(bundle)
        time_hash_drift["provenance"]["time_sampling"]["candidate_report_sha256"] = \
            "0" * 64
        expect_reject("evidence time report hash drift", lambda value: \
            validate_evidence(value, synthetic_phase, tests, mutations,
                                       evidence_root=root,
                                       phase_spec_path=synthetic_phase_path),
                      time_hash_drift)
        checks += 1

        missing_closeout = copy.deepcopy(bundle)
        missing_closeout["closeout"]["records"].pop()
        expect_reject("incomplete closeout record set", lambda value: \
            validate_evidence(value, synthetic_phase, tests, mutations,
                                       evidence_root=root,
                                       phase_spec_path=synthetic_phase_path), missing_closeout)
        checks += 1

        closeout_drift = copy.deepcopy(bundle)
        record = closeout_drift["closeout"]["records"][0]
        path = root / record["evidence"]["log"]
        with mutated_files([(path, b"forged closeout\n")]):
            expect_reject("closeout evidence hash drift", lambda value: \
                validate_evidence(value, synthetic_phase, tests, mutations,
                                           evidence_root=root,
                                           phase_spec_path=synthetic_phase_path),
                          closeout_drift)
            checks += 1

        empty_closeout = copy.deepcopy(bundle)
        record = empty_closeout["closeout"]["records"][0]
        path = root / record["evidence"]["log"]
        record["evidence"]["log_sha256"] = hashlib.sha256(b"").hexdigest()
        with mutated_files([(path, b"")]):
            expect_reject("empty closeout log", lambda value: \
                validate_evidence(value, synthetic_phase, tests, mutations,
                                           evidence_root=root,
                                           phase_spec_path=synthetic_phase_path),
                          empty_closeout)
            checks += 1

        invalid_closeout_junit = copy.deepcopy(bundle)
        record = invalid_closeout_junit["closeout"]["records"][0]
        junit_path = root / "evidence/closeout/invalid.xml"
        junit_path.parent.mkdir(parents=True, exist_ok=True)
        junit_path.write_bytes(b"not-xml")
        record["evidence"]["junit"] = junit_path.relative_to(root).as_posix()
        record["evidence"]["junit_sha256"] = hashlib.sha256(junit_path.read_bytes()).hexdigest()
        expect_reject("invalid closeout JUnit", lambda value: \
            validate_evidence(value, synthetic_phase, tests, mutations,
                                       evidence_root=root,
                                       phase_spec_path=synthetic_phase_path),
                      invalid_closeout_junit)
        checks += 1

        asan_drift = copy.deepcopy(bundle)
        asan = asan_drift["supplemental"]["asan"]
        path = root / asan["log"]
        text = path.read_text(encoding="utf-8")
        removed = sorted(contract.ASAN_TESTS)[0]
        mutated = "".join(line for line in text.splitlines(keepends=True)
                          if f"Test #" not in line or removed not in line).encode("utf-8")
        asan["log_sha256"] = hashlib.sha256(mutated).hexdigest()
        with mutated_files([(path, mutated)]):
            expect_reject("incomplete ASan test log", lambda value: \
                validate_evidence(value, synthetic_phase, tests, mutations,
                                           evidence_root=root,
                                           phase_spec_path=synthetic_phase_path), asan_drift)
            checks += 1

        reproducible_drift = copy.deepcopy(bundle)
        reproducible = reproducible_drift["supplemental"]["reproducible"]
        report_path = root / reproducible["path"]
        report_payload = json.loads(report_path.read_text(encoding="utf-8"))
        reference = report_payload["reports"][0]
        measurement_path = root / (Path(reproducible["path"]).parent / reference["path"])
        measurement = json.loads(measurement_path.read_text(encoding="utf-8"))
        measurement["cli_arena_peak_bytes"] += 1
        mutated_measurement = json.dumps(measurement).encode("utf-8")
        reference["sha256"] = hashlib.sha256(mutated_measurement).hexdigest()
        reproducible["reports"][0]["sha256"] = reference["sha256"]
        mutated_report = json.dumps(report_payload).encode("utf-8")
        reproducible["sha256"] = hashlib.sha256(mutated_report).hexdigest()
        with mutated_files([(measurement_path, mutated_measurement),
                            (report_path, mutated_report)]):
            expect_reject("reproducible measurement drift", lambda value: \
                validate_evidence(value, synthetic_phase, tests, mutations,
                                           evidence_root=root,
                                           phase_spec_path=synthetic_phase_path),
                          reproducible_drift)
            checks += 1

        stress_drift = copy.deepcopy(bundle)
        stress = stress_drift["supplemental"]["stress"]
        path = root / stress["path"]
        stress_payload = json.loads(path.read_text(encoding="utf-8"))
        stress_payload["fixtures"][0]["cli_arena_peak_bytes"] += 1
        mutated = json.dumps(stress_payload).encode("utf-8")
        stress["sha256"] = hashlib.sha256(mutated).hexdigest()
        with mutated_files([(path, mutated)]):
            expect_reject("stress summary drift", lambda value: \
                validate_evidence(value, synthetic_phase, tests, mutations,
                                           evidence_root=root,
                                           phase_spec_path=synthetic_phase_path), stress_drift)
            checks += 1

        expected_full = tests - {"closeout", "ctest.full_regression", "ctest.adversarial"}
        expected_adversarial = {"adversarial.frontend_memory"}
        extra_full_test = copy.deepcopy(bundle)
        item = next(item for item in extra_full_test["tests"]
                    if item["name"] == "ctest.full_regression")
        path = root / item["evidence"]
        mutated = ('<testsuite tests="4" failures="0" errors="0" skipped="0" '
                   'disabled="0"><testcase name="frontend.memory_baseline"/>'
                   '<testcase name="toolchain.frontend_memory_contract"/>'
                   '<testcase name="adversarial.frontend_memory"/>'
                   '<testcase name="unrelated-pass"/></testsuite>').encode("utf-8")
        with mutated_files([(path, mutated)]):
            item["sha256"] = hashlib.sha256(mutated).hexdigest()
            expect_reject("unrelated full-regression test", lambda value: \
                validate_evidence(value, synthetic_phase, tests, mutations,
                                           evidence_root=root,
                                           phase_spec_path=synthetic_phase_path,
                                           expected_full_tests=expected_full), extra_full_test)
        checks += 1

        wrong_adversarial = copy.deepcopy(bundle)
        item = next(item for item in wrong_adversarial["tests"]
                    if item["name"] == "ctest.adversarial")
        path = root / item["evidence"]
        mutated = ('<testsuite tests="1" failures="0" errors="0" skipped="0" '
                   'disabled="0"><testcase name="adversarial.unrelated"/>'
                   '</testsuite>').encode("utf-8")
        with mutated_files([(path, mutated)]):
            item["sha256"] = hashlib.sha256(mutated).hexdigest()
            expect_reject("incomplete adversarial test set", lambda value: \
                validate_evidence(value, synthetic_phase, tests, mutations,
                                           evidence_root=root,
                                           phase_spec_path=synthetic_phase_path,
                                           expected_adversarial_tests=expected_adversarial),
                          wrong_adversarial)
        checks += 1

        for invalid_exit in (-11, 124, 137):
            invalid_mutation = copy.deepcopy(bundle)
            item = invalid_mutation["adversarial_mutations"][0]
            path = root / item["evidence"]
            mutation = json.loads(path.read_text(encoding="utf-8"))
            mutation["exit_code"] = invalid_exit
            mutated = json.dumps(mutation).encode("utf-8")
            with mutated_files([(path, mutated)]):
                item["sha256"] = hashlib.sha256(mutated).hexdigest()
                expect_reject(f"invalid mutation exit {invalid_exit}", lambda value: \
                    validate_evidence(value, synthetic_phase, tests, mutations,
                                               evidence_root=root,
                                               phase_spec_path=synthetic_phase_path),
                              invalid_mutation)
            checks += 1

        drifted = copy.deepcopy(bundle)
        item = next(item for item in drifted["measurements"]
                    if item["kind"] == "Bfa" and item["fixture_id"] == "FM-00")
        path = root / item["path"]
        report = json.loads(path.read_text(encoding="utf-8"))
        report["cli_arena_peak_bytes"] = 63 * 1024 * 1024
        mutated = json.dumps(report).encode("utf-8")
        with mutated_files([(path, mutated)]):
            item["sha256"] = hashlib.sha256(mutated).hexdigest()
            try:
                validate_evidence(drifted, phase, tests, mutations,
                                           evidence_root=root)
            except contract.ContractError:
                checks += 1
            else:
                raise AssertionError("accepted measurement above frozen threshold")

        unrelated = copy.deepcopy(bundle)
        item = unrelated["tests"][0]
        path = root / item["evidence"]
        mutated = (b'<testsuite tests="1" failures="0" errors="0" '
                   b'skipped="0" disabled="0"><testcase name="unrelated-pass"/>'
                   b'</testsuite>')
        with mutated_files([(path, mutated)]):
            item["sha256"] = hashlib.sha256(mutated).hexdigest()
            try:
                validate_evidence(unrelated, phase, tests, mutations,
                                           evidence_root=root)
            except contract.ContractError:
                checks += 1
            else:
                raise AssertionError("accepted unrelated JUnit evidence")

        false_mutation = copy.deepcopy(bundle)
        item = false_mutation["adversarial_mutations"][0]
        path = root / item["evidence"]
        mutated = b"not killed by any test; mutation survived\n"
        with mutated_files([(path, mutated)]):
            item["sha256"] = hashlib.sha256(mutated).hexdigest()
            try:
                validate_evidence(false_mutation, phase, tests, mutations,
                                           evidence_root=root)
            except contract.ContractError:
                checks += 1
            else:
                raise AssertionError("accepted false mutation kill evidence")

        missing_commit = copy.deepcopy(bundle)
        missing_commit["commit"] = "0" * 40
        changes = []
        for item in missing_commit["measurements"]:
            if item["kind"] == "B0":
                continue
            path = root / item["path"]
            report = json.loads(path.read_text(encoding="utf-8"))
            report["build"]["commit"] = "0" * 40
            mutated = json.dumps(report).encode("utf-8")
            changes.append((path, mutated))
            item["sha256"] = hashlib.sha256(mutated).hexdigest()
        with mutated_files(changes):
            try:
                validate_evidence(missing_commit, phase, tests, mutations,
                                           evidence_root=root)
            except contract.ContractError:
                checks += 1
            else:
                raise AssertionError("accepted nonexistent evidence commit")

        wrong_kind = copy.deepcopy(bundle)
        item = next(item for item in wrong_kind["measurements"]
                    if item["kind"] == "Bfa" and
                    item["fixture_id"] == "FM-00" and
                    item["report_kind"] == "deterministic_core")
        item["report_kind"] = "observational_full"
        expect_reject("measurement report kind mismatch", lambda value: \
            validate_evidence(value, synthetic_phase, tests, mutations,
                                       evidence_root=root,
                                       phase_spec_path=synthetic_phase_path), wrong_kind)
        checks += 1

        source_drift = copy.deepcopy(bundle)
        item = next(item for item in source_drift["measurements"]
                    if item["kind"] == "Bfa" and
                    item["fixture_id"] == "FM-00" and
                    item["report_kind"] == "deterministic_core")
        path = root / item["path"]
        report = json.loads(path.read_text(encoding="utf-8"))
        item["source_tree_sha256"] = "0" * 64
        report["build"]["source_tree_sha256"] = "0" * 64
        mutated = json.dumps(report).encode("utf-8")
        with mutated_files([(path, mutated)]):
            item["sha256"] = hashlib.sha256(mutated).hexdigest()
            expect_reject("measurement source tree mismatch", lambda value: \
                validate_evidence(value, synthetic_phase, tests, mutations,
                                           evidence_root=root,
                                           phase_spec_path=synthetic_phase_path), source_drift)
        checks += 1

        binary_drift = copy.deepcopy(bundle)
        binary_path = root / binary_drift["provenance"]["candidate_binary_path"]
        with mutated_files([(binary_path, b"forged candidate")]):
            expect_reject("candidate binary artifact mismatch", lambda value: \
                validate_evidence(value, synthetic_phase, tests, mutations,
                                           evidence_root=root,
                                           phase_spec_path=synthetic_phase_path), binary_drift)
        checks += 1

        missing_candidate_binary = copy.deepcopy(bundle)
        item = next(item for item in missing_candidate_binary["measurements"]
                    if item["kind"] == "Bfa" and item["fixture_id"] == "FM-00")
        item["binary_path"] = None
        expect_reject("candidate measurement without binary artifact", lambda value: \
            validate_evidence(value, synthetic_phase, tests, mutations,
                                       evidence_root=root,
                                       phase_spec_path=synthetic_phase_path),
                      missing_candidate_binary)
        checks += 1

        toolchain_drift = copy.deepcopy(bundle)
        item = next(item for item in toolchain_drift["measurements"]
                    if item["kind"] == "Bfa" and
                    item["fixture_id"] == "FM-00" and
                    item["report_kind"] == "deterministic_core")
        path = root / item["path"]
        report = json.loads(path.read_text(encoding="utf-8"))
        report["build"]["toolchain_manifest_sha256"] = "0" * 64
        mutated = json.dumps(report).encode("utf-8")
        with mutated_files([(path, mutated)]):
            item["sha256"] = hashlib.sha256(mutated).hexdigest()
            expect_reject("measurement toolchain mismatch", lambda value: \
                validate_evidence(value, synthetic_phase, tests, mutations,
                                           evidence_root=root,
                                           phase_spec_path=synthetic_phase_path), toolchain_drift)
        checks += 1

        tag_drift = copy.deepcopy(bundle)
        tag_drift["commit"] = contract.annotated_tag_commit("m1-v0.0.52", "M1 tag")
        expect_reject("rollback tag commit mismatch", lambda value: \
            validate_evidence(value, synthetic_phase, tests, mutations,
                                       evidence_root=root,
                                       phase_spec_path=synthetic_phase_path), tag_drift)
        checks += 1

        decision_drift = copy.deepcopy(bundle)
        decision_drift["decision"] = {"result": "fail", "reason": "forged failure"}
        decision_drift["rollback_tag"] = None
        expect_reject("non-independent fail decision", lambda value: \
            validate_evidence(value, synthetic_phase, tests, mutations,
                                       evidence_root=root,
                                       phase_spec_path=synthetic_phase_path), decision_drift)
        checks += 1

        junit_count = copy.deepcopy(bundle)
        item = next(item for item in junit_count["tests"]
                    if item["name"] == "frontend.memory_baseline")
        path = root / item["evidence"]
        mutated = (b'<testsuite tests="2" failures="0" skipped="0">'
                   b'<testcase name="frontend.memory_baseline"/></testsuite>')
        with mutated_files([(path, mutated)]):
            item["sha256"] = hashlib.sha256(mutated).hexdigest()
            expect_reject("JUnit testcase count mismatch", lambda value: \
                validate_evidence(value, synthetic_phase, tests, mutations,
                                           evidence_root=root,
                                           phase_spec_path=synthetic_phase_path), junit_count)
        checks += 1

        escaped = copy.deepcopy(bundle)
        outside = root.parent / f"{root.name}-outside-artifact.bin"
        outside.write_bytes(b"outside evidence root")
        artifact = escaped["artifacts"][0]
        artifact_path = root / artifact["path"]
        artifact_path.unlink()
        artifact_path.symlink_to(outside)
        artifact["sha256"] = hashlib.sha256(outside.read_bytes()).hexdigest()
        try:
            validate_evidence(escaped, phase, tests, mutations,
                                       evidence_root=root)
        except contract.ContractError:
            checks += 1
        else:
            raise AssertionError("accepted evidence artifact symlink escape")
        finally:
            artifact_path.unlink(missing_ok=True)
            artifact_path.write_bytes(b"artifact")
            outside.unlink(missing_ok=True)
        broken = copy.deepcopy(bundle["measurements"][0])
        path = root / broken["path"]
        path.write_bytes(b"not-json")
        broken["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        bundle["measurements"][0] = broken
        try:
            validate_evidence(bundle, phase, tests, mutations, evidence_root=root)
        except contract.ContractError:
            checks += 1
        else:
            raise AssertionError("accepted invalid measurement artifact in evidence bundle")

    matrix_path = ROOT / phase["measurement"]["preflight_matrix"]["path"]
    matrix = contract.load_json(matrix_path)
    contract.validate_preflight_matrix(matrix, manifest)
    mutant = copy.deepcopy(matrix)
    mutant["cases"][1]["stdin"] = mutant["cases"][0]["stdin"]
    mutant["cases"][1]["stdout"] = mutant["cases"][0]["stdout"]
    mutant["cases"][1]["stderr"] = mutant["cases"][0]["stderr"]
    expect_reject("preflight duplicate mode", lambda value: contract.validate_preflight_matrix(
        value, manifest), mutant)
    checks += 1
    mutant = copy.deepcopy(matrix)
    mutant["source_sha256"] = "0" * 64
    expect_reject("preflight source hash", lambda value: contract.validate_preflight_matrix(
        value, manifest), mutant)
    checks += 1
    mutant = copy.deepcopy(matrix)
    mutant["cases"][0]["expected_exit_code"] = 2
    expect_reject("preflight expected exit", lambda value: contract.validate_preflight_matrix(
        value, manifest), mutant)
    checks += 1

    checks += host_evidence_checks()
    print(f"adversarial frontend-memory: {checks} fail-closed checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
