#!/usr/bin/env python3
"""G17a module-path semantic conformance across VM and AOT profiles."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
TMP_ROOT = ROOT / ".tmp"
FAILS = 0


def check(condition: bool, message: str) -> None:
    global FAILS
    if not condition:
        print(f"FAIL: {message}")
        FAILS += 1


def write(path: Path, data: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")
    return path


def project(root: Path) -> Path:
    write(root / "tc.project",
          'tc-project 2\nname = "module-conformance"\nsource = "src"\n'
          'profile = "aarch64-linux-user"\n')
    return root


def run(tool: str, args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "TMPDIR": str(TMP_ROOT)})
    return subprocess.run([tool, *args], cwd=cwd, env=env, capture_output=True,
                          timeout=60, check=False)


def expect_diag(vm: str, source: Path, code: str, line: int, col: int,
                label: str, display: str | None = None,
                stage: str = "IMPORT") -> None:
    result = run(vm, ["--sem-only", str(source)], source.parent)
    check(result.returncode == 1 and code.encode() in result.stderr,
          f"{label}: expected {code}, got {result.returncode} {result.stderr!r}")
    prefix = f"{display or source.name}:{line}:{col}: error[{stage}]: {code}".encode()
    check(result.stderr.startswith(prefix),
          f"{label}: expected primary {prefix!r}, got {result.stderr!r}")


def positive_paths(vm: str, aot: str, base: Path) -> None:
    root = project(base / "positive")
    write(root / "src/a/b.tc", """#lib
public struct S then
    readonly x: int32
end
public const K: int32 = 9
public func f() int32 then
    _ = return 11
end
""")
    write(root / "src/a/c.tc", """#lib
public func f() int32 then
    _ = return 22
end
""")
    write(root / "src/a/b/c.tc", """#lib
public func f() int32 then
    _ = return 33
end
""")
    source = write(root / "src/main.tc", """#program
