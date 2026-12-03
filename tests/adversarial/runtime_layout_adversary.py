#!/usr/bin/env python3
"""Fail-closed and mutation checks for the 0.0.48 M1 link layout."""

from __future__ import annotations

import argparse
import hashlib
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
sys.path.insert(0, str(ROOT / "tests" / "tools"))
import toolchain  # noqa: E402
import runtime_layout_test as layout  # noqa: E402
import runtime_size_baseline as baseline  # noqa: E402

toolchain.install()


def expect_failure(label: str, function) -> None:
    try:
        function()
    except Exception:
        return
    raise AssertionError(f"{label}: malformed input or mutant was accepted")


def valid_link_args(profile: str) -> list[str]:
    args = ["ld.lld", "-m", "elf", "-static", "-nostdlib"]
    if profile == "riscv32-baremetal":
        args.append("--no-relax")
    return args + ["--icf=none", "--gc-sections", "-z", "max-page-size=4096"]


def unit_checks(root: Path) -> int:
    checks = 0
    valid_info = {"load_segments": [{"offset": 0, "file_size": 4, "align": 4096}]}
    checks += 1
    baseline.validate_b1_elf(valid_info, "valid-b1")
    checks += 1
    expect_failure("B1 without PT_LOAD",
                   lambda: baseline.validate_b1_elf(
                       {**valid_info, "load_segments": []}, "no-load"))
    checks += 1
    expect_failure("B1 with non-4 KiB PT_LOAD",
                   lambda: baseline.validate_b1_elf(
                       {**valid_info, "load_segments": [
                           {"offset": 0, "file_size": 4, "align": 8192}]},
                       "bad-align"))
    for profile in layout.PROFILES:
        args = valid_link_args(profile)
        checks += 1
        layout.check_link_args(args, profile)
        for required in ("--icf=none", "--gc-sections", "max-page-size=4096"):
            broken = [item for item in args if item != required]
            if required == "max-page-size=4096":
                broken = [item for item in broken if item != "-z"]
            checks += 1
            expect_failure(f"{profile}: missing {required}",
                           lambda broken=broken, profile=profile:
                           layout.check_link_args(broken, profile))
        checks += 1
        expect_failure(f"{profile}: gc before icf",
                       lambda: layout.check_link_args(
                           ["--gc-sections", "--icf=none", "-z",
                            "max-page-size=4096"], profile))
        checks += 1
        expect_failure(f"{profile}: max-page-size without -z",
                       lambda: layout.check_link_args(
                           ["--icf=none", "--gc-sections",
                            "max-page-size=4096"], profile))
        checks += 1
        expect_failure(f"{profile}: max-page-size at argument zero",
                       lambda: layout.check_link_args(
                           ["max-page-size=4096", "--icf=none", "--gc-sections"],
                           profile))
    checks += 1
    expect_failure("riscv32 without --no-relax",
                   lambda: layout.check_link_args(
                       ["--icf=none", "--gc-sections", "-z",
                        "max-page-size=4096"], "riscv32-baremetal"))

    source = root / "source"
    for profile, script in layout.SCRIPT_NAMES.items():
        destination = source / "src" / "backend" / script.removesuffix(".ld")
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "src" / "backend" / script.removesuffix(".ld") /
                     "link.ld", destination / "link.ld")
    checks += 1
    layout.check_linker_scripts(source)
    script = source / "src" / "backend" / "aarch64" / "link.ld"
    original = script.read_text(encoding="utf-8")
    for required in ("ENTRY(_start)", "KEEP(*(.text._start))",
                     "KEEP(*(.text.tc_main))", ". = ALIGN(0x1000);"):
        script.write_text(original.replace(required, "", 1), encoding="utf-8")
        checks += 1
        expect_failure(f"linker script missing {required}",
                       lambda: layout.check_linker_scripts(source))
    script.write_text(original, encoding="utf-8")
    arm = source / "src" / "backend" / "arm32" / "link.ld"
    arm_original = arm.read_text(encoding="utf-8")
    arm.write_text(arm_original.replace("KEEP(*(.vectors))", "*(.vectors)", 1),
                   encoding="utf-8")
    checks += 1
    expect_failure("ARM32 vectors not kept",
                   lambda: layout.check_linker_scripts(source))
    arm.write_text(arm_original, encoding="utf-8")

    map_path = root / "sample.map"
    map_path.write_text(
        "40000000 40000000 10 .text\n"
        "40000000 40000000 10 /dev/fd/3(runtime.o):(.text)\n"
        "40000010 40000010 4 /dev/fd/3(layout_unused.o):(.data)\n",
        encoding="ascii")
    checks += 1
    assert layout.mapped_members(map_path) == {"runtime.o", "layout_unused.o"}
    checks += 1
    expect_failure("missing link map", lambda: layout.mapped_members(root / "missing.map"))

    fake_nm = root / "fake-nm"
    fake_nm.write_text("#!/bin/sh\nprintf '00000001 T _start\\n00000002 T _start\\n'\n",
                       encoding="ascii")
    fake_nm.chmod(0o755)
    checks += 1
    expect_failure("ambiguous required symbol",
                   lambda: layout.defined_symbols(root / "dummy.elf", str(fake_nm)))
    fake_nm.write_text("#!/bin/sh\nprintf 'not-an-address T _start\\n'\n",
                       encoding="ascii")
    checks += 1
    expect_failure("malformed nm output",
                   lambda: layout.defined_symbols(root / "dummy.elf", str(fake_nm)))
    fake_nm.write_text(
        "#!/bin/sh\nprintf '00000001 T _start\\n00000002 a .L_local\\n00000003 a .L_local\\n'\n",
        encoding="ascii")
    checks += 1
    assert layout.defined_symbols(root / "dummy.elf", str(fake_nm))["_start"] == 1

    info = {
        "entry": 0x1001,
        "load_segments": [{"offset": 0x1000, "file_size": 4, "align": 4096}],
        "sections": {
            ".text": {"address": 0x1000},
            ".rodata": {"address": 0x2000},
            ".data": {"address": 0x100000},
            ".bss": {"address": 0x101000},
            ".vectors": {"address": 0, "size": 8},
        },
    }
    symbols = {"_start": 0x1000, "tc_main": 0x1000,
               "__tc_code_start": 0x1000, "__tc_code_end": 0x3000,
               "__tc_static_region": 0x100000, "__tc_stack_top": 0x400000}
    checks += 1
    layout.check_elf_contract(info, symbols, "arm32-baremetal", "valid")
    checks += 1
    expect_failure("wrong ELF entry",
                   lambda: layout.check_elf_contract(
                       {**info, "entry": 0x1000}, symbols, "arm32-baremetal", "entry"))
    checks += 1
    expect_failure("wrong code anchor",
                   lambda: layout.check_elf_contract(
                       info, {**symbols, "__tc_code_start": 0x2000},
                       "arm32-baremetal", "code-anchor"))
    checks += 1
    expect_failure("wrong stack anchor",
                   lambda: layout.check_elf_contract(
                       info, {**symbols, "__tc_stack_top": 0x500000},
                       "arm32-baremetal", "stack-anchor"))
    checks += 1
    expect_failure("misaligned output section",
                   lambda: layout.check_elf_contract(
                       {**info, "sections": {**info["sections"],
                                            ".rodata": {"address": 0x2001}}},
                       symbols, "arm32-baremetal", "section"))
    checks += 1
    expect_failure("bad ARM32 vectors",
                   lambda: layout.check_elf_contract(
                       {**info, "sections": {**info["sections"],
                                            ".vectors": {"address": 0, "size": 4}}},
                       symbols, "arm32-baremetal", "vectors"))
    return checks


