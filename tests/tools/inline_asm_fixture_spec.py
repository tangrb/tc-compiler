#!/usr/bin/env python3
"""Semantic fixture specification for the 0.0.50 inline-assembly admission manifest."""

from __future__ import annotations

import re

AOT_PROFILES = (
    "aarch64-linux-user",
    "aarch64-baremetal",
    "arm32-baremetal",
    "riscv32-baremetal",
)
VM_PROFILES = ("w32", "w64")
ALL_PROFILES = AOT_PROFILES + VM_PROFILES
SELECTORS = ("aarch64", "arm32", "riscv32")
# The released 0.0.50 plan stays immutable; 0.0.54 makes raw-body line
# comments opaque, so the current corpus carries this explicit delta.
CURRENT_STANDARD_CASE_OVERRIDES = {
    "TC-ASM-0037": {
        "expectation": "`end` 尾随空白合法；行尾注释使该行成为 raw line 并报告 `TC_CE_SYNTAX`，缺 `end` 报告 `TC_CE_MISSING_END`",
        "expectation_source": "TC开发计划-0.0.50.md 附录 A TC-ASM-0037；TC语言及编译器标准-0.0.54.md §2.2/§7.2",
    },
}


def current_case_expectation(case_id: str, default: str) -> str:
    return CURRENT_STANDARD_CASE_OVERRIDES.get(case_id, {}).get("expectation", default)


def current_expectation_source(case_id: str, default: str) -> str:
    return CURRENT_STANDARD_CASE_OVERRIDES.get(case_id, {}).get("expectation_source", default)


TARGET_COMBOS = (
    ("aarch64", ("aarch64-linux-user", "aarch64-baremetal")),
    ("arm32", ("arm32-baremetal",)),
    ("riscv32", ("riscv32-baremetal",)),
)
COMPATIBLE_PROFILES = {
    "aarch64": frozenset(("aarch64-linux-user", "aarch64-baremetal")),
    "arm32": frozenset(("arm32-baremetal",)),
    "riscv32": frozenset(("riscv32-baremetal",)),
}

CASE_CONTRACTS = {
    "TC-ASM-0001": ("ASM-C-001", "ASM-C-010", "ASM-C-013", "ASM-C-032"),
    "TC-ASM-0002": ("ASM-C-001", "ASM-C-010", "ASM-C-013", "ASM-C-032"),
    "TC-ASM-0003": ("ASM-C-001", "ASM-C-010", "ASM-C-013", "ASM-C-032"),
    "TC-ASM-0004": ("ASM-C-013", "ASM-C-014", "ASM-C-015"),
    "TC-ASM-0005": ("ASM-C-013",),
    "TC-ASM-0006": ("ASM-C-015",),
    "TC-ASM-0007": ("ASM-C-013", "ASM-C-031"),
    "TC-ASM-0008": ("ASM-C-013", "ASM-C-031", "ASM-C-032"),
    "TC-ASM-0009": ("ASM-C-014",),
    "TC-ASM-0010": ("ASM-C-014",),
    "TC-ASM-0011": ("ASM-C-014", "ASM-C-033"),
    "TC-ASM-0012": ("ASM-C-021", "ASM-C-060"),
    "TC-ASM-0013": ("ASM-C-012",),
    "TC-ASM-0014": ("ASM-C-012",),
    "TC-ASM-0015": ("ASM-C-012",),
    "TC-ASM-0016": ("ASM-C-011",),
    "TC-ASM-0017": ("ASM-C-011",),
    "TC-ASM-0018": ("ASM-C-013", "ASM-C-014", "ASM-C-036"),
    "TC-ASM-0019": ("ASM-C-013", "ASM-C-014", "ASM-C-031"),
    "TC-ASM-0020": ("ASM-C-014", "ASM-C-033"),
    "TC-ASM-0021": ("ASM-C-013", "ASM-C-014"),
    "TC-ASM-0022": ("ASM-C-040", "ASM-C-041"),
    "TC-ASM-0023": ("ASM-C-040", "ASM-C-041"),
    "TC-ASM-0024": ("ASM-C-040", "ASM-C-042"),
    "TC-ASM-0025": ("ASM-C-033", "ASM-C-070"),
    "TC-ASM-0026": ("ASM-C-033", "ASM-C-060", "ASM-C-070"),
    "TC-ASM-0027": ("ASM-C-034", "ASM-C-037", "ASM-C-050"),
    "TC-ASM-0028": ("ASM-C-013",),
    "TC-ASM-0029": ("ASM-C-010",),
    "TC-ASM-0030": ("ASM-C-034", "ASM-C-070"),
    "TC-ASM-0031": ("ASM-C-013", "ASM-C-014", "ASM-C-070"),
    "TC-ASM-0032": ("ASM-C-013", "ASM-C-070"),
    "TC-ASM-0033": ("ASM-C-010", "ASM-C-034", "ASM-C-070"),
    "TC-ASM-0034": ("ASM-C-013",),
    "TC-ASM-0035": ("ASM-C-015", "ASM-C-020"),
    "TC-ASM-0036": ("ASM-C-013",),
    "TC-ASM-0037": ("ASM-C-010",),
    "TC-ASM-0038": ("ASM-C-034", "ASM-C-037", "ASM-C-070"),
    "TC-ASM-0039": ("ASM-C-031", "ASM-C-032"),
    "TC-ASM-0040": ("ASM-C-010", "ASM-C-014", "ASM-C-034", "ASM-C-037", "ASM-C-070"),
    "TC-ASM-0041": ("ASM-C-013",),
    "TC-ASM-0042": ("ASM-C-010", "ASM-C-011", "ASM-C-012", "ASM-C-036", "ASM-C-037"),
    "TC-ASM-0043": ("ASM-C-020", "ASM-C-030", "ASM-C-036"),
    "TC-ASM-0044": ("ASM-C-020", "ASM-C-035", "ASM-C-040"),
    "TC-ASM-0045": ("ASM-C-040",),
    "TC-ASM-0046": ("ASM-C-034", "ASM-C-037", "ASM-C-070"),
    "TC-ASM-0047": ("ASM-C-013", "ASM-C-036"),
    "TC-ASM-0048": ("ASM-C-013",),
    "TC-ASM-0049": ("ASM-C-020", "ASM-C-035"),
    "TC-ASM-0050": ("ASM-C-010", "ASM-C-037", "ASM-C-070"),
}

