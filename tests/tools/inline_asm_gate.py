#!/usr/bin/env python3
"""Validate the frozen 0.0.50 inline-assembly documents and fixture manifest."""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

import inline_asm_manifest_gen as manifest_gen

ROOT = Path(__file__).resolve().parents[2]
STANDARD = ROOT / "docs/standards/TC语言及编译器标准-0.0.50.md"
BASELINE = ROOT / "docs/standards/TC语言及编译器标准-0.0.46.md"
DESIGN = ROOT / "docs/designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md"
PLAN = ROOT / "docs/plans/TC开发计划-0.0.50.md"
MANIFEST = ROOT / "tests/fixtures/inline_asm/manifest.json"
PROTOCOL = ROOT / "tests/fixtures/inline_asm/m0a_protocol.json"
INDEXES = (ROOT / "README.md", ROOT / "tests/README.md", ROOT / "docs/README.md")
SUITES = (
    "frontend.inline_asm", "ir.asm_intrinsics", "backend.inline_asm_shape",
    "backend.asm_execution", "runtime.intrinsics", "conformance.s12_inline_asm",
    "determinism.s12", "adversarial.inline_asm",
)
PROFILES = ("aarch64-linux-user", "aarch64-baremetal", "arm32-baremetal",
            "riscv32-baremetal")
ASM_CODES = {
    "TC_CE_ASM_TARGET", "TC_CE_ASM_OPERAND", "TC_CE_ASM_CLOBBER",
    "TC_CE_ASM_LABEL", "TC_CE_ASM_SYMBOL", "TC_CE_ASM_VM", "TC_CE_ASM_EFFECT",
}
REGISTRY = (
    ("TC_INTR_RT_IO_READ_INT", "(tag: uint32) -> uint64", "否", "活跃"),
    ("TC_INTR_RT_IO_READ_F32", "(tag: uint32) -> uint64", "否", "活跃"),
    ("TC_INTR_RT_IO_READ_F64", "(tag: uint32) -> uint64", "否", "活跃"),
    ("TC_INTR_RT_IO_WRITE_INT", "(tag: uint32, newline: uint32, bits: uint64) -> void", "否", "活跃"),
    ("TC_INTR_RT_IO_WRITE_F32", "(tag: uint32, newline: uint32, bits: uint64) -> void", "否", "活跃"),
    ("TC_INTR_RT_IO_WRITE_F64", "(tag: uint32, newline: uint32, bits: uint64) -> void", "否", "活跃"),
    ("TC_INTR_RT_PLATFORM_EXIT", "(code: uint32) -> void", "是", "活跃"),
    ("TC_INTR_RT_PLATFORM_TRAP", "(code: uint32, line: uint32, column: uint32, file: ptr<uint8>) -> void", "是", "活跃"),
    ("TC_INTR_RT_HEAP_ALLOC", "(size: usize, align: usize) -> usize", "否", "保留；0.0.50 禁止发射"),
    ("TC_INTR_RT_HEAP_FREE", "(address: usize) -> void", "否", "保留；0.0.50 禁止发射"),
)


class GateError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise GateError(message)


def section(text: str, start: str, end: str) -> str:
    first = text.index(start)
    last = text.index(end, first + len(start))
    return text[first:last]


def rows(text: str) -> list[list[str]]:
    return [[cell.strip() for cell in line.strip().strip("|").split("|")]
            for line in text.splitlines() if line.strip().startswith("|")]


def diagnostics(text: str) -> list[str]:
    marker = "### 12.3 诊断码" if "### 12.3 诊断码" in text else "### 13.3 诊断码"
    end = "### 12.4" if "### 12.3 诊断码" in text else "### 13.4"
    body = section(text, marker, end)
    return [row[0].strip("`") for row in rows(body)
            if re.fullmatch(r"`TC_(CE|RE)_[A-Z0-9_]+`", row[0])]


def opcodes(text: str) -> set[str]:
    body = section(text, "### 6.2 opcode 表", "### 6.3")
    found: set[str] = set()
    for row in rows(body):
        if not row or not row[0].startswith("`"):
            continue
        cell = row[0].strip("`")
        if "/" not in cell and not re.fullmatch(r"[a-z_]+(?:\.[a-z]+)?", cell):
            continue
        for item in cell.split("/"):
            name = item.strip().strip("`")
            if re.fullmatch(r"[a-z_]+(?:\.[a-z]+)?", name):
                found.add(re.sub(r"\.(wrap|ieee|volatile)$", "", name))
    return found


def parse_manifest() -> dict:
    try:
        value = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GateError(f"manifest: {exc}") from exc
    require(isinstance(value, dict) and value.get("schema") == 1, "manifest schema")
    require(set(value) == {"schema", "status", "cases"}, "manifest top-level fields")
    require(value["status"] == "frozen-draft", "manifest status")
    return value


