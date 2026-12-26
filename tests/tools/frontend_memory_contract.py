#!/usr/bin/env python3
"""Validate the 0.0.52 frontend-memory PhaseSpec, fixtures and reports."""

from __future__ import annotations

import argparse
import copy
from datetime import datetime
import functools
import hashlib
import importlib.util
import itertools
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import xml.etree.ElementTree as ET
from unittest import mock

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
STAGE_TAGS = {
    "B1": "m1-v0.0.52",
    "B2": "m2-v0.0.52",
    "B3": "m3-v0.0.52",
}
ASAN_TESTS = {
    "frontend.memory_unit", "frontend.memory_lifecycle", "frontend.memory_di",
    "frontend.memory_di_w32",
    "oom.unit", "contract.unit", "sem.unit", "frontend.memory_baseline",
}
ASAN_FIXTURE_SETUPS = {"toolchain.frontend_memory_fixtures"}
LONG_BRANCH_TEST = "conformance.s10_long_branch"
REQUIRED_MEASUREMENTS = {
    "G16a": {
        ("FM-00", "B0", "deterministic_core"),
        ("FM-00", "B0", "observational_full"),
        ("FM-00", "B1", "deterministic_core"),
        ("FM-00", "B2", "deterministic_core"),
        ("FM-00", "B3", "deterministic_core"),
        ("FM-00", "Bfa", "deterministic_core"),
        ("FM-00", "Bfa", "observational_full"),
        ("FM-SMALL", "B0", "deterministic_core"),
        ("FM-SMALL", "B0", "observational_full"),
        ("FM-SMALL", "Bfa", "deterministic_core"),
        ("FM-SMALL", "Bfa", "observational_full"),
    },
    "G16b": {
        (fixture, kind, report_kind)
        for fixture in ("FM-14", "FM-15")
        for kind in ("B0", "Bfa", "Bfb")
        for report_kind in ("deterministic_core", "observational_full")
    },
}
MUTATION_MAP = {
    "DI candidate omission": "di-candidate-omission",
    "chunked DI sequence reordering": "di-cross-block-target-order",
    "linear CFG false equivalence": "di-linear-force",
    "token string early release": "token-string-early-release",
    "IR builder scratch use after freeze": "m3-ir-shallow-args",
    "arena mark reuse or cross-arena release": "arena-mark-generation-check",
    "SmallVec finalize partial mutation": "smallvec-finalize-partial-mutation",
    "ChunkVec compact count or overflow error": "chunkvec-compact-capacity",
    "hash collision ordering dependency": "string-pool-dense-rehash",
    "driver preflight file identity alias": "frontend-preflight-identity-bypass",
}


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


def git_output(args: list[str], label: str) -> str:
    try:
        result = subprocess.run(["git", *args], cwd=ROOT, text=True,
                                capture_output=True, check=False)
    except OSError as exc:
        raise ContractError(f"cannot run git for {label}: {exc}") from exc
    require(result.returncode == 0, f"git failed for {label}: {result.stderr.strip()}")
    return result.stdout.strip()


def validate_commit_identity(value: str, label: str) -> None:
    commit(value, label)
    exists = subprocess.run(
        ["git", "cat-file", "-e", f"{value}^{{commit}}"], cwd=ROOT,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    require(exists.returncode == 0, f"{label} does not exist: {value}")
    ancestor = subprocess.run(
        ["git", "merge-base", "--is-ancestor", value, "HEAD"], cwd=ROOT,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    require(ancestor.returncode == 0, f"{label} is not an ancestor of HEAD: {value}")


def ctest_test_names(build_dir: Path) -> set[str]:
    try:
        result = subprocess.run(
            ["ctest", "--test-dir", str(build_dir), "--show-only=json-v1"],
            cwd=ROOT, text=True, capture_output=True, check=False)
    except OSError as exc:
        raise ContractError(f"cannot inspect CTest registration: {exc}") from exc
    require(result.returncode == 0,
            f"cannot inspect CTest registration: {result.stderr.strip()}")
    try:
        payload = json.loads(result.stdout)
    except ValueError as exc:
        raise ContractError(f"ctest returned invalid JSON: {exc}") from exc
    tests = payload.get("tests") if isinstance(payload, dict) else None
    require(isinstance(tests, list) and tests, "CTest registration is empty")
    names = [item.get("name") for item in tests if isinstance(item, dict)]
    require(len(names) == len(tests) and all(isinstance(name, str) and name for name in names),
            "CTest registration has unnamed tests")
    require(len(names) == len(set(names)), "CTest registration has duplicate names")
    return set(names)


def validate_evidence_build(build_dir: Path) -> None:
    cache = build_dir / "CMakeCache.txt"
    try:
        text = cache.read_text(encoding="utf-8")
    except OSError as exc:
        raise ContractError(f"cannot read evidence build cache: {exc}") from exc
    values = {}
    for line in text.splitlines():
        if line.startswith("#") or ":" not in line or "=" not in line:
            continue
        key, remainder = line.split(":", 1)
        values[key] = remainder.split("=", 1)[1]
    require(values.get("CMAKE_BUILD_TYPE") == "Release",
            "G16 evidence requires a Release build")
    require(values.get("TC_FRONTEND_MEMORY_STATS") == "ON",
            "G16 evidence requires a frontend-memory statistics build")
    compiler_files = list(build_dir.glob("CMakeFiles/*/CMakeCCompiler.cmake"))
    require(len(compiler_files) == 1,
            "G16 evidence cannot identify the configured C compiler")
    match = re.search(r'^set\(CMAKE_C_COMPILER "([^"]+)"\)\s*$',
                      compiler_files[0].read_text(encoding="utf-8"), re.MULTILINE)
    require(match is not None, "G16 evidence cannot read the configured C compiler")
    actual_compiler = Path(match.group(1)).resolve()
    manifest = load_json(build_dir / "tc-toolchain.json")
    tools = manifest.get("tools") if isinstance(manifest, dict) else None
    require(isinstance(tools, dict) and isinstance(tools.get("clang"), str),
            "G16 evidence toolchain manifest has no C compiler")
    require(Path(tools["clang"]).resolve() == actual_compiler,
            "G16 evidence compiler differs from the toolchain manifest")
    for key in ("CMAKE_C_FLAGS", "CMAKE_C_FLAGS_RELEASE",
                "CMAKE_EXE_LINKER_FLAGS", "CMAKE_EXE_LINKER_FLAGS_RELEASE"):
        require("-fsanitize=" not in values.get(key, ""),
                f"G16 evidence rejects sanitizer build flag {key}")


def annotated_tag_commit(value: str, label: str) -> str:
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._/-]+", value),
            f"{label} is invalid")
    tag_type = git_output(["cat-file", "-t", value], label)
    require(tag_type == "tag", f"{label} must be an annotated tag")
    resolved = git_output(["rev-parse", f"{value}^{{commit}}"], label)
    commit(resolved, f"{label} commit")
    return resolved