SUITE_NAMES = (
    "frontend.inline_asm",
    "ir.asm_intrinsics",
    "backend.inline_asm_shape",
    "backend.asm_execution",
    "runtime.intrinsics",
    "conformance.s12_inline_asm",
    "determinism.s12",
    "adversarial.inline_asm",
)

INTRINSIC_REGISTRY = {
    0: {"name": "TC_INTR_RT_IO_READ_INT", "params": ("uint32",), "result": "uint64",
        "terminator": False, "status": "active", "effects": ("read",), "traps": ("TC_RE_IO",)},
    1: {"name": "TC_INTR_RT_IO_READ_F32", "params": ("uint32",), "result": "uint64",
        "terminator": False, "status": "active", "effects": ("read",), "traps": ("TC_RE_IO",)},
    2: {"name": "TC_INTR_RT_IO_READ_F64", "params": ("uint32",), "result": "uint64",
        "terminator": False, "status": "active", "effects": ("read",), "traps": ("TC_RE_IO",)},
    3: {"name": "TC_INTR_RT_IO_WRITE_INT", "params": ("uint32", "uint32", "uint64"), "result": "void",
        "terminator": False, "status": "active", "effects": ("write",), "traps": ("TC_RE_IO",)},
    4: {"name": "TC_INTR_RT_IO_WRITE_F32", "params": ("uint32", "uint32", "uint64"), "result": "void",
        "terminator": False, "status": "active", "effects": ("write",), "traps": ("TC_RE_IO",)},
    5: {"name": "TC_INTR_RT_IO_WRITE_F64", "params": ("uint32", "uint32", "uint64"), "result": "void",
        "terminator": False, "status": "active", "effects": ("write",), "traps": ("TC_RE_IO",)},
    6: {"name": "TC_INTR_RT_PLATFORM_EXIT", "params": ("uint32",), "result": "void",
        "terminator": True, "status": "active", "effects": ("platform_exit",), "traps": ()},
    7: {"name": "TC_INTR_RT_PLATFORM_TRAP", "params": ("uint32", "uint32", "uint32", "ptr<uint8>"),
        "result": "void", "terminator": True, "status": "active", "effects": ("platform_trap",),
        "traps": ("TC_RE_*",)},
    8: {"name": "TC_INTR_RT_HEAP_ALLOC", "params": ("usize", "usize"), "result": "usize",
        "terminator": False, "status": "reserved", "effects": ("heap",), "traps": ()},
    9: {"name": "TC_INTR_RT_HEAP_FREE", "params": ("usize",), "result": "void",
        "terminator": False, "status": "reserved", "effects": ("heap",), "traps": ()},
}

