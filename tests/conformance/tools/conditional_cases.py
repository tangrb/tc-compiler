#!/usr/bin/env python3
"""TC 0.0.54 conditional-compilation VM/AOT conformance vectors."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
TMP_ROOT = ROOT / ".tmp"
sys.path.insert(0, str(ROOT / "tests"))

import toolchain  # noqa: E402
from diff import engine, arm32_engine  # noqa: E402
from tools import conditional_oracle  # noqa: E402

toolchain.install()
PROFILES = ("aarch64-linux-user", "aarch64-baremetal",
            "arm32-baremetal", "riscv32-baremetal")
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


def run(command: list[str], cwd: Path, timeout: int = 180) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC",
                "TMPDIR": str(TMP_ROOT)})
    return subprocess.run(command, cwd=cwd, env=env, capture_output=True,
                          timeout=timeout, check=False)


def condition_args(conditions: tuple[str, ...], checked: bool) -> list[str]:
    args = [f"--condition={name}" for name in conditions]
    if checked:
        args.append("--checked")
    return args


def expected_stdout(source: str, env: frozenset[str]) -> bytes:
    selection = conditional_oracle.select(source, env)
    values: list[int] = []
    for index in selection.active_lines:
        match = re.search(r"writeln int32, (-?[0-9]+)", source.splitlines()[index])
        if match:
            values.append(int(match.group(1)))
    return "".join(f"{value}\n" for value in values).encode()


def run_vm(vm: str, profile: str, source: Path, conditions: tuple[str, ...],
           checked: bool, extra: list[str] | None = None) -> subprocess.CompletedProcess:
    return run([vm, f"--profile={profile}",
                *condition_args(conditions, checked), *(extra or []), str(source)],
               source.parent)


def compile_aot(aot: str, profile: str, source: Path, output: Path,
                conditions: tuple[str, ...], checked: bool,
                extra: list[str] | None = None) -> subprocess.CompletedProcess:
    return run([aot, f"--profile={profile}", "--emit=elf",
                f"--output={output}", f"--ld={arm32_engine.lld_path()}",
                *condition_args(conditions, checked), *(extra or []), str(source)],
               source.parent)


def run_aot(profile: str, elf: Path, work: Path) -> engine.Observation:
    if profile == "aarch64-linux-user":
        return engine.run_elf(elf, b"", work / "linux.diag", work)
    if profile == "aarch64-baremetal":
        return arm32_engine.run_aarch64_baremetal_elf(elf, b"", work)
    if profile == "arm32-baremetal":
        return arm32_engine.run_arm32_elf(elf, b"", work)
    return arm32_engine.run_riscv32_elf(elf, b"", work)


def check_environment_matrix(vm: str, aot: str, base: Path) -> None:
    source_text = """#program
#if defined(TC_W64) then
_ = writeln int32, 1
#else
_ = writeln int32, 2
#end
#if defined(TC_VM) then
_ = writeln int32, 3
#else
_ = writeln int32, 4
#end
#if defined(TC_AOT) then
_ = writeln int32, 5
#end
#if defined(FOO) then
_ = writeln int32, 6
#end
#if defined(TC_CHECKED) then
_ = writeln int32, 7
#end
"""
    source = write(base / "matrix/root.tc", source_text)
    for profile in ("w32", *PROFILES):
        width = 32 if profile in ("w32", "arm32-baremetal", "riscv32-baremetal") else 64
        for checked in (False, True):
            for names in ((), ("FOO",)):
                env = conditional_oracle.environment(
                    width, "vm", checked, names=names)
                expected = expected_stdout(source_text, env)
                result = run_vm(vm, profile, source, names, checked)
                check(result.returncode == 0 and result.stdout == expected,
                      f"VM matrix {profile}/{checked}/{names}: {result.stdout!r} "
                      f"!= {expected!r}; {result.stderr!r}")
    for profile in PROFILES:
        width = 32 if profile in ("arm32-baremetal", "riscv32-baremetal") else 64
        target = ("aarch64" if profile.startswith("aarch64") else
                  "arm32" if profile.startswith("arm32") else "riscv32")
        platform = "linux-user" if profile.endswith("linux-user") else "baremetal"
        work = base / f"matrix-{profile}"
        source = write(work / "root.tc", source_text)
        for checked in (False, True):
            for names in ((), ("FOO",)):
                env = conditional_oracle.environment(
                    width, "aot", checked, target, platform, names)
                expected = expected_stdout(source_text, env)
                elf = work / f"matrix-{int(checked)}-{len(names)}.elf"
                built = compile_aot(aot, profile, source, elf, names, checked)
                check(built.returncode == 0,
                      f"AOT matrix build {profile}/{checked}/{names}: {built.stderr!r}")
                if built.returncode != 0:
                    continue
                observed = run_aot(profile, elf, work)
                check(observed.stdout == expected and observed.trap is None and
                      observed.exit == 0,
                      f"AOT matrix {profile}/{checked}/{names}: {observed.stdout!r} "
                      f"!= {expected!r}; trap={observed.trap} exit={observed.exit}")


def check_static_mode_binding(vm: str, aot: str, base: Path) -> None:
    source = write(base / "static/root.tc", """#program