def validate_gate_tag(gate: str, value: object) -> str:
    pattern = rf"gate-v0\.0\.52-{gate.lower()}(?:-corrective-[1-9][0-9]*)?"
    require(isinstance(value, str) and re.fullmatch(pattern, value) is not None,
            f"wrong tag for {gate}")
    return value


def gate_tag(phase: dict, gate: str) -> str:
    require(gate in GATES, f"invalid gate {gate}")
    for item in phase["gates"]:
        if item.get("id") == gate:
            return validate_gate_tag(gate, item.get("tag"))
    raise ContractError(f"missing gate {gate}")


def validate_rollback_tag_binding(payload: dict, require_gate_tag: bool = True) -> None:
    if not require_gate_tag:
        return
    tagged_commit = annotated_tag_commit(payload["rollback_tag"], "rollback tag")
    require(tagged_commit == payload["commit"],
            "rollback tag must point exactly at the evidence commit")


@functools.lru_cache(maxsize=None)
def source_tree_paths(commit_value: str | None = None) -> list[str]:
    fixed = ["CMakeLists.txt", "src/CMakeLists.txt", "tests/CMakeLists.txt",
             "tests/unit/frontend_memory_probe.c"]
    if commit_value is None:
        paths = [path for path in fixed if (ROOT / path).is_file()]
        paths.extend(sorted(
            path.relative_to(ROOT).as_posix() for path in (ROOT / "src").rglob("*")
            if path.is_file() and
            (path.suffix in {".c", ".h", ".S"} or path.name == "CMakeLists.txt")
        ))
        return paths
    tracked = set(git_output(["ls-tree", "-r", "--name-only", commit_value],
                             "source tree listing").splitlines())
    paths = [path for path in fixed if path in tracked]
    paths.extend(sorted(
        path for path in tracked
        if path.startswith("src/") and
        (Path(path).suffix in {".c", ".h", ".S"} or Path(path).name == "CMakeLists.txt")
    ))
    return paths


@functools.lru_cache(maxsize=None)
def source_tree_sha256(commit_value: str | None = None) -> str:
    digest = hashlib.sha256()
    paths = source_tree_paths(commit_value)
    if commit_value is None:
        contents = {relative: (ROOT / relative).read_bytes() for relative in paths}
    else:
        try:
            archive = subprocess.check_output(
                ["git", "archive", "--format=tar", commit_value], cwd=ROOT)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise ContractError(f"cannot read source tree archive: {exc}") from exc
        contents = {}
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tree:
            for member in tree.getmembers():
                if member.isfile() and member.name in paths:
                    stream = tree.extractfile(member)
                    require(stream is not None, f"cannot read source tree file {member.name}")
                    contents[member.name] = stream.read()
        require(set(contents) == set(paths), "source tree archive is incomplete")
    for relative in paths:
        data = contents[relative]
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(data)
        digest.update(b"\0")
    return digest.hexdigest()


def safe_relative(value: object, label: str) -> str:
    require(isinstance(value, str) and value, f"{label} must be nonempty")
    require("\\" not in value and not Path(value).is_absolute() and
            ".." not in Path(value).parts, f"{label} must be normalized relative")
    return value


def evidence_file(root: Path, relative: str, label: str) -> Path:
    safe_relative(relative, label)
    try:
        require(not (root / relative).is_symlink(),
                f"{label} must not be a symlink: {relative}")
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


