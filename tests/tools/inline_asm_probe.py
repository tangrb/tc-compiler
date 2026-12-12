#!/usr/bin/env python3
"""Independent FD/M0a inline-assembly toolchain and object-audit probes."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROFILES = ("aarch64-linux-user", "aarch64-baremetal", "arm32-baremetal", "riscv32-baremetal")


class ProbeError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ProbeError(message)


def run(command: list[str], timeout: int = 60, expect: int | tuple[int, ...] = 0) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise ProbeError(f"timeout: {command}") from exc
    allowed = (expect,) if isinstance(expect, int) else expect
    require(result.returncode in allowed,
            f"status {result.returncode}, expected {allowed}: {command}\n"
            f"{result.stderr.decode('utf-8', 'replace')[-2000:]}")
    return result


def elf_object(path: Path) -> tuple[list[dict], list[dict]]:
    data = path.read_bytes()
    require(data[:4] == b"\x7fELF" and data[5] == 1, f"not little-endian ELF: {path}")
    wide = data[4] == 2
    if wide:
        header = struct.unpack_from("<HHIQQQIHHHHHH", data, 16)
        sym_format = "<IBBHQQ"
        rela_format, rel_format = "<QQq", "<QQ"
    else:
        header = struct.unpack_from("<HHIIIIIHHHHHH", data, 16)
        sym_format = "<IIIBBH"
        rela_format, rel_format = "<IIi", "<II"
    shoff, shentsize, shnum = header[5], header[10], header[11]
    sh_format = "<IIQQQQIIQQ" if wide else "<IIIIIIIIII"
    sections = [struct.unpack_from(sh_format, data, shoff + i * shentsize) for i in range(shnum)]

    def cstring(table: bytes, offset: int) -> str:
        return table[offset:table.find(b"\0", offset)].decode("utf-8", "replace")

    symbols: list[dict] = []
    symbol_tables: dict[int, list[dict]] = {}
    for section_index, section in enumerate(sections):
        if section[1] not in (2, 11):
            continue
        strings_section = sections[section[6]]
        strings = data[strings_section[4]:strings_section[4] + strings_section[5]]
        table = []
        for index, offset in enumerate(range(section[4], section[4] + section[5], section[9])):
            fields = struct.unpack_from(sym_format, data, offset)
            if wide:
                name, info, other, shndx, value, size = fields
            else:
                name, value, size, info, other, shndx = fields
            symbol = {"name": cstring(strings, name), "bind": info >> 4,
                      "type": info & 15, "shndx": shndx, "section": section_index,
                      "symtab": section_index, "index": index}
            table.append(symbol)
            symbols.append(symbol)
        symbol_tables[section_index] = table

    relocations = []
    for section in sections:
        if section[1] not in (4, 9):
            continue
        entry_format = rela_format if section[1] == 4 else rel_format
        table = symbol_tables.get(section[6], [])
        for offset in range(section[4], section[4] + section[5], section[9]):
            fields = struct.unpack_from(entry_format, data, offset)
            symbol_index = fields[1] >> (32 if wide else 8)
            require(symbol_index < len(table), "relocation symbol index out of range")
            relocations.append({"symbol": table[symbol_index], "offset": fields[0]})
    return symbols, relocations


def elf_sections(path: Path) -> dict:
    data = path.read_bytes()
    require(data[:4] == b"\x7fELF" and data[5] == 1, f"not little-endian ELF: {path}")
    wide = data[4] == 2
    if wide:
        require(len(data) >= 64, "truncated ELF64 header")
        shoff = struct.unpack_from("<Q", data, 40)[0]
        shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 58)
        sh_format = "<IIQQQQIIQQ"
    else:
        require(len(data) >= 52, "truncated ELF32 header")
        shoff = struct.unpack_from("<I", data, 32)[0]
        shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 46)
        sh_format = "<IIIIIIIIII"
    require(shentsize >= struct.calcsize(sh_format) and shnum > 0 and shstrndx < shnum,
            "invalid ELF section table")
    require(shoff + shentsize * shnum <= len(data), "ELF section table out of range")
    sections = [struct.unpack_from(sh_format, data, shoff + i * shentsize) for i in range(shnum)]
    strings_section = sections[shstrndx]
    strings = data[strings_section[4]:strings_section[4] + strings_section[5]]
    result = []
    for section in sections:
        name_offset = section[0]
        require(name_offset < len(strings), "ELF section name out of range")
        end = strings.find(b"\0", name_offset)
        require(end >= 0, "unterminated ELF section name")
        result.append({"name": strings[name_offset:end].decode("utf-8", "replace"),
                       "size": section[5], "type": section[1]})
    return {"sections": result, "bss_size": sum(item["size"] for item in result if item["name"] == ".bss")}


def audit_raw_object(path: Path, forbidden_section_ref: bool = False) -> dict:
    symbols, relocations = elf_object(path)
    sources = {"raw": 0, "compiler": 0, "assembler": 0}
    for symbol in symbols:
        name = symbol["name"]
        require(symbol["bind"] not in (2, 3), f"raw weak/common symbol: {name}")
        if not name and symbol["index"] == 0:
            continue
        if name.startswith("$") or (symbol["type"] == 3 and not name):
            sources["assembler"] += 1
            continue
        if name == "_start" or (name.startswith(".Ltc_") and symbol["bind"] == 0):
            sources["compiler"] += 1
            continue
        if symbol["shndx"] == 0 and name:
            require(not name.startswith((".", "tc_", "__tc_")), f"raw reserved undefined: {name}")
            require(name == "asm_external_symbol", f"raw symbol outside allowlist: {name}")
            sources["raw"] += 1
            continue
        raise ProbeError(f"raw symbol definition outside managed namespace: {name}")
    section_refs = [item for item in relocations if item["symbol"]["type"] == 3]
    if forbidden_section_ref:
        require(bool(section_refs), "section mutation was not observed")
        raise ProbeError("raw section reference accepted")
    require(not section_refs, "raw section reference accepted")
    return {"symbols": len(symbols), "raw_section_refs": 0,
            "source_symbols": sources, "relocations": len(relocations)}


AARCH64 = r'''
.section .text._start,"ax",%progbits
.p2align 2
.globl _start
.type _start,%function
_start:
    mov x29, #0
    mov x30, #0
    ldr x1, =__stack_top
    mov sp, x1
    mov x0, #7
    mov x1, #5
    bl asm_probe
    cmp x0, #12
    b.ne 1f
    ldr x1, =pass_message
    b 2f
1:  ldr x1, =fail_message
2:  mov x0, #0x04
    hlt #0xf000
    ldr x1, =exit_block
    mov x0, #0x20
    hlt #0xf000
    ldr x1, =0x20026
    mov x0, #0x18
    hlt #0xf000
.size _start, .-_start
.section .rodata,"a",%progbits
pass_message:
.asciz "PASS\n"
fail_message:
.asciz "FAIL\n"
.section .data,"aw",%progbits
exit_block:
.word 0x20000
.word 0
.section .text.asm_probe,"ax",%progbits
.p2align 2
.type asm_probe,%function
asm_probe:
    stp x29, x30, [sp, #-16]!
    stp x19, x20, [sp, #-16]!
    mov x3, sp
    and x3, x3, #15
    cbnz x3, 1f
    add x2, x0, x1
    mov x9, #123
    mov x19, #456
.Ltc_asm_probe:
    cmp x2, #12
    b.ne 1f
    mov x0, x2
    b 2f
1:  mov x0, #0
2:  ldp x19, x20, [sp], #16
    ldp x29, x30, [sp], #16
    ret
.size asm_probe, .-asm_probe
'''

ARM32 = r'''
.syntax unified
.cpu cortex-m7
.thumb
.section .vectors,"ax"
.p2align 2
.globl __vector_table
__vector_table:
.word __stack_top
.word _start
.section .text._start,"ax",%progbits
.p2align 2
.globl _start
.thumb_func
.type _start,%function
_start:
    ldr sp, =__stack_top
    movs r0, #7
    movs r1, #5
    bl asm_probe
    cmp r0, #12
    bne 1f
    ldr r1, =pass_message
    b 2f
1:  ldr r1, =fail_message
2:  movs r0, #0x04
    bkpt 0xab
    ldr r1, =0x20026
    movs r0, #0x18
    bkpt 0xab
.size _start, .-_start
.section .rodata,"a",%progbits
pass_message:
.asciz "PASS\n"
fail_message:
.asciz "FAIL\n"
.section .text.asm_probe,"ax",%progbits
.p2align 2
.globl asm_probe
.thumb_func
.type asm_probe,%function
asm_probe:
    push {r4, lr}
    mov r3, sp
    movs r2, #7
    ands r3, r3, r2
    bne 1f
    adds r2, r0, r1
    mov r12, #123
    movs r4, #456
.Ltc_asm_probe:
    cmp r2, #12
    bne 1f
    mov r0, r2
    b 2f
1:  movs r0, #0
2:  pop {r4, pc}
.size asm_probe, .-asm_probe
'''

RISCV32 = r'''
.section .text._start,"ax",@progbits
.p2align 2
.globl _start
.type _start,@function
_start:
    .option push
    .option norelax
    la sp, __stack_top
    .option pop
    li a0, 7
    li a1, 5
    call asm_probe
    li t0, 12
    beq a0, t0, 1f
    li t1, 0x3333
    j 2f
1:  li t1, 0x5555
2:  li t0, 0x100000
    sw t1, 0(t0)
1:  j 1b
.size _start, .-_start
.section .text.asm_probe,"ax",@progbits
.p2align 2
.globl asm_probe
.type asm_probe,@function
asm_probe:
    addi sp, sp, -16
    sw ra, 0(sp)
    andi t0, sp, 15
    bnez t0, 1f
    add t1, a0, a1
    li t2, 123
    li s0, 456
.Ltc_asm_probe:
    li t0, 12
    bne t1, t0, 1f
    mv a0, t1
    j 2f
1:  li a0, 0
2:  lw ra, 0(sp)
    addi sp, sp, 16
    ret
.size asm_probe, .-asm_probe
'''


def linker_script(profile: str) -> str:
    if profile == "arm32-baremetal":
        return '''ENTRY(_start)
__stack_top = 0x00400000;
SECTIONS {
 . = 0; .vectors : { KEEP(*(.vectors)) }
 . = 0x1000; .text : { *(.text*) }
 . = 0x100000; .rodata : { *(.rodata*) }
 .data : { *(.data*) }
 .bss : { *(.bss*) }
 /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
'''
    base = "0x80000000" if profile == "riscv32-baremetal" else "0x40000000"
    stack = "0x88000000" if profile == "riscv32-baremetal" else "0x44000000"
    return f'''ENTRY(_start)
__stack_top = {stack};
SECTIONS {{
 . = {base}; .text : {{ *(.text*) }}
 .rodata : {{ *(.rodata*) }}
 .data : {{ *(.data*) }}
 .bss : {{ *(.bss*) }}
 /DISCARD/ : {{ *(.comment) *(.note*) *(.eh_frame*) }}
}}
'''


def compile_flags(profile: str) -> list[str]:
    if profile.startswith("aarch64"):
        target = "aarch64-linux-gnu" if profile == "aarch64-linux-user" else "aarch64-none-elf"
        return ["-target", target, "-march=armv8-a"]
    if profile == "arm32-baremetal":
        return ["-target", "armv7m-none-eabi", "-mcpu=cortex-m7", "-mfpu=fpv5-d16",
                "-mfloat-abi=softfp", "-mthumb"]
    return ["-target", "riscv32-unknown-elf", "-march=rv32imafdc", "-mabi=ilp32",
            "-mcmodel=medany", "-mno-relax"]


def source_for(profile: str) -> str:
    return ARM32 if profile == "arm32-baremetal" else RISCV32 if profile == "riscv32-baremetal" else AARCH64


def qemu_command(qemu: str, image: Path, profile: str, work: Path) -> list[str]:
    machine = "mps2-an500" if profile == "arm32-baremetal" else "virt"
    cpu = {"aarch64-linux-user": "cortex-a53", "aarch64-baremetal": "cortex-a53",
           "arm32-baremetal": "cortex-m7", "riscv32-baremetal": "rv32"}[profile]
    command = [qemu, "-M", machine, "-cpu", cpu, "-m", "16M" if profile == "arm32-baremetal" else "256M",
               "-display", "none", "-monitor", "none", "-serial", "none"]
    if profile == "riscv32-baremetal":
        return command + ["-bios", "none", "-kernel", str(image)]
    return command + ["-semihosting-config", "enable=on,target=native,chardev=semio",
                      "-chardev", "stdio,id=semio", "-kernel", str(image)]


def raw_lexical_sample(line: str) -> str | None:
    """Independent frozen-boundary sample classifier, not a product parser."""
    if any(ord(char) > 0x7f or ord(char) == 0 for char in line):
        return "TC_CE_SYNTAX"
    if any(token in line for token in (";", "/*", "*/")):
        return "TC_CE_SYNTAX"
    prefix = re.sub(r"^(?:[ \t]*@@[A-Za-z_][A-Za-z0-9_]*:[ \t]*)+", "", line)
    numeric_definition = re.match(r"^[ \t]*[0-9]+[ \t]*:", prefix)
    if numeric_definition:
        return "TC_CE_SYNTAX" if re.match(r"^[ \t]*[0-9]+[ \t]*:[ \t]*\.", prefix) else "TC_CE_ASM_LABEL"
    if re.match(r"^[ \t]*\.[A-Za-z0-9_.$]*[ \t]*:", prefix):
        return "TC_CE_SYNTAX"
    if re.match(r"^[ \t]*\.(?:incbin|include|section|globl|loc|macro|weak|comm|file|cfi_)\b", prefix):
        return "TC_CE_SYNTAX"
    if re.match(r"^[ \t]*(?:[A-Za-z_][A-Za-z0-9_]*)[ \t]*:", prefix):
        return "TC_CE_ASM_LABEL"
    if re.match(r"^[ \t]*[A-Za-z_][A-Za-z0-9_]*[ \t]*=", prefix):
        return "TC_CE_ASM_SYMBOL"
    if re.search(r"(?<![A-Za-z0-9_#$.])[0-9]+[fFbB](?![A-Za-z0-9_#$.])", line):
        return "TC_CE_ASM_LABEL"
    if re.search(r"(?<![A-Za-z0-9_.$])\.[A-Za-z0-9_.$]*", line):
        return "TC_CE_ASM_SYMBOL"
    if re.search(r"(?<![A-Za-z0-9_.$])(?:tc_|__tc_)", line):
        return "TC_CE_ASM_SYMBOL"
    if "@@" in line and not re.fullmatch(r"[ \t]*@@[A-Za-z_][A-Za-z0-9_]*:", line):
        return "TC_CE_ASM_LABEL"
    index = 0
    while index < len(line):
        if line[index] != "%":
            index += 1
        elif line.startswith("%%", index):
            index += 2
        elif index + 1 < len(line) and line[index + 1] == "0":
            index += 2
            if index < len(line) and re.match(r"[A-Za-z0-9_]", line[index]):
                return "TC_CE_ASM_OPERAND"
        elif index + 1 < len(line) and line[index + 1] in "123456789":
            index += 2
            while index < len(line) and line[index].isdigit():
                index += 1
            if index < len(line) and re.match(r"[A-Za-z0-9_]", line[index]):
                return "TC_CE_ASM_OPERAND"
        else:
            return "TC_CE_ASM_OPERAND"
    return None


def lexical_selftest() -> int:
    samples = {
        ".5": "TC_CE_ASM_SYMBOL", "0.5": None, ".": "TC_CE_ASM_SYMBOL",
        "/* .incbin */": "TC_CE_SYNTAX", '/* "x" */': "TC_CE_SYNTAX",
        "1:": "TC_CE_ASM_LABEL", "1 :": "TC_CE_ASM_LABEL", "1\t:": "TC_CE_ASM_LABEL",
        "1f": "TC_CE_ASM_LABEL", "0x1b": None, "foo:": "TC_CE_ASM_LABEL",
        ".Lfoo": "TC_CE_ASM_SYMBOL", ".text": "TC_CE_ASM_SYMBOL",
        "foo = 1": "TC_CE_ASM_SYMBOL", "@@loop:": None, "@@loop :": "TC_CE_ASM_LABEL",
        "%0": None, "%%": None, "%%%0": None, "%01": "TC_CE_ASM_OPERAND",
        "%0x": "TC_CE_ASM_OPERAND", ".incbin \"x\"": "TC_CE_SYNTAX",
        "$foo: .incbin": "TC_CE_ASM_SYMBOL", "// 1f": "TC_CE_ASM_LABEL",
        '// ".Lfoo"': "TC_CE_ASM_SYMBOL", "// tc_rt_i_secret": "TC_CE_ASM_SYMBOL",
        ".Lfoo:": "TC_CE_SYNTAX", "\x80": "TC_CE_SYNTAX",
    }
    for line, expected in samples.items():
        require(raw_lexical_sample(line) == expected, f"lexical sample {line!r}")
    return len(samples)


def build_baseline(args: argparse.Namespace, profile: str, protocol: dict) -> dict:
    work = args.work_dir / "baseline" / profile
    work.mkdir(parents=True, exist_ok=True)
    source = work / "main.tc"
    source.write_text(protocol["baseline_source"], encoding="utf-8")
    artifacts = {}
    for kind in protocol["artifacts"]:
        paths = []
        for iteration in range(protocol["repeat"]):
            output = work / f"run{iteration}.{kind}"
            run([str(args.tc_aot.resolve()), f"--profile={profile}", f"--emit={kind}",
                 f"--output={output}", str(source)], timeout=args.timeout)
            require(output.is_file(), f"missing {profile} {kind} artifact")
            paths.append(output)
        require(paths[0].read_bytes() == paths[1].read_bytes(),
                f"{profile} {kind} baseline is not repeatable")
        artifacts[kind] = hashlib.sha256(paths[0].read_bytes()).hexdigest()
    elf_metrics = elf_sections(work / "run0.elf")
    undefined = run([args.llvm_nm, "--undefined-only", str(work / "run0.elf")]).stdout.decode().splitlines()
    require(not [line for line in undefined if line.strip() and not line.startswith("W")],
            f"{profile} baseline has unresolved symbols: {undefined}")
    return {"profile": profile, "artifacts": artifacts, "bss_size": elf_metrics["bss_size"],
            "sections": elf_metrics["sections"], "undefined_symbols": undefined}


def build_profile(args: argparse.Namespace, profile: str) -> dict:
    work = args.work_dir / profile
    work.mkdir(parents=True, exist_ok=True)
    source = work / "probe.S"
    script = work / "link.ld"
    obj = work / "probe.o"
    image = work / "probe.elf"
    source.write_text(source_for(profile), encoding="utf-8")
    script.write_text(linker_script(profile), encoding="utf-8")
    common = [args.clang, *compile_flags(profile), "-ffreestanding", "-fno-builtin",
              "-fno-stack-protector", "-O2"]
    run([*common, "-c", str(source), "-o", str(obj)])
    run([args.lld, "-T", str(script), "--no-relax", str(obj), "-o", str(image)])
    qemu = {"aarch64-linux-user": args.qemu_aarch64, "aarch64-baremetal": args.qemu_aarch64,
            "arm32-baremetal": args.qemu_arm, "riscv32-baremetal": args.qemu_riscv}[profile]
    qemu_result = run(qemu_command(qemu, image, profile, work), timeout=args.timeout,
                      expect=0 if profile == "riscv32-baremetal" else (0, 1))
    if profile != "riscv32-baremetal":
        require(qemu_result.stdout == b"PASS\n",
                f"{profile} probe did not observe PASS: {qemu_result.stdout!r}")
    raw = work / "raw_symbols.S"
    raw_return = "bx lr" if profile == "arm32-baremetal" else "ret"
    raw_call = "call asm_external_symbol" if profile == "riscv32-baremetal" else "bl asm_external_symbol"
    raw.write_text('.section .text._start,"ax",%progbits\n.globl _start\n_start:\n'
                   f' {raw_call}\n.Ltc_asm_local:\n {raw_return}\n', encoding="utf-8")
    raw_obj = work / "raw_symbols.o"
    run([*common, "-c", str(raw), "-o", str(raw_obj)])
    archive = work / "libraw.a"
    run([args.llvm_ar, "rcs", str(archive), str(raw_obj)])
    members = run([args.llvm_ar, "t", str(archive)]).stdout.decode().splitlines()
    require(members == ["raw_symbols.o"], f"{profile} archive members: {members}")
    audit = audit_raw_object(raw_obj)
    audit["archive_members"] = members
    bad = work / "raw_section.S"
    section_word = ".word .text" if profile == "arm32-baremetal" else ".quad .text"
    bad.write_text('.section .text._start,"ax",%progbits\n.globl _start\n_start:\n'
                   f' {section_word}\n {raw_return}\n', encoding="utf-8")
    bad_obj = work / "raw_section.o"
    run([*common, "-c", str(bad), "-o", str(bad_obj)])
    try:
        audit_raw_object(bad_obj, forbidden_section_ref=True)
    except ProbeError as exc:
        require("raw section reference accepted" in str(exc), f"unexpected object audit: {exc}")
    else:
        raise ProbeError("raw section-reference mutation escaped audit")
    definition = work / "raw_definition.S"
    definition.write_text('.section .text._start,"ax",%progbits\n.globl _start\n_start:\n'
                          f' {raw_return}\n.globl raw_forbidden\nraw_forbidden:\n {raw_return}\n',
                          encoding="utf-8")
    definition_obj = work / "raw_definition.o"
    run([*common, "-c", str(definition), "-o", str(definition_obj)])
    try:
        audit_raw_object(definition_obj)
    except ProbeError as exc:
        require("raw symbol definition" in str(exc), f"unexpected definition audit: {exc}")
    else:
        raise ProbeError("raw symbol-definition mutation escaped audit")
    reserved = work / "raw_reserved.S"
    reserved.write_text('.section .text._start,"ax",%progbits\n.globl _start\n_start:\n'
                        f' {raw_call.replace("asm_external_symbol", "tc_rt_i_secret")}\n {raw_return}\n',
                        encoding="utf-8")
    reserved_obj = work / "raw_reserved.o"
    run([*common, "-c", str(reserved), "-o", str(reserved_obj)])
    try:
        audit_raw_object(reserved_obj)
    except ProbeError as exc:
        require("raw reserved undefined" in str(exc), f"unexpected reserved audit: {exc}")
    else:
        raise ProbeError("raw reserved-symbol mutation escaped audit")
    return {"profile": profile, "result": "PASS", "object_audit": audit,
            "negative_object_cases": 3, "sha256": hashlib.sha256(image.read_bytes()).hexdigest()}


def check(args: argparse.Namespace) -> dict:
    lexical = lexical_selftest()
    protocol = json.loads((ROOT / "tests/fixtures/inline_asm/m0a_protocol.json").read_text(encoding="utf-8"))
    require(protocol["schema"] == 1 and protocol["status"] == "frozen", "M0a protocol status")
    require(tuple(protocol["profiles"]) == PROFILES, "M0a protocol profiles")
    require(protocol["artifacts"] == ["asm", "elf", "flat"], "M0a protocol artifacts")
    require(protocol["repeat"] == 2 and protocol["formal_b0"] == "M0b", "M0a protocol baseline")
    reports = [build_profile(args, profile) for profile in PROFILES]
    baseline = [build_baseline(args, profile, protocol) for profile in PROFILES]
    return {"schema": 1, "result": "PASS", "lexical_samples": lexical,
            "profiles": reports, "baseline": baseline,
            "scope": "external toolchain feasibility and B0 protocol only"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--clang", required=True)
    parser.add_argument("--lld", required=True)
    parser.add_argument("--llvm-ar", required=True)
    parser.add_argument("--llvm-nm", required=True)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--qemu-aarch64", required=True)
    parser.add_argument("--qemu-arm", required=True)
    parser.add_argument("--qemu-riscv", required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=60)
    args = parser.parse_args(argv)
    try:
        report = check(args)
    except (ProbeError, OSError, struct.error) as exc:
        print(f"inline-asm probe: {exc}", file=sys.stderr)
        return 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
