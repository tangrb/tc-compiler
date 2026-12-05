#!/usr/bin/env python3
"""Negative checks for 0.0.49 M1 access/copy and B1 evidence tooling."""

from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


fixtures = load("be_fixtures_m1", ROOT / "tests/tools/backend_efficiency_fixtures.py")
stage = load("be_stage_m1", ROOT / "tests/tools/backend_efficiency_stage.py")
shape = load("be_shape_m1", ROOT / "tests/tools/backend_efficiency_m1.py")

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


def valid_b1() -> dict:
    profiles = {}
    for profile in stage.perf.PROFILES:
        workloads = {"startup_dynamic_insns": 1_000,
                     "startup_repeats": [1_000, 1_000, 1_000]}
        for name, count in (("struct_field.tc", 800_000),
                            ("struct_copy.tc", 750_000)):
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
    return {"schema": 1, "kind": "M1-B1", "provenance": valid_provenance(),
            "baseline_startup_dynamic_insns": {p: 1_000 for p in stage.perf.PROFILES},
            "profiles": profiles}


def main() -> int:
    manifest = json.loads((ROOT / "tests/fixtures/backend_efficiency/manifest.json").read_text())
    bad_assertion = copy.deepcopy(manifest)
    bad_assertion["cases"][2]["subcases"][0]["assertions"].append("COPY_ANY_WIDTH")
    rejects("copy assertion vocabulary", lambda: fixtures.validate_assertions(bad_assertion))

    report = valid_b1()
    stage.validate_stage_report(report, "B1")
    check(True, "valid B1 report")

    missing_profile = copy.deepcopy(report)
    missing_profile["profiles"].pop("arm32-baremetal")
    rejects("B1 missing profile", lambda: stage.validate_stage_report(missing_profile, "B1"))

    bad_repeat = copy.deepcopy(report)
    bad_repeat["profiles"]["riscv32-baremetal"]["struct_copy.tc"]["repeats"][1] += 1
    rejects("B1 repeat mismatch", lambda: stage.validate_stage_report(bad_repeat, "B1"))

    slow = copy.deepcopy(report)
    slow["profiles"]["arm32-baremetal"]["struct_field.tc"]["dynamic_insns"] = 900_000
    slow["profiles"]["arm32-baremetal"]["struct_field.tc"]["repeats"] = [900_000] * 3
    rejects("B1 dynamic threshold", lambda: stage.validate_stage_report(slow, "B1"))

    large_text = copy.deepcopy(report)
    large_text["profiles"]["aarch64-linux-user"]["struct_copy.tc"]["elf"]["text_bytes"] = 10_400
    rejects("B1 text regression", lambda: stage.validate_stage_report(large_text, "B1"))

    large_file = copy.deepcopy(report)
    large_file["profiles"]["aarch64-baremetal"]["struct_field.tc"]["elf"]["file_bytes"] = 20_700
    rejects("B1 file regression", lambda: stage.validate_stage_report(large_file, "B1"))

    shape.FAILS.clear()
    shape.check_asm("aarch64-linux-user", "ldrb w9, [x16]", "memcpy", "tc_rt_memmove")
    check(bool(shape.FAILS), "assembly shape accepted byte/non-inline copy")

    if FAILS:
        for failure in FAILS:
            print(f"FAIL: {failure}")
        return 1
    print(f"backend-efficiency M1 adversary: {CHECKS} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
