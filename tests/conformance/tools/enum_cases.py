#!/usr/bin/env python3
"""TC 0.0.54 enum VM/AOT conformance and diagnostic vectors."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
TMP_ROOT = ROOT / ".tmp"
sys.path.insert(0, str(ROOT / "tests"))

import toolchain  # noqa: E402
from diff import engine  # noqa: E402
from diff import arm32_engine  # noqa: E402

toolchain.install()

FAILS = 0
PROFILES = ("aarch64-linux-user", "aarch64-baremetal",
            "arm32-baremetal", "riscv32-baremetal")


def check(condition: bool, message: str) -> None:
    global FAILS
    if not condition:
        print(f"FAIL: {message}")
        FAILS += 1


def write(path: Path, data: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")
    return path


def run_vm(vm: str, profile: str, source: Path, cwd: Path,
           static: bool = False) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC",
                "TMPDIR": str(TMP_ROOT)})
    argv = [vm, f"--profile={profile}"]
    if static:
        argv.append("--static-only")
    argv.append(str(source))
    return subprocess.run(argv, cwd=cwd, env=env, capture_output=True,
                          timeout=60, check=False)


def expect_diag(vm: str, source: Path, code: str, stage: str,
                label: str) -> None:
    result = run_vm(vm, "aarch64-linux-user", source, source.parent, static=True)
    check(result.returncode == 1 and code.encode() in result.stderr and
          f"[{stage}]".encode() in result.stderr,
          f"{label}: expected {code}/{stage}, got {result.returncode} "
          f"{result.stderr!r}")


def expect_diag_at(vm: str, source: Path, code: str, stage: str,
                   line: int, column: int, label: str) -> None:
    result = run_vm(vm, "aarch64-linux-user", source, source.parent, static=True)
    position = f":{line}:{column}: error[{stage}]: {code}".encode()
    check(result.returncode == 1 and position in result.stderr,
          f"{label}: expected {code}/{stage} at {line}:{column}, got "
          f"{result.returncode} {result.stderr!r}")


def program(*lines: str) -> str:
    return "#program\n" + "".join(line + "\n" for line in lines)


def positive_cases() -> list[engine.Case]:
    return [
        engine.Case(
            "TC-ENUM-RT-0001", "w64",
            {"root.tc": program(
                "enum E : int8 then",
                "    A",
                "    B",
                "    C = -2",
                "    D",
                "end",
                "var e: E = copy E, E.D",
                "var n: int8 = cast int8, e",
                "var same: bool = eq E, e, E.D",
                "var size: usize = sizeof E",
                "_ = writeln int8, n",
                "_ = writeln bool, same",
                "_ = writeln usize, size",
            )},
            "-1\ntrue\n1\n", None, 0,
            spec="§3.7.1 default values, nominal copy/compare/cast/sizeof"),
        engine.Case(
            "TC-ENUM-RT-0002", "w64",
            {"root.tc": program(
                "enum I8 : int8 then",
                "    A = -128",
                "end",
                "enum U8 : uint8 then",
                "    A = 255u",
                "end",
                "enum I16 : int16 then",
                "    A = -32768",
                "end",
                "enum U16 : uint16 then",
                "    A = 65535u",
                "end",
                "enum I32 : int32 then",
                "    A = -2147483648",
                "end",
                "enum U32 : uint32 then",
                "    A = 4294967295u",
                "end",
                "enum I64 : int64 then",
                "    A = -9223372036854775808",
                "end",
                "enum U64 : uint64 then",
                "    A = 18446744073709551615u",
                "end",
                "var a: I8 = copy I8, I8.A",
                "var b: U8 = copy U8, U8.A",
                "var c: I16 = copy I16, I16.A",
                "var d: U16 = copy U16, U16.A",
                "var e: I32 = copy I32, I32.A",
                "var f: U32 = copy U32, U32.A",
                "var g: I64 = copy I64, I64.A",
                "var h: U64 = copy U64, U64.A",
                "var x: int8 = cast int8, a",
                "var y: uint8 = cast uint8, b",
                "var z: int16 = cast int16, c",
                "var p: uint16 = cast uint16, d",
                "var q: int32 = cast int32, e",
                "var r: uint32 = cast uint32, f",
                "var s: int64 = cast int64, g",
                "var t: uint64 = cast uint64, h",
                "_ = writeln int8, x",
                "_ = writeln uint8, y",
                "_ = writeln int16, z",
                "_ = writeln uint16, p",
                "_ = writeln int32, q",
                "_ = writeln uint32, r",
                "_ = writeln int64, s",
                "_ = writeln uint64, t",
            )},
            "-128\n255\n-32768\n65535\n-2147483648\n4294967295\n"
            "-9223372036854775808\n18446744073709551615\n", None, 0,
            spec="§3.7.1 all eight fixed-width underlying types and boundaries"),
        engine.Case(
            "TC-ENUM-RT-0007", "w64",
            {"root.tc": program(
                "enum E : uint8 then",
                "    A = 1",
                "end",
                "var src: E = copy E, E.A",
                "var dst: E = copy E, E.A",
                "unsafe then",
                "    var ps: ptr<E> = addr E, src",
                "    var pd: ptr<E> = addr E, dst",
                "    var raw: ptr<uint8> = bitcast ptr<uint8>, ps",
                "    var v: uint8 = copy uint8, 200",
                "    _ = store uint8, raw, v",
                "    _ = memmove E, pd, ps, 1",
                "    var x: E = load E, pd",
                "    var n: uint8 = cast uint8, x",
                "    _ = writeln uint8, n",
                "end",
            )},
            "200\n", None, 0,
            spec="§3.7.1 unsafe load/store/memmove preserve all bit patterns"),
        engine.Case(
            "TC-ENUM-RT-0003", "w64",
            {"root.tc": program(
                "enum E : uint8 then",
                "    A = 2",
                "    B = add uint8, E.A, 3",
                "end",
                "const K: E = E.B",
                "var e: E = copy E, K",
                "var n: uint8 = cast uint8, e",
                "_ = writeln uint8, n",
            )},
            "5\n", None, 0,
            spec="§3.7.1/§3.10 previous enumerator and const CT"),
        engine.Case(
            "TC-ENUM-RT-0004", "w64",
            {"root.tc": program(
                "enum E : int8 then",
                "    Neg = -1",
                "    Zero = 0",
                "    Pos = 1",
                "end",
                "var e: E = copy E, E.Pos",
                "_ = switch e, Lneg, Lzero, Lpos, Ldef",
                "_ = br Ldef",
                "label Lneg:",
                "_ = writeln int32, 10",
                "_ = br Ldone",
                "label Lzero:",
                "_ = writeln int32, 20",
                "_ = br Ldone",
                "label Lpos:",
                "_ = writeln int32, 30",
                "_ = br Ldone",
                "label Ldef:",
                "_ = writeln int32, 40",
                "label Ldone:",
            )},
            "20\n", None, 0,
            spec="§3.7.1 switch maps underlying value, not variant ordinal"),
        engine.Case(
            "TC-ENUM-RT-0005", "w64",
            {"root.tc": program(
                "enum E : uint8 then",
                "    A = 1",
                "end",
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
            )},
            "200\n", None, 0,
            spec="§3.7.1 all underlying bit patterns remain valid"),
        engine.Case(
            "TC-ENUM-RT-0006", "w64",
            {"root.tc": program(
                "import lib",
                "var b: lib.Box = make lib.Box, e: lib.E.A",
                "var x: lib.E = call lib.id, b.e",
                "var fp: fnptr<lib.E, lib.E> = funcaddr lib.id",
                "unsafe then",
                "    var y: lib.E = call_indirect fp, x",
                "end",
                "var g: lib.E = copy lib.E, lib.G",
                "var n: uint8 = cast uint8, x",
                "var m: uint8 = cast uint8, y",
                "var q: uint8 = cast uint8, g",
                "_ = writeln uint8, n",
                "_ = writeln uint8, m",
                "_ = writeln uint8, q",
            ),
             "lib.tc": (
                 "#lib\n"
                 "public enum E : uint8 then\n    A = 9\nend\n"
                 "public struct Box then\n    var e: E\nend\n"
                  "public static var G: E = E.A\n"
                 "public func id(x: E) E then\n    _ = return x\nend\n"
             )},
            "9\n9\n9\n", None, 0,
            spec="§3.7.1 imported enum, struct/static/fnptr and call ABI"),
    ]


def vm_suite(vm: str, base: Path) -> None:
    for case in positive_cases():
        for profile in ("w32", "aarch64-linux-user"):
            work = base / "vm" / case.case_id / profile
            work.mkdir(parents=True)
            for name, text in case.files.items():
                write(work / name, text)
            result = run_vm(vm, profile, work / "root.tc", work)
            check(result.returncode == 0 and
                  result.stdout == case.stdout.encode(),
                  f"{case.case_id} VM {profile}: {result.returncode} "
                  f"{result.stdout!r} {result.stderr!r}")

    diagnostics = {
        "empty": (program("enum E : uint8 then", "end"),
                  "TC_CE_EMPTY_ENUM", "SEM"),
        "duplicate-variant": (
            program("enum E : uint8 then", "    A", "    A", "end"),
            "TC_CE_DUPLICATE_ENUMERATOR", "SEM"),
        "underlying": (
            program("enum E : bool then", "    A", "end"),
            "TC_CE_ENUM_UNDERLYING_TYPE", "SEM"),
        "duplicate-value": (
            program("enum E : uint8 then", "    A = 1", "    B = 1", "end"),
            "TC_CE_ENUM_VALUE_RANGE", "CT"),
        "range": (
            program("enum E : uint8 then", "    A = 256", "end"),
            "TC_CE_ENUM_VALUE_RANGE", "CT"),
        "auto-overflow": (
            program("enum E : uint8 then", "    A = 255", "    B", "end"),
            "TC_CE_ENUM_VALUE_RANGE", "CT"),
        "integer-to-enum": (
            program("enum E : uint8 then", "    A", "end",
                    "var e: E = cast E, 1"),
            "TC_CE_TYPE_MISMATCH", "SEM"),
        "arithmetic": (
            program("enum E : uint8 then", "    A", "end",
                    "var e: E = add E, E.A, E.A"),
            "TC_CE_TYPE_MISMATCH", "SEM"),
        "bitcast": (
            program("enum E : uint8 then", "    A", "end",
                    "var e: E = bitcast E, 1"),
            "TC_CE_TYPE_MISMATCH", "SEM"),
        "core-io": (
            program("enum E : uint8 then", "    A", "end",
                    "_ = writeln E, E.A"),
            "TC_CE_TYPE_MISMATCH", "SEM"),
        "bare-variant": (
            program("enum E : uint8 then", "    A", "end",
                    "var e: E = copy E, A"),
            "TC_CE_UNDEFINED_NAME", "SEM"),
        "assign-variant": (
            program("enum E : uint8 then", "    A", "end",
                    "E.A = copy E, E.A"),
            "TC_CE_CONST_ASSIGNMENT", "SEM"),
        "addr-variant": (
            program("enum E : uint8 then", "    A", "end",
                    "unsafe then", "    var p: ptr<E> = addr E, E.A", "end"),
            "TC_CE_ADDR_OF_CONST", "SEM"),
        "forward": (
            program("enum E : uint8 then", "    A = E.B", "    B = 1", "end"),
            "TC_CE_UNDEFINED_NAME", "SEM"),
    }
    for name, (source, code, stage) in diagnostics.items():
        path = write(base / "diag" / f"{name}.tc", source)
        expect_diag(vm, path, code, stage, name)

    positions = {
        "empty": (program("enum E : uint8 then", "end"),
                  "TC_CE_EMPTY_ENUM", "SEM", 2, 6),
        "duplicate-variant": (
            program("enum E : uint8 then", "    A", "    A", "end"),
            "TC_CE_DUPLICATE_ENUMERATOR", "SEM", 4, 5),
        "underlying": (
            program("enum E : bool then", "    A", "end"),
            "TC_CE_ENUM_UNDERLYING_TYPE", "SEM", 2, 10),
        "duplicate-value": (
            program("enum E : uint8 then", "    A = 1", "    B = 1", "end"),
            "TC_CE_ENUM_VALUE_RANGE", "CT", 4, 5),
    }
    for name, (source, code, stage, line, column) in positions.items():
        path = write(base / "diag" / f"{name}-position.tc", source)
        expect_diag_at(vm, path, code, stage, line, column, name)

    lib = write(base / "diag" / "lib.tc", """#lib
