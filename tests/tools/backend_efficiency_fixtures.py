#!/usr/bin/env python3
"""Validate 0.0.49 M0b fixture metadata, static acceptance and VM expectations."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/tools"))
import backend_efficiency_manifest as manifest_module  # noqa: E402

ASSERTIONS = {
    "manifest", "sidecar", "traceability",
    "field_min_width", "field_compact", "field_unaligned_native",
    "field_unaligned_bytes", "copy_inline_1_16", "memmove_helper",
    "frame_registry_omitted", "frame_registry_required", "machine_leaf",
    "saved_mask", "static_base", "outgoing_budget",
    "fp_hardware_f32", "fp_hardware_f64", "fp_strict_trap", "fp_state_restore",
    "report_contract", "perf_dynamic_insns", "perf_elf_metrics",
    "checked_shadow", "write_protected", "call_indirect_null_depth",
}

VM_PROFILE_FOR = {
    "aarch64-linux-user": "aarch64-linux-user",
    "aarch64-baremetal": "aarch64-linux-user",
    "arm32-baremetal": "w32",
    "riscv32-baremetal": "w32",
}
ITERATION_PROFILE_FOR_VM = {"aarch64-linux-user": "aarch64-linux-user",
                            "w32": "arm32-baremetal"}


def run(command: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"command timed out: {command}") from exc


def instantiate(source: Path, iterations: int, work: Path) -> Path:
    text = source.read_text(encoding="utf-8")
    target = work / "root.tc"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text.replace("{{ITERATIONS}}", str(iterations)), encoding="utf-8")
    return target


def validate_assertions(manifest: dict) -> int:
    count = 0
    for case in manifest["cases"]:
        for subcase in case["subcases"]:
            unknown = set(subcase["assertions"]) - ASSERTIONS
            if unknown:
                raise ValueError(f"{subcase['id']}: unknown structural assertions {sorted(unknown)}")
            if not subcase["assertions"]:
                raise ValueError(f"{subcase['id']}: structural assertions are empty")
            count += len(subcase["assertions"])
    return count


def check(args: argparse.Namespace) -> dict:
    manifest_path = args.fixtures / "manifest.json"
    summary = manifest_module.validate(manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    failures: list[str] = []
    checks = 0
    structure_assertions = 0

    def expect(condition: bool, message: str) -> None:
        nonlocal checks
        checks += 1
        if not condition:
            failures.append(message)

    try:
        structure_assertions = validate_assertions(manifest)
    except ValueError as exc:
        failures.append(str(exc))
        structure_assertions = 0

    for case in manifest["cases"]:
        case_dir = args.fixtures / case["directory"]
        for subcase in case["subcases"]:
            label = f"{case['id']}/{subcase['id']}"
            if subcase["source_kind"] != "tc":
                continue

            vm_profiles = sorted({VM_PROFILE_FOR[profile] for profile in subcase["profiles"]})
            for vm_profile in vm_profiles:
                source = case_dir / subcase["source"]
                include = case_dir
                if "{{ITERATIONS}}" in source.read_text(encoding="utf-8"):
                    aot_profile = ITERATION_PROFILE_FOR_VM[vm_profile]
                    iterations = subcase["iterations"][aot_profile]
                    work = args.work_dir / case["id"] / subcase["id"] / vm_profile
                    source = instantiate(source, iterations, work)
                    include = case_dir
                else:
                    iterations = None

                static = run([str(args.tc_vm), f"--profile={vm_profile}", "--static-only",
                              f"--include={include}", str(source)])
                expect(static.returncode == 0,
                       f"{label}: VM static failed on {vm_profile}: "
                       f"{static.stderr.decode('utf-8', 'replace')[:300]}")

                for aot_profile in subcase["profiles"]:
                    static_aot = run([str(args.tc_aot), f"--profile={aot_profile}",
                                      "--static-only", f"--include={include}", str(source)])
                    expect(static_aot.returncode == 0,
                           f"{label}: AOT static failed on {aot_profile}: "
                           f"{static_aot.stderr.decode('utf-8', 'replace')[:300]}")

                command = [str(args.tc_vm), f"--profile={vm_profile}"]
                if subcase["checked"]:
                    command.append("--checked")
                command += [f"--include={include}", str(source)]
                result = run(command)
                expected_stdout = subcase["stdout"]
                if isinstance(expected_stdout, dict):
                    expected_stdout = expected_stdout[ITERATION_PROFILE_FOR_VM[vm_profile]]
                expect(result.returncode == subcase["exit_code"],
                       f"{label}: VM exit {result.returncode} != {subcase['exit_code']} "
                       f"on {vm_profile}")
                expect(result.stdout.decode("utf-8", "replace") == expected_stdout,
                       f"{label}: VM stdout mismatch on {vm_profile}")
                stderr = result.stderr.decode("utf-8", "replace")
                if subcase["trap"] is None:
                    expect("error[RT]" not in stderr,
                           f"{label}: unexpected VM trap on {vm_profile}: {stderr[:300]}")
                else:
                    expect(subcase["trap"] in stderr,
                           f"{label}: missing VM trap {subcase['trap']} on {vm_profile}")

    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        return {"cases": summary["cases"], "subcases": summary["subcases"],
                "checks": checks, "failures": len(failures)}
    return {**summary, "checks": checks, "structure_assertions": structure_assertions,
            "failures": 0}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--tc-vm", type=Path, required=True)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = check(args)
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        print(f"backend-efficiency fixtures: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 1 if result["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
