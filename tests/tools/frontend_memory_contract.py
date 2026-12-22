#!/usr/bin/env python3
"""Validate the 0.0.52 frontend-memory PhaseSpec, fixtures and reports."""

from __future__ import annotations

import argparse
import copy
from datetime import datetime
import hashlib
import importlib.util
import itertools
import json
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
PHASE_SPEC = ROOT / "docs/plans/TC-PhaseSpec-0.0.52.json"
FIXTURE_MANIFEST = ROOT / "tests/fixtures/frontend_memory/manifest.json"
SCHEMAS = {
    "phase_spec": ROOT / "docs/gates/schemas/frontend-memory-phase-spec.schema.json",
    "fixture_manifest": ROOT / "docs/gates/schemas/frontend-memory-fixture-manifest.schema.json",
    "memory_report": ROOT / "docs/gates/schemas/frontend-memory-report.schema.json",
    "gate_evidence": ROOT / "docs/gates/schemas/g16-evidence.schema.json",
}
PROFILES = {
    "aarch64-linux-user", "aarch64-baremetal", "arm32-baremetal",
    "riscv32-baremetal",
}
FIXTURES = {
    "FM-00": 524288, "FM-14": 1048576, "FM-15": 4194304, "FM-SMALL": 38,
}
GATES = ("G16a", "G16b")
MILESTONES = ("M0", "M1", "M2", "M3", "M3-G16a", "M4", "M5")
STAGES = ("lex", "parse", "sem", "ct", "ir_build", "ir_frozen")
PHASES = ("B0", "B1", "B2", "B3", "Bfa", "Bfb")
STRUCT_SIZES = (
    "TcToken", "TcSpan", "TcParseValue", "TcParseType", "TcParseArg",
    "TcParseInstr", "TcParseConstInit", "TcParseStmt", "TcParseFunc",
    "TcType", "TcInstr", "TcDiagnostic",
)
REPORT_ORDER = [
    "schema", "report_kind", "phase", "fixture_id", "source", "build",
    "fixture_manifest_sha256", "driver_preflight", "stages", "vectors",
    "sem_di", "struct_sizes", "cli_arena_peak_bytes", "builder_copied_bytes",
]
OBSERVATIONAL_ORDER = ["process_peak_rss_bytes", "wall_time_ns", "user_time_ns",
                       "system_time_ns"]
BUILD_ORDER = [
    "commit", "build_type", "clang_version", "host_arch", "os", "profile",
    "checked", "optimization_level", "toolchain_manifest_sha256",
    "measurement_script_sha256", "binary_sha256", "source_tree_sha256",
    "worktree_dirty", "stats_build",
]
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


class ContractError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractError(message)


def _unique_object(pairs):
    value = {}
    for key, child in pairs:
        if key in value:
            raise ContractError(f"duplicate JSON key {key!r}")
        value[key] = child
    return value


def _reject_constant(value: str):
    raise ContractError(f"invalid JSON constant {value!r}")


def load_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"),
                           object_pairs_hook=_unique_object,
                           parse_constant=_reject_constant)
    except (OSError, ValueError) as exc:
        raise ContractError(f"cannot read {path}: {exc}") from exc
    require(isinstance(value, dict), f"{path} must contain an object")
    return value


def exact_fields(value: object, fields: set[str], label: str) -> dict:
    require(isinstance(value, dict), f"{label} must be an object")
    require(set(value) == fields, f"{label} fields differ: {sorted(value)}")
    return value


def uint64(value: object, label: str) -> int:
    require(type(value) is int and 0 <= value <= 0xFFFFFFFFFFFFFFFF,
            f"{label} must be uint64")
    return value


def sha256(value: object, label: str) -> str:
    require(isinstance(value, str) and SHA256_RE.fullmatch(value) is not None,
            f"{label} must be lowercase SHA-256")
    return value


def commit(value: object, label: str) -> str:
    require(isinstance(value, str) and COMMIT_RE.fullmatch(value) is not None,
            f"{label} must be a full lowercase commit SHA")
    return value


def validate_freeze_commit(value: str) -> None:
    try:
        exists = subprocess.run(
            ["git", "cat-file", "-e", f"{value}^{{commit}}"], cwd=ROOT,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            check=False).returncode == 0
        ancestor = subprocess.run(
            ["git", "merge-base", "--is-ancestor", value, "HEAD"], cwd=ROOT,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            check=False).returncode == 0
    except OSError as exc:
        raise ContractError(f"cannot validate freeze commit: {exc}") from exc
    require(exists, f"freeze commit does not exist: {value}")
    require(ancestor, f"freeze commit is not an ancestor of HEAD: {value}")


def safe_relative(value: object, label: str) -> str:
    require(isinstance(value, str) and value, f"{label} must be nonempty")
    require("\\" not in value and not Path(value).is_absolute() and
            ".." not in Path(value).parts, f"{label} must be normalized relative")
    return value


def evidence_file(root: Path, relative: str, label: str) -> Path:
    safe_relative(relative, label)
    try:
        resolved_root = root.resolve(strict=True)
        path = (root / relative).resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ContractError(f"cannot resolve {label}: {exc}") from exc
    require(resolved_root.is_dir(), f"{label} root is not a directory")
    try:
        path.relative_to(resolved_root)
    except ValueError as exc:
        raise ContractError(f"{label} escapes evidence root") from exc
    require(path.is_file(), f"{label} is not a regular file: {relative}")
    return path


def string_list(value: object, label: str, allowed: set[str] | None = None) -> list[str]:
    require(isinstance(value, list) and value, f"{label} must be a nonempty array")
    require(all(isinstance(item, str) and item for item in value),
            f"{label} must contain nonempty strings")
    require(len(value) == len(set(value)), f"{label} contains duplicates")
    if allowed is not None:
        require(set(value) <= allowed, f"{label} has unknown values")
    return value


