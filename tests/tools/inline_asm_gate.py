#!/usr/bin/env python3
"""Validate the frozen 0.0.50 inline-assembly documents and fixture manifest."""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

import inline_asm_fixture_spec as fixture_spec
import inline_asm_fixtures as fixture_harness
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
PROFILES = fixture_spec.AOT_PROFILES
ALL_PROFILES = fixture_spec.ALL_PROFILES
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
    require(isinstance(value, dict) and value.get("schema") == 2, "manifest schema")
    require(set(value) == {"schema", "status", "cases"}, "manifest top-level fields")
    require(value["status"] == "frozen", "manifest status")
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
    fixture_spec.validate_spec_against_plan(plan_text)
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
    stats = {
        "null_selectors": 0,
        "asm_null_selectors": 0,
        "intrinsic_null_selectors": 0,
        "all_four_profile_subcases": 0,
        "nonempty_allowlists": 0,
        "vm_subcases": 0,
        "intrinsic_subcases": 0,
        "asm_ir_subcases": 0,
        "toolchain_subcases": 0,
        "target_mismatch_subcases": 0,
    }
    for case, (case_id, directory, expectation) in zip(cases, expected_cases):
        expectation = fixture_spec.current_case_expectation(case_id, expectation)
        require(set(case) == {"id", "directory", "expectation", "subcases"},
                f"{case_id} case fields")
        require((case["id"], case["directory"], case["expectation"]) ==
                (case_id, directory, expectation), f"{case_id} appendix mismatch")
        require(isinstance(case["subcases"], list) and case["subcases"],
                f"{case_id} needs subcases")
        expected_contracts = set(fixture_spec.CASE_CONTRACTS[case_id])
        expected_tests = set(fixture_spec.tests_for(case_id))
        for index, sub in enumerate(case["subcases"], 1):
            fields = {"id", "source", "source_kind", "fixture_kind", "execution_mode",
                      "profiles", "selector", "expect_target_mismatch", "build_modes",
                      "checked", "debug", "optimization_levels", "stdin", "stdout",
                      "exit_code", "trap", "diagnostic", "assertions",
                      "expectation_source", "contract_ids", "test_ids",
                      "asm_external_symbols"}
            require(set(sub) == fields, f"{case_id}.{index:02d} subcase fields")
            require(sub["id"] == f"{case_id}.{index:02d}", f"{case_id} subcase id/order")
            safe_relative(sub["source"], f"{sub['id']} source")
            require(Path(directory) in Path(sub["source"]).parents,
                    f"{sub['id']} source escapes case directory")
            require(sub["source_kind"] in {"tc", "json"}, f"{sub['id']} source kind")
            require(Path(sub["source"]).suffix == f".{sub['source_kind']}",
                    f"{sub['id']} source kind/extension mismatch")
            require(sub["fixture_kind"] in {"asm-source", "intrinsic-ir", "asm-ir", "toolchain"},
                    f"{sub['id']} fixture kind")
            require(sub["execution_mode"] in {"aot", "vm", "ir"},
                    f"{sub['id']} execution mode")
            profiles = string_list(sub["profiles"], set(ALL_PROFILES), f"{sub['id']} profiles")
            require(sub["selector"] in (None, "unknown", "aarch64", "arm32", "riscv32"),
                    f"{sub['id']} selector")
            require(type(sub["expect_target_mismatch"]) is bool,
                    f"{sub['id']} target mismatch flag")
            string_list(sub["build_modes"], {"release", "checked"}, f"{sub['id']} modes")
            require(type(sub["checked"]) is bool and type(sub["debug"]) is bool,
                    f"{sub['id']} checked/debug")
            string_list(sub["optimization_levels"], {"O0", "O2"}, f"{sub['id']} opt")
            require(isinstance(sub["stdin"], str) and isinstance(sub["stdout"], str),
                    f"{sub['id']} streams")
            require(type(sub["exit_code"]) is int and sub["exit_code"] >= 0,
                    f"{sub['id']} exit code")
            require(sub["trap"] is None or (sub["trap"] in known_codes and sub["trap"].startswith("TC_RE_")),
                    f"{sub['id']} trap")
            require(sub["diagnostic"] is None or
                    (sub["diagnostic"] in known_codes and sub["diagnostic"].startswith("TC_CE_")),
                    f"{sub['id']} diagnostic")
            if sub["diagnostic"] is not None:
                require(sub["exit_code"] == 1, f"{sub['id']} diagnostic exit code")
            elif sub["trap"] is not None:
                require(sub["exit_code"] == 1, f"{sub['id']} runtime trap exit code")
            else:
                require(sub["exit_code"] in {0, 70, 71}, f"{sub['id']} implementation exit code")
            require(isinstance(sub["assertions"], list) and sub["assertions"] and
                    all(isinstance(item, str) and item for item in sub["assertions"]),
                    f"{sub['id']} assertions")
            require(isinstance(sub["expectation_source"], str) and sub["expectation_source"],
                    f"{sub['id']} expectation source")
            contract_ids = string_list(sub["contract_ids"], expected_contracts,
                                       f"{sub['id']} contracts")
            require(set(contract_ids) == expected_contracts,
                    f"{sub['id']} contract mapping mismatch")
            test_ids = string_list(sub["test_ids"], expected_tests, f"{sub['id']} tests")
            require(set(test_ids) == expected_tests, f"{sub['id']} test mapping mismatch")
            names = sub["asm_external_symbols"]
            require(isinstance(names, list), f"{sub['id']} external symbols")
            require(all(isinstance(name, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.$]*", name)
                        and not name.startswith(("tc_", "__tc_")) for name in names),
                    f"{sub['id']} external symbol")
            require(len(names) == len(set(names)), f"{sub['id']} duplicate external symbol")

            if sub["fixture_kind"] == "asm-source":
                require(sub["source_kind"] == "tc" and sub["selector"] is not None,
                        f"{sub['id']} asm source requires selector")
                require(sub["execution_mode"] in {"aot", "vm"},
                        f"{sub['id']} asm execution mode")
                if sub["execution_mode"] == "aot":
                    if sub["expect_target_mismatch"]:
                        require(sub["diagnostic"] == "TC_CE_ASM_TARGET",
                                f"{sub['id']} target mismatch diagnostic")
                        require(sub["selector"] == "unknown" or
                                all(profile not in fixture_spec.COMPATIBLE_PROFILES[sub["selector"]]
                                    for profile in profiles),
                                f"{sub['id']} target mismatch pair is compatible")
                    else:
                        require(sub["selector"] in fixture_spec.COMPATIBLE_PROFILES,
                                f"{sub['id']} unknown selector without mismatch")
                        require(all(profile in fixture_spec.COMPATIBLE_PROFILES[sub["selector"]]
                                    for profile in profiles),
                                f"{sub['id']} selector/profile mismatch")
                else:
                    require(set(profiles) <= set(fixture_spec.VM_PROFILES),
                            f"{sub['id']} VM execution requires VM profiles")
            elif sub["fixture_kind"] == "intrinsic-ir":
                require(sub["source_kind"] == "json" and sub["selector"] is None,
                        f"{sub['id']} intrinsic IR requires JSON source and null selector")
                require(not sub["expect_target_mismatch"] and not names,
                        f"{sub['id']} intrinsic IR cannot use asm target metadata")
            elif sub["fixture_kind"] == "asm-ir":
                require(sub["source_kind"] == "json" and sub["selector"] in fixture_spec.SELECTORS and
                        sub["execution_mode"] == "ir", f"{sub['id']} asm IR metadata")
                require(all(profile in fixture_spec.COMPATIBLE_PROFILES[sub["selector"]]
                            for profile in profiles), f"{sub['id']} asm IR profile mismatch")
                require(not sub["expect_target_mismatch"] and not names,
                        f"{sub['id']} asm IR cannot use mismatch or external metadata")
            else:
                require(sub["source_kind"] == "json" and sub["selector"] in fixture_spec.SELECTORS and
                        sub["execution_mode"] == "aot", f"{sub['id']} toolchain metadata")
                require(all(profile in fixture_spec.COMPATIBLE_PROFILES[sub["selector"]]
                            for profile in profiles), f"{sub['id']} toolchain profile mismatch")
                require(not sub["expect_target_mismatch"] and not names,
                        f"{sub['id']} toolchain cannot use mismatch or external metadata")

            if sub["expect_target_mismatch"]:
                stats["target_mismatch_subcases"] += 1
            if sub["selector"] is None:
                stats["null_selectors"] += 1
                stats["asm_null_selectors" if sub["fixture_kind"] == "asm-source"
                      else "intrinsic_null_selectors"] += 1
            if set(profiles) == set(PROFILES):
                stats["all_four_profile_subcases"] += 1
            if names:
                stats["nonempty_allowlists"] += 1
            if sub["execution_mode"] == "vm":
                stats["vm_subcases"] += 1
            if sub["fixture_kind"] == "intrinsic-ir":
                stats["intrinsic_subcases"] += 1
            elif sub["fixture_kind"] == "asm-ir":
                stats["asm_ir_subcases"] += 1
            elif sub["fixture_kind"] == "toolchain":
                stats["toolchain_subcases"] += 1
            contracts.update(contract_ids)
            tests.update(test_ids)

        if case_id == "TC-ASM-0016":
            require(all(sub["execution_mode"] == "vm" and sub["diagnostic"] == "TC_CE_ASM_VM"
                        for sub in case["subcases"]), "VM rejection fixture must exercise VM mode")
        elif case_id == "TC-ASM-0017":
            require(any(sub["expect_target_mismatch"] for sub in case["subcases"]),
                    "target mismatch fixture needs an explicit mismatch pair")
        elif case_id in {"TC-ASM-0022", "TC-ASM-0023"}:
            require({sub["execution_mode"] for sub in case["subcases"]} == {"vm", "aot"},
                    f"{case_id} must cover VM and AOT")
        elif case_id in {"TC-ASM-0024", "TC-ASM-0044", "TC-ASM-0045"}:
            require(all(sub["fixture_kind"] == "intrinsic-ir" and sub["selector"] is None
                        for sub in case["subcases"]), f"{case_id} must be intrinsic IR")
        elif case_id == "TC-ASM-0030":
            require(all(sub["fixture_kind"] == "toolchain" for sub in case["subcases"]),
                    "global symbol definition must use a toolchain descriptor")
        elif case_id == "TC-ASM-0049":
            require(all(sub["fixture_kind"] == "asm-ir" for sub in case["subcases"]),
                    "asm IR shapes must use an asm-ir descriptor")
        elif case_id == "TC-ASM-0027":
            require(any(sub["asm_external_symbols"] for sub in case["subcases"]),
                    "external symbol root fixture needs a positive allowlist")
        elif case_id == "TC-ASM-0046":
            require(any(sub["asm_external_symbols"] for sub in case["subcases"]) and
                    any(not sub["asm_external_symbols"] for sub in case["subcases"]),
                    "allowlist fixture needs positive and default-empty paths")
            require("asm_test_root" in {name for sub in case["subcases"]
                                        for name in sub["asm_external_symbols"]},
                    "allowlist fixture needs asm_test_root positive coverage")
        if case_id in {"TC-ASM-0018", "TC-ASM-0019", "TC-ASM-0033", "TC-ASM-0037",
                       "TC-ASM-0038", "TC-ASM-0040", "TC-ASM-0042", "TC-ASM-0046",
                       "TC-ASM-0047", "TC-ASM-0050"}:
            require(len(case["subcases"]) >= 2, f"{case_id} needs multiple semantic subcases")

    plan_contracts = set(re.findall(r"(?m)^\| (ASM-C-\d{3}) \|", plan_text))
    require(contracts == plan_contracts, f"manifest contract coverage: {sorted(plan_contracts - contracts)}")
    require(set(SUITES) <= tests, "manifest does not map every planned suite")
    return {"cases": len(cases), "subcases": sum(len(case["subcases"]) for case in cases),
            "contracts": len(contracts), "suites": len(tests), **stats}


