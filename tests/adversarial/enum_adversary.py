#!/usr/bin/env python3
"""TC 0.0.54 enum independent oracles and formal source mutations."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
TMP_ROOT = ROOT / ".tmp"
sys.path.insert(0, str(ROOT / "tests"))
import toolchain  # noqa: E402
from diff import arm32_engine, engine  # noqa: E402

toolchain.install()


class AdversaryError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AdversaryError(message)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write(path: Path, data: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")
    return path


def run(command: list[str], cwd: Path, timeout: int = 180) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC",
                "TMPDIR": str(TMP_ROOT)})
    return subprocess.run(command, cwd=cwd, env=env, capture_output=True,
                          timeout=timeout, check=False)


def run_vm(vm: str, source: Path, profile: str = "aarch64-linux-user",
           static: bool = False) -> subprocess.CompletedProcess:
    argv = [vm, f"--profile={profile}"]
    if static:
        argv.append("--static-only")
    argv.append(str(source))
    return run(argv, source.parent)


def program(*lines: str) -> str:
    return "#program\n" + "".join(line + "\n" for line in lines)


def expect_diag(vm: str, source: Path, code: str, stage: str,
                label: str) -> None:
    result = run_vm(vm, source, static=True)
    require(result.returncode == 1 and code.encode() in result.stderr and
            f"[{stage}]".encode() in result.stderr,
            f"{label}: expected {code}/{stage}, got {result.returncode} "
            f"{result.stderr!r}")


def expect_diag_at(vm: str, source: Path, code: str, stage: str,
                   line: int, column: int, label: str,
                   related: tuple[int, int] | None = None,
                   file: str | None = None) -> None:
    result = run_vm(vm, source, static=True)
    prefix = f"{file}:" if file is not None else ""
    position = f"{prefix}{line}:{column}: error[{stage}]: {code}".encode()
    require(result.returncode == 1 and position in result.stderr,
            f"{label}: expected {code}/{stage} at {line}:{column}, got "
            f"{result.returncode} {result.stderr!r}")
    if related is not None:
        note = f":{related[0]}:{related[1]}: note: related position".encode()
        require(note in result.stderr,
                f"{label}: missing related position {related}: {result.stderr!r}")


def enum_value_cases() -> list[tuple[str, int, int, list[int | str | None],
                                      list[int], int]]:
    """Independent §3.7.1 value model derived from the standard."""
    return [
        ("defaults", 8, 1, [None, None, -2, None], [0, 1, 254, 255], -1),
        ("signed-wrap", 8, 1, [-1, None, None], [255, 0, 1], 1),
        ("uint8-max", 8, 0, [255], [255], 255),
        ("int8-min", 8, 1, [-128], [128], -128),
        ("int8-max", 8, 1, [127], [127], 127),
        ("uint16-max", 16, 0, [65535], [65535], 65535),
        ("int16", 16, 1, [-32768, 32767], [32768, 32767], 32767),
        ("int32-min", 32, 1, [-2147483648], [1 << 31], -2147483648),
        ("uint32-max", 32, 0, [4294967295], [4294967295], 4294967295),
        ("int64-min", 64, 1, [-(1 << 63)], [1 << 63], -(1 << 63)),
        ("int64-max", 64, 1, [(1 << 63) - 1], [(1 << 63) - 1],
         (1 << 63) - 1),
        ("int64-signed-wrap", 64, 1, [-1, None], [(1 << 64) - 1, 0], 0),
        ("uint64-max", 64, 0, [(1 << 64) - 1], [(1 << 64) - 1],
         (1 << 64) - 1),
        ("hex", 16, 0, ["0xffff"], [65535], 65535),
        ("binary", 8, 1, ["0b0111_1111"], [127], 127),
        ("previous", 8, 0, [2, "add"], [2, 5], 5),
    ]


def value_model_checks(vm: str, base: Path) -> None:
    for name, width, signed, explicit, expected, output in enum_value_cases():
        underlying = ("int" if signed else "uint") + str(width)
        lines = [f"enum E : {underlying} then"]
        for index, value in enumerate(explicit):
            if value == "add":
                lines.append(f"    V{index} = add {underlying}, E.V0, 3")
            elif value is None:
                lines.append(f"    V{index}")
            else:
                lines.append(f"    V{index} = {value}")
        lines.append("end")
        lines.append(f"var e: E = copy E, E.V{len(explicit) - 1}")
        lines.append(f"var n: {underlying} = cast {underlying}, e")
        lines.append(f"_ = writeln {underlying}, n")
        source = write(base / "values" / f"{name}.tc", program(*lines))
        result = run_vm(vm, source)
        want = f"{output}\n".encode()
        require(result.returncode == 0 and result.stdout == want,
                f"value model {name}: {result.returncode} {result.stdout!r} "
                f"{result.stderr!r}")

    invalid = {
        "duplicate": (program("enum E : uint8 then", "    A = 1",
                              "    B = 1", "end"),
                      "TC_CE_ENUM_VALUE_RANGE"),
        "duplicate-expression": (program(
            "enum E : uint8 then", "    A = 1",
            "    B = add uint8, 1, 0", "end"),
            "TC_CE_ENUM_VALUE_RANGE"),
        "signed-wrap-duplicate": (program(
            "enum E : int8 then", "    A = -1", "    B", "    C = 0",
            "end"), "TC_CE_ENUM_VALUE_RANGE"),
        "signed-wrap-expression-duplicate": (program(
            "enum E : int16 then", "    A = -1", "    B",
            "    C = add int16, E.B, 0", "end"),
            "TC_CE_ENUM_VALUE_RANGE"),
        "int64-signed-wrap-duplicate": (program(
            "enum E : int64 then", "    A = -1", "    B", "    C = 0",
            "end"), "TC_CE_ENUM_VALUE_RANGE"),
        "int64-auto-overflow": (program(
            "enum E : int64 then", "    A = 9223372036854775807", "    B",
            "end"), "TC_CE_ENUM_VALUE_RANGE"),
        "uint64-auto-overflow": (program(
            "enum E : uint64 then", "    A = 18446744073709551615u", "    B",
            "end"), "TC_CE_ENUM_VALUE_RANGE"),
        "range": (program("enum E : uint8 then", "    A = 256", "end"),
                  "TC_CE_ENUM_VALUE_RANGE"),
        "signed-range": (program("enum E : int8 then", "    A = 128", "end"),
                         "TC_CE_ENUM_VALUE_RANGE"),
        "signed-negative-range": (program(
            "enum E : int8 then", "    A = -129", "end"),
            "TC_CE_ENUM_VALUE_RANGE"),
        "nested-range": (program("enum E : uint8 then",
                                 "    A = add uint8, 256, 0", "end"),
                         "TC_CE_ENUM_VALUE_RANGE"),
        "auto-overflow": (program("enum E : uint8 then", "    A = 255",
                                  "    B", "end"),
                          "TC_CE_ENUM_VALUE_RANGE"),
        "expression-overflow": (program("enum E : int8 then",
                                        "    A = add int8, 127, 1", "end"),
                                "TC_CE_CONST_OVERFLOW"),
    }
    for name, (text, code) in invalid.items():
        source = write(base / "values" / f"{name}.tc", text)
        expect_diag(vm, source, code, "CT", name)

    count = 100_000
    lines = ["enum E : uint32 then"]
    lines.extend(f"    V{index}" for index in range(count))
    lines.extend([
        "end",
        f"var e: E = copy E, E.V{count - 1}",
        "var n: uint32 = cast uint32, e",
        "_ = writeln uint32, n",
    ])
    source = write(base / "values" / "large.tc", program(*lines))
    result = run_vm(vm, source)
    require(result.returncode == 0 and result.stdout == f"{count - 1}\n".encode(),
            f"large enum: {result.returncode} {result.stdout!r} "
            f"{result.stderr!r}")


def literal_and_const_expr_checks(vm: str, base: Path) -> None:
    invalid = {
        "negative-unsigned": (program(
            "enum E : uint8 then", "    A = -1", "end"),
            "TC_CE_LITERAL_TYPE", "SEM"),
        "suffix-signed": (program(
            "enum E : int8 then", "    A = 1u", "end"),
            "TC_CE_LITERAL_TYPE", "SEM"),
        "int8-high": (program(
            "enum E : int8 then", "    A = 128", "end"),
            "TC_CE_ENUM_VALUE_RANGE", "CT"),
        "int8-low": (program(
            "enum E : int8 then", "    A = -129", "end"),
            "TC_CE_ENUM_VALUE_RANGE", "CT"),
        "int64-high": (program(
            "enum E : int64 then", "    A = 9223372036854775808", "end"),
            "TC_CE_ENUM_VALUE_RANGE", "CT"),
        "uint64-lex-overflow": (program(
            "enum E : uint64 then", "    A = 18446744073709551616", "end"),
            "TC_CE_LITERAL_LEX_RANGE", "LEX"),
        "div-zero": (program(
            "enum E : uint8 then", "    A = div uint8, 1, 0", "end"),
            "TC_CE_CONST_DIV_ZERO", "CT"),
        "cast-failure": (program(
            "enum E : uint8 then", "    A = cast uint8, 256", "end"),
            "TC_CE_CONST_CAST", "CT"),
        "wrong-result-type": (program(
            "enum E : uint8 then", "    A = add int16, 1, 2", "end"),
            "TC_CE_TYPE_MISMATCH", "SEM"),
        "self-reference": (program(
            "enum E : uint8 then", "    A = E.A", "end"),
            "TC_CE_UNDEFINED_NAME", "SEM"),
        "forward-reference": (program(
            "enum E : uint8 then", "    A = E.B", "    B = 1", "end"),
            "TC_CE_UNDEFINED_NAME", "SEM"),
        "later-local-const": (None, "TC_CE_UNDEFINED_NAME", "SEM"),
        "non-const-form": (program(
            "enum E : uint8 then", "    A = copy uint8, 1", "end"),
            "TC_CE_CONST_FORM", "SEM"),
    }
    for name, (text, code, stage) in invalid.items():
        if text is None:
            write(base / "const-expr" / "local_const_lib.tc", """#lib
