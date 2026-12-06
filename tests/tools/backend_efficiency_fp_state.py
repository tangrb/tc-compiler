#!/usr/bin/env python3
"""Exercise FP-state preservation across compiler-generated TC functions."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from diff import arm32_engine as engine  # noqa: E402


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


LIB_TC = """#lib
public func probe(x: float32) float32 then
var y: float32 = add float32, x, x
_ = return y
end
"""
ROOT_TC = "#program\nimport lib\n_ = writeln int32, 0\n"

HARNESS = {
    "aarch64-baremetal": r"""#include <stdint.h>
extern float tc_test_call(float);
extern int tc_rt_write_scalar(uint32_t tag, uint32_t newline, uint64_t bits);
static uint64_t read_fpcr(void) {
    uint64_t value;
    __asm__ volatile("mrs %0, fpcr" : "=r"(value));
    return value;
}
static uint64_t read_fpsr(void) {
    uint64_t value;
    __asm__ volatile("mrs %0, fpsr" : "=r"(value));
    return value;
}
static void write_fpcr(uint64_t value) {
    __asm__ volatile("msr fpcr, %0" :: "r"(value));
}
static void write_fpsr(uint64_t value) {
    __asm__ volatile("msr fpsr, %0" :: "r"(value));
}
static int check(uint32_t bits) {
    union { float f; uint32_t u; } value;
    const uint64_t fpcr = 0x00400000u;
    const uint64_t fpsr = 0x1fu;
    value.u = bits;
    write_fpcr(fpcr);
    write_fpsr(fpsr);
    (void)tc_test_call(value.f);
    return read_fpcr() == fpcr && read_fpsr() == fpsr;
}
void tc_main(void) {
    int ok = check(0x3fc00000u) && check(0x7f800000u);
    (void)tc_rt_write_scalar(3u, 1u, (uint64_t)(uint32_t)ok);
}
""",
    "arm32-baremetal": r"""#include <stdint.h>
extern float tc_test_call(float);
extern int tc_rt_write_scalar(uint32_t tag, uint32_t newline, uint64_t bits);
static uint32_t read_fpscr(void) {
    uint32_t value;
    __asm__ volatile("vmrs %0, fpscr" : "=r"(value));
    return value;
}
static void write_fpscr(uint32_t value) {
    __asm__ volatile("vmsr fpscr, %0" :: "r"(value));
}
static int check(uint32_t bits) {
    union { float f; uint32_t u; } value;
    const uint32_t fpscr = 0xa000001fu;
    value.u = bits;
    write_fpscr(fpscr);
    (void)tc_test_call(value.f);
    return read_fpscr() == fpscr;
}
void tc_main(void) {
    int ok = check(0x3fc00000u) && check(0x7f800000u);
    (void)tc_rt_write_scalar(3u, 1u, (uint64_t)(uint32_t)ok);
}
""",
    "riscv32-baremetal": r"""#include <stdint.h>
extern float tc_test_call(float);
extern int tc_rt_write_scalar(uint32_t tag, uint32_t newline, uint64_t bits);
static uint32_t read_fcsr(void) {
    uint32_t value;
    __asm__ volatile("csrr %0, fcsr" : "=r"(value));
    return value;
}
static uint32_t read_mstatus(void) {
    uint32_t value;
    __asm__ volatile("csrr %0, mstatus" : "=r"(value));
    return value;
}
static void write_fcsr(uint32_t value) {
    __asm__ volatile("csrw fcsr, %0" :: "r"(value));
}
static void write_mstatus(uint32_t value) {
    __asm__ volatile("csrw mstatus, %0" :: "r"(value));
}
static int check(uint32_t bits) {
    union { float f; uint32_t u; } value;
    const uint32_t fcsr = 0x25u;
    const uint32_t fs_initial = 0x2000u;
    uint32_t mstatus = read_mstatus();
    value.u = bits;
    write_fcsr(fcsr);
    mstatus = (mstatus & ~0x6000u) | fs_initial;
    write_mstatus(mstatus);
    (void)tc_test_call(value.f);
    {
        volatile uint32_t observed_fs = read_mstatus() & 0x6000u;
        volatile uint32_t observed_fcsr = read_fcsr();
        return observed_fcsr == fcsr && observed_fs == fs_initial;
    }
}
void tc_main(void) {
    int ok = check(0x3fc00000u) && check(0x7f800000u);
    (void)tc_rt_write_scalar(3u, 1u, (uint64_t)(uint32_t)ok);
}
""",
}


def compile_flags(profile: str) -> list[str]:
    if profile == "arm32-baremetal":
        return ["-target", "thumbv7em-none-eabihf", "-mcpu=cortex-m7",
                "-mfloat-abi=softfp", "-mfpu=fpv5-d16", "-ffreestanding",
                "-nostdlib", "-O2", "-ffp-contract=off",
                "-Wno-unused-command-line-argument"]
    if profile == "riscv32-baremetal":
        return ["-target", "riscv32-unknown-elf", "-march=rv32imafdc",
                "-mabi=ilp32", "-mcmodel=medany", "-mno-relax",
                "-msmall-data-limit=0", "-mstrict-align", "-ffreestanding",
                "-nostdlib", "-O2", "-ffp-contract=off",
                "-Wno-unused-command-line-argument"]
    return ["-target", "aarch64-none-elf", "-ffreestanding", "-nostdlib",
            "-O2", "-ffp-contract=off", "-mstrict-align",
            "-Wno-unused-command-line-argument"]


def linker_script(profile: str) -> Path:
    target = {"aarch64-baremetal": "aarch64", "arm32-baremetal": "arm32",
              "riscv32-baremetal": "riscv32"}[profile]
    return ROOT / "src" / "backend" / target / "link.ld"


def runtime_archive(profile: str) -> Path:
    if profile == "arm32-baremetal":
        return engine.runtime_archive(32)
    if profile == "riscv32-baremetal":
        return engine.runtime_archive_riscv32()
    return engine.runtime_archive(64, baremetal=True)


def linker_emulation(profile: str) -> str:
    return {"aarch64-baremetal": "aarch64elf", "arm32-baremetal": "armelf",
            "riscv32-baremetal": "elf32lriscv"}[profile]


def run_elf(profile: str, elf: Path, work: Path):
    if profile == "arm32-baremetal":
        return engine.run_arm32_elf(elf, b"", work)
    if profile == "riscv32-baremetal":
        return engine.run_riscv32_elf(elf, b"", work)
    return engine.run_aarch64_baremetal_elf(elf, b"", work)


def append_thunk(text: str, profile: str) -> str:
    if profile == "arm32-baremetal":
        return text + """
  .text
  .p2align 2
  .thumb_func
  .globl tc_test_call
  .type tc_test_call, %function
