#!/usr/bin/env python3
"""Author the executable 0.0.50 inline-assembly fixture corpus."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import inline_asm_fixture_spec as spec
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harness import diag_codes

ROOT = Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs/plans/TC开发计划-0.0.50.md"
FIXTURES = ROOT / "tests/fixtures/inline_asm"
TC_RE_TRAP_VALUE = list(diag_codes.DIAGNOSTIC_CODES).index("TC_RE_TRAP")


def indent(text: str, spaces: int) -> str:
    prefix = " " * spaces
    return "\n".join(prefix + line if line else "" for line in text.splitlines())


def program_asm(selector: str, body: str, clauses: str = "in(x: reg)") -> str:
    return f"""#program
var x: int32 = copy int32, 7
unsafe then
    var y: int32 = asm.{selector} {clauses} then
{indent(body, 8)}
    end
    _ = writeln int32, y
end
"""


def program_asm_outputs(selector: str, body: str) -> str:
    return f"""#program
var x: int32 = copy int32, 7
var y: int32 = copy int32, 0
var z: int32 = copy int32, 0
unsafe then
    _ = asm.{selector} out(y: reg, z: reg) in(x: reg) then
{indent(body, 8)}
    end
    _ = writeln int32, y
    _ = writeln int32, z
end
"""


def program_asm_inout(selector: str, body: str) -> str:
    return f"""#program
var x: int32 = copy int32, 7
var y: int32 = copy int32, 7
unsafe then
    _ = asm.{selector} inout(y: reg) then
{indent(body, 8)}
    end
    _ = writeln int32, y
end
"""


def program_asm_typed(selector: str, type_name: str, body: str,
                      clauses: str = "in(x: reg)") -> str:
    return f"""#program
var x: {type_name} = copy {type_name}, 7
unsafe then
    var y: {type_name} = asm.{selector} {clauses} then
{indent(body, 8)}
    end
    _ = writeln {type_name}, y
end
"""


def lib_asm(selector: str, body: str, clauses: str = "in(x: reg)",
            annotation: str = "@unsafe") -> str:
    return f"""#lib
public {annotation} func probe(x: int32) int32 then
    var y: int32 = asm.{selector} {clauses} then
{indent(body, 8)}
    end
    _ = return y
end
"""


def program_import_call(module: str, *, unsafe: bool = False) -> str:
    context = "unsafe then\n    var y: int32 = call {module}.probe, 7\n    _ = writeln int32, y\nend\n" if unsafe else "var y: int32 = call {module}.probe, 7\n_ = writeln int32, y\n"
    return f"#program\nimport {module}\n" + context.format(module=module)


def program_external_call(symbol: str) -> str:
    return f"""#program
