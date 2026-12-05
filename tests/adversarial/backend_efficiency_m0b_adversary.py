#!/usr/bin/env python3
"""Negative checks for 0.0.49 M0b fixture and B0 evidence tooling."""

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


fixtures = load("be_fixtures", ROOT / "tests/tools/backend_efficiency_fixtures.py")
b0 = load("be_b0", ROOT / "tests/tools/backend_efficiency_b0.py")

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


def valid_b0() -> dict:
    profiles = {}
    names = [Path(item["source"]).name for item in b0.perf.perf_subcases()]
    for profile in b0.perf.PROFILES:
        profiles[profile] = {}
        for name in names:
            profiles[profile][name] = {
                "artifacts": {kind: "0" * 64 for kind in b0.ARTIFACTS},
                "elf": {"elf_class": 32 if profile in ("arm32-baremetal", "riscv32-baremetal") else 64,
                        "text_bytes": 1, "file_bytes": 2, "elf_sha256": "0" * 64},
                "dynamic_insns": 1_000_000,
                "duplicate_trace_records": 0,
            }
    return {"schema": 1, "kind": "M0b-B0", "provenance": {},
            "calibration_provenance": {}, "profiles": profiles}


def main() -> int:
    manifest = json.loads((ROOT / "tests/fixtures/backend_efficiency/manifest.json").read_text())
    bad_assertion = copy.deepcopy(manifest)
    bad_assertion["cases"][0]["subcases"][0]["assertions"].append("NOT_AN_ASSERTION")
    rejects("fixture assertion vocabulary", lambda: fixtures.validate_assertions(bad_assertion))

    empty_assertion = copy.deepcopy(manifest)
    empty_assertion["cases"][0]["subcases"][0]["assertions"] = []
    rejects("fixture empty assertions", lambda: fixtures.validate_assertions(empty_assertion))

    report = valid_b0()
    b0.validate_b0_report(report)
    check(True, "valid B0 report")

    missing_profile = copy.deepcopy(report)
    missing_profile["profiles"].pop("arm32-baremetal")
    rejects("B0 missing profile", lambda: b0.validate_b0_report(missing_profile))

    bad_hash = copy.deepcopy(report)
    bad_hash["profiles"]["riscv32-baremetal"]["empty.tc"]["artifacts"]["elf"] = "bad"
    rejects("B0 artifact digest", lambda: b0.validate_b0_report(bad_hash))

    bad_count = copy.deepcopy(report)
    bad_count["profiles"]["aarch64-linux-user"]["struct_field.tc"]["dynamic_insns"] = 0
    rejects("B0 dynamic-insn count", lambda: b0.validate_b0_report(bad_count))

    if FAILS:
        for failure in FAILS:
            print(f"FAIL: {failure}")
        return 1
    print(f"backend-efficiency M0b adversary: {CHECKS} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
