#!/usr/bin/env python3
"""Negative checks for 0.0.49 M3 floating-point lowering and B3 evidence."""

from __future__ import annotations

import copy
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


stage = load("be_stage_m3", ROOT / "tests/tools/backend_efficiency_stage.py")
shape = load("be_shape_m3", ROOT / "tests/tools/backend_efficiency_m3.py")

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
    except (ValueError, RuntimeError):
        check(True, label)
    except Exception as exc:  # noqa: BLE001 - adversary reports unexpected failures
        check(False, f"{label}: unexpected {type(exc).__name__}: {exc}")
    else:
        check(False, f"{label}: mutation was accepted")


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


def valid_b3() -> dict:
    profiles = {}
    for profile in stage.perf.PROFILES:
        workloads = {"startup_dynamic_insns": 1_000,
                     "startup_repeats": [1_000, 1_000, 1_000]}
        names = [name for name in stage.STAGES["B3"]
                 if stage.applicable("B3", profile, name)]
        for name in names:
            count = 700_000 if name.endswith("f32.tc") else 500_000
            workloads[name] = {
                "baseline_dynamic_insns": 1_000_000,
                "dynamic_insns": count,
                "repeats": [count, count, count],
                "baseline_elf": {"text_bytes": 10_000, "file_bytes": 20_000,
                                 "elf_class": 32 if profile in ("arm32-baremetal", "riscv32-baremetal") else 64,
                                 "elf_sha256": "0" * 64},
                "elf": {"text_bytes": 10_000, "file_bytes": 20_000,
                        "elf_class": 32 if profile in ("arm32-baremetal", "riscv32-baremetal") else 64,
                        "elf_sha256": "0" * 64},
                "artifacts": {kind: "0" * 64 for kind in stage.b0.ARTIFACTS},
                "trace_gz_sha256": ["0" * 64] * 3,
                "duplicate_trace_records": [0, 0, 0],
            }
        profiles[profile] = workloads
    return {"schema": 1, "kind": "M3-B3", "provenance": valid_provenance(),
            "baseline_startup_dynamic_insns": {p: 1_000 for p in stage.perf.PROFILES},
            "profiles": profiles}


def main() -> int:
    report = valid_b3()
    stage.validate_stage_report(report, "B3")
    check(True, "valid B3 report")

    missing = copy.deepcopy(report)
    missing["profiles"].pop("riscv32-baremetal")
    rejects("B3 missing profile", lambda: stage.validate_stage_report(missing, "B3"))

    arm_f64 = copy.deepcopy(report)
    arm_f64["profiles"]["arm32-baremetal"]["float_normal_f64.tc"] = copy.deepcopy(
        arm_f64["profiles"]["aarch64-linux-user"]["float_normal_f64.tc"])
    rejects("B3 ARM32 F64 hardware entry",
            lambda: stage.validate_stage_report(arm_f64, "B3"))

    repeat = copy.deepcopy(report)
    repeat["profiles"]["arm32-baremetal"]["float_normal_f32.tc"]["repeats"][1] += 1
    rejects("B3 repeat mismatch",
            lambda: stage.validate_stage_report(repeat, "B3"))

    slow = copy.deepcopy(report)
    slow["profiles"]["aarch64-baremetal"]["float_normal_f32.tc"]["dynamic_insns"] = 900_000
    slow["profiles"]["aarch64-baremetal"]["float_normal_f32.tc"]["repeats"] = [900_000] * 3
    rejects("B3 dynamic threshold",
            lambda: stage.validate_stage_report(slow, "B3"))

    large = copy.deepcopy(report)
    large["profiles"]["aarch64-baremetal"]["float_normal_f32.tc"]["elf"]["file_bytes"] = 20_700
    rejects("B3 file regression",
            lambda: stage.validate_stage_report(large, "B3"))

    shape.FAILS.clear()
    shape.check_asm("aarch64-linux-user", "fadd s0\nfcmp s0\nmrs x9, fpcr\nmsr fpcr, x9",
                    "fadd d0\nfcmp d0\nmrs x9, fpcr\nmsr fpcr, x9")
    check(bool(shape.FAILS), "AArch64 missing FPSR state accepted")

    shape.FAILS.clear()
    shape.check_asm("arm32-baremetal", "vadd.f32\nvcmp.f32\nvmrs r12, fpscr\nvmsr fpscr, r12",
                    "vadd.f64\ntc_arm32_float64_binop\ntc_arm32_float64_compare")
    check(bool(shape.FAILS), "ARM32 F64 hardware arithmetic accepted")

    shape.FAILS.clear()
    shape.check_asm("riscv32-baremetal", "fadd.s\nfeq.s\ncsrrw t0, fcsr, zero\ncsrw fcsr, t0",
                    "fadd.d\nfeq.d\ncsrrw t0, fcsr, zero\ncsrw fcsr, t0")
    check(bool(shape.FAILS), "RISC-V missing mstatus.FS state accepted")

    if FAILS:
        for failure in FAILS:
            print(f"FAIL: {failure}")
        return 1
    print(f"backend-efficiency M3 adversary: {CHECKS} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
