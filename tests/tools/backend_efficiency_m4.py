#!/usr/bin/env python3
"""M4 optimization-report CLI, publication-safety, and artifact-invariance checks."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/tools"))
import backend_efficiency_report as report  # noqa: E402

FIXTURE = ROOT / "tests/fixtures/backend_efficiency/float_normal_f32/root.tc"
LEAF_FIXTURE = ROOT / "tests/fixtures/backend_efficiency/call_leaf/root.tc"
F64_FIXTURE = ROOT / "tests/fixtures/backend_efficiency/float_normal_f64/root.tc"
CHECKS = 0
FAILS: list[str] = []


def check(condition: bool, message: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        FAILS.append(message)


def run(command: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=180)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args()
    root = args.work_dir
    root.mkdir(parents=True, exist_ok=True)
    tc_aot = str(args.tc_aot.resolve())

    plain = root / "plain.s"
    observed = root / "observed.s"
    base = run([tc_aot, "--profile=aarch64-baremetal", "--emit=asm",
                f"--output={plain.name}", str(FIXTURE)], root)
    check(base.returncode == 0, f"plain asm build failed: {base.stderr!r}")
    result = run([tc_aot, "--profile=aarch64-baremetal", "--emit=asm",
                  "--opt-report", str(FIXTURE)], root)
    check(result.returncode == 0, f"stderr report build failed: {result.stderr!r}")
    check(result.stdout == plain.read_bytes() if plain.exists() else False,
          "optimization report changed assembly stdout")
    try:
        payload = json.loads(result.stderr)
        report.validate_report(payload)
        check(payload["toolchain_version"] == "0.0.49", "report toolchain version drifted")
        function = payload["functions"][0]
        check(function["native_float_ops"] > 0, "native float operations were not counted")
        check(function["software_arithmetic_ops"] == 0,
              "AArch64 F32 normal path was counted as software")
    except (ValueError, KeyError, report.ReportError) as exc:
        check(False, f"invalid stderr report: {exc}")

    field_cast = root / "field-cast.tc"
    field_cast.write_text(
        "#program\n"
        "struct S then\n"
        "  var a: float32\n"
        "  var b: float64\n"
        "end\n"
        "var s: S = make S, 1.5f, 2.25\n"
        "var x: float64 = cast float64, s.a\n"
        "var y: float32 = cast float32, s.b\n",
        encoding="utf-8",
    )
    field_report = root / "field-cast.json"
    result = run([tc_aot, "--profile=aarch64-baremetal", "--emit=asm",
                  f"--opt-report={field_report.name}", str(field_cast)], root)
    check(result.returncode == 0,
          f"field cast report build failed: {result.stderr!r}")
    try:
        payload = json.loads(field_report.read_text())
        report.validate_report(payload)
        function = payload["functions"][0]
        check(function["native_float_ops"] == 2,
              "float casts from struct fields were not counted")
        check(function["helper_fallbacks"] == 2,
              "float cast fallback sites from struct fields were not counted")
    except (ValueError, KeyError, OSError, report.ReportError) as exc:
        check(False, f"invalid field cast report: {exc}")

    arm32_field_report = root / "arm32-field-cast.json"
    result = run([tc_aot, "--profile=arm32-baremetal", "--emit=asm",
                  f"--opt-report={arm32_field_report.name}", str(field_cast)], root)
    check(result.returncode == 0,
          f"ARM32 field cast report build failed: {result.stderr!r}")
    try:
        payload = json.loads(arm32_field_report.read_text())
        report.validate_report(payload)
        function = payload["functions"][0]
        check(function["native_float_ops"] == 0,
              "ARM32 field casts entered native float count")
        check(function["software_arithmetic_ops"] == 0,
              "ARM32 field casts entered required-native software count")
        check(function["helper_fallbacks"] == 0,
              "ARM32 direct field-cast helpers entered fast-path fallback count")
    except (ValueError, KeyError, OSError, report.ReportError) as exc:
        check(False, f"invalid ARM32 field cast report: {exc}")

    explicit = root / "explicit.s"
    report_path = root / "report.json"
    result = run([tc_aot, "--profile=aarch64-baremetal", "--emit=asm",
                  f"--output={explicit.name}", f"--opt-report={report_path.name}",
                  str(FIXTURE)], root)
    check(result.returncode == 0, f"explicit report build failed: {result.stderr!r}")
    check(result.stderr == b"", "explicit report polluted stderr")
    check(explicit.exists() and explicit.read_bytes() == plain.read_bytes(),
          "explicit report changed assembly artifact")
    try:
        report.validate_report(json.loads(report_path.read_text()))
    except (ValueError, OSError, report.ReportError) as exc:
        check(False, f"invalid explicit report: {exc}")

    elf_plain = root / "plain.elf"
    elf_report = root / "observed.elf"
    elf_json = root / "elf-report.json"
    result = run([tc_aot, "--profile=arm32-baremetal", "--emit=elf",
                  f"--output={elf_plain.name}", str(FIXTURE)], root)
    check(result.returncode == 0, f"plain ELF build failed: {result.stderr!r}")
    result = run([tc_aot, "--profile=arm32-baremetal", "--emit=elf",
                  f"--output={elf_report.name}", f"--opt-report={elf_json.name}",
                  str(FIXTURE)], root)
    check(result.returncode == 0, f"reported ELF build failed: {result.stderr!r}")
    check(elf_plain.exists() and elf_report.exists() and
          elf_plain.read_bytes() == elf_report.read_bytes(),
          "optimization report changed ELF bytes")
    try:
        payload = json.loads(elf_json.read_text())
        report.validate_report(payload)
        check(payload["functions"][0]["native_float_ops"] > 0,
              "ARM32 F32 native operations were not counted")
    except (ValueError, KeyError, OSError, report.ReportError) as exc:
        check(False, f"invalid ARM32 report: {exc}")

    leaf_expectations = {
        "aarch64-baremetal": ("0x80000", "x30"),
        "arm32-baremetal": ("0x200", "lr"),
        "riscv32-baremetal": ("0x100", "ra"),
    }
    for profile, (saved_mask, link_register) in leaf_expectations.items():
        leaf_report = root / f"leaf-{profile}.json"
        result = run([tc_aot, f"--profile={profile}", "--emit=asm",
                      f"--opt-report={leaf_report.name}", str(LEAF_FIXTURE)], root)
        check(result.returncode == 0,
              f"{profile} leaf report build failed: {result.stderr!r}")
        try:
            payload = json.loads(leaf_report.read_text())
            report.validate_report(payload)
            function = next(item for item in payload["functions"]
                            if item["symbol"] == "tc_function_0")
            check(function["leaf"], f"{profile} leaf function was not proven")
            check(function["saved_mask"] == saved_mask,
                  f"{profile} leaf saved mask drifted: {function['saved_mask']}")
            check("LEAF_NO_LR_SAVE" in function["reasons"],
                  f"{profile} leaf reason missing")
            assembly = root / f"leaf-{profile}.s"
            result = run([tc_aot, f"--profile={profile}", "--emit=asm",
                          f"--output={assembly.name}", str(LEAF_FIXTURE)], root)
            check(result.returncode == 0,
                  f"{profile} leaf asm build failed: {result.stderr!r}")
            body = assembly.read_text().split("tc_function_0:", 1)[1]
            body = body.split(".size tc_function_0", 1)[0]
            if profile == "aarch64-baremetal":
                check("x30" not in body, "AArch64 leaf saved x30")
            elif profile == "arm32-baremetal":
                check(link_register not in body.split(".Lreturn_", 1)[0],
                      "ARM32 leaf saved lr")
            else:
                check("sw ra" not in body and "lw ra" not in body,
                      "RISC-V leaf saved ra")
        except (ValueError, KeyError, OSError, StopIteration,
                report.ReportError) as exc:
            check(False, f"invalid {profile} leaf report: {exc}")

    f64_report = root / "arm32-f64.json"
    result = run([tc_aot, "--profile=arm32-baremetal", "--emit=asm",
                  f"--opt-report={f64_report.name}", str(F64_FIXTURE)], root)
    check(result.returncode == 0,
          f"ARM32 F64 report build failed: {result.stderr!r}")
    try:
        payload = json.loads(f64_report.read_text())
        report.validate_report(payload)
        function = payload["functions"][0]
        check(function["native_float_ops"] == 0,
              "ARM32 F64 was counted as native")
        check(function["software_arithmetic_ops"] == 0,
              "ARM32 F64 entered required-native software count")
        check(function["helper_fallbacks"] == 0,
              "ARM32 F64 direct helper entered fast-path fallback count")
        check("TC_BE_OPT_FP_UNSUPPORTED" in function["reasons"],
              "ARM32 F64 unsupported reason missing")
    except (ValueError, KeyError, OSError, report.ReportError) as exc:
        check(False, f"invalid ARM32 F64 report: {exc}")

    negative = (
        (["--emit=elf", "--opt-report", str(FIXTURE)], "pathless non-asm report"),
        (["--static-only", "--opt-report", str(FIXTURE)], "partial-check report"),
        (["--emit=asm", "--opt-report", "--dump-ir", str(FIXTURE)],
         "mixed stderr observations"),
        (["--emit=asm", "--opt-report", "--opt-report", str(FIXTURE)],
         "duplicate report option"),
        (["--emit=asm", f"--output={explicit.name}",
          f"--opt-report={explicit.name}", str(FIXTURE)], "report/result alias"),
        (["--emit=asm", f"--opt-report={FIXTURE}", str(FIXTURE)],
         "report/source alias"),
    )
    for options, label in negative:
        result = run([tc_aot, *options], root)
        check(result.returncode == 2, f"{label}: expected usage exit 2, got {result.returncode}")

    bad = root / "bad.tc"
    bad.write_text("#program\nvar x: int32 = copy int32, nope\n", encoding="utf-8")
    unpublished = root / "unpublished.json"
    result = run([tc_aot, "--emit=asm", f"--opt-report={unpublished.name}",
                  str(bad)], root)
    check(result.returncode != 0, "invalid source unexpectedly compiled")
    check(not unpublished.exists(), "report was published after compilation failure")

    if FAILS:
        for failure in FAILS:
            print(f"FAIL: {failure}")
        return 1
    print(f"backend M4 report: {CHECKS} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
