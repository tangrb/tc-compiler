#!/usr/bin/env python3
"""End-to-end G17a project, driver and package-model checks."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TMP_ROOT = ROOT / ".tmp"
FAILS = 0


def check(condition: bool, message: str) -> None:
    global FAILS
    if not condition:
        print(f"FAIL: {message}")
        FAILS += 1


def write(path: Path, data: str | bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data, encoding="utf-8")
    return path


def project(root: Path, sources: list[str] | None = None,
            includes: list[str] | None = None, version: int = 2) -> Path:
    lines = [f"tc-project {version}", f'name = "{root.name}"']
    if sources is not None:
        lines.extend(f'source = "{value}"' for value in sources)
    if includes is not None:
        lines.extend(f'include = "{value}"' for value in includes)
    lines.append('profile = "aarch64-linux-user"')
    write(root / "tc.project", "\n".join(lines) + "\n")
    return root


def run(tool: str, args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "TMPDIR": str(TMP_ROOT)})
    return subprocess.run([tool, *args], cwd=cwd, env=env, capture_output=True,
                          timeout=30, check=False)


def library(value: int) -> str:
    return ("#lib\npublic func f() int32 then\n"
            f"_ = return {value}\nend\n")


def check_source_order(vm: str, base: Path) -> None:
    root = project(base / "order", ["first", "second"])
    main = write(root / "src/main.tc",
                 "#program\nimport a.b\nvar x: int32 = call a.b.f\n"
                 "_ = writeln int32, x\n")
    first = write(root / "first/a/b.tc", library(11))
    second = write(root / "second/a/b.tc", library(22))
    cli = write(base / "cli/a/b.tc", library(33))

    result = run(vm, [str(main)], base)
    check(result.returncode == 0 and result.stdout == b"11\n",
          f"manifest source order wins: {result.stderr!r}")
    first.unlink()
    result = run(vm, [str(main)], base)
    check(result.returncode == 0 and result.stdout == b"22\n",
          f"second manifest source is next: {result.stderr!r}")
    second.unlink()
    result = run(vm, ["--source=cli", str(main)], base)
    check(result.returncode == 0 and result.stdout == b"33\n",
          f"CLI source is caller-cwd relative and last: {result.stderr!r}")

    bare = base / "bare"
    bare_main = write(bare / "main.tc",
                      "#program\nimport a.b\nvar x: int32 = call a.b.f\n"
                      "_ = writeln int32, x\n")
    result = run(vm, [str(bare_main)], base)
    check(result.returncode == 1 and b"TC_CE_IMPORT_NOT_FOUND" in result.stderr,
          "no-manifest dotted import has no implicit src root")
    result = run(vm, [f"--source={cli.parent.parent}", str(bare_main)], base)
    check(result.returncode == 0 and result.stdout == b"33\n",
          "no-manifest CLI source enables dotted import")


def check_shared_prefix_and_paths(vm: str, base: Path) -> None:
    root = project(base / "prefix", ["src"])
    write(root / "src/a/b.tc", library(11))
    write(root / "src/a/c.tc", library(22))
    write(root / "src/a/b/c.tc", library(33))
    main = write(root / "src/main.tc", """#program
import a.b
import a.c
import a.b.c
var x: int32 = call a.b.f
var y: int32 = call a.c.f
var z: int32 = call a.b.c.f
_ = writeln int32, x
_ = writeln int32, y
_ = writeln int32, z
""")
    result = run(vm, [str(main)], base)
    check(result.returncode == 0 and result.stdout == b"11\n22\n33\n",
          f"shared and longest import prefixes: {result.stderr!r}")

    write(root / "src/types/item.tc", """#lib
public struct S then
    readonly x: int32
end
public const K: int32 = 7
""")
    typed = write(root / "src/main.tc", """#program
