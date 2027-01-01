#!/usr/bin/env python3
"""End-to-end G17c condition-input, import and driver checks."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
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


def project(root: Path, conditions: list[str] | None = None,
            version: int = 2, profile: str = "aarch64-linux-user") -> Path:
    lines = [f"tc-project {version}", f'name = "{root.name}"',
             ('source = "src"' if version == 2 else 'include = "src"'),
             f'profile = "{profile}"']
    lines.extend(f'condition = "{name}"' for name in (conditions or []))
    write(root / "tc.project", "\n".join(lines) + "\n")
    return root


def run(tool: str, args: list[str], cwd: Path,
        extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC",
                "TMPDIR": str(TMP_ROOT)})
    if extra_env:
        env.update(extra_env)
    return subprocess.run([tool, *args], cwd=cwd, env=env, capture_output=True,
                          timeout=60, check=False)


def library(value: int) -> str:
    return ("#lib\npublic func f() int32 then\n"
            f"_ = return {value}\nend\n")


def check_manifest_and_cli(vm: str, base: Path) -> None:
    root = project(base / "inputs", ["FOO", "FOO"])
    main = write(root / "src/main.tc", """#program
#if FOO then
_ = writeln int32, 1
#else
_ = writeln int32, 2
#end
""")
    result = run(vm, [str(main)], base)
    check(result.returncode == 0 and result.stdout == b"1\n",
          f"manifest conditions are repeatable and idempotent: {result.stderr!r}")
    result = run(vm, ["--condition=BAR", "--condition=FOO", str(main)], base)
    check(result.returncode == 0 and result.stdout == b"1\n",
          f"CLI and manifest names form a union: {result.stderr!r}")

    root = project(base / "v1", ["FOO"], version=1)
    main = write(root / "src/main.tc", "#program\n")
    result = run(vm, [str(main)], base)
    check(result.returncode == 2 and b"condition requires tc-project 2" in result.stderr,
          f"v1 condition is a usage error: {result.stderr!r}")

    root = project(base / "invalid")
    main = write(root / "src/main.tc", "#program\n")
    for name in ("", "_", "2bad", "bad-name", "TC_W64", "x" * 16385):
        write(root / "tc.project", "\n".join([
            "tc-project 2", f'name = "{root.name}"', 'source = "src"',
            f'condition = "{name}"', 'profile = "aarch64-linux-user"']) + "\n")
        result = run(vm, [str(main)], base)
        check(result.returncode == 2, f"invalid manifest condition {name[:20]!r} accepted")
    write(root / "tc.project", "\n".join([
        "tc-project 2", f'name = "{root.name}"', 'source = "src"',
        f'condition = "{"x" * 16384}"', 'profile = "aarch64-linux-user"']) + "\n")
    result = run(vm, [str(main)], base)
    check(result.returncode == 0, f"16384-byte condition rejected: {result.stderr!r}")

    write(root / "tc.project", "\n".join([
        "tc-project 2", f'name = "{root.name}"', 'source = "src"',
        'profile = "aarch64-linux-user"']) + "\n")

    for args in (["--condition=", str(main)], ["--condition", "FOO", str(main)],
                 ["--condition=TC_W64", str(main)]):
        result = run(vm, args, base)
        check(result.returncode == 2, f"invalid CLI condition form accepted: {args!r}")
    many = [f"--condition=C{i}" for i in range(256)]
    result = run(vm, [*many, str(main)], base)
    check(result.returncode == 0, f"256 CLI conditions rejected: {result.stderr!r}")
    result = run(vm, [*many, "--condition=C0", str(main)], base)
    check(result.returncode == 0,
          f"duplicate CLI conditions were not idempotent: {result.stderr!r}")
    result = run(vm, [*many, "--condition=C256", str(main)], base)
    check(result.returncode == 2, "257 CLI conditions accepted")

    write(root / "tc.project", "\n".join([
        "tc-project 2", f'name = "{root.name}"', 'source = "src"',
        *[f'condition = "C{i}"' for i in range(256)],
        'profile = "aarch64-linux-user"']) + "\n")
    result = run(vm, [str(main)], base)
    check(result.returncode == 0, f"256 manifest conditions rejected: {result.stderr!r}")
    write(root / "tc.project", "\n".join([
        "tc-project 2", f'name = "{root.name}"', 'source = "src"',
        *[f'condition = "C{i}"' for i in range(256)], 'condition = "C0"',
        'profile = "aarch64-linux-user"']) + "\n")
    result = run(vm, [str(main)], base)
    check(result.returncode == 0,
          f"duplicate manifest conditions were not idempotent: {result.stderr!r}")
    write(root / "tc.project", "\n".join([
        "tc-project 2", f'name = "{root.name}"', 'source = "src"',
        *[f'condition = "C{i}"' for i in range(257)],
        'profile = "aarch64-linux-user"']) + "\n")
    result = run(vm, [str(main)], base)
    check(result.returncode == 2, "257 manifest conditions accepted")


def check_environment_modes(vm: str, aot: str, base: Path) -> None:
    root = project(base / "env")
    main = write(root / "src/main.tc", """#program
