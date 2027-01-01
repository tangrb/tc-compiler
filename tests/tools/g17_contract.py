#!/usr/bin/env python3
"""Validate draft/frozen G17 PhaseSpec v2/v3 and private contract schemas."""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
import acceptance  # noqa: E402
from tools import review_evidence_check  # noqa: E402

CASE_ID = "TC-G17-CONTRACT-0001"
PHASE_SPEC = ROOT / "docs" / "plans" / "TC-PhaseSpec-0.0.54.json"
SCHEMAS = {
    "phase_spec": ROOT / "docs" / "gates" / "schemas" / "g17-phase-spec.schema.json",
    "contracts": ROOT / "docs" / "gates" / "schemas" / "g17-contracts.schema.json",
    "gate_evidence": ROOT / "docs" / "gates" / "schemas" / "g17-evidence.schema.json",
}
LEGACY_SCHEMAS = {
    "phase_spec": ROOT / "docs/gates/schemas/g17-phase-spec-v2.schema.json",
    "contracts": ROOT / "docs/gates/schemas/g17-contracts-v2.schema.json",
    "gate_evidence": ROOT / "docs/gates/schemas/g17-evidence-v2.schema.json",
}
COMMIT_RE = re.compile(r"[0-9a-f]{40}\Z")
SCALAR_TYPES = {"bool", "int8", "int16", "int32", "int64", "uint8", "uint16",
                "uint32", "uint64", "usize", "isize", "float32", "float64"}
API_SUFFIXES = {
    "bool": "bool", "int8": "i8", "int16": "i16", "int32": "i32", "int64": "i64",
    "uint8": "u8", "uint16": "u16", "uint32": "u32", "uint64": "u64",
    "usize": "usize", "isize": "isize", "float32": "f32", "float64": "f64",
}
PROFILES = {"vm-w32", "vm-w64", "aarch64-linux-user", "aarch64-baremetal",
            "arm32-baremetal", "riscv32-baremetal"}


class G17ContractError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise G17ContractError(message)


def exact_fields(value: object, expected: set[str], label: str) -> dict:
    require(isinstance(value, dict), f"{label} must be an object")
    require(set(value) == expected, f"{label} has invalid fields")
    return value


def string_array(value: object, label: str) -> list[str]:
    require(isinstance(value, list) and bool(value), f"{label} must be a nonempty array")
    require(all(isinstance(item, str) and item for item in value),
            f"{label} must contain nonempty strings")
    return value


def load_json(path: Path) -> object:
    try:
        return acceptance.load_json_file(path)
    except acceptance.AcceptanceError as exc:
        raise G17ContractError(str(exc)) from exc


def validate_schemas() -> None:
    expected_ids = {
        "phase_spec": "urn:tc-compiler:g17-phase-spec:3",
        "contracts": "urn:tc-compiler:g17-contracts:3",
        "gate_evidence": "urn:tc-compiler:g17-evidence:3",
    }
    for name, path in SCHEMAS.items():
        payload = load_json(path)
        require(isinstance(payload, dict), f"{name} schema must be an object")
        require(payload.get("$schema") == "https://json-schema.org/draft/2020-12/schema",
                f"{name} schema draft drifted")
        require(payload.get("$id") == expected_ids[name], f"{name} schema id drifted")
    legacy_ids = {
        "phase_spec": "urn:tc-compiler:g17-phase-spec:2",
        "contracts": "urn:tc-compiler:g17-contracts:2",
        "gate_evidence": "urn:tc-compiler:g17-evidence:2",
    }
    for name, path in LEGACY_SCHEMAS.items():
        payload = load_json(path)
        require(isinstance(payload, dict), f"legacy {name} schema must be an object")
        require(payload.get("$id") == legacy_ids[name], f"legacy {name} schema id drifted")


def validate_phase_spec_schema(payload: object) -> None:
    require(isinstance(payload, dict), "PhaseSpec must be an object")
    schema_path = (LEGACY_SCHEMAS["phase_spec"]
                   if payload.get("schema") == "tc-g17-phase-spec-v2"
                   else SCHEMAS["phase_spec"])
    try:
        review_evidence_check.validate(payload, load_json(schema_path))
    except review_evidence_check.EvidenceError as exc:
        raise G17ContractError(f"PhaseSpec schema validation failed: {exc}") from exc


