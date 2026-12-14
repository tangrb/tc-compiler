#!/usr/bin/env python3
"""Adversarial checks for 0.0.50 M0b interfaces, B0 evidence and skeletons."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/tools"))

import inline_asm_b0 as b0  # noqa: E402
import inline_asm_gate as gate  # noqa: E402
import inline_asm_product_skeleton as skeleton  # noqa: E402


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run(command: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"command timed out: {command}") from exc


def check_old_failures(tc_aot: Path, work: Path) -> int:
    require(not skeleton.is_expected_old_failure("frontend", "No such file or directory"),
            "path error was classified as an expected old failure")
    require(not skeleton.is_expected_old_failure("unknown", "frontend skeleton still rejects valid raw asm"),
            "unknown mode was classified as an expected old failure")
    for mode in skeleton.MODES:
        if mode in {"frontend", "ir", "shape", "execution", "runtime",
                    "conformance", "determinism", "adversarial"}:
            continue
        result = run([sys.executable,
                      str(ROOT / "tests/tools/inline_asm_product_skeleton.py"),
                      "--mode", mode, "--tc-aot", str(tc_aot.resolve()),
                      "--work-dir", str(work / mode)])
        stderr = result.stderr.decode("utf-8", "replace")
        require(result.returncode != 0, f"{mode}: old implementation unexpectedly passed")
        require(skeleton.is_expected_old_failure(mode, stderr),
                f"{mode}: false-positive skeleton failure: {stderr.strip()}")
    return len(skeleton.MODES) - 8


def check_registrations(build_dir: Path) -> int:
    result = run(["ctest", "--test-dir", str(build_dir), "--show-only=json-v1"])
    require(result.returncode == 0, "cannot inspect CTest registrations")
    tests = json.loads(result.stdout)["tests"]
    names = [item["name"] for item in tests]
    require(len(names) == len(set(names)), "duplicate CTest names")
    for suite in gate.SUITES:
        matches = [item for item in tests if item["name"] == suite]
        require(len(matches) == 1, f"{suite}: registration count is {len(matches)}")
        properties = {item["name"]: item["value"] for item in matches[0].get("properties", [])}
        if suite in {"frontend.inline_asm", "ir.asm_intrinsics",
                     "backend.inline_asm_shape", "backend.asm_execution",
                     "runtime.intrinsics", "conformance.s12_inline_asm",
                     "determinism.s12", "adversarial.inline_asm"}:
            require(properties.get("WILL_FAIL") is not True,
                    f"{suite} must be a real passing suite")
        else:
            require(properties.get("WILL_FAIL") is True, f"{suite}: WILL_FAIL is not enabled")
    return len(gate.SUITES)


def check_sidecar_identity(work: Path) -> int:
    fixture_root = work / "fixture-root"
    case_dir = fixture_root / "tests/fixtures/inline_asm/case"
    case_dir.mkdir(parents=True)
    manifest = {"cases": [{"id": "TC-ASM-9999", "directory": "case/",
                           "subcases": [{"id": "TC-ASM-9999.01"}]}]}
    (case_dir / "case.json").write_text(json.dumps({
        "case_id": "TC-ASM-9998", "directory": "case/",
        "subcases": [{"id": "TC-ASM-9999.01"}],
    }), encoding="utf-8")
    original = skeleton.ROOT
    skeleton.ROOT = fixture_root
    try:
        try:
            skeleton.select(manifest, "TC-ASM-9999.01")
        except RuntimeError as exc:
            require("sidecar identity mismatch" in str(exc), "wrong sidecar failure")
        else:
            raise RuntimeError("sidecar identity mismatch was accepted")
    finally:
        skeleton.ROOT = original
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--build-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        gate_result = gate.selftest()
        b0_result = b0.selftest()
        protocol = json.loads(b0.PROTOCOL.read_text(encoding="utf-8"))
        require(protocol.get("formal_b0") == "M0b" and
                {"untracked_files", "protocol_sha256"} <= set(protocol.get("identity", [])),
                "frozen B0 identity protocol is incomplete")
        with tempfile.TemporaryDirectory(prefix="inline-asm-m0b-adversary-",
                                         dir=ROOT / ".tmp") as raw:
            work = Path(raw)
            old_failures = check_old_failures(args.tc_aot, work)
            registrations = check_registrations(args.build_dir.resolve())
            sidecar_cases = check_sidecar_identity(work)
    except (RuntimeError, OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        print(f"inline-asm M0b adversary: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({
        "result": "PASS",
        "gate_negative_cases": gate_result["negative_cases"],
        "b0_negative_cases": b0_result["negative_cases"],
        "old_failure_modes": old_failures,
        "registration_checks": registrations,
        "sidecar_negative_cases": sidecar_cases,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
