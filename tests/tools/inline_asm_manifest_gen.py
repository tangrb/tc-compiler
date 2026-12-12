#!/usr/bin/env python3
"""Generate the frozen 0.0.50 inline-assembly fixture manifest draft."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs/plans/TC开发计划-0.0.50.md"
OUTPUT = ROOT / "tests/fixtures/inline_asm/manifest.json"
PROFILES = ["aarch64-linux-user", "aarch64-baremetal", "arm32-baremetal", "riscv32-baremetal"]


def case_number(value: str) -> int:
    return int(value.rsplit("-", 1)[1])


DIAGNOSTICS = {
    13: "TC_CE_UNSAFE_OPERATION", 14: "TC_CE_SAFE_VIOLATION", 15: "TC_CE_CONST_FORM",
    16: "TC_CE_ASM_VM", 17: "TC_CE_ASM_TARGET", 18: "TC_CE_ASM_OPERAND",
    19: "TC_CE_ASM_CLOBBER", 20: "TC_CE_ASM_LABEL", 21: "TC_CE_ASM_EFFECT",
    29: "TC_CE_MISSING_END", 33: "TC_CE_SYNTAX", 34: "TC_CE_ASM_OPERAND",
    36: "TC_CE_ASM_OPERAND", 37: "TC_CE_SYNTAX", 38: "TC_CE_ASM_SYMBOL",
    40: "TC_CE_ASM_LABEL", 42: "TC_CE_ASM_LABEL", 47: "TC_CE_ASM_OPERAND",
    50: "TC_CE_ASM_SYMBOL",
}


def profiles_for(number: int) -> list[str]:
    if number == 1:
        return ["aarch64-linux-user", "aarch64-baremetal"]
    if number == 2:
        return ["arm32-baremetal"]
    if number == 3:
        return ["riscv32-baremetal"]
    return list(PROFILES)


def mapping(number: int) -> tuple[list[str], list[str]]:
    contract_map = {1: ["ASM-C-001"], 10: ["ASM-C-010"], 11: ["ASM-C-011"],
                 12: ["ASM-C-012"], 13: ["ASM-C-013"], 14: ["ASM-C-014"],
                 15: ["ASM-C-015"], 20: ["ASM-C-020"], 21: ["ASM-C-021"],
                 30: ["ASM-C-030"], 31: ["ASM-C-031"], 32: ["ASM-C-032"],
                 33: ["ASM-C-033"], 34: ["ASM-C-034"], 35: ["ASM-C-035"],
                 36: ["ASM-C-036"], 37: ["ASM-C-037"], 40: ["ASM-C-040"],
                 41: ["ASM-C-041"], 42: ["ASM-C-042"], 50: ["ASM-C-050"],
                 60: ["ASM-C-060"], 70: ["ASM-C-070"]}
    frontend = {13, 14, 16, 17, 18, 19, 20, 21, 28, 29, 33, 34, 36, 37, 38, 40, 41, 42, 47, 50}
    ir = {12, 35, 43, 44, 45, 49}
    shape = {1, 2, 3, 4, 5, 6, 7, 8, 11, 19, 25, 33, 39, 43, 47, 48}
    execution = {1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 22, 23, 24, 25, 27, 28, 30, 31, 32, 39, 41, 46, 48}
    runtime = {22, 23, 24, 44, 45}
    determinism = {26}
    adversarial = set(range(1, 51))
    tests = []
    for enabled, name in ((frontend, "frontend.inline_asm"), (ir, "ir.asm_intrinsics"),
                          (shape, "backend.inline_asm_shape"), (execution, "backend.asm_execution"),
                          (runtime, "runtime.intrinsics"), (determinism, "determinism.s12"),
                          (adversarial, "adversarial.inline_asm")):
        if number in enabled:
            tests.append(name)
    if number <= 50:
        tests.append("conformance.s12_inline_asm")
    if not contract_map.get(number):
        contract_map[number] = ["ASM-C-001"]
    contracts = contract_map[number]
    if number in (12, 26):
        contracts.append("ASM-C-060")
    if number in (25, 26, 30, 33, 38, 40, 46, 50):
        contracts.append("ASM-C-070")
    return contracts, tests


def build_manifest() -> dict:
    appendix = PLAN.read_text(encoding="utf-8").split("## 附录 A", 1)[1]
    cases = []
    for line in appendix.splitlines():
        match = re.match(r"\| `(TC-ASM-\d{4})` \| `([^`]+)` \| (.+) \|$", line)
        if not match:
            continue
        case_id, directory, expectation = match.groups()
        number = case_number(case_id)
        contracts, tests = mapping(number)
        selector = "aarch64" if number == 1 else "arm32" if number == 2 else "riscv32" if number == 3 else None
        subcase = {
            "id": f"{case_id}.01", "source": f"{directory}main.tc", "profiles": profiles_for(number),
            "selector": selector, "build_modes": ["release", "checked"], "checked": False,
            "debug": number in (12, 26), "optimization_levels": ["O0", "O2"], "stdin": "",
            "stdout": "", "exit_code": 1 if number in DIAGNOSTICS else 0,
            "trap": None, "diagnostic": DIAGNOSTICS.get(number),
            "assertions": [expectation],
            "expectation_source": f"TC开发计划-0.0.50.md 附录 A {case_id}；TC语言及编译器标准-0.0.50.md",
            "contract_ids": contracts, "test_ids": tests, "asm_external_symbols": [],
        }
        if number == 24:
            subcase["exit_code"] = 71
        if number in (25, 30):
            subcase["exit_code"] = 70
        if number in (22, 23):
            subcase["stdin"] = "1\n"
            subcase["stdout"] = "1\n"
        cases.append({"id": case_id, "directory": directory, "expectation": expectation,
                      "subcases": [subcase]})
    if len(cases) != 50:
        raise SystemExit(f"expected 50 fixture cases, found {len(cases)}")
    return {"schema": 1, "status": "frozen-draft", "cases": cases}


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(build_manifest(), ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")


if __name__ == "__main__":
    main()