def validate_closeout_records(payload: dict, commit_value: str,
                              evidence_root: Path | None) -> None:
    exact_fields(payload, {"schema", "commit", "records"}, "closeout evidence")
    require(payload["schema"] == "tc-g16-closeout-v1", "invalid closeout evidence schema")
    commit(payload["commit"], "closeout.commit")
    require(payload["commit"] == commit_value, "closeout evidence commit mismatch")
    records = payload["records"]
    require(isinstance(records, list) and len(records) == 51,
            "closeout evidence must contain exactly 51 records")
    ids = []
    for record in records:
        exact_fields(record, {"id", "status", "evidence"}, "closeout record")
        require(isinstance(record["id"], str) and record["id"], "closeout record has no id")
        require(record["status"] == "passed", "closeout evidence contains a non-passing record")
        ids.append(record["id"])
        evidence = record["evidence"]
        require(isinstance(evidence, dict) and
                {"log", "log_sha256"} <= set(evidence) <=
                {"log", "log_sha256", "junit", "junit_sha256"},
                "closeout record evidence fields are invalid")
        require(("junit" in evidence) == ("junit_sha256" in evidence),
                "closeout JUnit path and hash must be provided together")
        safe_relative(evidence["log"], "closeout log path")
        sha256(evidence["log_sha256"], "closeout log sha256")
        if "junit" in evidence:
            safe_relative(evidence["junit"], "closeout JUnit path")
            sha256(evidence["junit_sha256"], "closeout JUnit sha256")
        if evidence_root is not None:
            path = evidence_file(evidence_root, evidence["log"], "closeout log")
            require(file_sha256(path) == evidence["log_sha256"],
                    f"closeout log hash drifted: {evidence['log']}")
            require(bool(path.read_bytes().strip()),
                    f"closeout log is empty: {evidence['log']}")
            if "junit" in evidence:
                path = evidence_file(evidence_root, evidence["junit"], "closeout JUnit")
                require(file_sha256(path) == evidence["junit_sha256"],
                        f"closeout JUnit hash drifted: {evidence['junit']}")
                validate_test_artifact(path)
    require(len(ids) == len(set(ids)), "closeout evidence has duplicate record ids")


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
        validate_gate_tag(gate["id"], gate["tag"])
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
            require(report["build"]["commit"] == freeze["commit"],
                    f"baseline report commit does not match the freeze commit: {path}")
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
                               baseline_observational: dict | None = None,
                               check_time: bool = True,
                               require_baseline_identity: bool = True) -> dict:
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
        if require_baseline_identity:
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

    if check_time and report["phase"] == final_phase and \
            baseline_observational is not None and \
            report["report_kind"] == "observational_full":
        require(require_baseline_identity,
                "time thresholds require baseline toolchain identity")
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
    require(report["report_kind"] == item["report_kind"],
            f"measurement report kind mismatch: {item['fixture_id']}/{item['kind']}")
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
    if item["kind"] == "B0":
        expected_commit = phase["freeze"]["commit"]
    elif item["kind"] in STAGE_TAGS:
        expected_commit = annotated_tag_commit(STAGE_TAGS[item["kind"]],
                                               f"{item['kind']} stage tag")
    else:
        expected_commit = evidence["commit"]
    require(item["commit"] == expected_commit,
            f"measurement item commit mismatch: {item['fixture_id']}/{item['kind']}")
    require(report["build"]["commit"] == expected_commit,
            "measurement commit identity drifted")
    require(report["build"]["source_tree_sha256"] == item["source_tree_sha256"],
            "measurement source tree identity drifted")
    require(report["build"]["binary_sha256"] == item["binary_sha256"],
            "measurement binary identity drifted")
    if item["kind"] == "B0":
        require(report["build"]["binary_sha256"] ==
                provenance["baseline_binary_sha256"],
                "baseline binary identity drifted")
    elif item["kind"] in {"Bfa", "Bfb"}:
        require(report["build"]["binary_sha256"] ==
                provenance["candidate_binary_sha256"],
                "candidate binary identity drifted")
    else:
        require(report["build"]["worktree_dirty"] is False,
                "candidate measurement used a dirty worktree")
    require(item["kind"] == "B0" or report["build"]["worktree_dirty"] is False,
            "candidate measurement used a dirty worktree")


def validate_test_artifact(path: Path, expected_name: str | None = None,
                           expected_names: set[str] | None = None,
                           exact_names: bool = False,
                           adversarial_only: bool = False) -> set[str]:
    data = path.read_bytes()
    require(bool(data), f"test evidence is empty: {path}")
    require(path.suffix.lower() == ".xml", "test evidence must be JUnit XML")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ContractError(f"cannot parse test evidence {path}: {exc}") from exc
    require(root.tag in {"testsuite", "testsuites"},
            f"unsupported test evidence root: {root.tag}")
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    require(bool(suites), f"test evidence has no suites: {path}")
    require(all(not suite.findall("testsuite") for suite in suites),
            f"nested JUnit suites are not supported: {path}")
    cases = root.findall(".//testcase")
    require(bool(cases), f"test evidence has no testcases: {path}")
    names = [case.get("name") for case in cases]
    require(all(isinstance(name, str) and name for name in names),
            f"test evidence has an unnamed testcase: {path}")
    require(len(names) == len(set(names)),
            f"test evidence has duplicate testcase names: {path}")
    total = failures = errors = skipped = disabled = 0
    for suite in suites:
        for attribute in ("tests", "failures", "skipped"):
            require(attribute in suite.attrib,
                    f"JUnit suite is missing {attribute}: {path}")
        for attribute in ("tests", "failures", "errors", "skipped", "disabled"):
            value = suite.get(attribute, "0")
            require(re.fullmatch(r"[0-9]+", value) is not None,
                    f"invalid JUnit {attribute} count: {path}")
        total += int(suite.get("tests", "0"))
        failures += int(suite.get("failures", "0"))
        errors += int(suite.get("errors", "0"))
        skipped += int(suite.get("skipped", "0"))
        disabled += int(suite.get("disabled", "0"))
    require(total == len(cases), f"JUnit testcase count differs from tests count: {path}")
    require(failures == errors == skipped == disabled == 0,
            f"JUnit suite records non-passing outcomes: {path}")
    for case in cases:
        require(not case.findall("failure") and not case.findall("error") and
                not case.findall("skipped") and not case.findall("disabled"),
                f"test evidence contains a non-passing testcase: {path}")
    actual = set(names)
    if expected_name is not None:
        require(actual == {expected_name},
                f"JUnit evidence does not contain exactly {expected_name}: {path}")
    if expected_names is not None:
        require(expected_names <= actual, f"JUnit evidence is missing expected tests: {path}")
        if exact_names:
            require(actual == expected_names, f"JUnit evidence has unrelated tests: {path}")
    if adversarial_only:
        require(all(name.startswith("adversarial.") for name in names),
                f"JUnit adversarial evidence contains unrelated tests: {path}")
    return actual


def validate_stress_identity(embedded: dict, fixture_id: str, evidence: dict) -> None:
    provenance = evidence["provenance"]
    build = embedded["build"]
    require(embedded.get("phase") == "Bfa" and
            embedded.get("report_kind") == "deterministic_core" and
            embedded.get("fixture_id") == fixture_id,
            "stress measurement identity drifted")
    require(build.get("commit") == evidence["commit"],
            "stress measurement commit drifted")
    require(build.get("source_tree_sha256") == provenance["source_tree_sha256"],
            "stress measurement source tree drifted")
    require(build.get("binary_sha256") == provenance["candidate_binary_sha256"],
            "stress measurement binary drifted")
    require(build.get("toolchain_manifest_sha256") ==
            provenance["toolchain_manifest_sha256"],
            "stress measurement toolchain drifted")
    require(build.get("measurement_script_sha256") ==
            provenance["measurement_script_sha256"],
            "stress measurement script drifted")
    require(embedded.get("fixture_manifest_sha256") ==
            provenance["fixture_manifest_sha256"],
            "stress measurement fixture manifest drifted")
    require(build.get("worktree_dirty") is False,
            "stress measurement used a dirty worktree")


