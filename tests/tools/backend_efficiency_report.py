#!/usr/bin/env python3
"""Validate the frozen 0.0.49 optimization-report and FP capability drafts."""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DESIGN = ROOT / "docs/designs/TC后端执行效率设计-0.0.49.md"
FIXTURE_REPORT = ROOT / "tests/fixtures/backend_efficiency/opt_report/report.json"
PROFILES = {"aarch64-linux-user", "aarch64-baremetal", "arm32-baremetal", "riscv32-baremetal"}
TOP_FIELDS = [
    "schema", "toolchain_version", "language_version", "contract_version", "profile",
    "optimization_level", "checked", "debug", "functions",
]
FUNCTION_FIELDS = [
    "symbol", "source_name", "frame_registry", "frame_pointer", "leaf", "saved_mask",
    "outgoing_bytes", "native_float_ops", "software_arithmetic_ops", "trap_fallbacks",
    "helper_fallbacks", "reasons",
]
REASON_CODES = {
    1: "FIELD_MIN_WIDTH", 2: "FIELD_COMPACT", 3: "FIELD_UNALIGNED_NATIVE",
    4: "FIELD_UNALIGNED_BYTES", 5: "COPY_INLINE_1_16", 6: "FRAME_NO_ESCAPE",
    7: "FRAME_INLINE_REGISTRY", 8: "FRAME_HELPER_REGISTRY", 9: "FRAME_POINTER_KEPT",
    10: "LEAF_NO_LR_SAVE", 11: "SAVED_MASK_MINIMAL", 12: "STATIC_BASE_OMITTED",
    13: "OUTGOING_BUDGET", 14: "FP_HARDWARE_F32", 15: "FP_HARDWARE_F64",
    16: "FP_STRICT_TRAP_ORACLE", 17: "FP_MOD_HELPER", 101: "TC_BE_OPT_FRAME_UNSAFE",
    102: "TC_BE_OPT_FP_UNSUPPORTED", 103: "TC_BE_OPT_LOWERING_UNSUPPORTED",
    201: "TC_BE_OPT_FACT_MISMATCH", 202: "TC_BE_OPT_LAYOUT_MISMATCH",
    203: "TC_BE_OPT_REPORT_INVALID",
}
MATRIX = {
    "add/sub/mul/div": ("必须原生", "必须原生", "helper", "必须原生"),
    "比较": ("必须原生", "必须原生", "helper", "必须原生"),
    "abs/neg": ("符号位整数操作", "符号位整数操作", "符号位整数操作", "符号位整数操作"),
    "mod": ("既有 helper", "既有 helper", "既有 helper", "既有 helper"),
    "float↔float cast": ("原生 + NaN/溢出检查", "同型 F32 恒等；涉及 F64 均 helper", "helper", "原生 + NaN/溢出检查"),
    "float↔整数 cast": ("helper", "helper", "helper", "helper"),
    "未证明场景": ("helper", "helper", "helper", "helper"),
}


class ReportError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ReportError(message)


def uint64(value: object) -> bool:
    return type(value) is int and 0 <= value <= 0xFFFFFFFFFFFFFFFF


def saved_mask_bits(profile: str) -> set[int]:
    if profile.startswith("aarch64"):
        return set(range(19, 29))
    if profile == "arm32-baremetal":
        return set(range(4, 12))
    return {8, 9, *range(18, 28)}


def validate_report(report: object) -> None:
    require(isinstance(report, dict), "report must be an object")
    require(list(report) == TOP_FIELDS, "top-level fields or order differ")
    require(report["schema"] == "tc-opt-report-v1", "invalid schema")
    for field in ("toolchain_version", "language_version", "profile", "optimization_level"):
        require(isinstance(report[field], str) and report[field], f"{field} must be a nonempty string")
    require(uint64(report["contract_version"]), "contract_version must be uint64")
    require(report["contract_version"] in (1, 2, 3), "unsupported contract version")
    require(report["profile"] in PROFILES, "unknown profile")
    require(report["optimization_level"] in {"O0", "O2"}, "unknown optimization level")
    require(type(report["checked"]) is bool and type(report["debug"]) is bool,
            "checked/debug must be boolean")
    require(isinstance(report["functions"], list), "functions must be an array")
    symbols: set[str] = set()
    for function in report["functions"]:
        require(isinstance(function, dict), "function must be an object")
        require(list(function) == FUNCTION_FIELDS, "function fields or order differ")
        for field in ("symbol", "source_name", "frame_registry", "saved_mask"):
            require(isinstance(function[field], str) and function[field],
                    f"function {field} must be a nonempty string")
        require(re.fullmatch(r"tc_main|tc_function_[0-9]+", function["symbol"])
                is not None, "invalid function symbol")
        if function["symbol"] == "tc_main":
            require(function["source_name"] == "<program>",
                    "top-level source name must be <program>")
        require(function["symbol"] not in symbols, "duplicate function symbol")
        symbols.add(function["symbol"])
        require(function["frame_registry"] in {"omitted", "inline", "helper"},
                "invalid frame_registry")
        require(type(function["frame_pointer"]) is bool and type(function["leaf"]) is bool,
                "frame_pointer/leaf must be boolean")
        require(re.fullmatch(r"0x(?:0|[1-9a-f][0-9a-f]*)", function["saved_mask"]) is not None,
                "saved_mask must be canonical lowercase hexadecimal")
        mask = int(function["saved_mask"], 16)
        require(mask & ~sum(1 << bit for bit in saved_mask_bits(report["profile"])) == 0,
                "saved_mask contains bits not allowed by profile")
        for field in FUNCTION_FIELDS[6:11]:
            require(uint64(function[field]), f"{field} must be uint64")
        require(isinstance(function["reasons"], list) and
                all(isinstance(item, str) for item in function["reasons"]),
                "reasons must be a string array")
        ids = [next((number for number, name in REASON_CODES.items() if name == reason), None)
               for reason in function["reasons"]]
        require(all(number is not None for number in ids), "unknown reason code")
        require(ids == sorted(set(ids)), "reasons must be unique and sorted by numeric id")
        if report["profile"] == "arm32-baremetal":
            require("FP_HARDWARE_F64" not in function["reasons"],
                    "ARM32 F64 hardware reason is forbidden")