REQUIRED_COVERAGE = {
    "profile.aarch64-linux-user.basic", "profile.aarch64-baremetal.basic",
    "profile.arm32-baremetal.basic", "profile.riscv32-baremetal.basic",
    "operand.aarch64.i8", "operand.aarch64.i16", "operand.aarch64.i32", "operand.aarch64.i64",
    "operand.arm32.i8", "operand.arm32.i16", "operand.arm32.i32", "operand.arm32.i64_reject",
    "operand.riscv32.i8", "operand.riscv32.i16", "operand.riscv32.i32", "operand.riscv32.i64_reject",
    "operand.imm", "operand.inout", "operand.multi_output",
    "clobber.caller_saved", "clobber.callee_saved", "clobber.pool_valid", "clobber.capacity",
    "clobber.return_value_allowed", "clobber.return_address_forbidden", "clobber.cc_aarch64",
    "clobber.cc_arm32", "clobber.cc_riscv32_reject", "asm.internal_call_operand_preserved",
    "asm.live_value", "asm.empty_body", "asm.multiline", "asm.crlf", "asm.cr",
    "end.trailing_whitespace", "end.comment", "end.extra_token", "end.missing",
    "label.multiple_managed", "label.malformed", "label.numeric", "label.numeric_space",
    "label.numeric_tab", "label.numeric_reference", "label.unmanaged",
    "placeholder.valid", "placeholder.leading_zero", "placeholder.identifier_suffix", "placeholder.width",
    "symbol.dot", "symbol.dot_float_valid", "symbol.reserved", "symbol.external_allowlist",
    "directive.line_start", "directive.after_managed", "directive.after_numeric_space",
    "directive.after_numeric_tab", "lexer.semicolon", "lexer.block_comment", "lexer.nul", "lexer.non_ascii",
    "object.stt_section", "object.local_mapping", "object.global_und_dollar_d",
    "object.raw_definition", "object.literal_pool", "object.relaxation",
    "output.overlap", "output.pure_zero", "imm.int64_min", "imm.uint64_max", "imm.const",
    "promise.pure", "promise.readonly", "promise.nounwind", "promise.willreturn",
    "fp.aarch64.fpcr_fpsr", "fp.arm32.fpscr", "fp.riscv32.fcsr", "fp.simd_data",
    "base.clobber_restore", "checked.opaque",
    "ir.asm_layout", "ir.asm_arena", "ir.asm_zero_init", "ir.asm_padding", "ir.asm_freeze",
    "ir.asm_no_result", "ir.intrinsic_single_result", "ir.intrinsic_void",
    "ir.intrinsic_terminator", "ir.intrinsic_core_types", "ir.intrinsic_ids",
    "intrinsic.read", "intrinsic.write", "intrinsic.all_or_nothing", "intrinsic.platform_exit",
    "intrinsic.platform_trap", "intrinsic.heap_reserved", "intrinsic.private_symbols",
}

PROBE_REQUIRED_COVERAGE = {
    "base.clobber_restore", "fp.arm32.fpscr", "fp.riscv32.fcsr", "fp.simd_data",
    "object.literal_pool", "object.relaxation",
}