def validate(require_frozen: bool = False, *, standard_text: str | None = None,
             design_text: str | None = None, plan_text: str | None = None,
             manifest_value: dict | None = None,
             positions_value: dict | None = None,
             protocol_value: dict | None = None,
             cmake_text: str | None = None) -> dict:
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
    cmake = ((ROOT / "tests/CMakeLists.txt").read_text(encoding="utf-8")
             if cmake_text is None else cmake_text)
    registered = re.findall(r"add_test\(NAME\s+([^\s)]+)", cmake)
    for suite in SUITES:
        require(registered.count(suite) == 1, f"M0b skeleton registration missing or duplicated: {suite}")
        if suite in {"frontend.inline_asm", "ir.asm_intrinsics",
                     "backend.inline_asm_shape", "backend.asm_execution",
                     "runtime.intrinsics", "conformance.s12_inline_asm",
                     "determinism.s12", "adversarial.inline_asm"}:
            require(f"set_tests_properties({suite} PROPERTIES WILL_FAIL TRUE" not in cmake,
                    f"implemented suite must not remain WILL_FAIL: {suite}")
        else:
            require(f"set_tests_properties({suite} PROPERTIES WILL_FAIL TRUE" in cmake,
                    f"{suite} must remain WILL_FAIL until implementation")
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
    for code, sample in positions.items():
        require(any(sub["diagnostic"] == code and sub["source"] == sample["source"]
                    for case in manifest["cases"] for sub in case["subcases"]),
                f"{code} diagnostic position sample is not mapped by the manifest")
    require(manifest == manifest_gen.build_manifest(), "manifest differs from generator")
    protocol = (json.loads(PROTOCOL.read_text(encoding="utf-8"))
                if protocol_value is None else protocol_value)
    require(protocol == {
        "schema": 2, "status": "frozen", "report_schema": 2,
        "baseline_source": "#program\n_ = writeln int32, 0\n",
        "profiles": list(PROFILES), "artifacts": ["asm", "elf", "flat"], "repeat": 2,
        "comparisons": ["sha256", "section_names", "section_sizes", "bss_size",
                        "undefined_symbols", "archive_members"],
        "tool_identity": ["clang", "ld.lld", "llvm-ar", "llvm-nm",
                          "qemu-system-aarch64", "qemu-system-arm", "qemu-system-riscv32"],
        "identity": ["commit", "worktree_dirty", "diff_sha256",
                     "untracked_files", "protocol_sha256", "tools"],
        "formal_b0": "M0b",
        "observation": ["stdout", "stderr", "exit_status", "diagnostic",
                        "artifact_sha256", "linemap"],
    }, "M0a protocol drift")
    corpus_summary = fixture_harness.validate_corpus(require_coverage=True)
    require(fixture_spec.PROBE_REQUIRED_COVERAGE <= fixture_spec.REQUIRED_COVERAGE,
            "probe coverage is outside the required set")
    return {"result": "PASS", "ce": 72, "re": 15, "source_opcodes": 52,
            "ir_opcodes": 53, "registry": 10, **manifest_summary,
            "fixture_corpus": corpus_summary}


