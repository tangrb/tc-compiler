#!/usr/bin/env python3
"""Verify that the implementation-evidence constraint is present and wired in."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONSTRAINT = ROOT / ".stepcode/constraints/implementation-evidence.md"
CMAKE = ROOT / "tests/CMakeLists.txt"
REFERENCES = (
    ROOT / "AGENTS.md",
    ROOT / ".stepcode/README.md",
    ROOT / ".stepcode/skills/add-compiler-feature/SKILL.md",
    ROOT / ".stepcode/skills/review-tc-code/SKILL.md",
    ROOT / ".stepcode/skills/run-tests/SKILL.md",
    ROOT / ".stepcode/skills/tc-architecture/SKILL.md",
    ROOT / ".stepcode/prompts/closeout.md",
)
REQUIRED_MARKERS = (
    "文档定义义务，不构成实现证据",
    "E0",
    "E1",
    "E2",
    "E3",
    "E4",
    "禁止模式",
    "停止与升级条件",
    "审查清单",
    "报告模板",
)


class EvidenceConstraintError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceConstraintError(message)


def validate(constraint_text: str | None = None, reference_texts: dict[Path, str] | None = None) -> dict:
    text = CONSTRAINT.read_text(encoding="utf-8") if constraint_text is None else constraint_text
    for marker in REQUIRED_MARKERS:
        require(marker in text, f"constraint missing marker: {marker}")
    references = {path: path.read_text(encoding="utf-8") for path in REFERENCES}
    if reference_texts is not None:
        references.update(reference_texts)
    for path, content in references.items():
        require("implementation-evidence.md" in content,
                f"{path.relative_to(ROOT)} does not reference the constraint")
    agents = references[ROOT / "AGENTS.md"]
    require("实现证据优先硬约束" in agents, "AGENTS.md missing the hard rule")
    closeout = references[ROOT / ".stepcode/prompts/closeout.md"]
    require("实现证据优先约束" in closeout, "closeout prompt missing the constraint")
    cmake = CMAKE.read_text(encoding="utf-8")
    require("toolchain.implementation_evidence" in cmake and
            "implementation_evidence_check.py" in cmake,
            "CTest registration for the constraint is missing")
    return {"result": "PASS", "references": len(references), "markers": len(REQUIRED_MARKERS),
            "ctest_registered": True}


def selftest() -> dict:
    summary = validate()
    text = CONSTRAINT.read_text(encoding="utf-8")
    references = {path: path.read_text(encoding="utf-8") for path in REFERENCES}
    mutations = (
        ("missing-report-template", text.replace("报告模板", "报告格式", 1), references),
        ("missing-hard-rule", text, {**references, ROOT / "AGENTS.md": "no constraint here"}),
        ("missing-closeout", text, {**references, ROOT / ".stepcode/prompts/closeout.md": "no constraint here"}),
    )
    for label, candidate_text, candidate_references in mutations:
        try:
            validate(candidate_text, candidate_references)
        except EvidenceConstraintError:
            continue
        raise EvidenceConstraintError(f"selftest accepted {label}")
    return {**summary, "negative_cases": len(mutations)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = selftest() if args.selftest else validate()
    except (EvidenceConstraintError, OSError) as exc:
        print(f"implementation-evidence constraint: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
