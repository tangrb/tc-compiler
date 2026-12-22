#!/usr/bin/env python3
"""Adversarial checks for 0.0.52 frontend-memory contracts and evidence."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
CONTRACT_PATH = ROOT / "tests/tools/frontend_memory_contract.py"
SPEC = importlib.util.spec_from_file_location("frontend_memory_contract", CONTRACT_PATH)
if SPEC is None or SPEC.loader is None:
    raise SystemExit("cannot load frontend memory contract")
contract = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = contract
SPEC.loader.exec_module(contract)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def expect_reject(label: str, function, value) -> None:
    try:
        function(value)
    except contract.ContractError:
        return
    raise AssertionError(f"accepted {label}")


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
            "TcParseType": 104, "TcParseArg": 288, "TcParseInstr": 192,
            "TcParseConstInit": 368, "TcParseStmt": 1120,
            "TcParseFunc": 264, "TcType": 32, "TcInstr": 112,
            "TcDiagnostic": 88,
        },
        "cli_arena_peak_bytes": 0, "builder_copied_bytes": 0,
    }


def valid_evidence(phase: dict, manifest: dict, gate: str = "G16a") -> dict:
    tests = {"ctest.full_regression", "frontend.memory_baseline",
             "toolchain.frontend_memory_contract"}
    mutations = set(phase["adversarial_mutations"][:2])
    fixtures = [item for item in manifest["fixtures"]
                if item["id"] in ({"FM-00", "FM-SMALL"} if gate == "G16a"
                                  else {"FM-14", "FM-15"})]
    measurements = [
        {"kind": kind, "fixture_id": item["id"],
         "path": f"evidence/{item['id']}-{kind}.json", "sha256": "0" * 64,
         "report_schema": "tc-frontend-memory-v1"}
        for item in fixtures
        for kind in (("B0", "Bfa") if item["id"] == "FM-SMALL" else
                     (("B0", "B1", "B2", "B3", "Bfa") if gate == "G16a" else
                      ("B0", "Bfa", "Bfb")))
    ]
    return {
        "schema": "tc-g16-evidence-v1", "gate": gate,
        "generated_at": "2026-12-20T00:00:00Z", "commit": "0" * 40,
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
        "conditional_items": [] if gate == "G16a" else [
            {"id": "M4", "status": "not_applicable", "evidence": "evidence/M4.json",
             "sha256": "0" * 64}
        ],
        "artifacts": [{"path": "evidence/bundle.json", "sha256": "0" * 64}],
        "rollback_tag": f"gate-v0.0.52-{gate.lower()}",
        "decision": {"result": "pass", "reason": "adversarial selftest"},
    }


def main() -> int:
    phase = contract.load_json(contract.PHASE_SPEC)
    manifest = contract.load_json(contract.FIXTURE_MANIFEST)
    contract.validate_phase_spec(phase)
    contract.validate_manifest(manifest)
    checks = 0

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

    tests = {"ctest.full_regression", "frontend.memory_baseline",
             "toolchain.frontend_memory_contract"}
    mutations = set(phase["adversarial_mutations"][:2])
    g16a = valid_evidence(phase, manifest, "G16a")
    contract.validate_evidence(g16a, phase, tests, mutations)
    mutant = copy.deepcopy(g16a)
    mutant["fixtures"] = [item for item in mutant["fixtures"] if item["id"] != "FM-SMALL"]
    expect_reject("G16a without small-program fixture", lambda value: \
        contract.validate_evidence(value, phase, tests, mutations), mutant)
    checks += 1
    evidence = valid_evidence(phase, manifest, "G16b")
    contract.validate_evidence(evidence, phase, tests, mutations)
    mutant = copy.deepcopy(evidence)
    mutant["conditional_items"] = []
    expect_reject("G16b without M4 decision", lambda value: contract.validate_evidence(
        value, phase, tests, mutations), mutant)
    checks += 1
    mutant = copy.deepcopy(evidence)
    mutant["fixtures"] = [item for item in mutant["fixtures"] if item["id"] != "FM-15"]
    expect_reject("G16b without four MiB fixture", lambda value: contract.validate_evidence(
        value, phase, tests, mutations), mutant)
    checks += 1
    mutant = copy.deepcopy(evidence)
    mutant["measurements"].append(copy.deepcopy(mutant["measurements"][0]))
    expect_reject("duplicate measurement", lambda value: contract.validate_evidence(
        value, phase, tests, mutations), mutant)
    checks += 1
    mutant = copy.deepcopy(evidence)
    mutant["measurements"] = [
        item for item in mutant["measurements"]
        if not (item["fixture_id"] == "FM-15" and item["kind"] == "Bfb")
    ]
    expect_reject("G16b missing per-fixture Bfb", lambda value: contract.validate_evidence(
        value, phase, tests, mutations), mutant)
    checks += 1
    mutant = copy.deepcopy(evidence)
    mutant["tests"] = mutant["tests"][:1]
    expect_reject("incomplete test evidence", lambda value: contract.validate_evidence(
        value, phase, tests, mutations), mutant)
    checks += 1
    mutant = copy.deepcopy(evidence)
    mutant["generated_at"] = "2026-99-99T00:00:00Z"
    expect_reject("invalid evidence timestamp", lambda value: contract.validate_evidence(
        value, phase, tests, mutations), mutant)
    checks += 1
    mutant = copy.deepcopy(evidence)
    mutant["tests"][0]["sha256"] = "bad"
    expect_reject("invalid test evidence hash", lambda value: contract.validate_evidence(
        value, phase, tests, mutations), mutant)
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
        for item in bundle["measurements"]:
            fixture = fixture_by_id[item["fixture_id"]]
            report = valid_report(manifest)
            report["phase"] = item["kind"]
            report["fixture_id"] = item["fixture_id"]
            report["source"] = {"display_path": fixture["path"],
                                "bytes": fixture["source_bytes"],
                                "sha256": fixture["sha256"]}
            report["fixture_manifest_sha256"] = bundle["provenance"]["fixture_manifest_sha256"]
            report["build"]["measurement_script_sha256"] = bundle["provenance"]["measurement_script_sha256"]
            report["build"]["toolchain_manifest_sha256"] = bundle["provenance"]["toolchain_manifest_sha256"]
            report["build"]["commit"] = phase["freeze"]["commit"] if item["kind"] == "B0" else bundle["commit"]
            report["build"]["worktree_dirty"] = item["kind"] == "B0"
            path = root / item["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(report), encoding="utf-8")
            item["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        junit = (b'<testsuite tests="1" failures="0" errors="0" skipped="0" disabled="0">'
                 b'<testcase name="pass"/></testsuite>')
        for item in bundle["tests"]:
            path = root / item["evidence"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(junit)
            item["sha256"] = hashlib.sha256(junit).hexdigest()
        for item in bundle["adversarial_mutations"]:
            path = root / item["evidence"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"killed by test")
            item["sha256"] = hashlib.sha256(b"killed by test").hexdigest()
        for item in bundle["artifacts"]:
            path = root / item["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"artifact")
            item["sha256"] = hashlib.sha256(b"artifact").hexdigest()
        contract.validate_evidence(bundle, phase, tests, mutations, evidence_root=root)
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
            contract.validate_evidence(escaped, phase, tests, mutations,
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
            contract.validate_evidence(bundle, phase, tests, mutations, evidence_root=root)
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

    print(f"adversarial frontend-memory: {checks} fail-closed checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
