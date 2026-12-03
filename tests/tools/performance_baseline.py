#!/usr/bin/env python3
"""Repeatable TC compile/size/execution baseline report.

Timing and host RSS are observations, not pass/fail thresholds.  Artifact
sizes, source identity, exit status and stdout are checked.  Use --qemu to
include native AOT execution; without it the report covers compilation and VM.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import resource
import struct
import subprocess
import sys
import tempfile
import time


def run(command: list[str], timeout: int, input_bytes: bytes = b"") -> tuple[subprocess.CompletedProcess, float]:
    started = time.perf_counter()
    result = subprocess.run(command, input=input_bytes, capture_output=True, timeout=timeout)
    return result, time.perf_counter() - started


def peak_rss_kib() -> int:
    value = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    # macOS reports bytes; Linux and the other supported POSIX hosts report KiB.
    return int(value // 1024 if sys.platform == "darwin" else value)


def source_for(iterations: int) -> bytes:
    if not 1 <= iterations <= 100000:
        raise ValueError("iterations must be in 1..100000")
    text = f"""#program
var i: int32 = copy int32, 0
var s: int32 = copy int32, 0
label loop:
var c: bool = lt int32, i, {iterations}
_ = br_if c, body
_ = br done
label body:
s = add int32, s, i
i = add int32, i, 1
_ = br loop
label done:
_ = writeln int32, s
"""
    return text.encode()


def qemu_command(executable: str, image: Path, profile: str,
                 work: Path) -> tuple[list[str], bytes]:
    machine = {"aarch64-baremetal": "virt", "arm32-baremetal": "mps2-an500",
               "riscv32-baremetal": "virt", "aarch64-linux-user": "virt"}[profile]
    cpu = {"aarch64-baremetal": "cortex-a53", "arm32-baremetal": "cortex-m7",
           "riscv32-baremetal": "rv32", "aarch64-linux-user": "cortex-a53"}[profile]
    memory = "16M" if profile == "arm32-baremetal" else "256M"
    command = [executable, "-machine", machine, "-cpu", cpu, "-m", memory,
               "-display", "none", "-monitor", "none"]
    frame = b"TCINTCIN" + struct.pack("<Q", 0)
    if profile == "aarch64-baremetal":
        command += ["-serial", "stdio", "-serial", f"file:{work / 'uart1.txt'}"]
        return command + ["-kernel", str(image)], frame
    if profile == "riscv32-baremetal":
        command += ["-bios", "none", "-serial", "stdio", "-semihosting"]
        return command + ["-kernel", str(image)], frame
    if profile == "arm32-baremetal":
        stdin_image = work / "stdin.img"
        stdin_image.write_bytes(struct.pack("<Q", 0))
        command += ["-semihosting-config", "enable=on,target=native,chardev=semio",
                    "-chardev", "stdio,id=semio", "-serial", f"file:{work / 'diag.txt'}",
                    "-device", f"loader,file={stdin_image},addr=0x20000000,force-raw=on"]
        return command + ["-kernel", str(image)], b""
    command += ["-semihosting-config", "enable=on,target=native,chardev=semio",
                "-chardev", "stdio,id=semio", "-serial", f"file:{work / 'diag.txt'}"]
    return command + ["-kernel", str(image)], b""


def measure(command: list[str], timeout: int, expected_stdout: bytes,
            input_bytes: bytes = b"", allowed_returncodes: tuple[int, ...] = (0,),
            exit_record: Path | None = None,
            record_in_stderr: bool = False) -> dict:
    result, elapsed = run(command, timeout, input_bytes)
    if result.returncode not in allowed_returncodes:
        raise RuntimeError(f"command failed ({result.returncode}): "
                           f"stdout={result.stdout!r} "
                           f"stderr={result.stderr.decode(errors='replace').strip()}")
    if exit_record is not None:
        text = (result.stderr.decode(errors="replace") if record_in_stderr
                else exit_record.read_text(encoding="utf-8", errors="replace"))
        records = [line.split() for line in text.splitlines()
                   if line.startswith("TC-EXIT ")]
        if not records or records[-1][1:3] != ["0", "none"]:
            raise RuntimeError(f"native program did not report normal TC exit: {text!r}")
    if result.stdout != expected_stdout:
        raise RuntimeError(f"unexpected stdout: {result.stdout!r}")
    return {"seconds": round(elapsed, 6), "exit": result.returncode,
            "stdout_bytes": len(result.stdout),
            "child_peak_rss_kib_high_water": peak_rss_kib()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tc-vm", required=True, type=Path)
    parser.add_argument("--tc-aot", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--profile", default="aarch64-baremetal",
                        choices=("aarch64-baremetal", "arm32-baremetal",
                                 "riscv32-baremetal", "aarch64-linux-user"))
    parser.add_argument("--iterations", type=int, nargs="+", default=[100, 1000, 10000])
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--qemu", help="QEMU executable; enables native execution")
    parser.add_argument("--fixtures", type=Path,
                        help="use the fixed 0.0.48 runtime-size fixture corpus")
    parser.add_argument("--kind", choices=("B0", "B1", "final"), default="B0",
                        help="runtime-size baseline kind (default: B0)")
    parser.add_argument("--compare-b1", type=Path,
                        help="compare a final fixture report against saved B1")
    parser.add_argument("--jobs", type=int, default=1,
                        help="parallel fixture workers for --fixtures")
    parser.add_argument("--profiles", nargs="+",
                        choices=("aarch64-baremetal", "arm32-baremetal",
                                 "riscv32-baremetal", "aarch64-linux-user"),
                        help="profiles for --fixtures (default: all four)")
    parser.add_argument("--llvm-nm", type=Path,
                        help="llvm-nm used for fixture archive dependency closure")
    parser.add_argument("--work-dir", type=Path,
                        help="parent directory for temporary fixture artifacts")
    args = parser.parse_args()
    if args.fixtures:
        from runtime_size_baseline import METRICS as runtime_size_metrics
        from runtime_size_baseline import main as runtime_size_main
        fixture_args = ["--tc-vm", str(args.tc_vm), "--tc-aot", str(args.tc_aot),
                        "--fixtures", str(args.fixtures), "--output", str(args.output),
                        "--work-dir", str(args.work_dir or args.output.parent),
                        "--repeat", str(args.repeat), "--timeout", str(args.timeout),
                         "--kind", args.kind, "--jobs", str(args.jobs)]
        if args.profiles:
            fixture_args += ["--profiles", *args.profiles]
        if args.llvm_nm:
            fixture_args += ["--llvm-nm", str(args.llvm_nm)]
        if args.compare_b1:
            fixture_args += ["--compare-b1", str(args.compare_b1)]
        if args.qemu:
            if not args.profiles or len(args.profiles) != 1:
                parser.error("--fixtures --qemu requires exactly one --profile")
            fixture_args += ["--qemu", args.qemu]
        result = runtime_size_main(fixture_args)
        runtime_size_metrics.finish()
        return result
    if args.repeat < 1 or args.timeout < 1:
        parser.error("--repeat and --timeout must be positive")
    report = {"schema": 1, "profile": args.profile,
              "rss_unit": "KiB", "rss_scope": "per-process high-water across children",
              "timing_is_threshold": False, "native_execution": args.qemu is not None,
              "cases": []}
    with tempfile.TemporaryDirectory(prefix="tc-baseline-") as temporary:
        root = Path(temporary)
        for iterations in args.iterations:
            source = source_for(iterations)
            source_path = root / f"loop-{iterations}.tc"
            assembly = root / f"loop-{iterations}.s"
            image = root / f"loop-{iterations}.elf"
            source_path.write_bytes(source)
            expected = f"{iterations * (iterations - 1) // 2}\n".encode()
            case = {"iterations": iterations, "source_bytes": len(source),
                    "source_sha256": hashlib.sha256(source).hexdigest(),
                    "expected_stdout_hex": expected.hex()}
            case["vm_static"] = measure(
                [str(args.tc_vm.resolve()), "--static-only", str(source_path)],
                args.timeout, b"")
            case["aot_asm"] = measure(
                [str(args.tc_aot.resolve()), f"--profile={args.profile}",
                 "--emit=asm", f"--output={assembly}", str(source_path)],
                args.timeout, b"")
            case["assembly_bytes"] = assembly.stat().st_size
            case["aot_elf"] = measure(
                [str(args.tc_aot.resolve()), f"--profile={args.profile}",
                 "--emit=elf", f"--output={image}", str(source_path)],
                args.timeout, b"")
            case["elf_bytes"] = image.stat().st_size
            case["vm_execute"] = [measure(
                [str(args.tc_vm.resolve()), f"--profile={args.profile}", str(source_path)],
                args.timeout, expected) for _ in range(args.repeat)]
            if args.qemu:
                command, input_bytes = qemu_command(args.qemu, image, args.profile, root)
                record = (None if args.profile == "riscv32-baremetal"
                          else root / ("uart1.txt" if args.profile == "aarch64-baremetal"
                                       else "diag.txt"))
                case["aot_execute"] = [measure(
                    command, args.timeout, expected, input_bytes, (0, 1), record,
                    args.profile == "riscv32-baremetal")
                    for _ in range(args.repeat)]
            report["cases"].append(case)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(f"baseline: {len(report['cases'])} cases -> {args.output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, ValueError, subprocess.TimeoutExpired, OSError) as error:
        print(f"baseline: {error}", file=sys.stderr)
        raise SystemExit(1)
