#!/usr/bin/env python3
"""Fail-closed and mutation checks for the 0.0.48 M3 link layout and runtime buffers."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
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
sys.path.insert(0, str(ROOT / "tests" / "tools"))
import toolchain  # noqa: E402
import runtime_layout_test as layout  # noqa: E402
import runtime_size_baseline as baseline  # noqa: E402
import s11_checks  # noqa: E402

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
    checks += 1
    s11_checks.require_repeat("repeat", b"same", b"same")
    checks += 1
    expect_failure("S11 repeat mismatch", lambda: s11_checks.require_repeat(
        "repeat", b"left", b"right"))
    checks += 1
    s11_checks.require_cross_root("cross-root", b"same", b"same")
    checks += 1
    expect_failure("S11 cross-root mismatch", lambda: s11_checks.require_cross_root(
        "cross-root", b"left", b"right"))
    checks += 1
    s11_checks.require_distinct("checked", b"release", b"checked")
    checks += 1
    expect_failure("S11 checked equals release", lambda: s11_checks.require_distinct(
        "checked", b"same", b"same"))
    checks += 1
    s11_checks.require_no_debug_sections("artifact", {".text": {}})
    checks += 1
    expect_failure("S11 debug section leak", lambda: s11_checks.require_no_debug_sections(
        "artifact", {".debug_info": {}}))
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

    archive_text = (
        "input.o:\n"
        "                 U tc_allocator_libc\n"
        "                 U tc_sem_mask\n"
        "                 U tc_sem_type_width\n"
        "runtime_input.o:\n"
        "                 U tc_allocator_libc\n"
        "                 U tc_input_init_with_allocator\n"
        "                 U tc_input_read_scalar\n"
        "                 U tc_rt_allocator_int\n"
        "io_read_float.o:\n"
        "                 U tc_decimal_to_float_with_allocator\n"
        "                 U tc_rt_allocator_float\n"
        "                 U tc_input_read_token\n"
        "                 U tc_rt_input_state\n"
        "io_write_int.o:\n"
        "                 U tc_format_int\n"
        "                 U tc_rt_platform_stdout\n"
        "io_write_float.o:\n"
        "                 U tc_format_float\n"
        "                 U tc_rt_platform_stdout\n"
    )
    members = layout.parse_archive_undefineds(archive_text)
    checks += 1
    assert set(members) == {"input.o", "runtime_input.o", "io_read_float.o",
                            "io_write_int.o", "io_write_float.o"}
    checks += 1
    layout.check_archive_members(members, "aarch64-linux-user")
    for label, member, symbol in (
        ("input pulls num", "input.o", "tc_decimal_to_float_with_allocator"),
        ("runtime input pulls num", "runtime_input.o", "tc_decimal_to_float_with_allocator"),
        ("integer write pulls input", "io_write_int.o", "tc_input_init_with_allocator"),
        ("float write pulls softfloat", "io_write_float.o",
         "tc_sem_float_binop"),
    ):
        broken = {name: set(values) for name, values in members.items()}
        broken[member].add(symbol)
        checks += 1
        expect_failure(label, lambda broken=broken:
                       layout.check_archive_members(broken, "aarch64-linux-user"))
    broken = {name: set(values) for name, values in members.items()}
    del broken["io_read_float.o"]
    checks += 1
    expect_failure("missing float read module", lambda:
                   layout.check_archive_members(broken, "aarch64-linux-user"))

    closure_cases = (
        ("min_int", {"tc_main": 1}, True),
        ("min_int", {"tc_main": 1, "sf_add64": 2}, False),
        ("io_read_int", {"tc_rt_read_int": 1}, True),
        ("io_read_int", {"tc_rt_read_int": 1, "tc_decimal_to_float_with_allocator": 2},
         False),
        ("float32", {"tc_sem_float32_binop": 1,
                     "tc_rt_float32_binop": 2}, True),
        ("float32", {"tc_sem_float32_binop": 1,
                     "tc_rt_float32_binop": 2, "sf_add64": 3}, False),
        ("io_write_int", {"tc_rt_write_int": 1}, True),
        ("io_write_int", {"tc_rt_write_int": 1, "tc_input_init_with_allocator": 2}, False),
    )
    for directory, values, valid in closure_cases:
        case = {"id": f"synthetic-{directory}", "directory": directory}
        checks += 1
        if valid:
            layout.check_dependency_closure(case, values, "aarch64-linux-user")
        else:
            expect_failure(f"bad closure: {directory}",
                           lambda case=case, values=values:
                           layout.check_dependency_closure(
                               case, values, "aarch64-linux-user"))

    unused = {"id": "synthetic-unused", "directory": "unused"}
    checks += 1
    layout.check_discarded_sections(unused, {}, "", "aarch64-linux-user")
    checks += 1
    expect_failure("unused function survived",
                   lambda: layout.check_discarded_sections(
                       unused, {}, ".text.tc_function_1", "aarch64-linux-user"))
    checks += 1
    expect_failure("unused descriptor survived",
                   lambda: layout.check_discarded_sections(
                       unused, {}, ".rodata.tc_unit_2", "aarch64-linux-user"))

    bss = ".bss.tc_frames\n.bss.tc_rt_trap_record\n"
    checks += 1
    layout.check_bss_sections(unused, bss, "aarch64-linux-user")
    checks += 1
    expect_failure("non-read input BSS survived",
                   lambda: layout.check_bss_sections(
                       unused, bss + ".bss.tc_rt_input_state\n",
                       "aarch64-linux-user"))
    read_case = {"id": "synthetic-read", "directory": "io_read_int"}
    checks += 1
    layout.check_bss_sections(
        read_case, bss + ".bss.tc_rt_input_state\n.bss.tc_alloc_int\n",
        "aarch64-linux-user")

    for profile, frames in (("aarch64-linux-user", 513),
                            ("aarch64-baremetal", 257),
                            ("arm32-baremetal", 33),
                            ("riscv32-baremetal", 65)):
        sizes = {"__tc_frame_table": 8 + frames * 48}
        case = {"id": "synthetic-size", "directory": "io_read_int"}
        sizes["tc_alloc_int"] = 65536
        checks += 1
        layout.check_bss_sizes(case, sizes, profile)
        for name in ("__tc_frame_table", "tc_alloc_int"):
            broken = dict(sizes)
            broken[name] += 1
            checks += 1
            expect_failure(f"{profile}: wrong {name}",
                           lambda broken=broken, profile=profile, case=case:
                           layout.check_bss_sizes(case, broken, profile))
        float_case = {"id": "synthetic-float-size",
                      "directory": "io_read_float32"}
        sizes = {**sizes, "tc_alloc_float": 393216}
        checks += 1
        layout.check_bss_sizes(float_case, sizes, profile)
        broken = dict(sizes)
        del broken["tc_alloc_float"]
        checks += 1
        expect_failure(f"{profile}: missing float arena",
                       lambda: layout.check_bss_sizes(float_case, broken, profile))

    assembly = (
        '.section .text.tc_main,"ax",%progbits\n'
        '.section .text.tc_function_1,"ax",%progbits\n'
        '.section .rodata.tc_unit_0,"a",%progbits\n'
        '.section .rodata.tc_unit_2,"a",%progbits\n'
        '.section .rodata.tc_static_objects,"a",%progbits\n'
        '.section .rodata.tc_source_files,"a",%progbits\n'
    )
    checks += 1
    layout.check_generated_sections(assembly, unused, "aarch64-linux-user")
    checks += 1
    expect_failure("generated function section missing",
                   lambda: layout.check_generated_sections(
                       assembly.replace(".text.tc_function_1", ".text"),
                       unused, "aarch64-linux-user"))

    section_root = root / "section-source"
    for relative in (
        "src/CMakeLists.txt",
        "src/runtime/rt_config.h",
        "src/frontend/num.c",
        "src/backend/aarch64/start.S",
        "src/backend/arm32/start.S",
        "src/backend/arm32/aeabi_glue.S",
        "src/backend/riscv32/semi.S",
    ):
        destination = section_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, destination)
    for arch in ("aarch64", "arm32", "riscv32"):
        for source in sorted((ROOT / "src/backend" / arch).glob("emit*.c")):
            relative = source.relative_to(ROOT)
            destination = section_root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
    checks += 1
    layout.check_runtime_section_sources(section_root)
    start = section_root / "src/backend/aarch64/start.S"
    original_start = start.read_text(encoding="utf-8")
    start.write_text(original_start.replace(".section .text._start", ".text", 1),
                     encoding="utf-8")
    checks += 1
    expect_failure("start section merged into text",
                   lambda: layout.check_runtime_section_sources(section_root))
    start.write_text(original_start, encoding="utf-8")
    cmake = section_root / "src/CMakeLists.txt"
    original_cmake = cmake.read_text(encoding="utf-8")
    cmake.write_text(original_cmake.replace(
        "-ffunction-sections -fdata-sections", "", 1), encoding="utf-8")
    checks += 1
    expect_failure("runtime section flags missing",
                   lambda: layout.check_runtime_section_sources(section_root))
    cmake.write_text(original_cmake, encoding="utf-8")
    config = section_root / "src/runtime/rt_config.h"
    original_config = config.read_text(encoding="utf-8")
    for required in ("#define TC_RT_MAX_FRAMES (TC_RT_DEPTH_D + 1u)",
                     "#define TC_RT_INT_ARENA_SIZE (64u * 1024u)",
                     "#define TC_RT_FLOAT_ARENA_SIZE (384u * 1024u)",
                     "#define TC_INPUT_TOKEN_CAP 16385u"):
        config.write_text(original_config.replace(required, "", 1), encoding="utf-8")
        checks += 1
        expect_failure(f"missing runtime geometry {required}",
                       lambda: layout.check_runtime_section_sources(section_root))
    config.write_text(original_config, encoding="utf-8")
    num = section_root / "src/frontend/num.c"
    original_num = num.read_text(encoding="utf-8")
    num.write_text(original_num.replace("grown *= 2u", "grown = cap", 1),
                   encoding="utf-8")
    checks += 1
    expect_failure("exact-capacity big integer growth",
                   lambda: layout.check_runtime_section_sources(section_root))
    num.write_text(original_num, encoding="utf-8")

    cases = baseline.load_cases(ROOT / "tests/fixtures/runtime_size")
    base_cases = []
    final_cases = []
    for profile in baseline.PROFILES:
        for case in cases:
            common = {"profile": profile, "id": case["id"],
                      "directory": case["directory"], "checked": case["checked"],
                      "source_sha256": "source"}
            base_cases.append({**common, "elf_bytes": 100000,
                               "elf": {"sections": {".bss": {"size": 200000}}}})
            final_cases.append({**common, "elf_bytes": 90000,
                                "elf": {"sections": {".bss": {"size": 100000}}}})
    base_report = root / "base.json"
    final_report = root / "final.json"
    base_report.write_text(json.dumps({
        "schema": 1, "kind": "B1", "fixture_manifest_sha256": "m", "cases": base_cases,
        "provenance": {"stage": "M1", "source_commit": baseline.B1_SOURCE_COMMIT},
    }), encoding="utf-8")
    final_report.write_text(json.dumps({"schema": 1, "kind": "final", "fixture_manifest_sha256": "m",
                                        "cases": final_cases}), encoding="utf-8")
    checks += 1
    assert baseline.compare_b1(base_report, final_report, expected_digest=None)["strict_bss_decrease"]
    duplicated = json.loads(base_report.read_text(encoding="utf-8"))
    duplicated["cases"].append(dict(duplicated["cases"][0]))
    base_report.write_text(json.dumps(duplicated), encoding="utf-8")
    checks += 1
    expect_failure("duplicate B1 case", lambda: baseline.compare_b1(base_report, final_report, expected_digest=None))
    base_report.write_text(json.dumps({
        "schema": 1, "kind": "B1", "fixture_manifest_sha256": "m", "cases": base_cases,
        "provenance": {"stage": "M1", "source_commit": baseline.B1_SOURCE_COMMIT},
    }), encoding="utf-8")
    unprovenanced = json.loads(base_report.read_text(encoding="utf-8"))
    del unprovenanced["provenance"]
    base_report.write_text(json.dumps(unprovenanced), encoding="utf-8")
    checks += 1
    expect_failure("B1 without M1 provenance",
                   lambda: baseline.compare_b1(base_report, final_report, expected_digest=None))
    base_report.write_text(json.dumps({
        "schema": 1, "kind": "B1", "fixture_manifest_sha256": "m", "cases": base_cases,
        "provenance": {"stage": "M1", "source_commit": baseline.B1_SOURCE_COMMIT},
    }), encoding="utf-8")
    checks += 1
    expect_failure("B1 digest mismatch", lambda: baseline.compare_b1(
        base_report, final_report, expected_digest="0" * 64))
    malformed = json.loads(final_report.read_text(encoding="utf-8"))
    malformed["cases"][0]["elf_bytes"] = "large"
    final_report.write_text(json.dumps(malformed), encoding="utf-8")
    checks += 1
    expect_failure("non-integer ELF size", lambda: baseline.load_size_report(final_report, "final"))
    malformed["cases"][0]["elf_bytes"] = True
    final_report.write_text(json.dumps(malformed), encoding="utf-8")
    checks += 1
    expect_failure("boolean ELF size", lambda: baseline.load_size_report(final_report, "final"))
    malformed["cases"][0]["elf_bytes"] = -1
    final_report.write_text(json.dumps(malformed), encoding="utf-8")
    checks += 1
    expect_failure("negative ELF size", lambda: baseline.load_size_report(final_report, "final"))
    final_report.write_text(json.dumps({"schema": 1, "kind": "final", "fixture_manifest_sha256": "m",
                                        "cases": final_cases}), encoding="utf-8")
    larger = json.loads(final_report.read_text(encoding="utf-8"))
    larger["cases"][1]["elf_bytes"] = 100001
    final_report.write_text(json.dumps(larger), encoding="utf-8")
    checks += 1
    expect_failure("final min-int ELF exceeds B1",
                   lambda: baseline.compare_b1(base_report, final_report, expected_digest=None))
    larger = json.loads(final_report.read_text(encoding="utf-8"))
    for item in larger["cases"]:
        item["elf"]["sections"][".bss"]["size"] = 200000
    final_report.write_text(json.dumps(larger), encoding="utf-8")
    checks += 1
    expect_failure("no strict BSS decrease",
                   lambda: baseline.compare_b1(base_report, final_report, expected_digest=None))
    larger = json.loads(final_report.read_text(encoding="utf-8"))
    larger["cases"][3]["elf"]["sections"][".bss"]["size"] = 200001
    final_report.write_text(json.dumps(larger), encoding="utf-8")
    checks += 1
    expect_failure("final integer-read BSS exceeds B1",
                   lambda: baseline.compare_b1(base_report, final_report, expected_digest=None))
    return checks


MUTANTS = [
    {
        "name": "integer-allocator-oom-read-error",
        "file": "src/backend/common/rt_alloc_int.c",
        "old": "const TcAllocator *tc_rt_allocator_int(void) {\n"
               "    return tc_rt_arena_allocator(tc_alloc_int, sizeof(tc_alloc_int),\n"
               "                                 &tc_alloc_int_head);\n"
               "}",
        "new": "static void *oom_alloc(void *ctx, size_t size) {\n"
               "    (void)ctx; (void)size; return NULL;\n"
               "}\n"
               "static void *oom_realloc(void *ctx, void *ptr, size_t size) {\n"
               "    (void)ctx; (void)ptr; (void)size; return NULL;\n"
               "}\n"
               "static void oom_free(void *ctx, void *ptr) { (void)ctx; (void)ptr; }\n"
               "static const TcAllocator oom_allocator = {\n"
               "    oom_alloc, oom_realloc, oom_free, NULL\n"
               "};\n"
               "const TcAllocator *tc_rt_allocator_int(void) {\n"
               "    (void)tc_alloc_int; (void)tc_alloc_int_head;\n"
               "    return &oom_allocator;\n"
               "}",
        "target": "tc_aot_resources",
        "profile": "aarch64-linux-user",
        "oom": True,
        "fault_injection": True,
    },
    {
        "name": "float-allocator-oom-read-error",
        "file": "src/backend/common/rt_alloc_float.c",
        "old": "const TcAllocator *tc_rt_allocator_float(void) {\n"
               "    return tc_rt_arena_allocator(tc_alloc_float, sizeof(tc_alloc_float),\n"
               "                                 &tc_alloc_float_head);\n"
               "}",
        "new": "static void *oom_alloc(void *ctx, size_t size) {\n"
               "    (void)ctx; (void)size; return NULL;\n"
               "}\n"
               "static void *oom_realloc(void *ctx, void *ptr, size_t size) {\n"
               "    (void)ctx; (void)ptr; (void)size; return NULL;\n"
               "}\n"
               "static void oom_free(void *ctx, void *ptr) { (void)ctx; (void)ptr; }\n"
               "static const TcAllocator oom_allocator = {\n"
               "    oom_alloc, oom_realloc, oom_free, NULL\n"
               "};\n"
               "const TcAllocator *tc_rt_allocator_float(void) {\n"
               "    (void)tc_alloc_float; (void)tc_alloc_float_head;\n"
               "    return &oom_allocator;\n"
               "}",
        "target": "tc_aot_resources",
        "profile": "aarch64-linux-user",
        "oom": True,
        "case": "s11_float_token",
        "fault_injection": True,
    },
    {
        "name": "disable-s11-repeat-check",
        "file": "tests/tools/s11_checks.py",
        "old": "    if expected != actual:\n        fail(f\"{label}: repeated artifact is not byte-identical\")",
        "new": "    if False:\n        fail(f\"{label}: repeated artifact is not byte-identical\")",
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-s11-cross-root-check",
        "file": "tests/tools/s11_checks.py",
        "old": "    if expected != actual:\n        fail(f\"{label}: cross-root artifact differs\")",
        "new": "    if False:\n        fail(f\"{label}: cross-root artifact differs\")",
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-s11-checked-separation",
        "file": "tests/tools/s11_checks.py",
        "old": "    if release == checked:",
        "new": "    if False:",
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-s11-debug-section-check",
        "file": "tests/tools/s11_checks.py",
        "old": "    if leaked:",
        "new": "    if False:",
        "target": None,
        "unit": True,
    },
    {
        "name": "null-integer-allocator-internal-error",
        "file": "src/backend/common/rt_alloc_int.c",
        "old": "    return tc_rt_arena_allocator(tc_alloc_int, sizeof(tc_alloc_int),\n"
               "                                 &tc_alloc_int_head);",
        "new": "    (void)tc_alloc_int; (void)tc_alloc_int_head;\n    return NULL;",
        "target": "tc_aot_resources",
        "profile": "riscv32-baremetal",
        "internal": True,
        "fault_injection": True,
    },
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
        "old": "  . = ALIGN(0x1000);\n  .rodata : {",
        "new": "  .rodata : {",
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
    {
        "name": "input-pulls-num",
        "file": "src/runtime/input.c",
        "old": "#ifdef TC_TARGET_RUNTIME\n        return TC_INPUT_IO;\n#else",
        "new": "#ifdef TC_TARGET_RUNTIME\n"
               "        {\n"
               "            extern int tc_decimal_to_float_with_allocator(const char *, size_t, int, int,\n"
               "                                           unsigned, const void *, uint64_t *, void *);\n"
               "            return tc_decimal_to_float_with_allocator(\"\", 0, 0, 0, 32,\n"
               "                   (const void *)tc_rt_allocator_float(), bits, (void *)0) == 0\n"
               "                       ? TC_INPUT_OK : TC_INPUT_IO;\n"
               "        }\n"
               "#else",
        "target": "tc_aot_resources",
        "profile": "aarch64-linux-user",
        "cases": "io_read_int",
    },
    {
        "name": "float32-pulls-softfloat64",
        "file": "src/backend/common/runtime_scalar.c",
        "old": "tc_sem_float32_binop(TC_RT_W, &type, (TcOpcode)op,",
        "new": "tc_sem_float_binop(TC_RT_W, &type, (TcOpcode)op,",
        "target": "tc_aot_resources",
        "profile": "aarch64-linux-user",
        "cases": "float32",
    },
    {
        "name": "int-read-pulls-num",
        "file": "src/backend/common/runtime_input.c",
        "old": "    type.tag = (TcTypeTag)tag;\n"
               "    status = tc_input_read_scalar(input, TC_RT_W, &type, &bits);",
        "new": "    type.tag = (TcTypeTag)tag;\n"
               "    {\n"
               "        extern int tc_decimal_to_float_with_allocator(const char *, size_t, int, int,\n"
               "                                       unsigned, const void *, uint64_t *, void *);\n"
               "        (void)tc_decimal_to_float_with_allocator(\"\", 0, 0, 0, 32,\n"
               "            (const void *)tc_rt_allocator_float(), &bits, (void *)0);\n"
               "    }\n"
               "    status = tc_input_read_scalar(input, TC_RT_W, &type, &bits);",
        "target": "tc_aot_resources",
        "profile": "aarch64-linux-user",
        "cases": "io_read_int",
    },
    {
        "name": "write-int-pulls-input",
        "file": "src/backend/common/io_write_int.c",
        "old": "    type.tag = (TcTypeTag)tag;\n"
               "    if (!tc_format_int(TC_RT_W, &type, bits, text, sizeof(text))) {",
        "new": "    type.tag = (TcTypeTag)tag;\n"
               "    (void)tc_rt_input_state();\n"
               "    if (!tc_format_int(TC_RT_W, &type, bits, text, sizeof(text))) {",
        "target": "tc_aot_resources",
        "profile": "aarch64-linux-user",
        "cases": "io_write_int",
    },
    {
        "name": "write-float-pulls-softfloat64",
        "file": "src/backend/common/io_write_float.c",
        "old": "    if (!tc_format_float(width, bits, text, sizeof(text))) {",
        "new": "    {\n"
               "        extern uint64_t tc_sem_float_binop(unsigned, const TcType *,\n"
               "                                         TcOpcode, TcOpMode, uint64_t,\n"
               "                                         uint64_t, uint64_t *, TcErrorKind *);\n"
               "        (void)tc_sem_float_binop(0, NULL, 0, 0, 0, 0, NULL, NULL);\n"
               "    }\n"
               "    if (!tc_format_float(width, bits, text, sizeof(text))) {",
        "target": "tc_aot_resources",
        "profile": "aarch64-linux-user",
        "cases": "io_write_float32",
    },
    {
        "name": "merge-tc-function-text",
        "file": "src/backend/aarch64/emit_unit.c",
        "old": ".section .text.tc_function_%u",
        "new": ".section .text",
        "target": "tc-aot",
        "profile": "aarch64-linux-user",
        "cases": "unused",
    },
    {
        "name": "merge-unit-descriptor-rodata",
        "file": "src/backend/aarch64/emit_unit.c",
        "old": ".section .rodata.tc_unit_%zu",
        "new": ".section .rodata",
        "target": "tc-aot",
        "profile": "aarch64-linux-user",
        "cases": "unused",
    },
    {
        "name": "merge-aeabi-text",
        "file": "src/backend/arm32/aeabi_glue.S",
        "old": '.section .text.__aeabi_uldivmod,"ax",%progbits',
        "new": ".text",
        "target": "tc_aot_resources",
        "profile": "arm32-baremetal",
    },
    {
        "name": "drop-start-section",
        "file": "src/backend/aarch64/start.S",
        "old": '.section .text._start,"ax",%progbits',
        "new": ".text",
        "target": "tc_aot_resources",
        "profile": "aarch64-linux-user",
    },
    {
        "name": "drop-function-section-flags",
        "file": "src/CMakeLists.txt",
        "old": "                    -ffunction-sections -fdata-sections\n",
        "new": "",
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-archive-isolation-check",
        "file": "tests/tools/runtime_layout_test.py",
        "old": '        if present:\n            fail(f"{profile}: {member} has forbidden dependencies: {present}")',
        "new": '        if False and present:\n            fail(f"{profile}: {member} has forbidden dependencies: {present}")',
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-dependency-closure-check",
        "file": "tests/tools/runtime_layout_test.py",
        "old": "    if present:\n        fail(f\"{profile} {case['id']}: forbidden runtime dependency survived: \"",
        "new": "    if False and present:\n        fail(f\"{profile} {case['id']}: forbidden runtime dependency survived: \"",
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-discarded-section-check",
        "file": "tests/tools/runtime_layout_test.py",
        "old": "        if discarded in symbols or discarded in map_text:",
        "new": "        if False and (discarded in symbols or discarded in map_text):",
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-runtime-section-source-check",
        "file": "tests/tools/runtime_layout_test.py",
        "old": '    if cmake.count("-ffunction-sections -fdata-sections") < 5:',
        "new": '    if False and cmake.count("-ffunction-sections -fdata-sections") < 5:',
        "target": None,
        "unit": True,
    },
    {
        "name": "wrong-frame-table-depth",
        "file": "src/runtime/rt_config.h",
        "old": "#define TC_RT_MAX_FRAMES (TC_RT_DEPTH_D + 1u)",
        "new": "#define TC_RT_MAX_FRAMES (TC_RT_DEPTH_D + 2u)",
        "target": "tc_aot_resources",
        "profile": "aarch64-linux-user",
    },
    {
        "name": "token-capacity-32k",
        "file": "src/runtime/rt_config.h",
        "old": "#define TC_INPUT_TOKEN_CAP 16385u",
        "new": "#define TC_INPUT_TOKEN_CAP 32769u",
        "target": None,
        "unit": True,
    },
    {
        "name": "num-exact-capacity-growth",
        "file": "src/frontend/num.c",
        "old": "grown *= 2u",
        "new": "grown = cap",
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-frame-size-check",
        "file": "tests/tools/runtime_layout_test.py",
        "old": '    if sizes.get("__tc_frame_table") != frame_table_bytes:',
        "new": '    if False and sizes.get("__tc_frame_table") != frame_table_bytes:',
        "target": None,
        "unit": True,
    },
    {
        "name": "disable-bss-section-check",
        "file": "tests/tools/runtime_layout_test.py",
        "old": "    if not readable:\n        forbidden = sorted(section for section in",
        "new": "    if False and not readable:\n        forbidden = sorted(section for section in",
        "target": None,
        "unit": True,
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
    if len(parts) >= 4 and parts[0] == "src" and parts[1] == "backend" \
            and parts[-1] == "link.ld":
        name = parts[2] + ".ld"
        return build / "src/driver/resources/linker-scripts" / name
    return None


def staged_runtime_archives(build: Path) -> list[Path]:
    return sorted((build / "src/driver/resources/runtimes").glob("*.a"))


def staged_resource_digests(build: Path) -> dict[str, str | None]:
    return {str(path): file_digest(path) for path in staged_runtime_archives(build)}


def reset_runtime_objects(build: Path) -> None:
    for architecture in ("aarch64", "arm32", "riscv32"):
        shutil.rmtree(build / "src" / f"{architecture}-runtime" / "common",
                      ignore_errors=True)


def repo_root(source: Path) -> Path:
    for parent in source.parents:
        if (parent / "tests").is_dir() and (parent / "src").is_dir():
            return parent
    raise RuntimeError(f"cannot locate repository root for {source}")


def layout_command(repo: Path, build: Path, profile: str,
                  cases: str = "min_int") -> list[str]:
    return [sys.executable, str(repo / "tests/tools/runtime_layout_test.py"),
            "--tc-aot", str(build / "src/driver/tc-aot"),
            "--clang", toolchain.which("clang"),
            "--llvm-ar", toolchain.which("llvm-ar"),
            "--llvm-nm", toolchain.which("llvm-nm"),
            "--ld", toolchain.which("ld.lld"),
            "--fixtures", str(repo / "tests/fixtures/runtime_size"),
            "--source-root", str(repo),
            "--work-dir", str(repo / ".tmp/runtime-layout-mutation"),
            "--profiles", profile, "--cases", cases]


def read_failure_check(tc_aot: Path, profile: str, work: Path, mode: str,
                       case_name: str = "io_read_int") -> None:
    if case_name == "io_read_int":
        case = next(item for item in baseline.load_cases(ROOT / "tests/fixtures/runtime_size")
                    if item["directory"] == "io_read_int")
        source = case["path"] / "root.tc"
        stdin = case["stdin"]
        expected_stdout = case["stdout"]
    elif case_name == "s11_float_token":
        spec = importlib.util.spec_from_file_location(
            "s11_runtime_alloc", ROOT / "tests/conformance/tools/s11_runtime_alloc.py")
        require_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(require_module)
        source = work / "root.tc"
        source.write_text(require_module.SOURCE, encoding="ascii")
        stdin = require_module.STDIN
        expected_stdout = b""
    else:
        raise AssertionError(f"unknown read failure case: {case_name}")
    elf = work / "internal.elf"
    built = run([str(tc_aot), f"--profile={profile}", "--emit=elf",
                 f"--output={elf}", str(source)], ROOT)
    if built.returncode != 0:
        raise AssertionError("internal-error fixture failed to link\n" + failure_tail(built))
    command, stdin, diagnostic = baseline.qemu_command(
        toolchain.which(f"qemu-system-{profile.split('-')[0]}"), elf, profile, work,
        stdin)
    result = run(command, ROOT)
    output = result.stderr
    if diagnostic is not None and diagnostic.is_file():
        output += diagnostic.read_bytes()
    if mode == "internal":
        if b"TC-INTERNAL invalid integer input allocator" not in output:
            raise AssertionError(f"missing TC-INTERNAL record: {output!r}")
        if result.returncode != 71:
            raise AssertionError(f"internal error exited {result.returncode}, expected 71")
        if b"TC_RE_" in output:
            raise AssertionError(f"internal error became a language trap: {output!r}")
        return
    if mode != "oom":
        raise AssertionError(f"unknown read failure mode: {mode}")
    if result.stdout != expected_stdout:
        raise AssertionError(f"OOM changed committed stdout: {result.stdout!r}")
    if b"TC-INTERNAL" in output or b"TC_RE_" in output:
        raise AssertionError(f"OOM became a language/internal error: {output!r}")
    if b"TC-EXIT 70 none" not in output:
        raise AssertionError(f"OOM did not use the resource exit record: {output!r}")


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
            before_resources = staged_resource_digests(build) \
                if mutant["target"] == "tc_aot_resources" else {}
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
                    elif mutant["target"] == "tc_aot_resources" and \
                            staged_linker_script(build, path) is None:
                        reset_runtime_objects(build)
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
                        if staged is not None:
                            if file_digest(staged) != file_digest(path):
                                failures.append(
                                    f"{mutant['name']}: staged linker resource is stale")
                                continue
                        elif staged_resource_digests(build) == before_resources:
                            failures.append(
                                f"{mutant['name']}: staged runtime archives are stale")
                            continue
                if mutant.get("unit"):
                    command = [sys.executable,
                               str(repo / "tests/adversarial/runtime_layout_adversary.py"),
                               "--unit-only"]
                elif mutant.get("internal"):
                    command = [sys.executable,
                               str(repo / "tests/adversarial/runtime_layout_adversary.py"),
                               "--internal-check",
                               str(build / "src/driver/tc-aot"), mutant["profile"]]
                elif mutant.get("oom"):
                    command = [sys.executable,
                               str(repo / "tests/adversarial/runtime_layout_adversary.py"),
                               "--oom-check",
                               str(build / "src/driver/tc-aot"), mutant["profile"],
                               mutant.get("case", "io_read_int")]
                else:
                    command = layout_command(repo, build, mutant["profile"],
                                             mutant.get("cases", "min_int"))
                result = run(command, repo, 900)
                if mutant.get("fault_injection"):
                    if result.returncode != 0:
                        failures.append(f"{mutant['name']}: fault-injection check failed\n"
                                        + failure_tail(result))
                    else:
                        print(f"{mutant['name']}: expected failure channel validated")
                elif result.returncode == 0:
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
    return sum(not item.get("fault_injection") for item in MUTANTS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unit-only", action="store_true")
    parser.add_argument("--internal-check", nargs=2, metavar=("TC_AOT", "PROFILE"))
    parser.add_argument("--oom-check", nargs=3, metavar=("TC_AOT", "PROFILE", "CASE"))
    args = parser.parse_args(argv)
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    if args.internal_check:
        with tempfile.TemporaryDirectory(prefix="runtime-internal-", dir=TMP_ROOT) as tmp:
            read_failure_check(Path(args.internal_check[0]), args.internal_check[1],
                               Path(tmp), "internal")
        print("adversarial runtime-layout: TC-INTERNAL/71 channel passed")
        return 0
    if args.oom_check:
        with tempfile.TemporaryDirectory(prefix="runtime-oom-", dir=TMP_ROOT) as tmp:
            read_failure_check(Path(args.oom_check[0]), args.oom_check[1],
                               Path(tmp), "oom", args.oom_check[2])
        print("adversarial runtime-layout: target OOM/resource-exit separation passed")
        return 0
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