public enum E : uint8 then
    A = Self.K
end
private const K: uint8 = 1
""")
            source = write(base / "const-expr" / f"{name}.tc",
                           "#program\nimport local_const_lib\n")
        else:
            source = write(base / "const-expr" / f"{name}.tc", text)
        expect_diag(vm, source, code, stage, name)

    lib = write(base / "const-expr" / "lib.tc", """#lib
public enum E : uint8 then
    A = 7
end
public const K: uint8 = 5
private const H: uint8 = 6
public static var S: uint8 = 9
""")
    imported = write(base / "const-expr" / "imported.tc", """#program
import lib
enum R : uint8 then
    A = cast uint8, lib.E.A
    B = lib.K
end
var r: R = copy R, R.B
var n: uint8 = cast uint8, r
_ = writeln uint8, n
""")
    result = run_vm(vm, imported)
    require(result.returncode == 0 and result.stdout == b"5\n",
            f"cross-module enum/public const: {result.returncode} "
            f"{result.stdout!r} {result.stderr!r}")
    for name, expr, code in (
            ("private-const", "lib.H", "TC_CE_PRIVATE_ACCESS"),
            ("static-var", "lib.S", "TC_CE_CONST_FORM")):
        source = write(base / "const-expr" / f"{name}.tc", """#program
import lib
enum R : uint8 then
    A = %s