def validate_stress_report(path: Path, evidence: dict | None = None,
                           evidence_root: Path | None = None,
                           phase: dict | None = None,
                           manifest: dict | None = None,
                           manifest_path: Path = FIXTURE_MANIFEST,
                           descriptor: dict | None = None) -> dict:
    require(path.is_file() and not path.is_symlink(), f"invalid stress report: {path}")
    report = load_json(path)
    exact_fields(report, {"schema", "fixtures", "reports"}, "stress report")
    require(report["schema"] == "tc-frontend-memory-stress-v1",
            "stress report schema drifted")
    fixtures = report["fixtures"]
    embedded_reports = report["reports"]
    require(isinstance(fixtures, list) and len(fixtures) == 3 and
            [item.get("fixture_id") for item in fixtures] == ["FM-00", "FM-14", "FM-15"],
            "stress report fixture set drifted")
    require(isinstance(embedded_reports, list) and len(embedded_reports) == 3,
            "stress report embedded measurement set drifted")
    phase = load_json(PHASE_SPEC) if phase is None else phase
    manifest = load_json(manifest_path) if manifest is None else manifest
    descriptor_measurements = {}
    if descriptor is not None:
        exact_fields(descriptor, {"path", "sha256", "measurements"},
                     "stress evidence descriptor")
        require(isinstance(descriptor["measurements"], list) and
                len(descriptor["measurements"]) == 3,
                "stress evidence measurement set drifted")
        for item in descriptor["measurements"]:
            exact_fields(item, {"fixture_id", "path", "sha256"},
                         "stress evidence measurement")
            require(item["fixture_id"] in {"FM-00", "FM-14", "FM-15"} and
                    item["fixture_id"] not in descriptor_measurements,
                    "stress evidence measurement identity drifted")
            safe_relative(item["path"], "stress evidence measurement path")
            sha256(item["sha256"], "stress evidence measurement sha256")
            descriptor_measurements[item["fixture_id"]] = item
        require(set(descriptor_measurements) == {"FM-00", "FM-14", "FM-15"},
                "stress evidence measurement set is incomplete")
    for index, item in enumerate(fixtures):
        exact_fields(item, {
            "fixture_id", "path", "sha256", "cli_arena_peak_bytes",
            "frontend_nallocations", "driver_preflight_nallocations",
            "thresholds", "warnings",
        }, "stress fixture")
        relative = safe_relative(item["path"], "stress measurement path")
        measured = evidence_file(path.parent, relative, "stress measurement")
        require(file_sha256(measured) == item["sha256"],
                f"stress measurement hash drifted: {measured}")
        embedded = load_json(measured)
        require(embedded == embedded_reports[index],
                f"stress embedded measurement differs: {item['fixture_id']}")
        validate_report(embedded)
        validate_report_manifest_identity(embedded, manifest, manifest_path)
        validate_report_profile(embedded, phase)
        baseline = load_json(ROOT / phase["measurement"]["baseline_reports"]
                             [item["fixture_id"]]["deterministic"]["path"])
        result = validate_report_thresholds(embedded, phase, baseline)
        require(item["cli_arena_peak_bytes"] == embedded["cli_arena_peak_bytes"] and
                item["frontend_nallocations"] == sum(
                    stage["nallocations"] for stage in embedded["stages"].values()) and
                item["driver_preflight_nallocations"] ==
                embedded["driver_preflight"]["nallocations"] and
                item["thresholds"] == result["thresholds"] and
                item["warnings"] == result["warnings"],
                f"stress summary differs from measurement: {item['fixture_id']}")
        if evidence is not None:
            validate_stress_identity(embedded, item["fixture_id"], evidence)
            matching = [measurement for measurement in evidence["measurements"]
                        if measurement["fixture_id"] == item["fixture_id"] and
                        measurement["kind"] == "Bfa" and
                        measurement["report_kind"] == "deterministic_core"]
            if matching:
                require(evidence_root is not None,
                        "stress comparison requires an evidence root")
                comparison = evidence_file(evidence_root, matching[0]["path"],
                                           "stress comparison measurement")
                require(embedded == load_json(comparison),
                        f"stress measurement differs from Bfa: {item['fixture_id']}")
        if descriptor is not None:
            reference = descriptor_measurements[item["fixture_id"]]
            expected_path = (Path(descriptor["path"]).parent / relative).as_posix()
            require(reference["path"] == expected_path and
                    reference["sha256"] == item["sha256"],
                    f"stress evidence reference differs: {item['fixture_id']}")
    return report


def validate_reproducible_report(path: Path, candidate_hash: str,
                                 candidate_report: dict | None = None,
                                  descriptor: dict | None = None,
                                  expected_phase: str = "Bfa",
                                  expected_fixture: str = "FM-00") -> dict:
    require(path.is_file() and not path.is_symlink(), f"invalid reproducible report: {path}")
    report = load_json(path)
    exact_fields(report, {
        "schema", "status", "binary_sha256", "report_sha256", "builds", "reports",
    }, "reproducible report")
    require(report["schema"] == "tc-frontend-memory-reproducible-v1",
            "reproducible report schema drifted")
    require(report["status"] == "passed" and report["builds"] == 2,
            "reproducible report does not record two passing builds")
    require(report["binary_sha256"] == candidate_hash,
            "reproducible report binary differs from the candidate")
    hashes = report["report_sha256"]
    require(isinstance(hashes, list) and len(hashes) == 2 and
            all(isinstance(value, str) and SHA256_RE.fullmatch(value)
                for value in hashes), "reproducible report hashes are invalid")
    require(hashes[0] == hashes[1], "reproducible deterministic reports differ")
    references = report["reports"]
    require(isinstance(references, list) and len(references) == 2,
            "reproducible report must retain both measurement files")
    descriptor_reports = []
    if descriptor is not None:
        exact_fields(descriptor, {"path", "sha256", "reports"},
                     "reproducible evidence descriptor")
        descriptor_reports = descriptor["reports"]
        require(isinstance(descriptor_reports, list) and len(descriptor_reports) == 2,
                "reproducible evidence report set drifted")
    retained_reports = []
    for index, reference in enumerate(references):
        exact_fields(reference, {"path", "sha256"}, "reproducible report reference")
        relative = safe_relative(reference["path"], "reproducible report path")
        sha256(reference["sha256"], "reproducible report sha256")
        measured = evidence_file(path.parent, relative, "reproducible measurement")
        require(file_sha256(measured) == reference["sha256"],
                f"reproducible measurement hash drifted: {measured}")
        retained = load_json(measured)
        validate_report(retained)
        require(retained["phase"] == expected_phase and
                retained["fixture_id"] == expected_fixture and
                retained["report_kind"] == "deterministic_core",
                "reproducible measurement identity drifted")
        canonical = hashlib.sha256(
            json.dumps(retained, sort_keys=True).encode("utf-8")).hexdigest()
        require(canonical == hashes[index],
                "reproducible report hash differs from its measurement")
        if candidate_report is not None:
            require(retained == candidate_report,
                    "reproducible report differs from the candidate deterministic report")
        retained_reports.append(retained)
        if descriptor is not None:
            descriptor_reference = descriptor_reports[index]
            exact_fields(descriptor_reference, {"path", "sha256"},
                         "reproducible evidence report")
            expected_path = (Path(descriptor["path"]).parent / relative).as_posix()
            require(descriptor_reference["path"] == expected_path and
                    descriptor_reference["sha256"] == reference["sha256"],
                    "reproducible evidence reference differs")
    require(retained_reports[0] == retained_reports[1],
            "reproducible deterministic reports differ")
    return report