def selftest() -> dict:
    summary = validate(require_frozen=True)
    fixture_negative_cases = fixture_harness.selftest()["negative_cases"]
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

    def case(payload: dict, case_id: str) -> dict:
        return next(item for item in payload["cases"] if item["id"] == case_id)

    bad_contract = copy.deepcopy(manifest)
    case(bad_contract, "TC-ASM-0013")["subcases"][0]["contract_ids"] = ["ASM-C-013"]
    add("fixture-contract", manifest_value=bad_contract)
    bad_selector = copy.deepcopy(manifest)
    case(bad_selector, "TC-ASM-0013")["subcases"][0]["selector"] = None
    add("asm-null-selector", manifest_value=bad_selector)
    bad_profiles = copy.deepcopy(manifest)
    case(bad_profiles, "TC-ASM-0013")["subcases"][0]["profiles"] = ["arm32-baremetal"]
    add("selector-profile", manifest_value=bad_profiles)
    bad_intrinsic_source = copy.deepcopy(manifest)
    intrinsic = case(bad_intrinsic_source, "TC-ASM-0024")["subcases"][0]
    intrinsic["source"] = "heap_intrinsic_reserved/main.tc"
    intrinsic["source_kind"] = "tc"
    add("intrinsic-source", manifest_value=bad_intrinsic_source)
    bad_vm_mode = copy.deepcopy(manifest)
    case(bad_vm_mode, "TC-ASM-0016")["subcases"][0]["execution_mode"] = "aot"
    add("vm-execution-mode", manifest_value=bad_vm_mode)
    bad_mismatch = copy.deepcopy(manifest)
    case(bad_mismatch, "TC-ASM-0017")["subcases"][0]["expect_target_mismatch"] = False
    add("target-mismatch-flag", manifest_value=bad_mismatch)
    bad_allowlist = copy.deepcopy(manifest)
    for sub in case(bad_allowlist, "TC-ASM-0027")["subcases"]:
        sub["asm_external_symbols"] = []
    add("positive-allowlist", manifest_value=bad_allowlist)
    bad_fixture_kind = copy.deepcopy(manifest)
    case(bad_fixture_kind, "TC-ASM-0024")["subcases"][0]["fixture_kind"] = "asm-source"
    add("fixture-kind", manifest_value=bad_fixture_kind)
    cmake = (ROOT / "tests/CMakeLists.txt").read_text(encoding="utf-8")
    add("duplicate-skeleton", cmake_text=cmake.replace(
        "add_test(NAME frontend.inline_asm",
        "add_test(NAME frontend.inline_asm\n    add_test(NAME frontend.inline_asm", 1))
    add("missing-skeleton", cmake_text=cmake.replace(
        "add_test(NAME frontend.inline_asm", "add_test(NAME frontend.inline_asm_broken", 1))
    add("unexpected-will-fail", cmake_text=cmake.replace(
        "set_tests_properties(runtime.intrinsics PROPERTIES TIMEOUT 600)",
        "set_tests_properties(runtime.intrinsics PROPERTIES WILL_FAIL TRUE TIMEOUT 600)", 1))
    for mutation in mutations:
        label = mutation.pop("label")
        try:
            validate(**mutation)
        except (GateError, ValueError, KeyError, IndexError, TypeError, AttributeError):
            continue
        raise GateError(f"selftest accepted mutation: {label}")
    return {**summary, "negative_cases": len(mutations),
            "fixture_negative_cases": fixture_negative_cases}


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