end
""" % expr)
        expect_diag(vm, source, code, "SEM", name)


def enum_value_hash(value: int) -> int:
    value &= (1 << 64) - 1
    value ^= value >> 30
    value = (value * 0xbf58476d1ce4e5b9) & ((1 << 64) - 1)
    value ^= value >> 27
    value = (value * 0x94d049bb133111eb) & ((1 << 64) - 1)
    value ^= value >> 31
    return value


def colliding_enum_values(count: int) -> list[int]:
    capacity = 16
    while capacity < count * 2:
        capacity *= 2
    values = []
    candidate = 0
    while len(values) < count:
        if enum_value_hash(candidate) & (capacity - 1) == 0:
            values.append(candidate)
        candidate += 1
    return values


def hash_collision_checks(vm: str, base: Path) -> None:
    values = colliding_enum_values(8)
    lines = ["enum E : uint64 then"]
    lines.extend(f"    V{index} = {value}u" for index, value in enumerate(values))
    lines.extend([
        "end",
        "var e: E = copy E, E.V7",
        "var n: uint64 = cast uint64, e",
        "_ = writeln uint64, n",
    ])
    source = write(base / "hash" / "collision-chain.tc", program(*lines))
    result = run_vm(vm, source)
    require(result.returncode == 0 and result.stdout == f"{values[-1]}\n".encode(),
            f"hash collision chain: {result.returncode} {result.stdout!r} "
            f"{result.stderr!r}")

    lines[-5] = "    V7 = %du" % values[0]
    source = write(base / "hash" / "collision-duplicate.tc", program(*lines))
    expect_diag(vm, source, "TC_CE_ENUM_VALUE_RANGE", "CT",
                "duplicate after hash collision chain")


def ct_start_order_checks(vm: str, base: Path) -> None:
    work = base / "ct-order"
    root = write(work / "root.tc", "#program\nimport a\nimport b\n")
    write(work / "a.tc", "#lib\npublic const K: uint8 = div uint8, 1, 0\n")
    write(work / "b.tc", "#lib\npublic enum E : uint8 then\n"
                          "    A = 256\nend\n")
    expect_diag_at(vm, root, "TC_CE_CONST_DIV_ZERO", "CT", 2, 14,
                   "module declaration precedes later enum", file="a.tc")

    write(root, "#program\nimport b\nimport a\n")
    expect_diag_at(vm, root, "TC_CE_ENUM_VALUE_RANGE", "CT", 3, 5,
                   "reversed module order selects earlier enum", file="b.tc")

    write(work / "a.tc", """#lib
public func f() int32 then
    const K: int32 = div int32, 1, 0
    _ = return K
end
""")
    write(root, "#program\nimport a\nimport b\n")
    expect_diag_at(vm, root, "TC_CE_CONST_DIV_ZERO", "CT", 3, 11,
                   "module local const precedes later enum", file="a.tc")

    write(work / "a.tc", "#lib\npublic enum E : uint8 then\n"
                          "    A = 256\nend\n")
    write(root, "#program\nimport a\n"
                "const K: int32 = div int32, 1, 0\n")
    expect_diag_at(vm, root, "TC_CE_CONST_DIV_ZERO", "CT", 3, 7,
                   "root local const precedes imported enum", file="root.tc")

    write(work / "a.tc", "#lib\npublic const A: int32 = add int32, 1, 2\n")
    write(root, "#program\nimport a\n"
                "const K: int32 = div int32, 1, 0\n")
    expect_diag_at(vm, root, "TC_CE_CONST_DIV_ZERO", "CT", 3, 7,
                   "root local const precedes imported declaration", file="root.tc")


def diagnostic_position_checks(vm: str, base: Path) -> None:
    cases = {
        "empty": (program("enum E : uint8 then", "end"),
                  "TC_CE_EMPTY_ENUM", "SEM", 2, 6, None),
        "duplicate-variant": (
            program("enum E : uint8 then", "    A", "    A", "end"),
            "TC_CE_DUPLICATE_ENUMERATOR", "SEM", 4, 5, (3, 5)),
        "underlying": (program("enum E : bool then", "    A", "end"),
                       "TC_CE_ENUM_UNDERLYING_TYPE", "SEM", 2, 10, None),
        "duplicate-value": (
            program("enum E : uint8 then", "    A = 1", "    B = 1", "end"),
            "TC_CE_ENUM_VALUE_RANGE", "CT", 4, 5, None),
        "auto-overflow": (
            program("enum E : uint8 then", "    A = 255", "    B", "end"),
            "TC_CE_ENUM_VALUE_RANGE", "CT", 4, 5, None),
        "signed-wrap-duplicate": (
            program("enum E : int8 then", "    A = -1", "    B", "    C = 0",
                    "end"),
            "TC_CE_ENUM_VALUE_RANGE", "CT", 5, 5, None),
    }
    for name, (text, code, stage, line, column, related) in cases.items():
        source = write(base / "positions" / f"{name}.tc", text)
        expect_diag_at(vm, source, code, stage, line, column, name, related)

    first = write(base / "positions" / "sem-before-ct.tc", program(
        "enum E : uint8 then", "    A", "    A", "    B = 256", "end"))
    expect_diag_at(vm, first, "TC_CE_DUPLICATE_ENUMERATOR", "SEM", 4, 5,
                   "SEM duplicate precedes CT range", related=(3, 5))
    second = write(base / "positions" / "empty-before-underlying.tc",
                   program("enum E : bool then", "end"))
    expect_diag_at(vm, second, "TC_CE_EMPTY_ENUM", "SEM", 2, 6,
                   "enum name precedes underlying token")


def nominal_and_visibility_checks(vm: str, base: Path) -> None:
    allowed = program(
        "enum E : uint8 then", "    A = 1", "end",
        "var a: E = copy E, E.A",
        "var b: E = copy E, a",
        "var same: bool = eq E, a, b",
        "var size: usize = sizeof E",
        "var n: uint8 = cast uint8, a",
        "_ = writeln uint8, n",
    )
    source = write(base / "nominal" / "allowed.tc", allowed)
    result = run_vm(vm, source)
    require(result.returncode == 0 and result.stdout == b"1\n",
            f"allowed enum operations: {result.stderr!r}")

    denied = {
        "integer-to-enum": program("enum E : uint8 then", "    A", "end",
                                   "var e: E = cast E, 1"),
        "enum-to-other-int": program("enum E : uint8 then", "    A", "end",
                                     "var n: int8 = cast int8, E.A"),
        "enum-to-usize": program("enum E : uint8 then", "    A", "end",
                                 "var n: usize = cast usize, E.A"),
        "enum-to-float": program("enum E : uint8 then", "    A", "end",
                                 "var n: float64 = cast float64, E.A"),
        "enum-to-enum": program(
            "enum E : uint8 then", "    A", "end",
            "enum F : uint8 then", "    A", "end",
            "var f: F = cast F, E.A"),
        "arithmetic": program("enum E : uint8 then", "    A", "end",
                              "var e: E = add E, E.A, E.A"),
        "bitop": program("enum E : uint8 then", "    A", "end",
                         "var e: E = and E, E.A, E.A"),
        "trunc": program("enum E : uint16 then", "    A", "end",
                         "var e: E = trunc E, E.A"),
        "bitcast": program("enum E : uint8 then", "    A", "end",
                           "var e: E = bitcast E, 1"),
        "bitcast-enum-to-int": program(
            "enum E : uint8 then", "    A", "end",
            "var n: uint8 = bitcast uint8, E.A"),
        "bitcast-int-to-enum": program(
            "enum E : uint8 then", "    A", "end",
            "var e: E = bitcast E, 1"),
        "compare-integer": program(
            "enum E : uint8 then", "    A", "end",
            "var n: uint8 = copy uint8, 1",
            "var same: bool = eq E, E.A, n"),
        "compare-enums": program(
            "enum E : uint8 then", "    A", "end",
            "enum F : uint8 then", "    A", "end",
            "var same: bool = eq E, E.A, F.A"),
        "io": program("enum E : uint8 then", "    A", "end",
                      "_ = writeln E, E.A"),
        "read": program("enum E : uint8 then", "    A", "end",
                        "_ = read E"),
        "write": program("enum E : uint8 then", "    A", "end",
                         "_ = write E, E.A"),
    }
    for name, text in denied.items():
        source = write(base / "nominal" / f"{name}.tc", text)
        expect_diag(vm, source, "TC_CE_TYPE_MISMATCH", "SEM", name)

    lib = write(base / "visibility" / "lib.tc", """#lib