def file_sha256(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise ContractError(f"cannot hash {path}: {exc}") from exc


def validate_phase_spec(payload: dict) -> dict:
    fields = {
        "schema", "version", "status", "freeze", "gates", "product_outcome",
        "minimal_vertical_slice", "scope", "non_goals", "capability_matrix",
        "inputs", "outputs", "evidence_schemas", "acceptance_commands",
        "milestones", "metrics", "fixtures", "acceptance_criteria", "oracles",
        "adversarial_mutations", "compatibility", "rollback", "conditional_items",
        "measurement",
    }
    exact_fields(payload, fields, "PhaseSpec")
    require(payload["schema"] == "tc-phase-spec-v1", "invalid PhaseSpec schema")
    require(payload["version"] == "0.0.52", "invalid PhaseSpec version")
    require(payload["status"] in {"draft", "frozen"}, "invalid PhaseSpec status")
    for key in ("product_outcome", "minimal_vertical_slice"):
        require(isinstance(payload[key], str) and payload[key], f"{key} is required")
    for key in ("scope", "non_goals", "inputs", "outputs", "adversarial_mutations"):
        string_list(payload[key], key)

    freeze = exact_fields(payload["freeze"],
                          {"frozen", "required_before_implementation", "commit", "note"},
                          "freeze")
    require(type(freeze["frozen"]) is bool, "freeze.frozen must be boolean")
    require(freeze["required_before_implementation"] is True,
            "freeze must be required before implementation")
    require(isinstance(freeze["note"], str) and freeze["note"], "freeze.note is required")
    if freeze["frozen"]:
        commit(freeze["commit"], "freeze.commit")
        validate_freeze_commit(freeze["commit"])
        require(payload["status"] == "frozen", "frozen PhaseSpec must have frozen status")
    else:
        require(freeze["commit"] is None, "draft PhaseSpec cannot bind a freeze commit")
        require(payload["status"] == "draft", "unfrozen PhaseSpec must remain draft")

    gates = payload["gates"]
    require(isinstance(gates, list) and [g.get("id") for g in gates] == list(GATES),
            "gate order must be G16a,G16b")
    for gate in gates:
        exact_fields(gate, {"id", "tag", "title", "depends_on", "product_outcome"},
                     f"gate {gate.get('id')}")
        require(gate["tag"] == f"gate-v0.0.52-{gate['id'].lower()}",
                f"wrong tag for {gate['id']}")
        string_list(gate["depends_on"], f"{gate['id']}.depends_on")
    require(gates[0]["depends_on"] == ["G15"], "G16a must depend on G15")
    require(gates[1]["depends_on"] == ["G16a"], "G16b must depend on G16a")

    matrix = exact_fields(payload["capability_matrix"], {
        "VM W32", "VM W64", "aarch64-linux-user", "aarch64-baremetal",
        "arm32-baremetal", "riscv32-baremetal", "host_mem_stats", "streaming_lexer",
    }, "capability_matrix")
    for key in PROFILES | {"VM W32", "VM W64"}:
        require(matrix[key] == "regression_required", f"{key} must regress")
    require(matrix["host_mem_stats"] == "private_probe_only",
            "host stats must remain private-probe-only")
    require(matrix["streaming_lexer"] == "conditional", "streaming lexer must be conditional")

    schemas = exact_fields(payload["evidence_schemas"],
                           {"phase_spec", "memory_report", "gate_evidence", "fixture_manifest"},
                           "evidence_schemas")
    for key, path in SCHEMAS.items():
        require(schemas[key] == str(path.relative_to(ROOT)), f"wrong {key} schema path")
        require(path.is_file(), f"missing {key} schema: {path}")
        load_json(path)

    commands = exact_fields(payload["acceptance_commands"],
                            {"contract", "full_regression", "adversarial", "closeout", "docs_cleanup"},
                            "acceptance_commands")
    require(all(isinstance(value, str) and value for value in commands.values()),
            "acceptance commands must be nonempty strings")

    milestones = payload["milestones"]
    require(isinstance(milestones, list) and
            [item.get("id") for item in milestones] == list(MILESTONES),
            "milestone order drifted")
    for item in milestones:
        require(isinstance(item, dict), "milestone must be an object")
        required = {"id", "title", "outputs"}
        require(required <= set(item) <= required | {
            "depends_on", "conditional", "conditional_dependency", "product_behavior_change",
        }, f"invalid milestone fields: {item.get('id')}")
        string_list(item["outputs"], f"{item['id']}.outputs")
        if "depends_on" in item:
            string_list(item["depends_on"], f"{item['id']}.depends_on")
    require(milestones[0]["product_behavior_change"] is False,
            "M0 cannot change product behavior")

    metrics = exact_fields(payload["metrics"], {
        "definitions", "time_policy", "candidate_thresholds", "threshold_metrics",
        "frozen_thresholds",
    }, "metrics")
    definitions = exact_fields(metrics["definitions"], {
        "arena_payload_bytes", "requested_bytes", "reserved_bytes", "live_bytes",
        "peak_bytes", "copied_bytes", "allocation_count", "process_peak_rss_bytes",
    }, "metric definitions")
    require(all(isinstance(value, str) and value for value in definitions.values()),
            "metric definitions must be nonempty strings")
    require("not yet destroyed" in definitions["live_bytes"] and
            "every arena block" in definitions["peak_bytes"],
            "M0 live/peak definitions drifted")
    time_policy = exact_fields(metrics["time_policy"], {
        "mode", "review_band", "failure_band", "sampling", "deterministic_field",
        "parameters",
    }, "time_policy")
    require(time_policy["mode"] == "dual_threshold" and
            time_policy["deterministic_field"] is False, "invalid time policy")
    parameters = exact_fields(time_policy["parameters"], {
        "review_pct", "fail_pct", "absolute_floor_ns", "iterations", "tail_statistic",
    }, "time parameters")
    require(type(parameters["review_pct"]) is int and
            type(parameters["fail_pct"]) is int and
            0 <= parameters["review_pct"] <= parameters["fail_pct"] <= 100,
            "invalid time review/failure bands")
    uint64(parameters["absolute_floor_ns"], "time absolute floor")
    require(type(parameters["iterations"]) is int and parameters["iterations"] >= 1 and
            parameters["tail_statistic"] == "median", "invalid time sampling")

    candidates = exact_fields(metrics["candidate_thresholds"], {"G16a", "G16b"},
                              "candidate_thresholds")
    g16a_keys = {
        "parse_arena_peak_bytes_after_M1", "sem_arena_peak_bytes_after_M2",
        "cli_arena_peak_bytes_after_M1", "cli_arena_peak_bytes_after_M2",
        "cli_arena_peak_bytes_after_M3", "builder_copied_bytes_reduction_percent",
        "small_program_memory_regression_allowed", "lex_nallocations_max",
        "parse_nallocations_max", "sem_nallocations_max", "ct_nallocations_max",
        "ir_build_nallocations_max", "ir_frozen_nallocations_max",
        "frontend_nallocations_max", "driver_preflight_nallocations_max",
        "sizeof_TcParseArg_bytes_max", "sizeof_TcParseConstInit_bytes_max",
        "sizeof_TcParseStmt_bytes_max",
    }
    g16b_keys = {
        "one_mib_cli_arena_peak_bytes_final", "four_mib_budget_bytes",
        "one_mib_frontend_nallocations_max", "four_mib_frontend_nallocations_max",
        "one_mib_driver_preflight_nallocations_max",
        "four_mib_driver_preflight_nallocations_max",
    }
    exact_fields(candidates["G16a"], g16a_keys, "G16a candidate thresholds")
    exact_fields(candidates["G16b"], g16b_keys, "G16b candidate thresholds")
    for key, value in candidates["G16a"].items():
        if key == "small_program_memory_regression_allowed":
            require(value is False, "small-program regression cannot be allowed")
        elif key == "builder_copied_bytes_reduction_percent":
            require(type(value) is int and 0 <= value <= 100, "invalid copied reduction")
        else:
            uint64(value, key)
    for key, value in candidates["G16b"].items():
        if key == "four_mib_budget_bytes" and value is None:
            continue
        uint64(value, key)

    threshold_metrics = metrics["threshold_metrics"]
    require(isinstance(threshold_metrics, dict) and
            set(threshold_metrics) == g16a_keys | g16b_keys,
            "threshold metric map must cover every candidate threshold")
    for key, item in threshold_metrics.items():
        exact_fields(item, {"metric", "fixture", "profile", "phase", "comparison"},
                     f"threshold metric {key}")
        require(item["fixture"] is None or item["fixture"] in FIXTURES,
                f"unknown fixture for {key}")
        require(item["profile"] is None or item["profile"] in PROFILES,
                f"unknown profile for {key}")
        require(item["phase"] in PHASES, f"unknown phase for {key}")
        require(item["comparison"] in {"<=", ">=", "=="}, f"invalid comparison for {key}")
        require(isinstance(item["metric"], str) and item["metric"], f"invalid metric for {key}")
        if item["metric"].startswith("sizeof."):
            require(item["fixture"] is None and item["profile"] is None,
                    f"host struct-size metric must not bind fixture/profile: {key}")

    frozen = exact_fields(metrics["frozen_thresholds"], {"G16a", "G16b"},
                          "frozen_thresholds")
    if payload["status"] == "frozen":
        require(all(isinstance(frozen[gate], dict) and frozen[gate] for gate in GATES),
                "frozen PhaseSpec needs both threshold objects")
        require(all(frozen[gate] == candidates[gate] for gate in GATES),
                "frozen thresholds differ from candidate thresholds")
        require(candidates["G16b"]["four_mib_budget_bytes"] is not None,
                "frozen PhaseSpec needs a four MiB budget")
    else:
        require(frozen == {"G16a": None, "G16b": None},
                "draft frozen_thresholds must remain null")

    fixtures = payload["fixtures"]
    require(isinstance(fixtures, list) and
            [item.get("id") for item in fixtures] == list(FIXTURES),
            "fixture order must be FM-00,FM-14,FM-15,FM-SMALL")
    for item in fixtures:
        exact_fields(item, {"id", "role", "source_bytes", "sha256", "materialized", "generator"},
                     f"fixture {item.get('id')}")
        require(item["source_bytes"] == FIXTURES[item["id"]], "fixture size drifted")
        require(item["generator"] == "tests/tools/frontend_memory_fixtures.py",
                "fixture generator path drifted")
        require((ROOT / item["generator"]).is_file(), "fixture generator is missing")
        if item["materialized"]:
            sha256(item["sha256"], f"{item['id']}.sha256")
        else:
            require(item["sha256"] is None or SHA256_RE.fullmatch(item["sha256"]),
                    f"{item['id']} has invalid sha256")
    if payload["status"] == "frozen":
        require(all(item["materialized"] for item in fixtures),
                "frozen fixtures must be materialized")

    criteria = payload["acceptance_criteria"]
    expected_ids = [f"G16a-AC{index:02d}" for index in range(1, 7)] + \
                   [f"G16b-AC{index:02d}" for index in range(1, 5)]
    require(isinstance(criteria, list) and [item.get("id") for item in criteria] == expected_ids,
            "acceptance criterion order drifted")
    for item in criteria:
        exact_fields(item, {"id", "gate", "contract", "tests"}, f"criterion {item['id']}")
        require(item["id"].startswith(item["gate"] + "-"), "criterion gate mismatch")
        string_list(item["tests"], f"{item['id']}.tests")

    oracles = payload["oracles"]
    require(isinstance(oracles, list) and len(oracles) == 4, "four oracles are required")
    for item in oracles:
        exact_fields(item, {"id", "kind", "proves"}, f"oracle {item.get('id')}")

    compatibility = exact_fields(payload["compatibility"], {
        "language_version", "contract_version", "public_abi_changed",
        "frozen_ir_shape_changed", "diagnostic_set_changed",
        "observable_regression_allowed",
    }, "compatibility")
    require(compatibility == {
        "language_version": "0.0.50", "contract_version": "2",
        "public_abi_changed": False, "frozen_ir_shape_changed": False,
        "diagnostic_set_changed": False, "observable_regression_allowed": False,
    }, "compatibility contract drifted")

    rollback = exact_fields(payload["rollback"], {
        "unit", "g16a", "g16b", "release_train", "release_tag",
    }, "rollback")
    require(rollback["release_train"] == "R1" and rollback["release_tag"] == "v0.0.52",
            "rollback release identity drifted")
    require("failure" in rollback["g16a"] and "success" in rollback["g16a"],
            "G16a rollback must distinguish failure and success")
    require("failure" in rollback["g16b"] and "success" in rollback["g16b"],
            "G16b rollback must distinguish failure and success")

    conditional = payload["conditional_items"]
    require(isinstance(conditional, list) and len(conditional) == 1,
            "one conditional item is required")
    exact_fields(conditional[0], {
        "id", "trigger", "not_started_record", "counts_as_delivered_capability",
    }, "conditional item")
    require(conditional[0]["id"] == "M4" and
            conditional[0]["counts_as_delivered_capability"] is False,
            "invalid conditional item")

    measurement = exact_fields(payload["measurement"], {
        "stats_build", "report_kinds", "rss_policy", "b0_identity", "host_matrix",
        "baseline_reports", "preflight_matrix", "ci_memory_limit_bytes",
    }, "measurement")
    exact_fields(measurement["stats_build"], {"define", "default_product"}, "stats_build")
    require(measurement["stats_build"] == {
        "define": "TC_FRONTEND_MEMORY_STATS=1", "default_product": False,
    }, "stats build contract drifted")
    require(measurement["report_kinds"] == ["deterministic_core", "observational_full"],
            "report kinds drifted")
    require(measurement["rss_policy"] == "observational_only", "RSS policy drifted")
    uint64(measurement["ci_memory_limit_bytes"], "CI memory limit")
    require(measurement["ci_memory_limit_bytes"] > 0,
            "CI memory limit must be positive")
    require(set(measurement["b0_identity"]) == {
        "commit", "toolchain_manifest_sha256", "measurement_script_sha256",
        "fixture_manifest_sha256", "binary_sha256", "source_tree_sha256",
        "worktree_dirty",
    }, "B0 identity fields drifted")
    host = exact_fields(measurement["host_matrix"], {
        "host_arch", "os", "bitness", "host_32_status",
    }, "host_matrix")
    require(host["bitness"] in {32, 64} and
            host["host_32_status"] in {"verified", "not_verified"},
            "invalid host matrix")
    baseline_reports = exact_fields(measurement["baseline_reports"], set(FIXTURES),
                                    "baseline_reports")
    manifest = load_json(FIXTURE_MANIFEST)
    for fixture_id, pair in baseline_reports.items():
        exact_fields(pair, {"deterministic", "observational"}, f"{fixture_id} baseline pair")
        for kind in ("deterministic", "observational"):
            item = exact_fields(pair[kind], {"path", "sha256"}, f"{fixture_id} {kind} baseline")
            safe_relative(item["path"], f"{fixture_id} {kind} path")
            sha256(item["sha256"], f"{fixture_id} {kind} sha256")
            path = ROOT / item["path"]
            require(path.is_file(), f"baseline report missing: {path}")
            require(file_sha256(path) == item["sha256"], f"baseline report hash drifted: {path}")
            report = load_json(path)
            validate_report(report)
            validate_report_manifest_identity(report, manifest)
            expected_profiles = {
                item["profile"] for item in threshold_metrics.values()
                if item["fixture"] == fixture_id and item["profile"] is not None
            }
            require(report["build"]["profile"] in expected_profiles,
                    f"baseline profile does not match PhaseSpec: {path}")
            require(report["phase"] == "B0" and report["fixture_id"] == fixture_id,
                    f"baseline report identity mismatch: {path}")
            expected_kind = "deterministic_core" if kind == "deterministic" else \
                            "observational_full"
            require(report["report_kind"] == expected_kind,
                    f"baseline report kind mismatch: {path}")
    matrix = exact_fields(measurement["preflight_matrix"], {"path", "sha256"},
                          "preflight_matrix")
    safe_relative(matrix["path"], "preflight matrix path")
    sha256(matrix["sha256"], "preflight matrix sha256")
    matrix_path = ROOT / matrix["path"]
    require(matrix_path.is_file(), "preflight matrix is missing")
    require(file_sha256(matrix_path) == matrix["sha256"], "preflight matrix hash drifted")
    matrix_report = load_json(matrix_path)
    validate_preflight_matrix(matrix_report, manifest)
    return {"gates": 2, "fixtures": 3, "criteria": len(criteria), "status": payload["status"]}


def validate_manifest(payload: dict, fixture_dir: Path | None = None) -> dict:
    exact_fields(payload, {"schema", "generator", "fixtures"}, "fixture manifest")
    require(payload["schema"] == "tc-frontend-memory-fixtures-v1", "invalid manifest schema")
    generator = exact_fields(payload["generator"], {"path", "sha256"}, "manifest generator")
    require(generator["path"] == "tests/tools/frontend_memory_fixtures.py", "generator path drifted")
    sha256(generator["sha256"], "generator sha256")
    require(file_sha256(ROOT / generator["path"]) == generator["sha256"],
            "generator hash drifted")
    fixtures = payload["fixtures"]
    require(isinstance(fixtures, list) and
            [item.get("id") for item in fixtures] == list(FIXTURES),
            "manifest fixture order drifted")
    for item in fixtures:
        exact_fields(item, {"id", "path", "source_bytes", "sha256", "topology"},
                     f"manifest fixture {item.get('id')}")
        require(item["source_bytes"] == FIXTURES[item["id"]], "manifest fixture size drifted")
        require(re.fullmatch(r"fm-(?:[0-9]{2}|small)\.tc", item["path"]) is not None,
                "invalid fixture path")
        sha256(item["sha256"], f"{item['id']} sha256")
        topology = exact_fields(item["topology"],
                                {"top_level_vars", "functions", "structs", "imports"},
                                f"{item['id']} topology")
        for key, value in topology.items():
            uint64(value, f"{item['id']}.{key}")
        if fixture_dir is not None:
            path = fixture_dir / item["path"]
            require(path.is_file(), f"materialized fixture missing: {path}")
            data = path.read_bytes()
            require(len(data) == item["source_bytes"], f"fixture size mismatch: {path}")
            require(hashlib.sha256(data).hexdigest() == item["sha256"],
                    f"fixture hash mismatch: {path}")
    return {"fixtures": len(fixtures)}


def validate_preflight_matrix(report: dict, manifest: dict) -> None:
    exact_fields(report, {
        "schema", "fixture_id", "source_bytes", "source_sha256",
        "toolchain_manifest_sha256", "binary_sha256", "cases",
    }, "preflight matrix")
    require(report["schema"] == "tc-frontend-memory-preflight-v1",
            "invalid preflight matrix schema")
    fixture = next((item for item in manifest["fixtures"]
                    if item["id"] == report["fixture_id"]), None)
    require(fixture is not None, "preflight matrix fixture is absent from manifest")
    require(report["source_bytes"] == fixture["source_bytes"],
            "preflight matrix source size differs from manifest")
    require(report["source_sha256"] == fixture["sha256"],
            "preflight matrix source hash differs from manifest")
    sha256(report["toolchain_manifest_sha256"], "preflight toolchain hash")
    sha256(report["binary_sha256"], "preflight binary hash")
    cases = report["cases"]
    require(isinstance(cases, list) and len(cases) == 125,
            "preflight matrix must contain 125 cases")
    modes = ("file", "pipe", "devnull", "closed", "tty")
    expected_modes = set(itertools.product(modes, repeat=3))
    actual_modes = set()
    ids = set()
    for item in cases:
        exact_fields(item, {
            "id", "stdin", "stdout", "stderr", "expected_exit_code", "exit_code",
            "driver_preflight", "cli_arena_peak_bytes",
        }, "preflight case")
        require(isinstance(item["id"], str) and item["id"] and item["id"] not in ids,
                "duplicate or invalid preflight case id")
        ids.add(item["id"])
        mode_tuple = (item["stdin"], item["stdout"], item["stderr"])
        require(mode_tuple in expected_modes, "invalid preflight stdio mode")
        require(mode_tuple not in actual_modes, "duplicate preflight stdio combination")
        actual_modes.add(mode_tuple)
        expected_exit = 2 if (
            (item["stdin"] == "devnull" and item["stderr"] == "devnull") or
            (item["stdout"] == "devnull" and
             (item["stdin"] == "devnull" or item["stderr"] == "devnull"))
        ) else 0
        require(item["expected_exit_code"] == expected_exit,
                "preflight expected exit code is inconsistent")
        require(item["exit_code"] == expected_exit,
                "preflight case exit mismatch")
        stats = exact_fields(item["driver_preflight"], {
            "requested", "peak", "lines_scanned", "nallocations",
        }, "preflight case stats")
        for key, value in stats.items():
            uint64(value, f"preflight {key}")
        require(stats["lines_scanned"] == 0 or stats["nallocations"] != 0,
                "nonempty preflight must allocate")
        uint64(item["cli_arena_peak_bytes"], "preflight CLI arena peak")
        require(item["cli_arena_peak_bytes"] >= stats["peak"],
                "preflight CLI peak is below component peak")
    require(actual_modes == expected_modes, "preflight matrix mode coverage is incomplete")


def validate_report(payload: dict) -> dict:
    required = {
        "schema", "report_kind", "source", "build", "fixture_manifest_sha256",
        "driver_preflight", "stages", "vectors", "sem_di", "struct_sizes",
        "cli_arena_peak_bytes", "builder_copied_bytes", "phase", "fixture_id",
    }
    require(isinstance(payload, dict) and required <= set(payload), "report fields missing")
    allowed = required | {
        "process_peak_rss_bytes", "wall_time_ns", "user_time_ns", "system_time_ns",
    }
    require(set(payload) <= allowed, "report has unknown fields")
    expected_order = REPORT_ORDER + (OBSERVATIONAL_ORDER
                                     if payload["report_kind"] == "observational_full" else [])
    require(list(payload) == expected_order, "report field order drifted")
    require(payload["schema"] == "tc-frontend-memory-v1", "invalid report schema")
    require(payload["report_kind"] in {"deterministic_core", "observational_full"},
            "invalid report kind")
    require(payload["phase"] in PHASES,
            "invalid report phase")
    require(payload["fixture_id"] in FIXTURES, "invalid report fixture")
    if payload["report_kind"] == "deterministic_core":
        require(not ({"process_peak_rss_bytes", "wall_time_ns", "user_time_ns",
                      "system_time_ns"} & set(payload)),
                "core report contains observational fields")
    else:
        for key in ("process_peak_rss_bytes", "wall_time_ns", "user_time_ns",
                    "system_time_ns"):
            uint64(payload.get(key), key)

    source = exact_fields(payload["source"], {"display_path", "bytes", "sha256"}, "source")
    require(list(source) == ["display_path", "bytes", "sha256"], "source field order drifted")
    safe_relative(source["display_path"], "source.display_path")
    uint64(source["bytes"], "source.bytes")
    sha256(source["sha256"], "source.sha256")
    sha256(payload["fixture_manifest_sha256"], "fixture_manifest_sha256")
    uint64(payload["cli_arena_peak_bytes"], "cli_arena_peak_bytes")
    uint64(payload["builder_copied_bytes"], "builder_copied_bytes")

    build = exact_fields(payload["build"], {
        "commit", "build_type", "clang_version", "host_arch", "os", "profile",
        "checked", "optimization_level", "toolchain_manifest_sha256",
        "measurement_script_sha256", "binary_sha256", "source_tree_sha256",
        "worktree_dirty", "stats_build",
    }, "build")
    require(list(build) == BUILD_ORDER, "build field order drifted")
    commit(build["commit"], "build.commit")
    require(build["build_type"] in {"Debug", "Release", "RelWithDebInfo", "MinSizeRel"},
            "invalid build type")
    require(build["profile"] in PROFILES, "invalid profile")
    require(type(build["checked"]) is bool and build["stats_build"] is True and
            type(build["worktree_dirty"]) is bool,
            "invalid checked/stats build flags")
    require(re.fullmatch(r"O[0-3sgz]", build["optimization_level"]) is not None,
            "invalid optimization level")
    for key in ("clang_version", "host_arch", "os"):
        require(isinstance(build[key], str) and build[key], f"build.{key} is required")
    for key in ("toolchain_manifest_sha256", "measurement_script_sha256",
                "binary_sha256", "source_tree_sha256"):
        sha256(build[key], f"build.{key}")

    preflight = exact_fields(payload["driver_preflight"],
                             {"requested", "peak", "lines_scanned", "nallocations"},
                             "driver_preflight")
    require(list(preflight) == ["requested", "peak", "lines_scanned", "nallocations"],
            "preflight field order drifted")
    for key, value in preflight.items():
        uint64(value, f"driver_preflight.{key}")
    require(preflight["lines_scanned"] == 0 or preflight["nallocations"] != 0,
            "nonempty preflight must allocate")

    stages = exact_fields(payload["stages"], set(STAGES), "stages")
    require(list(stages) == list(STAGES), "stage field order drifted")
    for name, stage in stages.items():
        exact_fields(stage, {"requested", "reserved", "live", "peak", "copied", "nallocations"},
                     f"stage {name}")
        require(list(stage) == ["requested", "reserved", "live", "peak", "copied",
                                "nallocations"], f"{name} field order drifted")
        for key, value in stage.items():
            uint64(value, f"{name}.{key}")
        require(stage["peak"] >= stage["live"], f"{name} peak below live")
        require(stage["reserved"] >= stage["live"], f"{name} reserved below live")
    require(payload["cli_arena_peak_bytes"] >= max(
        preflight["peak"], *(stage["peak"] for stage in stages.values())),
        "CLI arena peak is below a component peak")
    require(payload["builder_copied_bytes"] ==
            stages["lex"]["copied"] + stages["parse"]["copied"],
            "builder copied bytes are inconsistent")

    vectors = exact_fields(payload["vectors"],
                           {"tokens", "parse_body", "parse_args", "parse_other"}, "vectors")
    require(list(vectors) == ["tokens", "parse_body", "parse_other", "parse_args"],
            "vector field order drifted")
    for name in ("tokens", "parse_body", "parse_other"):
        exact_fields(vectors[name], {"count", "chunks", "growths", "copied_bytes"},
                     f"vector {name}")
        for key, value in vectors[name].items():
            uint64(value, f"{name}.{key}")
        expected_chunks = 0 if vectors[name]["count"] == 0 else vectors[name]["growths"] + 1
        require(vectors[name]["chunks"] == expected_chunks,
                f"{name} chunk count is inconsistent")
    exact_fields(vectors["parse_args"], {"count", "inline_hits", "spills", "copied_bytes"},
                 "vector parse_args")
    for key, value in vectors["parse_args"].items():
        uint64(value, f"parse_args.{key}")
    require(vectors["parse_args"]["count"] ==
            vectors["parse_args"]["inline_hits"] + vectors["parse_args"]["spills"],
            "parse args inline/spill counts are inconsistent")

    di = exact_fields(payload["sem_di"], {
        "candidate_locals", "blocks", "pool_bytes", "linear_fast_path",
    }, "sem_di")
    require(list(di) == ["candidate_locals", "blocks", "pool_bytes", "linear_fast_path"],
            "sem_di field order drifted")
    for key in ("candidate_locals", "blocks", "pool_bytes"):
        uint64(di[key], f"sem_di.{key}")
    require(type(di["linear_fast_path"]) is bool, "linear_fast_path must be boolean")
    sizes = exact_fields(payload["struct_sizes"], set(STRUCT_SIZES), "struct_sizes")
    require(list(sizes) == list(STRUCT_SIZES), "struct_sizes field order drifted")
    for key, value in sizes.items():
        uint64(value, f"struct_sizes.{key}")
    return {"stages": len(stages), "report_kind": payload["report_kind"]}


def validate_report_manifest_identity(report: dict, manifest: dict,
                                      manifest_path: Path = FIXTURE_MANIFEST) -> None:
    fixture = next((item for item in manifest["fixtures"]
                    if item["id"] == report["fixture_id"]), None)
    require(fixture is not None, "report fixture is absent from manifest")
    require(report["source"]["bytes"] == fixture["source_bytes"],
            "report source size differs from manifest")
    require(report["source"]["sha256"] == fixture["sha256"],
            "report source hash differs from manifest")
    require(report["fixture_manifest_sha256"] == file_sha256(manifest_path),
            "report fixture manifest hash drifted")
    require(report["build"]["measurement_script_sha256"] ==
            file_sha256(ROOT / "tests/tools/frontend_memory_baseline.py"),
            "report measurement script hash drifted")


def validate_report_profile(report: dict, phase: dict) -> None:
    expected = {
        item["profile"] for item in phase["metrics"]["threshold_metrics"].values()
        if item["fixture"] == report["fixture_id"] and item["profile"] is not None
    }
    require(report["build"]["profile"] in expected,
            "report profile does not match PhaseSpec")


def report_metric(report: dict, metric: str, baseline_report: dict | None) -> float:
    if metric in {"parse.peak", "sem.peak"}:
        return float(report["stages"][metric.split(".")[0]]["peak"])
    if metric == "cli.arena_peak":
        return float(report["cli_arena_peak_bytes"])
    if metric == "frontend.nallocations":
        return float(sum(stage["nallocations"] for stage in report["stages"].values()))
    if metric == "driver_preflight.nallocations":
        return float(report["driver_preflight"]["nallocations"])
    if metric.endswith(".nallocations"):
        return float(report["stages"][metric.split(".")[0]]["nallocations"])
    if metric.startswith("sizeof."):
        return float(report["struct_sizes"][metric.split(".", 1)[1]])
    if metric == "builder.copied_reduction_percent":
        require(baseline_report is not None, "copied-byte reduction needs a B0 report")
        baseline = baseline_report["builder_copied_bytes"]
        require(baseline > 0, "B0 copied-byte baseline must be positive")
        return (baseline - report["builder_copied_bytes"]) * 100.0 / baseline
    if metric == "small_program.memory_regression_allowed":
        require(baseline_report is not None, "small-program regression needs a B0 report")
        return float(report["cli_arena_peak_bytes"] >
                     baseline_report["cli_arena_peak_bytes"])
    raise ContractError(f"unsupported report metric: {metric}")


def validate_report_thresholds(report: dict, phase: dict,
                               baseline_report: dict | None = None,
                               baseline_observational: dict | None = None) -> dict:
    validate_report(report)
    validate_report_profile(report, phase)
    if baseline_report is not None:
        require(baseline_report["fixture_id"] == report["fixture_id"],
                "threshold baseline fixture drifted")
        require(baseline_report["build"]["profile"] == report["build"]["profile"],
                "threshold baseline profile drifted")
        require(baseline_report["fixture_manifest_sha256"] ==
                report["fixture_manifest_sha256"],
                "threshold baseline fixture manifest drifted")
        require(baseline_report["build"]["measurement_script_sha256"] ==
                report["build"]["measurement_script_sha256"],
                "threshold baseline measurement script drifted")
        require(baseline_report["build"]["toolchain_manifest_sha256"] ==
                report["build"]["toolchain_manifest_sha256"],
                "threshold baseline toolchain drifted")
    limit = phase["measurement"]["ci_memory_limit_bytes"]
    require(report["cli_arena_peak_bytes"] <= limit,
            "CLI arena peak exceeds the frozen CI memory limit")
    gate = "G16b" if report["fixture_id"] in {"FM-14", "FM-15"} else "G16a"
    final_phase = "Bfa" if gate == "G16a" else "Bfb"
    evaluated = 0
    warnings: list[str] = []
    for key, item in phase["metrics"]["threshold_metrics"].items():
        if key not in phase["metrics"]["frozen_thresholds"][gate]:
            continue
        if item["fixture"] not in (None, report["fixture_id"]):
            continue
        due = item["phase"] == report["phase"] or report["phase"] == final_phase
        if not due:
            continue
        require(item["fixture"] is None or item["fixture"] == report["fixture_id"],
                f"threshold fixture mismatch: {key}")
        require(item["profile"] is None or item["profile"] == report["build"]["profile"],
                f"threshold profile mismatch: {key}")
        threshold = phase["metrics"]["frozen_thresholds"][gate][key]
        actual = report_metric(report, item["metric"], baseline_report)
        comparison = item["comparison"]
        passed = {
            "<=": actual <= threshold,
            ">=": actual >= threshold,
            "==": actual == threshold,
        }[comparison]
        require(passed, f"threshold {key} failed: {actual} {comparison} {threshold}")
        evaluated += 1

    if report["phase"] == final_phase and baseline_observational is not None and \
            report["report_kind"] == "observational_full":
        for key in ("fixture_manifest_sha256",):
            require(report[key] == baseline_observational[key],
                    f"time baseline {key} drifted")
        for key in ("toolchain_manifest_sha256", "measurement_script_sha256"):
            require(report["build"][key] == baseline_observational["build"][key],
                    f"time baseline {key} drifted")
        policy = phase["metrics"]["time_policy"]["parameters"]
        baseline_ns = baseline_observational["wall_time_ns"]
        actual_ns = report["wall_time_ns"]
        review_ns = max(baseline_ns * (100 + policy["review_pct"]) // 100,
                        baseline_ns + policy["absolute_floor_ns"])
        fail_ns = max(baseline_ns * (100 + policy["fail_pct"]) // 100,
                      baseline_ns + policy["absolute_floor_ns"])
        if actual_ns > fail_ns:
            raise ContractError("compile time exceeds the frozen failure band")
        if actual_ns > review_ns:
            warnings.append("compile time exceeds the frozen review band")
    return {"thresholds": evaluated, "warnings": warnings}


def validate_measurement_artifact(path: Path, item: dict, phase: dict,
                                  evidence: dict, manifest: dict,
                                  manifest_path: Path) -> None:
    report = load_json(path)
    validate_report(report)
    validate_report_manifest_identity(report, manifest, manifest_path)
    validate_report_profile(report, phase)
    require(report["phase"] == item["kind"],
            f"measurement phase mismatch: {item['kind']}")
    require(report["fixture_id"] == item["fixture_id"],
            f"measurement fixture mismatch: {item['fixture_id']}")
    provenance = evidence["provenance"]
    require(report["fixture_manifest_sha256"] ==
            provenance["fixture_manifest_sha256"],
            "measurement fixture manifest identity drifted")
    require(report["build"]["measurement_script_sha256"] ==
            provenance["measurement_script_sha256"],
            "measurement script identity drifted")
    require(report["build"]["toolchain_manifest_sha256"] ==
            provenance["toolchain_manifest_sha256"],
            "measurement toolchain identity drifted")
    expected_commit = phase["freeze"]["commit"] if item["kind"] == "B0" \
        else evidence["commit"]
    require(report["build"]["commit"] == expected_commit,
            "measurement commit identity drifted")
    if item["kind"] == "B0":
        require(report["build"]["binary_sha256"] ==
                provenance["baseline_binary_sha256"],
                "baseline binary identity drifted")
    else:
        require(report["build"]["worktree_dirty"] is False,
                "candidate measurement used a dirty worktree")


def validate_test_artifact(path: Path) -> None:
    data = path.read_bytes()
    require(bool(data), f"test evidence is empty: {path}")
    require(path.suffix.lower() == ".xml", "test evidence must be JUnit XML")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ContractError(f"cannot parse test evidence {path}: {exc}") from exc
    require(root.tag in {"testsuite", "testsuites"},
            f"unsupported test evidence root: {root.tag}")
    cases = root.findall(".//testcase")
    require(bool(cases), f"test evidence has no testcases: {path}")
    for case in cases:
        require(not case.findall("failure") and not case.findall("error") and
                not case.findall("skipped") and not case.findall("disabled"),
                f"test evidence contains a non-passing testcase: {path}")


def validate_mutation_artifact(path: Path) -> None:
    data = path.read_bytes()
    lowered = data.lower()
    require(bool(data) and
            (b"killed by" in lowered or b"killed at" in lowered or
             re.search(rb'"killed"\s*:\s*true', data) is not None),
            f"mutation evidence does not record a kill: {path}")


def validate_evidence(payload: dict, phase: dict, expected_tests: set[str] | None = None,
                      expected_mutations: set[str] | None = None,
                      evidence_root: Path | None = None,
                      phase_spec_path: Path = PHASE_SPEC,
                      manifest_path: Path = FIXTURE_MANIFEST) -> dict:
    fields = {
        "schema", "gate", "generated_at", "commit", "phase_spec_sha256",
        "provenance", "fixtures", "measurements", "tests", "adversarial_mutations",
        "conditional_items", "artifacts", "rollback_tag", "decision",
    }
    exact_fields(payload, fields, "gate evidence")
    validator_path = ROOT / "tests/tools/review_evidence_check.py"
    spec = importlib.util.spec_from_file_location("tc_review_evidence_check", validator_path)
    if spec is None or spec.loader is None:
        raise ContractError("cannot load JSON Schema validator")
    validator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(validator)
    try:
        validator.validate(payload, load_json(SCHEMAS["gate_evidence"]))
    except validator.EvidenceError as exc:
        raise ContractError(f"gate evidence schema: {exc}") from exc
    require(payload["schema"] == "tc-g16-evidence-v1", "invalid evidence schema")
    gate = payload["gate"]
    require(gate in GATES, "invalid evidence gate")
    commit(payload["commit"], "evidence.commit")
    sha256(payload["phase_spec_sha256"], "evidence.phase_spec_sha256")
    require(payload["phase_spec_sha256"] == file_sha256(phase_spec_path),
            "evidence PhaseSpec hash drifted")
    try:
        generated = payload["generated_at"]
        require(isinstance(generated, str), "generated_at must be a string")
        require(re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})",
            generated) is not None, "generated_at must be RFC3339")
        datetime.fromisoformat(generated.replace("Z", "+00:00"))
    except (ValueError, TypeError) as exc:
        raise ContractError("generated_at must be RFC3339") from exc

    provenance = exact_fields(payload["provenance"], {
        "memory_report_schema_sha256", "gate_evidence_schema_sha256",
        "fixture_manifest_sha256", "fixture_manifest_schema_sha256",
        "phase_spec_schema_sha256", "toolchain_manifest_sha256",
        "measurement_script_sha256", "baseline_binary_sha256",
    }, "evidence provenance")
    for key, value in provenance.items():
        sha256(value, f"provenance.{key}")
    require(provenance["memory_report_schema_sha256"] ==
            file_sha256(SCHEMAS["memory_report"]), "memory report schema hash drifted")
    require(provenance["gate_evidence_schema_sha256"] ==
            file_sha256(SCHEMAS["gate_evidence"]), "gate evidence schema hash drifted")
    require(provenance["fixture_manifest_sha256"] == file_sha256(manifest_path),
            "fixture manifest hash drifted")
    require(provenance["fixture_manifest_schema_sha256"] ==
            file_sha256(SCHEMAS["fixture_manifest"]), "fixture manifest schema hash drifted")
    require(provenance["phase_spec_schema_sha256"] ==
            file_sha256(SCHEMAS["phase_spec"]), "PhaseSpec schema hash drifted")
    require(provenance["measurement_script_sha256"] ==
            file_sha256(ROOT / "tests/tools/frontend_memory_baseline.py"),
            "measurement script hash drifted")
    manifest = load_json(manifest_path)
    fixture_hashes = {item["id"]: item["sha256"] for item in manifest["fixtures"]}

    fixtures = payload["fixtures"]
    require(isinstance(fixtures, list) and fixtures, "evidence fixtures are required")
    fixture_ids = [item.get("id") for item in fixtures]
    require(len(fixture_ids) == len(set(fixture_ids)), "duplicate evidence fixture")
    for item in fixtures:
        exact_fields(item, {"id", "source_bytes", "sha256"}, "evidence fixture")
        require(item["id"] in FIXTURES, "unknown evidence fixture")
        require(item["source_bytes"] == FIXTURES[item["id"]], "evidence fixture size drifted")
        require(item["sha256"] == fixture_hashes[item["id"]],
                "evidence fixture hash differs from manifest")
    required_fixtures = {"FM-00", "FM-SMALL"} if gate == "G16a" else {"FM-14", "FM-15"}
    require(required_fixtures <= set(fixture_ids), "required evidence fixtures are missing")

    measurements = payload["measurements"]
    require(isinstance(measurements, list) and measurements, "evidence measurements are required")
    measurement_keys = [(item.get("kind"), item.get("fixture_id"))
                        for item in measurements]
    require(len(measurement_keys) == len(set(measurement_keys)),
            "duplicate evidence measurement kind/fixture pair")
    for item in measurements:
        exact_fields(item, {"kind", "fixture_id", "path", "sha256", "report_schema"},
                     "evidence measurement")
        require(item["kind"] in {"B0", "B1", "B2", "B3", "Bfa", "Bfb"},
                "unknown measurement kind")
        require(item["fixture_id"] in fixture_ids,
                "measurement fixture is absent from evidence fixtures")
        require(item["report_schema"] == "tc-frontend-memory-v1", "wrong report schema")
        safe_relative(item["path"], "measurement.path")
        sha256(item["sha256"], "measurement.sha256")
        if evidence_root is not None:
            path = evidence_file(evidence_root, item["path"], "measurement artifact")
            require(file_sha256(path) == item["sha256"],
                    f"measurement artifact hash drifted: {path}")
            validate_measurement_artifact(path, item, phase, payload, manifest,
                                          manifest_path)
    required_by_fixture = ({"FM-00": {"B0", "B1", "B2", "B3", "Bfa"},
                            "FM-SMALL": {"B0", "Bfa"}}
                           if gate == "G16a" else
                           {"FM-14": {"B0", "Bfa", "Bfb"},
                            "FM-15": {"B0", "Bfa", "Bfb"}})
    for fixture_id, required_kinds in required_by_fixture.items():
        actual_kinds = {kind for kind, measured_fixture in measurement_keys
                        if measured_fixture == fixture_id}
        require(required_kinds <= actual_kinds,
                f"required evidence measurements are missing for {fixture_id}")

    tests = payload["tests"]
    require(isinstance(tests, list) and tests, "evidence tests are required")
    test_names = [item.get("name") for item in tests]
    require(len(test_names) == len(set(test_names)), "duplicate evidence test")
    for item in tests:
        exact_fields(item, {"name", "result", "evidence", "sha256"}, "evidence test")
        require(isinstance(item["name"], str) and item["name"], "invalid test name")
        require(item["result"] in {"pass", "fail"}, "invalid test result")
        safe_relative(item["evidence"], "test.evidence")
        sha256(item["sha256"], "test evidence sha256")
        if evidence_root is not None:
            path = evidence_file(evidence_root, item["evidence"], "test evidence")
            require(file_sha256(path) == item["sha256"],
                    f"test evidence hash drifted: {item['evidence']}")
            validate_test_artifact(path)
    if expected_tests is not None:
        require(set(test_names) == expected_tests, "evidence test set is incomplete")

    mutations = payload["adversarial_mutations"]
    require(isinstance(mutations, list) and mutations, "evidence mutations are required")
    mutation_ids = [item.get("id") for item in mutations]
    require(len(mutation_ids) == len(set(mutation_ids)), "duplicate evidence mutation")
    for item in mutations:
        exact_fields(item, {"id", "killed", "evidence", "sha256"}, "evidence mutation")
        require(isinstance(item["id"], str) and item["id"], "invalid mutation id")
        require(type(item["killed"]) is bool, "mutation killed must be boolean")
        safe_relative(item["evidence"], "mutation.evidence")
        sha256(item["sha256"], "mutation evidence sha256")
        if evidence_root is not None:
            path = evidence_file(evidence_root, item["evidence"], "mutation evidence")
            require(file_sha256(path) == item["sha256"],
                    f"mutation evidence hash drifted: {item['evidence']}")
            validate_mutation_artifact(path)
    if expected_mutations is not None:
        require(set(mutation_ids) == expected_mutations, "evidence mutation set is incomplete")

    conditional = payload["conditional_items"]
    require(isinstance(conditional, list), "conditional items must be an array")
    conditional_ids = [item.get("id") for item in conditional]
    require(len(conditional_ids) == len(set(conditional_ids)), "duplicate conditional item")
    for item in conditional:
        exact_fields(item, {"id", "status", "evidence", "sha256"}, "conditional item")
        require(item["status"] in {"completed", "not_applicable"}, "invalid conditional status")
        safe_relative(item["evidence"], "conditional.evidence")
        sha256(item["sha256"], "conditional evidence sha256")
        if evidence_root is not None:
            path = evidence_file(evidence_root, item["evidence"], "conditional evidence")
            require(file_sha256(path) == item["sha256"],
                    f"conditional evidence hash drifted: {item['evidence']}")
            require(path.stat().st_size > 0,
                    f"conditional evidence is empty: {item['evidence']}")
    if gate == "G16b":
        require("M4" in conditional_ids, "G16b evidence needs an M4 decision")

    artifacts = payload["artifacts"]
    require(isinstance(artifacts, list) and artifacts, "evidence artifacts are required")
    artifact_paths = [item.get("path") for item in artifacts]
    require(len(artifact_paths) == len(set(artifact_paths)), "duplicate evidence artifact")
    for item in artifacts:
        exact_fields(item, {"path", "sha256"}, "evidence artifact")
        safe_relative(item["path"], "artifact.path")
        sha256(item["sha256"], "artifact.sha256")
        if evidence_root is not None:
            path = evidence_file(evidence_root, item["path"], "evidence artifact")
            require(file_sha256(path) == item["sha256"],
                    f"evidence artifact hash drifted: {path}")
            require(path.stat().st_size > 0, f"evidence artifact is empty: {path}")

    decision = exact_fields(payload["decision"], {"result", "reason"}, "evidence decision")
    require(decision["result"] in {"pass", "fail"}, "invalid evidence decision")
    require(isinstance(decision["reason"], str) and decision["reason"], "decision reason required")
    if decision["result"] == "pass":
        require(payload["rollback_tag"] == f"gate-v0.0.52-{gate.lower()}",
                "passing evidence has wrong rollback tag")
        require(all(item["result"] == "pass" for item in tests), "passing evidence has failed tests")
        require(all(item["killed"] for item in mutations), "passing evidence has surviving mutations")
    else:
        require(payload["rollback_tag"] is None, "failed evidence cannot name a capability tag")
    return {"gate": gate, "tests": len(tests), "mutations": len(mutations)}