def validate_asan_log(path: Path) -> None:
    require(path.is_file() and not path.is_symlink(), f"invalid ASan log: {path}")
    text = path.read_text(encoding="utf-8", errors="replace")
    fixture_name = "toolchain.frontend_memory_fixtures"
    has_fixture = re.search(
        rf"\bTest\s+#\d+:\s+{re.escape(fixture_name)}\b", text) is not None
    expected_count = len(ASAN_TESTS) + (1 if has_fixture else 0)
    summaries = (
        f"100% tests passed out of {expected_count}",
        f"100% tests passed, 0 tests failed out of {expected_count}",
    )
    require(any(summary in text for summary in summaries),
            f"ASan log does not record all {expected_count} focused checks passing")
    for name in sorted(ASAN_TESTS):
        require(re.search(rf"\bTest\s+#\d+:\s+{re.escape(name)}\b", text) is not None,
                f"ASan log is missing focused test {name}")
    require("***Failed" not in text and "ERROR: AddressSanitizer" not in text and
            "runtime error:" not in text,
            "ASan log contains a sanitizer or test failure")


def validate_asan_junit(path: Path) -> None:
    actual = validate_test_artifact(path, expected_names=ASAN_TESTS, exact_names=False)
    require(actual <= ASAN_TESTS | ASAN_FIXTURE_SETUPS,
            "ASan JUnit contains unrelated tests")


def validate_long_branch_log(path: Path) -> None:
    require(path.is_file() and not path.is_symlink(), f"invalid long-branch log: {path}")
    text = path.read_text(encoding="utf-8", errors="replace")
    require(re.search(
        rf"\bTest\s+#\d+:\s+{re.escape(LONG_BRANCH_TEST)}\b", text) is not None,
        "long-branch log is missing the required test")
    require(any(summary in text for summary in (
        "100% tests passed out of 1",
        "100% tests passed, 0 tests failed out of 1",
    )), "long-branch log does not record a passing single-test run")
    require("***Failed" not in text and "Timeout" not in text,
            "long-branch log contains a failure or timeout")


def validate_long_branch_junit(path: Path) -> None:
    validate_test_artifact(path, expected_names={LONG_BRANCH_TEST}, exact_names=True)


def validate_supplemental(evidence: dict, phase: dict, manifest: dict,
                          evidence_root: Path, measurement_reports: dict,
                          manifest_path: Path = FIXTURE_MANIFEST) -> dict:
    supplemental = exact_fields(evidence["supplemental"],
                                {"stress", "reproducible", "asan"},
                                "supplemental evidence")
    stress = supplemental["stress"]
    stress_path = evidence_file(evidence_root, stress["path"], "stress report")
    require(file_sha256(stress_path) == stress["sha256"],
            "stress report hash drifted")
    validate_stress_report(stress_path, evidence, evidence_root, phase, manifest,
                           manifest_path, stress)

    reproducible = supplemental["reproducible"]
    reproducible_path = evidence_file(evidence_root, reproducible["path"],
                                      "reproducible report")
    require(file_sha256(reproducible_path) == reproducible["sha256"],
            "reproducible report hash drifted")
    candidate_key = (("FM-00", "Bfa", "deterministic_core")
                     if evidence["gate"] == "G16a"
                     else ("FM-14", "Bfb", "deterministic_core"))
    candidate = measurement_reports.get(candidate_key)
    require(candidate is not None,
            f"reproducible evidence needs the {candidate_key[0]} {candidate_key[1]} report")
    validate_reproducible_report(reproducible_path,
                                 evidence["provenance"]["candidate_binary_sha256"],
                                 candidate, reproducible,
                                 expected_phase=candidate_key[1],
                                 expected_fixture=candidate_key[0])

    asan = exact_fields(supplemental["asan"],
                        {"log", "log_sha256", "junit", "junit_sha256"},
                        "ASan evidence")
    log_path = evidence_file(evidence_root, asan["log"], "ASan log")
    junit_path = evidence_file(evidence_root, asan["junit"], "ASan JUnit")
    require(file_sha256(log_path) == asan["log_sha256"], "ASan log hash drifted")
    require(file_sha256(junit_path) == asan["junit_sha256"], "ASan JUnit hash drifted")
    validate_asan_log(log_path)
    validate_asan_junit(junit_path)
    return {"stress_fixtures": 3, "reproducible_builds": 2, "asan_tests": len(ASAN_TESTS)}