public enum E : uint8 then
    A
    B
end
private enum H : uint8 then
    X
end
public const K: uint8 = 5
""")
    imported = write(base / "diag" / "imported.tc", """#program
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
    result = run_vm(vm, "aarch64-linux-user", imported, imported.parent)
    check(result.returncode == 0 and result.stdout == b"6\n1\n",
          f"imported enum/public const: {result.returncode} {result.stdout!r} "
          f"{result.stderr!r}")
    private = write(base / "diag" / "private.tc",
                    "#program\nimport lib\nvar h: lib.H = copy lib.H, lib.H.X\n")
    expect_diag(vm, private, "TC_CE_PRIVATE_ACCESS", "SEM", "private enum")
    leak_lib = write(base / "diag" / "leak_lib.tc", """#lib
private enum H : uint8 then
    X
end
public func f() H then
    _ = return H.X
end
""")
    leak_root = write(base / "diag" / "leak_root.tc",
                      "#program\nimport leak_lib\n")
    result = run_vm(vm, "aarch64-linux-user", leak_root, leak_root.parent,
                    static=True)
    check(result.returncode == 1 and b"TC_CE_PRIVATE_TYPE" in result.stderr,
          f"private enum in public signature: {result.stderr!r}")


def compile_asm(aot: str, profile: str, case: engine.Case, work: Path,
                output: Path) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC",
                "TMPDIR": str(TMP_ROOT)})
    argv = [aot, f"--profile={profile}", "--emit=asm",
            f"--output={output}", f"--include={work}",
            f"--ld={arm32_engine.lld_path()}", str(work / "root.tc")]
    return subprocess.run(argv, cwd=work, env=env, capture_output=True,
                          timeout=120, check=False)


