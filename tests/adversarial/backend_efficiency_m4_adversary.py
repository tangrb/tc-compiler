#!/usr/bin/env python3
"""Adversarial 0.0.49 M4 report publication, determinism, and evidence checks."""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


stage = load("be_stage_m4_adv", ROOT / "tests/tools/backend_efficiency_stage.py")
report = load("be_report_m4_adv", ROOT / "tests/tools/backend_efficiency_report.py")
perf = load("be_perf_m4_adv", ROOT / "tests/tools/backend_efficiency_perf.py")

CHECKS = 0
FAILS: list[str] = []
FIXTURE = ROOT / "tests/fixtures/backend_efficiency/float_normal_f32/root.tc"


def check(condition: bool, message: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        FAILS.append(message)


def rejects(label: str, callback) -> None:
    try:
        callback()
    except (ValueError, RuntimeError):
        check(True, label)
    except Exception as exc:  # noqa: BLE001 - adversary reports unexpected failures
        check(False, f"{label}: unexpected {type(exc).__name__}: {exc}")
    else:
        check(False, f"{label}: mutation was accepted")


def run(command: list[str], cwd: Path, env: dict[str, str] | None = None):
    return subprocess.run(command, cwd=cwd, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=180, env=env)


def valid_provenance() -> dict:
    tools = {name: {"path": f"/tools/{name}", "version": "test"}
             for name in ("clang", "llvm-ar", "ld.lld", "gdb",
                          "qemu-system-aarch64", "qemu-system-arm",
                          "qemu-system-riscv32")}
    return {
        "baseline_report_sha256": "0" * 64,
        "calibration_sha256": "0" * 64,
        "product_source_sha256": "0" * 64,
        "fixture_sha256": "0" * 64,
        "tc_aot_sha256": "0" * 64,
        "stage_script_sha256": "0" * 64,
        "measurement_script_sha256": "0" * 64,
        "head_commit": "0" * 40,
        "qemu_args": "-accel tcg,one-insn-per-tb=on -d exec -D <log>",
        "environment": {"LC_ALL": "C", "LANG": "C", "TZ": "UTC"},
        "tools": tools,
    }


def valid_bf() -> dict:
    profiles = {}
    for profile in perf.PROFILES:
        workloads = {"startup_dynamic_insns": 1_000,
                     "startup_repeats": [1_000, 1_000, 1_000]}
        for name in stage.STAGES["Bf"]:
            if not stage.applicable("Bf", profile, name):
                continue
            count = 700_000
            elf_class = 32 if profile in ("arm32-baremetal", "riscv32-baremetal") else 64
            workloads[name] = {
                "baseline_dynamic_insns": 1_000_000,
                "dynamic_insns": count,
                "repeats": [count, count, count],
                "baseline_elf": {"text_bytes": 10_000, "file_bytes": 20_000,
                                 "elf_class": elf_class, "elf_sha256": "0" * 64},
                "elf": {"text_bytes": 10_000, "file_bytes": 20_000,
                        "elf_class": elf_class, "elf_sha256": "0" * 64},
                "artifacts": {kind: "0" * 64 for kind in stage.b0.ARTIFACTS},
                "trace_gz_sha256": ["0" * 64] * 3,
                "duplicate_trace_records": [0, 0, 0],
            }
        profiles[profile] = workloads
    return {"schema": 1, "kind": "M4-Bf", "provenance": valid_provenance(),
            "baseline_startup_dynamic_insns": {p: 1_000 for p in perf.PROFILES},
            "profiles": profiles}


def evidence_checks() -> None:
    payload = valid_bf()
    stage.validate_stage_report(payload, "Bf")
    check(True, "valid Bf report")
    item = copy.deepcopy(payload)
    item["profiles"]["arm32-baremetal"]["float_normal_f64.tc"] = copy.deepcopy(
        item["profiles"]["aarch64-linux-user"]["float_normal_f64.tc"])
    rejects("Bf ARM32 F64 hardware entry",
            lambda: stage.validate_stage_report(item, "Bf"))
    item = copy.deepcopy(payload)
    item["profiles"]["aarch64-baremetal"].pop("struct_copy.tc")
    rejects("Bf missing workload",
            lambda: stage.validate_stage_report(item, "Bf"))


def report_contract_checks(root: Path, tc_aot: str) -> dict:
    report_path = root / "valid-report.json"
    result = run([tc_aot, "--profile=aarch64-baremetal", "--emit=asm",
                  f"--opt-report={report_path.name}", str(FIXTURE)], root)
    check(result.returncode == 0, f"valid report build failed: {result.stderr!r}")
    check(result.stderr == b"", "explicit report polluted stderr")
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    report.validate_report(payload)

    mutations = []
    item = copy.deepcopy(payload)
    item.pop("debug")
    mutations.append(("missing report field", item))
    item = copy.deepcopy(payload)
    item["extra"] = True
    mutations.append(("unknown report field", item))
    item = copy.deepcopy(payload)
    item["checked"] = 0
    mutations.append(("boolean report field", item))
    item = copy.deepcopy(payload)
    item["contract_version"] = 2
    mutations.append(("unsupported report contract", item))
    item = copy.deepcopy(payload)
    item["functions"][0]["symbol"] = "../../evil"
    mutations.append(("invalid report symbol", item))
    item = copy.deepcopy(payload)
    next(function for function in item["functions"]
         if function["symbol"] == "tc_main")["source_name"] = "not-program"
    mutations.append(("invalid top-level source", item))
    item = copy.deepcopy(payload)
    item["functions"].append(copy.deepcopy(item["functions"][0]))
    mutations.append(("duplicate report symbol", item))
    item = copy.deepcopy(payload)
    fields = list(item.items())
    fields[5], fields[6] = fields[6], fields[5]
    item = dict(fields)
    mutations.append(("report field order", item))
    item = copy.deepcopy(payload)
    item["functions"][0]["frame_registry"] = "unknown"
    mutations.append(("report frame enum", item))
    item = copy.deepcopy(payload)
    item["functions"][0]["saved_mask"] = "0x00"
    mutations.append(("noncanonical saved mask", item))
    item = copy.deepcopy(payload)
    item["functions"][0]["saved_mask"] = "0x1"
    mutations.append(("illegal saved mask", item))
    item = copy.deepcopy(payload)
    item["functions"][0]["reasons"] = ["FP_HARDWARE_F32", "FIELD_MIN_WIDTH"]
    mutations.append(("report reason order", item))
    item = copy.deepcopy(payload)
    item["functions"][0]["reasons"] = ["NOT_A_REASON"]
    mutations.append(("unknown report reason", item))
    item = copy.deepcopy(payload)
    item["functions"][0]["native_float_ops"] = -1
    mutations.append(("negative report count", item))
    item = copy.deepcopy(payload)
    item["functions"][0]["outgoing_bytes"] = 1 << 64
    mutations.append(("overflow report count", item))
    for label, item in mutations:
        rejects(label, lambda item=item: report.validate_report(item))
    return payload


def cli_checks(root: Path, tc_aot: str) -> None:
    for kind in ("obj", "elf", "flat"):
        result = run([tc_aot, "--profile=aarch64-baremetal", f"--emit={kind}",
                      "--opt-report", str(FIXTURE)], root)
        check(result.returncode == 2,
              f"pathless {kind} report: expected usage exit 2, got {result.returncode}")
    for option in (["--dump-linemap"], ["--stats"], ["--trace=ir"]):
        result = run([tc_aot, "--profile=aarch64-baremetal", "--emit=asm",
                      "--opt-report", *option, str(FIXTURE)], root)
        check(result.returncode == 2,
              f"mixed stderr observation {option}: expected usage exit 2, got {result.returncode}")
    for option in ("--syntax-only", "--sem-only", "--static-only"):
        result = run([tc_aot, option, "--opt-report", str(FIXTURE)], root)
        check(result.returncode == 2,
              f"partial check {option}: expected usage exit 2, got {result.returncode}")
    for options in (["--opt-report", "--opt-report"],
                    ["--opt-report="]):
        result = run([tc_aot, "--emit=asm", *options, str(FIXTURE)], root)
        check(result.returncode == 2,
              f"invalid report option {options}: expected usage exit 2, got {result.returncode}")

    output = root / "alias.s"
    result = run([tc_aot, "--profile=aarch64-baremetal", "--emit=asm",
                  f"--output={output.name}", f"--opt-report={output.name}",
                  str(FIXTURE)], root)
    check(result.returncode == 2, "report/result alias was not rejected as usage")
    source_copy = root / "source-copy.tc"
    source_copy.write_bytes(FIXTURE.read_bytes())
    result = run([tc_aot, "--profile=aarch64-baremetal", "--emit=asm",
                  f"--opt-report={source_copy.name}", str(source_copy)], root)
    check(result.returncode != 0, "report/source alias was accepted")
    check(source_copy.read_bytes() == FIXTURE.read_bytes(),
          "report/source alias modified the source")

    bad = root / "bad.tc"
    bad.write_text("#program\nvar x: int32 = copy int32, nope\n", encoding="utf-8")
    preserved = root / "preserved.json"
    preserved.write_bytes(b"previous-report\n")
    result = run([tc_aot, "--emit=asm", f"--opt-report={preserved.name}",
                  str(bad)], root)
    check(result.returncode != 0, "invalid source unexpectedly compiled")
    check(preserved.read_bytes() == b"previous-report\n",
          "compilation failure replaced an existing report")

    directory_report = root / "report-directory"
    directory_report.mkdir(exist_ok=True)
    result = run([tc_aot, "--profile=aarch64-baremetal", "--emit=asm",
                  f"--opt-report={directory_report.name}", str(FIXTURE)], root)
    check(result.returncode == 2,
          f"report directory path: expected usage exit 2, got {result.returncode}")
    blocked_parent = root / "not-a-directory"
    blocked_parent.write_bytes(b"blocked")
    missing_parent = blocked_parent / "report.json"
    result = run([tc_aot, "--profile=aarch64-baremetal", "--emit=asm",
                  f"--opt-report={missing_parent}", str(FIXTURE)], root)
    check(result.returncode == 70,
          f"report blocked parent: expected exit 70, got {result.returncode}")

    env = dict(os.environ)
    env["PATH"] = str(root)
    unpublished = root / "external-failure.json"
    if unpublished.exists():
        unpublished.unlink()
    result = run([tc_aot, "--profile=aarch64-baremetal", "--emit=obj",
                  f"--output=external-failure.o",
                  f"--opt-report={unpublished.name}", str(FIXTURE)], root, env)
    check(result.returncode == 70,
          f"external tool failure: expected exit 70, got {result.returncode}")
    check(not unpublished.exists(), "external tool failure published a report")


def determinism_checks(root: Path, tc_aot: str) -> None:
    plain = root / "debug-plain.s"
    observed = root / "debug-observed.s"
    debug_report = root / "debug-report.json"
    base = run([tc_aot, "--profile=aarch64-baremetal", "--emit=asm", "--debug",
                f"--output={plain.name}", str(FIXTURE)], root)
    result = run([tc_aot, "--profile=aarch64-baremetal", "--emit=asm", "--debug",
                  f"--output={observed.name}", f"--opt-report={debug_report.name}",
                  str(FIXTURE)], root)
    check(base.returncode == 0 and result.returncode == 0,
          "debug report build failed")
    check(plain.is_file() and observed.is_file() and
          plain.read_bytes() == observed.read_bytes(),
          "optimization report changed debug assembly bytes")
    payload = json.loads(debug_report.read_text(encoding="utf-8"))
    report.validate_report(payload)
    check(payload["debug"] is True, "debug report metadata was not set")

    for level in ("O0", "O2"):
        first = root / f"report-{level}-a.json"
        second = root / f"report-{level}-b.json"
        for path in (first, second):
            result = run([tc_aot, "--profile=aarch64-baremetal", "--emit=asm",
                          f"--opt={level}", f"--opt-report={path.name}",
                          str(FIXTURE)], root)
            check(result.returncode == 0,
                  f"{level} report build failed: {result.stderr!r}")
        check(first.read_bytes() == second.read_bytes(),
              f"{level} optimization report is not deterministic")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path,
                        default=ROOT / ".tmp/backend-efficiency-m4-adversary")
    args = parser.parse_args()
    root = args.work_dir
    root.mkdir(parents=True, exist_ok=True)
    tc_aot = str(args.tc_aot.resolve())
    try:
        evidence_checks()
        report_contract_checks(root, tc_aot)
        cli_checks(root, tc_aot)
        determinism_checks(root, tc_aot)
    except (OSError, ValueError, KeyError, report.ReportError,
            subprocess.SubprocessError) as exc:
        FAILS.append(str(exc))
    if FAILS:
        for failure in FAILS:
            print(f"FAIL: {failure}")
        return 1
    print(f"backend-efficiency M4 adversary: {CHECKS} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
