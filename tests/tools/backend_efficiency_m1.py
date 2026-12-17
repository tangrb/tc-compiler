#!/usr/bin/env python3
"""M1 assembly-shape and four-profile AOT execution checks."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/tools"))
import backend_efficiency_perf as perf  # noqa: E402

FIXTURES = ROOT / "tests/fixtures/backend_efficiency"
CHECKS = 0
FAILS: list[str] = []


def check(condition: bool, message: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        FAILS.append(message)


def run(command: list[str], cwd: Path, timeout: int = 180,
        input_bytes: bytes = b"") -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, cwd=cwd, input=input_bytes,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"command timed out: {command}") from exc


def build(tc_aot: Path, profile: str, source: Path, kind: str, work: Path,
          checked: bool = False) -> Path:
    work.mkdir(parents=True, exist_ok=True)
    output = work / f"program.{kind}"
    command = [str(tc_aot.resolve()), f"--profile={profile}", f"--emit={kind}",
               f"--output={output.name}", f"--include={source.parent.resolve()}"]
    if checked:
        command.append("--checked")
    command.append(str(source.resolve()))
    result = run(command, work)
    check(result.returncode == 0,
          f"{profile}/{source.parent.name}/{kind} build failed: "
          f"{result.stderr.decode('utf-8', 'replace')[:300]}")
    return output


def expected(case_id: str, subcase_index: int = 0) -> tuple[str, str | None, int]:
    manifest = json.loads((FIXTURES / "manifest.json").read_text())
    case = next(item for item in manifest["cases"] if item["id"] == case_id)
    sub = case["subcases"][subcase_index]
    return sub["stdout"], sub["trap"], sub["exit_code"]


def execute(tc_aot: Path, qemu: str, profile: str, source: Path, work: Path,
            case_id: str, checked: bool = False, subcase_index: int = 0) -> None:
    image = build(tc_aot, profile, source, "elf", work, checked)
    command, input_bytes, record = perf.qemu_command(qemu, image, profile, work)
    result = run(command, work, input_bytes=input_bytes)
    stdout, trap, exit_code = expected(case_id, subcase_index)
    check(result.stdout.decode("utf-8", "replace") == stdout,
          f"{profile}/{case_id} stdout {result.stdout!r} != {stdout!r}")
    if record is not None:
        text = record.read_text(encoding="utf-8", errors="replace")
    else:
        text = result.stderr.decode("utf-8", "replace")
    match = re.search(r"TC-EXIT (\d+) (\S+)", text)
    check(match is not None, f"{profile}/{case_id} missing exit record: {text[:300]}")
    if match is not None:
        check(int(match.group(1)) == exit_code,
              f"{profile}/{case_id} exit {match.group(1)} != {exit_code}")
        actual_trap = None if match.group(2) == "none" else match.group(2)
        check(actual_trap == trap,
              f"{profile}/{case_id} trap {actual_trap} != {trap}")


def check_asm(profile: str, fields: str, copy: str, memmove: str) -> None:
    if profile.startswith("aarch64"):
        check("ldrh w9" in fields, f"{profile}: missing native int16 field load")
        check("ldr x9" in fields, f"{profile}: missing native int64 field load")
        check("ldr x9, [x17" in copy and "str x9, [x16" in copy,
              f"{profile}: small copy is not inline")
    elif profile == "arm32-baremetal":
        check("ldrh r" in fields, f"{profile}: missing native int16 field load")
        check("ldr r2, [r1], #4" in copy and "str r2, [r0], #4" in copy,
              f"{profile}: small copy is not inline")
    else:
        check("lhu " in fields or "lw " in fields,
              f"{profile}: missing aligned native field load")
        check("lw t0, 0(a1)" in copy and "sw t0, 0(a0)" in copy,
              f"{profile}: small copy is not inline")
    check("memcpy" not in copy, f"{profile}: small copy still calls memcpy")
    check("tc_rt_memmove" in memmove, f"{profile}: memmove no longer uses helper")


ADD_IDENTITY_SOURCE = """#program
var a: int8 = copy int8, -7
var b: int16 = copy int16, -300
var c: int32 = copy int32, -70000
var d: int64 = copy int64, -5000000000
var e: uint32 = copy uint32, 7
var a0: int8 = add int8, a, 0
var b0: int16 = add int16, 0, b
var c0: int32 = add int32, c, 0
var d0: int64 = add int64, 0, d
var e0: uint32 = add uint32, e, 0
var non_identity: int32 = add int32, c, 1
_ = writeln int8, a0
_ = writeln int16, b0
_ = writeln int32, c0
_ = writeln int64, d0
_ = writeln uint32, e0
_ = writeln int32, non_identity
"""


def check_arm32_add_identity(tc_aot: Path, qemu: str, root: Path) -> None:
    source_root = root / "add-identity"
    source_root.mkdir(parents=True, exist_ok=True)
    source = source_root / "root.tc"
    source.write_text(ADD_IDENTITY_SOURCE, encoding="ascii")
    assembly = build(tc_aot, "arm32-baremetal", source, "asm", source_root).read_text()
    check(assembly.count("bl tc_arm32_int_binop") == 1,
          "arm32: add-zero identities did not collapse to one non-identity helper call")
    expected = b"-7\n-300\n-70000\n-5000000000\n7\n-69999\n"
    for checked in (False, True):
        work = source_root / ("checked" if checked else "release")
        image = build(tc_aot, "arm32-baremetal", source, "elf", work, checked)
        command, input_bytes, record = perf.qemu_command(qemu, image, "arm32-baremetal", work)
        result = run(command, work, input_bytes=input_bytes)
        check(result.stdout == expected,
              f"arm32: add identity {'checked' if checked else 'release'} stdout "
              f"{result.stdout!r} != {expected!r}")
        text = record.read_text(encoding="utf-8", errors="replace") if record is not None \
            else result.stderr.decode("utf-8", "replace")
        check("TC-EXIT 0 none" in text,
              f"arm32: add identity missing normal exit: {text[:300]}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--qemu-aarch64", required=True)
    parser.add_argument("--qemu-arm", required=True)
    parser.add_argument("--qemu-riscv", required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args()
    qemu_for = {"aarch64-linux-user": args.qemu_aarch64,
                "aarch64-baremetal": args.qemu_aarch64,
                "arm32-baremetal": args.qemu_arm,
                "riscv32-baremetal": args.qemu_riscv}
    try:
        for profile in perf.PROFILES:
            root = args.work_dir / profile
            root.mkdir(parents=True, exist_ok=True)
            fields = build(args.tc_aot, profile,
                           FIXTURES / "struct_fields/root.tc", "asm", root).read_text()
            copy = build(args.tc_aot, profile,
                         FIXTURES / "copy_small/root.tc", "asm", root).read_text()
            memmove = build(args.tc_aot, profile,
                            FIXTURES / "memmove_fallback/root.tc", "asm", root).read_text()
            check_asm(profile, fields, copy, memmove)
            if profile == "arm32-baremetal":
                check_arm32_add_identity(args.tc_aot, qemu_for[profile], root)
            executions = (
                ("TC-BE-0001", "struct_fields", False, 0),
                ("TC-BE-0002", "struct_unaligned", False, 0),
                ("TC-BE-0003", "copy_small", False, 0),
                ("TC-BE-0003", "copy_small", True, 1),
                ("TC-BE-0004", "memmove_fallback", False, 0),
                ("TC-BE-0019", "param_write_protected", False, 0),
                ("TC-BE-0020", "checked_direct_access", True, 0),
                ("TC-BE-0021", "unaligned_checked_commit", True, 0),
            )
            for case_id, directory, checked, subcase_index in executions:
                suffix = "checked" if checked else "release"
                execute(args.tc_aot, qemu_for[profile], profile,
                        FIXTURES / directory / "root.tc",
                        root / f"run-{directory}-{suffix}", case_id,
                        checked, subcase_index)
    except (RuntimeError, OSError, KeyError) as exc:
        FAILS.append(str(exc))
    if FAILS:
        for failure in FAILS:
            print(f"FAIL: {failure}")
        return 1
    print(f"backend M1: {CHECKS} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