def safe_relative(value: object, label: str) -> str:
    require(isinstance(value, str) and value, f"{label} must be a nonempty string")
    path = Path(value)
    require(not path.is_absolute() and ".." not in path.parts and "\\" not in value,
            f"{label} must be a normalized relative path")
    return value


def string_list(value: object, allowed: set[str], label: str) -> list[str]:
    require(isinstance(value, list) and value, f"{label} must be a nonempty array")
    require(all(isinstance(item, str) and item in allowed for item in value),
            f"{label} contains an unknown value")
    require(len(value) == len(set(value)), f"{label} contains duplicates")
    return value


def validate_manifest(value: dict, plan_text: str, known_codes: set[str]) -> dict:
    appendix = section(plan_text, "## 附录 A", "## 附录 B") if "## 附录 B" in plan_text else plan_text.split("## 附录 A", 1)[1]
    expected_cases = []
    for row in rows(appendix):
        if re.fullmatch(r"`TC-ASM-\d{4}`", row[0]):
            expected_cases.append((row[0].strip("`"), row[1].strip("`"), row[2]))
    require(len(expected_cases) == 50, "plan appendix must contain 50 cases")
    cases = value["cases"]
    require(len(cases) == 50, "manifest must contain 50 cases")
    contracts: set[str] = set()
    tests: set[str] = set()
    for case, (case_id, directory, expectation) in zip(cases, expected_cases):
        require(set(case) == {"id", "directory", "expectation", "subcases"},
                f"{case_id} case fields")
        require((case["id"], case["directory"], case["expectation"]) ==
                (case_id, directory, expectation), f"{case_id} appendix mismatch")
        require(isinstance(case["subcases"], list) and case["subcases"],
                f"{case_id} needs subcases")
        for index, sub in enumerate(case["subcases"], 1):
            fields = {"id", "source", "profiles", "selector", "build_modes", "checked",
                      "debug", "optimization_levels", "stdin", "stdout", "exit_code",
                      "trap", "diagnostic", "assertions", "expectation_source",
                      "contract_ids", "test_ids", "asm_external_symbols"}
            require(set(sub) == fields, f"{case_id}.{index:02d} subcase fields")
            require(sub["id"] == f"{case_id}.{index:02d}", f"{case_id} subcase id/order")
            safe_relative(sub["source"], f"{sub['id']} source")
            require(sub["source"].endswith((".tc", ".json")), f"{sub['id']} source extension")
            string_list(sub["profiles"], set(PROFILES), f"{sub['id']} profiles")
            require(sub["selector"] in (None, "aarch64", "arm32", "riscv32"),
                    f"{sub['id']} selector")
            string_list(sub["build_modes"], {"release", "checked"}, f"{sub['id']} modes")
            require(type(sub["checked"]) is bool and type(sub["debug"]) is bool,
                    f"{sub['id']} checked/debug")
            string_list(sub["optimization_levels"], {"O0", "O2"}, f"{sub['id']} opt")
            require(isinstance(sub["stdin"], str) and isinstance(sub["stdout"], str),
                    f"{sub['id']} streams")
            require(type(sub["exit_code"]) is int and sub["exit_code"] >= 0,
                    f"{sub['id']} exit code")
            require(sub["trap"] is None or sub["trap"] in known_codes,
                    f"{sub['id']} trap")
            require(sub["diagnostic"] is None or sub["diagnostic"] in known_codes,
                    f"{sub['id']} diagnostic")
            require(isinstance(sub["assertions"], list) and sub["assertions"] and
                    all(isinstance(item, str) and item for item in sub["assertions"]),
                    f"{sub['id']} assertions")
            require(isinstance(sub["expectation_source"], str) and sub["expectation_source"],
                    f"{sub['id']} expectation source")
            contract_ids = string_list(sub["contract_ids"], {
                f"ASM-C-{number:03d}" for number in
                (1, 10, 11, 12, 13, 14, 15, 20, 21, 30, 31, 32, 33, 34, 35, 36, 37, 40, 41, 42, 50, 60, 70)
            }, f"{sub['id']} contracts")
            test_ids = string_list(sub["test_ids"], set(SUITES) | {
                "ir.unit", "t1.observe", "t2.debug", "toolchain.runtime_layout",
                "conformance.s11_artifact",
            }, f"{sub['id']} tests")
            names = sub["asm_external_symbols"]
            require(isinstance(names, list), f"{sub['id']} external symbols")
            require(all(isinstance(name, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.$]*", name)
                        and not name.startswith(("tc_", "__tc_")) for name in names),
                    f"{sub['id']} external symbol")
            require(len(names) == len(set(names)), f"{sub['id']} duplicate external symbol")
            contracts.update(contract_ids)
            tests.update(test_ids)
    plan_contracts = set(re.findall(r"\| (ASM-C-\d{3}) \|", plan_text))
    require(contracts == plan_contracts, f"manifest contract coverage: {sorted(plan_contracts - contracts)}")
    require(set(SUITES) <= tests, "manifest does not map every planned suite")
    return {"cases": len(cases), "subcases": sum(len(case["subcases"]) for case in cases),
            "contracts": len(contracts), "suites": len(tests)}