def validate_mutation_artifact(path: Path, expected_mutant: str | None = None,
                               expected_commit: str | None = None) -> None:
    payload = load_json(path)
    exact_fields(payload, {
        "schema", "mutant", "killed", "kill_kind", "test_id", "exit_code",
        "expected_failure", "commit", "file", "target", "command",
    }, "mutation evidence")
    require(payload["schema"] == "tc-g16-mutation-v1", "invalid mutation evidence schema")
    require(isinstance(payload["mutant"], str) and payload["mutant"],
            "mutation evidence has no mutant name")
    require(payload["killed"] is True, "mutation evidence does not record a kill")
    require(payload["kill_kind"] in {"test", "build"}, "invalid mutation kill kind")
    require(isinstance(payload["test_id"], str) and payload["test_id"],
            "mutation evidence has no test id")
    require(type(payload["exit_code"]) is int, "mutation exit code must be an integer")
    require(payload["exit_code"] > 0 and payload["exit_code"] not in {124, 137},
            "mutation kill must be a clean nonzero failure, not a signal or timeout")
    require(payload["expected_failure"] is True,
            "mutation evidence must expect the focused command to fail")
    commit(payload["commit"], "mutation evidence commit")
    safe_relative(payload["file"], "mutation evidence file")
    require(payload["target"] is None or isinstance(payload["target"], str),
            "mutation target must be a string or null")
    require(isinstance(payload["command"], list) and payload["command"] and
            all(isinstance(part, str) and part for part in payload["command"]),
            "mutation command must be a nonempty string array")
    if expected_mutant is not None:
        require(payload["mutant"] == expected_mutant,
                f"mutation evidence mutant mismatch: {expected_mutant}")
    if expected_commit is not None:
        require(payload["commit"] == expected_commit, "mutation evidence commit mismatch")