tc_test_call:
  b tc_function_0
  .size tc_test_call, .-tc_test_call
"""
    if profile == "aarch64-baremetal":
        return text + """
  .text
  .p2align 2
  .globl tc_test_call
  .type tc_test_call, %function
tc_test_call:
  b tc_function_0
  .size tc_test_call, .-tc_test_call
"""
    return text + """
  .text
  .p2align 2
  .globl tc_test_call
  .type tc_test_call, @function
tc_test_call:
  j tc_function_0
  .size tc_test_call, .-tc_test_call
"""


def check_profile(args: argparse.Namespace, profile: str) -> dict:
    work = args.work_dir / profile
    work.mkdir(parents=True, exist_ok=True)
    (work / "lib.tc").write_text(LIB_TC, encoding="utf-8")
    (work / "root.tc").write_text(ROOT_TC, encoding="utf-8")
    assembly = work / "gen.s"
    run([str(args.tc_aot.resolve()), "--emit=asm", f"--output={assembly}",
         f"--profile={profile}", f"--include={work}", str(work / "root.tc")])
    text = assembly.read_text(encoding="utf-8")
    require("tc_function_0:" in text, f"{profile}: generated function missing")
    assembly.write_text(append_thunk(text.replace("tc_main", "tc_program_main"),
                                     profile), encoding="utf-8")
    harness = work / "harness.c"
    harness.write_text(HARNESS[profile], encoding="utf-8")
    objects = []
    for source, name in ((assembly, "gen.o"), (harness, "harness.o")):
        obj = work / name
        run([args.clang, *compile_flags(profile), "-c", str(source), "-o", str(obj)])
        objects.append(obj)
    elf = work / "out.elf"
    linker_flags = ["--no-relax"] if profile == "riscv32-baremetal" else []
    run([args.lld, "-m", linker_emulation(profile), *linker_flags,
         "-T", str(linker_script(profile)), "--icf=none",
         *[str(obj) for obj in objects], str(runtime_archive(profile)),
         "-o", str(elf)])
    result = run_elf(profile, elf, work)
    require(result.stdout == b"1\n",
            f"{profile}: FP state was not preserved: stdout={result.stdout!r}, "
            f"exit={result.exit}, diagnostic={result.diagnostic!r}")
    require(result.exit == 0 and result.trap is None,
            f"{profile}: unexpected exit {result.exit}/{result.trap}")
    return {
        "profile": profile,
        "result": "PASS",
        "stdout": result.stdout.decode("utf-8", "replace"),
        "artifacts": {name: sha256(work / name) for name in
                      ("gen.s", "gen.o", "harness.o", "out.elf")},
    }


def check(args: argparse.Namespace) -> dict:
    os.environ["TC_AOT"] = str(args.tc_aot.resolve())
    os.environ["TC_AOT_LINKER"] = str(args.lld)
    os.environ["TC_AOT_QEMU_SYSTEM"] = str(args.qemu_aarch64)
    os.environ["TC_AOT_QEMU_SYSTEM_ARM"] = str(args.qemu_arm)
    os.environ["TC_AOT_QEMU_SYSTEM_RISCV32"] = str(args.qemu_riscv)
    args.work_dir.mkdir(parents=True, exist_ok=True)
    generated = [check_profile(args, profile) for profile in HARNESS]
    return {
        "schema": 1,
        "case_id": "TC-BE-0024.02",
        "result": "PASS",
        "generated": generated,
        "tools": {"clang": first_line(args.clang), "ld.lld": first_line(args.lld),
                  "qemu-system-aarch64": first_line(args.qemu_aarch64),
                  "qemu-system-arm": first_line(args.qemu_arm),
                  "qemu-system-riscv32": first_line(args.qemu_riscv)},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--clang", required=True)
    parser.add_argument("--lld", required=True)
    parser.add_argument("--qemu-aarch64", required=True)
    parser.add_argument("--qemu-arm", required=True)
    parser.add_argument("--qemu-riscv", required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args(argv)
    try:
        report = check(args)
    except (ProbeError, OSError, KeyError) as exc:
        print(f"backend-efficiency generated FP probe: {exc}", file=sys.stderr)
        return 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