MUTANTS = [
    {
        "name": "drop-gc-sections",
        "file": "src/driver/aot_driver.c",
        "old": '        argv[argument_index++] = "--gc-sections";\n',
        "new": "",
        "target": "tc-aot",
        "profile": "aarch64-linux-user",
    },
    {
        "name": "max-page-size-8k",
        "file": "src/driver/aot_driver.c",
        "old": '        argv[argument_index++] = "max-page-size=4096";\n',
        "new": '        argv[argument_index++] = "max-page-size=8192";\n',
        "target": "tc-aot",
        "profile": "aarch64-linux-user",
    },
    {
        "name": "enable-icf",
        "file": "src/driver/aot_driver.c",
        "old": '        argv[argument_index++] = "--icf=none";\n',
        "new": '        argv[argument_index++] = "--icf=safe";\n',
        "target": "tc-aot",
        "profile": "aarch64-linux-user",
    },
    {
        "name": "drop-riscv-no-relax",
        "file": "src/driver/aot_driver.c",
        "old": 'static const char *const riscv32_linker_flags[] = { "--no-relax", NULL };',
        "new": 'static const char *const riscv32_linker_flags[] = { NULL };',
        "target": "tc-aot",
        "profile": "riscv32-baremetal",
    },
    {
        "name": "arm32-vectors-gc",
        "file": "src/backend/arm32/link.ld",
        "old": "    KEEP(*(.vectors))",
        "new": "    *(.vectors)",
        "target": "tc_aot_resources",
        "profile": "arm32-baremetal",
    },
    {
        "name": "aarch64-rodata-unaligned",
        "file": "src/backend/aarch64/link.ld",
        "old": "  . = ALIGN(0x1000);\n  .rodata : { *(.rodata*) }",
        "new": "  .rodata : { *(.rodata*) }",
        "target": "tc_aot_resources",
        "profile": "aarch64-linux-user",
    },
    {
        "name": "aarch64-wrong-entry",
        "file": "src/backend/aarch64/link.ld",
        "old": "ENTRY(_start)",
        "new": "ENTRY(tc_main)",
        "target": "tc_aot_resources",
        "profile": "aarch64-linux-user",
    },
    {
        "name": "aarch64-drop-tc-main-keep",
        "file": "src/backend/aarch64/link.ld",
        "old": "    KEEP(*(.text.tc_main))\n",
        "new": "",
        "target": "tc_aot_resources",
        "profile": "aarch64-linux-user",
    },
    {
        "name": "disable-b1-load-check",
        "file": "tests/tools/runtime_size_baseline.py",
        "old": '    if not loads:\n        fail(f"{label}: ELF has no PT_LOAD segments")',
        "new": '    if False:\n        fail(f"{label}: ELF has no PT_LOAD segments")',
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-map-member-parse",
        "file": "tests/tools/runtime_layout_test.py",
        "old": '    return set(re.findall(r"\\(([^()/]+\\.o)\\):\\([^)]+\\)", text))',
        "new": "    return set()",
        "target": None,
        "profile": "aarch64-linux-user",
    },
    {
        "name": "disable-symbol-ambiguity-check",
        "file": "tests/tools/runtime_layout_test.py",
        "old": '            if name in {"_start", "tc_main", "__tc_code_start", "__tc_code_end",\n'
               '                        "__tc_static_region", "__tc_stack_top", "tc_function_0",\n'
               '                        "tc_function_1", "tc_layout_unused"}:',
        "new": "            if False:",
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-elf-entry-check",
        "file": "tests/tools/runtime_layout_test.py",
        "old": '    if info["entry"] != expected_entry:',
        "new": "    if False and info[\"entry\"] != expected_entry:",
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-linker-script-check",
        "file": "tests/tools/runtime_layout_test.py",
        "old": "            if required not in text:",
        "new": "            if False and required not in text:",
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-b1-align-check",
        "file": "tests/tools/runtime_size_baseline.py",
        "old": '    if any(load.get("align") != 4096 for load in loads):',
        "new": '    if False and any(load.get("align") != 4096 for load in loads):',
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-gc-order-check",
        "file": "tests/tools/runtime_layout_test.py",
        "old": '    if args.index("--icf=none") > args.index("--gc-sections"):',
        "new": '    if False and args.index("--icf=none") > args.index("--gc-sections"):',
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-no-relax-check",
        "file": "tests/tools/runtime_layout_test.py",
        "old": '    if profile == "riscv32-baremetal" and "--no-relax" not in args:',
        "new": '    if False and profile == "riscv32-baremetal" and "--no-relax" not in args:',
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-section-align-check",
        "file": "tests/tools/runtime_layout_test.py",
        "old": '        if section["address"] % 4096 != 0:',
        "new": '        if False and section["address"] % 4096 != 0:',
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-anchor-check",
        "file": "tests/tools/runtime_layout_test.py",
        "old": '        if symbols.get(name) != expected:',
        "new": '        if False and symbols.get(name) != expected:',
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-vector-layout-check",
        "file": "tests/tools/runtime_layout_test.py",
        "old": '        if vectors is None or vectors["address"] != 0 or vectors["size"] != 8:',
        "new": '        if False and (vectors is None or vectors["address"] != 0 or vectors["size"] != 8):',
        "target": None,
        "unit": True,
    },
    {
        "name": "drop-flat-binary-format",
        "file": "src/driver/aot_driver.c",
        "old": '            argv[argument_index++] = "--oformat=binary";\n',
        "new": "",
        "target": "tc-aot",
        "profile": "aarch64-linux-user",
    },
]