SOURCE_COVERAGE_PATTERNS = {
    "operand.aarch64.i8": r"\bint8\b",
    "operand.aarch64.i16": r"\bint16\b",
    "operand.aarch64.i32": r"\bint32\b",
    "operand.aarch64.i64": r"\bint64\b",
    "operand.arm32.i8": r"\bint8\b",
    "operand.arm32.i16": r"\bint16\b",
    "operand.arm32.i32": r"\bint32\b",
    "operand.arm32.i64_reject": r"\bint64\b",
    "operand.riscv32.i8": r"\bint8\b",
    "operand.riscv32.i16": r"\bint16\b",
    "operand.riscv32.i32": r"\bint32\b",
    "operand.riscv32.i64_reject": r"\bint64\b",
    "clobber.return_value_allowed": r"clobber\(x0\)",
    "clobber.return_address_forbidden": r"clobber\(x30\)",
    "clobber.cc_arm32": r"asm\.arm32[^\n]*clobber\(cc\)",
    "directive.after_numeric_space": r"(?m)^[ \t]*1[ \t]+:[ \t]*\.",
    "directive.after_numeric_tab": r"(?m)^[ \t]*1\t:[ \t]*\.",
    "label.numeric_space": r"(?m)^[ \t]*1[ \t]+:",
    "label.numeric_tab": r"(?m)^[ \t]*1\t:",
    "label.numeric_reference": r"(?<![A-Za-z0-9_])1[fb](?![A-Za-z0-9_])",
    "lexer.semicolon": r";",
    "lexer.block_comment": r"/\*|\*/",
    "placeholder.valid": r"%0",
    "placeholder.leading_zero": r"%01",
    "placeholder.identifier_suffix": r"%1foo",
    "placeholder.width": r"%w1",
    "symbol.dot_float_valid": r"0\.5",
    "imm.const": r"\bconst\b[^\n]*=[^\n]*\n[\s\S]*?asm\.[^\n]*in\(K: imm\)",
    "promise.readonly": r"@fast[ \t]+@readonly",
    "promise.nounwind": r"@fast[ \t]+@nounwind",
    "promise.willreturn": r"@fast[ \t]+@willreturn",
}

COVERAGE_BY_CASE = {
    "TC-ASM-0001": ("profile.aarch64-linux-user.basic", "profile.aarch64-baremetal.basic", "operand.aarch64.i32"),
    "TC-ASM-0002": ("profile.arm32-baremetal.basic", "operand.arm32.i32"),
    "TC-ASM-0003": ("profile.riscv32-baremetal.basic", "operand.riscv32.i32"),
    "TC-ASM-0004": (),
    "TC-ASM-0005": ("operand.inout",),
    "TC-ASM-0006": ("operand.imm",),
    "TC-ASM-0007": ("clobber.caller_saved", "clobber.cc_aarch64", "asm.live_value"),
    "TC-ASM-0008": ("clobber.callee_saved",),
    "TC-ASM-0009": (),
    "TC-ASM-0010": (),
    "TC-ASM-0011": ("label.multiple_managed",),
    "TC-ASM-0012": (),
    "TC-ASM-0018": (),
    "TC-ASM-0019": (),
    "TC-ASM-0020": (),
    "TC-ASM-0021": (),
    "TC-ASM-0022": ("intrinsic.read", "ir.intrinsic_single_result"),
    "TC-ASM-0023": ("ir.intrinsic_terminator",),
    "TC-ASM-0024": ("intrinsic.heap_reserved", "ir.intrinsic_ids"),
    "TC-ASM-0025": (),
    "TC-ASM-0026": ("asm.multiline",),
    "TC-ASM-0027": ("symbol.external_allowlist", "asm.internal_call_operand_preserved"),
    "TC-ASM-0028": ("operand.aarch64.i32",),
    "TC-ASM-0029": ("end.missing",),
    "TC-ASM-0030": ("object.raw_definition",),
    "TC-ASM-0031": (),
    "TC-ASM-0032": ("checked.opaque",),
    "TC-ASM-0033": (),
    "TC-ASM-0034": ("output.overlap", "ir.asm_no_result"),
    "TC-ASM-0035": (),
    "TC-ASM-0036": (),
    "TC-ASM-0037": (),
    "TC-ASM-0038": (),
    "TC-ASM-0039": ("fp.aarch64.fpcr_fpsr",),
    "TC-ASM-0040": (),
    "TC-ASM-0041": ("output.pure_zero",),
    "TC-ASM-0042": (),
    "TC-ASM-0043": ("clobber.pool_valid",),
    "TC-ASM-0044": ("ir.intrinsic_single_result", "ir.intrinsic_void", "ir.intrinsic_core_types"),
    "TC-ASM-0045": ("ir.intrinsic_core_types", "ir.intrinsic_ids"),
    "TC-ASM-0046": ("symbol.external_allowlist", "object.stt_section", "object.local_mapping",
                    "object.global_und_dollar_d", "object.raw_definition"),
    "TC-ASM-0047": (),
    "TC-ASM-0048": ("asm.empty_body", "output.pure_zero"),
    "TC-ASM-0049": ("ir.asm_layout", "ir.asm_zero_init", "ir.asm_padding", "ir.asm_freeze", "ir.asm_no_result"),
    "TC-ASM-0050": ("symbol.reserved", "object.raw_definition"),
}


