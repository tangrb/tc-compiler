#!/usr/bin/env python3
"""Validate the frozen G17 PhaseSpec and private contract schemas."""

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

CASE_ID = "TC-G17-CONTRACT-0001"
PHASE_SPEC = ROOT / "docs" / "plans" / "TC-PhaseSpec-0.0.54.json"
SCHEMAS = {
    "phase_spec": ROOT / "docs" / "gates" / "schemas" / "g17-phase-spec.schema.json",
    "contracts": ROOT / "docs" / "gates" / "schemas" / "g17-contracts.schema.json",
    "gate_evidence": ROOT / "docs" / "gates" / "schemas" / "g17-evidence.schema.json",
}
COMMIT_RE = re.compile(r"[0-9a-f]{40}\Z")
SCALAR_TYPES = {"bool", "i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64",
                "usize", "isize", "f32", "f64"}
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
        "phase_spec": "urn:tc-compiler:g17-phase-spec:1",
        "contracts": "urn:tc-compiler:g17-contracts:1",
        "gate_evidence": "urn:tc-compiler:g17-evidence:1",
    }
    for name, path in SCHEMAS.items():
        payload = load_json(path)
        require(isinstance(payload, dict), f"{name} schema must be an object")
        require(payload.get("$schema") == "https://json-schema.org/draft/2020-12/schema",
                f"{name} schema draft drifted")
        require(payload.get("$id") == expected_ids[name], f"{name} schema id drifted")


