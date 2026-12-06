#!/usr/bin/env python3
"""Validate the frozen 0.0.49 M0a backend-efficiency fixture manifest."""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "tests/fixtures/backend_efficiency/manifest.json"

PROFILES = (
    "aarch64-linux-user",
    "aarch64-baremetal",
    "arm32-baremetal",
    "riscv32-baremetal",
)
BUILD_MODES = ("release", "checked")
OPTIMIZATION_LEVELS = ("O0", "O2")
SOURCE_KINDS = ("tc", "c", "asm", "python", "evidence")

CASES = (
    ("TC-BE-0001", "struct_fields"),
    ("TC-BE-0002", "struct_unaligned"),
    ("TC-BE-0003", "copy_small"),
    ("TC-BE-0004", "memmove_fallback"),
    ("TC-BE-0005", "frame_omit"),
    ("TC-BE-0006", "frame_escape"),
    ("TC-BE-0007", "call_leaf"),
    ("TC-BE-0008", "call_nested"),
    ("TC-BE-0009", "call_recursion_d"),
    ("TC-BE-0010", "callee_saved"),
    ("TC-BE-0011", "float_normal_f32"),
    ("TC-BE-0012", "float_normal_f64"),
    ("TC-BE-0013", "float_special"),
    ("TC-BE-0014", "float_strict_trap"),
    ("TC-BE-0015", "checked_frame"),
    ("TC-BE-0016", "debug_frame"),
    ("TC-BE-0017", "opt_report"),
    ("TC-BE-0018", "perf_workloads"),
    ("TC-BE-0019", "param_write_protected"),
    ("TC-BE-0020", "checked_direct_access"),
    ("TC-BE-0021", "unaligned_checked_commit"),
    ("TC-BE-0022", "frame_shadow_omit"),
    ("TC-BE-0023", "call_indirect_null_at_depth"),
    ("TC-BE-0024", "fp_state_restore"),
    ("TC-BE-0025", "float_nan_cast"),
    ("TC-BE-0026", "perf_evidence_negative"),
)

CONTRACTS = {
    "BE-C-001", "BE-C-010", "BE-C-011", "BE-C-020", "BE-C-021",
    "BE-C-030", "BE-C-031", "BE-C-032", "BE-C-033", "BE-C-040",
    "BE-C-041", "BE-C-050", "BE-C-051", "BE-C-060", "BE-C-070",
}

TEST_IDS = {
    "backend.opt_facts", "backend.frame_analysis", "backend.asm_shape",
    "backend.execution", "backend.float_fuzz", "backend.frame_abi",
    "backend.perf", "backend.report", "adversarial.backend_efficiency",
    "adversarial.backend_efficiency_m2", "adversarial.backend_efficiency_m4",
    "conformance.s11_artifact", "determinism.s11", "toolchain.runtime_layout",
    "toolchain.backend_efficiency_m0a", "toolchain.backend_efficiency_fp_state",
}

CASE_FIELDS = {"id", "directory", "sidecar", "subcases"}
SUBCASE_FIELDS = {
    "id", "source", "source_kind", "profiles", "build_modes", "checked",
    "debug", "optimization_levels", "stdin", "stdout", "exit_code", "trap",
    "assertions", "expectation_source", "contract_ids", "test_ids",
    "exemptions", "iterations",
}


class ManifestError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ManifestError(message)


def exact_fields(value: object, fields: set[str], label: str) -> dict:
    require(isinstance(value, dict), f"{label} must be an object")
    require(set(value) == fields, f"{label} fields differ: {sorted(value)}")
    return value


def safe_relative(value: object, label: str) -> str:
    require(isinstance(value, str) and value, f"{label} must be a nonempty string")
    require("\\" not in value and not Path(value).is_absolute() and ".." not in Path(value).parts,
            f"{label} must be a normalized relative path")
    return value


