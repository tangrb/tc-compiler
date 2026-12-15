#!/usr/bin/env python3
"""Exercise FP-state preservation across compiler-generated TC functions."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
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


def timeout_selftest() -> None:
    try:
        run([sys.executable, "-c", "import time; time.sleep(2)"], timeout=0.05)
    except ProbeError as exc:
        require("timed out" in str(exc), "timeout error was not reported")
    else:
        raise ProbeError("timeout selftest failed")
    descendant = (
        "import subprocess, sys, time; "
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
        "time.sleep(30)"
    )
    try:
        engine.run_process([sys.executable, "-c", descendant], timeout=0.05)
    except subprocess.TimeoutExpired:
        pass
    else:
        raise ProbeError("process-group timeout selftest failed")


LIB_TC = """#lib
public func probe_f32(x: float32) float32 then
var y: float32 = add.ieee float32, x, x
_ = return y
end
public func probe_f64(x: float64) float64 then
var y: float64 = add.ieee float64, x, x
_ = return y
end
public func probe_f32_strict(x: float32) float32 then
var y: float32 = add float32, x, x
_ = return y
end
public func probe_f64_strict(x: float64) float64 then
var y: float64 = add float64, x, x
_ = return y
end
"""
ROOT_TC = "#program\nimport lib\n_ = writeln int32, 0\n"

STATE_HELPERS = {
    "aarch64-baremetal": r"""static uint64_t read_fpcr(void) {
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
static void set_state(void) {
    write_fpcr(0x00400000u);
    write_fpsr(0x1fu);
}
static int state_ok(void) {
    return read_fpcr() == 0x00400000u && read_fpsr() == 0x1fu;
}
""",
    "arm32-baremetal": r"""static uint32_t read_fpscr(void) {
    uint32_t value;
    __asm__ volatile("vmrs %0, fpscr" : "=r"(value));
    return value;
}
static void write_fpscr(uint32_t value) {
    __asm__ volatile("vmsr fpscr, %0" :: "r"(value));
}
static void set_state(void) {
    write_fpscr(0xa000001fu);
}
static int state_ok(void) {
    return read_fpscr() == 0xa000001fu;
}
""",
    "riscv32-baremetal": r"""static uint32_t read_fcsr(void) {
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
static void set_state(void) {
    uint32_t mstatus = read_mstatus();
    write_fcsr(0x25u);
    write_mstatus((mstatus & ~0x6000u) | 0x2000u);
}
static int state_ok(void) {
    volatile uint32_t fs = read_mstatus() & 0x6000u;
    volatile uint32_t fcsr = read_fcsr();
    return fs == 0x2000u && fcsr == 0x25u;
}
""",
}

RISCV32_STATE_MAIN = r"""extern uint32_t tc_test_call_f32(uint32_t);
extern uint64_t tc_test_call_f64(uint64_t);
extern int tc_rt_write_scalar(uint32_t tag, uint32_t newline, uint64_t bits);
static int check_f32(uint32_t input_bits, uint32_t expected_bits) {
    set_state();
    uint32_t observed = tc_test_call_f32(input_bits);
    return observed == expected_bits && state_ok();
}
static int check_f64(uint64_t input_bits, uint64_t expected_bits) {
    set_state();
    uint64_t observed = tc_test_call_f64(input_bits);
    return observed == expected_bits && state_ok();
}
void tc_main(void) {
    int a = check_f32(0x3fc00000u, 0x40400000u);
    int b = check_f32(0x7fc00000u, 0x7fc00000u);
    int c = check_f32(0x7f800000u, 0x7f800000u);
    int d = check_f64(0x3ff8000000000000ULL, 0x4008000000000000ULL);
    int e = check_f64(0x7ff8000000000000ULL, 0x7ff8000000000000ULL);
    int f = check_f64(0x7ff0000000000000ULL, 0x7ff0000000000000ULL);
    (void)tc_rt_write_scalar(3u, 1u, (uint64_t)(uint32_t)a);
    (void)tc_rt_write_scalar(3u, 1u, (uint64_t)(uint32_t)b);
    (void)tc_rt_write_scalar(3u, 1u, (uint64_t)(uint32_t)c);
    (void)tc_rt_write_scalar(3u, 1u, (uint64_t)(uint32_t)d);
    (void)tc_rt_write_scalar(3u, 1u, (uint64_t)(uint32_t)e);
    (void)tc_rt_write_scalar(3u, 1u, (uint64_t)(uint32_t)f);
}
"""

STATE_MAIN = r"""extern float tc_test_call_f32(float);
extern double tc_test_call_f64(double);
extern int tc_rt_write_scalar(uint32_t tag, uint32_t newline, uint64_t bits);
static int check_f32(uint32_t input_bits, uint32_t expected_bits) {
    volatile union { float f; uint32_t u; } in, out;
    in.u = input_bits;
    set_state();
    out.f = tc_test_call_f32(in.f);
    volatile uint32_t observed = out.u;
    return observed == expected_bits && state_ok();
}
static int check_f64(uint64_t input_bits, uint64_t expected_bits) {
    volatile union { double d; uint64_t u; } in, out;
    in.u = input_bits;
    set_state();
    out.d = tc_test_call_f64(in.d);
    volatile uint64_t observed = out.u;
    return observed == expected_bits && state_ok();
}
void tc_main(void) {
    int a = check_f32(0x3fc00000u, 0x40400000u);
    int b = check_f32(0x7fc00000u, 0x7fc00000u);
    int c = check_f32(0x7f800000u, 0x7f800000u);
    int d = check_f64(0x3ff8000000000000ULL, 0x4008000000000000ULL);
    int e = check_f64(0x7ff8000000000000ULL, 0x7ff8000000000000ULL);
    int f = check_f64(0x7ff0000000000000ULL, 0x7ff0000000000000ULL);
    (void)tc_rt_write_scalar(3u, 1u, (uint64_t)(uint32_t)a);
    (void)tc_rt_write_scalar(3u, 1u, (uint64_t)(uint32_t)b);
    (void)tc_rt_write_scalar(3u, 1u, (uint64_t)(uint32_t)c);
    (void)tc_rt_write_scalar(3u, 1u, (uint64_t)(uint32_t)d);
    (void)tc_rt_write_scalar(3u, 1u, (uint64_t)(uint32_t)e);
    (void)tc_rt_write_scalar(3u, 1u, (uint64_t)(uint32_t)f);
}
"""

STRICT_F32_MAIN = r"""extern float tc_test_call_f32_strict(float);
void tc_main(void) {
    union { float f; uint32_t u; } value;
    value.u = 0x7fc00000u;
    set_state();
    (void)tc_test_call_f32_strict(value.f);
}
"""

STRICT_F64_MAIN = r"""extern double tc_test_call_f64_strict(double);
void tc_main(void) {
    union { double d; uint64_t u; } value;
    value.u = 0x7ff8000000000000ULL;
    set_state();
    (void)tc_test_call_f64_strict(value.d);
}
"""

HELPERS = {
    "aarch64-baremetal": ("tc_rt_float32_binop", "tc_rt_float64_binop"),
    "arm32-baremetal": ("tc_arm32_float32_binop", "tc_arm32_float64_binop"),
    "riscv32-baremetal": ("tc_riscv32_float32_binop", "tc_riscv32_float64_binop"),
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


def run_elf(profile: str, elf: Path, work: Path, timeout: int,
            trace: Path | None = None):
    if profile == "arm32-baremetal":
        return engine.run_arm32_elf(elf, b"", work, timeout=timeout, trace=trace)
    if profile == "riscv32-baremetal":
        return engine.run_riscv32_elf(elf, b"", work, timeout=timeout, trace=trace)
    return engine.run_aarch64_baremetal_elf(elf, b"", work, timeout=timeout,
                                            trace=trace)


def append_thunks(text: str, profile: str) -> str:
    thumb = "  .thumb_func\n" if profile == "arm32-baremetal" else ""
    symbol_type = "%function" if profile != "riscv32-baremetal" else "@function"
    branch = "j" if profile == "riscv32-baremetal" else "b"
    thunks = []
    for name, index in (("tc_test_call_f32", 0), ("tc_test_call_f64", 1),
                        ("tc_test_call_f32_strict", 2),
                        ("tc_test_call_f64_strict", 3)):
        thunks.append(
            f"  .p2align 2\n{thumb}  .globl {name}\n"
            f"  .type {name}, {symbol_type}\n{name}:\n"
            f"  {branch} tc_function_{index}\n"
            f"  .size {name}, .-{name}\n")
    return text + "\n  .text\n" + "".join(thunks)


def compile_object(args: argparse.Namespace, profile: str, source: Path,
                   obj: Path) -> None:
    run([args.clang, *compile_flags(profile), "-c", str(source), "-o", str(obj)],
        timeout=args.timeout)


def link_elf(args: argparse.Namespace, profile: str, objects: list[Path],
             elf: Path) -> None:
    linker_flags = ["--no-relax"] if profile == "riscv32-baremetal" else []
    run([args.lld, "-m", linker_emulation(profile), *linker_flags,
         "-T", str(linker_script(profile)), "--icf=none",
         *[str(obj) for obj in objects], str(runtime_archive(profile)),
         "-o", str(elf)], timeout=args.timeout)


def helper_hits(args: argparse.Namespace, elf: Path, trace: Path,
                profile: str) -> dict[str, bool]:
    names = HELPERS[profile]
    result = run([args.llvm_nm, str(elf)], timeout=args.timeout)
    addresses: dict[str, int] = {}
    for line in result.stdout.decode("utf-8", "replace").splitlines():
        fields = line.split()
        if len(fields) >= 3 and fields[2] in names:
            addresses[fields[2]] = int(fields[0], 16)
    require(set(addresses) == set(names),
            f"{profile}: helper symbols missing from nm output")
    trace_text = trace.read_text(encoding="utf-8", errors="replace")
    traced = {int(match.group(1), 16) for match in
              re.finditer(r"\[[0-9A-Fa-f]+/([0-9A-Fa-f]+)/", trace_text)}
    hits = {}
    for name in names:
        address = addresses[name]
        hits[name] = address in traced or (address & ~1) in traced
    require(all(hits.values()), f"{profile}: fallback helper was not traced: {hits}")
    return hits


def check_profile(args: argparse.Namespace, profile: str) -> dict:
    work = args.work_dir / profile
    work.mkdir(parents=True, exist_ok=True)
    (work / "lib.tc").write_text(LIB_TC, encoding="utf-8")
    (work / "root.tc").write_text(ROOT_TC, encoding="utf-8")
    assembly = work / "gen.s"
    run([str(args.tc_aot.resolve()), "--emit=asm", f"--output={assembly}",
         f"--profile={profile}", f"--include={work}", str(work / "root.tc")],
        timeout=args.timeout)
    text = assembly.read_text(encoding="utf-8")
    for index in range(4):
        require(f"tc_function_{index}:" in text,
                f"{profile}: generated function {index} missing")
    assembly.write_text(append_thunks(text.replace("tc_main", "tc_program_main"),
                                      profile), encoding="utf-8")
    gen_obj = work / "gen.o"
    compile_object(args, profile, assembly, gen_obj)

    state_c = work / "state.c"
    state_main = RISCV32_STATE_MAIN if profile == "riscv32-baremetal" else STATE_MAIN
    state_c.write_text("#include <stdint.h>\n" + STATE_HELPERS[profile] + state_main,
                       encoding="utf-8")
    strict_f32_c = work / "strict_f32.c"
    strict_f32_c.write_text("#include <stdint.h>\n" + STATE_HELPERS[profile] +
                            STRICT_F32_MAIN, encoding="utf-8")
    strict_f64_c = work / "strict_f64.c"
    strict_f64_c.write_text("#include <stdint.h>\n" + STATE_HELPERS[profile] +
                            STRICT_F64_MAIN, encoding="utf-8")
    state_obj = work / "state.o"
    strict_f32_obj = work / "strict_f32.o"
    strict_f64_obj = work / "strict_f64.o"
    compile_object(args, profile, state_c, state_obj)
    compile_object(args, profile, strict_f32_c, strict_f32_obj)
    compile_object(args, profile, strict_f64_c, strict_f64_obj)

    state_elf = work / "state.elf"
    strict_f32_elf = work / "strict-f32.elf"
    strict_f64_elf = work / "strict-f64.elf"
    link_elf(args, profile, [gen_obj, state_obj], state_elf)
    link_elf(args, profile, [gen_obj, strict_f32_obj], strict_f32_elf)
    link_elf(args, profile, [gen_obj, strict_f64_obj], strict_f64_elf)

    trace = work / "exec.trace"
    result = run_elf(profile, state_elf, work, timeout=args.timeout, trace=trace)
    require(result.stdout == b"1\n" * 6,
            f"{profile}: FP state/result check failed: stdout={result.stdout!r}, "
            f"exit={result.exit}, diagnostic={result.diagnostic!r}")
    require(result.exit == 0 and result.trap is None,
            f"{profile}: unexpected state-test exit {result.exit}/{result.trap}")
    hits = helper_hits(args, state_elf, trace, profile)

    strict = {}
    for name, elf, line in (("f32", strict_f32_elf, 11),
                            ("f64", strict_f64_elf, 15)):
        observed = run_elf(profile, elf, work, timeout=args.timeout)
        require(observed.stdout == b"",
                f"{profile}/strict-{name}: unexpected stdout {observed.stdout!r}")
        require(observed.exit == 1 and observed.trap == "TC_RE_FLOAT_INVALID",
                f"{profile}/strict-{name}: unexpected exit "
                f"{observed.exit}/{observed.trap}: {observed.diagnostic!r}")
        require(f"lib.tc:{line}:" in observed.diagnostic,
                f"{profile}/strict-{name}: trap span missing: "
                f"{observed.diagnostic!r}")
        strict[name] = {"exit": observed.exit, "trap": observed.trap,
                        "diagnostic": observed.diagnostic.strip()}

    return {
        "profile": profile,
        "result": "PASS",
        "state_stdout": result.stdout.decode("utf-8", "replace"),
        "helper_hits": hits,
        "strict": strict,
        "artifacts": {name: sha256(work / name) for name in
                      ("gen.s", "gen.o", "state.o", "strict_f32.o",
                       "strict_f64.o", "state.elf", "strict-f32.elf",
                       "strict-f64.elf", "exec.trace")},
    }


def check(args: argparse.Namespace) -> dict:
    timeout_selftest()
    os.environ["TC_AOT"] = str(args.tc_aot.resolve())
    os.environ["TC_AOT_LINKER"] = str(args.lld)
    os.environ["TC_AOT_QEMU_SYSTEM"] = str(args.qemu_aarch64)
    os.environ["TC_AOT_QEMU_SYSTEM_ARM"] = str(args.qemu_arm)
    os.environ["TC_AOT_QEMU_SYSTEM_RISCV32"] = str(args.qemu_riscv)
    args.work_dir.mkdir(parents=True, exist_ok=True)
    generated = [check_profile(args, profile) for profile in STATE_HELPERS]
    return {
        "schema": 1,
        "case_id": "TC-BE-0024.02",
        "result": "PASS",
        "generated": generated,
        "tools": {"clang": first_line(args.clang), "ld.lld": first_line(args.lld),
                  "llvm-nm": first_line(args.llvm_nm),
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
    parser.add_argument("--llvm-nm", required=True)
    parser.add_argument("--qemu-aarch64", required=True)
    parser.add_argument("--qemu-arm", required=True)
    parser.add_argument("--qemu-riscv", required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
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