def validate_phase_spec(payload: object) -> dict:
    spec = exact_fields(payload, {
        "schema", "version", "status", "freeze", "gates", "product_outcome",
        "minimal_vertical_slice", "scope", "non_goals", "capability_matrix",
        "inputs", "outputs", "evidence_schemas", "acceptance_commands", "milestones",
        "api", "registry", "metadata", "objects", "allocator", "compatibility",
        "rollback", "conditional_items", "oracles", "adversarial_mutations",
    }, "G17 PhaseSpec")
    require(spec["schema"] == "tc-g17-phase-spec-v1", "G17 PhaseSpec schema drifted")
    require(spec["version"] == "0.0.54", "G17 PhaseSpec version drifted")
    require(spec["status"] == "frozen", "G17 PhaseSpec is not frozen")
    freeze = exact_fields(spec["freeze"], {"frozen", "required_before_implementation",
                                           "commit", "note"}, "freeze")
    require(freeze["frozen"] is True and freeze["required_before_implementation"] is True,
            "G17 freeze is not active")
    require(isinstance(freeze["commit"], str) and COMMIT_RE.fullmatch(freeze["commit"]),
            "G17 freeze commit is invalid")
    require(isinstance(freeze["note"], str) and freeze["note"], "G17 freeze note is empty")

    gates = spec["gates"]
    require(isinstance(gates, list) and len(gates) == 1, "G17 must declare one gate")
    gate = exact_fields(gates[0], {"id", "tag", "title", "depends_on", "product_outcome"},
                        "G17 gate")
    require(gate["id"] == "G17" and gate["tag"] == "gate-v0.0.54-g17",
            "G17 gate identity drifted")
    require(gate["depends_on"] == ["G16c"], "G17 dependency drifted")
    require(isinstance(gate["title"], str) and gate["title"], "G17 gate title is empty")
    require(isinstance(gate["product_outcome"], str) and gate["product_outcome"],
            "G17 gate outcome is empty")

    for key in ("scope", "non_goals", "inputs", "outputs"):
        string_array(spec[key], key)
    require(isinstance(spec["product_outcome"], str) and spec["product_outcome"],
            "product_outcome is empty")
    require(isinstance(spec["minimal_vertical_slice"], str) and spec["minimal_vertical_slice"],
            "minimal_vertical_slice is empty")

    capabilities = exact_fields(spec["capability_matrix"], {
        "VM W32", "VM W64", "aarch64-linux-user", "aarch64-baremetal",
        "arm32-baremetal", "riscv32-baremetal", "user_struct_generation", "realloc",
    }, "capability_matrix")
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

    commands = exact_fields(spec["acceptance_commands"], {
        "contract", "full_regression", "adversarial", "closeout", "docs_cleanup",
    }, "acceptance_commands")
    for key, value in commands.items():
        require(isinstance(value, str) and value, f"acceptance command {key} is empty")
    require("toolchain" in commands["contract"] and "g17_contract" in commands["contract"],
            "contract command does not select toolchain.g17_contract")

    milestones = spec["milestones"]
    require(isinstance(milestones, list) and len(milestones) == 5,
            "G17 must declare M0-M4")
    require([item.get("id") for item in milestones] == ["M0", "M1", "M2", "M3", "M4"],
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

    api = exact_fields(spec["api"], {
        "module", "api_version", "supported_scalar_types", "function_template",
        "user_structs", "zero_initialize", "oom_result", "free_nullptr",
        "invalid_free", "double_free", "zero_count", "size_overflow",
    }, "api")
    require(api["module"] == "std.mem" and api["api_version"] == 1,
            "stdlib API identity drifted")
    require(isinstance(api["supported_scalar_types"], list) and
            set(api["supported_scalar_types"]) == SCALAR_TYPES and
            len(api["supported_scalar_types"]) == len(SCALAR_TYPES),
            "supported scalar types drifted")
    require(api["user_structs"] == "unsupported" and api["zero_initialize"] is True,
            "API allocation policy drifted")
    require(api["oom_result"] == "nullptr" and api["free_nullptr"] == "no-op",
            "API result policy drifted")
    for key in ("invalid_free", "double_free", "zero_count", "size_overflow"):
        require(api[key] == "TC_RE_TRAP", f"API {key} policy drifted")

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

    objects = exact_fields(spec["objects"], {
        "object_id_bits", "generation_bits", "initial_id", "initial_generation",
        "exhaustion", "lookup", "field_subobjects",
    }, "objects")
    require(objects["object_id_bits"] == 32 and objects["generation_bits"] == 16 and
            objects["initial_id"] == 1 and objects["initial_generation"] == 1,
            "object handle constants drifted")
    require(objects["exhaustion"] == "TC_RE_TRAP", "object exhaustion policy drifted")

    allocator = exact_fields(spec["allocator"], {
        "policy", "split", "coalesce", "alignment", "address_observability",
    }, "allocator")
    require(allocator["policy"] == "address-ordered boundary-tag first-fit" and
            allocator["split"] is True and allocator["alignment"] == 16,
            "allocator policy drifted")

    compatibility = exact_fields(spec["compatibility"], {
        "language_version", "contract_version", "core_syntax", "source_opcodes",
        "diagnostics", "public_abi",
    }, "compatibility")
    require(compatibility == {"language_version": "0.0.50", "contract_version": 2,
                              "core_syntax": False, "source_opcodes": False,
                              "diagnostics": False, "public_abi": False},
            "G17 compatibility boundary drifted")

    rollback = exact_fields(spec["rollback"], {"unit", "g17", "release_train", "release_tag"},
                            "rollback")
    require(rollback["release_train"] == "R2" and rollback["release_tag"] == "v0.0.56",
            "G17 release train drifted")
    require(spec["conditional_items"] == [], "G17 conditional items must be empty")

    oracles = spec["oracles"]
    require(isinstance(oracles, list) and len(oracles) == 4, "G17 must declare four Oracles")
    require([item.get("id") for item in oracles] ==
            ["G17-OR-01", "G17-OR-02", "G17-OR-03", "G17-OR-04"],
            "G17 Oracle set drifted")
    mutations = spec["adversarial_mutations"]
    require(isinstance(mutations, list) and len(mutations) == 8,
            "G17 must declare eight mutations")
    require([item.get("id") for item in mutations] ==
            [f"G17-MUT-{index:02d}" for index in range(1, 9)],
            "G17 mutation set drifted")
    return spec


def selftest() -> int:
    validate_schemas()
    base = load_json(PHASE_SPEC)
    validate_phase_spec(base)
    mutants: list[tuple[str, object]] = []
    value = copy.deepcopy(base)
    value["version"] = "0.0.55"
    mutants.append(("version", value))
    value = copy.deepcopy(base)
    value["gates"][0]["tag"] = "gate-v0.0.54"
    mutants.append(("gate-tag", value))
    value = copy.deepcopy(base)
    value["capability_matrix"]["VM W32"] = "unsupported"
    mutants.append(("capability", value))
    value = copy.deepcopy(base)
    value["metadata"]["profiles"]["vm-w64"]["max_free_blocks"] = 1
    mutants.append(("metadata-bound", value))
    value = copy.deepcopy(base)
    value["registry"]["typed_intrinsic"]["params"] = ["usize", "usize"]
    mutants.append(("intrinsic-signature", value))
    value = copy.deepcopy(base)
    value["compatibility"]["public_abi"] = True
    mutants.append(("public-abi", value))
    value = copy.deepcopy(base)
    value["adversarial_mutations"] = value["adversarial_mutations"][:-1]
    mutants.append(("mutation-set", value))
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
        print(json.dumps({"schema": spec["schema"], "version": spec["version"],
                          "gate": spec["gates"][0]["id"], "status": spec["status"]},
                         sort_keys=True, separators=(",", ":")))
        return 0
    except (G17ContractError, acceptance.AcceptanceError, OSError) as exc:
        print(f"{CASE_ID}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