def validate(require_frozen: bool = False, *, standard_text: str | None = None,
             design_text: str | None = None, plan_text: str | None = None,
             manifest_value: dict | None = None,
             positions_value: dict | None = None,
             protocol_value: dict | None = None) -> dict:
    standard = STANDARD.read_text(encoding="utf-8") if standard_text is None else standard_text
    baseline = BASELINE.read_text(encoding="utf-8")
    design = DESIGN.read_text(encoding="utf-8") if design_text is None else design_text
    plan = PLAN.read_text(encoding="utf-8") if plan_text is None else plan_text
    if require_frozen:
        for name, text in (("standard", standard), ("design", design), ("plan", plan)):
            require("冻结候选" not in text and re.search(r"文档状态(?:\*\*)?：已冻结", text),
                    f"{name} is not frozen")
    old_codes = diagnostics(baseline)
    new_codes = diagnostics(standard)
    require(len(old_codes) == 80 and len(set(old_codes)) == 80, "baseline diagnostic table")
    require(len(new_codes) == 87 and len(set(new_codes)) == 87, "0.0.50 diagnostic table")
    require(sum(code.startswith("TC_CE_") for code in new_codes) == 72, "CE count")
    require(sum(code.startswith("TC_RE_") for code in new_codes) == 15, "RE count")
    require(set(new_codes) - set(old_codes) == ASM_CODES, "diagnostic increment")
    require(set(old_codes) <= set(new_codes), "baseline diagnostic removed")
    design_codes = [row[0].strip("`") for row in rows(section(design, "### 6.3", "### 6.4"))
                    if row[0].startswith("`TC_CE_ASM_")]
    require(set(design_codes) == ASM_CODES and len(design_codes) == 7, "design diagnostic table")
    source_ops = opcodes(standard)
    require(len(opcodes(baseline)) == 51, "baseline opcode table")
    require(len(source_ops) == 51 and "intrinsic" not in source_ops and "asm" not in source_ops,
            "source opcode table")
    require(source_ops == opcodes(baseline), "baseline opcode changed")
    require("0.0.50 源码 opcode 共 52 个，内部 IR opcode 共 53 个" in standard,
            "opcode count declaration")
    registry_rows = [row for row in rows(section(design, "### 9.2", "### 9.3"))
                     if row and row[0].isdigit()]
    require(len(registry_rows) == 10, "registry row count")
    for index, (row, expected) in enumerate(zip(registry_rows, REGISTRY)):
        require(int(row[0]) == index, f"registry id {index}")
        require((row[1].strip("`"), row[2].strip("`"), row[3], row[5]) == expected,
                f"registry entry {index}")
    plan_suites = tuple(row[0].strip("`") for row in rows(section(plan, "### 3.2", "### 3.3"))
                        if row and re.fullmatch(r"`[a-z0-9_.]+`", row[0]))
    require(plan_suites == SUITES, "planned suite table")
    command_text = section(plan, "### 9.1", "## 10.").replace("\\", "")
    for suite in SUITES:
        require(re.search(rf"(?<![A-Za-z0-9_.]){re.escape(suite)}(?![A-Za-z0-9_.])", command_text),
                f"suite missing from acceptance commands: {suite}")
    cmake = (ROOT / "tests/CMakeLists.txt").read_text(encoding="utf-8")
    registered = set(re.findall(r"add_test\(NAME\s+([^\s)]+)", cmake))
    require(not registered.intersection(SUITES), "planned suite registered before M0b")
    for index in INDEXES:
        text = index.read_text(encoding="utf-8")
        for suite in SUITES:
            require(re.search(rf"(?<![A-Za-z0-9_.]){re.escape(suite)}(?![A-Za-z0-9_.])", text),
                    f"{index.name} missing suite {suite}")
    positions = (json.loads((MANIFEST.parent / "diagnostic_positions.json").read_text(encoding="utf-8"))
                 if positions_value is None else positions_value)
    require(set(positions) == ASM_CODES, "diagnostic position samples must cover asm codes")
    for code, sample in positions.items():
        require(isinstance(sample, dict) and set(sample) == {"source", "stage", "line", "column", "token"},
                f"{code} position sample fields")
        require(sample["stage"] in {"LEX", "SYN", "LEX/SYN", "SEM", "CT"}, f"{code} stage")
        require(all(type(sample[key]) is int and sample[key] >= 1 for key in ("line", "column")),
                f"{code} position")
    manifest = parse_manifest() if manifest_value is None else manifest_value
    manifest_summary = validate_manifest(manifest, plan, set(new_codes))
    for case in manifest["cases"]:
        for sub in case["subcases"]:
            if sub["diagnostic"] in ASM_CODES and sub["id"] in {
                    "TC-ASM-0016.01", "TC-ASM-0017.01", "TC-ASM-0018.01",
                    "TC-ASM-0019.01", "TC-ASM-0020.01", "TC-ASM-0021.01",
                    "TC-ASM-0038.01"}:
                sample = positions[sub["diagnostic"]]
                require(sample["source"] == sub["source"],
                        f"{sub['id']} diagnostic position source mismatch")
    require(manifest == manifest_gen.build_manifest(), "manifest differs from generator")
    protocol = (json.loads(PROTOCOL.read_text(encoding="utf-8"))
                if protocol_value is None else protocol_value)
    require(protocol == {
        "schema": 1, "status": "frozen",
        "baseline_source": "#program\n_ = writeln int32, 0\n",
        "profiles": list(PROFILES), "artifacts": ["asm", "elf", "flat"], "repeat": 2,
        "comparisons": ["sha256", "section_names", "section_sizes", "bss_size",
                        "undefined_symbols", "archive_members"],
        "formal_b0": "M0b",
        "observation": ["stdout", "stderr", "exit_status", "diagnostic",
                        "artifact_sha256", "linemap"],
    }, "M0a protocol drift")
    return {"result": "PASS", "ce": 72, "re": 15, "source_opcodes": 52,
            "ir_opcodes": 53, "registry": 10, **manifest_summary}