COVERAGE_BY_SUBCASE = {
    "TC-ASM-0001.01": ("placeholder.valid",),
    "TC-ASM-0004.01": ("operand.multi_output",),
    "TC-ASM-0004.02": ("operand.multi_output",),
    "TC-ASM-0004.03": ("operand.multi_output",),
    "TC-ASM-0004.04": ("operand.aarch64.i8",),
    "TC-ASM-0004.05": ("operand.aarch64.i16",),
    "TC-ASM-0004.06": ("operand.aarch64.i64",),
    "TC-ASM-0004.07": ("operand.arm32.i8",),
    "TC-ASM-0004.08": ("operand.arm32.i16",),
    "TC-ASM-0004.09": ("operand.arm32.i64_reject",),
    "TC-ASM-0004.10": ("operand.riscv32.i8",),
    "TC-ASM-0004.11": ("operand.riscv32.i16",),
    "TC-ASM-0004.12": ("operand.riscv32.i64_reject",),
    "TC-ASM-0012.01": ("asm.multiline",),
    "TC-ASM-0012.02": ("asm.crlf",),
    "TC-ASM-0012.03": ("asm.cr",),
    "TC-ASM-0018.03": ("placeholder.leading_zero",),
    "TC-ASM-0018.04": ("placeholder.identifier_suffix",),
    "TC-ASM-0018.05": ("placeholder.width",),
    "TC-ASM-0019.02": ("clobber.cc_riscv32_reject",),
    "TC-ASM-0019.03": ("clobber.return_value_allowed",),
    "TC-ASM-0019.04": ("clobber.return_address_forbidden",),
    "TC-ASM-0023.01": ("intrinsic.platform_trap",),
    "TC-ASM-0023.02": ("intrinsic.platform_trap",),
    "TC-ASM-0023.03": ("intrinsic.platform_exit",),
    "TC-ASM-0023.04": ("intrinsic.platform_exit",),
    "TC-ASM-0031.01": ("promise.pure",),
    "TC-ASM-0031.02": ("promise.readonly",),
    "TC-ASM-0031.03": ("promise.nounwind",),
    "TC-ASM-0031.04": ("promise.willreturn",),
    "TC-ASM-0033.01": ("directive.line_start",),
    "TC-ASM-0033.02": ("directive.after_managed",),
    "TC-ASM-0033.03": ("lexer.block_comment",),
    "TC-ASM-0033.04": ("directive.after_numeric_space",),
    "TC-ASM-0033.05": ("directive.after_numeric_tab",),
    "TC-ASM-0033.06": ("lexer.semicolon",),
    "TC-ASM-0033.07": ("lexer.nul",),
    "TC-ASM-0033.08": ("lexer.non_ascii",),
    "TC-ASM-0035.01": ("imm.int64_min",),
    "TC-ASM-0035.02": ("imm.uint64_max",),
    "TC-ASM-0035.03": ("imm.const",),
    "TC-ASM-0037.01": ("end.comment",),
    "TC-ASM-0037.02": ("end.extra_token",),
    "TC-ASM-0037.03": ("end.missing",),
    "TC-ASM-0037.04": ("end.trailing_whitespace",),
    "TC-ASM-0038.01": ("symbol.dot",),
    "TC-ASM-0038.02": ("symbol.reserved",),
    "TC-ASM-0038.03": ("symbol.dot_float_valid",),
    "TC-ASM-0040.01": ("label.unmanaged",),
    "TC-ASM-0040.02": ("label.numeric",),
    "TC-ASM-0040.03": ("symbol.dot",),
    "TC-ASM-0040.05": ("label.unmanaged",),
    "TC-ASM-0040.06": ("label.unmanaged",),
    "TC-ASM-0040.07": ("label.malformed",),
    "TC-ASM-0040.08": ("label.numeric_space",),
    "TC-ASM-0040.09": ("label.numeric_tab", "label.numeric"),
    "TC-ASM-0040.10": ("label.numeric_reference",),
    "TC-ASM-0040.11": ("label.numeric_reference",),
    "TC-ASM-0040.13": ("label.numeric_reference",),
    "TC-ASM-0040.14": ("label.numeric_reference",),
    "TC-ASM-0043.01": ("clobber.cc_aarch64",),
    "TC-ASM-0043.02": ("clobber.cc_arm32",),
    "TC-ASM-0044.02": ("intrinsic.write", "intrinsic.all_or_nothing", "ir.intrinsic_void"),
    "TC-ASM-0044.03": ("intrinsic.platform_exit", "ir.intrinsic_terminator"),
    "TC-ASM-0044.04": ("intrinsic.platform_trap", "ir.intrinsic_terminator"),
    "TC-ASM-0047.02": ("clobber.capacity",),
    "TC-ASM-0049.01": ("ir.asm_arena",),
    "TC-ASM-0050.02": ("intrinsic.private_symbols",),
}