public enum E : uint8 then
    A
    B
end
private enum H : uint8 then
    X
end
public const K: uint8 = 5
""")
    imported = write(base / "visibility" / "imported.tc", """#program
import lib
enum R : uint8 then
    A = lib.K
    B
end
var e: lib.E = copy lib.E, lib.E.B
var r: R = copy R, R.B
var n: uint8 = cast uint8, r
var m: uint8 = cast uint8, e
_ = writeln uint8, n
_ = writeln uint8, m
""")
    result = run_vm(vm, imported)
    require(result.returncode == 0 and result.stdout == b"6\n1\n",
            f"imported enum/public const: {result.stderr!r}")
    private = write(base / "visibility" / "private.tc",
                    "#program\nimport lib\n"
                    "var n: uint8 = cast uint8, lib.H.X\n")
    expect_diag(vm, private, "TC_CE_PRIVATE_ACCESS", "SEM", "private enum")
    leak_lib = write(base / "visibility" / "leak_lib.tc", """#lib
private enum H : uint8 then
    X
end
public func f() H then
    _ = return H.X
end
""")
    leak_root = write(base / "visibility" / "leak_root.tc",
                      "#program\nimport leak_lib\n")
    result = run_vm(vm, leak_root, static=True)
    require(result.returncode == 1 and b"TC_CE_PRIVATE_TYPE" in result.stderr,
            f"private enum in public signature: {result.stderr!r}")

    leak_field = write(base / "visibility" / "leak_field.tc", """#lib
private enum H : uint8 then
    X
end
public struct Box then
    var h: H
end
""")
    leak_field_root = write(base / "visibility" / "leak_field_root.tc",
                            "#program\nimport leak_field\n")
    result = run_vm(vm, leak_field_root, static=True)
    require(result.returncode == 1 and b"TC_CE_PRIVATE_TYPE" in result.stderr,
            f"private enum in public field: {result.stderr!r}")

    shadow = write(base / "visibility" / "shadow.tc", program(
        "enum E : uint8 then", "    A = 1", "end",
        "struct Box then", "    var A: uint8", "end",
        "var E: Box = make Box, 9",
        "var n: uint8 = copy uint8, E.A",
        "_ = writeln uint8, n"))
    result = run_vm(vm, shadow)
    require(result.returncode == 0 and result.stdout == b"9\n",
            f"local value shadows enum path: {result.returncode} "
            f"{result.stdout!r} {result.stderr!r}")

    for name, target in (("assign", "E.A = copy E, E.A"),
                         ("read-target", "E.A = read E"),
                         ("assign-imported", "lib.E.A = copy lib.E, lib.E.A")):
        if name == "assign-imported":
            text = program("import lib", target)
        else:
            text = program("enum E : uint8 then", "    A", "end", target)
        source = write(base / "visibility" / f"{name}.tc", text)
        expect_diag(vm, source, "TC_CE_CONST_ASSIGNMENT", "SEM", name)
    source = write(base / "visibility" / "addr-imported.tc", """#program
import lib
unsafe then
    var p: ptr<lib.E> = addr lib.E, lib.E.A