import a.b
import a.c
import a.b.c
var s: a.b.S = make a.b.S, x: 1
var x: int32 = call a.b.f
var y: int32 = call a.c.f
var z: int32 = call a.b.c.f
var k: int32 = copy int32, a.b.K
_ = writeln int32, x
_ = writeln int32, y
_ = writeln int32, z
_ = writeln int32, k
""")
    for profile in ("w32", "aarch64-linux-user"):
        result = run(vm, [f"--profile={profile}", str(source)], base)
        check(result.returncode == 0 and result.stdout == b"11\n22\n33\n9\n",
              f"positive paths {profile}: {result.stderr!r}")
    for profile in ("aarch64-linux-user", "aarch64-baremetal",
                    "arm32-baremetal", "riscv32-baremetal"):
        output = base / f"positive-{profile}.s"
        result = run(aot, [f"--profile={profile}", "--emit=asm",
                           f"--output={output}", str(source)], base)
        check(result.returncode == 0 and output.is_file() and output.stat().st_size > 0,
              f"positive paths AOT {profile}: {result.stderr!r}")


def prefix_and_value_rules(vm: str, base: Path) -> None:
    root = project(base / "prefix-rules")
    write(root / "src/a/b.tc", "#lib\npublic func f() int32 then\n_ = return 1\nend\n")

    conflict = write(root / "src/main.tc",
                     "#program\nimport a.b\nvar a: int32 = copy int32, 0\n")
    expect_diag(vm, conflict, "TC_CE_IMPORT_NAME_CONFLICT", 2, 8,
                "import first component conflicts with local", "src/main.tc")

    prefix_value = write(root / "src/main.tc",
                         "#program\nimport a.b\nvar x: int32 = copy int32, a.b\n")
    expect_diag(vm, prefix_value, "TC_CE_TYPE_MISMATCH", 3, 28,
                "module prefix is not a value", "src/main.tc", "SEM")

    duplicate = write(root / "src/main.tc",
                      "#program\nimport a.b\nimport a.b\n")
    expect_diag(vm, duplicate, "TC_CE_DUPLICATE_IMPORT", 3, 10,
                "duplicate dotted import anchors final component", "src/main.tc")

    private = write(root / "src/a/b.tc",
                    "#lib\nprivate func f() int32 then\n_ = return 1\nend\n")
    access = write(root / "src/main.tc",
                   "#program\nimport a.b\nvar x: int32 = call a.b.f\n")
    expect_diag(vm, access, "TC_CE_PRIVATE_ACCESS", 3, 25,
                "private imported member", "src/main.tc", "SEM")


def graph_rules(vm: str, base: Path) -> None:
    root = project(base / "graph")
    write(root / "src/a/b.tc", "#lib\nimport a.c\npublic func f() int32 then\n_ = return 1\nend\n")
    write(root / "src/a/c.tc", "#lib\nimport a.b\n")
    circular = write(root / "src/main.tc", "#program\nimport a.b\n")
    expect_diag(vm, circular, "TC_CE_CIRCULAR_IMPORT", 2, 10,
                "circular dotted import", "src/a/b.tc")

    write(root / "src/a/c.tc", "#lib\npublic func g() int32 then\n_ = return 2\nend\n")
    transitive = write(root / "src/main.tc",
                       "#program\nimport a.b\nvar x: int32 = call a.c.g\n")
    result = run(vm, ["--sem-only", str(transitive)], base)
    check(result.returncode == 1 and b"TC_CE_UNDEFINED_FUNCTION" in result.stderr,
          f"transitive import is not visible: {result.stderr!r}")

    write(root / "src/program.tc", "#program\n")
    not_lib = write(root / "src/main.tc", "#program\nimport program\n")
    expect_diag(vm, not_lib, "TC_CE_IMPORT_NOT_LIB", 2, 8,
                "program import target rejected", "src/main.tc")

    write(root / "src/std.tc", "#lib\npublic const K: int32 = 1\n")
    explicit_std = write(root / "src/main.tc", "#program\nimport std\n")
    expect_diag(vm, explicit_std, "TC_CE_IMPORT_NOT_FOUND", 2, 8,
                "explicit std does not fall back to user root", "src/main.tc")

    local_std = write(root / "src/main.tc",
                      "#program\nvar std: int32 = copy int32, 3\n_ = writeln int32, std\n")
    result = run(vm, [str(local_std)], base)
    check(result.returncode == 0 and result.stdout == b"3\n",
          f"ordinary local std identifier remains legal: {result.stderr!r}")


def observed_candidate_failure(vm: str, base: Path) -> None:
    root = project(base / "observed")
    (root / "first/a").mkdir(parents=True)
    (root / "first/a/b.tc").mkdir()
    (root / "second/a").mkdir(parents=True)
    write(root / "second/a/b.tc", "#lib\npublic const K: int32 = 1\n")
    source = write(root / "src/main.tc", "#program\nimport a.b\n")
    write(root / "tc.project",
          'tc-project 2\nname = "observed"\nsource = "first"\nsource = "second"\n'
          'profile = "aarch64-linux-user"\n')
    result = run(vm, ["--sem-only", str(source)], base)
    check(result.returncode == 70 and b"first/a/b.tc" in result.stderr,
          f"observed illegal candidate fails closed without fallback: {result.stderr!r}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("vm", nargs="?", default=".tmp/build/src/driver/tc-vm")
    parser.add_argument("aot", nargs="?", default=".tmp/build/src/driver/tc-aot")
    args = parser.parse_args()
    vm = str(Path(args.vm).resolve())
    aot = str(Path(args.aot).resolve())
    with tempfile.TemporaryDirectory(prefix="tc-module-conformance-", dir=TMP_ROOT) as tmp:
        base = Path(tmp)
        positive_paths(vm, aot, base)
        prefix_and_value_rules(vm, base)
        graph_rules(vm, base)
        observed_candidate_failure(vm, base)
    if FAILS:
        print(f"conformance.module_path: {FAILS} failure(s)")
        return 1
    print("conformance.module_path: all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