def coverage_for(case_id: str, index: int) -> list[str]:
    tags = list(COVERAGE_BY_CASE.get(case_id, ()))
    if case_id == "TC-ASM-0004" and index <= 3:
        tags.append(f"operand.{('aarch64', 'arm32', 'riscv32')[index - 1]}.i32")
    if case_id == "TC-ASM-0046" and index == 2:
        tags.append("symbol.external_allowlist")
    tags.extend(COVERAGE_BY_SUBCASE.get(f"{case_id}.{index:02d}", ()))
    return list(dict.fromkeys(tags))


def case_number(case_id: str) -> int:
    return int(case_id.rsplit("-", 1)[1])


def tests_for(case_id: str) -> list[str]:
    number = case_number(case_id)
    frontend = {13, 14, 16, 17, 18, 19, 20, 21, 28, 29, 33, 34, 36, 37, 38, 40, 41, 42, 47, 50}
    ir = {12, 35, 43, 44, 45, 49}
    shape = {1, 2, 3, 4, 5, 6, 7, 8, 11, 19, 25, 33, 39, 43, 47, 48}
    execution = {1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 22, 23, 24, 25, 27, 28, 30, 31, 32, 39, 41, 46, 48}
    runtime = {22, 23, 24, 44, 45}
    result = []
    for enabled, name in ((frontend, "frontend.inline_asm"), (ir, "ir.asm_intrinsics"),
                          (shape, "backend.inline_asm_shape"), (execution, "backend.asm_execution"),
                          (runtime, "runtime.intrinsics")):
        if number in enabled:
            result.append(name)
    if number == 26:
        result.append("determinism.s12")
    result.append("adversarial.inline_asm")
    result.append("conformance.s12_inline_asm")
    return result


def expand_fixture_refs(text: str) -> set[int]:
    refs: set[int] = set()
    for match in re.finditer(r"(?<!\d)(\d{4})\s*`?\s*–\s*`?\s*(\d{4})(?!\d)", text):
        first, last = map(int, match.groups())
        refs.update(range(first, last + 1))
    for match in re.finditer(r"(?<!\d)(\d{4})(?!\d)", text):
        refs.add(int(match.group(1)))
    return {number for number in refs if 1 <= number <= 50}


def plan_contracts_by_fixture(plan_text: str) -> dict[str, set[str]]:
    body = plan_text.split("### 8.2", 1)[1].split("### 8.3", 1)[0]
    result: dict[str, set[str]] = {}
    for line in body.splitlines():
        if not line.startswith("| ASM-C-"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        contract = cells[0]
        for number in expand_fixture_refs(cells[2]):
            result.setdefault(f"TC-ASM-{number:04d}", set()).add(contract)
    return result


def validate_spec_against_plan(plan_text: str) -> None:
    expected = plan_contracts_by_fixture(plan_text)
    require_spec = set(CASE_CONTRACTS)
    if require_spec != {f"TC-ASM-{number:04d}" for number in range(1, 51)}:
        raise ValueError("fixture specification must cover exactly 50 cases")
    for case_id, contracts in expected.items():
        missing = contracts - set(CASE_CONTRACTS[case_id])
        if missing:
            raise ValueError(f"{case_id} misses plan contracts: {sorted(missing)}")
    plan_contracts = set(re.findall(r"(?m)^\| (ASM-C-\d{3}) \|", plan_text))
    covered = {contract for contracts in CASE_CONTRACTS.values() for contract in contracts}
    if covered != plan_contracts:
        raise ValueError(f"fixture contract coverage differs: {sorted(plan_contracts ^ covered)}")