import types.item
var s: types.item.S = make types.item.S, x: 5
var k: int32 = copy int32, types.item.K
_ = writeln int32, k
""")
    result = run(vm, [str(typed)], base)
    check(result.returncode == 0 and result.stdout == b"7\n",
          f"dotted type and const paths: {result.stderr!r}")


def check_v1_compatibility_and_budget(vm: str, base: Path) -> None:
    root = project(base / "v1", includes=["src"], version=1)
    write(root / "src/a/b.tc", library(44))
    main = write(root / "src/main.tc",
                 "#program\nimport a.b\nvar x: int32 = call a.b.f\n"
                 "_ = writeln int32, x\n")
    result = run(vm, [str(main)], base)
    check(result.returncode == 0 and result.stdout == b"44\n",
          f"v1 dotted import activates default src: {result.stderr!r}")

    root = project(base / "budget", sources=[f"s{i}" for i in range(16)],
                   includes=[f"i{i}" for i in range(16)])
    main = write(root / "main.tc", "#program\n")
    result = run(vm, [str(main)], base)
    check(result.returncode == 0, "32 shared source/include roots accepted")
    write(root / "tc.project", "\n".join(
        ["tc-project 2", 'name = "budget"'] +
        [f'source = "s{i}"' for i in range(17)] +
        [f'include = "i{i}"' for i in range(16)] +
        ['profile = "aarch64-linux-user"']) + "\n")
    result = run(vm, [str(main)], base)
    check(result.returncode == 2, "33 shared source/include roots rejected")


def check_test_runner(tc: str, base: Path) -> None:
    root = project(base / "runner", ["src"])
    write(root / "src/pkg/util.tc", library(41))
    write(root / "tests/smoke/local/helper.tc", library(42))
    write(root / "tests/smoke/main.tc", """#program
import pkg.util
import local.helper
var x: int32 = call pkg.util.f
var y: int32 = call local.helper.f
_ = writeln int32, x
_ = writeln int32, y
""")
    write(root / "tests/smoke/stdout.bin", b"41\n42\n")
    result = run(tc, ["--test"], root)
    check(result.returncode == 0 and b"1 passed, 0 failed\n" in result.stdout,
          f"tc --test source roots include test directory last: {result.stderr!r}")


def check_aot_prescan(aot: str, base: Path) -> None:
    root = project(base / "aot", ["src"])
    imported = write(root / "src/a/b.tc", library(55))
    main = write(root / "src/main.tc",
                 "#program\nimport a.b\nvar x: int32 =\n")
    before = imported.read_bytes()
    result = run(aot, ["--emit=asm", f"--output={imported}", str(main)], base)
    check(result.returncode == 2 and imported.read_bytes() == before,
          f"AOT failure prescan protects dotted import output alias: {result.stderr!r}")


def check_diagnostics_and_stdlib(vm: str, base: Path) -> None:
    root = project(base / "diag", ["src"])
    main = write(root / "src/main.tc", "#program\nimport a.missing\n")
    result = run(vm, ["--sem-only", "--diag-format=json", str(main)], base)
    try:
        payload = json.loads(result.stderr.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = {}
    check(result.returncode == 1 and payload.get("code") == "TC_CE_IMPORT_NOT_FOUND",
          "dotted import diagnostic code is stable")
    check(payload.get("file") == "src/main.tc" and payload.get("col") == 10,
          f"dotted import diagnostic uses final component and display path: {payload}")

    write(root / "src/std/mem.tc", library(99))
    main = write(root / "src/main.tc", "#program\nimport std.mem\n")
    result = run(vm, ["--sem-only", str(main)], base)
    check(result.returncode == 1 and b"TC_CE_IMPORT_NOT_FOUND" in result.stderr,
          "user std path cannot shadow private stdlib root")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("vm", nargs="?", default=".tmp/build/src/driver/tc-vm")
    parser.add_argument("aot", nargs="?", default=".tmp/build/src/driver/tc-aot")
    parser.add_argument("tc", nargs="?", default=".tmp/build/src/driver/tc")
    args = parser.parse_args()
    vm = str(Path(args.vm).resolve())
    aot = str(Path(args.aot).resolve())
    tc = str(Path(args.tc).resolve())
    with tempfile.TemporaryDirectory(prefix="tc-module-path-", dir=TMP_ROOT) as tmp:
        base = Path(tmp)
        check_source_order(vm, base)
        check_shared_prefix_and_paths(vm, base)
        check_v1_compatibility_and_budget(vm, base)
        check_test_runner(tc, base)
        check_aot_prescan(aot, base)
        check_diagnostics_and_stdlib(vm, base)
    if FAILS:
        print(f"project.module_path: {FAILS} failure(s)")
        return 1
    print("project.module_path: all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