#if TC_W64 then
_ = writeln int32, 1
#else
_ = writeln int32, 2
#end
#if defined(TC_VM) then
_ = writeln int32, 3
#end
#if defined(TC_AOT) then
_ = writeln int32, 4
#end
#if defined(TC_CHECKED) then
_ = writeln int32, 5
#end
""")
    result = run(vm, [str(main)], base)
    check(result.returncode == 0 and result.stdout == b"1\n3\n",
          f"VM environment truth table: {result.stdout!r} {result.stderr!r}")
    result = run(vm, ["--checked", str(main)], base)
    check(result.returncode == 0 and result.stdout == b"1\n3\n5\n",
          f"checked environment truth table: {result.stdout!r} {result.stderr!r}")
    result = run(aot, ["--emit=asm", f"--output={base / 'env.s'}", str(main)], base)
    check(result.returncode == 0, f"AOT conditional compile failed: {result.stderr!r}")

    host = write(root / "src/host.tc", """#program
#if defined(FOO) then
_ = writeln int32, 1
#else
_ = writeln int32, 2
#end
""")
    result = run(vm, [str(host)], base, {"FOO": "1", "TC_W64": "1"})
    check(result.returncode == 0 and result.stdout == b"2\n",
          f"host environment leaked into E: {result.stdout!r} {result.stderr!r}")


def check_conditional_imports(vm: str, aot: str, base: Path) -> None:
    root = project(base / "imports")
    write(root / "src/a/b.tc", library(7))
    write(root / "src/cycle.tc", "#lib\nimport main\n")
    main = write(root / "src/main.tc", """#program
#if false then
import missing
import cycle
import a.b
import a.b
#else
import a.b
var x: int32 = call a.b.f
_ = writeln int32, x
#end
""")
    result = run(vm, [str(main)], base)
    check(result.returncode == 0 and result.stdout == b"7\n",
          f"inactive imports leaked into discovery: {result.stderr!r}")

    inactive = write(root / "src/inactive.tc", library(9))
    before = inactive.read_bytes()
    output = inactive
    result = run(aot, ["--emit=asm", f"--output={output}", str(main)], base)
    check(result.returncode == 0,
          f"inactive import was treated as an input alias: {result.stderr!r}")
    check(inactive.read_bytes() != before,
          "AOT did not publish to the inactive non-input path")

    active = write(root / "src/active.tc", library(11))
    before = active.read_bytes()
    write(root / "src/main.tc", "#program\nimport active\n")
    result = run(aot, ["--emit=asm", f"--output={active}", str(main)], base)
    check(result.returncode == 2 and active.read_bytes() == before,
          f"active import alias was not protected: {result.stderr!r}")


def check_test_runner(tc: str, base: Path) -> None:
    root = project(base / "runner", ["FOO"])
    write(root / "tests/smoke/main.tc", """#program
#if FOO then
_ = writeln int32, 7
#else
import missing
_ = writeln int32, 2
#end
""")
    write(root / "tests/smoke/stdout.bin", b"7\n")
    result = run(tc, ["--test"], root)
    check(result.returncode == 0 and b"1 passed, 0 failed\n" in result.stdout,
          f"tc --test did not forward manifest conditions: {result.stderr!r}")
    result = run(tc, ["--test", "--condition=BAR"], root)
    check(result.returncode == 0 and b"1 passed, 0 failed\n" in result.stdout,
          f"tc --test CLI union failed: {result.stderr!r}")
    result = run(tc, ["--test", "--condition=TC_W64"], root)
    check(result.returncode == 2, "tc --test accepted reserved condition prefix")

    mode_root = project(base / "runner-mode", ["FOO"])
    write(mode_root / "tests/smoke/main.tc", """#program
#if defined(TC_VM) then
#if FOO then
_ = writeln int32, 7
#else
import missing
_ = writeln int32, 2
#end
#else
this is not valid TC
#end
""")
    write(mode_root / "tests/smoke/stdout.bin", b"7\n")
    result = run(tc, ["--test"], mode_root)
    check(result.returncode == 0 and b"1 passed, 0 failed\n" in result.stdout,
          f"tc --test preflight did not bind TC_VM: {result.stderr!r}")


def check_diagnostics_and_determinism(vm: str, base: Path) -> None:
    root = project(base / "diag")
    main = write(root / "src/main.tc", """#program
#if true then
var x: int32 = copy int32, 1
#end
#if MISSING then
var y: int32 = copy int32, 2
#end
""")
    result = run(vm, ["--static-only", "--diag-format=json", str(main)], base)
    try:
        payload = json.loads(result.stderr.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = {}
    check(result.returncode == 1 and payload.get("code") == "TC_CE_COND_UNKNOWN_NAME",
          f"conditional diagnostic JSON code: {payload}")
    check(payload.get("file") == "src/main.tc" and payload.get("line") == 5 and
          payload.get("col") == 5 and payload.get("stage") == "SYN",
          f"conditional diagnostic JSON position: {payload}")

    ordered = write(root / "src/ordered.tc", """#program
#if A or B then
_ = writeln int32, 1
#else
_ = writeln int32, 2
#end
""")
    first = run(vm, ["--condition=A", "--condition=B", str(ordered)], base)
    second = run(vm, ["--condition=B", "--condition=A", "--condition=A", str(ordered)], base)
    check(first.returncode == second.returncode == 0 and first.stdout == second.stdout == b"1\n",
          "condition order or duplicates changed selection")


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
    with tempfile.TemporaryDirectory(prefix="tc-conditional-project-", dir=TMP_ROOT) as tmp:
        base = Path(tmp)
        check_manifest_and_cli(vm, base)
        check_environment_modes(vm, aot, base)
        check_conditional_imports(vm, aot, base)
        check_test_runner(tc, base)
        check_diagnostics_and_determinism(vm, base)
    if FAILS:
        print(f"project.conditional: {FAILS} failure(s)")
        return 1
    print("project.conditional: all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
