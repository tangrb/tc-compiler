#!/usr/bin/env python3
"""Generate the 0.0.50 inline-assembly manifest from executable fixture files."""

from __future__ import annotations

import json
import re
from pathlib import Path

import inline_asm_fixture_spec as spec

ROOT = Path(__file__).resolve().parents[2]
PLAN = ROOT / "docs/plans/TC开发计划-0.0.50.md"
FIXTURES = ROOT / "tests/fixtures/inline_asm"
OUTPUT = FIXTURES / "manifest.json"


def plan_cases(plan_text: str) -> dict[str, tuple[str, str]]:
    appendix = plan_text.split("## 附录 A", 1)[1]
    result = {}
    for line in appendix.splitlines():
        match = re.match(r"\| `(TC-ASM-\d{4})` \| `([^`]+)` \| (.+) \|$", line)
        if match:
            case_id, directory, expectation = match.groups()
            result[case_id] = (directory, expectation)
    return result


def build_manifest() -> dict:
    plan_text = PLAN.read_text(encoding="utf-8")
    spec.validate_spec_against_plan(plan_text)
    expected = plan_cases(plan_text)
    cases = []
    for sidecar_path in sorted(FIXTURES.glob("*/case.json")):
        sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
        case_id = sidecar["case_id"]
        directory, expectation = expected[case_id]
        expectation = spec.current_case_expectation(case_id, expectation)
        if sidecar["directory"].rstrip("/") != directory.rstrip("/"):
            raise ValueError(f"{case_id}: sidecar directory differs from plan")
        if sidecar["expectation"] != expectation:
            raise ValueError(f"{case_id}: sidecar expectation differs from plan")
        subcases = []
        for sub in sidecar["subcases"]:
            source = f"{directory}{sub['source']}"
            if not (FIXTURES / source).is_file():
                raise ValueError(f"{sub['id']}: missing source {source}")
            subcases.append({**sub, "source": source})
        cases.append({"id": case_id, "directory": directory,
                      "expectation": expectation, "subcases": subcases})
    if {case["id"] for case in cases} != set(expected) or len(cases) != 50:
        raise ValueError("fixture sidecars do not cover the 50 planned cases")
    cases.sort(key=lambda case: case["id"])
    return {"schema": 2, "status": "frozen", "cases": cases}


def main() -> None:
    OUTPUT.write_text(json.dumps(build_manifest(), ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")


if __name__ == "__main__":
    main()