def validate_phase_spec(payload: object) -> dict:
    require(isinstance(payload, dict), "G17 PhaseSpec must be an object")
    schema_version = payload.get("schema")
    require(schema_version in {"tc-g17-phase-spec-v2", "tc-g17-phase-spec-v3"},
            "G17 PhaseSpec schema drifted")
    expected_fields = {
        "schema", "version", "status", "freeze", "gates", "product_outcome",
        "minimal_vertical_slice", "scope", "non_goals", "capability_matrix",
        "inputs", "outputs", "evidence_schemas", "acceptance_commands", "milestones",
        "module_paths", "enums", "diagnostics", "api", "registry", "metadata", "heap",
        "objects", "allocator", "compatibility",
        "rollback", "conditional_items", "oracles", "adversarial_mutations",
    }
    if schema_version == "tc-g17-phase-spec-v3":
        expected_fields.add("conditional_compilation")
    spec = exact_fields(payload, expected_fields, "G17 PhaseSpec")
    require(spec["version"] == "0.0.54", "G17 PhaseSpec version drifted")
    require(spec["status"] in {"draft", "frozen"}, "G17 PhaseSpec status is invalid")
    freeze = exact_fields(spec["freeze"], {"frozen", "required_before_implementation",
                                           "commit", "note"}, "freeze")
    require(freeze["required_before_implementation"] is True,
            "G17 freeze must be required before implementation")
    if spec["status"] == "frozen":
        require(freeze["frozen"] is True and isinstance(freeze["commit"], str) and
                COMMIT_RE.fullmatch(freeze["commit"]), "G17 freeze is not active")
    else:
        require(freeze["frozen"] is False and freeze["commit"] is None,
                "draft G17 PhaseSpec cannot have an active freeze")
    require(isinstance(freeze["note"], str) and freeze["note"], "G17 freeze note is empty")

    gates = spec["gates"]
    if schema_version == "tc-g17-phase-spec-v3":
        require(isinstance(gates, list) and len(gates) == 4, "G17 must declare four gates")
        expected_gates = {
            "G17a": ("gate-v0.0.54-g17a", ["G16c"]),
            "G17b": ("gate-v0.0.54-g17b", ["G16c"]),
            "G17c": ("gate-v0.0.54-g17c", ["G17a"]),
            "G17d": ("gate-v0.0.54-g17d", ["G17a", "G17c"]),
        }
        expected_order = ["G17a", "G17b", "G17c", "G17d"]
    else:
        require(isinstance(gates, list) and len(gates) == 3, "G17 must declare three gates")
        expected_gates = {
            "G17a": ("gate-v0.0.54-g17a", ["G16c"]),
            "G17b": ("gate-v0.0.54-g17b", ["G16c"]),
            "G17c": ("gate-v0.0.54-g17c", ["G17a"]),
        }
        expected_order = ["G17a", "G17b", "G17c"]
    require([gate.get("id") for gate in gates] == expected_order,
            "G17 gate order drifted")
    for gate in gates:
        exact_fields(gate, {"id", "tag", "title", "depends_on", "product_outcome",
                            "required_test_ids", "closeout_required"},
                     f"G17 gate {gate.get('id')}")
        tag, dependencies = expected_gates[gate["id"]]
        require((gate["tag"] == tag or
                 re.fullmatch(re.escape(tag) + r"-r[1-9][0-9]*", gate["tag"])) and
                gate["depends_on"] == dependencies,
                f"G17 gate {gate['id']} identity drifted")
        require(isinstance(gate["title"], str) and gate["title"],
                f"G17 gate {gate['id']} title is empty")
        require(isinstance(gate["product_outcome"], str) and gate["product_outcome"],
                f"G17 gate {gate['id']} outcome is empty")
        string_array(gate["required_test_ids"], f"G17 gate {gate['id']} tests")
        require(gate["closeout_required"] == 51,
                f"G17 gate {gate['id']} closeout count drifted")

    for key in ("scope", "non_goals", "inputs", "outputs"):
        string_array(spec[key], key)
    require(isinstance(spec["product_outcome"], str) and spec["product_outcome"],
            "product_outcome is empty")
    require(isinstance(spec["minimal_vertical_slice"], str) and spec["minimal_vertical_slice"],
            "minimal_vertical_slice is empty")

    capability_fields = {
        "module_paths", "enums", "typed_alloc_free", "generational_objects",
        "metadata_region", "checked_shadow",
        "VM W32", "VM W64", "aarch64-linux-user", "aarch64-baremetal",
        "arm32-baremetal", "riscv32-baremetal", "user_struct_generation", "realloc",
    }
    required_capabilities = {"module_paths", "enums", "typed_alloc_free",
                             "generational_objects", "metadata_region", "checked_shadow"}
    if schema_version == "tc-g17-phase-spec-v3":
        capability_fields.add("conditional_compilation")
        required_capabilities.add("conditional_compilation")
    capabilities = exact_fields(spec["capability_matrix"], capability_fields,
                                "capability_matrix")
    for key in required_capabilities:
        require(capabilities[key] == "required", f"{key} must be required")
    for profile in ("VM W32", "VM W64", "aarch64-linux-user", "aarch64-baremetal",
                    "arm32-baremetal", "riscv32-baremetal"):
        require(capabilities[profile] == "required", f"{profile} must be required")
    require(capabilities["user_struct_generation"] == "unsupported",
            "user struct generation must be unsupported")
    require(capabilities["realloc"] == "unsupported", "realloc must be unsupported")

    evidence = exact_fields(spec["evidence_schemas"], {"phase_spec", "contracts", "gate_evidence"},
                            "evidence_schemas")
    expected_paths = {
        "phase_spec": "docs/gates/schemas/g17-phase-spec.schema.json",
        "contracts": "docs/gates/schemas/g17-contracts.schema.json",
        "gate_evidence": "docs/gates/schemas/g17-evidence.schema.json",
    }
    for key, value in expected_paths.items():
        require(evidence[key] == value, f"{key} schema path drifted")
        require((ROOT / value).is_file(), f"{key} schema is missing")

    command_fields = {"contract", "g17a", "g17b", "g17c", "full_regression",
                      "adversarial", "closeout", "docs_cleanup"}
    if schema_version == "tc-g17-phase-spec-v3":
        command_fields.add("g17d")
    commands = exact_fields(spec["acceptance_commands"], command_fields,
                            "acceptance_commands")
    for key, value in commands.items():
        require(isinstance(value, str) and value, f"acceptance command {key} is empty")
    require("toolchain" in commands["contract"] and "g17_contract" in commands["contract"],
            "contract command does not select toolchain.g17_contract")

    milestones = spec["milestones"]
    if schema_version == "tc-g17-phase-spec-v3":
        require(isinstance(milestones, list) and len(milestones) == 7,
                "G17 must declare M0, M1a, M1b and M2-M5")
        expected_milestones = ["M0", "M1a", "M1b", "M2", "M3", "M4", "M5"]
    else:
        require(isinstance(milestones, list) and len(milestones) == 6,
                "G17 must declare M0, M1a, M1b and M2-M4")
        expected_milestones = ["M0", "M1a", "M1b", "M2", "M3", "M4"]
    require([item.get("id") for item in milestones] == expected_milestones,
            "G17 milestone order drifted")
    for item in milestones:
        exact_fields(item, {"id", "title", "depends_on", "product_behavior_change", "outputs"},
                     f"milestone {item.get('id')}")
        if item["id"] == "M0":
            require(item["depends_on"] == [], "M0 must not have dependencies")
        else:
            string_array(item["depends_on"], f"milestone {item['id']} dependencies")
        string_array(item["outputs"], f"milestone {item['id']} outputs")
        require(type(item["product_behavior_change"]) is bool,
                f"milestone {item['id']} behavior flag is invalid")
    dependencies = {item["id"]: item["depends_on"] for item in milestones}
    require(dependencies["M1a"] == ["M0"] and dependencies["M1b"] == ["M0"] and
            dependencies["M2"] == ["M1a"],
            "G17 milestone dependencies drifted")
    if schema_version == "tc-g17-phase-spec-v3":
        require(dependencies["M3"] == ["M2"] and dependencies["M4"] == ["M3"] and
                dependencies["M5"] == ["M4"],
                "G17d milestone dependencies drifted")
    else:
        require(dependencies["M3"] == ["M2"] and dependencies["M4"] == ["M3"],
                "G17c milestone dependencies drifted")

    module_paths = exact_fields(spec["module_paths"], {
        "grammar", "file_mapping", "package_identity", "source_roots",
        "dotted_import_search", "legacy_single_import_search", "single_component_std", "namespace",
        "module_instance_identity", "prefix_resolution", "cli_relative_to",
        "observed_candidate_failure", "stdlib_root_failure",
        "shared_prefix", "max_components", "reserved_roots", "stdlib_root",
        "root_filename_policy",
        "same_module_multiple_packages", "duplicate_package_path", "aliases",
        "selective_import", "wildcard_import", "reexport", "transitive_visibility",
    }, "module_paths")
    require(module_paths["grammar"] == "import IDENT { . IDENT }" and
            module_paths["file_mapping"] == "a.b -> <source-root>/a/b.tc" and
            module_paths["package_identity"] == "source_root_relative_path",
            "module path grammar drifted")
    require(module_paths["dotted_import_search"] == "source_roots_only" and
            module_paths["legacy_single_import_search"] ==
            ["importer_directory", "include_roots_in_order", "first_match"],
            "module search order drifted")
    require(module_paths["single_component_std"] == "private_stdlib_root_only",
            "single-component std import drifted")
    require(module_paths["module_instance_identity"] ==
            "canonical_parent_fd_plus_final_dirent" and
            module_paths["prefix_resolution"] == "longest_import_prefix" and
            module_paths["cli_relative_to"] == "caller_cwd_at_root_binding" and
            module_paths["observed_candidate_failure"] == "fail_closed_no_fallback" and
            module_paths["stdlib_root_failure"] == "toolchain_error",
            "module identity or resolution contract drifted")
    source_roots = exact_fields(module_paths["source_roots"], {
        "manifest_version", "manifest_field", "repeatable", "ordered", "default",
        "max_roots", "shared_budget_with_include", "cli_option", "missing_root",
        "non_directory", "no_manifest", "test_runner",
        "v1_manifest_default_source", "duplicate_default_roots",
    }, "source_roots")
    require(source_roots == {
        "manifest_version": 2, "manifest_field": "source", "repeatable": True,
        "ordered": True, "default": "src", "max_roots": 32,
        "shared_budget_with_include": True,
        "cli_option": "--source", "missing_root": "empty_candidate",
        "non_directory": "usage_error",
        "no_manifest": "root_parent_unless_cli_sources",
        "test_runner": "test_directory_last",
        "v1_manifest_default_source": "only_when_dotted_import",
        "duplicate_default_roots": "counted_separately",
    }, "source root contract drifted")
    require(module_paths["namespace"] == "full_dotted_path" and
            module_paths["shared_prefix"] is True and
            module_paths["max_components"] == 256 and
            module_paths["reserved_roots"] == ["std"] and
            module_paths["stdlib_root"] == "private_read_only" and
            module_paths["root_filename_policy"] ==
            "non_ident_root_allowed_without_package_path",
            "module namespace contract drifted")
    require(module_paths["same_module_multiple_packages"] == "usage_error" and
            module_paths["duplicate_package_path"] == "first_source_root_wins",
            "package identity contract drifted")
    for key in ("aliases", "selective_import", "wildcard_import", "reexport",
                "transitive_visibility"):
        require(module_paths[key] is False, f"module path {key} must be false")

    enums = exact_fields(spec["enums"], {
        "syntax", "underlying_types", "min_variants", "unique_variant_names",
        "unique_values", "default_start", "scoped_variants", "implicit_conversion",
        "representation", "explicit_value_visibility", "explicit_value_evaluation",
        "explicit_value_literal_typing", "explicit_value_evaluation_failure",
        "explicit_value_range_failure",
        "integer_to_enum", "enum_to_integer_cast", "arithmetic", "bit_operations",
        "trunc", "bitcast", "core_io", "switch", "switch_semantics",
        "exhaustive_switch_required",
        "lowering", "abi",
    }, "enums")
    require(enums["underlying_types"] ==
            ["int8", "uint8", "int16", "uint16", "int32", "uint32", "int64", "uint64"],
            "enum underlying types drifted")
    require(enums["min_variants"] == 1 and enums["unique_variant_names"] is True and
            enums["unique_values"] is True and enums["default_start"] == 0 and
            enums["scoped_variants"] is True, "enum value contract drifted")
    require(enums["representation"] == "all_underlying_bit_patterns" and
            enums["explicit_value_visibility"] == "previous_same_enum_variants_and_imported_public_consts" and
            enums["explicit_value_evaluation"] == "ct_source_order" and
            enums["explicit_value_literal_typing"] == "underlying_type_category_and_sign_then_ct_range_check" and
            enums["explicit_value_evaluation_failure"] == "TC_CE_CONST_*" and
            enums["explicit_value_range_failure"] == "TC_CE_ENUM_VALUE_RANGE",
            "enum representation or explicit-value contract drifted")
    for key in ("implicit_conversion", "integer_to_enum", "arithmetic",
                "bit_operations", "trunc", "bitcast", "core_io",
                "exhaustive_switch_required"):
        require(enums[key] is False, f"enum {key} must be false")
    require(enums["enum_to_integer_cast"] is True and enums["switch"] is True,
            "enum supported operations drifted")
    require(enums["switch_semantics"] == "underlying_integer_value",
            "enum switch semantics drifted")
    require(enums["lowering"] == "semantic_nominal_ir_underlying_integer" and
            enums["abi"] == "underlying_integer", "enum lowering drifted")

    diagnostics = exact_fields(spec["diagnostics"], {
        "previous_total", "added", "ce_count", "re_count", "total",
        "enum_value_range_stage",
    }, "diagnostics")
    expected_diagnostics = {
        "previous_total": 87,
        "added": ["TC_CE_EMPTY_ENUM", "TC_CE_DUPLICATE_ENUMERATOR",
                  "TC_CE_ENUM_UNDERLYING_TYPE", "TC_CE_ENUM_VALUE_RANGE"],
        "ce_count": 76, "re_count": 15, "total": 91,
        "enum_value_range_stage": "CT",
    }
    if schema_version == "tc-g17-phase-spec-v3":
        expected_diagnostics["added"].extend([
            "TC_CE_COND_DIRECTIVE", "TC_CE_COND_EXPRESSION",
            "TC_CE_COND_UNKNOWN_NAME", "TC_CE_COND_DEPTH",
        ])
        expected_diagnostics["ce_count"] = 80
        expected_diagnostics["total"] = 95
    require(diagnostics == expected_diagnostics, "diagnostic set drifted")

    api = exact_fields(spec["api"], {
        "module", "api_version", "supported_scalar_types", "api_suffixes", "function_template",
        "stdlib_structs",
        "user_structs", "zero_initialize", "oom_result", "free_nullptr",
        "invalid_free", "double_free", "zero_count", "size_overflow",
        "trap_source_location",
    }, "api")
    require(api["module"] == "std.mem" and api["api_version"] == 1,
            "stdlib API identity drifted")
    require(isinstance(api["supported_scalar_types"], list) and
            set(api["supported_scalar_types"]) == SCALAR_TYPES and
            len(api["supported_scalar_types"]) == len(SCALAR_TYPES),
            "supported scalar types drifted")
    require(api["api_suffixes"] == API_SUFFIXES, "stdlib API suffix mapping drifted")
    require(api["stdlib_structs"] == {
        "stdlib_node": {"alloc": "alloc_stdlib_node", "free": "free_stdlib_node"},
    }, "stdlib struct API drifted")
    require(api["user_structs"] == "unsupported" and api["zero_initialize"] is True,
            "API allocation policy drifted")
    require(api["oom_result"] == "nullptr" and api["free_nullptr"] == "no-op",
            "API result policy drifted")
    for key in ("invalid_free", "zero_count", "size_overflow"):
        require(api[key] == "TC_RE_TRAP", f"API {key} policy drifted")
    require(api["trap_source_location"] == "library_call_site",
            "API trap source location drifted")
    require(api["double_free"] == {
        "address_not_reused": "TC_RE_TRAP",
        "address_reused": "current_occupant",
    }, "double-free policy drifted")

    registry = exact_fields(spec["registry"], {"revision", "typed_intrinsic", "reserved"},
                            "registry")
    require(registry["revision"] == 1, "registry revision drifted")
    intrinsic = exact_fields(registry["typed_intrinsic"], {"name", "params", "result"},
                             "typed intrinsic")
    require(intrinsic["name"] == "TC_INTR_RT_HEAP_ALLOC_TYPED" and
            intrinsic["params"] == ["usize", "usize", "uint32"] and
            intrinsic["result"] == "usize", "typed intrinsic signature drifted")
    require(registry["reserved"] == ["TC_INTR_RT_HEAP_ALLOC", "TC_INTR_RT_HEAP_FREE"],
            "reserved intrinsic set drifted")

    metadata = exact_fields(spec["metadata"], {
        "schema_version", "alignment", "shadow_bits_per_byte", "profiles", "reset",
    }, "metadata")
    require(metadata["schema_version"] == 1 and metadata["alignment"] == 16 and
            metadata["shadow_bits_per_byte"] == 2, "metadata constants drifted")
    require(set(metadata["profiles"]) == PROFILES, "metadata profile set drifted")
    for profile, budget in metadata["profiles"].items():
        exact_fields(budget, {"capacity_bytes", "max_objects", "max_free_blocks"},
                     f"metadata budget {profile}")
        require(all(type(budget[key]) is int and budget[key] > 0
                    for key in ("capacity_bytes", "max_objects", "max_free_blocks")),
                f"metadata budget {profile} is invalid")
        require(budget["max_free_blocks"] == 2 * budget["max_objects"] + 1,
                f"metadata free-block bound {profile} is inconsistent")
    require(isinstance(metadata["reset"], str) and metadata["reset"],
            "metadata reset policy is empty")

    heap = exact_fields(spec["heap"], {
        "alignment", "min_block_bytes", "boundary_tag_location", "profiles",
        "oom_result", "resource_exhaustion",
    }, "heap")
    require(heap["alignment"] == 16 and heap["min_block_bytes"] == 16 and
            heap["boundary_tag_location"] == "metadata" and
            heap["oom_result"] == "nullptr" and
            heap["resource_exhaustion"] == "TC_RE_TRAP",
            "heap policy drifted")
    require(set(heap["profiles"]) == PROFILES, "heap profile set drifted")
    for profile, budget in heap["profiles"].items():
        exact_fields(budget, {"capacity_bytes", "metadata_capacity_bytes",
                              "max_objects", "max_free_blocks",
                              "object_table_hash_slots", "shadow_bytes"},
                     f"heap budget {profile}")
        require(all(type(budget[key]) is int and budget[key] > 0
                    for key in budget), f"heap budget {profile} is invalid")
        require(budget["capacity_bytes"] % 16 == 0 and
                budget["shadow_bytes"] == (budget["capacity_bytes"] + 3) // 4,
                f"heap geometry {profile} is inconsistent")
        require(budget["max_free_blocks"] == 2 * budget["max_objects"] + 1 and
                budget["object_table_hash_slots"] >= 2 * budget["max_objects"],
                f"heap table bounds {profile} are inconsistent")
        require(budget["metadata_capacity_bytes"] ==
                metadata["profiles"][profile]["capacity_bytes"],
                f"heap/metadata capacity {profile} drifted")
        require(budget["max_objects"] == metadata["profiles"][profile]["max_objects"] and
                budget["max_free_blocks"] ==
                metadata["profiles"][profile]["max_free_blocks"],
                f"heap/metadata object bounds {profile} drifted")

    objects = exact_fields(spec["objects"], {
        "object_id_bits", "slot_id_bits", "generation_bits", "initial_id",
        "initial_slot_id", "initial_generation", "slot_allocation", "slot_reset",
        "exhaustion", "lookup", "field_subobjects",
        "access_type_match", "type_matched_operations", "checked_access_failure",
        "public_pointer_provenance",
    }, "objects")
    require(objects["object_id_bits"] == 32 and objects["slot_id_bits"] == 16 and
            objects["generation_bits"] == 16 and
            objects["initial_id"] == 1 and objects["initial_slot_id"] == 1 and
            objects["initial_generation"] == 1 and
            objects["slot_allocation"] == "lowest_free_slot" and
            objects["slot_reset"] == "restart_at_1",
            "object handle constants drifted")
    require(objects["exhaustion"] == "TC_RE_TRAP", "object exhaustion policy drifted")
    require(objects["access_type_match"] is True and
            objects["type_matched_operations"] ==
            ["load", "store", "memmove", "ptradd", "ptrsub"] and
            objects["checked_access_failure"] == "TC_RE_ADDR_UNAVAILABLE",
            "pointer access type-match contract drifted")
    require(objects["public_pointer_provenance"] is False,
            "public pointer provenance must remain disabled")

    allocator = exact_fields(spec["allocator"], {
        "policy", "split", "coalesce", "alignment", "min_block_bytes",
        "boundary_tag_location", "address_observability",
    }, "allocator")
    require(allocator["policy"] == "address-ordered boundary-tag first-fit" and
            allocator["split"] is True and allocator["alignment"] == 16 and
            allocator["min_block_bytes"] == 16 and
            allocator["boundary_tag_location"] == "metadata",
            "allocator policy drifted")

    compatibility = exact_fields(spec["compatibility"], {
        "language_version", "contract_version", "core_syntax_changed", "source_opcodes_changed",
        "diagnostics_changed", "public_abi_changed", "frozen_ir_shape_changed",
    }, "compatibility")
    require(compatibility == {"language_version": "0.0.54", "contract_version": 3,
                              "core_syntax_changed": True, "source_opcodes_changed": False,
                              "diagnostics_changed": True, "public_abi_changed": False,
                              "frozen_ir_shape_changed": False},
            "G17 compatibility boundary drifted")

    rollback_fields = {"unit", "g17a", "g17b", "g17c", "release_train", "release_tag"}
    if schema_version == "tc-g17-phase-spec-v3":
        rollback_fields.add("g17d")
    rollback = exact_fields(spec["rollback"], rollback_fields, "rollback")
    require(rollback["release_train"] == "R2" and rollback["release_tag"] == "v0.0.56",
            "G17 release train drifted")
    require(spec["conditional_items"] == [], "G17 conditional items must be empty")

    gate_ids = {"G17a", "G17b", "G17c"}
    oracle_count = 12
    mutation_count = 18
    if schema_version == "tc-g17-phase-spec-v3":
        gate_ids.add("G17d")
        oracle_count = 16
        mutation_count = 24
    oracles = spec["oracles"]
    require(isinstance(oracles, list) and len(oracles) == oracle_count,
            f"G17 must declare {oracle_count} Oracles")
    require([item.get("id") for item in oracles] ==
            [f"G17-OR-{index:02d}" for index in range(1, oracle_count + 1)],
            "G17 Oracle set drifted")
    for item in oracles:
        exact_fields(item, {"id", "kind", "description", "gates"}, f"Oracle {item['id']}")
        require(set(item["gates"]) <= gate_ids and item["gates"],
                f"Oracle {item['id']} gate applicability is invalid")
    mutations = spec["adversarial_mutations"]
    require(isinstance(mutations, list) and len(mutations) == mutation_count,
            f"G17 must declare {mutation_count} mutations")
    require([item.get("id") for item in mutations] ==
            [f"G17-MUT-{index:02d}" for index in range(1, mutation_count + 1)],
            "G17 mutation set drifted")
    for item in mutations:
        exact_fields(item, {"id", "target", "expected_failure", "gates"},
                     f"mutation {item['id']}")
        require(set(item["gates"]) <= gate_ids and item["gates"],
                f"mutation {item['id']} gate applicability is invalid")
    if schema_version == "tc-g17-phase-spec-v3":
        conditional = exact_fields(spec["conditional_compilation"], {
            "schema_version", "directives", "condition_grammar", "operators",
            "defined_form", "environment", "selection", "limits", "diagnostics",
        }, "conditional_compilation")
        require(conditional["schema_version"] == 1 and
                conditional["directives"] == ["#if", "#else-if", "#else", "#end"] and
                conditional["operators"] == ["not", "and", "or"] and
                conditional["defined_form"] == "defined(IDENT)",
                "conditional compilation grammar drifted")
        environment = exact_fields(conditional["environment"], {
            "model", "builtin_names", "external_names", "external_order",
            "external_duplicates", "reserved_prefix", "scope", "host_state",
        }, "conditional environment")
        require(environment == {
            "model": "set_membership",
            "builtin_names": ["TC_W32", "TC_W64", "TC_STATIC", "TC_VM", "TC_AOT", "TC_AARCH64",
                              "TC_ARM32", "TC_RISCV32", "TC_LINUX_USER", "TC_BAREMETAL",
                              "TC_CHECKED", "TC_UNCHECKED"],
            "external_names": "explicit_compilation_request_set",
            "external_order": "irrelevant", "external_duplicates": "idempotent",
            "reserved_prefix": "TC_", "scope": "whole_compilation", "host_state": False,
        }, "conditional environment drifted")
        selection = exact_fields(conditional["selection"], {
            "stage", "mode", "before_module_discovery", "conditional_imports",
            "inactive_branch", "condition_name_resolution", "condition_evaluation",
            "raw_asm_body", "preserve_source_spans",
        }, "conditional selection")
        require(selection == {
            "stage": "LEX/SYN", "mode": "token_mask",
            "before_module_discovery": True, "conditional_imports": "selected_only",
            "inactive_branch": "structure_and_condition_syntax_only",
            "condition_name_resolution": "evaluated_conditions_only",
            "condition_evaluation": "source_order_until_first_true",
            "raw_asm_body": "opaque", "preserve_source_spans": True,
        }, "conditional selection drifted")
        require(conditional["limits"] == {"max_group_depth": 64,
                                           "max_expression_depth": 64} and
                conditional["diagnostics"] == [
                    "TC_CE_COND_DIRECTIVE", "TC_CE_COND_EXPRESSION",
                    "TC_CE_COND_UNKNOWN_NAME", "TC_CE_COND_DEPTH",
                ], "conditional limits or diagnostics drifted")
    return spec