#if defined(TC_STATIC) then
var x: int32 = copy int32, 1
#else
this is not valid TC
#end
""")
    for tool in (vm, aot):
        for mode in ("--syntax-only", "--sem-only", "--static-only"):
            result = run([tool, mode, str(source)], source.parent)
            check(result.returncode == 0,
                  f"{tool} {mode} did not bind TC_STATIC: {result.stderr!r}")
    imported = write(base / "static/missing.tc", "#lib\n")
    imported.unlink()
    write(source, "#program\n#if defined(TC_STATIC) then\nimport missing\n#end\n")
    result = run([aot, "--syntax-only", str(source)], source.parent)
    check(result.returncode == 0, f"AOT syntax-only followed imports: {result.stderr!r}")
    result = run([aot, "--sem-only", str(source)], source.parent)
    check(result.returncode == 1 and b"TC_CE_IMPORT_NOT_FOUND" in result.stderr,
          f"AOT sem-only skipped selected import: {result.stderr!r}")
    (source.parent / "bad.tc").mkdir()
    write(source, "#program\n#if defined(TC_STATIC) then\nimport bad\n#end\n")
    result = run([aot, "--syntax-only", str(source)], source.parent)
    check(result.returncode == 0,
          f"AOT syntax-only followed an unreadable import: {result.stderr!r}")
    result = run([aot, "--sem-only", str(source)], source.parent)
    check(result.returncode != 0,
          f"AOT sem-only did not fail closed on unreadable import: {result.stderr!r}")


def check_conditional_imports(vm: str, aot: str, base: Path) -> None:
    source_text = """#program
#if defined(FOO) then
import helper
var x: int32 = call helper.f
#else
var x: int32 = copy int32, 2
#end
_ = writeln int32, x
"""
    work = base / "imports"
    source = write(work / "root.tc", source_text)
    write(work / "lib/helper.tc",
          "#lib\npublic func f() int32 then\n_ = return 11\nend\n")
    for profile in ("aarch64-linux-user", "arm32-baremetal"):
        for names in ((), ("FOO",)):
            expected = b"11\n" if names else b"2\n"
            result = run_vm(vm, profile, source, names, False,
                            [f"--include={work / 'lib'}"])
            check(result.returncode == 0 and result.stdout == expected,
                  f"conditional import VM {profile}/{names}: {result.stdout!r} "
                  f"{result.stderr!r}")
            elf = work / f"{profile}-{len(names)}.elf"
            built = compile_aot(aot, profile, source, elf, names, False,
                                [f"--include={work / 'lib'}"])
            check(built.returncode == 0,
                  f"conditional import AOT build {profile}/{names}: {built.stderr!r}")
            if built.returncode == 0:
                observed = run_aot(profile, elf, work)
                check(observed.stdout == expected and observed.exit == 0,
                      f"conditional import AOT {profile}/{names}: {observed.stdout!r} "
                      f"{observed.stderr!r}")


def check_spans_and_debug_info(vm: str, aot: str, base: Path) -> None:
    work = base / "spans"
    source = write(work / "root.tc", """#program
