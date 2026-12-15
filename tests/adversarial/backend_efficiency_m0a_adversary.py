#!/usr/bin/env python3
"""Negative checks for the 0.0.49 M0a evidence toolchain."""

from __future__ import annotations

import copy
import importlib.util
import json
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures/backend_efficiency"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


manifest = load("be_manifest", ROOT / "tests/tools/backend_efficiency_manifest.py")
perf = load("be_perf", ROOT / "tests/tools/backend_efficiency_perf.py")
report = load("be_report", ROOT / "tests/tools/backend_efficiency_report.py")
stage = load("be_stage", ROOT / "tests/tools/backend_efficiency_stage.py")

CHECKS = 0
FAILS: list[str] = []


def check(condition: bool, message: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        FAILS.append(message)


def rejects(label: str, callback) -> None:
    try:
        callback()
    except (manifest.ManifestError, perf.PerfError, report.ReportError, RuntimeError):
        check(True, label)
    except Exception as exc:  # noqa: BLE001 - adversary reports unexpected failures
        check(False, f"{label}: unexpected {type(exc).__name__}: {exc}")
    else:
        check(False, f"{label}: mutation was accepted")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="tc-be-m0a-adv-") as temporary:
        root = Path(temporary)
        missing = root / "missing-source"
        shutil.copytree(FIXTURES, missing)
        (missing / "struct_fields/root.tc").unlink()
        rejects("manifest missing source", lambda: manifest.validate(missing / "manifest.json"))

        sidecar = root / "bad-sidecar"
        shutil.copytree(FIXTURES, sidecar)
        path = sidecar / "struct_fields/sidecar.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["case_id"] = "TC-BE-9999"
        path.write_text(json.dumps(payload), encoding="utf-8")
        rejects("manifest sidecar identity", lambda: manifest.validate(sidecar / "manifest.json"))

        traversal = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
        traversal["cases"][0]["subcases"][0]["source"] = "../outside.tc"
        rejects("manifest path traversal", lambda: manifest.validate_data(traversal))

        trace = root / "trace.log"
        trace.write_bytes(b"Trace 0: 0x80000000 [00000000/00000000/00000013/00000000]\n"
                          b"Trace 0: dropped-record\n")
        rejects("trace malformed record", lambda: perf.parse_trace(trace))

        truncated = root / "truncated.elf"
        truncated.write_bytes(b"\x7fELF")
        rejects("ELF truncated header", lambda: perf.elf_metrics(truncated))

        extended = root / "extended.elf"
        data = bytearray(perf.synthetic_elf(32))
        data[48:50] = b"\0\0"
        extended.write_bytes(data)
        rejects("ELF extended numbering", lambda: perf.elf_metrics(extended))

        base = json.loads((FIXTURES / "opt_report/report.json").read_text(encoding="utf-8"))
        unknown = dict(base)
        unknown["extra"] = 1
        rejects("report unknown field", lambda: report.validate_report(unknown))
        bad_mask = json.loads(json.dumps(base))
        bad_mask["functions"][0]["saved_mask"] = "0x1"
        rejects("report saved mask", lambda: report.validate_report(bad_mask))

        baseline_path = FIXTURES / "perf_workloads" / "b0.json"
        calibration_path = FIXTURES / "perf_workloads" / "calibration.json"
        args = SimpleNamespace(
            baseline=baseline_path, calibration=calibration_path,
            clang="drifted-clang", llvm_ar="drifted-llvm-ar", lld="drifted-lld",
            gdb="drifted-gdb", qemu_aarch64="drifted-qemu-aarch64",
            qemu_arm="drifted-qemu-arm", qemu_riscv="drifted-qemu-riscv")
        original_check = stage.perf.check_calibration
        calibration_checked = []

        def reject_calibration(path, current, **kwargs):
            calibration_checked.append((path, current))
            raise stage.perf.PerfError("calibration tool drifted: clang")

        stage.perf.check_calibration = reject_calibration
        try:
            try:
                stage.validate_measurement_inputs(args)
            except RuntimeError as error:
                check(str(error) == "calibration tool drifted: clang",
                      "stage calibration drift error")
            else:
                check(False, "stage accepted calibration toolchain drift")
        finally:
            stage.perf.check_calibration = original_check
        check(calibration_checked == [(calibration_path, args)],
              "stage validates calibration before measurement")

        calibration = json.loads(calibration_path.read_text(encoding="utf-8"))
        recorded_tools = calibration["provenance"]["tools"]
        portable_args = SimpleNamespace(
            calibration=calibration_path,
            clang="portable-clang", llvm_ar="portable-llvm-ar", lld="portable-lld",
            gdb="portable-gdb", qemu_aarch64="portable-qemu-aarch64",
            qemu_arm="portable-qemu-arm", qemu_riscv="portable-qemu-riscv")
        portable_versions = {
            "portable-clang": recorded_tools["clang"]["version"],
            "portable-llvm-ar": recorded_tools["llvm-ar"]["version"],
            "portable-lld": recorded_tools["ld.lld"]["version"],
            "portable-gdb": recorded_tools["gdb"]["version"],
            "portable-qemu-aarch64": recorded_tools["qemu-system-aarch64"]["version"],
            "portable-qemu-arm": recorded_tools["qemu-system-arm"]["version"],
            "portable-qemu-riscv": recorded_tools["qemu-system-riscv32"]["version"],
        }
        original_version = perf.version
        original_stage_version = stage.perf.version
        perf.version = lambda tool: portable_versions[tool]
        stage.perf.version = perf.version
        try:
            perf.check_calibration(calibration_path, portable_args,
                                   require_toolchain=False)
            check(True, "portable calibration accepts equivalent tool versions")
            rejects("strict calibration rejects relocated tools",
                    lambda: perf.check_calibration(calibration_path, portable_args))
            malformed = copy.deepcopy(calibration)
            malformed["provenance"]["tools"].pop("clang")
            malformed_path = root / "malformed-calibration.json"
            malformed_path.write_text(json.dumps(malformed), encoding="utf-8")
            rejects("portable calibration rejects missing tool records",
                    lambda: perf.check_calibration(malformed_path, portable_args,
                                                   require_toolchain=False))
            fixture_paths = [path for path in perf.FIXTURES.rglob("*")
                             if path.is_file() and path.name not in
                             {"b0.json", "calibration.json", "manifest.json"}]
            matching = copy.deepcopy(calibration)
            matching["provenance"]["measurement_script_sha256"] = perf.sha256_file(
                ROOT / "tests/tools/backend_efficiency_perf.py")
            matching["provenance"]["fixture_sha256"] = perf.tree_hash(fixture_paths)
            check(stage.calibration_environment_matches(matching, portable_args),
                  "matching tool versions and measurement inputs reuse frozen B0")
            drifted_script = copy.deepcopy(matching)
            drifted_script["provenance"]["measurement_script_sha256"] = "0" * 64
            check(not stage.calibration_environment_matches(drifted_script, portable_args),
                  "measurement script drift requires environment B0")
        finally:
            perf.version = original_version
            stage.perf.version = original_stage_version

        environment_profiles = {}
        for profile in perf.PROFILES:
            expected_class = 32 if profile in ("arm32-baremetal", "riscv32-baremetal") else 64
            workloads = {}
            for name in sorted(stage.stage_workloads("Bf", profile)):
                workloads[name] = {
                    "iterations": calibration["profiles"][profile]["workloads"][name]["iterations"],
                    "dynamic_insns": 10000 if name == "empty.tc" else 1000000,
                    "duplicate_trace_records": 0,
                    "elf": {"elf_class": expected_class, "elf_sha256": "a" * 64,
                            "file_bytes": 8192, "text_bytes": 4096},
                }
            environment_profiles[profile] = workloads
        environment = {
            "schema": 1, "kind": "M0b-B0-environment", "stage": "Bf",
            "baseline_tag": calibration["provenance"]["baseline_tag"],
            "baseline_commit": "f" * 40,
            "baseline_tag_commit": calibration["provenance"]["baseline_commit"],
            "calibration_sha256": perf.sha256_file(calibration_path),
            "calibration_provenance": calibration["provenance"],
            "fixture_sha256": "b" * 64,
            "measurement_script_sha256": perf.sha256_file(
                ROOT / "tests/tools/backend_efficiency_perf.py"),
            "stage_script_sha256": stage.perf.sha256_file(
                Path(stage.__file__).resolve()),
            "iteration_policy": "frozen-minimum/current-environment",
            "qemu_args": "-accel tcg,one-insn-per-tb=on -d exec -D <log>",
            "environment": {"LC_ALL": "C", "LANG": "C", "TZ": "UTC"},
            "tools": recorded_tools, "profiles": environment_profiles,
        }
        stage.validate_environment_baseline_report(
            environment, "Bf", calibration_path, calibration, "f" * 40)
        check(True, "environment B0 accepts a complete stage baseline")
        wrong_commit = copy.deepcopy(environment)
        wrong_commit["baseline_commit"] = "e" * 40
        rejects("environment B0 rejects baseline commit mismatch",
                lambda: stage.validate_environment_baseline_report(
                    wrong_commit, "Bf", calibration_path, calibration, "f" * 40))
        missing_workload = copy.deepcopy(environment)
        missing_workload["profiles"]["aarch64-baremetal"].pop("struct_field.tc")
        rejects("environment B0 rejects missing stage workload",
                lambda: stage.validate_environment_baseline_report(
                    missing_workload, "Bf", calibration_path, calibration))
        excessive_startup = copy.deepcopy(environment)
        excessive_startup["profiles"]["aarch64-baremetal"]["empty.tc"]["dynamic_insns"] = 2000000
        rejects("environment B0 rejects excessive startup ratio",
                lambda: stage.validate_environment_baseline_report(
                    excessive_startup, "Bf", calibration_path, calibration))
        lowered_iterations = copy.deepcopy(environment)
        lowered_iterations["profiles"]["aarch64-baremetal"]["struct_field.tc"]["iterations"] = 1
        rejects("environment B0 rejects iterations below frozen calibration",
                lambda: stage.validate_environment_baseline_report(
                    lowered_iterations, "Bf", calibration_path, calibration))
        wrong_policy = copy.deepcopy(environment)
        wrong_policy["iteration_policy"] = "dynamic"
        rejects("environment B0 rejects a dynamic iteration policy",
                lambda: stage.validate_environment_baseline_report(
                    wrong_policy, "Bf", calibration_path, calibration))
        wrong_stage_digest = copy.deepcopy(environment)
        wrong_stage_digest["stage_script_sha256"] = "0" * 64
        rejects("environment B0 rejects stage-script digest drift",
                lambda: stage.validate_environment_baseline_report(
                    wrong_stage_digest, "Bf", calibration_path, calibration))
        missing_iterations = copy.deepcopy(environment)
        missing_iterations["profiles"]["aarch64-baremetal"]["struct_field.tc"].pop("iterations")
        rejects("environment B0 rejects missing iteration provenance",
                lambda: stage.validate_environment_baseline_report(
                    missing_iterations, "Bf", calibration_path, calibration))

        original_measure = stage.perf.measure_once
        try:
            def fake_measure(tc_aot, qemu, profile, name, iterations, work, timeout):
                work.mkdir(parents=True, exist_ok=True)
                return {"dynamic_insns": 1000 + iterations * 1000}

            stage.perf.measure_once = fake_measure
            measured_args = SimpleNamespace(timeout=1)
            iterations, measured = stage.measure_environment_workload(
                measured_args, root / "tc-aot", "qemu", "aarch64-baremetal",
                "struct_field.tc", 100, 1000, root / "env-workload")
            check(iterations == 1000 and measured["dynamic_insns"] == 1001000,
                  "environment workload did not calibrate upward to the target")
            iterations, measured = stage.measure_environment_workload(
                measured_args, root / "tc-aot", "qemu", "aarch64-baremetal",
                "struct_field.tc", 2000, 1000, root / "env-workload-frozen")
            check(iterations == 2000 and measured["dynamic_insns"] == 2001000,
                  "environment workload lowered frozen iterations")
        finally:
            stage.perf.measure_once = original_measure

        mismatched = root / "mismatched-b0.json"
        payload = json.loads(baseline_path.read_text(encoding="utf-8"))
        payload["calibration_sha256"] = "0" * 64
        mismatched.write_text(json.dumps(payload), encoding="utf-8")
        args.baseline = mismatched
        stage.perf.check_calibration = lambda path, current, **kwargs: None
        try:
            try:
                stage.validate_measurement_inputs(args)
            except RuntimeError as error:
                check(str(error) == "B0 calibration digest mismatch",
                      "stage calibration digest mismatch error")
            else:
                check(False, "stage accepted mismatched B0 calibration")
        finally:
            stage.perf.check_calibration = original_check

    if FAILS:
        for failure in FAILS:
            print(f"FAIL: {failure}")
        return 1
    print(f"backend-efficiency M0a adversary: {CHECKS} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