def run(command: list[str], cwd: Path, timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, capture_output=True, timeout=timeout,
                          env=toolchain.toolchain_env(), check=False)


def failure_tail(result: subprocess.CompletedProcess, limit: int = 4000) -> str:
    return (result.stdout + result.stderr).decode("utf-8", "replace")[-limit:]


def file_digest(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_object(build: Path, repo: Path, source: Path) -> Path:
    relative = source.relative_to(repo / "src")
    return build / "src/CMakeFiles/tc_core.dir" / (str(relative) + ".o")


def build_target(repo: Path, build: Path, target: str) -> subprocess.CompletedProcess:
    command = ["cmake", "--build", str(build), "--target", target]
    if target == "tc-aot":
        command.append("tc_aot_resources")
    command += ["-j", "4"]
    return run(command, repo, 900)


def staged_linker_script(build: Path, source: Path) -> Path | None:
    relative = source.relative_to(repo_root(source))
    parts = relative.parts
    if len(parts) >= 4 and parts[0] == "src" and parts[1] == "backend":
        name = parts[2] + ".ld"
        return build / "src/driver/resources/linker-scripts" / name
    return None


def repo_root(source: Path) -> Path:
    for parent in source.parents:
        if (parent / "tests").is_dir() and (parent / "src").is_dir():
            return parent
    raise RuntimeError(f"cannot locate repository root for {source}")


def layout_command(repo: Path, build: Path, profile: str) -> list[str]:
    return [sys.executable, str(repo / "tests/tools/runtime_layout_test.py"),
            "--tc-aot", str(build / "src/driver/tc-aot"),
            "--clang", toolchain.which("clang"),
            "--llvm-ar", toolchain.which("llvm-ar"),
            "--llvm-nm", toolchain.which("llvm-nm"),
            "--ld", toolchain.which("ld.lld"),
            "--fixtures", str(repo / "tests/fixtures/runtime_size"),
            "--source-root", str(repo),
            "--work-dir", str(repo / ".tmp/runtime-layout-mutation"),
            "--profiles", profile, "--cases", "min_int"]


def mutation_checks() -> int:
    failures: list[str] = []
    with tempfile.TemporaryDirectory(prefix="adversarial-runtime-layout-",
                                     dir=TMP_ROOT) as temporary:
        work = Path(temporary)
        repo = work / "repo"
        shutil.copytree(ROOT, repo,
                        ignore=shutil.ignore_patterns(".git", ".tmp", "build",
                                                      "build-*", "__pycache__"))
        build = repo / ".tmp/build"
        configure = run(["cmake", "-S", str(repo), "-B", str(build),
                         f"-DCMAKE_C_COMPILER={toolchain.which('clang')}",
                         "-DTC_ENABLE_AOT_TESTS=ON"], repo, 600)
        if configure.returncode != 0:
            raise RuntimeError("mutation configure failed\n" + failure_tail(configure))
        built = run(["cmake", "--build", str(build), "--target", "tc-aot",
                     "tc_aot_resources", "-j", "4"], repo, 900)
        if built.returncode != 0:
            raise RuntimeError("mutation baseline build failed\n" + failure_tail(built))
        target_order = {"tc-aot": 0, "tc_aot_resources": 1, None: 2}
        ordered = sorted(MUTANTS, key=lambda item: (
            target_order.get(item["target"], 99), item["name"]))
        previous_target = None
        for mutant in ordered:
            if previous_target is not None and previous_target != mutant["target"]:
                restored = build_target(repo, build, previous_target)
                if restored.returncode != 0:
                    failures.append(
                        f"baseline restore for {previous_target} failed\n"
                        + failure_tail(restored))
            previous_target = mutant["target"]
            path = repo / mutant["file"]
            original = path.read_text(encoding="utf-8")
            if mutant["old"] not in original:
                failures.append(f"{mutant['name']}: mutation anchor not found")
                continue
            binary = build / "src/driver/tc-aot" \
                if mutant["target"] == "tc-aot" else None
            before = file_digest(binary)
            try:
                path.write_text(original.replace(mutant["old"], mutant["new"], 1),
                                encoding="utf-8")
                future = time.time() + 5.0
                os.utime(path, (future, future))
                if mutant["target"] is not None:
                    if mutant["target"] == "tc-aot":
                        object_path = source_object(build, repo, path)
                        if object_path.is_file():
                            object_path.unlink()
                        if binary is not None and binary.is_file():
                            binary.unlink()
                        core_library = build / "src/libtc_core.a"
                        if core_library.is_file():
                            core_library.unlink()
                    built = build_target(repo, build, mutant["target"])
                    if built.returncode != 0:
                        print(f"{mutant['name']}: killed at build")
                        continue
                    if mutant["target"] == "tc-aot":
                        after = file_digest(binary)
                        if before is not None and after == before:
                            failures.append(
                                f"{mutant['name']}: incremental build did not change "
                                f"tc-aot (object={object_path}, binary={binary}, "
                                f"before={before}, after={after})")
                            continue
                    else:
                        staged = staged_linker_script(build, path)
                        if staged is None or file_digest(staged) != file_digest(path):
                            failures.append(
                                f"{mutant['name']}: staged linker resource is stale")
                            continue
                if mutant.get("unit"):
                    command = [sys.executable,
                               str(repo / "tests/adversarial/runtime_layout_adversary.py"),
                               "--unit-only"]
                else:
                    command = layout_command(repo, build, mutant["profile"])
                result = run(command, repo, 900)
                if result.returncode == 0:
                    failures.append(f"{mutant['name']}: mutant survived")
                    print(f"{mutant['name']}: SURVIVED\n{failure_tail(result, 2000)}")
                else:
                    print(f"{mutant['name']}: killed by test")
            finally:
                path.write_text(original, encoding="utf-8")
                future = time.time() + 5.0
                os.utime(path, (future, future))
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        raise RuntimeError(f"runtime-layout mutation: {len(failures)} failure(s)")
    return len(MUTANTS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unit-only", action="store_true")
    args = parser.parse_args(argv)
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="runtime-layout-unit-", dir=TMP_ROOT) as temporary:
        checks = unit_checks(Path(temporary))
    print(f"adversarial runtime-layout: {checks} fail-closed checks passed")
    if not args.unit_only:
        killed = mutation_checks()
        print(f"adversarial runtime-layout: {killed} mutants killed")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, ValueError, AssertionError) as error:
        print(f"adversarial runtime-layout: {error}", file=sys.stderr)
        raise SystemExit(1)