def selftest() -> int:
    validate_schemas()
    base = load_json(PHASE_SPEC)
    validate_phase_spec_schema(base)
    validate_phase_spec(base)
    mutants: list[tuple[str, object]] = []
    value = copy.deepcopy(base)
    value["version"] = "0.0.55"
    mutants.append(("version", value))
    value = copy.deepcopy(base)
    value["gates"][0]["tag"] = "gate-v0.0.54-g17c"
    mutants.append(("gate-tag", value))
    value = copy.deepcopy(base)
    value["gates"] = value["gates"][:-1]
    mutants.append(("gate-set", value))
    value = copy.deepcopy(base)
    value["capability_matrix"]["VM W32"] = "unsupported"
    mutants.append(("capability", value))
    value = copy.deepcopy(base)
    value["module_paths"]["max_components"] = 128
    mutants.append(("module-path-limit", value))
    value = copy.deepcopy(base)
    value["module_paths"]["module_instance_identity"] = "device_inode"
    mutants.append(("module-instance-identity", value))
    value = copy.deepcopy(base)
    value["module_paths"]["prefix_resolution"] = "first_import_prefix"
    mutants.append(("import-prefix-resolution", value))
    value = copy.deepcopy(base)
    value["module_paths"]["observed_candidate_failure"] = "fallback_to_next_root"
    mutants.append(("module-candidate-fallback", value))
    value = copy.deepcopy(base)
    value["module_paths"]["source_roots"]["manifest_version"] = 1
    mutants.append(("source-root-version", value))
    value = copy.deepcopy(base)
    value["module_paths"]["dotted_import_search"] = "importer_directory_first"
    mutants.append(("dotted-import-search", value))
    value = copy.deepcopy(base)
    value["module_paths"]["single_component_std"] = "legacy_search"
    mutants.append(("single-component-std", value))
    value = copy.deepcopy(base)
    value["module_paths"]["source_roots"]["v1_manifest_default_source"] = "always"
    mutants.append(("v1-manifest-source-root", value))
    value = copy.deepcopy(base)
    value["enums"]["integer_to_enum"] = True
    mutants.append(("enum-conversion", value))
    value = copy.deepcopy(base)
    value["enums"]["representation"] = "declared_variants_only"
    mutants.append(("enum-representation", value))
    value = copy.deepcopy(base)
    value["enums"]["explicit_value_visibility"] = "all_variants"
    mutants.append(("enum-explicit-value-visibility", value))
    value = copy.deepcopy(base)
    value["enums"]["explicit_value_literal_typing"] = "underlying_type_sem_range"
    mutants.append(("enum-explicit-value-literal-typing", value))
    value = copy.deepcopy(base)
    value["enums"]["explicit_value_evaluation_failure"] = "TC_CE_ENUM_VALUE_RANGE"
    mutants.append(("enum-explicit-value-evaluation-failure", value))
    value = copy.deepcopy(base)
    value["enums"]["explicit_value_range_failure"] = "TC_CE_CONST_*"
    mutants.append(("enum-explicit-value-range-failure", value))
    value = copy.deepcopy(base)
    value["diagnostics"]["total"] = 87
    mutants.append(("diagnostic-count", value))
    value = copy.deepcopy(base)
    value["diagnostics"]["enum_value_range_stage"] = "SEM"
    mutants.append(("enum-value-range-stage", value))
    value = copy.deepcopy(base)
    value["metadata"]["profiles"]["vm-w64"]["max_free_blocks"] = 1
    mutants.append(("metadata-bound", value))
    value = copy.deepcopy(base)
    value["registry"]["typed_intrinsic"]["params"] = ["usize", "usize"]
    mutants.append(("intrinsic-signature", value))
    value = copy.deepcopy(base)
    value["api"]["stdlib_structs"]["stdlib_node"]["alloc"] = "alloc_node"
    mutants.append(("stdlib-struct-api", value))
    value = copy.deepcopy(base)
    value["api"]["double_free"]["address_reused"] = "TC_RE_TRAP"
    mutants.append(("double-free-reuse", value))
    value = copy.deepcopy(base)
    value["objects"]["slot_allocation"] = "highest_free_slot"
    mutants.append(("slot-allocation", value))
    value = copy.deepcopy(base)
    value["objects"]["access_type_match"] = False
    mutants.append(("pointer-type-match", value))
    value = copy.deepcopy(base)
    value["api"]["trap_source_location"] = "internal_trap"
    mutants.append(("api-trap-location", value))
    value = copy.deepcopy(base)
    value["compatibility"]["public_abi_changed"] = True
    mutants.append(("public-abi", value))
    value = copy.deepcopy(base)
    value["compatibility"]["language_version"] = "0.0.50"
    mutants.append(("language-version", value))
    value = copy.deepcopy(base)
    value["adversarial_mutations"] = value["adversarial_mutations"][:-1]
    mutants.append(("mutation-set", value))
    value = copy.deepcopy(base)
    value["gates"][0]["tag"] = "gate-v0.0.54-g17a-r1"
    validate_phase_spec(value)
    value = copy.deepcopy(base)
    value["gates"][0]["tag"] = "gate-v0.0.54-g17a-r0"
    mutants.append(("invalid-revision-tag", value))
    for name, mutant in mutants:
        try:
            validate_phase_spec(mutant)
        except G17ContractError:
            continue
        raise G17ContractError(f"negative G17 mutant accepted: {name}")
    print(f"{CASE_ID}: G17 PhaseSpec and contract schemas passed")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            return selftest()
        validate_schemas()
        spec = validate_phase_spec(load_json(PHASE_SPEC))
        validate_phase_spec_schema(spec)
        print(json.dumps({"schema": spec["schema"], "version": spec["version"],
                          "gates": [gate["id"] for gate in spec["gates"]],
                          "status": spec["status"]},
                         sort_keys=True, separators=(",", ":")))
        return 0
    except (G17ContractError, acceptance.AcceptanceError, OSError) as exc:
        print(f"{CASE_ID}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