#if false then
_ = writeln int32, 99
#else
_ = writeln int32, 7
#end
_ = trap
""")
    linemap = work / "line.json"
    ir = work / "root.ir"
    result = run([vm, "--static-only", f"--dump-linemap={linemap}",
                  f"--dump-ir={ir}", str(source)], work)
    check(result.returncode == 0, f"conditional static dump failed: {result.stderr!r}")
    data = json.loads(linemap.read_text(encoding="utf-8"))
    lines = [entry["line"] for entry in data["entries"]]
    check(5 in lines and 7 in lines and 3 not in lines,
          f"linemap lost physical branch positions: {lines}")
    spans = [(int(line), int(col)) for line, col in
             re.findall(r"@(\d+):(\d+)", ir.read_text(encoding="utf-8"))]
    check(any(line == 5 for line, _col in spans) and
          not any(line == 3 for line, _col in spans),
          f"IR spans include inactive branch: {spans}")

    assembly = work / "debug.s"
    result = run([aot, "--debug", "--emit=asm", f"--output={assembly}",
                  str(source)], work)
    check(result.returncode == 0, f"AOT debug assembly failed: {result.stderr!r}")
    text = assembly.read_text(encoding="utf-8")
    loc_lines = [int(value) for value in re.findall(r"\.loc[^\n]*\s(\d+)\s", text)]
    check(5 in loc_lines and 3 not in loc_lines,
          f"AOT .loc lines drifted: {loc_lines}")
    check(re.search(r'\.Lsource_file_0:\s*\.asciz "root\.tc"', text) is not None,
          "AOT source-file table lost original root identity")

    elf = work / "debug.elf"
    result = compile_aot(aot, "aarch64-linux-user", source, elf, (), False,
                         ["--debug"])
    check(result.returncode == 0, f"AOT debug ELF failed: {result.stderr!r}")
    if result.returncode == 0:
        dumped = run([toolchain.which("llvm-dwarfdump"), "--debug-line", str(elf)],
                     work)
        check(dumped.returncode == 0 and b"root.tc" in dumped.stdout,
              f"DWARF lost original source identity: {dumped.stderr!r}")


def check_determinism(vm: str, aot: str, base: Path) -> None:
    work = base / "determinism"
    source = write(work / "root.tc", """#program
#if A or B then
_ = writeln int32, 1
#else
_ = writeln int32, 2
#end
""")
    outputs: list[bytes] = []
    for index, names in enumerate((("A", "B"), ("B", "A", "A"))):
        assembly = work / f"out{index}.s"
        result = run([aot, "--emit=asm", f"--output={assembly}",
                      *condition_args(names, False), str(source)], work)
        check(result.returncode == 0, f"determinism build failed: {result.stderr!r}")
        outputs.append(assembly.read_bytes())
    check(outputs[0] == outputs[1],
          "condition order or duplicates changed deterministic assembly")
    first = run_vm(vm, "w32", source, ("A", "B"), False,
                   ["--static-only", f"--dump-ir={work / 'first.ir'}"])
    second = run_vm(vm, "w32", source, ("B", "A", "A"), False,
                    ["--static-only", f"--dump-ir={work / 'second.ir'}"])
    check(first.returncode == second.returncode == 0 and
          (work / "first.ir").read_bytes() == (work / "second.ir").read_bytes(),
          "condition order or duplicates changed finalized IR")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("vm", nargs="?", default=".tmp/build/src/driver/tc-vm")
    parser.add_argument("aot", nargs="?", default=".tmp/build/src/driver/tc-aot")
    args = parser.parse_args()
    vm = str(Path(args.vm).resolve())
    aot = str(Path(args.aot).resolve())
    with tempfile.TemporaryDirectory(prefix="tc-conditional-conformance-",
                                     dir=TMP_ROOT) as tmp:
        base = Path(tmp)
        check_environment_matrix(vm, aot, base)
        check_static_mode_binding(vm, aot, base)
        check_conditional_imports(vm, aot, base)
        check_spans_and_debug_info(vm, aot, base)
        check_determinism(vm, aot, base)
    if FAILS:
        print(f"conformance.conditional: {FAILS} failure(s)")
        return 1
    print("conformance.conditional: all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
