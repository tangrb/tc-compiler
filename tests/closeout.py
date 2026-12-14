#!/usr/bin/env python3
"""Run the mandatory adversarial/diff gates and repository closeout checks."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys

import toolchain

ROOT = Path(__file__).resolve().parents[1]
TMP = ROOT / ".tmp"


def commands(build_dir: Path) -> list[list[str]]:
    python = sys.executable
    items = [
        ("conformance/static/s1_cases.py", "--check"),
        ("conformance/static/s2s3_cases.py", "--check"),
        ("conformance/static/s4_cases.py", "--check"),
        ("conformance/static/s5_cases.py", "--check"),
        ("conformance/runtime/s6_cases.py", "--check"),
        ("conformance/static/s6_static_cases.py", "--check"),
        ("conformance/diff/s7_cases.py", "--check"),
        ("conformance/diff/s7_fuzz.py", "--check"),
        ("conformance/abi/s7_abi_cases.py", "--check"),
        ("conformance/tools/s7_toolchain_cases.py", "--check"),
        ("conformance/tools/s7_static_parity.py", "--check"),
        ("determinism/s7_determinism.py", "--check"),
        ("conformance/diff/s8_cases.py", "--check"),
        ("conformance/abi/s8_abi_cases.py", "--check"),
        ("conformance/abi/s8_interop_cases.py", "--check"),
        ("conformance/diff/s8_abi_fuzz.py", "--check", "--seeds", "64"),
        ("conformance/diff/s8_layout_fuzz.py", "--check", "--seeds", "64"),
        ("conformance/diff/s8_mem_fuzz.py", "--check", "--seeds", "64"),
        ("conformance/diff/s8_fp_fuzz.py", "--check", "--seeds", "64"),
        ("conformance/checked/s8_checked_cases.py", "--check"),
        ("conformance/tools/s8_static_fuzz.py", "--check"),
        ("conformance/consistency/s8_consistency_cases.py", "--check"),
        ("conformance/tools/s8_artifact_cases.py", "--check"),
        ("determinism/s8_determinism.py", "--check"),
        ("conformance/platform/s9_baremetal_cases.py", "--check"),
        ("conformance/platform/s9_arm32_cases.py", "--check"),
        ("conformance/abi/s9_arm32_interop.py", "--check"),
        ("conformance/abi/reverse_interop_cases.py", "--check"),
        ("tools/abi_mutation_audit.py", "--check"),
        ("tools/s9_capacity_report.py", "--check"),
        ("tools/s9_softfloat_audit.py", "--check"),
        ("conformance/tools/s9_static_parity.py", "--check"),
        ("conformance/platform/s9_profiles.py", "--check"),
        ("determinism/s9_determinism.py", "--check"),
        ("conformance/platform/s10_riscv32_cases.py", "--check"),
        ("conformance/platform/s10_limits_cases.py", "--check"),
        ("conformance/abi/s10_riscv32_interop.py", "--check"),
        ("conformance/abi/s10_reverse_interop.py", "--check"),
        ("conformance/abi/s10_abi_fuzz.py", "--check", "--seeds", "32"),
        ("conformance/tools/s10_static_parity.py", "--check"),
        ("conformance/tools/s8_static_fuzz.py", "--check",
         "--profile=riscv32-baremetal"),
        ("conformance/tools/s10_frontend_scale.py", "--check"),
        ("conformance/checked/s10_checked_cases.py", "--check"),
        ("conformance/platform/s10_long_branch.py", "--check"),
        ("conformance/longterm/s10_longterm.py", "--check"),
        ("determinism/s10_determinism.py", "--check"),
        ("tools/s10_release_audit.py", "--check"),
        ("golden/validate.py",),
        ("golden/run.py", str(build_dir / "src/driver/tc-vm")),
        ("traceability/coverage.py", "--check"),
        ("tools/docs_cleanup_check.py", str(build_dir)),
    ]
    return [[python, str(ROOT / "tests" / path), *arguments]
            for path, *arguments in items]


def run_gate(command: list[str], label: str, environment: dict[str, str]) -> int:
    print(f"[gate] {label}: {' '.join(command)}", flush=True)
    try:
        result = subprocess.run(command, cwd=ROOT, env=environment, check=False)
    except OSError as exc:
        print(f"closeout: cannot execute {command[0]}: {exc}", file=sys.stderr)
        return 70
    if result.returncode != 0:
        print(f"closeout: {label} failed with status {result.returncode}",
              file=sys.stderr)
        return result.returncode
    return 0


def automation_gates(build_dir: Path, base_commit: str | None = None) -> list[tuple[str, list[str]]]:
    gates = [
        ("git diff --check", ["git", "diff", "--check", "HEAD"]),
        ("adversarial CTest", ["ctest", "--test-dir", str(build_dir),
                               "--output-on-failure", "-R",
                               r"^adversarial\.", "-j", "4"]),
    ]
    if base_commit is not None:
        gates.append(("branch diff --check",
                      ["git", "diff", "--check", f"{base_commit}..HEAD"]))
    return gates


def run_acceptance_gates(build_dir: Path, base_commit: str | None,
                         report_dir: Path, shard_count: int) -> int:
    import acceptance
    arguments = [
        "--build-dir", str(build_dir),
        "--phase", "gates",
        "--shard-count", str(shard_count),
        "--all-shards",
        "--resume",
        "--report-dir", str(report_dir),
    ]
    if base_commit is not None:
        arguments.extend(["--base", base_commit])
    return acceptance.main(arguments)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", default=".tmp/build")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--phase", choices=("all", "gates", "static"),
                        default="all",
                        help="run all checks, only gates, or only static checks")
    parser.add_argument("--gates-only", action="store_true",
                        help="alias for --phase gates")
    parser.add_argument("--base",
                        help="also check the committed branch diff from this revision")
    reuse = parser.add_mutually_exclusive_group()
    reuse.add_argument("--reuse-gates", dest="reuse_gates", action="store_true",
                       default=True,
                       help="verify and reuse matching acceptance gates evidence")
    reuse.add_argument("--no-reuse-gates", dest="reuse_gates",
                       action="store_false",
                       help="always run the raw adversarial and diff gates")
    parser.add_argument("--gate-shards", type=int, default=2,
                        help="acceptance gates shard count (default: 2)")
    parser.add_argument("--acceptance-report-dir", default=".tmp/acceptance",
                        help="acceptance evidence directory for gates reuse")
    args = parser.parse_args(argv)
    if args.list and args.gates_only:
        parser.error("--list cannot be combined with --gates-only")
    if args.phase != "all" and args.gates_only:
        parser.error("--gates-only cannot be combined with --phase")
    if args.gate_shards < 1:
        parser.error("--gate-shards must be positive")
    phase = "gates" if args.gates_only else args.phase
    build_dir = (ROOT / args.build_dir).resolve()
    report_dir = (ROOT / args.acceptance_report_dir).resolve()
    base_commit = None
    if args.base:
        try:
            verified = subprocess.run(
                ["git", "rev-parse", "--verify", "--end-of-options",
                 f"{args.base}^{{commit}}"], cwd=ROOT, capture_output=True,
                text=True, check=False)
        except OSError as exc:
            print(f"closeout: cannot execute git: {exc}", file=sys.stderr)
            return 70
        if verified.returncode != 0:
            print(f"closeout: invalid base revision {args.base!r}", file=sys.stderr)
            return 2
        base_commit = verified.stdout.strip()
    selected = commands(build_dir)
    gates = automation_gates(build_dir, base_commit)
    if args.list:
        if phase == "gates":
            for _, command in gates:
                print(" ".join(command))
        else:
            for command in selected:
                print(" ".join(command))
        return 0
    environment = toolchain.toolchain_env(build_dir)
    environment["TMPDIR"] = str(TMP)
    environment["LC_ALL"] = "C"
    environment["LANG"] = "C"
    environment["TZ"] = "UTC"
    if phase in ("all", "gates"):
        if args.reuse_gates:
            status = run_acceptance_gates(build_dir, base_commit, report_dir,
                                          args.gate_shards)
            if status != 0:
                return status
            print(f"closeout: acceptance gates verified "
                  f"({args.gate_shards} shard(s))")
        else:
            for label, command in gates:
                status = run_gate(command, label, environment)
                if status != 0:
                    return status
        if phase == "gates":
            print(f"closeout: {len(gates)} automation gates passed")
            return 0
    for index, command in enumerate(selected, 1):
        print(f"[{index}/{len(selected)}] {' '.join(command)}", flush=True)
        try:
            result = subprocess.run(command, cwd=ROOT, env=environment,
                                    check=False)
        except OSError as exc:
            print(f"closeout: cannot execute {command[0]}: {exc}", file=sys.stderr)
            return 70
        if result.returncode != 0:
            print(f"closeout: command failed with status {result.returncode}",
                  file=sys.stderr)
            return result.returncode
    print(f"closeout: {len(selected)} checks passed")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except toolchain.ToolchainError as error:
        print(f"closeout: {error}", file=sys.stderr)
        raise SystemExit(70)