def selftest() -> dict:
    summary = validate(require_frozen=True)
    standard = STANDARD.read_text(encoding="utf-8")
    design = DESIGN.read_text(encoding="utf-8")
    plan = PLAN.read_text(encoding="utf-8")
    manifest = parse_manifest()
    positions = json.loads((MANIFEST.parent / "diagnostic_positions.json").read_text(encoding="utf-8"))
    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    mutations: list[dict] = []

    def add(label: str, **kwargs: object) -> None:
        mutations.append({"label": label, **kwargs})

    add("diagnostic", standard_text=standard.replace("| `TC_CE_ASM_VM` |", "| `TC_CE_ASM_BROKEN` |", 1))
    add("opcode-count", standard_text=standard.replace("源码 opcode 共 52 个", "源码 opcode 共 51 个", 1))
    add("registry", design_text=design.replace("`TC_INTR_RT_HEAP_FREE`", "`TC_INTR_RT_HEAP_RELEASE`", 1))
    add("suite-table", plan_text=plan.replace(
        "| `determinism.s12` | asm/ELF/flat/IR/linemap", "| `determinism.s12_broken` | asm/ELF/flat/IR/linemap", 1))
    add("suite-command", plan_text=plan.replace(
        "|determinism\\.s12)$", "|determinism\\.s12_broken)$", 1))
    bad_case = copy.deepcopy(manifest)
    bad_case["cases"][-1]["id"] = "TC-ASM-9999"
    add("fixture-id", manifest_value=bad_case)
    bad_symbol = copy.deepcopy(manifest)
    bad_symbol["cases"][0]["subcases"][0]["asm_external_symbols"] = ["$d"]
    add("external-symbol", manifest_value=bad_symbol)
    bad_duplicate = copy.deepcopy(manifest)
    bad_duplicate["cases"][0]["subcases"][0]["asm_external_symbols"] = ["external", "external"]
    add("duplicate-symbol", manifest_value=bad_duplicate)
    bad_positions = copy.deepcopy(positions)
    bad_positions["TC_CE_ASM_VM"]["stage"] = "RT"
    add("diagnostic-position", positions_value=bad_positions)
    bad_protocol = copy.deepcopy(protocol)
    bad_protocol["artifacts"] = ["asm", "elf"]
    add("m0a-protocol", protocol_value=bad_protocol)
    for mutation in mutations:
        label = mutation.pop("label")
        try:
            validate(**mutation)
        except (GateError, ValueError, KeyError, IndexError, TypeError, AttributeError):
            continue
        raise GateError(f"selftest accepted mutation: {label}")
    return {**summary, "negative_cases": len(mutations)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--selftest", action="store_true")
    parser.add_argument("--require-frozen", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = selftest() if args.selftest else validate(args.require_frozen)
    except (GateError, OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        print(f"inline-asm gate: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