unsafe then
    _ = asm.aarch64 then
        stp x29, x30, [sp, #-16]!
        bl {symbol}
        ldp x29, x30, [sp], #16
    end
end
"""


def program_external_inout_call(symbol: str) -> str:
    return f"""#program
var y: int32 = copy int32, 7
unsafe then
    _ = asm.aarch64 inout(y: reg) then
        stp x29, x30, [sp, #-16]!
        str %0, [sp, #-16]!
        bl {symbol}
        ldr %0, [sp], #16
        ldp x29, x30, [sp], #16
        add %0, %0, #1
    end
    _ = writeln int32, y
end
"""


CASE_STDOUT = {
    "TC-ASM-0001": "8\n",
    "TC-ASM-0002": "8\n",
    "TC-ASM-0003": "8\n",
    "TC-ASM-0004": "8\n9\n",
    "TC-ASM-0005": "8\n",
    "TC-ASM-0006": "12\n",
    "TC-ASM-0007": "8\n",
    "TC-ASM-0008": "8\n",
    "TC-ASM-0009": "8\n",
    "TC-ASM-0010": "8\n",
    "TC-ASM-0011": "8\n",
    "TC-ASM-0012": "8\n",
    "TC-ASM-0026": "8\n",
    "TC-ASM-0028": "8\n",
    "TC-ASM-0031": "8\n",
    "TC-ASM-0032": "7\n",
    "TC-ASM-0037": "0\n",
    "TC-ASM-0039": "1\n",
    "TC-ASM-0041": "1\n",
    "TC-ASM-0043": "0\n",
    "TC-ASM-0048": "0\n",
}

CASE_COMPANIONS = {
    "TC-ASM-0014": {
        "safe_probe.tc": lib_asm("aarch64", "add %0, %1, #1", annotation="@safe"),
    },
    "TC-ASM-0015": {
        "ct_probe.tc": "#lib\npublic static var K: int32 = asm.aarch64 then\n    mov %0, #1\nend\n",
    },
    "TC-ASM-0031": {
        "promise.tc": lib_asm("aarch64", "add %0, %1, #1", annotation="@fast @pure"),
        "readonly_probe.tc": lib_asm("aarch64", "add %0, %1, #1", annotation="@fast @readonly"),
        "nounwind_probe.tc": lib_asm("aarch64", "add %0, %1, #1", annotation="@fast @nounwind"),
        "willreturn_probe.tc": lib_asm("aarch64", "add %0, %1, #1", annotation="@fast @willreturn"),
    },
    "TC-ASM-0042": {
        "ct_probe.tc": "#lib\npublic static var K: int32 = asm.aarch64 then\n    mov %0, #1\nend\n",
        "unknown_ct_probe.tc": "#lib\npublic static var K: int32 = asm.unknown then\n    mov %0, #1\nend\n",
    },
}

DIAGNOSTIC_POSITIONS = {
    "TC_CE_ASM_TARGET": {"source": "target_mismatch/main.tc", "stage": "SEM", "line": 4, "column": 20, "token": "asm"},
    "TC_CE_ASM_OPERAND": {"source": "invalid_operand/invalid_operand.tc", "stage": "SEM", "line": 4, "column": 32, "token": "in"},
    "TC_CE_ASM_CLOBBER": {"source": "invalid_clobber/unknown_clobber.tc", "stage": "SEM", "line": 4, "column": 40, "token": "x99"},
    "TC_CE_ASM_LABEL": {"source": "invalid_label/main.tc", "stage": "SEM", "line": 7, "column": 9, "token": "@@L"},
    "TC_CE_ASM_SYMBOL": {"source": "private_symbol_reference/dot_ref.tc", "stage": "SEM", "line": 6, "column": 9, "token": ".Lfoo"},
    "TC_CE_ASM_VM": {"source": "vm_rejection/main.tc", "stage": "SEM", "line": 4, "column": 20, "token": "asm"},
    "TC_CE_ASM_EFFECT": {"source": "invalid_effect/main.tc", "stage": "SEM", "line": 4, "column": 38, "token": ".volatile"},
}


def subcase(case_id: str, index: int, source: str, content: str, *,
            fixture_kind: str = "asm-source", execution_mode: str = "aot",
            profiles: tuple[str, ...] = ("aarch64-linux-user",),
            selector: str | None = "aarch64", mismatch: bool = False,
            diagnostic: str | None = None, exit_code: int = 0,
            trap: str | None = None,
            external: list[str] | None = None, assertions: list[str] | None = None,
            checked: bool = False, debug: bool = False,
            stdin: str = "", stdout: str | None = None,
            build_modes: list[str] | None = None) -> dict:
    source_kind = "tc" if source.endswith(".tc") else "json"
    if stdout is None:
        stdout = CASE_STDOUT.get(case_id, "")
    coverage_assertions = [f"cover:{tag}" for tag in spec.coverage_for(case_id, index)]
    assertions = list(assertions or []) + [item for item in coverage_assertions if item not in (assertions or [])]
    return {
        "id": f"{case_id}.{index:02d}",
        "source": source,
        "source_kind": source_kind,
        "fixture_kind": fixture_kind,
        "execution_mode": execution_mode,
        "profiles": list(profiles),
        "selector": selector,
        "expect_target_mismatch": mismatch,
        "build_modes": build_modes or (["checked"] if checked else ["release", "checked"]),
        "checked": checked,
        "debug": debug,
        "optimization_levels": ["O0", "O2"],
        "stdin": stdin,
        "stdout": stdout,
        "exit_code": exit_code,
        "trap": trap,
        "diagnostic": diagnostic,
        "assertions": assertions or [],
        "expectation_source": spec.current_expectation_source(
            case_id, f"TC开发计划-0.0.50.md 附录 A {case_id}；TC语言及编译器标准-0.0.50.md"),
        "contract_ids": list(spec.CASE_CONTRACTS[case_id]),
        "test_ids": spec.tests_for(case_id),
        "asm_external_symbols": list(external or []),
        "content": content,
    }


def intrinsic_sub(case_id: str, index: int, source: str, intrinsic_id: str,
                  *, execution_mode: str = "ir", profiles: tuple[str, ...] = spec.AOT_PROFILES,
                  exit_code: int = 0, expected: dict | None = None,
                  param_values: list[object] | None = None,
                  file_name: str = "intrinsic.tc") -> dict:
    numeric_id = next(value for value, entry in spec.INTRINSIC_REGISTRY.items()
                      if entry["name"] == intrinsic_id)
    entry = spec.INTRINSIC_REGISTRY[numeric_id]
    params = []
    for param_index, type_name in enumerate(entry["params"]):
        value = 0 if type_name != "ptr<uint8>" else None
        if param_values is not None and param_index < len(param_values):
            value = param_values[param_index]
        param = {"kind": "imm", "type": type_name, "value": value}
        if type_name == "ptr<uint8>":
            param["name"] = file_name
        params.append(param)
    content = json.dumps({
        "schema": 2,
        "fixture_kind": "intrinsic-ir",
        "ir": {
            "opcode": "TC_INTRINSIC",
            "intrinsic_id": numeric_id,
            "name": entry["name"],
            "params": params,
            "result": entry["result"],
            "terminator": entry["terminator"],
            "effects": list(entry["effects"]),
            "traps": list(entry["traps"]),
            "status": entry["status"],
        },
        "expected": expected or {},
    }, ensure_ascii=False, indent=2) + "\n"
    trap = (expected or {}).get("trap")
    if trap is not None:
        exit_code = 1
    elif "exit_code" in (expected or {}):
        exit_code = expected["exit_code"]
    return subcase(case_id, index, source, content, fixture_kind="intrinsic-ir",
                   execution_mode=execution_mode, profiles=profiles, selector=None,
                   exit_code=exit_code, trap=trap)


def asm_ir_payload(case_id: str, selector: str) -> dict:
    if case_id == "TC-ASM-0034":
        operands = [
            {"index": 0, "kind": "out", "class": "reg", "type": "int32", "object": "s",
             "src": "TC_OP_DISCARD", "union_value": 0},
            {"index": 1, "kind": "out", "class": "reg", "type": "int32", "object": "s.a",
             "src": "TC_OP_DISCARD", "union_value": 0},
        ]
        raw_body = "nop"
    else:
        operands = [
            {"index": 0, "kind": "out", "class": "reg", "type": "int32", "object": "y",
             "src": "TC_OP_DISCARD", "union_value": 0},
        ]
        raw_body = ""
    return {
        "opcode": "TC_ASM",
        "result": None,
        "terminator": False,
        "raw_body": raw_body,
        "operands": operands,
        "clobbers": [],
        "labels": [],
        "line_spans": [{"line": 1, "start": 0, "end": len(raw_body)}],
        "aux": {"kind": "asm", "operand_count": len(operands), "clobber_count": 0,
                "label_count": 0, "line_span_count": 1, "arena_owned": True},
    }


def toolchain_mutation(kind: str) -> dict:
    mutations = {
        "global-symbol-definition": {"kind": "raw-symbol-definition", "symbol": "raw_forbidden", "bind": "global"},
        "object-symbol-definition": {"kind": "raw-symbol-definition", "symbol": "raw_forbidden", "bind": "global"},
        "object-weak-symbol": {"kind": "raw-weak-definition", "symbol": "raw_weak", "bind": "weak"},
        "object-section-reference": {"kind": "raw-section-reference", "section": ".text"},
        "object-dollar-global-und": {"kind": "raw-global-und-dollar-d", "symbol": "$d"},
        "object-local-mapping": {"kind": "local-mapping-symbol", "symbol": "$d"},
        "object-literal-pool": {"kind": "literal-pool", "value": "0x12345678"},
        "object-relaxation": {"kind": "relaxation-relocation", "symbol": "_start"},
    }
    require = mutations.get(kind)
    if require is None:
        raise ValueError(f"unknown toolchain mutation: {kind}")
    return require


def descriptor_sub(case_id: str, index: int, source: str, content: dict, *,
                   fixture_kind: str, execution_mode: str,
                   profiles: tuple[str, ...], selector: str,
                   exit_code: int = 0, diagnostic: str | None = None,
                   external: list[str] | None = None) -> dict:
    if fixture_kind == "asm-ir":
        payload = {"schema": 2, "fixture_kind": "asm-ir", "selector": selector,
                   "ir": asm_ir_payload(case_id, selector), "expected": content["expected"]}
    else:
        payload = {"schema": 2, "fixture_kind": "toolchain", "selector": selector,
                   "mutation": toolchain_mutation(content["mutation"]),
                   "expected_exit": content["expected_exit"]}
    return subcase(case_id, index, source, json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                   fixture_kind=fixture_kind, execution_mode=execution_mode,
                   profiles=profiles, selector=selector, exit_code=exit_code,
                   diagnostic=diagnostic, external=external, build_modes=["release"])


def case_specs() -> dict[str, list[dict]]:
    cases: dict[str, list[dict]] = {}
    cases["TC-ASM-0001"] = [subcase("TC-ASM-0001", 1, "main.tc",
        program_asm("aarch64", "add %0, %1, #1"), profiles=("aarch64-linux-user", "aarch64-baremetal"))]
    cases["TC-ASM-0002"] = [subcase("TC-ASM-0002", 1, "main.tc",
        program_asm("arm32", "add %0, %1, #1"), profiles=("arm32-baremetal",), selector="arm32")]
    cases["TC-ASM-0003"] = [subcase("TC-ASM-0003", 1, "main.tc",
        program_asm("riscv32", "add %0, %1, 1"), profiles=("riscv32-baremetal",), selector="riscv32")]
    cases["TC-ASM-0004"] = [
        subcase("TC-ASM-0004", 1, "aarch64.tc", program_asm_outputs("aarch64", "add %0, %2, #1\nadd %1, %2, #2"), profiles=("aarch64-linux-user", "aarch64-baremetal")),
        subcase("TC-ASM-0004", 2, "arm32.tc", program_asm_outputs("arm32", "add %0, %2, #1\nadd %1, %2, #2"), profiles=("arm32-baremetal",), selector="arm32"),
        subcase("TC-ASM-0004", 3, "riscv32.tc", program_asm_outputs("riscv32", "add %0, %2, 1\nadd %1, %2, 2"), profiles=("riscv32-baremetal",), selector="riscv32"),
        subcase("TC-ASM-0004", 4, "aarch64_i8.tc", program_asm_typed("aarch64", "int8", "add %0, %1, #1"), profiles=("aarch64-linux-user", "aarch64-baremetal"), stdout="8\n"),
        subcase("TC-ASM-0004", 5, "aarch64_i16.tc", program_asm_typed("aarch64", "int16", "add %0, %1, #1"), profiles=("aarch64-linux-user", "aarch64-baremetal"), stdout="8\n"),
        subcase("TC-ASM-0004", 6, "aarch64_i64.tc", program_asm_typed("aarch64", "int64", "add %0, %1, #1"), profiles=("aarch64-linux-user", "aarch64-baremetal"), stdout="8\n"),
        subcase("TC-ASM-0004", 7, "arm32_i8.tc", program_asm_typed("arm32", "int8", "add %0, %1, #1"), profiles=("arm32-baremetal",), selector="arm32", stdout="8\n"),
        subcase("TC-ASM-0004", 8, "arm32_i16.tc", program_asm_typed("arm32", "int16", "add %0, %1, #1"), profiles=("arm32-baremetal",), selector="arm32", stdout="8\n"),
        subcase("TC-ASM-0004", 9, "arm32_i64_reject.tc", program_asm_typed("arm32", "int64", "add %0, %1, #1"), profiles=("arm32-baremetal",), selector="arm32", diagnostic="TC_CE_ASM_OPERAND", exit_code=1),
        subcase("TC-ASM-0004", 10, "riscv32_i8.tc", program_asm_typed("riscv32", "int8", "add %0, %1, 1"), profiles=("riscv32-baremetal",), selector="riscv32", stdout="8\n"),
        subcase("TC-ASM-0004", 11, "riscv32_i16.tc", program_asm_typed("riscv32", "int16", "add %0, %1, 1"), profiles=("riscv32-baremetal",), selector="riscv32", stdout="8\n"),
        subcase("TC-ASM-0004", 12, "riscv32_i64_reject.tc", program_asm_typed("riscv32", "int64", "add %0, %1, 1"), profiles=("riscv32-baremetal",), selector="riscv32", diagnostic="TC_CE_ASM_OPERAND", exit_code=1),
    ]
    cases["TC-ASM-0005"] = [subcase("TC-ASM-0005", 1, "main.tc",
        program_asm_inout("aarch64", "add %0, %0, #1"))]
    cases["TC-ASM-0006"] = [
        subcase("TC-ASM-0006", 1, "aarch64.tc", program_asm("aarch64", "add %0, %1, %2", "in(x: reg, 5: imm)"), profiles=("aarch64-linux-user", "aarch64-baremetal")),
        subcase("TC-ASM-0006", 2, "arm32.tc", program_asm("arm32", "add %0, %1, %2", "in(x: reg, 5: imm)"), profiles=("arm32-baremetal",), selector="arm32"),
        subcase("TC-ASM-0006", 3, "riscv32.tc", program_asm("riscv32", "add %0, %1, %2", "in(x: reg, 5: imm)"), profiles=("riscv32-baremetal",), selector="riscv32"),
    ]
    cases["TC-ASM-0007"] = [subcase("TC-ASM-0007", 1, "main.tc",
        program_asm("aarch64", "mov x9, #123\nadd %0, %1, #1", "in(x: reg) clobber(x9, cc)"))]
    cases["TC-ASM-0008"] = [subcase("TC-ASM-0008", 1, "main.tc",
        program_asm("aarch64", "mov x19, #123\nadd %0, %1, #1", "in(x: reg) clobber(x19)"))]
    cases["TC-ASM-0009"] = [subcase("TC-ASM-0009", 1, "main.tc",
        program_asm("aarch64", "add %0, %1, #1").replace("asm.aarch64 ", "asm.aarch64.volatile "))]
    cases["TC-ASM-0010"] = [subcase("TC-ASM-0010", 1, "main.tc",
        program_asm("aarch64", "add %0, %1, #1").replace("asm.aarch64 ", "asm.aarch64.memory "))]
    cases["TC-ASM-0011"] = [subcase("TC-ASM-0011", 1, "main.tc",
        program_asm("aarch64", "b @@done\n@@middle:\nnop\n@@done:\nadd %0, %1, #1"))]
    cases["TC-ASM-0012"] = [
        subcase("TC-ASM-0012", 1, "main.tc",
                program_asm("aarch64", "// first\nadd %0, %1, #1\n\n// last"), debug=True),
        subcase("TC-ASM-0012", 2, "crlf.tc",
                program_asm("aarch64", "add %0, %1, #1"), debug=True),
        subcase("TC-ASM-0012", 3, "cr.tc",
                program_asm("aarch64", "add %0, %1, #1"), debug=True),
    ]
    cases["TC-ASM-0013"] = [subcase("TC-ASM-0013", 1, "main.tc",
        "#program\nvar x: int32 = copy int32, 7\nvar y: int32 = asm.aarch64 in(x: reg) then\n    add %0, %1, #1\nend\n_ = writeln int32, y\n", diagnostic="TC_CE_UNSAFE_OPERATION", exit_code=1)]
    cases["TC-ASM-0014"] = [subcase("TC-ASM-0014", 1, "main.tc",
        program_import_call("safe_probe"), diagnostic="TC_CE_SAFE_VIOLATION", exit_code=1)]
    cases["TC-ASM-0015"] = [subcase("TC-ASM-0015", 1, "main.tc",
        "#program\nimport ct_probe\n", diagnostic="TC_CE_CONST_FORM", exit_code=1)]
    cases["TC-ASM-0016"] = [subcase("TC-ASM-0016", 1, "main.tc",
        program_asm("aarch64", "add %0, %1, #1"), execution_mode="vm",
        profiles=spec.VM_PROFILES, diagnostic="TC_CE_ASM_VM", exit_code=1)]
    cases["TC-ASM-0017"] = [
        subcase("TC-ASM-0017", 1, "main.tc", program_asm("aarch64", "add %0, %1, #1"),
                profiles=("arm32-baremetal", "riscv32-baremetal"), mismatch=True,
                diagnostic="TC_CE_ASM_TARGET", exit_code=1),
        subcase("TC-ASM-0017", 2, "unknown.tc", program_asm("unknown", "nop"),
                profiles=("aarch64-linux-user",), selector="unknown", mismatch=True,
                diagnostic="TC_CE_ASM_TARGET", exit_code=1),
    ]
    cases["TC-ASM-0018"] = [
        subcase("TC-ASM-0018", 1, "invalid_operand.tc", program_asm("aarch64", "nop", "in()"),
                diagnostic="TC_CE_ASM_OPERAND", exit_code=1),
        subcase("TC-ASM-0018", 2, "output_conflict.tc", program_asm("aarch64", "nop", "out(y: reg)"),
                diagnostic="TC_CE_ASM_OPERAND", exit_code=1),
        subcase("TC-ASM-0018", 3, "leading_zero.tc", program_asm("aarch64", "mov %0, %01", "in(1: imm)"),
                diagnostic="TC_CE_ASM_OPERAND", exit_code=1),
        subcase("TC-ASM-0018", 4, "identifier_suffix.tc", program_asm("aarch64", "mov %0, %1foo", "in(1: imm)"),
                diagnostic="TC_CE_ASM_OPERAND", exit_code=1),
        subcase("TC-ASM-0018", 5, "width.tc", program_asm("aarch64", "mov %0, %w1", "in(1: imm)"),
                diagnostic="TC_CE_ASM_OPERAND", exit_code=1),
    ]
    cases["TC-ASM-0019"] = [
        subcase("TC-ASM-0019", 1, "unknown_clobber.tc", program_asm("aarch64", "nop", "clobber(x99)"),
                diagnostic="TC_CE_ASM_CLOBBER", exit_code=1),
        subcase("TC-ASM-0019", 2, "cc_riscv32.tc", program_asm("riscv32", "nop", "clobber(cc)"),
                profiles=("riscv32-baremetal",), selector="riscv32",
                diagnostic="TC_CE_ASM_CLOBBER", exit_code=1),
        subcase("TC-ASM-0019", 3, "return_value_allowed.tc",
                "#program\nunsafe then\n    _ = asm.aarch64 clobber(x0) then\n        mov x0, #1\n    end\nend\n", stdout=""),
        subcase("TC-ASM-0019", 4, "return_address_forbidden.tc", program_asm("aarch64", "nop", "clobber(x30)"),
                diagnostic="TC_CE_ASM_CLOBBER", exit_code=1),
    ]
    cases["TC-ASM-0020"] = [subcase("TC-ASM-0020", 1, "main.tc",
        program_asm("aarch64", "@@L:\nnop\n@@L:\nnop"), diagnostic="TC_CE_ASM_LABEL", exit_code=1)]
    cases["TC-ASM-0021"] = [subcase("TC-ASM-0021", 1, "main.tc",
        program_asm("aarch64", "nop").replace("asm.aarch64 ", "asm.aarch64.memory.volatile "),
        diagnostic="TC_CE_ASM_EFFECT", exit_code=1)]
    cases["TC-ASM-0022"] = [
        intrinsic_sub("TC-ASM-0022", 1, "vm.json", "TC_INTR_RT_IO_READ_INT",
                      execution_mode="vm", profiles=spec.VM_PROFILES,
                      expected={"result": "uint64", "trap": "TC_RE_IO"}),
        intrinsic_sub("TC-ASM-0022", 2, "aot.json", "TC_INTR_RT_IO_READ_INT",
                      execution_mode="aot", profiles=spec.AOT_PROFILES,
                      expected={"result": "uint64", "trap": "TC_RE_IO"}),
    ]
    cases["TC-ASM-0023"] = [
        intrinsic_sub("TC-ASM-0023", 1, "vm.json", "TC_INTR_RT_PLATFORM_TRAP",
                      execution_mode="vm", profiles=spec.VM_PROFILES,
                      expected={"terminator": True, "trap": "TC_RE_TRAP"},
                      param_values=[TC_RE_TRAP_VALUE, 2, 5, None], file_name="trap.tc"),
        intrinsic_sub("TC-ASM-0023", 2, "aot.json", "TC_INTR_RT_PLATFORM_TRAP",
                      execution_mode="aot", profiles=spec.AOT_PROFILES,
                      expected={"terminator": True, "trap": "TC_RE_TRAP"},
                      param_values=[TC_RE_TRAP_VALUE, 2, 5, None], file_name="trap.tc"),
        intrinsic_sub("TC-ASM-0023", 3, "exit_vm.json", "TC_INTR_RT_PLATFORM_EXIT",
                      execution_mode="vm", profiles=spec.VM_PROFILES,
                      expected={"terminator": True, "exit_code": 0}),
        intrinsic_sub("TC-ASM-0023", 4, "exit_aot.json", "TC_INTR_RT_PLATFORM_EXIT",
                      execution_mode="aot", profiles=spec.AOT_PROFILES,
                      expected={"terminator": True, "exit_code": 0}),
    ]
    cases["TC-ASM-0024"] = [intrinsic_sub("TC-ASM-0024", 1, "main.json",
        "TC_INTR_RT_HEAP_ALLOC", exit_code=71, expected={"emission": "forbidden"})]
    cases["TC-ASM-0025"] = [subcase("TC-ASM-0025", 1, "main.tc",
        program_asm("aarch64", "not_a_real_instruction"), exit_code=70)]
    cases["TC-ASM-0026"] = [subcase("TC-ASM-0026", 1, "main.tc",
        program_asm("aarch64", "add %0, %1, #1"), debug=True)]
    cases["TC-ASM-0027"] = [subcase("TC-ASM-0027", 1, "main.tc",
        program_external_inout_call("asm_test_root"), external=["asm_test_root"], stdout="8\n")]
    cases["TC-ASM-0028"] = [subcase("TC-ASM-0028", 1, "main.tc",
        "#program\nvar x: int32 = copy int32, 7\nunsafe then\n    var y: int32 = asm.aarch64 in(x: reg) then\n        add %0, %1, #1\n    end\n    _ = writeln int32, y\nend\n")]
    cases["TC-ASM-0029"] = [subcase("TC-ASM-0029", 1, "main.tc",
        "#program\nunsafe then\n    var y: int32 = asm.aarch64 then\n        mov %0, #1\n", diagnostic="TC_CE_MISSING_END", exit_code=1)]
    cases["TC-ASM-0030"] = [descriptor_sub("TC-ASM-0030", 1, "main.json", {
        "schema": 1, "fixture_kind": "toolchain", "selector": "aarch64",
        "mutation": "global-symbol-definition", "expected_exit": 70,
    }, fixture_kind="toolchain", execution_mode="aot",
        profiles=("aarch64-linux-user",), selector="aarch64", exit_code=70)]
    cases["TC-ASM-0031"] = [
        subcase("TC-ASM-0031", 1, "main.tc", program_import_call("promise", unsafe=True)),
        subcase("TC-ASM-0031", 2, "readonly.tc", program_import_call("readonly_probe", unsafe=True)),
        subcase("TC-ASM-0031", 3, "nounwind.tc", program_import_call("nounwind_probe", unsafe=True)),
        subcase("TC-ASM-0031", 4, "willreturn.tc", program_import_call("willreturn_probe", unsafe=True)),
    ]
    cases["TC-ASM-0032"] = [subcase("TC-ASM-0032", 1, "main.tc",
        "#program\nvar x: int32 = copy int32, 7\nunsafe then\n    var p: ptr<int32> = addr int32, x\n    var y: int32 = asm.aarch64 in(p: reg) then\n        ldr %0, [%1]\n    end\n    _ = writeln int32, y\nend\n", checked=True)]
    cases["TC-ASM-0033"] = [
        subcase("TC-ASM-0033", 1, "line_start.tc", program_asm("aarch64", ".incbin \"x\""),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        subcase("TC-ASM-0033", 2, "after_managed.tc", program_asm("aarch64", "@@L: .section .text"),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        subcase("TC-ASM-0033", 3, "block_comment.tc", program_asm("aarch64", "/* .incbin \"x\" */"),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        subcase("TC-ASM-0033", 4, "after_numeric_space.tc", program_asm("aarch64", "1 : .incbin \"x\""),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        subcase("TC-ASM-0033", 5, "after_numeric_tab.tc", program_asm("aarch64", "1\t: .incbin \"x\""),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        subcase("TC-ASM-0033", 6, "semicolon.tc", program_asm("aarch64", "nop; nop"),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        subcase("TC-ASM-0033", 7, "nul.tc", program_asm("aarch64", "nop\x00"),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        subcase("TC-ASM-0033", 8, "non_ascii.tc", program_asm("aarch64", "nop\né"),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        subcase("TC-ASM-0033", 9, "dot_float_prefix.tc", program_asm("aarch64", ".5"),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        subcase("TC-ASM-0033", 10, "isolated_dot_prefix.tc", program_asm("aarch64", "."),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        subcase("TC-ASM-0033", 11, "after_managed_dot_float.tc", program_asm("aarch64", "@@L: .5"),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        subcase("TC-ASM-0033", 12, "after_numeric_dot_float.tc", program_asm("aarch64", "1: .5"),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
    ]
    cases["TC-ASM-0034"] = [descriptor_sub("TC-ASM-0034", 1, "main.json", {
        "schema": 1, "fixture_kind": "asm-ir", "selector": "aarch64",
        "expected": {"output_paths": ["s", "s.a"], "diagnostic": "TC_CE_ASM_OPERAND"},
    }, fixture_kind="asm-ir", execution_mode="ir",
        profiles=("aarch64-linux-user",), selector="aarch64",
        diagnostic="TC_CE_ASM_OPERAND", exit_code=1)]
    cases["TC-ASM-0035"] = [
        subcase("TC-ASM-0035", 1, "negative.tc", program_asm_typed("aarch64", "int64", "mov %0, %1", "in(-9223372036854775808: imm)"), stdout="-9223372036854775808\n"),
        subcase("TC-ASM-0035", 2, "unsigned.tc", program_asm_typed("aarch64", "uint64", "mov %0, %1", "in(18446744073709551615u: imm)"), stdout="18446744073709551615\n"),
        subcase("TC-ASM-0035", 3, "const.tc",
                "#program\nconst K: int64 = 5\nunsafe then\n    var y: int64 = asm.aarch64 in(K: imm) then\n        mov %0, %1\n    end\n    _ = writeln int64, y\nend\n", stdout="5\n"),
    ]
    cases["TC-ASM-0036"] = [subcase("TC-ASM-0036", 1, "main.tc",
        program_asm("aarch64", "nop", "in()"), diagnostic="TC_CE_ASM_OPERAND", exit_code=1)]
    cases["TC-ASM-0037"] = [
        subcase("TC-ASM-0037", 1, "valid.tc", program_asm("aarch64", "nop").replace("    end\n", "    end /// done\n"),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        subcase("TC-ASM-0037", 2, "extra_token.tc", program_asm("aarch64", "nop").replace("    end\n", "    end extra\n"),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        subcase("TC-ASM-0037", 3, "missing_end.tc", "#program\nunsafe then\n    var y: int32 = asm.aarch64 then\n        mov %0, #1\n",
                diagnostic="TC_CE_MISSING_END", exit_code=1),
        subcase("TC-ASM-0037", 4, "end_whitespace.tc",
                program_asm("aarch64", "nop"), stdout="0\n"),
        subcase("TC-ASM-0037", 5, "end_semicolon.tc",
                program_asm("aarch64", "nop").replace("    end\n", "    end;\n"),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        subcase("TC-ASM-0037", 6, "end_nul.tc",
                program_asm("aarch64", "nop").replace("    end\n", "    end\x00\n"),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        subcase("TC-ASM-0037", 7, "end_block_comment.tc",
                program_asm("aarch64", "nop").replace("    end\n", "    end/*x*/\n"),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
    ]
    cases["TC-ASM-0038"] = [
        subcase("TC-ASM-0038", 1, "dot_ref.tc", program_asm("aarch64", "nop\n.Lfoo"),
                diagnostic="TC_CE_ASM_SYMBOL", exit_code=1),
        subcase("TC-ASM-0038", 2, "reserved_ref.tc", program_asm("aarch64", "bl tc_rt_i_secret"),
                diagnostic="TC_CE_ASM_SYMBOL", exit_code=1),
        subcase("TC-ASM-0038", 3, "float_token.tc", program_asm("aarch64", "nop\n// 0.5"), stdout="0\n"),
    ]
    cases["TC-ASM-0039"] = [subcase("TC-ASM-0039", 1, "main.tc",
        "#program\nunsafe then\n    var y: int32 = asm.aarch64 clobber(x0) then\n        mrs x0, FPCR\n        msr FPCR, x0\n        mov %0, #1\n    end\n    _ = writeln int32, y\nend\n")]
    cases["TC-ASM-0040"] = [
        subcase("TC-ASM-0040", 1, "unmanaged_ident.tc", program_asm("aarch64", "foo:\nnop"),
                diagnostic="TC_CE_ASM_LABEL", exit_code=1),
        subcase("TC-ASM-0040", 2, "numeric_label.tc", program_asm("aarch64", "1:\nnop"),
                diagnostic="TC_CE_ASM_LABEL", exit_code=1),
        subcase("TC-ASM-0040", 3, "dot_label.tc", program_asm("aarch64", ".Lfoo:\nnop"),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        subcase("TC-ASM-0040", 4, "dollar_directive.tc", program_asm("aarch64", "$foo: .incbin \"x\""),
                diagnostic="TC_CE_ASM_SYMBOL", exit_code=1),
        subcase("TC-ASM-0040", 5, "foo_space.tc", program_asm("aarch64", "foo :\nnop"),
                diagnostic="TC_CE_ASM_LABEL", exit_code=1),
        subcase("TC-ASM-0040", 6, "foo_tab.tc", program_asm("aarch64", "foo\t:\nnop"),
                diagnostic="TC_CE_ASM_LABEL", exit_code=1),
        subcase("TC-ASM-0040", 7, "managed_space.tc", program_asm("aarch64", "@@foo :\nnop"),
                diagnostic="TC_CE_ASM_LABEL", exit_code=1),
        subcase("TC-ASM-0040", 8, "numeric_space.tc", program_asm("aarch64", "1 :\nnop"),
                diagnostic="TC_CE_ASM_LABEL", exit_code=1),
        subcase("TC-ASM-0040", 9, "numeric_tab.tc", program_asm("aarch64", "1\t:\nnop"),
                diagnostic="TC_CE_ASM_LABEL", exit_code=1),
        subcase("TC-ASM-0040", 10, "numeric_forward.tc", program_asm("aarch64", "nop\n1f"),
                diagnostic="TC_CE_ASM_LABEL", exit_code=1),
        subcase("TC-ASM-0040", 11, "numeric_backward.tc", program_asm("aarch64", "nop\n1b"),
                diagnostic="TC_CE_ASM_LABEL", exit_code=1),
        subcase("TC-ASM-0040", 12, "assignment.tc", program_asm("aarch64", "foo=1"),
                diagnostic="TC_CE_ASM_SYMBOL", exit_code=1),
        subcase("TC-ASM-0040", 13, "comment_numeric.tc", program_asm("aarch64", "// 1f"),
                diagnostic="TC_CE_ASM_LABEL", exit_code=1),
        subcase("TC-ASM-0040", 14, "string_numeric.tc", program_asm("aarch64", "\"1f\""),
                diagnostic="TC_CE_ASM_LABEL", exit_code=1),
        subcase("TC-ASM-0040", 15, "valid_hex.tc", program_asm("aarch64", "nop\n// 0x1b"), stdout="0\n"),
    ]
    cases["TC-ASM-0041"] = [subcase("TC-ASM-0041", 1, "main.tc",
        "#program\nvar y: int32 = copy int32, 0\nunsafe then\n    _ = asm.aarch64 out(y: reg) then\n        mov %0, #1\n    end\n    _ = writeln int32, y\nend\n")]
    cases["TC-ASM-0042"] = [
        subcase("TC-ASM-0042", 1, "vm_safe.tc", lib_asm("aarch64", "add %0, %1, #1", annotation="@safe"),
                execution_mode="vm", profiles=spec.VM_PROFILES,
                diagnostic="TC_CE_ASM_VM", exit_code=1),
        subcase("TC-ASM-0042", 2, "unknown_target_ct.tc",
                "#program\nimport unknown_ct_probe\n",
                selector="unknown", mismatch=True, diagnostic="TC_CE_ASM_TARGET", exit_code=1),
        subcase("TC-ASM-0042", 3, "module_ct.tc",
                "#program\nimport ct_probe\n",
                diagnostic="TC_CE_CONST_FORM", exit_code=1),
        subcase("TC-ASM-0042", 4, "label_symbol.tc", program_asm("aarch64", "foo: .incbin \"x\""),
                diagnostic="TC_CE_ASM_LABEL", exit_code=1),
    ]
    cases["TC-ASM-0043"] = [
        subcase("TC-ASM-0043", 1, "main.tc", program_asm("aarch64", "nop", "clobber(x9, cc)")),
        subcase("TC-ASM-0043", 2, "arm32_cc.tc", program_asm("arm32", "nop", "clobber(cc)"),
                profiles=("arm32-baremetal",), selector="arm32", stdout="0\n"),
    ]
    cases["TC-ASM-0044"] = [
        intrinsic_sub("TC-ASM-0044", 1, "main.json", "TC_INTR_RT_IO_READ_INT",
                      expected={"result": "uint64", "void": False, "terminator": False}),
        intrinsic_sub("TC-ASM-0044", 2, "write.json", "TC_INTR_RT_IO_WRITE_INT",
                      expected={"result": "void", "all_or_nothing": True, "terminator": False}),
        intrinsic_sub("TC-ASM-0044", 3, "exit.json", "TC_INTR_RT_PLATFORM_EXIT",
                      expected={"result": "void", "terminator": True, "exit_code": 0}),
        intrinsic_sub("TC-ASM-0044", 4, "trap.json", "TC_INTR_RT_PLATFORM_TRAP",
                      expected={"result": "void", "terminator": True, "trap": "TC_RE_TRAP"},
                      param_values=[TC_RE_TRAP_VALUE, 2, 5, None], file_name="trap.tc"),
    ]
    cases["TC-ASM-0045"] = [intrinsic_sub("TC-ASM-0045", 1, "main.json",
        "TC_INTR_RT_IO_WRITE_INT", expected={"types": ["uint32", "uint32", "uint64"],
                                            "helper_abi": False, "result": "void",
                                            "all_or_nothing": True, "terminator": False})]
    cases["TC-ASM-0046"] = [
        subcase("TC-ASM-0046", 1, "allowed.tc", program_external_call("asm_test_root"),
                external=["asm_test_root"], stdout=""),
        subcase("TC-ASM-0046", 2, "default_empty.tc", program_external_call("asm_test_root"), exit_code=70, stdout=""),
        subcase("TC-ASM-0046", 3, "allowed_my_tc.tc", program_external_call("my_tc_x"), external=["my_tc_x"], stdout=""),
        subcase("TC-ASM-0046", 4, "allowed_dot.tc", program_external_call("foo.tc_bar"), external=["foo.tc_bar"], stdout=""),
        subcase("TC-ASM-0046", 5, "weak_directive.tc", program_asm("aarch64", ".weak asm_test_root"),
                diagnostic="TC_CE_SYNTAX", exit_code=1),
        descriptor_sub("TC-ASM-0046", 6, "object_weak.json", {
            "schema": 1, "fixture_kind": "toolchain", "selector": "aarch64",
            "mutation": "object-weak-symbol", "expected_exit": 70,
        }, fixture_kind="toolchain", execution_mode="aot",
            profiles=("aarch64-linux-user",), selector="aarch64", exit_code=70),
        descriptor_sub("TC-ASM-0046", 7, "object_section.json", {
            "schema": 1, "fixture_kind": "toolchain", "selector": "aarch64",
            "mutation": "object-section-reference", "expected_exit": 70,
        }, fixture_kind="toolchain", execution_mode="aot",
            profiles=("aarch64-linux-user",), selector="aarch64", exit_code=70),
        descriptor_sub("TC-ASM-0046", 8, "object_dollar_global.json", {
            "schema": 1, "fixture_kind": "toolchain", "selector": "aarch64",
            "mutation": "object-dollar-global-und", "expected_exit": 70,
        }, fixture_kind="toolchain", execution_mode="aot",
            profiles=("aarch64-linux-user",), selector="aarch64", exit_code=70),
        descriptor_sub("TC-ASM-0046", 9, "object_local_mapping.json", {
            "schema": 1, "fixture_kind": "toolchain", "selector": "aarch64",
            "mutation": "object-local-mapping", "expected_exit": 0,
        }, fixture_kind="toolchain", execution_mode="aot",
            profiles=("aarch64-linux-user",), selector="aarch64", exit_code=0),
        descriptor_sub("TC-ASM-0046", 10, "object_literal_pool.json", {
            "schema": 1, "fixture_kind": "toolchain", "selector": "aarch64",
            "mutation": "object-literal-pool", "expected_exit": 0,
        }, fixture_kind="toolchain", execution_mode="aot",
            profiles=("aarch64-linux-user",), selector="aarch64", exit_code=0),
        descriptor_sub("TC-ASM-0046", 11, "object_relaxation.json", {
            "schema": 1, "fixture_kind": "toolchain", "selector": "riscv32",
            "mutation": "object-relaxation", "expected_exit": 0,
        }, fixture_kind="toolchain", execution_mode="aot",
            profiles=("riscv32-baremetal",), selector="riscv32", exit_code=0),
    ]
    cases["TC-ASM-0047"] = [
        subcase("TC-ASM-0047", 1, "invalid_clobber.tc", program_asm("aarch64", "nop", "clobber(x99)"),
                diagnostic="TC_CE_ASM_CLOBBER", exit_code=1),
        subcase("TC-ASM-0047", 2, "capacity.tc",
                "#program\n" + "".join(f"var {name}: int32 = copy int32, 0\n" for name in "abcdefghijklmnopqrst") +
                "unsafe then\n    _ = asm.aarch64 out(a: reg, b: reg, c: reg, d: reg, e: reg, f: reg, g: reg, h: reg, i: reg, j: reg, k: reg, l: reg, m: reg, n: reg, o: reg, p: reg, q: reg, r: reg, s: reg, t: reg) clobber(x9) then\n        nop\n    end\nend\n",
                diagnostic="TC_CE_ASM_OPERAND", exit_code=1),
    ]
    cases["TC-ASM-0048"] = [subcase("TC-ASM-0048", 1, "main.tc",
        "#program\nunsafe then\n    var y: int32 = asm.aarch64 then\n    end\n    _ = writeln int32, y\nend\n")]
    cases["TC-ASM-0049"] = [descriptor_sub("TC-ASM-0049", 1, "main.json", {
        "schema": 1, "fixture_kind": "asm-ir", "selector": "aarch64",
        "expected": {"has_result": False, "terminator": False,
                     "pure_output_src": "TC_OP_DISCARD", "union_value": 0,
                     "padding_excluded_from_comparison": True, "frozen_readonly": True,
                     "arena_owned": True},
    }, fixture_kind="asm-ir", execution_mode="ir",
        profiles=("aarch64-linux-user",), selector="aarch64")]
    cases["TC-ASM-0050"] = [
        subcase("TC-ASM-0050", 1, "assignment.tc", program_asm("aarch64", "foo = 1"),
                diagnostic="TC_CE_ASM_SYMBOL", exit_code=1),
        subcase("TC-ASM-0050", 2, "reserved_ref.tc", program_asm("aarch64", "bl tc_rt_i_secret"),
                diagnostic="TC_CE_ASM_SYMBOL", exit_code=1),
        descriptor_sub("TC-ASM-0050", 3, "object_definition.json", {
            "schema": 1, "fixture_kind": "toolchain", "selector": "aarch64",
            "mutation": "object-symbol-definition", "expected_exit": 70,
        }, fixture_kind="toolchain", execution_mode="aot",
            profiles=("aarch64-linux-user",), selector="aarch64", exit_code=70),
    ]
    return cases


def main() -> None:
    plan_text = PLAN.read_text(encoding="utf-8")
    appendix = plan_text.split("## 附录 A", 1)[1]
    expected = {}
    for line in appendix.splitlines():
        match = re.match(r"\| `(TC-ASM-\d{4})` \| `([^`]+)` \| (.+) \|$", line)
        if match:
            case_id, directory, expectation = match.groups()
            expected[case_id] = (directory, expectation)
    specs = case_specs()
    if set(specs) != set(expected):
        raise SystemExit(f"fixture authoring cases differ: {sorted(set(expected) ^ set(specs))}")
    for case_id, (directory, expectation) in expected.items():
        expectation = spec.current_case_expectation(case_id, expectation)
        case_dir = FIXTURES / directory
        case_dir.mkdir(parents=True, exist_ok=True)
        subcases = []
        for sub in specs[case_id]:
            content = sub["content"]
            metadata = {key: value for key, value in sub.items() if key != "content"}
            source_path = case_dir / metadata["source"]
            source_path.parent.mkdir(parents=True, exist_ok=True)
            source_path.write_text(content, encoding="utf-8")
            if not metadata["assertions"]:
                metadata["assertions"] = [expectation]
            subcases.append(metadata)
        for name, content in CASE_COMPANIONS.get(case_id, {}).items():
            (case_dir / name).write_text(content, encoding="utf-8")
        external_names = sorted({name for sub in subcases for name in sub["asm_external_symbols"]})
        for name in external_names:
            (case_dir / f"{name}.S").write_text(
                f'.section .text.{name},"ax",%progbits\n'
                f'.globl {name}\n.type {name},%function\n{name}:\n    ret\n'
                f'.size {name}, .-{name}\n', encoding="utf-8")
        sidecar = {"case_id": case_id, "directory": directory,
                   "expectation": expectation, "subcases": subcases}
        (case_dir / "case.json").write_text(json.dumps(sidecar, ensure_ascii=False, indent=2) + "\n",
                                           encoding="utf-8")
    (FIXTURES / "diagnostic_positions.json").write_text(
        json.dumps(DIAGNOSTIC_POSITIONS, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