def selftest() -> dict:
    phase = load_json(PHASE_SPEC)
    summary = validate_phase_spec(phase)
    require(FIXTURE_MANIFEST.is_file(), "fixture manifest is missing")
    manifest = load_json(FIXTURE_MANIFEST)
    summary.update(validate_manifest(manifest))

    negatives: list[str] = []

    def reject(label: str, function, value) -> None:
        try:
            function(value)
        except ContractError:
            negatives.append(label)
            return
        raise ContractError(f"selftest accepted {label}")

    mutant = copy.deepcopy(phase)
    mutant["extra"] = True
    reject("phase-unknown-field", validate_phase_spec, mutant)
    mutant = copy.deepcopy(phase)
    mutant["capability_matrix"]["host_mem_stats"] = "host_only"
    reject("phase-public-cli", validate_phase_spec, mutant)
    mutant = copy.deepcopy(phase)
    mutant["metrics"]["threshold_metrics"].pop("four_mib_budget_bytes")
    reject("phase-unbound-threshold", validate_phase_spec, mutant)
    mutant = copy.deepcopy(phase)
    mutant["rollback"]["g16a"] = "revert through gate-v0.0.52-g16a"
    reject("phase-rollback", validate_phase_spec, mutant)
    mutant = copy.deepcopy(phase)
    mutant["freeze"]["commit"] = "0" * 40
    reject("phase-freeze-commit", validate_phase_spec, mutant)
    mutant = copy.deepcopy(phase)
    mutant["measurement"].pop("ci_memory_limit_bytes")
    reject("phase-ci-memory-limit", validate_phase_spec, mutant)
    mutant = copy.deepcopy(manifest)
    mutant["fixtures"][0]["path"] = "../escape.tc"
    reject("manifest-path", validate_manifest, mutant)
    mutant = copy.deepcopy(manifest)
    mutant["generator"]["sha256"] = "0" * 64
    reject("manifest-generator-hash", validate_manifest, mutant)

    zero_stage = {"requested": 0, "reserved": 0, "live": 0, "peak": 0,
                  "copied": 0, "nallocations": 0}
    report = {
        "schema": "tc-frontend-memory-v1", "report_kind": "deterministic_core",
        "phase": "B0", "fixture_id": "FM-00",
        "source": {"display_path": "fm-00.tc", "bytes": 524288,
                   "sha256": manifest["fixtures"][0]["sha256"]},
        "build": {
            "commit": "0" * 40, "build_type": "Release",
            "clang_version": "clang version 0", "host_arch": "arm64",
            "os": "Darwin", "profile": "aarch64-linux-user", "checked": False,
            "optimization_level": "O3", "toolchain_manifest_sha256": "0" * 64,
            "measurement_script_sha256": "0" * 64, "binary_sha256": "0" * 64,
            "source_tree_sha256": "0" * 64, "worktree_dirty": True,
            "stats_build": True,
        },
        "fixture_manifest_sha256": file_sha256(FIXTURE_MANIFEST),
        "driver_preflight": {"requested": 0, "peak": 0, "lines_scanned": 0,
                             "nallocations": 0},
        "stages": {name: dict(zero_stage) for name in STAGES},
        "vectors": {
            "tokens": {"count": 0, "chunks": 0, "growths": 0, "copied_bytes": 0},
            "parse_body": {"count": 0, "chunks": 0, "growths": 0, "copied_bytes": 0},
            "parse_other": {"count": 0, "chunks": 0, "growths": 0, "copied_bytes": 0},
            "parse_args": {"count": 0, "inline_hits": 0, "spills": 0, "copied_bytes": 0},
        },
        "sem_di": {"candidate_locals": 0, "blocks": 0, "pool_bytes": 0,
                   "linear_fast_path": False},
        "struct_sizes": {
            "TcToken": 104, "TcSpan": 24, "TcParseValue": 144,
            "TcParseType": 104, "TcParseArg": 288, "TcParseInstr": 192,
            "TcParseConstInit": 368, "TcParseStmt": 1120,
            "TcParseFunc": 264, "TcType": 32, "TcInstr": 112,
            "TcDiagnostic": 88,
        },
        "cli_arena_peak_bytes": 0, "builder_copied_bytes": 0,
    }
    validate_report(report)
    mutant = copy.deepcopy(report)
    mutant["process_peak_rss_bytes"] = 1
    reject("report-core-rss", validate_report, mutant)
    mutant = copy.deepcopy(report)
    mutant["extra"] = True
    reject("report-unknown-field", validate_report, mutant)
    mutant = copy.deepcopy(report)
    items = list(mutant.items())
    items[2], items[3] = items[3], items[2]
    mutant.clear()
    mutant.update(items)
    reject("report-field-order", validate_report, mutant)
    mutant = copy.deepcopy(report)
    mutant["source"]["display_path"] = "../escape.tc"
    reject("report-path", validate_report, mutant)
    mutant = copy.deepcopy(report)
    mutant["vectors"]["parse_args"]["spills"] = 1
    reject("report-vector-count", validate_report, mutant)
    mutant = copy.deepcopy(report)
    mutant["build"]["profile"] = "arm32-baremetal"
    reject("report-profile", lambda value: validate_report_profile(value, phase), mutant)

    baseline = copy.deepcopy(report)
    baseline["stages"]["lex"]["copied"] = 50
    baseline["stages"]["parse"]["copied"] = 50
    baseline["builder_copied_bytes"] = 100
    b1 = copy.deepcopy(report)
    b1["phase"] = "B1"
    b1["stages"]["lex"]["copied"] = 25
    b1["stages"]["parse"]["copied"] = 25
    b1["builder_copied_bytes"] = 50
    b1["struct_sizes"]["TcParseArg"] = 184
    b1["struct_sizes"]["TcParseConstInit"] = 224
    b1["struct_sizes"]["TcParseStmt"] = 568
    validate_report_thresholds(b1, phase, baseline)
    mutant = copy.deepcopy(b1)
    mutant["stages"]["parse"]["nallocations"] = 97
    reject("threshold-allocations", lambda value: validate_report_thresholds(
        value, phase, baseline), mutant)
    mutant = copy.deepcopy(b1)
    mutant["struct_sizes"]["TcParseArg"] = 185
    reject("threshold-struct-size", lambda value: validate_report_thresholds(
        value, phase, baseline), mutant)

    tests = {"ctest.full_regression", "frontend.memory_baseline",
             "toolchain.frontend_memory_contract"}
    mutations = set(phase["adversarial_mutations"][:2])
    evidence = {
        "schema": "tc-g16-evidence-v1", "gate": "G16a",
        "generated_at": "2026-12-20T00:00:00Z", "commit": "0" * 40,
        "phase_spec_sha256": file_sha256(PHASE_SPEC),
        "provenance": {
            "memory_report_schema_sha256": file_sha256(SCHEMAS["memory_report"]),
            "gate_evidence_schema_sha256": file_sha256(SCHEMAS["gate_evidence"]),
            "fixture_manifest_sha256": file_sha256(FIXTURE_MANIFEST),
            "fixture_manifest_schema_sha256": file_sha256(SCHEMAS["fixture_manifest"]),
            "phase_spec_schema_sha256": file_sha256(SCHEMAS["phase_spec"]),
            "toolchain_manifest_sha256": "0" * 64,
            "measurement_script_sha256": file_sha256(ROOT / "tests/tools/frontend_memory_baseline.py"),
            "baseline_binary_sha256": "0" * 64,
        },
        "fixtures": [
            {"id": item["id"], "source_bytes": item["source_bytes"],
             "sha256": item["sha256"]}
            for item in manifest["fixtures"] if item["id"] in {"FM-00", "FM-SMALL"}
        ],
        "measurements": [
            {"kind": kind, "fixture_id": "FM-00",
             "path": f"evidence/FM-00-{kind}.json", "sha256": "0" * 64,
             "report_schema": "tc-frontend-memory-v1"}
            for kind in ("B0", "B1", "B2", "B3", "Bfa")
        ] + [
            {"kind": kind, "fixture_id": "FM-SMALL",
             "path": f"evidence/FM-SMALL-{kind}.json", "sha256": "0" * 64,
             "report_schema": "tc-frontend-memory-v1"}
            for kind in ("B0", "Bfa")
        ],
        "tests": [{"name": name, "result": "pass", "evidence": f"evidence/{name}.xml",
                   "sha256": "0" * 64}
                  for name in sorted(tests)],
        "adversarial_mutations": [
            {"id": name, "killed": True, "evidence": f"evidence/{name}.log",
             "sha256": "0" * 64}
            for name in sorted(mutations)
        ],
        "conditional_items": [],
        "artifacts": [{"path": "evidence/bundle.json", "sha256": "0" * 64}],
        "rollback_tag": "gate-v0.0.52-g16a",
        "decision": {"result": "pass", "reason": "selftest"},
    }
    validate_evidence(evidence, phase, tests, mutations)
    mutant = copy.deepcopy(evidence)
    mutant["measurements"] = [item for item in mutant["measurements"]
                              if item["kind"] != "B1"]
    reject("evidence-missing-measurement", lambda value: validate_evidence(
        value, phase, tests, mutations), mutant)
    mutant = copy.deepcopy(evidence)
    mutant["tests"].append(copy.deepcopy(mutant["tests"][0]))
    reject("evidence-duplicate-test", lambda value: validate_evidence(
        value, phase, tests, mutations), mutant)
    mutant = copy.deepcopy(evidence)
    mutant["artifacts"][0]["path"] = "../escape"
    reject("evidence-path", lambda value: validate_evidence(
        value, phase, tests, mutations), mutant)
    mutant = copy.deepcopy(evidence)
    mutant["adversarial_mutations"][0]["killed"] = False
    reject("evidence-surviving-mutation", lambda value: validate_evidence(
        value, phase, tests, mutations), mutant)
    mutant = copy.deepcopy(evidence)
    mutant["rollback_tag"] = None
    reject("evidence-rollback", lambda value: validate_evidence(
        value, phase, tests, mutations), mutant)
    mutant = copy.deepcopy(evidence)
    mutant["generated_at"] = "2026-99-99T00:00:00Z"
    reject("evidence-timestamp", lambda value: validate_evidence(
        value, phase, tests, mutations), mutant)
    mutant = copy.deepcopy(evidence)
    mutant["tests"][0]["sha256"] = "bad"
    reject("evidence-test-hash", lambda value: validate_evidence(
        value, phase, tests, mutations), mutant)

    summary["negative_cases"] = len(negatives)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--selftest", action="store_true")
    parser.add_argument("--phase-spec", type=Path, default=PHASE_SPEC)
    parser.add_argument("--manifest", type=Path, default=FIXTURE_MANIFEST)
    parser.add_argument("--fixtures-dir", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--check-thresholds", action="store_true")
    parser.add_argument("--baseline-report", type=Path)
    parser.add_argument("--baseline-observational", type=Path)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--toolchain-manifest", type=Path)
    parser.add_argument("--baseline-binary", type=Path)
    parser.add_argument("--evidence-root", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            result = selftest()
        else:
            phase = load_json(args.phase_spec)
            result = validate_phase_spec(phase)
            manifest = load_json(args.manifest)
            result.update(validate_manifest(manifest, args.fixtures_dir))
            if args.report is not None:
                report = load_json(args.report)
                result.update(validate_report(report))
                validate_report_manifest_identity(report, manifest, args.manifest)
                validate_report_profile(report, phase)
                if args.check_thresholds:
                    baseline = load_json(args.baseline_report) \
                        if args.baseline_report is not None else None
                    baseline_observational = load_json(args.baseline_observational) \
                        if args.baseline_observational is not None else None
                    result.update(validate_report_thresholds(
                        report, phase, baseline, baseline_observational))
            if args.evidence is not None:
                evidence = load_json(args.evidence)
                expected_tests = {"ctest.full_regression", "ctest.adversarial",
                                  "closeout", "release.s10_audit", "docs.cleanup"}
                for criterion in phase["acceptance_criteria"]:
                    if criterion["gate"] == evidence["gate"]:
                        expected_tests.update(criterion["tests"])
                result.update(validate_evidence(
                    evidence, phase, expected_tests, set(phase["adversarial_mutations"]),
                    args.evidence_root, args.phase_spec, args.manifest))
                if args.toolchain_manifest is not None:
                    require(evidence["provenance"]["toolchain_manifest_sha256"] ==
                            file_sha256(args.toolchain_manifest),
                            "toolchain manifest hash drifted")
                if args.baseline_binary is not None:
                    require(evidence["provenance"]["baseline_binary_sha256"] ==
                            file_sha256(args.baseline_binary),
                            "baseline binary hash drifted")
    except (ContractError, OSError, ValueError) as exc:
        print(f"frontend-memory contract: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
