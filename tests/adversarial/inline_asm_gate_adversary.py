#!/usr/bin/env python3
"""Negative checks for the 0.0.50 FD/M0a gate and lexical probe."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/tools"))

import inline_asm_gate as gate  # noqa: E402
import inline_asm_probe as probe  # noqa: E402


def expect_gate_failure(label: str, **kwargs: object) -> None:
    try:
        gate.validate(**kwargs)
    except (gate.GateError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return
    raise gate.GateError(f"adversary accepted {label}")


def main() -> int:
    gate_result = gate.selftest()
    lexical_samples = probe.lexical_selftest()
    protocol = json.loads(gate.PROTOCOL.read_text(encoding="utf-8"))
    manifest = gate.parse_manifest()
    positions = json.loads((gate.MANIFEST.parent / "diagnostic_positions.json").read_text(encoding="utf-8"))

    bad_protocol = copy.deepcopy(protocol)
    bad_protocol["repeat"] = 1
    expect_gate_failure("single baseline iteration", protocol_value=bad_protocol)

    bad_manifest = copy.deepcopy(manifest)
    bad_manifest["cases"][0]["subcases"][0]["asm_external_symbols"] = ["tc_rt_i_secret"]
    expect_gate_failure("reserved external symbol", manifest_value=bad_manifest)

    bad_positions = copy.deepcopy(positions)
    bad_positions["TC_CE_ASM_LABEL"]["column"] = 0
    expect_gate_failure("zero diagnostic column", positions_value=bad_positions)

    def case(payload: dict, case_id: str) -> dict:
        return next(item for item in payload["cases"] if item["id"] == case_id)

    wrong_contract = copy.deepcopy(manifest)
    case(wrong_contract, "TC-ASM-0013")["subcases"][0]["contract_ids"] = ["ASM-C-013"]
    expect_gate_failure("wrong fixture contract", manifest_value=wrong_contract)

    null_selector = copy.deepcopy(manifest)
    case(null_selector, "TC-ASM-0013")["subcases"][0]["selector"] = None
    expect_gate_failure("null asm selector", manifest_value=null_selector)

    wrong_profile = copy.deepcopy(manifest)
    case(wrong_profile, "TC-ASM-0013")["subcases"][0]["profiles"] = ["arm32-baremetal"]
    expect_gate_failure("selector profile mismatch", manifest_value=wrong_profile)

    no_positive_allowlist = copy.deepcopy(manifest)
    for sub in case(no_positive_allowlist, "TC-ASM-0027")["subcases"]:
        sub["asm_external_symbols"] = []
    expect_gate_failure("missing positive allowlist", manifest_value=no_positive_allowlist)

    intrinsic_as_tc = copy.deepcopy(manifest)
    intrinsic = case(intrinsic_as_tc, "TC-ASM-0024")["subcases"][0]
    intrinsic["source"] = "heap_intrinsic_reserved/main.tc"
    intrinsic["source_kind"] = "tc"
    expect_gate_failure("intrinsic fixture as TC source", manifest_value=intrinsic_as_tc)

    for line, expected in ((".5", "TC_CE_ASM_SYMBOL"), ("0.5", None),
                           ("%%%0", None), ("%01", "TC_CE_ASM_OPERAND"),
                           ("1 : .incbin", "TC_CE_SYNTAX"),
                           ("$foo: .incbin", "TC_CE_ASM_SYMBOL")):
        actual = probe.raw_lexical_sample(line)
        if actual != expected:
            raise probe.ProbeError(f"lexical adversary {line!r}: {actual} != {expected}")
    print(json.dumps({"result": "PASS",
                      "gate_negative_cases": gate_result["negative_cases"],
                      "fixture_negative_cases": gate_result["fixture_negative_cases"],
                      "lexical_samples": lexical_samples,
                      "adversarial_cases": 8}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