def validate_evidence(payload: dict, phase: dict, expected_tests: set[str] | None = None,
                      expected_mutations: set[str] | None = None,
                      evidence_root: Path | None = None,
                      phase_spec_path: Path = PHASE_SPEC,
                      manifest_path: Path = FIXTURE_MANIFEST,
                      require_gate_tag: bool = True,
                      expected_full_tests: set[str] | None = None,
                      expected_adversarial_tests: set[str] | None = None) -> dict:
    fields = {
        "schema", "gate", "generated_at", "commit", "phase_spec_sha256",
        "provenance", "fixtures", "measurements", "tests", "adversarial_mutations",
        "closeout", "supplemental", "conditional_items", "artifacts", "rollback_tag",
        "decision",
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
    require(payload["schema"] == "tc-g16-evidence-v2", "invalid evidence schema")
    gate = payload["gate"]
    require(gate in GATES, "invalid evidence gate")
    commit(payload["commit"], "evidence.commit")
    validate_commit_identity(payload["commit"], "evidence.commit")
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
        "source_tree_sha256", "candidate_binary_sha256", "validator_sha256",
        "toolchain_manifest_path", "candidate_binary_path", "time_sampling",
    }, "evidence provenance")
    hash_fields = {
        "memory_report_schema_sha256", "gate_evidence_schema_sha256",
        "fixture_manifest_sha256", "fixture_manifest_schema_sha256",
        "phase_spec_schema_sha256", "toolchain_manifest_sha256",
        "measurement_script_sha256", "baseline_binary_sha256",
        "source_tree_sha256", "candidate_binary_sha256", "validator_sha256",
    }
    for key in hash_fields:
        value = provenance[key]
        sha256(value, f"provenance.{key}")
    time_sampling = exact_fields(provenance["time_sampling"], {
        "iterations", "warmup_runs", "candidate_report_sha256",
        "baseline_report_sha256",
    }, "evidence time sampling")
    require(type(time_sampling["iterations"]) is int and
            time_sampling["iterations"] ==
            phase["metrics"]["time_policy"]["parameters"]["iterations"],
            "evidence time iteration count differs from PhaseSpec")
    require(type(time_sampling["warmup_runs"]) is int and
            time_sampling["warmup_runs"] >= 0,
            "evidence time warmup count is invalid")
    sha256(time_sampling["candidate_report_sha256"],
           "evidence candidate time report hash")
    sha256(time_sampling["baseline_report_sha256"],
           "evidence baseline time report hash")
    for key in ("toolchain_manifest_path", "candidate_binary_path"):
        safe_relative(provenance[key], f"provenance.{key}")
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
    require(provenance["validator_sha256"] == file_sha256(Path(__file__)),
            "evidence validator hash drifted")
    require(provenance["source_tree_sha256"] ==
            source_tree_sha256(payload["commit"]),
            "candidate source tree identity drifted")
    if evidence_root is not None:
        for path_key, hash_key in (
                ("toolchain_manifest_path", "toolchain_manifest_sha256"),
                ("candidate_binary_path", "candidate_binary_sha256")):
            path = evidence_file(evidence_root, provenance[path_key],
                                 f"provenance {path_key}")
            require(file_sha256(path) == provenance[hash_key],
                    f"provenance {hash_key} drifted")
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
    measurement_keys = [(item.get("fixture_id"), item.get("kind"), item.get("report_kind"))
                        for item in measurements]
    require(len(measurement_keys) == len(set(measurement_keys)),
            "duplicate evidence measurement fixture/kind/report-kind tuple")
    require(set(measurement_keys) == REQUIRED_MEASUREMENTS[gate],
            "evidence measurement set does not match the frozen gate contract")
    measurement_reports: dict[tuple[str, str, str], dict] = {}
    for measurement_index, item in enumerate(measurements):
        exact_fields(item, {
            "kind", "fixture_id", "report_kind", "path", "sha256", "report_schema",
            "commit", "source_tree_sha256", "binary_path", "binary_sha256",
        },
                     "evidence measurement")
        require(item["kind"] in {"B0", "B1", "B2", "B3", "Bfa", "Bfb"},
                "unknown measurement kind")
        require(item["report_kind"] in {"deterministic_core", "observational_full"},
                "unknown measurement report kind")
        require(item["fixture_id"] in fixture_ids,
                "measurement fixture is absent from evidence fixtures")
        require(item["report_schema"] == "tc-frontend-memory-v1", "wrong report schema")
        safe_relative(item["path"], "measurement.path")
        if item["binary_path"] is None:
            require(item["kind"] == "B0",
                    "only frozen B0 measurements may omit the binary artifact")
        else:
            safe_relative(item["binary_path"], "measurement.binary_path")
        sha256(item["sha256"], "measurement.sha256")
        sha256(item["source_tree_sha256"], "measurement.source_tree_sha256")
        sha256(item["binary_sha256"], "measurement.binary_sha256")
        commit(item["commit"], "measurement.commit")
        if item["kind"] == "B0":
            expected_commit = phase["freeze"]["commit"]
        elif item["kind"] in STAGE_TAGS:
            expected_commit = annotated_tag_commit(STAGE_TAGS[item["kind"]],
                                                   f"{item['kind']} stage tag")
        else:
            expected_commit = payload["commit"]
        require(item["commit"] == expected_commit,
                f"measurement commit identity drifted: {item['fixture_id']}/{item['kind']}")
        if item["kind"] != "B0":
            require(item["source_tree_sha256"] == source_tree_sha256(expected_commit),
                    f"measurement source tree identity drifted: {item['fixture_id']}/{item['kind']}")
        if evidence_root is not None:
            path = evidence_file(evidence_root, item["path"], "measurement artifact")
            require(file_sha256(path) == item["sha256"],
                    f"measurement artifact hash drifted: {path}")
            if item["binary_path"] is not None:
                binary_path = evidence_file(evidence_root, item["binary_path"],
                                            "measurement binary artifact")
                require(file_sha256(binary_path) == item["binary_sha256"],
                        f"measurement binary hash drifted: {item['binary_path']}")
            validate_measurement_artifact(path, item, phase, payload, manifest,
                                          manifest_path)
            measurement_reports[measurement_keys[measurement_index]] = load_json(path)

    if evidence_root is not None:
        baseline_cache: dict[str, dict[str, dict]] = {}
        for fixture_id in sorted({key[0] for key in measurement_keys}):
            baseline_pair = phase["measurement"]["baseline_reports"][fixture_id]
            baseline_cache[fixture_id] = {}
            for report_kind, key in (("deterministic_core", "deterministic"),
                                     ("observational_full", "observational")):
                frozen = load_json(ROOT / baseline_pair[key]["path"])
                bundled = measurement_reports[(fixture_id, "B0", report_kind)]
                require(bundled == frozen,
                        f"B0 report differs from the frozen baseline: {fixture_id}/{report_kind}")
                baseline_cache[fixture_id][report_kind] = bundled
        candidate_fixture, candidate_kind = (("FM-00", "Bfa") if gate == "G16a"
                                              else ("FM-14", "Bfb"))
        candidate_key = (candidate_fixture, candidate_kind, "observational_full")
        candidate_item = next(
            item for item in measurements
            if (item["fixture_id"], item["kind"], item["report_kind"]) == candidate_key)
        require(time_sampling["candidate_report_sha256"] == candidate_item["sha256"],
                "evidence candidate time report hash drifted")
        baseline_time_path = ROOT / phase["measurement"]["baseline_reports"][
            candidate_fixture]["observational"]["path"]
        require(time_sampling["baseline_report_sha256"] == file_sha256(baseline_time_path),
                "evidence baseline time report hash drifted")
        threshold_count = 0
        warnings: list[str] = []
        for (fixture_id, kind, report_kind), report in sorted(measurement_reports.items()):
            if kind == "B0":
                continue
            baseline = baseline_cache[fixture_id]["deterministic_core"]
            baseline_observational = baseline_cache[fixture_id]["observational_full"] \
                if report_kind == "observational_full" else None
            result = validate_report_thresholds(report, phase, baseline,
                                                baseline_observational)
            threshold_count += result["thresholds"]
            warnings.extend(result["warnings"])
        for (fixture_id, kind, _), report in sorted(measurement_reports.items()):
            if kind == "B0" or report["report_kind"] != "observational_full":
                continue
            core = measurement_reports[(fixture_id, kind, "deterministic_core")]
            observational = dict(report)
            for key in OBSERVATIONAL_ORDER:
                observational.pop(key, None)
            observational["report_kind"] = "deterministic_core"
            require(observational == core,
                    f"observational report deterministic fields differ: {fixture_id}/{kind}")
        supplemental_result = validate_supplemental(
            payload, phase, manifest, evidence_root, measurement_reports, manifest_path)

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
            if item["name"] == "ctest.full_regression":
                required = (expected_tests or set()) - {
                    "closeout", "ctest.full_regression", "ctest.adversarial",
                }
                if expected_full_tests is not None:
                    validate_test_artifact(path, expected_names=expected_full_tests,
                                           exact_names=True)
                else:
                    validate_test_artifact(path, expected_names=required)
            elif item["name"] == "ctest.adversarial":
                required = {name for name in (expected_tests or set())
                            if name.startswith("adversarial.")}
                if expected_adversarial_tests is not None:
                    validate_test_artifact(path, expected_names=expected_adversarial_tests,
                                           exact_names=True, adversarial_only=True)
                else:
                    validate_test_artifact(path, expected_names=required,
                                           adversarial_only=True)
            else:
                validate_test_artifact(path, expected_name=item["name"])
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
            require(item["id"] in MUTATION_MAP, f"unknown mutation id: {item['id']}")
            validate_mutation_artifact(path, MUTATION_MAP[item["id"]],
                                       payload["commit"])
    if expected_mutations is not None:
        require(set(mutation_ids) == expected_mutations, "evidence mutation set is incomplete")

    validate_closeout_records(payload["closeout"], payload["commit"], evidence_root)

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
    require(decision["result"] == "pass",
            "evidence admission requires an independently validated pass decision")
    require(payload["rollback_tag"] == gate_tag(phase, gate),
            "passing evidence has wrong rollback tag")
    require(all(item["result"] == "pass" for item in tests), "passing evidence has failed tests")
    require(all(item["killed"] for item in mutations), "passing evidence has surviving mutations")
    validate_rollback_tag_binding(payload, require_gate_tag)
    return {
        "gate": gate, "tests": len(tests), "mutations": len(mutations),
        "measurements": len(measurements),
        "thresholds": locals().get("threshold_count", 0),
        "warnings": locals().get("warnings", []),
        "supplemental": locals().get("supplemental_result", {}),
        "decision": "pass",
    }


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
    mutant["gates"][0]["tag"] = "gate-v0.0.52-g16b"
    reject("phase-wrong-gate-tag", validate_phase_spec, mutant)
    for suffix in ("-corrective-0", "-corrective-01", "-corrective-x"):
        mutant = copy.deepcopy(phase)
        mutant["gates"][0]["tag"] = f"gate-v0.0.52-g16a{suffix}"
        reject(f"phase-invalid-corrective-tag{suffix}", validate_phase_spec, mutant)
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
    evidence_commit = git_output(["rev-parse", "HEAD"], "selftest HEAD")
    baseline_report = load_json(ROOT / phase["measurement"]["baseline_reports"]
                                ["FM-00"]["deterministic"]["path"])
    evidence_measurements = []
    for fixture_id, kind, report_kind in sorted(REQUIRED_MEASUREMENTS["G16a"]):
        if kind == "B0":
            measurement_commit = phase["freeze"]["commit"]
            measurement_source = baseline_report["build"]["source_tree_sha256"]
        else:
            measurement_commit = annotated_tag_commit(STAGE_TAGS[kind], kind) \
                if kind in STAGE_TAGS else evidence_commit
            measurement_source = source_tree_sha256(measurement_commit)
        evidence_measurements.append({
            "kind": kind, "fixture_id": fixture_id, "report_kind": report_kind,
            "path": f"evidence/{fixture_id}-{kind}-{report_kind}.json",
            "sha256": "0" * 64, "report_schema": "tc-frontend-memory-v1",
            "commit": measurement_commit, "source_tree_sha256": measurement_source,
            "binary_path": f"evidence/{fixture_id}-{kind}-{report_kind}.bin",
            "binary_sha256": "0" * 64,
        })
    evidence = {
        "schema": "tc-g16-evidence-v2", "gate": "G16a",
        "generated_at": "2026-12-20T00:00:00Z", "commit": evidence_commit,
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
            "source_tree_sha256": source_tree_sha256(evidence_commit),
            "candidate_binary_sha256": "0" * 64,
            "validator_sha256": file_sha256(Path(__file__)),
            "toolchain_manifest_path": "evidence/toolchain.json",
            "candidate_binary_path": "evidence/candidate.bin",
            "time_sampling": {
                "iterations": phase["metrics"]["time_policy"]["parameters"]["iterations"],
                "warmup_runs": 0,
                "candidate_report_sha256": "0" * 64,
                "baseline_report_sha256": "0" * 64,
            },
        },
        "fixtures": [
            {"id": item["id"], "source_bytes": item["source_bytes"],
             "sha256": item["sha256"]}
            for item in manifest["fixtures"] if item["id"] in {"FM-00", "FM-SMALL"}
        ],
        "measurements": evidence_measurements,
        "tests": [{"name": name, "result": "pass", "evidence": f"evidence/{name}.xml",
                   "sha256": "0" * 64}
                  for name in sorted(tests)],
        "adversarial_mutations": [
            {"id": name, "killed": True, "evidence": f"evidence/{name}.log",
             "sha256": "0" * 64}
            for name in sorted(mutations)
        ],
        "closeout": {
            "schema": "tc-g16-closeout-v1",
            "commit": evidence_commit,
            "records": [
                {"id": f"closeout:{index}", "status": "passed",
                 "evidence": {"log": f"evidence/closeout/{index}.log",
                              "log_sha256": "0" * 64}}
                for index in range(51)
            ],
        },
        "supplemental": {
            "stress": {
                "path": "evidence/stress.json", "sha256": "0" * 64,
                "measurements": [
                    {"fixture_id": fixture, "path": f"evidence/stress-{fixture}.json",
                     "sha256": "0" * 64}
                    for fixture in ("FM-00", "FM-14", "FM-15")
                ],
            },
            "reproducible": {
                "path": "evidence/reproducible.json", "sha256": "0" * 64,
                "reports": [
                    {"path": f"evidence/reproducible-{name}.json", "sha256": "0" * 64}
                    for name in ("a", "b")
                ],
            },
            "asan": {
                "log": "evidence/asan.log", "log_sha256": "0" * 64,
                "junit": "evidence/asan.xml", "junit_sha256": "0" * 64,
            },
        },
        "conditional_items": [],
        "artifacts": [{"path": "evidence/bundle.json", "sha256": "0" * 64}],
        "rollback_tag": gate_tag(phase, "G16a"),
        "decision": {"result": "pass", "reason": "selftest"},
    }
    validate_evidence(evidence, phase, tests, mutations, require_gate_tag=False)
    with mock.patch.object(sys.modules[__name__], "annotated_tag_commit",
                           return_value=evidence_commit):
        validate_rollback_tag_binding(evidence, require_gate_tag=True)
    with mock.patch.object(sys.modules[__name__], "annotated_tag_commit",
                           return_value="0" * 40):
        reject("evidence-rollback-tag-not-exact",
               lambda value: validate_rollback_tag_binding(value, require_gate_tag=True),
               evidence)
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
    mutant["rollback_tag"] = "gate-v0.0.52-g16a"
    reject("evidence-stale-rollback-tag", lambda value: validate_evidence(
        value, phase, tests, mutations, require_gate_tag=False), mutant)
    mutant = copy.deepcopy(evidence)
    mutant["generated_at"] = "2026-99-99T00:00:00Z"
    reject("evidence-timestamp", lambda value: validate_evidence(
        value, phase, tests, mutations), mutant)
    mutant = copy.deepcopy(evidence)
    mutant["tests"][0]["sha256"] = "bad"
    reject("evidence-test-hash", lambda value: validate_evidence(
        value, phase, tests, mutations), mutant)
    mutant = copy.deepcopy(evidence)
    mutant.pop("supplemental")
    reject("evidence-missing-supplemental", lambda value: validate_evidence(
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
    parser.add_argument("--build-dir", type=Path)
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
                expected_full = expected_adversarial = None
                if args.build_dir is not None:
                    registered = ctest_test_names(args.build_dir)
                    expected_full = registered - {"conformance.s10_long_branch"}
                    expected_adversarial = {name for name in registered
                                            if name.startswith("adversarial.")}
                result.update(validate_evidence(
                    evidence, phase, expected_tests, set(phase["adversarial_mutations"]),
                    args.evidence_root, args.phase_spec, args.manifest,
                    expected_full_tests=expected_full,
                    expected_adversarial_tests=expected_adversarial))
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