def table_rows(text: str, heading: str, stop: str) -> list[list[str]]:
    lines = text.splitlines()
    start = lines.index(heading)
    rows: list[list[str]] = []
    for line in lines[start + 1:]:
        if stop in line:
            break
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells and all(set(cell) <= {"-", ":", " "} for cell in cells):
            continue
        rows.append(cells)
    return rows


def check_design_tables() -> dict:
    text = DESIGN.read_text(encoding="utf-8")
    matrix_rows = table_rows(text, "### 8.1 操作范围", "上表是")
    require(matrix_rows and matrix_rows[0] ==
            ["操作", "AArch64 F32/F64", "ARM32 F32", "ARM32 F64", "RISC-V32 F32/F64"],
            "design FP matrix header drifted")
    parsed_matrix = {row[0].strip("`"): tuple(row[1:]) for row in matrix_rows[1:]}
    require(parsed_matrix == MATRIX, "design FP matrix differs from the frozen draft")

    reason_rows = table_rows(text, "### 9.3 reason code", "reason code 数值 ID 已冻结")
    parsed_reasons: dict[int, str] = {}
    for row in reason_rows:
        require(len(row) == 4, "invalid reason-code table row")
        if row[0] == "ID":
            continue
        parsed_reasons[int(row[0])] = row[2].strip("`")
    require(parsed_reasons == REASON_CODES, "design reason-code table differs from the frozen draft")
    return {"matrix_rows": len(MATRIX), "reason_codes": len(REASON_CODES)}


def expect_invalid(base: dict, label: str) -> None:
    report = copy.deepcopy(base)
    function = report["functions"][0]
    if label == "missing-field":
        report.pop("debug")
    elif label == "unknown-field":
        report["extra"] = True
    elif label == "wrong-type":
        report["contract_version"] = True
    elif label == "contract-version":
        report["contract_version"] = 4
    elif label == "invalid-symbol":
        function["symbol"] = "../../evil"
    elif label == "top-level-source":
        next(item for item in report["functions"]
             if item["symbol"] == "tc_main")["source_name"] = "not-program"
    elif label == "duplicate-symbol":
        report["functions"].append(copy.deepcopy(function))
    elif label == "wrong-order":
        items = list(report.items())
        items[5], items[6] = items[6], items[5]
        report.clear()
        report.update(items)
    elif label == "invalid-enum":
        function["frame_registry"] = "unknown"
    elif label == "saved-mask":
        function["saved_mask"] = "0x1"
    elif label == "reasons-order":
        function["reasons"] = ["FP_HARDWARE_F32", "FIELD_MIN_WIDTH"]
    elif label == "unknown-reason":
        function["reasons"] = ["NOT_A_REASON"]
    elif label == "negative-count":
        function["native_float_ops"] = -1
    elif label == "arm32-f64":
        report["profile"] = "arm32-baremetal"
        function["reasons"] = ["FP_HARDWARE_F64"]
    else:
        raise AssertionError(label)
    try:
        validate_report(report)
    except ReportError:
        return
    raise ReportError(f"selftest accepted {label}")


def selftest() -> dict:
    base = json.loads(FIXTURE_REPORT.read_text(encoding="utf-8"))
    validate_report(base)
    labels = ("missing-field", "unknown-field", "wrong-type", "contract-version",
              "invalid-symbol", "top-level-source", "duplicate-symbol",
              "wrong-order", "invalid-enum", "saved-mask", "reasons-order",
              "unknown-reason", "negative-count", "arm32-f64")
    for label in labels:
        expect_invalid(base, label)
    return {**check_design_tables(), "negative_cases": len(labels)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            result = selftest()
        else:
            validate_report(json.loads(FIXTURE_REPORT.read_text(encoding="utf-8")))
            result = check_design_tables()
    except (ReportError, OSError, ValueError, KeyError) as exc:
        print(f"backend-efficiency report: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
