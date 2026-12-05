#!/usr/bin/env python3
"""M3 four-profile floating-point execution, fuzz, and assembly-shape checks."""

from __future__ import annotations

import argparse
import importlib.util
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests/tools"))
import backend_efficiency_perf as perf  # noqa: E402
from diff import arm32_engine, engine  # noqa: E402

FIXTURES = ROOT / "tests/fixtures/backend_efficiency"
CHECKS = 0
FAILS: list[str] = []


def load_fuzz():
    path = ROOT / "tests/conformance/diff/s8_fp_fuzz.py"
    spec = importlib.util.spec_from_file_location("be_s8_fp_fuzz", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def check(condition: bool, message: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        FAILS.append(message)


def run(command: list[str], cwd: Path, timeout: int = 180,
        input_bytes: bytes = b""):
    import subprocess
    try:
        return subprocess.run(command, cwd=cwd, input=input_bytes,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"command timed out: {command}") from exc


def build_asm(tc_aot: Path, profile: str, source: Path, work: Path) -> str:
    work.mkdir(parents=True, exist_ok=True)
    output = work / "program.asm"
    result = run([str(tc_aot.resolve()), f"--profile={profile}", "--emit=asm",
                  f"--output={output.name}", f"--include={source.parent.resolve()}",
                  str(source.resolve())], work)
    check(result.returncode == 0,
          f"{profile}/{source.parent.name}: asm build failed: "
          f"{result.stderr.decode('utf-8', 'replace')[:300]}")
    return output.read_text(encoding="utf-8") if output.is_file() else ""


def check_asm(profile: str, f32: str, f64: str) -> None:
    if profile.startswith("aarch64"):
        check("fadd s0" in f32 and "fcmp s0" in f32,
              f"{profile}: missing native F32 arithmetic/comparison")
        check("fadd d0" in f64 and "fcmp d0" in f64,
              f"{profile}: missing native F64 arithmetic/comparison")
        for text in (f32, f64):
            check(text.count("mrs x9, fpcr") >= 1 and text.count("msr fpcr, x9") >= 1,
                  f"{profile}: FPCR is not saved/restored")
            check(text.count("mrs x9, fpsr") >= 1 and text.count("msr fpsr, x9") >= 1,
                  f"{profile}: FPSR is not saved/restored")
            check("fmadd" not in text and "fmsub" not in text,
                  f"{profile}: fused floating-point instruction emitted")
    elif profile == "arm32-baremetal":
        check("vadd.f32" in f32 and "vcmp.f32" in f32,
              f"{profile}: missing native F32 arithmetic/comparison")
        check("vmrs r12, fpscr" in f32 and "vmsr fpscr, r12" in f32,
              f"{profile}: FPSCR is not saved/restored")
        check("vadd.f64" not in f64 and "vcmp.f64" not in f64,
              f"{profile}: ARM32 F64 was lowered to hardware arithmetic")
        check("tc_arm32_float64_binop" in f64 and
              "tc_arm32_float64_compare" in f64,
              f"{profile}: ARM32 F64 no longer uses software helpers")
    else:
        check("fadd.s" in f32 and "feq.s" in f32,
              f"{profile}: missing native F32 arithmetic/comparison")
        check("fadd.d" in f64 and "feq.d" in f64,
              f"{profile}: missing native F64 arithmetic/comparison")
        for text in (f32, f64):
            check("csrrw t0, fcsr, zero" in text and "csrw fcsr, t0" in text,
                  f"{profile}: fcsr is not cleared/restored")
            check("csrr t0, mstatus" in text and "csrw mstatus, t0" in text,
                  f"{profile}: mstatus.FS is not saved/restored")
            check("fmadd" not in text and "fmsub" not in text,
                  f"{profile}: fused floating-point instruction emitted")


def manifest_expectation(case_id: str) -> tuple[str, str | None, int]:
    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    case = next(item for item in manifest["cases"] if item["id"] == case_id)
    sub = case["subcases"][0]
    return sub["stdout"], sub["trap"], sub["exit_code"]


def execute_fixture(tc_aot: Path, profile: str, case_id: str, directory: str,
                    work: Path) -> None:
    source = FIXTURES / directory / "root.tc"
    stdout, trap, exit_code = manifest_expectation(case_id)
    case = engine.case(case_id, directory, files={"root.tc": source.read_text()},
                       out=stdout, trap=trap)
    case.exit = exit_code
    if profile == "aarch64-linux-user":
        errors = engine.run_case(case)
        check(not errors, f"{profile}/{case_id}: {'; '.join(errors)}")
        return
    vm, aot, build = arm32_engine.run_case(case, profile, work)
    check(build.exit == 0,
          f"{profile}/{case_id}: AOT build failed: {build.stderr[:300]}")
    if aot is None:
        return
    expected = engine.Observation(stdout=stdout.encode(), trap=trap, exit=exit_code)
    for label, observed in (("VM", vm), ("AOT", aot)):
        diff = arm32_engine.observation_diff(expected, observed)
        check(not diff, f"{profile}/{case_id}/{label}: {diff}")


def execute_fuzz(tc_aot: Path, profile: str, fuzz, seed: int, work: Path) -> None:
    root, expected = fuzz.gen(seed)
    case = engine.case(f"TC-BE-FP-{seed}", "generated floating-point case",
                       files={"root.tc": root}, out=expected)
    if profile == "aarch64-linux-user":
        errors = engine.run_case(case)
        check(not errors, f"{profile}/seed {seed}: {'; '.join(errors)}")
        return
    vm, aot, build = arm32_engine.run_case(case, profile, work)
    check(build.exit == 0,
          f"{profile}/seed {seed}: AOT build failed: {build.stderr[:300]}")
    if aot is None:
        return
    wanted = engine.Observation(stdout=expected.encode(), trap=None, exit=0)
    for label, observed in (("VM", vm), ("AOT", aot)):
        diff = arm32_engine.observation_diff(wanted, observed)
        check(not diff, f"{profile}/seed {seed}/{label}: {diff}")


def execute_source(tc_aot: Path, profile: str, source: str, expected: str,
                   work: Path) -> None:
    case = engine.case("TC-BE-FP-NAN-MATRIX", "F32 NaN comparison matrix",
                       files={"root.tc": source}, out=expected)
    if profile == "aarch64-linux-user":
        errors = engine.run_case(case)
        check(not errors, f"{profile}/NaN matrix: {'; '.join(errors)}")
        return
    vm, aot, build = arm32_engine.run_case(case, profile, work)
    check(build.exit == 0,
          f"{profile}/NaN matrix: AOT build failed: {build.stderr[:300]}")
    if aot is None:
        return
    wanted = engine.Observation(stdout=expected.encode(), trap=None, exit=0)
    for label, observed in (("VM", vm), ("AOT", aot)):
        diff = arm32_engine.observation_diff(wanted, observed)
        check(not diff, f"{profile}/NaN matrix/{label}: {diff}")


def nan_compare_matrix() -> tuple[str, str]:
    patterns = (
        0x00000000, 0x80000000, 0x3F800000, 0xBF800000,
        0x7F800000, 0xFF800000, 0x7FC00000, 0x7FA00000,
        0x00000001, 0x007FFFFF, 0x7F7FFFFF, 0xFF7FFFFF,
    )
    operations = (("eq", lambda a, b: a == b),
                  ("ne", lambda a, b: a != b),
                  ("lt", lambda a, b: a < b),
                  ("le", lambda a, b: a <= b),
                  ("gt", lambda a, b: a > b),
                  ("ge", lambda a, b: a >= b))
    lines = ["#program"]
    values = []
    for index, bits in enumerate(patterns):
        lines.append(f"var p{index}: float32 = bitcast float32, 0x{bits:08x}u")
        values.append(struct.unpack(">f", struct.pack(">I", bits))[0])
    expected: list[str] = []
    result_index = 0
    for left in range(len(patterns)):
        for right in range(len(patterns)):
            for opcode, compare in operations:
                lines.append(f"var r{result_index}: bool = {opcode} float32, "
                             f"p{left}, p{right}")
                lines.append(f"_ = writeln bool, r{result_index}")
                expected.append("true" if compare(values[left], values[right])
                                else "false")
                result_index += 1
    return "\n".join(lines) + "\n", "\n".join(expected) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--seeds", type=int, default=8)
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be positive")
    fuzz = load_fuzz()
    matrix_source, matrix_expected = nan_compare_matrix()
    try:
        for profile in perf.PROFILES:
            root = args.work_dir / profile
            f32 = build_asm(args.tc_aot, profile,
                            FIXTURES / "float_normal_f32/root.tc", root / "asm-f32")
            f64 = build_asm(args.tc_aot, profile,
                            FIXTURES / "float_normal_f64/root.tc", root / "asm-f64")
            check_asm(profile, f32, f64)
            fixtures = (
                ("TC-BE-0011", "float_normal_f32"),
                ("TC-BE-0012", "float_normal_f64"),
                ("TC-BE-0013", "float_special"),
                ("TC-BE-0014", "float_strict_trap"),
                ("TC-BE-0025", "float_nan_cast"),
            )
            for case_id, directory in fixtures:
                execute_fixture(args.tc_aot, profile, case_id, directory,
                                root / f"fixture-{directory}")
            execute_source(args.tc_aot, profile, matrix_source, matrix_expected,
                           root / "nan-compare-matrix")
            for seed in range(args.seeds):
                execute_fuzz(args.tc_aot, profile, fuzz, seed,
                             root / f"fuzz-{seed}")
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        FAILS.append(str(exc))
    if FAILS:
        for failure in FAILS:
            print(f"FAIL: {failure}")
        return 1
    print(f"backend M3: {CHECKS} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