end
""")
    expect_diag(vm, source, "TC_CE_ADDR_OF_CONST", "SEM", "addr imported variant")

    duplicate_member = write(base / "visibility" / "duplicate-member.tc",
                             program("enum E : uint8 then", "    A", "end",
                                     "struct E then", "    var x: uint8", "end"))
    expect_diag(vm, duplicate_member, "TC_CE_DUPLICATE_MEMBER", "SEM",
                "enum shares member namespace")
    unknown = write(base / "visibility" / "unknown-variant.tc", program(
        "enum E : uint8 then", "    A", "end",
        "var e: E = copy E, E.Missing"))
    expect_diag_at(vm, unknown, "TC_CE_UNDEFINED_NAME", "SEM", 5, 22,
                   "unknown variant position")


def operation_and_switch_checks(vm: str, base: Path) -> None:
    compare = program(
        "enum E : int8 then", "    Neg = -1", "    Zero = 0", "    Pos = 1",
        "end",
        "var a: E = copy E, E.Neg",
        "var b: E = copy E, E.Pos",
        "var is_lt: bool = lt E, a, b",
        "var is_le: bool = le E, a, E.Neg",
        "var is_gt: bool = gt E, b, a",
        "var is_ge: bool = ge E, b, E.Pos",
        "var is_eq: bool = eq E, a, E.Neg",
        "var is_ne: bool = ne E, a, b",
        "_ = writeln bool, is_lt",
        "_ = writeln bool, is_le",
        "_ = writeln bool, is_gt",
        "_ = writeln bool, is_ge",
        "_ = writeln bool, is_eq",
        "_ = writeln bool, is_ne",
    )
    source = write(base / "operations" / "compare.tc", compare)
    result = run_vm(vm, source)
    require(result.returncode == 0 and
            result.stdout == b"true\ntrue\ntrue\ntrue\ntrue\ntrue\n",
            f"signed enum comparisons: {result.returncode} {result.stdout!r} "
            f"{result.stderr!r}")

    for name, expected in (
            ("zero", b"0\n"),
            ("two", b"2\n"),
            ("five", b"99\n"),
            ("nine", b"99\n"),
            ("unnamed-200", b"99\n")):
        if name == "zero":
            setup = ["var e: E = copy E, E.Zero"]
        elif name == "two":
            setup = ["var e: E = copy E, E.Two"]
        elif name == "five":
            setup = ["var e: E = copy E, E.Five"]
        elif name == "nine":
            setup = ["var e: E = copy E, E.Nine"]
        else:
            setup = [
                "var e: E = copy E, E.Zero",
                "unsafe then",
                "    var p: ptr<E> = addr E, e",
                "    var raw: ptr<uint8> = bitcast ptr<uint8>, p",
                "    var v: uint8 = copy uint8, 200",
                "    _ = store uint8, raw, v",
                "    var x: E = load E, p",
                "    e = copy E, x",
                "end",
            ]
        lines = [
            "enum E : uint8 then", "    Zero = 0", "    Two = 2",
            "    Five = 5", "    Nine = 9", "end",
            *setup,
            "_ = switch e, L0, L1, L2, Ldef",
            "_ = br Ldef",
            "label L0:", "_ = writeln int32, 0", "_ = br Ldone",
            "label L1:", "_ = writeln int32, 1", "_ = br Ldone",
            "label L2:", "_ = writeln int32, 2", "_ = br Ldone",
            "label Ldef:", "_ = writeln int32, 99",
            "label Ldone:",
        ]
        source = write(base / "operations" / f"switch-{name}.tc",
                       program(*lines))
        result = run_vm(vm, source)
        require(result.returncode == 0 and result.stdout == expected,
                f"switch {name}: {result.returncode} {result.stdout!r} "
                f"{result.stderr!r}")

    negative = program(
        "enum E : int8 then", "    Neg = -1", "    Zero = 0", "    Pos = 1",
        "end",
        "var e: E = copy E, E.Neg",
        "_ = switch e, L0, L1, Ldef",
        "_ = br Ldef",
        "label L0:", "_ = writeln int32, 0", "_ = br Ldone",
        "label L1:", "_ = writeln int32, 1", "_ = br Ldone",
        "label Ldef:", "_ = writeln int32, 99",
        "label Ldone:",
    )
    source = write(base / "operations" / "switch-negative.tc", negative)
    result = run_vm(vm, source)
    require(result.returncode == 0 and result.stdout == b"99\n",
            f"switch negative: {result.returncode} {result.stdout!r} "
            f"{result.stderr!r}")

    size_source = program(
        "enum E : uint16 then", "    A", "end",
        "struct S then", "    var a: E", "    var b: uint8", "end",
        "var a: usize = sizeof E",
        "var b: usize = sizeof ptr<E>",
        "var c: usize = sizeof S",
        "_ = writeln usize, a",
        "_ = writeln usize, b",
        "_ = writeln usize, c",
    )
    source = write(base / "operations" / "sizeof.tc", size_source)
    for profile, pointer_size in (("w32", 4), ("aarch64-linux-user", 8)):
        result = run_vm(vm, source, profile=profile)
        require(result.returncode == 0 and
                result.stdout == f"2\n{pointer_size}\n3\n".encode(),
                f"sizeof {profile}: {result.returncode} {result.stdout!r} "
                f"{result.stderr!r}")


def lowering_and_order_checks(vm: str, base: Path) -> None:
    source = write(base / "lowering" / "all-bits.tc", program(
        "enum E : uint8 then", "    A = 1", "end",
        "var e: E = copy E, E.A",
        "unsafe then",
        "    var p: ptr<E> = addr E, e",
        "    var raw: ptr<uint8> = bitcast ptr<uint8>, p",
        "    var v: uint8 = copy uint8, 200",
        "    _ = store uint8, raw, v",
        "    var x: E = load E, p",
        "    var n: uint8 = cast uint8, x",
        "    _ = writeln uint8, n",
        "end",
    ))
    result = run_vm(vm, source)
    require(result.returncode == 0 and result.stdout == b"200\n",
            f"all bit patterns lowered without enum trap: {result.stderr!r}")

    first = write(base / "lowering" / "first.tc", program(
        "enum E : uint8 then", "    A", "    A", "    B = 256", "end"))
    expect_diag(vm, first, "TC_CE_DUPLICATE_ENUMERATOR", "SEM",
                "SEM duplicate precedes CT range")
    second = write(base / "lowering" / "second.tc", program(
        "enum E : bool then", "end"))
    expect_diag(vm, second, "TC_CE_EMPTY_ENUM", "SEM",
                "earlier enum-name position precedes underlying type")


def adversarial_aot_cases() -> list[engine.Case]:
    return [
        engine.Case(
            "TC-ENUM-ADV-AOT-0001", "w32",
            {"root.tc": program(
                "enum E : int8 then", "    A = -1", "    B", "    C", "end",
                "var e: E = copy E, E.C",
                "var n: int8 = cast int8, e",
                "var is_lt: bool = lt E, E.B, E.C",
                "_ = writeln int8, n",
                "_ = writeln bool, is_lt",
            )},
            "1\ntrue\n", None, 0,
            spec="§3.7.1 signed -1 auto-increment and comparison lowering"),
        engine.Case(
            "TC-ENUM-ADV-AOT-0002", "w32",
            {"root.tc": program(
                "enum E : uint8 then", "    Zero = 0", "    Two = 2",
                "    Five = 5", "    Nine = 9", "end",
                "var e: E = copy E, E.Zero",
                "unsafe then",
                "    var p: ptr<E> = addr E, e",
                "    var raw: ptr<uint8> = bitcast ptr<uint8>, p",
                "    var v: uint8 = copy uint8, 200",
                "    _ = store uint8, raw, v",
                "    var x: E = load E, p",
                "    e = copy E, x",
                "end",
                "_ = switch e, L0, L1, L2, Ldef",
                "_ = br Ldef",
                "label L0:", "_ = writeln int32, 0", "_ = br Ldone",
                "label L1:", "_ = writeln int32, 1", "_ = br Ldone",
                "label L2:", "_ = writeln int32, 2", "_ = br Ldone",
                "label Ldef:", "_ = writeln int32, 99",
                "label Ldone:",
            )},
            "99\n", None, 0,
            spec="§3.7.1 unnamed bit pattern uses default switch arm"),
        engine.Case(
            "TC-ENUM-ADV-AOT-0003", "w32",
            {
                "root.tc": program(
                    "import lib",
                    "var a: lib.I8 = call lib.id_i8, lib.I8.Min",
                    "var b: lib.U8 = call lib.id_u8, lib.U8.Max",
                    "var c: lib.I64 = call lib.id_i64, lib.I64.Min",
                    "var d: lib.U64 = call lib.id_u64, lib.U64.Max",
                    "var fp: fnptr<lib.I64, lib.I64> = funcaddr lib.id_i64",
                    "unsafe then",
                    "    var e: lib.I64 = call_indirect fp, c",
                    "end",
                    "var x: int8 = cast int8, a",
                    "var y: uint8 = cast uint8, b",
                    "var z: int64 = cast int64, e",
                    "var q: uint64 = cast uint64, d",
                    "_ = writeln int8, x",
                    "_ = writeln uint8, y",
                    "_ = writeln int64, z",
                    "_ = writeln uint64, q",
                ),
                "lib.tc": """#lib
