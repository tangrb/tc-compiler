#!/usr/bin/env python3
"""M3 runtime module/section/BSS layout checks: 4 KiB alignment, GC, roots and target flags."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

from runtime_size_baseline import (
    MACHINES, PROFILES, elf_info, fail, load_cases, validate_b1_elf,
)
from script_metrics import ScriptMetrics


TARGET_FLAGS = {
    "aarch64-linux-user": ["-target", "aarch64-none-elf"],
    "aarch64-baremetal": ["-target", "aarch64-none-elf"],
    "arm32-baremetal": ["-target", "thumbv7em-none-eabihf", "-mcpu=cortex-m7",
                         "-mfloat-abi=softfp", "-mfpu=fpv5-d16"],
    "riscv32-baremetal": ["-target", "riscv32-unknown-elf", "-march=rv32imafdc",
                           "-mabi=ilp32"],
}
RUNTIME_NAMES = {
    "aarch64-linux-user": "libtc_aarch64_runtime.a",
    "aarch64-baremetal": "libtc_aarch64_baremetal_runtime.a",
    "arm32-baremetal": "libtc_arm32_runtime.a",
    "riscv32-baremetal": "libtc_riscv32_runtime.a",
}
SCRIPT_NAMES = {
    "aarch64-linux-user": "aarch64.ld",
    "aarch64-baremetal": "aarch64.ld",
    "arm32-baremetal": "arm32.ld",
    "riscv32-baremetal": "riscv32.ld",
}
EXPECTED_ANCHORS = {
    "aarch64-linux-user": (0x40000000, None, 0x4f000000),
    "aarch64-baremetal": (0x40000000, None, 0x4f000000),
    "arm32-baremetal": (0x1000, 0x100000, 0x400000),
    "riscv32-baremetal": (0x80000000, 0x81000000, 0x88000000),
}
METRICS = ScriptMetrics("runtime_layout")
LINK_WRAPPER = '''#!{python}
import json
import os
import sys
args = sys.argv[1:]
with open(os.environ["TC_LAYOUT_LOG"], "a", encoding="utf-8") as stream:
    stream.write(json.dumps(args) + "\\n")
real = os.environ["TC_LAYOUT_REAL_LD"]
os.execv(real, [real, *args, "-Map", os.environ["TC_LAYOUT_MAP"]])
'''


def defined_symbols(elf: Path, nm: str) -> dict[str, int]:
    result = METRICS.run([nm, "--defined-only", str(elf)], capture_output=True,
                         text=True, check=False)
    if result.returncode != 0:
        fail(f"llvm-nm failed: {result.stderr.strip()}")
    symbols: dict[str, int] = {}
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        fields = line.split()
        try:
            address = int(fields[0], 16)
        except ValueError:
            fail(f"llvm-nm produced a malformed defined symbol: {line!r}")
        name = fields[-1]
        if name in symbols and symbols[name] != address:
            if name in {"_start", "tc_main", "__tc_code_start", "__tc_code_end",
                        "__tc_static_region", "__tc_stack_top", "tc_function_0",
                        "tc_function_1", "tc_layout_unused"}:
                fail(f"ambiguous defined symbol {name}: "
                     f"{symbols[name]:#x} and {address:#x}")
            continue
        symbols[name] = address
    return symbols


def defined_symbol_sizes(elf: Path, nm: str) -> dict[str, int]:
    result = METRICS.run([nm, "--print-size", "--defined-only", str(elf)],
                         capture_output=True, text=True, check=False)
    if result.returncode != 0:
        fail(f"llvm-nm size inspection failed: {result.stderr.strip()}")
    sizes: dict[str, int] = {}
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) >= 4 and fields[-2].lower() in {"b", "d"}:
            sizes[fields[-1]] = int(fields[1], 16)
    return sizes


def mapped_members(map_path: Path) -> set[str]:
    text = map_path.read_text(encoding="utf-8", errors="replace")
    return set(re.findall(r"\(([^()/]+\.o)\):\([^)]+\)", text))


def check_link_args(args: list[str], profile: str) -> None:
    for required in ("--icf=none", "--gc-sections", "max-page-size=4096"):
        if required not in args:
            fail(f"{profile}: linker invocation lacks {required}: {args}")
    if args.index("--icf=none") > args.index("--gc-sections"):
        fail(f"{profile}: --gc-sections must follow --icf=none")
    page_size_index = args.index("max-page-size=4096")
    if page_size_index == 0 or args[page_size_index - 1] != "-z":
        fail(f"{profile}: max-page-size must be passed with -z")
    if profile == "riscv32-baremetal" and "--no-relax" not in args:
        fail("riscv32-baremetal: linker invocation lost --no-relax")


def check_linker_scripts(source_root: Path) -> None:
    scripts = source_root / "src" / "backend"
    for name in sorted(set(SCRIPT_NAMES.values())):
        path = scripts / name.removesuffix(".ld") / "link.ld"
        text = path.read_text(encoding="utf-8")
        for required in ("ENTRY(_start)", "KEEP(*(.text._start))",
                         "KEEP(*(.text.tc_main))"):
            if required not in text:
                fail(f"{path}: missing linker-script contract {required}")
        if text.count(". = ALIGN(0x1000);") < 3:
            fail(f"{path}: linker output sections are not consistently 4 KiB aligned")
        if name == "arm32.ld" and "KEEP(*(.vectors))" not in text:
            fail(f"{path}: ARM32 vector table is not an explicit link root")


def check_elf_contract(info: dict, symbols: dict[str, int], profile: str,
                       case_id: str) -> None:
    validate_b1_elf(info, case_id)
    expected_entry = symbols.get("_start")
    if expected_entry is None:
        fail(f"{case_id}: missing _start symbol")
    if profile == "arm32-baremetal":
        expected_entry |= 1
    if info["entry"] != expected_entry:
        fail(f"{case_id}: ELF entry {info['entry']:#x} does not match _start "
             f"{expected_entry:#x}")
    code_start, static_region, stack_top = EXPECTED_ANCHORS[profile]
    for name, expected in (("__tc_code_start", code_start),
                           ("__tc_stack_top", stack_top)):
        if symbols.get(name) != expected:
            fail(f"{case_id}: anchor {name} is {symbols.get(name)!r}, expected {expected:#x}")
    data_section = info["sections"].get(".data")
    if data_section is None:
        fail(f"{case_id}: missing .data section")
    if static_region is None:
        static_region = data_section["address"]
    if symbols.get("__tc_static_region") != static_region:
        fail(f"{case_id}: anchor __tc_static_region is "
             f"{symbols.get('__tc_static_region')!r}, expected {static_region:#x}")
    for name in (".text", ".rodata", ".data", ".bss"):
        section = info["sections"].get(name)
        if section is None:
            fail(f"{case_id}: missing output section {name}")
        if section["address"] % 4096 != 0:
            fail(f"{case_id}: output section {name} is not 4 KiB aligned")
    if profile == "arm32-baremetal":
        vectors = info["sections"].get(".vectors")
        if vectors is None or vectors["address"] != 0 or vectors["size"] != 8:
            fail(f"{case_id}: ARM32 vector table layout is invalid")


def parse_archive_undefineds(text: str) -> dict[str, set[str]]:
    members: dict[str, set[str]] = {}
    current = None
    for line in text.splitlines():
        if line.endswith(":") and not line.startswith((" ", "\t")):
            current = line[:-1]
            members[current] = set()
        elif current is not None and line.strip():
            fields = line.split()
            if fields:
                members[current].add(fields[-1])
    return members


def check_archive_members(members: dict[str, set[str]], profile: str) -> None:
    rules = {
        "input.o": (
            {"tc_allocator_libc", "tc_sem_mask", "tc_sem_type_width"},
            {"tc_decimal_to_float_with_allocator", "tc_arena_alloc", "tc_input_read_float",
             "tc_format_int", "tc_format_float"},
        ),
        "runtime_input.o": (
            {"tc_input_init_with_allocator", "tc_input_read_scalar",
             "tc_rt_allocator_int"},
            {"tc_decimal_to_float_with_allocator", "tc_arena_alloc", "tc_format_int",
             "tc_format_float", "tc_rt_read_float32", "tc_rt_read_float64"},
        ),
        "io_read_float.o": (
            {"tc_decimal_to_float_with_allocator", "tc_input_read_token",
             "tc_rt_input_state", "tc_rt_allocator_float"},
            {"tc_format_int", "tc_format_float", "tc_rt_write_int",
             "tc_rt_write_float32", "tc_sem_float_binop",
             "tc_sem_float32_binop", "tc_sem_cast"},
        ),
        "io_write_int.o": (
            {"tc_format_int", "tc_rt_platform_stdout"},
            {"tc_input_init_with_allocator", "tc_input_read_scalar", "tc_decimal_to_float_with_allocator",
             "tc_arena_alloc", "tc_format_float", "tc_sem_float_binop",
             "tc_sem_float32_binop"},
        ),
        "io_write_float.o": (
            {"tc_format_float", "tc_rt_platform_stdout"},
            {"tc_input_init_with_allocator", "tc_input_read_scalar", "tc_decimal_to_float_with_allocator",
             "tc_arena_alloc", "tc_sem_float_binop",
             "tc_sem_float32_binop", "tc_sem_cast"},
        ),
    }
    for member, (required, forbidden) in rules.items():
        symbols = members.get(member)
        if symbols is None:
            fail(f"{profile}: runtime archive is missing {member}")
        missing = sorted(required - symbols)
        if missing:
            fail(f"{profile}: {member} lost required dependencies: {missing}")
        present = sorted(forbidden & symbols)
        if present:
            fail(f"{profile}: {member} has forbidden dependencies: {present}")


def check_archive_isolation(archive: Path, nm: str, profile: str) -> None:
    result = METRICS.run([nm, "--undefined-only", str(archive)],
                         capture_output=True, text=True, check=False)
    if result.returncode != 0:
        fail(f"{profile}: llvm-nm archive inspection failed: {result.stderr}")
    check_archive_members(parse_archive_undefineds(result.stdout), profile)


def check_dependency_closure(case: dict, symbols: dict[str, int],
                             profile: str) -> None:
    directory = case["directory"]
    names = set(symbols)
    forbidden: set[str] = set()
    required: set[str] = set()
    softfloat = {name for name in names if name.startswith("sf_")}

    if directory in {"min_trap", "min_int", "struct", "call_heavy",
                     "funcaddr", "unused", "checked"}:
        forbidden |= softfloat
        forbidden |= {"tc_format_int", "tc_format_float", "tc_input_init_with_allocator",
                      "tc_input_read_token", "tc_decimal_to_float_with_allocator",
                      "tc_arena_alloc", "tc_sem_float_binop",
                      "tc_sem_float32_binop", "tc_rt_read_int",
                      "tc_rt_read_float32", "tc_rt_read_float64",
                      "tc_rt_write_int", "tc_rt_write_float32",
                      "tc_rt_write_float64"}
    elif directory == "io_write_int":
        required.add("tc_rt_write_int")
        forbidden |= {"tc_input_init_with_allocator", "tc_input_read_token",
                      "tc_decimal_to_float_with_allocator", "tc_arena_alloc",
                      "tc_format_float", "tc_sem_float_binop",
                      "tc_sem_float32_binop", "tc_rt_read_int"}
    elif directory == "io_read_int":
        required.add("tc_rt_read_int")
        forbidden |= softfloat
        forbidden |= {"tc_decimal_to_float_with_allocator", "tc_arena_alloc",
                      "tc_format_int", "tc_format_float",
                      "tc_sem_float_binop", "tc_sem_float32_binop",
                      "tc_rt_read_float32", "tc_rt_read_float64"}
    elif directory == "float32":
        required |= {"tc_sem_float32_binop"}
        forbidden |= softfloat
        forbidden |= {"tc_sem_float_binop", "tc_sem_cast", "tc_input_init_with_allocator",
                      "tc_format_int", "tc_format_float"}
    elif directory == "float64":
        required |= softfloat
        forbidden |= {"tc_input_init_with_allocator", "tc_format_int", "tc_format_float"}
    elif directory in {"io_read_float32", "io_read_float64"}:
        required |= {"tc_decimal_to_float_with_allocator", "tc_arena_alloc",
                     "tc_input_init_with_allocator"}
        forbidden |= {"tc_format_int", "tc_format_float"}
        if directory == "io_read_float32":
            forbidden |= softfloat
            forbidden |= {"tc_sem_float_binop", "tc_sem_float32_binop",
                          "tc_sem_cast"}
    elif directory in {"io_write_float32", "io_write_float64"}:
        required.add("tc_format_float")
        forbidden |= {"tc_input_init_with_allocator", "tc_input_read_token",
                      "tc_decimal_to_float_with_allocator", "tc_arena_alloc"}
        if directory == "io_write_float32":
            forbidden |= softfloat
            forbidden |= {"tc_sem_float_binop", "tc_sem_float32_binop",
                          "tc_sem_cast"}

    present = sorted(forbidden & names)
    if present:
        fail(f"{profile} {case['id']}: forbidden runtime dependency survived: "
             f"{present}")
    missing = sorted(required - names)
    if missing:
        fail(f"{profile} {case['id']}: required runtime dependency missing: "
             f"{missing}")
    if directory == "float32":
        helpers = {"tc_rt_float32_binop", "tc_arm32_float32_binop",
                   "tc_riscv32_float32_binop"}
        if not (helpers & names):
            fail(f"{case['id']}: missing type-specific runtime helper")


def check_discarded_sections(case: dict, symbols: dict[str, int],
                             map_text: str, profile: str) -> None:
    if case["directory"] != "unused":
        return
    for discarded in ("tc_function_1", ".text.tc_function_1",
                      ".rodata.tc_unit_2"):
        if discarded in symbols or discarded in map_text:
            fail(f"{profile} {case['id']}: unreferenced function/descriptor "
                 f"survived GC: {discarded}")


def check_bss_sections(case: dict, map_text: str, profile: str) -> None:
    required = {".bss.tc_frames", ".bss.tc_rt_trap_record"}
    readable = case["directory"] in {"io_read_int", "io_read_float32",
                                     "io_read_float64"}
    if readable:
        required |= {".bss.tc_rt_input_state", ".bss.tc_alloc_int"}
        if case["directory"] in {"io_read_float32", "io_read_float64"}:
            required.add(".bss.tc_alloc_float")
    missing = sorted(section for section in required if section not in map_text)
    if missing:
        fail(f"{profile} {case['id']}: missing named BSS sections: {missing}")
    if not readable:
        forbidden = sorted(section for section in
                           (".bss.tc_rt_input_state", ".bss.tc_alloc_int",
                            ".bss.tc_alloc_float")
                           if section in map_text)
        if forbidden:
            fail(f"{profile} {case['id']}: non-read program pulled input BSS: "
                 f"{forbidden}")


def check_bss_sizes(case: dict, sizes: dict[str, int], profile: str) -> None:
    frames = {"aarch64-linux-user": 513, "aarch64-baremetal": 257,
              "arm32-baremetal": 33, "riscv32-baremetal": 65}[profile]
    frame_bytes = 48
    frame_table_bytes = 8 + frames * frame_bytes
    if sizes.get("__tc_frame_table") != frame_table_bytes:
        fail(f"{profile} {case['id']}: frame table is not D+1: "
             f"{sizes.get('__tc_frame_table')} != {frame_table_bytes}")
    directory = case["directory"]
    expected = {"tc_alloc_int": 65536} if directory == "io_read_int" else {}
    if directory in {"io_read_float32", "io_read_float64"}:
        expected = {"tc_alloc_int": 65536, "tc_alloc_float": 393216}
    for name, size in expected.items():
        if sizes.get(name) != size:
            fail(f"{profile} {case['id']}: {name} is {sizes.get(name)}, expected {size}")
    forbidden = {"tc_alloc_int", "tc_alloc_float"} - set(expected)
    present = sorted(name for name in forbidden if name in sizes)
    if present:
        fail(f"{profile} {case['id']}: unnecessary arena BSS survived: {present}")


def check_generated_sections(assembly: str, case: dict, profile: str) -> None:
    required = (".section .text.tc_main", ".section .rodata.tc_unit_",
                ".section .rodata.tc_static_objects",
                ".section .rodata.tc_source_files")
    for section in required:
        if section not in assembly:
            fail(f"{profile} {case['id']}: generated assembly lacks {section}")
    if case["directory"] == "unused":
        for section in (".section .text.tc_function_1",
                        ".section .rodata.tc_unit_2"):
            if section not in assembly:
                fail(f"{profile} {case['id']}: generated assembly lacks "
                     f"discardable section {section}")
    if case["directory"] == "call_heavy" and \
            ".section .text.tc_function_" not in assembly:
        fail(f"{profile} {case['id']}: TC functions lack named sections")


def check_runtime_section_sources(source_root: Path) -> None:
    src = source_root / "src"
    config = (src / "runtime" / "rt_config.h").read_text(encoding="utf-8")
    for required in ("#define TC_RT_MAX_FRAMES (TC_RT_DEPTH_D + 1u)",
                     "#define TC_RT_INT_ARENA_SIZE (64u * 1024u)",
                     "#define TC_RT_FLOAT_ARENA_SIZE (384u * 1024u)",
                     "#define TC_INPUT_TOKEN_CAP 16385u"):
        if required not in config:
            fail(f"{src / 'runtime' / 'rt_config.h'}: missing {required}")
    num = (src / "frontend" / "num.c").read_text(encoding="utf-8")
    if "grown *= 2u" not in num:
        fail(f"{src / 'frontend' / 'num.c'}: big integers lack geometric growth")
    cmake = (src / "CMakeLists.txt").read_text(encoding="utf-8")
    if cmake.count("-ffunction-sections -fdata-sections") < 5:
        fail(f"{src / 'CMakeLists.txt'}: runtime section flags are incomplete")
    for relative, section in (
        ("backend/aarch64/start.S", ".section .text._start"),
        ("backend/arm32/start.S", ".section .text._start"),
        ("backend/riscv32/semi.S",
         ".section .text.tc_rv32_semihost_write0"),
    ):
        path = src / relative
        if section not in path.read_text(encoding="utf-8"):
            fail(f"{path}: missing named section {section}")
    aeabi = (src / "backend/arm32/aeabi_glue.S").read_text(encoding="utf-8")
    for symbol in re.findall(r"\.globl\s+(__aeabi_[A-Za-z0-9_]+)", aeabi):
        section = f".section .text.{symbol}"
        if section not in aeabi:
            fail(f"{src / 'backend/arm32/aeabi_glue.S'}: missing {section}")
    for arch in ("aarch64", "arm32", "riscv32"):
        paths = sorted((src / "backend" / arch).glob("emit*.c"))
        text = "\n".join(path.read_text(encoding="utf-8") for path in paths)
        for section in (".text.tc_main", ".text.tc_function_",
                        ".rodata.tc_unit_", ".rodata.tc_static_objects"):
            if section not in text:
                fail(f"{paths[0]}: missing generated section contract {section}")


def emit_layout(case: dict, profile: str, args: argparse.Namespace,
                work: Path, wrapper: Path, archive: Path) -> dict:
    case_id = case["id"]
    elf = work / f"{case_id}.elf"
    map_path = work / f"{case_id}.map"
    log_path = work / f"{case_id}.args.jsonl"
    environment = os.environ.copy()
    environment.update({
        "TC_LAYOUT_REAL_LD": str(args.ld.absolute()),
        "TC_LAYOUT_MAP": str(map_path),
        "TC_LAYOUT_LOG": str(log_path),
    })
    assembly = work / f"{case_id}.s"
    assembly_command = [str(args.tc_aot.resolve()), f"--profile={profile}"]
    if case.get("checked"):
        assembly_command.append("--checked")
    assembly_command += ["--emit=asm", f"--output={assembly}",
                         str(case["path"] / "root.tc")]
    assembled = METRICS.run(assembly_command, capture_output=True,
                            timeout=args.timeout, check=False)
    if assembled.returncode != 0:
        fail(f"{case_id}: assembly failed: "
             f"{assembled.stderr.decode(errors='replace')[-2000:]}")
    check_generated_sections(assembly.read_text(encoding="utf-8"), case,
                             profile)
    command = [str(args.tc_aot.resolve()), f"--profile={profile}"]
    if case.get("checked"):
        command.append("--checked")
    command += [f"--runtime={archive}", f"--ld={wrapper}", "--emit=elf",
                f"--output={elf}", str(case["path"] / "root.tc")]
    result = METRICS.run(command, capture_output=True, env=environment,
                         timeout=args.timeout, check=False)
    if result.returncode != 0:
        fail(f"{case_id}: link failed: {result.stderr.decode(errors='replace')[-2000:]}")
    if not map_path.is_file() or not log_path.is_file():
        fail(f"{case_id}: linker wrapper did not produce map/argument evidence")
    invocations = [json.loads(line) for line in log_path.read_text().splitlines()]
    if len(invocations) != 1:
        fail(f"{case_id}: expected one linker invocation, got {len(invocations)}")
    check_link_args(invocations[0], profile)
    info = elf_info(elf.read_bytes())
    if info["machine"] != MACHINES[profile]:
        fail(f"{case_id}: wrong ELF machine for {profile}")
    symbols = defined_symbols(elf, str(args.llvm_nm))
    check_elf_contract(info, symbols, profile, case_id)
    for root in ("tc_main", "__tc_code_end"):
        if root not in symbols:
            fail(f"{case_id}: missing root/anchor {root}")
    if case["directory"] == "funcaddr" and "tc_function_0" not in symbols:
        fail(f"{case_id}: funcaddr relocation target was discarded")
    if case["directory"] == "icf":
        if "tc_function_0" not in symbols or "tc_function_1" not in symbols:
            fail(f"{case_id}: identical functions were not both retained")
        if symbols["tc_function_0"] == symbols["tc_function_1"]:
            fail(f"{case_id}: identical function entries were folded")
    members = mapped_members(map_path)
    if not {"runtime_core.o", "runtime_memory.o", "start.o"} <= members:
        fail(f"{case_id}: required runtime members missing from map: {sorted(members)}")
    if "layout_unused.o" in members:
        fail(f"{case_id}: unreferenced archive member was extracted")
    if "tc_layout_unused" in symbols:
        fail(f"{case_id}: unreferenced archive symbol reached the ELF")
    check_dependency_closure(case, symbols, profile)
    map_text = map_path.read_text(encoding="utf-8", errors="replace")
    check_discarded_sections(case, symbols, map_text, profile)
    check_bss_sections(case, map_text, profile)
    sizes = defined_symbol_sizes(elf, str(args.llvm_nm))
    check_bss_sizes(case, sizes, profile)
    return {"id": case_id, "profile": profile, "entry": info["entry"],
            "bss_sizes": {name: sizes[name] for name in
                          ("__tc_frame_table", "tc_alloc_int", "tc_alloc_float")
                          if name in sizes},
            "load_alignments": [load["align"] for load in info["load_segments"]],
            "section_addresses": {name: info["sections"][name]["address"]
                                  for name in (".text", ".rodata", ".data", ".bss")},
            "mapped_members": sorted(members), "roots": sorted(symbols.keys() & {
                "_start", "tc_main", "tc_function_0", "tc_function_1",
                "__tc_code_start", "__tc_code_end", "__tc_static_region",
                "__tc_stack_top"})}


def emit_flat(case: dict, profile: str, args: argparse.Namespace,
              work: Path, wrapper: Path, archive: Path) -> dict:
    case_id = case["id"]
    images = []
    invocations = []
    for repeat in range(2):
        image = work / (f"{case_id}.flat.repeat" if repeat else f"{case_id}.flat")
        map_path = work / f"{case_id}.flat{repeat}.map"
        log_path = work / f"{case_id}.flat{repeat}.args.jsonl"
        environment = os.environ.copy()
        environment.update({
            "TC_LAYOUT_REAL_LD": str(args.ld.absolute()),
            "TC_LAYOUT_MAP": str(map_path),
            "TC_LAYOUT_LOG": str(log_path),
        })
        command = [str(args.tc_aot.resolve()), f"--profile={profile}",
                   f"--runtime={archive}", f"--ld={wrapper}", "--emit=flat",
                   f"--output={image}", str(case["path"] / "root.tc")]
        result = METRICS.run(command, capture_output=True, env=environment,
                             timeout=args.timeout, check=False)
        if result.returncode != 0:
            fail(f"{case_id}: flat link failed: "
                 f"{result.stderr.decode(errors='replace')[-2000:]}")
        if not image.is_file() or image.stat().st_size == 0:
            fail(f"{case_id}: flat image is missing or empty")
        if not map_path.is_file() or not log_path.is_file():
            fail(f"{case_id}: flat linker wrapper did not produce evidence")
        recorded = [json.loads(line) for line in log_path.read_text().splitlines()]
        if len(recorded) != 1:
            fail(f"{case_id}: expected one flat linker invocation")
        check_link_args(recorded[0], profile)
        if "--oformat=binary" not in recorded[0]:
            fail(f"{case_id}: flat link lost --oformat=binary")
        members = mapped_members(map_path)
        if not {"runtime_core.o", "runtime_memory.o", "start.o"} <= members:
            fail(f"{case_id}: flat link lost required runtime members")
        if "layout_unused.o" in members:
            fail(f"{case_id}: flat link extracted an unreferenced archive member")
        invocations.append(recorded[0])
        images.append(image.read_bytes())
    if images[0] != images[1]:
        fail(f"{case_id}: repeated flat image is not byte-identical")
    return {"id": case_id, "profile": profile, "flat_bytes": len(images[0]),
            "flat_sha256": hashlib.sha256(images[0]).hexdigest(),
            "repeat_identical": True}


def write_icf_case(root: Path) -> dict:
    case_dir = root / "generated-icf"
    case_dir.mkdir()
    (case_dir / "root.tc").write_text(
        "#program\n"
        "import lib\n"
        "var fp: fnptr<int32, int32> = funcaddr lib.one\n"
        "var fp2: fnptr<int32, int32> = funcaddr lib.two\n"
        "unsafe then\n"
        "var a: int32 = call_indirect fp, 41\n"
        "var b: int32 = call_indirect fp2, 41\n"
        "var ok: bool = eq int32, a, b\n"
        "_ = br_if ok, done\n"
        "_ = trap\n"
        "label done:\n"
        "end\n", encoding="ascii")
    (case_dir / "lib.tc").write_text(
        "#lib\n"
        "public func one(x: int32) int32 then\n"
        "var r: int32 = add int32, x, 1\n"
        "_ = return r\n"
        "end\n"
        "public func two(x: int32) int32 then\n"
        "var r: int32 = add int32, x, 1\n"
        "_ = return r\n"
        "end\n", encoding="ascii")
    return {"id": "TC-SIZE-S11-ICF", "directory": "icf", "path": case_dir}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tc-aot", required=True, type=Path)
    parser.add_argument("--clang", required=True, type=Path)
    parser.add_argument("--llvm-ar", required=True, type=Path)
    parser.add_argument("--llvm-nm", required=True, type=Path)
    parser.add_argument("--ld", required=True, type=Path)
    parser.add_argument("--fixtures", required=True, type=Path)
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--profiles", nargs="+", choices=PROFILES, default=list(PROFILES))
    parser.add_argument("--cases", nargs="+",
                        help="fixture directories to check (default: all 15)")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args(argv)
    if args.timeout < 1 or args.jobs < 1:
        parser.error("--timeout and --jobs must be positive")
    args.work_dir.mkdir(parents=True, exist_ok=True)
    source_root = (args.source_root or args.fixtures.resolve().parents[2]).resolve()
    check_linker_scripts(source_root)
    check_runtime_section_sources(source_root)
    cases = {case["directory"]: case for case in load_cases(args.fixtures)}
    if args.cases:
        unknown = sorted(set(args.cases) - set(cases))
        if unknown:
            parser.error(f"unknown fixture directories: {', '.join(unknown)}")
        selected = [cases[name] for name in args.cases]
    else:
        selected = list(cases.values())
    records = []
    with tempfile.TemporaryDirectory(prefix="tc-runtime-layout-",
                                     dir=args.work_dir) as temporary:
        root = Path(temporary)
        wrapper = root / "ld-wrapper"
        wrapper.write_text(LINK_WRAPPER.format(python=sys.executable), encoding="utf-8")
        wrapper.chmod(0o755)
        icf_case = write_icf_case(root)
        prepared = {}
        for profile in args.profiles:
            work = root / profile
            work.mkdir()
            sentinel = work / "layout_unused.c"
            sentinel.write_text("int tc_layout_unused(void) { return 73; }\n",
                                encoding="ascii")
            sentinel_obj = work / "layout_unused.o"
            result = METRICS.run(
                [str(args.clang.resolve()), *TARGET_FLAGS[profile], "-c",
                 str(sentinel), "-o", str(sentinel_obj)],
                capture_output=True, timeout=args.timeout, check=False)
            if result.returncode != 0:
                fail(f"{profile}: sentinel compile failed: {result.stderr!r}")
            resources = args.tc_aot.resolve().parent / "resources" / "runtimes"
            archive = work / RUNTIME_NAMES[profile]
            shutil.copy2(resources / RUNTIME_NAMES[profile], archive)
            check_archive_isolation(archive, str(args.llvm_nm), profile)
            result = METRICS.run(
                [str(args.llvm_ar.resolve()), "r", str(archive), str(sentinel_obj)],
                capture_output=True, timeout=args.timeout, check=False)
            if result.returncode != 0:
                fail(f"{profile}: sentinel archive update failed: {result.stderr!r}")
            prepared[profile] = (work, archive)

        tasks = []
        for profile in args.profiles:
            work, archive = prepared[profile]
            for case in selected:
                tasks.append(("elf", case, profile, work, archive))
            min_int = cases["min_int"]
            if min_int in selected:
                tasks.append(("flat", min_int, profile, work, archive))
            tasks.append(("elf", icf_case, profile, work, archive))

        def run_task(task):
            kind, case, profile, work, archive = task
            if kind == "flat":
                return emit_flat(case, profile, args, work, wrapper, archive)
            return emit_layout(case, profile, args, work, wrapper, archive)

        if args.jobs == 1:
            records = [run_task(task) for task in tasks]
        else:
            with ThreadPoolExecutor(max_workers=min(args.jobs, len(tasks))) as pool:
                records = list(pool.map(run_task, tasks))
        for record in records:
            if "flat_sha256" in record:
                print(f"M3 {record['profile']} {record['id']}: flat repeat OK")
            elif record["id"] == icf_case["id"]:
                print(f"M3 {record['profile']} {record['id']}: distinct entries OK")
            else:
                print(f"M3 {record['profile']} {record['id']}: alignment/GC/roots OK")
    output = args.work_dir / "runtime-layout.json"
    output.write_text(json.dumps({"schema": 1, "kind": "M3", "checks": records},
                                 indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"runtime layout: {len(records)} checks -> {output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, ValueError) as error:
        print(f"runtime layout: {error}", file=sys.stderr)
        raise SystemExit(1)
    finally:
        METRICS.finish()
