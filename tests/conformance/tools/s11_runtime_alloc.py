#!/usr/bin/env python3
"""S11 real-runtime allocator gate: four-profile maximum-token mixed reads."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests" / "tools"))

from runtime_size_baseline import (  # noqa: E402
    PROFILES, check_process, qemu_command,
)

CASE_ID = "TC-RUNTIME-ALLOC-S11-0001"
SOURCE = """#program
var a: float64 = read float64
var ok: bool = eq float64, a, 42.0
_ = br_if ok, read_int
_ = trap
label read_int:
var b: int32 = read int32
var c: float64 = read float64
var ok_float: bool = eq float64, c, 1.5
_ = br_if ok_float, check_int
_ = trap
label check_int:
var ok_int: bool = eq int32, b, 41
_ = br_if ok_int, done
_ = trap
label done:
_ = writeln int32, 42
"""
STDIN = b"42." + b"0" * 16381 + b"\n41\n1.5\n"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _signal_group(process_id: int, sig: int) -> bool:
    try:
        os.killpg(process_id, sig)
    except ProcessLookupError:
        return False
    return True


def _cleanup_process_group(process: subprocess.Popen) -> None:
    if os.name == "posix":
        _signal_group(process.pid, signal.SIGTERM)
    else:
        process.terminate()
    try:
        process.wait(timeout=2.0)
    except subprocess.TimeoutExpired:
        pass
    if os.name == "posix":
        if _signal_group(process.pid, 0):
            _signal_group(process.pid, signal.SIGKILL)
    else:
        process.kill()
    try:
        process.wait(timeout=2.0)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("timed-out process group did not exit") from exc


def run(command: list[str], timeout: int, stdin: bytes = b"") -> subprocess.CompletedProcess:
    process = subprocess.Popen(command, stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               start_new_session=(os.name == "posix"))
    try:
        stdout, stderr = process.communicate(input=stdin, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        _cleanup_process_group(process)
        raise RuntimeError(f"command timed out after {timeout}s: {' '.join(command)}") from exc
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def check_profile(profile: str, tc_aot: Path, qemu: Path,
                  work: Path, timeout: int) -> dict:
    directory = work / profile
    directory.mkdir(parents=True)
    source = directory / "root.tc"
    source.write_text(SOURCE, encoding="ascii")
    if len(STDIN.split(b"\n", 1)[0]) != 16384:
        raise RuntimeError("maximum float token must contain exactly 16384 bytes")
    elf = directory / "root.elf"
    built = run([str(tc_aot), f"--profile={profile}", "--emit=elf",
                 f"--output={elf}", str(source)], timeout)
    if built.returncode != 0 or not elf.is_file():
        raise RuntimeError(f"{profile}: build failed: "
                           f"{built.stderr.decode(errors='replace')[-2000:]}")
    command, native_stdin, diagnostic = qemu_command(
        str(qemu), elf, profile, directory, STDIN)
    native = run(command, timeout, native_stdin)
    stderr = native.stderr
    if diagnostic is not None and diagnostic.is_file():
        stderr += diagnostic.read_bytes()
    native.stderr = stderr
    case = {"id": CASE_ID, "stdout": b"42\n", "trap": "none",
            "exit_status": 0}
    check_process(native, case, native=True, native_profile=profile)
    return {"profile": profile, "source_sha256": digest(SOURCE.encode("ascii")),
            "stdin_sha256": digest(STDIN), "elf_sha256": digest(elf.read_bytes()),
            "stdout_sha256": digest(native.stdout), "exit": native.returncode,
            "trap": "none"}


def _process_exists(process_id: int) -> bool:
    stat_path = Path("/proc") / str(process_id) / "stat"
    try:
        stat_text = stat_path.read_text(encoding="ascii")
    except FileNotFoundError:
        return False
    except OSError:
        pass
    else:
        fields = stat_text.rsplit(")", 1)[-1].split()
        if fields and fields[0] == "Z":
            return False
    try:
        os.kill(process_id, 0)
    except ProcessLookupError:
        return False
    return True


def selftest() -> int:
    checks = 0
    case = {"id": CASE_ID, "stdout": b"42\n", "trap": "none",
            "exit_status": 0}
    mismatched = subprocess.CompletedProcess(
        ["qemu"], 1, b"42\n", b"TC-EXIT 0 none\n")
    for profile in ("aarch64-linux-user", "aarch64-baremetal",
                    "arm32-baremetal"):
        checks += 1
        check_process(mismatched, case, native=True, native_profile=profile)
    checks += 1
    try:
        check_process(mismatched, case, native=True,
                      native_profile="riscv32-baremetal")
    except RuntimeError:
        pass
    else:
        raise AssertionError("riscv32-baremetal: mismatched native exit was accepted")
    checks += 1
    try:
        check_process(mismatched, case, native=True)
    except RuntimeError:
        pass
    else:
        raise AssertionError("native checking accepted a missing profile")

    descendant = None
    try:
        temporary_root = ROOT / ".tmp"
        temporary_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="tc-s11-timeout-",
                                         dir=temporary_root) as temporary:
            pid_file = Path(temporary) / "descendant.pid"
            code = ("import os, subprocess, sys, time; "
                    "p = subprocess.Popen(['/bin/sleep', '30']); "
                    "open(sys.argv[1], 'w').write(str(p.pid)); "
                    "time.sleep(30)")
            checks += 1
            try:
                run([sys.executable, "-c", code, str(pid_file)], 1)
            except RuntimeError as error:
                if "timed out" not in str(error):
                    raise
            else:
                raise AssertionError("timeout probe did not time out")
            descendant = int(pid_file.read_text(encoding="ascii"))
            for _ in range(40):
                if not _process_exists(descendant):
                    descendant = None
                    break
                time.sleep(0.05)
            if descendant is not None:
                raise AssertionError("timed-out descendant survived cleanup")
    finally:
        if descendant is not None:
            try:
                os.kill(descendant, signal.SIGKILL)
            except ProcessLookupError:
                pass
    return checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--tc-aot", type=Path)
    parser.add_argument("--qemu-aarch64", type=Path)
    parser.add_argument("--qemu-arm", type=Path)
    parser.add_argument("--qemu-riscv", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--work-dir", type=Path)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args(argv)
    if args.selftest:
        checks = selftest()
        print(f"S11 runtime allocator selftest: {checks} checks passed")
        return 0
    checks = selftest()
    print(f"S11 runtime allocator selftest: {checks} checks passed")
    required = ("tc_aot", "qemu_aarch64", "qemu_arm", "qemu_riscv",
                "output", "work_dir")
    if any(getattr(args, name) is None for name in required):
        parser.error("--selftest or all runtime inputs are required")
    if args.jobs < 1 or args.timeout < 1:
        parser.error("--jobs and --timeout must be positive")
    args.work_dir.mkdir(parents=True, exist_ok=True)
    qemus = {"aarch64-linux-user": args.qemu_aarch64,
             "aarch64-baremetal": args.qemu_aarch64,
             "arm32-baremetal": args.qemu_arm,
             "riscv32-baremetal": args.qemu_riscv}
    with tempfile.TemporaryDirectory(prefix="tc-s11-runtime-alloc-",
                                     dir=args.work_dir) as temporary:
        work = Path(temporary)

        def inspect(profile: str) -> dict:
            try:
                return check_profile(profile, args.tc_aot, qemus[profile], work,
                                     args.timeout)
            except (RuntimeError, OSError, ValueError,
                    subprocess.TimeoutExpired) as error:
                raise RuntimeError(f"{profile}: {error}") from error

        if args.jobs == 1:
            records = [inspect(profile) for profile in PROFILES]
        else:
            with ThreadPoolExecutor(max_workers=min(args.jobs, len(PROFILES))) as pool:
                records = list(pool.map(inspect, PROFILES))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"schema": 1, "kind": "S11-runtime-allocator",
                                       "checks": records}, indent=2,
                                      sort_keys=True) + "\n", encoding="utf-8")
    print(f"{CASE_ID}: four-profile 16 KiB token and mixed reads passed")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"S11 runtime allocator: {error}", file=sys.stderr)
        raise SystemExit(1)
