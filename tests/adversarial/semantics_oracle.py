#!/usr/bin/env python3
"""Independent arithmetic/formatting oracle for the TC reference VM.

The expected values are computed with Python integer and IEEE-754 models.  No
expectation is obtained from tc-vm output.  Both W=32 and W=64 are exercised.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TMP_ROOT = ROOT / ".tmp"


def check(condition: bool, message: str, failures: list[str]) -> None:
    if not condition:
        failures.append(message)


def mask_for(bits: int) -> int:
    return (1 << bits) - 1


def signed(value: int, bits: int) -> int:
    value &= mask_for(bits)
    return value - (1 << bits) if value & (1 << (bits - 1)) else value


def literal(value: int, bits: int, is_signed: bool, is_unsigned_suffix: bool) -> str:
    if is_unsigned_suffix:
        return f"{value & mask_for(bits)}u"
    return str(signed(value, bits) if is_signed else value & mask_for(bits))


def render_int(value: int, bits: int, is_signed: bool) -> str:
    return str(signed(value, bits) if is_signed else value & mask_for(bits))


def render_float(value: float) -> str:
    if math.isnan(value):
        return "nan"
    if math.isinf(value):
        return "-inf" if value < 0 else "inf"
    return format(value, ".6g")


def round_f32(value: float) -> float:
    return struct.unpack(">f", struct.pack(">f", value))[0]


def run_vm(vm: str, source: Path, profile: str,
           stdin: bytes = b"") -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "TMPDIR": str(TMP_ROOT)})
    return subprocess.run(
        [vm, f"--profile={profile}", "--diag-format=json", str(source)],
        input=stdin, capture_output=True, timeout=30, env=env,
    )


def integer_program(W: int) -> tuple[str, str]:
    lines = ["#program"]
    expected: list[str] = []
    types = [
        ("int8", 8, True), ("uint8", 8, False),
        ("int16", 16, True), ("uint16", 16, False),
        ("int32", 32, True), ("uint32", 32, False),
        ("int64", 64, True), ("uint64", 64, False),
        ("isize", W, True), ("usize", W, False),
    ]
    for name, bits, is_signed in types:
        unsigned_suffix = name.startswith("u")
        minimum = -(1 << (bits - 1)) if is_signed else 0
        maximum = (1 << (bits - 1)) - 1 if is_signed else mask_for(bits)

        def emit(op: str, a: int, b: int | None = None, mode: str = "") -> None:
            nonlocal lines
            lhs = f"v{len(expected)}"
            lines.append(f"var {lhs}: {name} = copy {name}, {literal(a, bits, is_signed, unsigned_suffix)}")
            if b is None:
                lines.append(f"{lhs} = {op}{mode} {name}, {lhs}")
                value = a
            else:
                rhs = f"r{len(expected)}"
                lines.append(f"var {rhs}: {name} = copy {name}, {literal(b, bits, is_signed, unsigned_suffix)}")
                lines.append(f"{lhs} = {op}{mode} {name}, {lhs}, {rhs}")
                value = b
            lines.append(f"_ = writeln {name}, {lhs}")
            expected.append(render_int(value, bits, is_signed))

        # The model below intentionally uses small safe values for strict ops.
        strict_values = [7, 5] if bits >= 8 else [3, 1]
        for op in ("add", "sub", "mul"):
            a, b = strict_values
            value = {"add": a + b, "sub": a - b, "mul": a * b}[op]
            emit(op, a, b)
            expected[-1] = render_int(value, bits, is_signed)
        for a, b in ((7, 2), (-7 if is_signed else 7, 2)):
            value = abs(a) // b * (-1 if a < 0 else 1)
            emit("div", a, b)
            expected[-1] = render_int(value, bits, is_signed)
            remainder = a - value * b
            emit("mod", a, b)
            expected[-1] = render_int(remainder, bits, is_signed)
        if is_signed:
            emit("neg", -3)
            expected[-1] = "3"
            emit("abs", -3)
            expected[-1] = "3"
        else:
            emit("neg", 3)
            expected[-1] = render_int((-3) & mask_for(bits), bits, False)
            emit("abs", 3)
            expected[-1] = "3"
        emit("shl", 1, 1)
        expected[-1] = render_int(1 << 1, bits, is_signed)
        shift_value = -8 if is_signed else 8
        emit("shr", shift_value, 1)
        expected[-1] = render_int((shift_value & mask_for(bits)) >> 1 if not is_signed
                                  else shift_value >> 1, bits, is_signed)
        for op in ("and", "or", "xor"):
            emit(op, 12, 10)
            expected[-1] = render_int({"and": 12 & 10, "or": 12 | 10, "xor": 12 ^ 10}[op], bits, is_signed)
        emit("not", 0)
        expected[-1] = render_int((~0) & mask_for(bits), bits, is_signed)
        for op, a, b, value in (
                ("lt", -1 if is_signed else 1, 0, is_signed),
                ("eq", 3, 3, True),
                ("ne", 3, 4, True)):
            lines.append(f"var a{len(expected)}: {name} = copy {name}, {literal(a, bits, is_signed, unsigned_suffix)}")
            lines.append(f"var b{len(expected)}: {name} = copy {name}, {literal(b, bits, is_signed, unsigned_suffix)}")
            lines.append(f"var c{len(expected)}: bool = {op} {name}, a{len(expected)}, b{len(expected)}")
            lines.append(f"_ = writeln bool, c{len(expected)}")
            expected.append("true" if value else "false")
        # Wrap edges are defined for every integer type.
        for op, a, b in (("add", maximum, 1), ("sub", minimum, 1), ("mul", maximum, 2)):
            lines.append(f"var a{len(expected)}: {name} = copy {name}, {literal(a, bits, is_signed, unsigned_suffix)}")
            lines.append(f"var b{len(expected)}: {name} = copy {name}, {literal(b, bits, is_signed, unsigned_suffix)}")
            mode = ".wrap" if is_signed else ""
            lines.append(f"var c{len(expected)}: {name} = {op}{mode} {name}, a{len(expected)}, b{len(expected)}")
            lines.append(f"_ = writeln {name}, c{len(expected)}")
            raw = {"add": a + b, "sub": a - b, "mul": a * b}[op]
            expected.append(render_int(raw, bits, is_signed))
        if is_signed:
            lines.append(f"var a{len(expected)}: {name} = copy {name}, {literal(minimum, bits, True, False)}")
            lines.append(f"var c{len(expected)}: {name} = neg.wrap {name}, a{len(expected)}")
            lines.append(f"_ = writeln {name}, c{len(expected)}")
            expected.append(render_int(-minimum, bits, True))
    return "\n".join(lines) + "\n", "\n".join(expected) + "\n"


def float_program() -> tuple[str, str]:
    lines = ["#program"]
    expected: list[str] = []
    for name, suffix in (("float32", "f"), ("float64", "")):
        values = [0.0, -0.0, 1.5, -2.25, 0.1, 3.0]
        rounded = [round_f32(v) if name == "float32" else v for v in values]
        for a, b in ((1.5, 2.25), (-2.25, 0.5), (0.1, 3.0), (0.0, -0.0)):
            av = round_f32(a) if name == "float32" else a
            bv = round_f32(b) if name == "float32" else b
            for op in ("add", "sub", "mul", "div"):
                if op == "div" and bv == 0.0:
                    continue
                lhs, rhs, out = f"a{len(expected)}", f"b{len(expected)}", f"c{len(expected)}"
                lines.append(f"var {lhs}: {name} = copy {name}, {repr(av)}{suffix}")
                lines.append(f"var {rhs}: {name} = copy {name}, {repr(bv)}{suffix}")
                lines.append(f"var {out}: {name} = {op} {name}, {lhs}, {rhs}")
                lines.append(f"_ = writeln {name}, {out}")
                if op == "add":
                    value = av + bv
                elif op == "sub":
                    value = av - bv
                elif op == "mul":
                    value = av * bv
                else:
                    value = av / bv
                if name == "float32":
                    value = round_f32(value)
                expected.append(render_float(value))
        for value in rounded:
            lines.append(f"var v{len(expected)}: {name} = copy {name}, {repr(value)}{suffix}")
            lines.append(f"_ = writeln {name}, v{len(expected)}")
            expected.append(render_float(value))
    return "\n".join(lines) + "\n", "\n".join(expected) + "\n"


def trap_program(kind: str) -> str:
    programs = {
        "overflow": "#program\nvar x: int32 = add int32, 2147483647, 1\n",
        "div_zero": "#program\nvar x: int32 = div int32, 1, 0\n",
        "min_div": "#program\nvar x: int32 = div int32, -2147483648, -1\n",
        "negative_shift": "#program\nvar x: int32 = shr int32, 1, -1\n",
        "float_div_zero": "#program\nvar x: float64 = div float64, 1.0, 0.0\n",
        "float_invalid": "#program\nvar x: float64 = div float64, 0.0, 0.0\n",
        "float_overflow": "#program\nvar x: float64 = mul float64, 1.0e308, 1.0e308\n",
        "float_underflow": "#program\nvar x: float64 = mul float64, 5.0e-324, 0.5\n",
        "shl_overflow": "#program\nvar x: int32 = shl int32, 1, 31\n",
        "abs_min": "#program\nvar x: int32 = abs int32, -2147483648\n",
        "cast_overflow": "#program\nvar a: int32 = copy int32, 128\n"
                         "var x: int8 = cast int8, a\n",
    }
    return programs[kind]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tc_vm")
    args = parser.parse_args()
    vm = str(Path(args.tc_vm).resolve())
    failures: list[str] = []
    checks = 0
    with tempfile.TemporaryDirectory(prefix="adversarial-semantics-", dir=TMP_ROOT) as temporary:
        root = Path(temporary)
        for profile, W in (("w32", 32), ("aarch64-linux-user", 64)):
            source = root / f"integer-{profile}.tc"
            program, expected = integer_program(W)
            source.write_text(program, encoding="utf-8")
            result = run_vm(vm, source, profile)
            checks += 1
            check(result.returncode == 0, f"{profile}: integer program failed: {result.stderr!r}", failures)
            check(result.stderr == b"", f"{profile}: unexpected stderr: {result.stderr!r}", failures)
            check(result.stdout.decode() == expected,
                  f"{profile}: integer oracle mismatch\nexpected={expected!r}\nactual={result.stdout.decode()!r}", failures)
        source = root / "float.tc"
        program, expected = float_program()
        source.write_text(program, encoding="utf-8")
        result = run_vm(vm, source, "aarch64-linux-user")
        checks += 1
        check(result.returncode == 0, f"float program failed: {result.stderr!r}", failures)
        check(result.stdout.decode() == expected,
              f"float oracle mismatch\nexpected={expected!r}\nactual={result.stdout.decode()!r}", failures)
        traps = {
            "overflow": "TC_RE_INTEGER_OVERFLOW",
            "div_zero": "TC_RE_DIV_ZERO",
            "min_div": "TC_RE_INTEGER_OVERFLOW",
            "negative_shift": "TC_RE_NEGATIVE_SHIFT",
            "float_div_zero": "TC_RE_DIV_ZERO",
            "float_invalid": "TC_RE_FLOAT_INVALID",
            "float_overflow": "TC_RE_FLOAT_OVERFLOW",
            "float_underflow": "TC_RE_FLOAT_UNDERFLOW",
            "shl_overflow": "TC_RE_INTEGER_OVERFLOW",
            "abs_min": "TC_RE_INTEGER_OVERFLOW",
            "cast_overflow": "TC_RE_CAST_OVERFLOW",
        }
        for kind, code in traps.items():
            source = root / f"trap-{kind}.tc"
            source.write_text(trap_program(kind), encoding="utf-8")
            result = run_vm(vm, source, "aarch64-linux-user")
            checks += 1
            check(result.returncode == 1, f"{kind}: expected trap exit 1, got {result.returncode}", failures)
            try:
                record = json.loads(result.stderr.decode())
            except (ValueError, UnicodeError):
                record = {}
            check(record.get("code") == code,
                  f"{kind}: expected {code}, got {result.stderr!r}", failures)

        source = root / "shift-large-count.tc"
        source.write_text(
            "#program\n"
            "var a: int32 = copy int32, 1\n"
            "var x: int32 = shl.wrap int32, a, 32\n"
            "var y: int32 = shr int32, a, 32\n"
            "var z: int32 = shl int32, 0, 32\n"
            "_ = writeln int32, x\n"
            "_ = writeln int32, y\n"
            "_ = writeln int32, z\n", encoding="utf-8")
        result = run_vm(vm, source, "aarch64-linux-user")
        checks += 1
        check(result.returncode == 0 and result.stdout == b"0\n0\n0\n",
              f"large shift counts: rc={result.returncode} stdout={result.stdout!r} "
              f"stderr={result.stderr!r}", failures)

        read_int = "#program\nvar x: int32 = read int32\n_ = writeln int32, x\n"
        read_float = "#program\nvar x: float64 = read float64\n_ = writeln float64, x\n"
        read_bool = "#program\nvar x: bool = read bool\n_ = writeln bool, x\n"
        read_commit = ("#program\n_ = writeln int32, 7\n"
                       "var x: int32 = read int32\n_ = writeln int32, x\n")
        io_cases = (
            ("int-valid", read_int, b"42\n", b"42\n", None),
            ("int-negative", read_int, b"-42\n", b"-42\n", None),
            ("int-suffix", read_int, b"12abc\n", b"", "TC_RE_IO"),
            ("int-overflow", read_int, b"2147483648\n", b"", "TC_RE_IO"),
            ("int-token-limit", read_int, b"0" * 16385 + b"\n", b"", "TC_RE_IO"),
            ("float-valid", read_float, b"1.5\n", b"1.5\n", None),
            ("float-leading-plus", read_float, b"+1.0\n", b"", "TC_RE_IO"),
            ("float-exponent-plus", read_float, b"1e+2\n", b"", "TC_RE_IO"),
            ("float-suffix", read_float, b"1.0f\n", b"", "TC_RE_IO"),
            ("float-negative-nan", read_float, b"-nan\n", b"", "TC_RE_IO"),
            ("bool-valid", read_bool, b"true\n", b"true\n", None),
            ("bool-invalid", read_bool, b"1\n", b"", "TC_RE_IO"),
            ("eof", read_int, b"", b"", "TC_RE_IO"),
            ("commit-before-failure", read_commit, b"bad\n", b"7\n", "TC_RE_IO"),
        )
        for name, program, stdin, expected_stdout, expected_trap in io_cases:
            source = root / f"io-{name}.tc"
            source.write_text(program, encoding="utf-8")
            result = run_vm(vm, source, "aarch64-linux-user", stdin)
            checks += 1
            check(result.stdout == expected_stdout,
                  f"io {name}: stdout={result.stdout!r}, expected={expected_stdout!r}",
                  failures)
            if expected_trap is None:
                check(result.returncode == 0 and result.stderr == b"",
                      f"io {name}: rc={result.returncode} stderr={result.stderr!r}",
                      failures)
            else:
                check(result.returncode == 1,
                      f"io {name}: rc={result.returncode}, expected 1", failures)
                try:
                    record = json.loads(result.stderr.decode())
                except (ValueError, UnicodeError):
                    record = {}
                check(record.get("code") == expected_trap,
                      f"io {name}: expected {expected_trap}, got {result.stderr!r}",
                      failures)
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        print(f"adversarial semantics: {len(failures)} failure(s), {checks} groups")
        return 1
    print(f"adversarial semantics: {checks} independent oracle groups passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
