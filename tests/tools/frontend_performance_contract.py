#!/usr/bin/env python3
"""Validate the 0.0.53 frontend-performance PhaseSpec and evidence."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import subprocess
import sys

import frontend_performance_fixtures as fixture_generator
import frontend_performance_boundary_fixtures as boundary_generator
import frontend_performance_model as operation_model

ROOT = Path(__file__).resolve().parents[2]
PHASE_SPEC = ROOT / "docs/plans/TC-PhaseSpec-0.0.53.json"
FIXTURE_MANIFEST = ROOT / "tests/fixtures/frontend_performance/manifest.json"
BOUNDARY_MANIFEST = ROOT / "tests/fixtures/frontend_performance/boundary/manifest.json"
SCHEMAS = {
    "phase_spec": ROOT / "docs/gates/schemas/frontend-performance-phase-spec.schema.json",
    "performance_report": ROOT / "docs/gates/schemas/frontend-performance-report.schema.json",
    "fixture_manifest": ROOT / "docs/gates/schemas/frontend-performance-fixture-manifest.schema.json",
    "boundary_manifest": ROOT / "docs/gates/schemas/frontend-performance-boundary-manifest.schema.json",
    "gate_evidence": ROOT / "docs/gates/schemas/g16c-evidence.schema.json",
}
PROFILES = {"w32", "w64", "aarch64-linux-user", "aarch64-baremetal",
            "arm32-baremetal", "riscv32-baremetal"}
PHASES = ("B0", "B1", "B2", "B3", "Bfc")
LOOKUPS = ("member", "field", "local", "ct_local", "function", "ct_value",
           "static", "label", "source_file")
INDEXES = ("sem_member", "sem_field", "sem_local", "ct_function", "ct_decl",
           "ct_local", "ir_function", "ir_static", "ir_label",
           "aot_source_file")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


class ContractError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractError(message)


def unique_object(pairs):
    value = {}
    for key, child in pairs:
        require(key not in value, f"duplicate JSON key {key!r}")
        value[key] = child
    return value


def reject_constant(value: str):
    raise ContractError(f"invalid JSON constant {value!r}")


def load_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"),
                           object_pairs_hook=unique_object,
                           parse_constant=reject_constant)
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


def safe_relative(value: object, label: str) -> str:
    require(isinstance(value, str) and value, f"{label} must be nonempty")
    require("\\" not in value and not Path(value).is_absolute() and
            ".." not in Path(value).parts, f"{label} must be normalized relative")
    return value


def file_sha256(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise ContractError(f"cannot hash {path}: {exc}") from exc


def fixture_hash(files: list[dict]) -> str:
    records = [{"path": item["path"], "role": item["role"],
                "bytes": item["bytes"], "sha256": item["sha256"]}
               for item in files]
    data = json.dumps(records, separators=(",", ":"), ensure_ascii=False).encode()
    return hashlib.sha256(data).hexdigest()


def validate_manifest(manifest: dict, fixture_dir: Path | None = None) -> dict:
    exact_fields(manifest, {"schema", "generator", "fixtures"}, "fixture manifest")
    require(manifest["schema"] == "tc-frontend-performance-fixtures-v1",
            "invalid fixture manifest schema")
    generated = fixture_generator.build_manifest()
    require(manifest == generated, "fixture manifest differs from real generated files")
    fixtures = {}
    for fixture in manifest["fixtures"]:
        fixture_id = fixture["id"]
        require(fixture_id not in fixtures, f"duplicate fixture {fixture_id}")
        fixtures[fixture_id] = fixture
        paths = [item["path"] for item in fixture["files"]]
        require(len(paths) == len(set(paths)), f"{fixture_id} has duplicate paths")
        require(sum(item["role"] == "root" for item in fixture["files"]) == 1,
                f"{fixture_id} must have one root")
        for item in fixture["files"]:
            safe_relative(item["path"], f"{fixture_id} path")
            uint64(item["bytes"], f"{fixture_id} bytes")
            sha256(item["sha256"], f"{fixture_id} file hash")
            if fixture_dir is not None:
                path = fixture_dir / item["path"]
                require(path.is_file() and not path.is_symlink(),
                        f"materialized fixture missing: {path}")
                data = path.read_bytes()
                require(len(data) == item["bytes"], f"fixture size mismatch: {path}")
                require(hashlib.sha256(data).hexdigest() == item["sha256"],
                        f"fixture hash mismatch: {path}")
    return fixtures


def validate_lookup_calls(value: object, label: str) -> dict:
    exact_fields(value, set(LOOKUPS), label)
    for name in LOOKUPS:
        uint64(value[name], f"{label}.{name}")
    return value


def validate_lookup_operations(value: object, label: str) -> dict:
    fields = {f"{name}_{suffix}" for name in LOOKUPS
              for suffix in ("probes", "comparisons", "direct_accesses")}
    fields |= {"index_inserts", "index_growths", "index_rehashes",
               "index_zero_slots", "total"}
    exact_fields(value, fields, label)
    total = 0
    for name in LOOKUPS:
        probes = uint64(value[f"{name}_probes"], f"{label}.{name}_probes")
        comparisons = uint64(value[f"{name}_comparisons"],
                             f"{label}.{name}_comparisons")
        direct = uint64(value[f"{name}_direct_accesses"],
                        f"{label}.{name}_direct_accesses")
        require(comparisons <= probes, f"{label}.{name} comparisons exceed probes")
        total += probes + comparisons + direct
    for key in ("index_inserts", "index_growths", "index_rehashes",
                "index_zero_slots"):
        total += uint64(value[key], f"{label}.{key}")
    require(value["total"] == total, f"{label}.total is inconsistent")
    return value


def validate_index_object(value: object, label: str, *, peak: bool = False) -> dict:
    fields = set(INDEXES) | ({"combined_peak"} if peak else {"total"})
    exact_fields(value, fields, label)
    total = 0
    for name in INDEXES:
        total += uint64(value[name], f"{label}.{name}")
    if peak:
        require(value["combined_peak"] == total, f"{label}.combined_peak is inconsistent")
    else:
        require(value["total"] == total, f"{label}.total is inconsistent")
    return value


def validate_build(value: object, report_kind: str) -> dict:
    fields = {"commit", "build_type", "clang_version", "host_arch", "host_bitness",
              "os", "profile", "checked", "optimization_level",
              "toolchain_manifest_sha256", "measurement_script_sha256",
              "binary_sha256", "source_tree_sha256", "worktree_dirty",
              "stats_build"}
    exact_fields(value, fields, "report.build")
    commit(value["commit"], "report.build.commit")
    require(value["build_type"] in {"Debug", "Release", "RelWithDebInfo", "MinSizeRel"},
            "invalid report build type")
    require(value["profile"] in PROFILES, "invalid report profile")
    require(value["host_bitness"] in {32, 64}, "invalid report host bitness")
    require(type(value["checked"]) is bool, "invalid checked flag")
    require(value["stats_build"] is (report_kind == "deterministic_core"),
            "report statistics build does not match report kind")
    require(type(value["worktree_dirty"]) is bool, "invalid worktree flag")
    require(re.fullmatch(r"O[0-3sgz]", value["optimization_level"]) is not None,
            "invalid optimization level")
    for key in ("clang_version", "host_arch", "os"):
        require(isinstance(value[key], str) and value[key], f"invalid build.{key}")
    for key in ("toolchain_manifest_sha256", "measurement_script_sha256",
                "binary_sha256", "source_tree_sha256"):
        sha256(value[key], f"report.build.{key}")
    return value


def validate_deterministic_sample(value: object, label: str) -> dict:
    fields = {"repeat_index", "lookup_calls", "lookup_operations",
              "index_allocations", "index_copied_bytes", "index_peak_bytes",
              "cli_arena_peak_bytes"}
    exact_fields(value, fields, label)
    require(type(value["repeat_index"]) is int and value["repeat_index"] >= 0,
            f"invalid {label}.repeat_index")
    validate_lookup_calls(value["lookup_calls"], f"{label}.lookup_calls")
    validate_lookup_operations(value["lookup_operations"],
                               f"{label}.lookup_operations")
    validate_index_object(value["index_allocations"],
                          f"{label}.index_allocations")
    validate_index_object(value["index_copied_bytes"],
                          f"{label}.index_copied_bytes")
    validate_index_object(value["index_peak_bytes"],
                          f"{label}.index_peak_bytes", peak=True)
    uint64(value["cli_arena_peak_bytes"], f"{label}.cli_arena_peak_bytes")
    return value


def validate_observational_sample(value: object, label: str) -> dict:
    fields = {"repeat_index", "process_peak_rss_bytes", "wall_time_ns",
              "user_time_ns", "system_time_ns"}
    exact_fields(value, fields, label)
    require(type(value["repeat_index"]) is int and value["repeat_index"] >= 0,
            f"invalid {label}.repeat_index")
    for key in fields - {"repeat_index"}:
        uint64(value[key], f"{label}.{key}")
    return value


def sample_payload(value: dict) -> dict:
    return {key: child for key, child in value.items() if key != "repeat_index"}


def validate_sampling(value: object, report_kind: str) -> dict:
    fields = {"warmup", "repeats", "samples"}
    if report_kind == "observational_full":
        fields.add("aggregate")
    exact_fields(value, fields, "report.sampling")
    require(type(value["warmup"]) is int and value["warmup"] >= 0,
            "invalid sampling warmup")
    require(type(value["repeats"]) is int and value["repeats"] >= 1,
            "invalid sampling repeats")
    samples = value["samples"]
    require(isinstance(samples, list) and len(samples) == value["repeats"],
            "raw sample count differs from repeats")
    for index, sample in enumerate(samples):
        if report_kind == "deterministic_core":
            validate_deterministic_sample(sample, f"sample[{index}]")
        else:
            validate_observational_sample(sample, f"sample[{index}]")
        require(sample["repeat_index"] == index,
                "repeat indices must be contiguous and zero-based")
    if report_kind == "deterministic_core":
        require(all(sample_payload(sample) == sample_payload(samples[0])
                    for sample in samples), "deterministic samples differ")
    else:
        aggregate = exact_fields(value["aggregate"],
                                 {"wall_time_ns", "user_time_ns", "system_time_ns",
                                  "process_peak_rss_bytes"},
                                 "observational aggregate")
        for key in ("wall_time_ns", "user_time_ns", "system_time_ns"):
            stat = exact_fields(aggregate[key], {"median", "cv"},
                                f"aggregate.{key}")
            uint64(stat["median"], f"aggregate.{key}.median")
            require(type(stat["cv"]) in {int, float} and stat["cv"] >= 0,
                    f"invalid aggregate.{key}.cv")
            values = [sample[key] for sample in samples]
            expected_median = int(statistics.median(values))
            mean = statistics.fmean(values)
            expected_cv = 0.0 if mean == 0 else statistics.pstdev(values) / mean
            require(stat["median"] == expected_median,
                    f"aggregate.{key}.median differs from raw samples")
            require(math.isclose(stat["cv"], expected_cv,
                                 rel_tol=1e-12, abs_tol=1e-12),
                    f"aggregate.{key}.cv differs from raw samples")
        rss = exact_fields(aggregate["process_peak_rss_bytes"], {"max"},
                           "aggregate.process_peak_rss_bytes")
        uint64(rss["max"], "aggregate.process_peak_rss_bytes.max")
        require(rss["max"] == max(sample["process_peak_rss_bytes"]
                                  for sample in samples),
                "aggregate RSS max differs from raw samples")
    return value


def validate_report(report: dict, fixtures: dict, manifest_hash: str) -> dict:
    base = {"schema", "report_kind", "phase", "fixture_id", "sources", "build",
            "fixture_manifest_sha256", "topology", "sampling"}
    deterministic = {"lookup_calls", "lookup_operations", "index_allocations",
                     "index_copied_bytes", "index_peak_bytes",
                     "cli_arena_peak_bytes"}
    observational = {"process_peak_rss_bytes", "wall_time_ns", "user_time_ns",
                     "system_time_ns"}
    require(isinstance(report, dict), "report must be an object")
    kind = report.get("report_kind")
    require(kind in {"deterministic_core", "observational_full"},
            "invalid report kind")
    exact_fields(report, base | (deterministic if kind == "deterministic_core"
                                 else observational), "report")
    require(report["schema"] == "tc-frontend-performance-v1",
            "invalid report schema")
    require(report["phase"] in PHASES, "invalid report phase")
    fixture_id = report["fixture_id"]
    require(fixture_id in fixtures, "report fixture is absent from manifest")
    fixture = fixtures[fixture_id]
    expected_sources = [{"display_path": item["path"], "bytes": item["bytes"],
                         "sha256": item["sha256"]} for item in fixture["files"]]
    require(report["sources"] == expected_sources, "report source set differs")
    validate_build(report["build"], kind)
    require(report["fixture_manifest_sha256"] == manifest_hash,
            "report fixture manifest hash differs")
    require(report["topology"] == fixture["topology"],
            "report topology differs from manifest")
    validate_sampling(report["sampling"], kind)
    if kind == "deterministic_core":
        first = report["sampling"]["samples"][0]
        for key in deterministic:
            require(report[key] == first[key], f"report.{key} differs from samples")
    else:
        for key in observational:
            uint64(report[key], f"report.{key}")
        aggregate = report["sampling"]["aggregate"]
        require(report["process_peak_rss_bytes"] ==
                aggregate["process_peak_rss_bytes"]["max"],
                "report RSS differs from aggregate")
        for key in ("wall_time_ns", "user_time_ns", "system_time_ns"):
            require(report[key] == aggregate[key]["median"],
                    f"report.{key} differs from aggregate")
    return report


def retained_index_model(members: int) -> dict:
    capacity = 0
    inserted = 0
    growths = 0
    rehashes = 0
    zero_slots = 0
    allocations = 0
    copied = 0
    peak = 0
    for _ in range(members):
        if capacity == 0 or members + 1 > capacity - capacity // 4:
            capacity = 16 if capacity == 0 else capacity * 2
            growths += 1
            rehashes += 1
            zero_slots += capacity
            allocations += 1
            copied += inserted * 4
            peak += capacity * 4
        inserted += 1
    return {"inserts": members, "growths": growths, "rehashes": rehashes,
            "zero_slots": zero_slots, "allocations": allocations,
            "copied": copied, "peak": peak}


def validate_b0_model(report: dict) -> dict:
    require(report["report_kind"] == "deterministic_core" and
            report["phase"] == "B0", "B0 model requires a deterministic B0 report")
    module_members = report["topology"]["module_members"]
    require(len(module_members) == len(report["sources"]),
            "B0 module member counts do not match source files")
    expected = {"inserts": 0, "growths": 0, "rehashes": 0, "zero_slots": 0,
                "allocations": 0, "copied": 0, "peak": 0}
    for members in module_members:
        model = retained_index_model(members)
        for key in expected:
            expected[key] += model[key]
    operations = report["lookup_operations"]
    require(operations["index_inserts"] == expected["inserts"],
            "B0 member index insert count differs from independent model")
    require(operations["index_growths"] == expected["growths"],
            "B0 member index growth count differs from independent model")
    require(operations["index_rehashes"] == expected["rehashes"],
            "B0 member index rehash count differs from independent model")
    require(operations["index_zero_slots"] == expected["zero_slots"],
            "B0 member index zero-slot count differs from independent model")
    allocations = report["index_allocations"]
    copied = report["index_copied_bytes"]
    peak = report["index_peak_bytes"]
    require(allocations["sem_member"] == expected["allocations"] and
            allocations["total"] == expected["allocations"],
            "B0 member index allocation count differs from independent model")
    require(copied["sem_member"] == expected["copied"] and
            copied["total"] == expected["copied"],
            "B0 member index copied bytes differ from independent model")
    require(peak["sem_member"] == expected["peak"] and
            peak["combined_peak"] == expected["peak"],
            "B0 member index peak bytes differ from independent model")
    for name in INDEXES[1:]:
        require(allocations[name] == 0 and copied[name] == 0 and peak[name] == 0,
                f"B0 unexpectedly reports unimplemented index {name}")
    return expected


HOTSPOTS = (
    ("src/frontend/sem.c", "find_struct_field", "TC_PERF_FIELD"),
    ("src/frontend/sem_import.c", "find_member", "TC_PERF_MEMBER"),
    ("src/frontend/sem_import.c", "find_retained_member", "TC_PERF_MEMBER"),
    ("src/frontend/sem_import.c", "lookup_local", "TC_PERF_LOCAL"),
    ("src/frontend/sem_flow.c", "local_slot", "TC_PERF_LOCAL"),
    ("src/frontend/sem.c", "find_label_index", "TC_PERF_LABEL"),
    ("src/frontend/sem_flow.c", "value_member_at", "TC_PERF_MEMBER"),
    ("src/frontend/sem_import.c", "check_import_name_conflicts", "TC_PERF_MEMBER"),
    ("src/frontend/sem_import.c", "body_has_local_named", "TC_PERF_LOCAL"),
    ("src/frontend/sem.c", "tc_analysis_find_func", "TC_PERF_FUNCTION"),
    ("src/frontend/ct.c", "ct_find_local_entry", "TC_PERF_CT_LOCAL"),
    ("src/frontend/ct.c", "value_member", "TC_PERF_CT_VALUE"),
    ("src/frontend/ct.c", "func_member_index", "TC_PERF_FUNCTION"),
    ("src/frontend/ct.c", "tc_ct_module_value", "TC_PERF_CT_VALUE"),
    ("src/frontend/ct.c", "tc_ct_local_value", "TC_PERF_CT_LOCAL"),
    ("src/frontend/ct.c", "tc_ct_decl_is_static", "TC_PERF_CT_VALUE"),
    ("src/frontend/irgen.c", "static_object_for", "TC_PERF_STATIC"),
    ("src/frontend/irgen.c", "func_id_for", "TC_PERF_FUNCTION"),
    ("src/frontend/irgen_lower.c", "find_local", "TC_PERF_LOCAL"),
    ("src/frontend/irgen_lower.c", "label_index_of", "TC_PERF_LABEL"),
    ("src/backend/common/source_files.c", "tc_source_files_find_or_add",
     "TC_PERF_SOURCE_FILE"),
    ("src/backend/aarch64/emit.c", "a64_source_file_index",
     "tc_source_files_find_or_add"),
    ("src/backend/arm32/emit.c", "arm32_source_file_index",
     "tc_source_files_find_or_add"),
    ("src/backend/riscv32/emit.c", "riscv32_source_file_index",
     "tc_source_files_find_or_add"),
)


def validate_hotspot_text(sources: dict[str, str]) -> None:
    for path, symbol, counter in HOTSPOTS:
        require(path in sources, f"missing hotspot source {path}")
        text = sources[path]
        index = text.find(symbol)
        require(index >= 0, f"missing hotspot symbol {symbol} in {path}")
        window = text[index:index + 4000]
        require(counter in window, f"hotspot {symbol} is not wired to {counter}")
    for path, macro in (
        ("src/backend/aarch64/emit_internal.h", "TC_A64_MAX_SOURCE_FILES"),
        ("src/backend/arm32/emit_internal.h", "TC_ARM32_MAX_SOURCE_FILES"),
        ("src/backend/riscv32/emit_internal.h", "TC_RISCV32_MAX_SOURCE_FILES"),
    ):
        require(path in sources and macro not in sources[path],
                f"fixed source-file limit remains in {path}")
        require("TcSourceFiles source_files;" in sources[path],
                f"dynamic source-file table missing in {path}")


def validate_hotspots() -> None:
    paths = {item[0] for item in HOTSPOTS}
    paths |= {"src/backend/aarch64/emit_internal.h",
              "src/backend/arm32/emit_internal.h",
              "src/backend/riscv32/emit_internal.h"}
    sources = {path: (ROOT / path).read_text(encoding="utf-8") for path in paths}
    validate_hotspot_text(sources)


def validate_freeze_commit(value: str) -> None:
    commit(value, "freeze.commit")
    exists = subprocess.run(["git", "cat-file", "-e", f"{value}^{{commit}}"],
                            cwd=ROOT, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, check=False)
    require(exists.returncode == 0, f"freeze commit does not exist: {value}")
    ancestor = subprocess.run(["git", "merge-base", "--is-ancestor", value, "HEAD"],
                              cwd=ROOT, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, check=False)
    require(ancestor.returncode == 0, f"freeze commit is not an ancestor of HEAD: {value}")


def validate_threshold(value: object, fixtures: dict, label: str) -> dict:
    fields = {"metric", "fixture", "profile", "phase", "comparison", "value",
              "unit", "build_identity"}
    exact_fields(value, fields, label)
    allowed_metrics = {
        "frontend.member_lookup_operations", "frontend.field_lookup_operations",
        "frontend.local_lookup_operations", "frontend.ct_local_lookup_operations",
        "frontend.function_lookup_operations", "frontend.ct_value_lookup_operations",
        "frontend.static_lookup_operations", "frontend.label_lookup_operations",
        "frontend.source_file_lookup_operations", "frontend.index_build_operations",
        "frontend.index_allocations", "frontend.index_copied_bytes",
        "frontend.index_peak_bytes", "cli.arena_peak_bytes",
        "small_program.memory_regression_allowed", "process.maxrss_bytes",
        "compile.wall_ns",
    }
    require(value["metric"] in allowed_metrics, f"unknown metric in {label}")
    require(value["fixture"] is None or value["fixture"] in fixtures,
            f"unknown fixture in {label}")
    require(value["profile"] is None or value["profile"] in PROFILES,
            f"unknown profile in {label}")
    require(value["phase"] in PHASES, f"unknown phase in {label}")
    require(value["comparison"] in {"<=", ">=", "=="},
            f"invalid comparison in {label}")
    require(type(value["value"]) in {int, float, bool},
            f"empty or invalid threshold value in {label}")
    require(value["unit"] in {"operations", "bytes", "allocations", "percent",
                              "ns", "boolean"}, f"invalid unit in {label}")
    identity = exact_fields(value["build_identity"],
                            {"build_type", "stats_build",
                             "toolchain_manifest_sha256",
                             "measurement_script_sha256",
                             "fixture_manifest_sha256"}, f"{label}.build_identity")
    require(identity["build_type"] in {"Debug", "Release", "RelWithDebInfo",
                                       "MinSizeRel"}, f"invalid build type in {label}")
    require(type(identity["stats_build"]) is bool, f"invalid stats flag in {label}")
    for key in ("toolchain_manifest_sha256", "measurement_script_sha256",
                "fixture_manifest_sha256"):
        sha256(identity[key], f"{label}.build_identity.{key}")
    return value


THRESHOLD_EXPECTATIONS = {
    "member_lookup_operations_max": (
        "frontend.member_lookup_operations", "FP-CALL-40", "B2", "<=", "operations"),
    "field_lookup_operations_max": (
        "frontend.field_lookup_operations", "FP-STRUCT-40", "B2", "<=", "operations"),
    "local_lookup_operations_max": (
        "frontend.local_lookup_operations", "FP-CALL-40", "B1", "<=", "operations"),
    "ct_local_lookup_operations_max": (
        "frontend.ct_local_lookup_operations", "FP-CTLOCAL-40", "B2", "<=", "operations"),
    "function_lookup_operations_max": (
        "frontend.function_lookup_operations", "FP-CALL-40", "B2", "<=", "operations"),
    "ct_value_lookup_operations_max": (
        "frontend.ct_value_lookup_operations", "FP-TOP-40", "B2", "<=", "operations"),
    "static_lookup_operations_max": (
        "frontend.static_lookup_operations", "FP-TOP-40", "B2", "<=", "operations"),
    "label_lookup_operations_max": (
        "frontend.label_lookup_operations", "FP-SWITCH-40", "B2", "<=", "operations"),
    "source_file_lookup_operations_max": (
        "frontend.source_file_lookup_operations", "FP-IMPORT-256", "B3", "<=", "operations"),
    "index_build_operations_max": (
        "frontend.index_build_operations", "FP-CALL-40", "B2", "<=", "operations"),
    "index_nallocations_max": (
        "frontend.index_allocations", "FP-CALL-40", "B2", "<=", "allocations"),
    "index_copied_bytes_max": (
        "frontend.index_copied_bytes", "FP-CALL-40", "B2", "<=", "bytes"),
    "index_peak_bytes_max": (
        "frontend.index_peak_bytes", "FP-CALL-40", "B2", "<=", "bytes"),
    "small_program_memory_regression_allowed": (
        "small_program.memory_regression_allowed", "FP-SMALL", "Bfc", "==", "boolean"),
    "small_program_memory_peak_bytes_max": (
        "cli.arena_peak_bytes", "FP-SMALL", "Bfc", "<=", "bytes"),
}


def validate_phase_spec(payload: dict, fixtures: dict,
                        manifest_hash: str) -> dict:
    fields = {"schema", "version", "status", "freeze", "gates", "product_outcome",
              "minimal_vertical_slice", "scope", "non_goals", "capability_matrix",
              "inputs", "outputs", "evidence_schemas", "acceptance_commands",
              "milestones", "metrics", "fixtures", "acceptance_criteria", "oracles",
              "adversarial_mutations", "compatibility", "rollback",
              "conditional_items", "measurement"}
    exact_fields(payload, fields, "PhaseSpec")
    require(payload["schema"] == "tc-frontend-performance-phase-spec-v1",
            "invalid PhaseSpec schema")
    require(payload["version"] == "0.0.53", "invalid PhaseSpec version")
    require(payload["status"] in {"draft", "frozen"}, "invalid PhaseSpec status")
    for key in ("product_outcome", "minimal_vertical_slice"):
        require(isinstance(payload[key], str) and payload[key], f"invalid {key}")
    for key in ("scope", "non_goals", "inputs", "outputs"):
        require(isinstance(payload[key], list) and payload[key] and
                all(isinstance(item, str) and item for item in payload[key]),
                f"invalid {key}")

    freeze = exact_fields(payload["freeze"],
                          {"frozen", "required_before_implementation", "commit", "note"},
                          "freeze")
    require(type(freeze["frozen"]) is bool and
            freeze["required_before_implementation"] is True,
            "invalid freeze flags")
    require(isinstance(freeze["note"], str) and freeze["note"], "invalid freeze note")
    if payload["status"] == "frozen":
        require(freeze["frozen"] is True, "frozen PhaseSpec must set freeze.frozen")
        validate_freeze_commit(freeze["commit"])
    else:
        require(freeze["frozen"] is False and freeze["commit"] is None,
                "draft PhaseSpec cannot bind a freeze commit")

    gates = payload["gates"]
    require(isinstance(gates, list) and len(gates) == 1, "G16c gate is required")
    gate = exact_fields(gates[0], {"id", "tag", "title", "depends_on",
                                   "product_outcome"}, "gate")
    require(gate["id"] == "G16c" and gate["depends_on"] == ["G16b"],
            "invalid gate dependency")
    require(re.fullmatch(r"gate-v0\.0\.53-g16c(?:-corrective-[1-9][0-9]*)?",
                         gate["tag"]) is not None, "invalid gate tag")

    matrix = exact_fields(payload["capability_matrix"], {
        "VM W32", "VM W64", "aarch64-linux-user", "aarch64-baremetal",
        "arm32-baremetal", "riscv32-baremetal", "host_performance_stats",
        "streaming_lexer"}, "capability_matrix")
    for key in ("VM W32", "VM W64", "aarch64-linux-user", "aarch64-baremetal",
                "arm32-baremetal", "riscv32-baremetal"):
        require(matrix[key] == "regression_required", f"invalid capability {key}")
    require(matrix["host_performance_stats"] == "private_probe_only" and
            matrix["streaming_lexer"] == "conditional", "invalid host/conditional capability")

    schemas = exact_fields(payload["evidence_schemas"],
                           {"phase_spec", "performance_report", "fixture_manifest",
                            "boundary_manifest", "gate_evidence"}, "evidence_schemas")
    for key, path in SCHEMAS.items():
        require(schemas[key] == path.relative_to(ROOT).as_posix(),
                f"wrong {key} schema path")
        require(path.is_file(), f"missing {key} schema")
        load_json(path)
    commands = exact_fields(payload["acceptance_commands"],
                            {"contract", "full_regression", "adversarial",
                             "closeout", "docs_cleanup"}, "acceptance_commands")
    require(all(isinstance(value, str) and value for value in commands.values()),
            "acceptance commands must be nonempty")

    milestones = payload["milestones"]
    require(isinstance(milestones, list) and
            [item.get("id") for item in milestones] == ["M0", "M1", "M2", "M3", "M4"],
            "milestone order drifted")
    for item in milestones:
        require(isinstance(item, dict) and {"id", "title", "outputs"} <= set(item),
                "invalid milestone")
        require(isinstance(item["outputs"], list) and item["outputs"],
                "invalid milestone outputs")
    require(milestones[0].get("product_behavior_change") is False,
            "M0 cannot change product behavior")

    metrics = exact_fields(payload["metrics"], {
        "definitions", "sampling", "time_policy", "candidate_thresholds",
        "threshold_metrics", "frozen_thresholds"}, "metrics")
    definitions = metrics["definitions"]
    require(isinstance(definitions, dict) and definitions and
            all(isinstance(value, str) and value for value in definitions.values()),
            "invalid metric definitions")
    sampling = exact_fields(metrics["sampling"], {
        "warmup_candidate", "default_repeats_candidate",
        "large_fixture_repeats_candidate", "large_fixture_bytes_threshold",
        "aggregates", "raw_samples_required", "stats_off_for_time",
        "stats_on_for_operations_and_memory", "measurement_key"}, "metrics.sampling")
    require(sampling["warmup_candidate"] == 1 and
            sampling["default_repeats_candidate"] == 5 and
            sampling["large_fixture_repeats_candidate"] == 3 and
            sampling["large_fixture_bytes_threshold"] == 2097152,
            "sampling candidates drifted")
    require(sampling["aggregates"] == ["median", "cv"] and
            sampling["raw_samples_required"] is True and
            sampling["stats_off_for_time"] is True and
            sampling["stats_on_for_operations_and_memory"] is True and
            sampling["measurement_key"] == ["phase", "fixture_id", "profile",
                                             "report_kind"],
            "sampling contract drifted")
    time_policy = exact_fields(metrics["time_policy"], {
        "mode", "review_band", "failure_band", "sampling", "deterministic_field",
        "parameters"}, "metrics.time_policy")
    require(time_policy["mode"] in {"observational", "dual_threshold"} and
            time_policy["deterministic_field"] is False, "invalid time policy")
    parameters = exact_fields(time_policy["parameters"], {
        "review_pct", "fail_pct", "absolute_floor_ns", "iterations",
        "tail_statistic"}, "time parameters")
    require(0 <= parameters["review_pct"] <= parameters["fail_pct"] <= 100 and
            parameters["iterations"] >= 1 and
            parameters["tail_statistic"] == "median", "invalid time parameters")
    uint64(parameters["absolute_floor_ns"], "time absolute floor")

    candidate_keys = {"member_lookup_operations_max", "field_lookup_operations_max",
                      "local_lookup_operations_max", "ct_local_lookup_operations_max",
                      "function_lookup_operations_max", "ct_value_lookup_operations_max",
                      "static_lookup_operations_max", "label_lookup_operations_max",
                      "source_file_lookup_operations_max", "index_build_operations_max",
                      "index_nallocations_max", "index_copied_bytes_max",
                      "index_peak_bytes_max", "small_program_memory_regression_allowed",
                      "small_program_memory_peak_bytes_max"}
    candidates = exact_fields(metrics["candidate_thresholds"], {"G16c"},
                              "candidate_thresholds")
    exact_fields(candidates["G16c"], candidate_keys, "candidate thresholds")
    threshold_metrics = metrics["threshold_metrics"]
    require(isinstance(threshold_metrics, dict), "threshold_metrics must be an object")
    frozen = exact_fields(metrics["frozen_thresholds"], {"G16c"},
                          "frozen_thresholds")
    if payload["status"] == "frozen":
        require(set(threshold_metrics) == candidate_keys,
                "frozen threshold metric map is incomplete")
        require(isinstance(frozen["G16c"], dict) and
                set(frozen["G16c"]) == candidate_keys,
                "frozen threshold set is incomplete")
        for key, item in threshold_metrics.items():
            validate_threshold(item, fixtures, f"threshold_metrics.{key}")
        for key, item in frozen["G16c"].items():
            validate_threshold(item, fixtures, f"frozen_thresholds.{key}")
            require(item == threshold_metrics[key],
                    "frozen threshold binding differs from threshold_metrics")
            require(item["value"] == candidates["G16c"][key],
                    "frozen threshold value differs from candidate")
            expected = THRESHOLD_EXPECTATIONS[key]
            require((item["metric"], item["fixture"], item["phase"],
                     item["comparison"], item["unit"]) == expected,
                    f"threshold binding drifted for {key}")
            require(item["profile"] == "aarch64-linux-user" and
                    item["build_identity"]["stats_build"] is True,
                    f"threshold profile/build drifted for {key}")
            require(item["build_identity"]["fixture_manifest_sha256"] == manifest_hash and
                    item["build_identity"]["measurement_script_sha256"] ==
                    file_sha256(ROOT / "tests/tools/frontend_performance_baseline.py"),
                    f"threshold identity drifted for {key}")
    else:
        require(frozen["G16c"] is None, "draft frozen thresholds must be null")

    phase_fixtures = payload["fixtures"]
    require(isinstance(phase_fixtures, list) and
            [item.get("id") for item in phase_fixtures] == list(fixtures),
            "PhaseSpec fixture set differs from manifest")
    for item in phase_fixtures:
        fixture = fixtures[item["id"]]
        require(item["generator"] == fixture_generator.GENERATOR_PATH,
                "fixture generator path drifted")
        if payload["status"] == "frozen":
            require(item["materialized"] is True and
                    item["source_bytes"] == fixture["source_bytes"] and
                    item["sha256"] == fixture["sha256"] and
                    item["files"] == [entry["path"] for entry in fixture["files"]] and
                    item["topology"] == fixture["topology"],
                    f"frozen fixture {item['id']} differs from manifest")

    criteria = payload["acceptance_criteria"]
    require(isinstance(criteria, list) and
            [item.get("id") for item in criteria] ==
            [f"G16c-AC{index:02d}" for index in range(1, 13)],
            "acceptance criteria drifted")
    for item in criteria:
        require(item.get("hard") is True and item.get("oracles") and item.get("tests"),
                "incomplete acceptance criterion")
    oracles = payload["oracles"]
    require(isinstance(oracles, list) and len(oracles) == 8 and
            {item.get("id") for item in oracles} ==
            {"OR-META-01", "OR-SCOPE-01", "OR-OPS-01", "OR-CT-01", "OR-IR-01",
             "OR-ART-01", "OR-FAIL-01", "OR-DET-01"}, "oracle set drifted")
    mutations = payload["adversarial_mutations"]
    require(isinstance(mutations, list) and len(mutations) == 16 and
            [item.get("id") for item in mutations] ==
            [f"G16c-MUT-{index:02d}" for index in range(1, 17)],
            "mutation set drifted")

    compatibility = exact_fields(payload["compatibility"], {
        "language_version", "contract_version", "public_abi_changed",
        "frozen_ir_shape_changed", "diagnostic_set_changed",
        "observable_regression_allowed"}, "compatibility")
    require(compatibility == {"language_version": "0.0.50",
                              "contract_version": "2",
                              "public_abi_changed": False,
                              "frozen_ir_shape_changed": False,
                              "diagnostic_set_changed": False,
                              "observable_regression_allowed": False},
            "compatibility contract drifted")
    rollback = exact_fields(payload["rollback"],
                            {"unit", "g16c", "release_train", "release_tag"},
                            "rollback")
    require(rollback["release_train"] == "R2" and
            rollback["release_tag"] == "v0.0.56", "rollback release drifted")
    conditional = payload["conditional_items"]
    require(isinstance(conditional, list) and len(conditional) == 1 and
            conditional[0].get("id") == "streaming_lexer" and
            conditional[0].get("counts_as_delivered_capability") is False,
            "conditional item drifted")

    measurement = exact_fields(payload["measurement"], {
        "stats_build", "report_kinds", "rss_policy", "b0_identity", "host_matrix",
        "fixture_manifest", "baseline_reports", "ci_memory_limit_bytes",
        "boundary_fixture_manifest", "measurement_key", "raw_samples_required",
        "required_phases"}, "measurement")
    require(measurement["stats_build"] == {"define": "TC_FRONTEND_MEMORY_STATS=1",
                                           "default_product": False},
            "stats build contract drifted")
    require(measurement["report_kinds"] == ["deterministic_core",
                                            "observational_full"] and
            measurement["rss_policy"] == "observational_only" and
            measurement["measurement_key"] == ["phase", "fixture_id", "profile",
                                                "report_kind"] and
            measurement["raw_samples_required"] is True and
            measurement["required_phases"] == ["B0", "B1", "B2", "B3", "Bfc"],
            "measurement contract drifted")
    require(set(measurement["b0_identity"]) == {
        "commit", "toolchain_manifest_sha256", "measurement_script_sha256",
        "fixture_manifest_sha256", "binary_sha256", "source_tree_sha256",
        "worktree_dirty"}, "B0 identity fields drifted")
    host = exact_fields(measurement["host_matrix"],
                        {"host_arch", "os", "bitness", "host_32_status"},
                        "host matrix")
    require(host["bitness"] == 64 and host["host_32_status"] == "not_verified",
            "invalid host matrix")
    uint64(measurement["ci_memory_limit_bytes"], "CI memory limit")
    manifest_ref = exact_fields(measurement["fixture_manifest"],
                                {"path", "sha256"}, "fixture manifest reference")
    require(manifest_ref["path"] == "tests/fixtures/frontend_performance/manifest.json",
            "fixture manifest path drifted")
    if payload["status"] == "frozen":
        require(manifest_ref["sha256"] == manifest_hash,
                "PhaseSpec fixture manifest hash drifted")
        boundary_ref = exact_fields(measurement["boundary_fixture_manifest"],
                                    {"path", "sha256"}, "boundary manifest reference")
        require(boundary_ref["path"] ==
                "tests/fixtures/frontend_performance/boundary/manifest.json",
                "boundary manifest path drifted")
        require(boundary_ref["sha256"] == file_sha256(BOUNDARY_MANIFEST),
                "PhaseSpec boundary manifest hash drifted")
        boundary_manifest = load_json(BOUNDARY_MANIFEST)
        boundary_generator.validate_manifest(boundary_manifest)
        boundary_kinds = {item["metadata"].get("boundary")
                          for item in boundary_manifest["fixtures"]}
        require({"empty", "single", "duplicate_member", "duplicate_field",
                 "duplicate_local", "duplicate_label", "visibility_before",
                 "visibility_initializer", "visibility_after",
                 "multi_module_same_name", "source_files", "hash_collision",
                 "hash_growth", "long_identifier", "sentinel"} <= boundary_kinds,
                "semantic-boundary coverage is incomplete")
        baselines = measurement["baseline_reports"]
        require(isinstance(baselines, dict) and baselines,
                "frozen PhaseSpec needs B0 baseline reports")
        require(set(baselines) == set(fixtures),
                "B0 baseline report set is incomplete")
        call40_ref = baselines["FP-CALL-40"]["deterministic"]
        call40_baseline = load_json(ROOT / call40_ref["path"])
        call40_files, _ = fixture_generator.generate_fixture("FP-CALL-40")
        local_model = operation_model.predict_local_operations(
            call40_files, call40_baseline["lookup_calls"]["local"])
        require(candidates["G16c"]["local_lookup_operations_max"] ==
                local_model["total_upper"],
                "local lookup threshold differs from the independent M1 model")
        frozen_identities = {}
        for fixture_id, pair in baselines.items():
            require(fixture_id in fixtures, "baseline fixture is absent from manifest")
            exact_fields(pair, {"deterministic", "observational"},
                         f"{fixture_id} baseline pair")
            for kind, expected_kind in (("deterministic", "deterministic_core"),
                                        ("observational", "observational_full")):
                ref = exact_fields(pair[kind], {"path", "sha256"},
                                   f"{fixture_id} {kind} baseline")
                safe_relative(ref["path"], f"{fixture_id} {kind} path")
                sha256(ref["sha256"], f"{fixture_id} {kind} hash")
                path = ROOT / ref["path"]
                require(path.is_file(), f"baseline report missing: {path}")
                require(file_sha256(path) == ref["sha256"],
                        f"baseline report hash drifted: {path}")
                report = validate_report(load_json(path), fixtures, manifest_hash)
                require(report["phase"] == "B0" and
                        report["fixture_id"] == fixture_id and
                        report["report_kind"] == expected_kind,
                        "baseline report identity mismatch")
                require(report["build"]["commit"] == freeze["commit"],
                        "baseline report commit differs from freeze commit")
                identity = {
                    key: (report["fixture_manifest_sha256"]
                          if key == "fixture_manifest_sha256"
                          else report["build"][key])
                    for key in measurement["b0_identity"]
                }
                if expected_kind not in frozen_identities:
                    frozen_identities[expected_kind] = identity
                else:
                    require(identity == frozen_identities[expected_kind],
                            f"baseline {expected_kind} identity differs from frozen B0 reports")
                require(report["build"]["worktree_dirty"] is False,
                        "frozen B0 identity must come from a clean worktree")
                require(report["build"]["measurement_script_sha256"] ==
                        file_sha256(ROOT / "tests/tools/frontend_performance_baseline.py"),
                        "baseline measurement script identity drifted")
                require(report["build"]["profile"] == "aarch64-linux-user",
                        "baseline report profile differs from frozen M0 profile")
                expected_repeats = 3 if fixtures[fixture_id]["source_bytes"] >= 2097152 \
                    else 5
                require(report["sampling"]["warmup"] == 1 and
                        report["sampling"]["repeats"] == expected_repeats,
                        "baseline sampling differs from frozen rules")
                if expected_kind == "deterministic_core":
                    validate_b0_model(report)
    return {"status": payload["status"], "fixtures": len(fixtures),
            "criteria": len(criteria)}


def zero_lookup_calls() -> dict:
    return {name: 0 for name in LOOKUPS}


def zero_lookup_operations() -> dict:
    value = {f"{name}_{suffix}": 0 for name in LOOKUPS
             for suffix in ("probes", "comparisons", "direct_accesses")}
    value.update({"index_inserts": 0, "index_growths": 0, "index_rehashes": 0,
                  "index_zero_slots": 0, "total": 0})
    return value


def zero_index_object(*, peak: bool = False) -> dict:
    value = {name: 0 for name in INDEXES}
    value["combined_peak" if peak else "total"] = 0
    return value


def synthetic_report(fixture: dict, manifest_hash: str) -> dict:
    sample = {"repeat_index": 0, "lookup_calls": zero_lookup_calls(),
              "lookup_operations": zero_lookup_operations(),
              "index_allocations": zero_index_object(),
              "index_copied_bytes": zero_index_object(),
              "index_peak_bytes": zero_index_object(peak=True),
              "cli_arena_peak_bytes": 0}
    return {
        "schema": "tc-frontend-performance-v1",
        "report_kind": "deterministic_core",
        "phase": "B0",
        "fixture_id": fixture["id"],
        "sources": [{"display_path": item["path"], "bytes": item["bytes"],
                     "sha256": item["sha256"]} for item in fixture["files"]],
        "build": {"commit": "0" * 40, "build_type": "Release",
                  "clang_version": "selftest", "host_arch": "selftest",
                  "host_bitness": 64, "os": "selftest",
                  "profile": "aarch64-linux-user", "checked": False,
                  "optimization_level": "O2",
                  "toolchain_manifest_sha256": "0" * 64,
                  "measurement_script_sha256": "0" * 64,
                  "binary_sha256": "0" * 64,
                  "source_tree_sha256": "0" * 64,
                  "worktree_dirty": False, "stats_build": True},
        "fixture_manifest_sha256": manifest_hash,
        "topology": fixture["topology"],
        "sampling": {"warmup": 0, "repeats": 1, "samples": [sample]},
        **{key: value for key, value in sample.items() if key != "repeat_index"},
    }


def apply_independent_model(report: dict) -> None:
    expected = {"inserts": 0, "growths": 0, "rehashes": 0, "zero_slots": 0,
                "allocations": 0, "copied": 0, "peak": 0}
    for members in report["topology"]["module_members"]:
        model = retained_index_model(members)
        for key in expected:
            expected[key] += model[key]
    report["lookup_operations"].update({
        "index_inserts": expected["inserts"],
        "index_growths": expected["growths"],
        "index_rehashes": expected["rehashes"],
        "index_zero_slots": expected["zero_slots"],
    })
    report["lookup_operations"]["total"] = sum(
        report["lookup_operations"][key]
        for key in report["lookup_operations"] if key != "total")
    report["index_allocations"]["sem_member"] = expected["allocations"]
    report["index_allocations"]["total"] = expected["allocations"]
    report["index_copied_bytes"]["sem_member"] = expected["copied"]
    report["index_copied_bytes"]["total"] = expected["copied"]
    report["index_peak_bytes"]["sem_member"] = expected["peak"]
    report["index_peak_bytes"]["combined_peak"] = expected["peak"]
    for key in ("lookup_operations", "index_allocations", "index_copied_bytes",
                "index_peak_bytes"):
        report["sampling"]["samples"][0][key] = copy.deepcopy(report[key])
        report[key] = copy.deepcopy(report["sampling"]["samples"][0][key])


def selftest() -> dict:
    manifest = load_json(FIXTURE_MANIFEST)
    fixtures = validate_manifest(manifest)
    manifest_hash = file_sha256(FIXTURE_MANIFEST)
    small = synthetic_report(fixtures["FP-SMALL"], manifest_hash)
    validate_report(small, fixtures, manifest_hash)
    validate_b0_model(small)
    modeled = synthetic_report(fixtures["FP-FUN-05"], manifest_hash)
    apply_independent_model(modeled)
    validate_report(modeled, fixtures, manifest_hash)
    validate_b0_model(modeled)

    negatives = 0

    def reject(label: str, operation) -> None:
        nonlocal negatives
        try:
            operation()
        except ContractError:
            negatives += 1
            return
        raise ContractError(f"selftest accepted {label}")

    mutant = copy.deepcopy(small)
    mutant["sources"][0]["sha256"] = "0" * 64
    reject("source hash drift", lambda: validate_report(mutant, fixtures, manifest_hash))
    mutant = copy.deepcopy(small)
    mutant["build"]["profile"] = "unknown-profile"
    reject("wrong profile", lambda: validate_report(mutant, fixtures, manifest_hash))
    mutant = copy.deepcopy(small)
    mutant["lookup_operations"]["total"] += 1
    reject("operation total drift", lambda: validate_report(mutant, fixtures,
                                                             manifest_hash))
    mutant = copy.deepcopy(small)
    mutant["sampling"]["repeats"] = 2
    mutant["sampling"]["samples"].append(copy.deepcopy(mutant["sampling"]["samples"][0]))
    reject("duplicate measurement", lambda: validate_report(mutant, fixtures,
                                                             manifest_hash))
    mutant = copy.deepcopy(modeled)
    mutant["lookup_operations"]["index_inserts"] += 1
    reject("independent model mismatch", lambda: validate_b0_model(mutant))

    observational = load_json(
        ROOT / "tests/fixtures/frontend_performance/b0/FP-SMALL-observational.json")
    mutant = copy.deepcopy(observational)
    mutant["sampling"]["aggregate"]["wall_time_ns"]["median"] += 1
    reject("observational aggregate drift",
           lambda: validate_report(mutant, fixtures, manifest_hash))

    threshold = {"metric": "frontend.member_lookup_operations", "fixture": "FP-SMALL",
                 "profile": "aarch64-linux-user", "phase": "B2",
                 "comparison": "<=", "value": 1, "unit": "operations",
                 "build_identity": {"build_type": "Release", "stats_build": True,
                                    "toolchain_manifest_sha256": "0" * 64,
                                    "measurement_script_sha256": "0" * 64,
                                    "fixture_manifest_sha256": manifest_hash}}
    validate_threshold(threshold, fixtures, "selftest threshold")
    mutant = copy.deepcopy(threshold)
    mutant["value"] = None
    reject("empty threshold", lambda: validate_threshold(mutant, fixtures,
                                                         "mutant threshold"))

    paths = {item[0] for item in HOTSPOTS}
    paths |= {"src/backend/aarch64/emit_internal.h",
              "src/backend/arm32/emit_internal.h",
              "src/backend/riscv32/emit_internal.h"}
    sources = {path: (ROOT / path).read_text(encoding="utf-8") for path in paths}
    validate_hotspot_text(sources)
    mutant_sources = dict(sources)
    first_path, _, first_counter = HOTSPOTS[0]
    mutant_sources[first_path] = mutant_sources[first_path].replace(first_counter, "")
    reject("missing hotspot counter", lambda: validate_hotspot_text(mutant_sources))

    validate_phase_spec(load_json(PHASE_SPEC), fixtures, manifest_hash)
    operation_model.selftest()
    validate_hotspots()
    return {"fixtures": len(fixtures), "negative_cases": negatives,
            "hotspots": len(HOTSPOTS)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--selftest", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--phase-spec", type=Path, default=PHASE_SPEC)
    parser.add_argument("--manifest", type=Path, default=FIXTURE_MANIFEST)
    parser.add_argument("--fixtures-dir", type=Path,
                        default=ROOT / ".tmp/frontend_performance")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            result = selftest()
        else:
            manifest = load_json(args.manifest)
            fixtures = validate_manifest(manifest, args.fixtures_dir)
            manifest_hash = file_sha256(args.manifest)
            if args.report is not None:
                report = validate_report(load_json(args.report), fixtures,
                                         manifest_hash)
                if report["phase"] == "B0" and \
                        report["report_kind"] == "deterministic_core":
                    validate_b0_model(report)
                result = {"report": str(args.report), "fixture": report["fixture_id"]}
            else:
                result = validate_phase_spec(load_json(args.phase_spec), fixtures,
                                             manifest_hash)
                validate_hotspots()
                result["hotspots"] = len(HOTSPOTS)
    except (ContractError, OSError, ValueError) as exc:
        print(f"frontend-performance contract: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