def conformance_suite(base: Path) -> None:
    vm = engine.tc_vm_path()
    aot = engine.tc_aot_path()
    for case in positive_cases():
        for profile in PROFILES:
            work = base / "aot" / case.case_id / profile
            work.mkdir(parents=True)
            for name, text in case.files.items():
                write(work / name, text)
            try:
                if profile == "aarch64-linux-user":
                    vm_obs = engine.run_vm(case, work)
                    code, _out, err = engine.compile_aot(case, work)
                    elf = work / f"{case.case_id}.elf"
                    check(code == 0, f"{case.case_id} {profile} build: {err}")
                    if code != 0:
                        continue
                    aot_obs = engine.run_elf(elf, case.stdin, work / "diag.txt",
                                             work)
                else:
                    vm_obs, aot_obs, build = arm32_engine.run_case(
                        case, profile, work)
                    check(build.exit == 0,
                          f"{case.case_id} {profile} build: {build.stderr}")
                    if build.exit != 0:
                        continue
                expected = case.stdout.encode()
                check(vm_obs.stdout == expected and vm_obs.exit == 0 and
                      vm_obs.trap is None,
                      f"{case.case_id} {profile} VM: {vm_obs}")
                check(aot_obs.stdout == expected and aot_obs.exit == 0 and
                      aot_obs.trap is None,
                      f"{case.case_id} {profile} AOT: {aot_obs}")
            except (engine.CaseError, OSError, subprocess.SubprocessError) as exc:
                check(False, f"{case.case_id} {profile}: {exc}")

            first = work / "first.s"
            second = work / "second.s"
            built = compile_asm(aot, profile, case, work, first)
            check(built.returncode == 0 and first.is_file(),
                  f"{case.case_id} {profile} asm: {built.stderr!r}")
            if built.returncode == 0:
                built = compile_asm(aot, profile, case, work, second)
                check(built.returncode == 0 and second.is_file() and
                      first.read_bytes() == second.read_bytes(),
                      f"{case.case_id} {profile} asm determinism")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("vm", "conformance"),
                        default="conformance")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("vm", nargs="?", default=".tmp/build/src/driver/tc-vm")
    parser.add_argument("aot", nargs="?", default=".tmp/build/src/driver/tc-aot")
    args = parser.parse_args()
    vm = str(Path(args.vm).resolve())
    aot = str(Path(args.aot).resolve())
    os.environ["TC_VM"] = vm
    os.environ["TC_AOT"] = aot
    with tempfile.TemporaryDirectory(prefix="tc-enum-", dir=TMP_ROOT) as tmp:
        base = Path(tmp)
        if args.suite == "vm":
            vm_suite(vm, base)
        else:
            conformance_suite(base)
    if FAILS:
        print(f"enum {args.suite}: {FAILS} failure(s)")
        return 1
    print(f"enum {args.suite}: all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