def string_list(value: object, label: str, allowed: set[str] | None = None) -> list[str]:
    require(isinstance(value, list), f"{label} must be an array")
    require(all(isinstance(item, str) and item for item in value),
            f"{label} must contain nonempty strings")
    require(len(value) == len(set(value)), f"{label} contains duplicates")
    if allowed is not None:
        require(set(value) <= allowed, f"{label} has unknown values: {sorted(set(value) - allowed)}")
    return value


def load(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ManifestError(f"cannot read {path}: {exc}") from exc
    return exact_fields(payload, {"schema", "cases"}, "manifest")


def validate(path: Path, check_files: bool = True) -> dict:
    return validate_payload(load(path), path.parent, check_files=check_files)


def validate_payload(manifest: dict, root: Path, check_files: bool = False) -> dict:
    require(manifest["schema"] == 1, "manifest schema must be 1")
    require(isinstance(manifest["cases"], list), "cases must be an array")
    require(len(manifest["cases"]) == len(CASES), "manifest must contain all 26 cases")

    seen_cases: set[str] = set()
    seen_directories: set[str] = set()
    covered_contracts: set[str] = set()
    subcase_count = 0

    for case, expected in zip(manifest["cases"], CASES):
        case = exact_fields(case, CASE_FIELDS, f"case {expected[0]}")
        case_id, directory = expected
        require(case["id"] == case_id, f"case order/id mismatch at {case_id}")
        require(case["directory"] == directory, f"case directory mismatch at {case_id}")
        require(case_id not in seen_cases, f"duplicate case {case_id}")
        require(directory not in seen_directories, f"duplicate directory {directory}")
        seen_cases.add(case_id)
        seen_directories.add(directory)
        safe_relative(case["sidecar"], f"{case_id} sidecar")
        require(isinstance(case["subcases"], list) and case["subcases"],
                f"{case_id} must enumerate subcases")

        if check_files:
            require((root / directory).is_dir(), f"{case_id} directory is missing")
            require((root / directory / case["sidecar"]).is_file(),
                    f"{case_id} sidecar is missing")
            try:
                sidecar = json.loads((root / directory / case["sidecar"]).read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ManifestError(f"{case_id} sidecar is invalid: {exc}") from exc
            require(isinstance(sidecar, dict), f"{case_id} sidecar must be an object")
            require(sidecar.get("case_id") == case_id, f"{case_id} sidecar id mismatch")
            require(sidecar.get("directory") == directory, f"{case_id} sidecar directory mismatch")

        for index, subcase in enumerate(case["subcases"], 1):
            subcase = exact_fields(subcase, SUBCASE_FIELDS, f"{case_id} subcase {index}")
            sub_id = f"{case_id}.{index:02d}"
            require(subcase["id"] == sub_id, f"subcase id/order mismatch at {sub_id}")
            safe_relative(subcase["source"], f"{sub_id} source")
            require(subcase["source_kind"] in SOURCE_KINDS, f"{sub_id} invalid source_kind")
            string_list(subcase["profiles"], f"{sub_id} profiles", set(PROFILES))
            string_list(subcase["build_modes"], f"{sub_id} build_modes", set(BUILD_MODES))
            require(subcase["build_modes"], f"{sub_id} must select a build mode")
            for field in ("checked", "debug"):
                require(type(subcase[field]) is bool, f"{sub_id} {field} must be boolean")
            string_list(subcase["optimization_levels"], f"{sub_id} optimization_levels",
                        set(OPTIMIZATION_LEVELS))
            require(subcase["optimization_levels"], f"{sub_id} must select optimization levels")
            require(isinstance(subcase["stdin"], str), f"{sub_id} stdin must be a string")
            stdout = subcase["stdout"]
            require(isinstance(stdout, str) or isinstance(stdout, dict),
                    f"{sub_id} stdout must be a string or profile map")
            if isinstance(stdout, dict):
                require(set(stdout) == set(PROFILES),
                        f"{sub_id} stdout map must cover all four profiles")
                require(all(isinstance(value, str) for value in stdout.values()),
                        f"{sub_id} stdout map values must be strings")
            require(type(subcase["exit_code"]) is int and subcase["exit_code"] >= 0,
                    f"{sub_id} exit_code must be a nonnegative integer")
            require(subcase["trap"] is None or isinstance(subcase["trap"], str),
                    f"{sub_id} trap must be null or a string")
            string_list(subcase["assertions"], f"{sub_id} assertions")
            require(isinstance(subcase["expectation_source"], str) and
                    subcase["expectation_source"], f"{sub_id} expectation_source is required")
            contract_ids = string_list(subcase["contract_ids"], f"{sub_id} contract_ids", CONTRACTS)
            test_ids = string_list(subcase["test_ids"], f"{sub_id} test_ids", TEST_IDS)
            require(contract_ids or subcase["exemptions"],
                    f"{sub_id} needs contracts or an explicit exemption")
            require(test_ids or subcase["exemptions"],
                    f"{sub_id} needs tests or an explicit exemption")
            require(isinstance(subcase["exemptions"], list), f"{sub_id} exemptions must be an array")
            require(all(isinstance(item, str) and item for item in subcase["exemptions"]),
                    f"{sub_id} exemptions must contain nonempty strings")
            iterations = subcase["iterations"]
            require(iterations is None or (isinstance(iterations, dict) and iterations),
                    f"{sub_id} iterations must be null or a nonempty object")
            if iterations is not None:
                require(set(iterations) == set(PROFILES),
                        f"{sub_id} iterations must cover all four profiles")
                require(all(type(value) is int and value >= 1 for value in iterations.values()),
                        f"{sub_id} iterations must be positive integers")
            if check_files:
                require((root / directory / subcase["source"]).is_file(),
                        f"{sub_id} source is missing: {subcase['source']}")
            covered_contracts.update(contract_ids)
            subcase_count += 1

    missing = CONTRACTS - covered_contracts
    require(not missing, f"contracts without fixture mapping: {sorted(missing)}")
    return {"cases": len(CASES), "subcases": subcase_count,
            "contracts": len(covered_contracts)}


def expect_invalid(payload: dict, label: str) -> None:
    mutated = copy.deepcopy(payload)
    if label == "unknown-field":
        mutated["cases"][0]["extra"] = True
    elif label == "missing-case":
        mutated["cases"].pop()
    elif label == "duplicate-case":
        mutated["cases"][1]["id"] = mutated["cases"][0]["id"]
    elif label == "bad-profile":
        mutated["cases"][0]["subcases"][0]["profiles"] = ["w32"]
    elif label == "bad-stdout":
        mutated["cases"][0]["subcases"][0]["stdout"] = {"w32": "0\n"}
    elif label == "bad-contract":
        mutated["cases"][0]["subcases"][0]["contract_ids"] = ["BE-C-999"]
    elif label == "bad-subcase":
        mutated["cases"][0]["subcases"][0]["id"] = "TC-BE-0001.99"
    elif label == "bad-path":
        mutated["cases"][0]["subcases"][0]["source"] = "../outside.tc"
    elif label == "bad-iteration":
        mutated["cases"][17]["subcases"][0]["iterations"] = {
            profile: 0 for profile in PROFILES
        }
    else:
        raise AssertionError(label)
    try:
        validate_data(mutated, check_files=False)
    except ManifestError:
        return
    raise ManifestError(f"selftest accepted {label}")


def validate_data(payload: dict, check_files: bool = False) -> dict:
    return validate_payload(payload, DEFAULT_MANIFEST.parent, check_files=check_files)


def selftest() -> dict:
    payload = load(DEFAULT_MANIFEST)
    summary = validate(DEFAULT_MANIFEST)
    for label in ("unknown-field", "missing-case", "duplicate-case", "bad-profile",
                  "bad-stdout", "bad-contract", "bad-subcase", "bad-path", "bad-iteration"):
        expect_invalid(payload, label)
    return {**summary, "negative_cases": 9}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.check == args.selftest:
        parser.error("select exactly one of --check or --selftest")
    try:
        summary = selftest() if args.selftest else validate(args.manifest)
    except (ManifestError, OSError) as exc:
        print(f"backend-efficiency manifest: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
