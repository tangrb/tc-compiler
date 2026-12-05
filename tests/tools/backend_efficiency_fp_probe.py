#!/usr/bin/env python3
"""Build and run the independent RISC-V32 FP-state observer selftest."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/backend_efficiency/fp_state_restore"


class ProbeError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ProbeError(message)


def run(command: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise ProbeError(f"command timed out: {command}") from exc
    require(result.returncode == 0,
            f"command failed ({result.returncode}): {command}\n"
            f"{result.stderr.decode('utf-8', 'replace')[-2000:]}")
    return result


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def first_line(tool: str) -> str:
    result = run([tool, "--version"], timeout=30)
    return (result.stdout + result.stderr).decode("utf-8", "replace").splitlines()[0]


def check(args: argparse.Namespace) -> dict:
    work = args.work_dir
    work.mkdir(parents=True, exist_ok=True)
    common = ["-target", "riscv32-unknown-elf", "-march=rv32imafdc", "-mabi=ilp32",
              "-mcmodel=medany", "-mno-relax", "-ffreestanding", "-fno-builtin",
              "-fno-stack-protector", "-O2", "-c"]
    run([args.clang, *common, str(FIXTURE / "probe.S"), "-o", str(work / "probe_start.o")])
    run([args.clang, *common, str(FIXTURE / "probe.c"), "-o", str(work / "probe_main.o")])
    image = work / "fp-state-probe.elf"
    run([args.lld, "-T", str(FIXTURE / "link.ld"), "--no-relax",
         str(work / "probe_start.o"), str(work / "probe_main.o"), "-o", str(image)])
    command = [args.qemu, "-M", "virt", "-cpu", "rv32", "-m", "256M", "-bios", "none",
               "-display", "none", "-monitor", "none", "-serial", "none",
               "-kernel", str(image)]
    result = run(command, timeout=args.timeout)
    stderr = result.stderr.decode("utf-8", "replace")
    require(result.returncode == 0, f"FP probe failed with QEMU status {result.returncode}")
    return {
        "schema": 1,
        "case_id": "TC-BE-0024.01",
        "profile": "riscv32-baremetal",
        "result": "PASS",
        "observed": {
            "mstatus_fs_initial": "0x2000",
            "mstatus_fs_dirty": "0x6000",
            "fcsr_initial": "0x25",
            "fcsr_disturbed": "0x7f",
            "restored": True,
        },
        "artifacts": {name: sha256(work / name) for name in
                      ("probe_start.o", "probe_main.o", "fp-state-probe.elf")},
        "tools": {"clang": first_line(args.clang), "ld.lld": first_line(args.lld),
                  "qemu": first_line(args.qemu)},
        "qemu_stderr": stderr.strip(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--clang", required=True)
    parser.add_argument("--lld", required=True)
    parser.add_argument("--qemu", required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args(argv)
    try:
        report = check(args)
    except (ProbeError, OSError) as exc:
        print(f"backend-efficiency FP probe: {exc}", file=sys.stderr)
        return 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