public enum I8 : int8 then
    Min = -128
    Max = 127
end
public enum U8 : uint8 then
    Min = 0
    Max = 255
end
public enum I64 : int64 then
    Min = -9223372036854775808
    Max = 9223372036854775807
end
public enum U64 : uint64 then
    Min = 0
    Max = 18446744073709551615u
end
public func id_i8(x: I8) I8 then
    _ = return x
end
public func id_u8(x: U8) U8 then
    _ = return x
end
public func id_i64(x: I64) I64 then
    _ = return x
end
public func id_u64(x: U64) U64 then
    _ = return x
end
""",
            },
            "-128\n255\n-9223372036854775808\n18446744073709551615\n",
            None, 0,
            spec="§3.7.1/§4.6 signed, unsigned and 64-bit enum ABI boundaries"),
    ]


def surface_checks(vm: str, aot: str, base: Path) -> None:
    os.environ["TC_VM"] = vm
    os.environ["TC_AOT"] = aot
    for case in adversarial_aot_cases():
        for profile in ("aarch64-linux-user", "aarch64-baremetal",
                        "arm32-baremetal", "riscv32-baremetal"):
            work = base / case.case_id / profile
            work.mkdir(parents=True)
            for name, text in case.files.items():
                write(work / name, text)
            try:
                if profile == "aarch64-linux-user":
                    vm_obs = engine.run_vm(case, work)
                    code, _out, err = engine.compile_aot(case, work)
                    require(code == 0,
                            f"{case.case_id} {profile} build: {err}")
                    elf = work / f"{case.case_id}.elf"
                    aot_obs = engine.run_elf(elf, case.stdin, work / "diag.txt",
                                             work)
                else:
                    vm_obs, aot_obs, build = arm32_engine.run_case(
                        case, profile, work)
                    require(build.exit == 0,
                            f"{case.case_id} {profile} build: {build.stderr}")
                expected = case.stdout.encode()
                require(vm_obs.stdout == expected and vm_obs.exit == 0 and
                        vm_obs.trap is None,
                        f"{case.case_id} {profile} VM: {vm_obs}")
                require(aot_obs.stdout == expected and aot_obs.exit == 0 and
                        aot_obs.trap is None,
                        f"{case.case_id} {profile} AOT: {aot_obs}")
                first = work / "first.s"
                second = work / "second.s"
                built = arm32_engine.compile_aot(case, work, profile,
                                                 emit="asm")
                require(built[0] == 0 and built[3].is_file(),
                        f"{case.case_id} {profile} asm: {built[2]!r}")
                os.replace(built[3], first)
                built = arm32_engine.compile_aot(case, work, profile,
                                                 emit="asm")
                require(built[0] == 0 and built[3].is_file(),
                        f"{case.case_id} {profile} repeated asm: {built[2]!r}")
                os.replace(built[3], second)
                require(first.read_bytes() == second.read_bytes(),
                        f"{case.case_id} {profile} asm determinism")
            except (engine.CaseError, OSError,
                    subprocess.SubprocessError) as exc:
                raise AdversaryError(
                    f"{case.case_id} {profile}: {exc}") from exc


MUTANTS = [
    {
        "id": "G17-MUT-14", "target": "enum nominal check skipped",
        "expected_failure": "枚举不得在 SEM 前降为裸整数而跳过类型检查。",
        "file": 'src/frontend/sem_type.c',
        "old": "    if (tc != TC_CAT_INT && tc != TC_CAT_FLOAT && tc != TC_CAT_BOOL) {\n",
        "new": "    if (tc != TC_CAT_INT && tc != TC_CAT_FLOAT && tc != TC_CAT_BOOL &&\n"
               "        tc != TC_CAT_ENUM) {\n",
    },
    {
        "id": "G17-MUT-15", "target": "duplicate enum value accepted",
        "expected_failure": "重复枚举值必须 TC_CE_ENUM_VALUE_RANGE。",
        "file": "src/frontend/ct.c",
        "old": "        if (slots[slot] == bits) {\n",
        "new": "        if (0) {\n",
    },
    {
        "id": "G17-MUT-16", "target": "private enumerator leak",
        "expected_failure": "私有枚举器不得通过导入路径访问。",
        "file": 'src/frontend/sem_import.c',
        "old": "    if (!same && !m->is_public) {\n"
               "        sem_diag_related(s, TC_CE_PRIVATE_ACCESS, name_span, m->span);\n",
        "new": "    if (!same && !m->is_public && m->kind != TC_MEM_ENUM) {\n"
               "        sem_diag_related(s, TC_CE_PRIVATE_ACCESS, name_span, m->span);\n",
    },
    {
        "id": "G17-MUT-17", "target": "CT enum drift",
        "expected_failure": "CT 枚举值必须与独立模型一致。",
        "file": "src/frontend/ct.c",
        "old": "            bits = (def->variants[i - 1u].bits + 1u) & ct_mask(width);\n",
        "new": "            bits = def->variants[i - 1u].bits + 1u;\n",
    },
    {
        "id": "G17-MUT-18", "target": "CT diagnostic start-order drift",
        "expected_failure": "CT 必须按 module_order 与模块内源序启动，首个诊断位置和顺序必须稳定。",
        "file": "src/frontend/ct.c",
        "old": "static int eval_all_roots(TcCt *ct) {\n"
               "    size_t module;\n"
               "    /* Start roots in module_order. Within a module the grammar orders enum\n"
               "     * declarations before module values and function/program bodies. */\n"
               "    for (module = 0; module < ct->an->nmodules; module++) {\n"
               "        CtModuleMap *map = &ct->module_maps[module];\n"
               "        if (map->enum_base > ct->nenums ||\n"
               "            map->decl_base > ct->ndecls ||\n"
               "            map->local_base > ct->nlocals ||\n"
               "            map->nenums > ct->nenums - map->enum_base ||\n"
               "            map->ndecls > ct->ndecls - map->decl_base ||\n"
               "            map->nlocals > ct->nlocals - map->local_base) {\n"
               "            ct->internal = 1;\n"
               "            return 0;\n"
               "        }\n"
               "        if (!eval_enum_range(ct, map->enum_base,\n"
               "                             map->enum_base + map->nenums) ||\n"
               "            !eval_decl_range(ct, map->decl_base,\n"
               "                             map->decl_base + map->ndecls) ||\n"
               "            !eval_local_range(ct, map->local_base,\n"
               "                              map->local_base + map->nlocals)) {\n"
               "            return 0;\n"
               "        }\n"
               "    }\n"
               "    return 1;\n"
               "}\n",
        "new": "static int eval_all_roots(TcCt *ct) {\n"
               "    size_t module;\n"
               "    if (!eval_enum_range(ct, 0, ct->nenums)) {\n"
               "        return 0;\n"
               "    }\n"
               "    for (module = 0; module < ct->an->nmodules; module++) {\n"
               "        CtModuleMap *map = &ct->module_maps[module];\n"
               "        if (!eval_decl_range(ct, map->decl_base,\n"
               "                             map->decl_base + map->ndecls) ||\n"
               "            !eval_local_range(ct, map->local_base,\n"
               "                              map->local_base + map->nlocals)) {\n"
               "            return 0;\n"
               "        }\n"
               "    }\n"
               "    return 1;\n"
               "}\n",
    },
]


def behavior_checks(vm: str, base: Path) -> None:
    value_model_checks(vm, base)
    literal_and_const_expr_checks(vm, base)
    hash_collision_checks(vm, base)
    ct_start_order_checks(vm, base)
    diagnostic_position_checks(vm, base)
    nominal_and_visibility_checks(vm, base)
    operation_and_switch_checks(vm, base)
    lowering_and_order_checks(vm, base)


def tail(result: subprocess.CompletedProcess, limit: int = 8000) -> str:
    return (result.stdout + result.stderr).decode("utf-8", "replace")[-limit:]


def file_digest(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    return digest(path.read_bytes())


def atomic_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                         encoding="utf-8")
    os.replace(temporary, path)


def execute_mutation(repo: Path, build: Path, item: dict, vm: Path,
                     commit: str, jobs: int) -> dict:
    path = repo / item["file"]
    original = path.read_bytes()
    old = item["old"].encode("utf-8")
    new = item["new"].encode("utf-8")
    require(original.count(old) == 1, f"{item['id']}: mutation anchor is not unique")
    before = file_digest(vm)
    record = {
        "schema": "tc-g17b-mutation-v1", "id": item["id"],
        "target": item["target"], "expected_failure": item["expected_failure"],
        "file": item["file"], "commit": commit, "killed": False,
        "kill_kind": None, "exit_code": 0, "anchor_sha256": digest(old),
        "mutant_sha256": digest(new), "command": [], "output": "",
    }
    try:
        path.write_bytes(original.replace(old, new, 1))
        future = time.time() + 5.0
        os.utime(path, (future, future))
        library = build / "src/libtc_core.a"
        if library.is_file():
            library.unlink()
        if vm.is_file():
            vm.unlink()
        built = run(["cmake", "--build", str(build), "--target", "tc-vm",
                     "-j", str(jobs)], repo)
        record["command"] = ["cmake", "--build", str(build), "--target",
                             "tc-vm", "-j", str(jobs)]
        record["output"] = tail(built)
        if built.returncode != 0:
            record.update({"killed": True, "kill_kind": "build",
                           "exit_code": built.returncode})
            return record
        require(file_digest(vm) != before, f"{item['id']}: mutant binary did not change")
        command = [sys.executable,
                   str(repo / "tests/adversarial/enum_adversary.py"),
                   "--behavior-only", "--tc-vm", str(vm)]
        result = run(command, repo, 180)
        record["command"] = command
        record["output"] = tail(result)
        record["exit_code"] = result.returncode
        require(result.returncode != 0, f"{item['id']}: mutant survived")
        require(result.returncode not in {124, 137, -9, -15},
                f"{item['id']}: infrastructure timeout or signal")
        record.update({"killed": True, "kill_kind": "test"})
        return record
    finally:
        path.write_bytes(original)
        future = time.time() + 5.0
        os.utime(path, (future, future))


def mutation_run(args: argparse.Namespace) -> int:
    output_dir = args.output_dir.resolve()
    try:
        output_dir.relative_to(TMP_ROOT.resolve())
    except ValueError as exc:
        raise AdversaryError("--output-dir must remain beneath .tmp/") from exc
    output_dir.mkdir(parents=True, exist_ok=True)
    vm = Path(args.tc_vm).resolve()
    with tempfile.TemporaryDirectory(prefix="g17b-baseline-", dir=TMP_ROOT) as tmp:
        behavior_checks(str(vm), Path(tmp))
        if args.tc_aot:
            surface_checks(str(vm), str(Path(args.tc_aot).resolve()), Path(tmp))
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                      text=True).strip()
    selected = list(MUTANTS)
    if args.only:
        names = set(args.only)
        known = {item["id"] for item in MUTANTS}
        require(names <= known, f"unknown mutation(s): {sorted(names - known)}")
        selected = [item for item in MUTANTS if item["id"] in names]
    records = []
    failures = []
    with tempfile.TemporaryDirectory(prefix="g17b-mutations-", dir=TMP_ROOT) as tmp:
        work = Path(tmp)
        repo = work / "repo"
        shutil.copytree(ROOT, repo,
                        ignore=shutil.ignore_patterns(".git", ".tmp", "build",
                                                      "build-*", "__pycache__"))
        build = repo / ".tmp/build"
        clang = toolchain.which("clang")
        configured = run(["cmake", "-S", str(repo), "-B", str(build),
                          f"-DCMAKE_C_COMPILER={clang}",
                          "-DTC_ENABLE_AOT_TESTS=OFF",
                          "-DCMAKE_BUILD_TYPE=Release"], repo)
        if configured.returncode != 0:
            print(tail(configured), file=sys.stderr)
            return 1
        built = run(["cmake", "--build", str(build), "--target", "tc-vm",
                     "-j", str(args.jobs)], repo)
        if built.returncode != 0:
            print(tail(built), file=sys.stderr)
            return 1
        mutant_vm = build / "src/driver/tc-vm"
        for item in selected:
            try:
                record = execute_mutation(repo, build, item, mutant_vm, commit,
                                          args.jobs)
            except (AdversaryError, OSError, subprocess.SubprocessError) as exc:
                failures.append(str(exc))
                print(f"FAIL: {exc}", file=sys.stderr)
                continue
            evidence = output_dir / "evidence" / f"{item['id']}.json"
            atomic_json(evidence, record)
            record["evidence"] = evidence.relative_to(output_dir).as_posix()
            record["sha256"] = file_digest(evidence)
            records.append(record)
            print(f"{item['id']}: killed by {record['kill_kind']}")
    summary = {
        "schema": "tc-g17b-mutations-v1", "commit": commit,
        "mutations": [{"id": item["id"], "target": item["target"],
                       "expected_failure": item["expected_failure"],
                       "killed": item["killed"], "kill_kind": item["kill_kind"],
                       "evidence": item["evidence"], "sha256": item["sha256"]}
                      for item in records],
        "result": "pass" if not failures and len(records) == len(selected) else "fail",
    }
    atomic_json(output_dir / "mutations.json", summary)
    return 0 if summary["result"] == "pass" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--behavior-only", action="store_true")
    parser.add_argument("--surface-only", action="store_true")
    parser.add_argument("--tc-vm")
    parser.add_argument("--tc-aot")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--only", action="append", default=[])
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.behavior_only:
            if not args.tc_vm:
                parser.error("--behavior-only requires --tc-vm")
            with tempfile.TemporaryDirectory(prefix="g17b-behavior-", dir=TMP_ROOT) as tmp:
                behavior_checks(str(Path(args.tc_vm).resolve()), Path(tmp))
            print("adversarial.enum: behavior checks passed")
            return 0
        if args.surface_only:
            if not args.tc_vm or not args.tc_aot:
                parser.error("--surface-only requires --tc-vm and --tc-aot")
            with tempfile.TemporaryDirectory(prefix="g17b-surface-",
                                             dir=TMP_ROOT) as tmp:
                surface_checks(str(Path(args.tc_vm).resolve()),
                               str(Path(args.tc_aot).resolve()), Path(tmp))
            print("adversarial.enum: expanded AOT surface checks passed")
            return 0
        if args.output_dir is None:
            parser.error("--output-dir is required")
        if not args.tc_vm:
            parser.error("mutation mode requires --tc-vm")
        if args.jobs < 1:
            parser.error("--jobs must be positive")
        return mutation_run(args)
    except (AdversaryError, OSError, subprocess.SubprocessError) as exc:
        print(f"adversarial.enum: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
