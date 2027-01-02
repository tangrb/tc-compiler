#!/usr/bin/env python3
"""Validate G17 gate evidence semantics against the frozen PhaseSpec."""

from __future__ import annotations

import argparse
import copy
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests" / "tools"))
import acceptance  # noqa: E402
import g17_contract  # noqa: E402
import review_evidence_check  # noqa: E402

CASE_ID = "TC-G17-EVIDENCE-0001"
SCHEMA_PATH = ROOT / "docs/gates/schemas/g17-evidence.schema.json"
LEGACY_SCHEMA_PATH = ROOT / "docs/gates/schemas/g17-evidence-v2.schema.json"
CONTRACTS_SCHEMA_PATH = ROOT / "docs/gates/schemas/g17-contracts.schema.json"
LEGACY_CONTRACTS_SCHEMA_PATH = ROOT / "docs/gates/schemas/g17-contracts-v2.schema.json"
PHASE_SPEC_PATH = ROOT / "docs/plans/TC-PhaseSpec-0.0.54.json"
PHASE_SPEC_RELATIVE = "docs/plans/TC-PhaseSpec-0.0.54.json"
PROFILES = ("vm-w32", "vm-w64", "aarch64-linux-user", "aarch64-baremetal",
            "arm32-baremetal", "riscv32-baremetal")
COMMIT_RE = re.compile(r"[0-9a-f]{40}\Z")
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
CONTRACT_SCHEMAS = {
    "module_paths": "tc-g17-module-paths-v2",
    "enum": "tc-g17-enum-descriptor-v1",
    "conditional": "tc-g17-conditional-v1",
    "sli": "tc-g17-sli-v2",
    "type_descriptors": "tc-g17-type-descriptors-v2",
    "metadata": "tc-g17-metadata-v1",
    "object_handle": "tc-g17-object-handle-v2",
    "allocator": "tc-g17-allocator-report-v2",
}
REQUIRED_CONTRACTS = {
    "G17a": {"module_paths"},
    "G17b": {"enum"},
    "G17c": {"conditional"},
    "G17d": {"sli", "type_descriptors", "metadata", "object_handle", "allocator"},
}
PROVENANCE_ROLES = {
    "toolchain_manifest_sha256": "toolchain-manifest",
    "source_tree_sha256": "source-tree",
    "candidate_binary_sha256": "candidate-binary",
    "validator_sha256": "validator",
}


class G17EvidenceError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise G17EvidenceError(message)


def load_json(path: Path) -> object:
    try:
        return acceptance.load_json_file(path)
    except acceptance.AcceptanceError as exc:
        raise G17EvidenceError(str(exc)) from exc


def file_sha256(path: Path) -> str:
    try:
        return acceptance.file_digest(path)[0]
    except acceptance.AcceptanceError as exc:
        raise G17EvidenceError(str(exc)) from exc


def _unique_object(pairs):
    value = {}
    for key, child in pairs:
        if key in value:
            raise G17EvidenceError(f"duplicate JSON object key {key!r}")
        value[key] = child
    return value


def _reject_constant(value: str):
    raise G17EvidenceError(f"invalid JSON constant {value!r}")


def canonical_spec_sha256(spec: dict) -> str:
    encoded = json.dumps(spec, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def phase_spec_from_commit(commit: str) -> tuple[bytes, dict]:
    require(COMMIT_RE.fullmatch(commit) is not None,
            "evidence commit must be a full lowercase SHA")
    try:
        result = subprocess.run(
            ["git", "show", f"{commit}:{PHASE_SPEC_RELATIVE}"], cwd=ROOT,
            check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        raise G17EvidenceError(f"cannot read PhaseSpec from evidence commit: {exc}") from exc
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise G17EvidenceError(f"cannot read PhaseSpec from evidence commit: {detail}")
    try:
        payload = json.loads(result.stdout.decode("utf-8"),
                             object_pairs_hook=_unique_object,
                             parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError) as exc:
        raise G17EvidenceError(f"invalid PhaseSpec in evidence commit: {exc}") from exc
    require(isinstance(payload, dict), "PhaseSpec in evidence commit must be an object")
    return result.stdout, payload


def _artifact_json(evidence_dir: Path, relative: str) -> object:
    try:
        descriptor = acceptance.open_evidence_file(evidence_dir, relative)
    except acceptance.AcceptanceError as exc:
        raise G17EvidenceError(f"invalid evidence artifact {relative}: {exc}") from exc
    try:
        chunks = []
        while True:
            chunk = os.read(descriptor, 65536)
            if not chunk:
                break
            chunks.append(chunk)
    finally:
        os.close(descriptor)
    try:
        return json.loads(b"".join(chunks).decode("utf-8"),
                          object_pairs_hook=_unique_object,
                          parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError) as exc:
        raise G17EvidenceError(f"invalid JSON artifact {relative}: {exc}") from exc


def annotated_tag_commit(tag: str, root: Path = ROOT) -> str:
    require(isinstance(tag, str) and tag, "rollback tag must be nonempty")
    try:
        kind = subprocess.run(
            ["git", "cat-file", "-t", f"refs/tags/{tag}"], cwd=root,
            check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        commit = subprocess.run(
            ["git", "rev-list", "-n", "1", f"{tag}^{{commit}}"], cwd=root,
            check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        raise G17EvidenceError(f"cannot query rollback tag {tag}: {exc}") from exc
    if kind.returncode != 0 or kind.stdout.decode("ascii", "replace").strip() != "tag":
        raise G17EvidenceError(f"rollback tag {tag} must be annotated")
    if commit.returncode != 0:
        raise G17EvidenceError(f"rollback tag {tag} does not resolve to a commit")
    value = commit.stdout.decode("ascii", "replace").strip()
    require(COMMIT_RE.fullmatch(value) is not None,
            f"rollback tag {tag} has an invalid commit")
    return value


def verify_tag_binding(tag: str, commit: str, root: Path = ROOT) -> None:
    require(COMMIT_RE.fullmatch(commit) is not None,
            "evidence commit must be a full lowercase SHA")
    require(annotated_tag_commit(tag, root) == commit,
            "rollback tag does not point at the evidence commit")


def validate_schema(payload: object) -> None:
    require(isinstance(payload, dict), "G17 evidence must be an object")
    schema_path = (LEGACY_SCHEMA_PATH if payload.get("schema") == "tc-g17-evidence-v2"
                   else SCHEMA_PATH)
    try:
        review_evidence_check.validate(payload, load_json(schema_path))
    except review_evidence_check.EvidenceError as exc:
        raise G17EvidenceError(str(exc)) from exc


def _timestamp(value: object) -> None:
    require(isinstance(value, str), "generated_at must be a string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise G17EvidenceError("generated_at is not RFC3339") from exc
    require(parsed.tzinfo is not None, "generated_at must include a timezone")


def _artifact_map(payload: dict) -> dict[str, dict]:
    artifacts = payload["artifacts"]
    require(isinstance(artifacts, list) and artifacts, "artifacts must be nonempty")
    result: dict[str, dict] = {}
    roles: set[str] = set()
    for item in artifacts:
        path = item["path"]
        role = item["role"]
        require(path not in result, f"duplicate artifact path {path}")
        require(role not in roles, f"duplicate artifact role {role}")
        require(SHA256_RE.fullmatch(item["sha256"]) is not None,
                f"invalid artifact sha256 for {path}")
        require(type(item["size"]) is int and item["size"] >= 0,
                f"invalid artifact size for {path}")
        result[path] = item
        roles.add(role)
    return result


def _check_ref(ref: dict, artifacts: dict[str, dict], label: str) -> None:
    path = ref["path"]
    require(path in artifacts, f"{label} references unlisted artifact {path}")
    require(ref["sha256"] == artifacts[path]["sha256"],
            f"{label} digest does not match artifact {path}")


def _role_map(artifacts: dict[str, dict]) -> dict[str, dict]:
    return {item["role"]: item for item in artifacts.values()}


def _validate_contract_semantics(kind: str, value: object, spec: dict) -> None:
    require(isinstance(value, dict), f"{kind} contract must be an object")
    if kind == "module_paths":
        observed = {key: item for key, item in value.items() if key != "schema"}
        require(observed == spec["module_paths"],
                "module path contract does not match PhaseSpec")
    elif kind == "enum":
        names = [item["name"] for item in value["variants"]]
        values = [item["value"] for item in value["variants"]]
        require(len(names) == len(set(names)), "duplicate enum variant name")
        require(len(values) == len(set(values)), "duplicate enum variant value")
    elif kind == "conditional":
        observed = {key: item for key, item in value.items() if key != "schema"}
        require(observed == spec["conditional_compilation"],
                "conditional compilation contract does not match PhaseSpec")
    elif kind == "sli":
        stable_ids = [item["stable_id"] for item in value["functions"]]
        names = [item["name"] for item in value["functions"]]
        supported = [(item["name"], item["kind"]) for item in value["supported_types"]]
        require(len(stable_ids) == len(set(stable_ids)), "duplicate SLI stable id")
        require(len(names) == len(set(names)), "duplicate SLI function name")
        require(len(supported) == len(set(supported)), "duplicate SLI supported type")
        expected_types = {(name, "scalar") for name in spec["api"]["supported_scalar_types"]}
        expected_types |= {(name, "struct") for name in spec["api"]["stdlib_structs"]}
        require(set(supported) == expected_types,
                "SLI supported types do not match PhaseSpec")
        expected_functions = {
            f"{prefix}_{suffix}"
            for suffix in spec["api"]["api_suffixes"].values()
            for prefix in ("alloc", "free")
        }
        for api in spec["api"]["stdlib_structs"].values():
            expected_functions |= {api["alloc"], api["free"]}
        require(expected_functions <= set(names),
                "SLI function set does not cover PhaseSpec APIs")
    elif kind == "type_descriptors":
        type_ids = [item["type_id"] for item in value["types"]]
        require(len(type_ids) == len(set(type_ids)), "duplicate type descriptor id")
        known = set(type_ids)
        for item in value["types"]:
            for field in item["fields"]:
                require(field["type_id"] in known,
                        f"type {item['type_id']} references unknown field type")
    elif kind == "metadata":
        total = sum(value["budgets"].values())
        require(total == value["region"]["size"],
                "metadata component budgets do not sum to region size")
        profile = value["profile"]
        require(value["region"]["size"] == spec["metadata"]["profiles"][profile]["capacity_bytes"],
                "metadata region capacity does not match PhaseSpec")
        require(value["limits"]["max_objects"] ==
                spec["metadata"]["profiles"][profile]["max_objects"] and
                value["limits"]["max_free_blocks"] ==
                spec["metadata"]["profiles"][profile]["max_free_blocks"],
                "metadata object bounds do not match PhaseSpec")
        require(value["budgets"]["shadow_bytes"] ==
                spec["heap"]["profiles"][profile]["shadow_bytes"],
                "metadata shadow budget does not match PhaseSpec")
    elif kind == "allocator":
        require(value["heap_capacity_bytes"] ==
                spec["heap"]["profiles"][value["profile"]]["capacity_bytes"],
                "allocator heap capacity does not match PhaseSpec")


def _validate_contracts(payload: dict, artifacts: dict[str, dict],
                        evidence_dir: Path | None, spec: dict) -> None:
    gate_id = payload["gate"]
    refs = payload["contracts"]
    kinds = [item["kind"] for item in refs]
    require(len(kinds) == len(set(kinds)), "duplicate contract kind")
    require(set(kinds) == REQUIRED_CONTRACTS[gate_id],
            "contract set does not match gate requirements")
    for index, ref in enumerate(refs):
        _check_ref(ref, artifacts, f"contracts[{index}]")
        require(artifacts[ref["path"]]["role"] == f"contract:{ref['kind']}",
                f"contract {ref['kind']} has the wrong artifact role")
        if evidence_dir is None:
            continue
        value = _artifact_json(evidence_dir, ref["path"])
        contracts_schema = (LEGACY_CONTRACTS_SCHEMA_PATH
                            if payload.get("schema") == "tc-g17-evidence-v2"
                            else CONTRACTS_SCHEMA_PATH)
        try:
            review_evidence_check.validate(value, load_json(contracts_schema))
        except review_evidence_check.EvidenceError as exc:
            raise G17EvidenceError(f"invalid {ref['kind']} contract: {exc}") from exc
        require(value.get("schema") == CONTRACT_SCHEMAS[ref["kind"]],
                f"contract {ref['kind']} schema identifier drifted")
        _validate_contract_semantics(ref["kind"], value, spec)


def _validate_provenance(payload: dict, artifacts: dict[str, dict]) -> None:
    roles = _role_map(artifacts)
    for field, role in PROVENANCE_ROLES.items():
        require(role in roles, f"missing provenance artifact role {role}")
        require(roles[role]["sha256"] == payload["provenance"][field],
                f"provenance {field} does not match its artifact")


def _validate_closeout(payload: dict, artifacts: dict[str, dict],
                       evidence_dir: Path | None) -> None:
    closeout = payload["closeout"]
    _check_ref(closeout["evidence"], artifacts, "closeout")
    require(artifacts[closeout["evidence"]["path"]]["role"] == "closeout",
            "closeout evidence has the wrong artifact role")
    if evidence_dir is None:
        return
    state = _artifact_json(evidence_dir, closeout["evidence"]["path"])
    require(isinstance(state, dict) and state.get("schema") == acceptance.SCHEMA,
            "closeout evidence has an invalid schema")
    require(state.get("phase") == "closeout" and state.get("status") == acceptance.PASSED,
            "closeout evidence is not a passed closeout state")
    items = state.get("items")
    require(isinstance(items, list) and len(items) == closeout["passed"],
            "closeout evidence item count drifted")
    ids = [item.get("id") for item in items if isinstance(item, dict)]
    require(len(ids) == len(items) and len(ids) == len(set(ids)),
            "closeout evidence has missing or duplicate item ids")
    require(all(item.get("status") == acceptance.PASSED for item in items),
            "closeout evidence contains non-passing items")


def validate(payload: object, *, phase_spec: dict | None = None,
             expected_commit: str | None = None,
             expected_tag: str | None = None,
             evidence_dir: Path | None = None) -> dict:
    validate_schema(payload)
    require(isinstance(payload, dict), "G17 evidence must be an object")
    if phase_spec is not None:
        spec = g17_contract.validate_phase_spec(phase_spec)
        expected_spec_digest = canonical_spec_sha256(phase_spec)
    else:
        raw_spec, spec_payload = phase_spec_from_commit(payload["commit"])
        spec = g17_contract.validate_phase_spec(spec_payload)
        expected_spec_digest = hashlib.sha256(raw_spec).hexdigest()
    require(spec["status"] == "frozen", "G17 evidence requires a frozen PhaseSpec")
    gate_id = payload["gate"]
    gate = next((item for item in spec["gates"] if item["id"] == gate_id), None)
    require(gate is not None, f"unknown G17 gate {gate_id}")
    require(payload["rollback_tag"] == gate["tag"],
            "rollback_tag does not match gate")
    if expected_commit is not None:
        require(COMMIT_RE.fullmatch(expected_commit) is not None,
                "expected commit must be a full lowercase SHA")
        require(payload["commit"] == expected_commit, "evidence commit drifted")
    if expected_tag is not None:
        require(payload["rollback_tag"] == expected_tag, "evidence tag drifted")
    require(payload["phase_spec_sha256"] == expected_spec_digest,
            "PhaseSpec digest drifted")
    _timestamp(payload["generated_at"])

    provenance = payload["provenance"]
    require(provenance["worktree_dirty"] is False, "evidence worktree is dirty")
    require(provenance["run_id"] >= 1, "evidence run_id is invalid")

    artifacts = _artifact_map(payload)
    if evidence_dir is not None:
        evidence_dir = evidence_dir.resolve()
        for relative, artifact in artifacts.items():
            try:
                descriptor = acceptance.open_evidence_file(evidence_dir, relative)
                try:
                    info = os.fstat(descriptor)
                    os.lseek(descriptor, 0, os.SEEK_SET)
                    digest = acceptance.sha256_fd(descriptor)
                    size = info.st_size
                finally:
                    os.close(descriptor)
            except acceptance.AcceptanceError as exc:
                raise G17EvidenceError(
                    f"invalid evidence artifact {relative}: {exc}") from exc
            require(digest == artifact["sha256"] and size == artifact["size"],
                    f"evidence artifact drift for {relative}")
    _validate_contracts(payload, artifacts, evidence_dir, spec)
    _validate_provenance(payload, artifacts)

    profiles = payload["profiles"]
    require(len(profiles) == len(PROFILES), "evidence must contain six profiles")
    require({item["profile"] for item in profiles} == set(PROFILES),
            "profile set is incomplete or duplicated")
    for item in profiles:
        require(item["result"] == "pass", f"profile {item['profile']} did not pass")
        for ref in item["evidence"]:
            _check_ref(ref, artifacts, f"profile {item['profile']}")

    tests = payload["tests"]
    test_ids = [item["name"] for item in tests]
    require(len(test_ids) == len(set(test_ids)), "duplicate test result")
    require(set(test_ids) == set(gate["required_test_ids"]),
            "test result set does not match PhaseSpec")
    for item in tests:
        require(item["result"] == "pass", f"test {item['name']} did not pass")
        _check_ref(item["evidence"], artifacts, f"test {item['name']}")

    expected_oracles = {item["id"]: item for item in spec["oracles"]
                        if gate_id in item["gates"]}
    oracles = payload["oracles"]
    oracle_ids = [item["id"] for item in oracles]
    require(len(oracle_ids) == len(set(oracle_ids)), "duplicate Oracle result")
    require(set(oracle_ids) == set(expected_oracles),
            "Oracle result set does not match PhaseSpec applicability")
    for item in oracles:
        expected = expected_oracles[item["id"]]
        require(item["kind"] == expected["kind"], f"Oracle {item['id']} kind drifted")
        require(item["result"] == "pass", f"Oracle {item['id']} did not pass")
        _check_ref(item["evidence"], artifacts, f"Oracle {item['id']}")

    expected_mutations = {item["id"]: item for item in spec["adversarial_mutations"]
                          if gate_id in item["gates"]}
    mutations = payload["adversarial_mutations"]
    mutation_ids = [item["id"] for item in mutations]
    require(len(mutation_ids) == len(set(mutation_ids)), "duplicate mutation result")
    require(set(mutation_ids) == set(expected_mutations),
            "mutation result set does not match PhaseSpec applicability")
    for item in mutations:
        expected = expected_mutations[item["id"]]
        require(item["target"] == expected["target"] and
                item["expected_failure"] == expected["expected_failure"],
                f"mutation {item['id']} contract drifted")
        require(item["killed"] is True, f"mutation {item['id']} was not killed")
        _check_ref(item["evidence"], artifacts, f"mutation {item['id']}")

    closeout = payload["closeout"]
    require(closeout["passed"] == gate["closeout_required"] and closeout["failed"] == 0,
            "closeout result is incomplete")
    _validate_closeout(payload, artifacts, evidence_dir)
    require(payload["decision"]["result"] == "pass",
            "evidence decision is not pass")
    return payload


def _contract_payload(kind: str, spec: dict) -> dict:
    if kind == "module_paths":
        return {"schema": CONTRACT_SCHEMAS[kind], **spec["module_paths"]}
    if kind == "enum":
        return {
            "schema": CONTRACT_SCHEMAS[kind], "enum_id": 1, "module": "sample",
            "name": "Color", "visibility": "public", "underlying_type_id": 1,
            "variants": [{"name": "Red", "value": 0}, {"name": "Green", "value": 1}],
        }
    if kind == "conditional":
        return {"schema": CONTRACT_SCHEMAS[kind], **spec["conditional_compilation"]}
    if kind == "sli":
        def function(stable_id: str, name: str, signature: str, effect: str) -> dict:
            return {
                "stable_id": stable_id, "name": name, "signature": signature,
                "profiles": list(PROFILES), "effects": [effect], "traps": ["TC_RE_TRAP"],
                "result_model": "nullptr-on-oom" if effect == "alloc" else "void",
                "resource_budget": {"metadata_bytes": 128, "object_slots": 16,
                                    "max_allocation_bytes": 1048576},
                "ir_template": "typed-intrinsic",
            }
        functions = []
        for type_name in spec["api"]["supported_scalar_types"]:
            suffix = spec["api"]["api_suffixes"][type_name]
            functions.append(function(f"alloc_{suffix}", f"alloc_{suffix}",
                                      f"alloc_{suffix}(n: usize) -> ptr<{type_name}>", "alloc"))
            functions.append(function(f"free_{suffix}", f"free_{suffix}",
                                      f"free_{suffix}(p: ptr<{type_name}>)", "free"))
        for api in spec["api"]["stdlib_structs"].values():
            functions.append(function(api["alloc"], api["alloc"],
                                      f"{api['alloc']}(n: usize) -> ptr<stdlib_node>", "alloc"))
            functions.append(function(api["free"], api["free"],
                                      f"{api['free']}(p: ptr<stdlib_node>)", "free"))
        return {
            "schema": CONTRACT_SCHEMAS[kind], "api_version": 1, "module_id": "std.mem",
            "source_sha256": "a" * 64, "selected_source_sha256": "b" * 64,
            "supported_types": [
                *[{"name": name, "kind": "scalar"} for name in sorted(g17_contract.SCALAR_TYPES)],
                {"name": "stdlib_node", "kind": "struct"},
            ],
            "functions": functions,
        }
    if kind == "type_descriptors":
        return {
            "schema": CONTRACT_SCHEMAS[kind], "profile": "vm-w64",
            "toolchain_version": "0.0.54", "registry_revision": 1,
            "types": [{
                "type_id": 1, "kind": "scalar", "canonical_width": 32, "fields": [],
                "layout": {"size": 4, "alignment": 4},
            }],
        }
    if kind == "metadata":
        profile = "vm-w64"
        metadata_budget = spec["metadata"]["profiles"][profile]
        heap_budget = spec["heap"]["profiles"][profile]
        object_table_bytes = 1024
        free_list_bytes = 512
        hash_table_bytes = 2048
        allocator_control_bytes = (metadata_budget["capacity_bytes"] - object_table_bytes -
                                   free_list_bytes - hash_table_bytes - heap_budget["shadow_bytes"])
        return {
            "schema": CONTRACT_SCHEMAS[kind], "profile": profile, "registry_revision": 1,
            "region": {"size": metadata_budget["capacity_bytes"], "alignment": 16},
            "budgets": {"object_table_bytes": object_table_bytes,
                        "free_list_bytes": free_list_bytes,
                        "shadow_bytes": heap_budget["shadow_bytes"],
                        "hash_table_bytes": hash_table_bytes,
                        "allocator_control_bytes": allocator_control_bytes},
            "limits": {"max_objects": metadata_budget["max_objects"],
                       "max_free_blocks": metadata_budget["max_free_blocks"],
                       "shadow_bits_per_byte": 2},
            "reset_policy": "zero-and-restart-ids",
        }
    if kind == "object_handle":
        return {
            "schema": CONTRACT_SCHEMAS[kind], "object_id": 1, "slot_id": 1,
            "generation": 1, "type_id": 1, "state": "LIVE",
        }
    if kind == "allocator":
        capacity = spec["heap"]["profiles"]["vm-w64"]["capacity_bytes"]
        block = {"heap_offset": 0, "size": capacity, "state": "FREE", "allocation_id": None}
        live = {"heap_offset": 0, "size": capacity, "state": "LIVE", "allocation_id": 1}
        return {
            "schema": CONTRACT_SCHEMAS[kind], "profile": "vm-w64",
            "heap_capacity_bytes": capacity, "sequence": "alloc-full",
            "initial_blocks": [block],
            "operations": [{"index": 0, "kind": "alloc", "request_bytes": capacity,
                            "alignment": 16, "allocation_id": 1, "result": "ok"}],
            "expected_blocks": [live], "actual_blocks": [live], "result": "pass",
        }
    raise G17EvidenceError(f"unknown contract kind {kind}")


def _sample(spec: dict, gate_id: str, root: Path | None = None) -> dict:
    gate = next(item for item in spec["gates"] if item["id"] == gate_id)
    files: dict[str, tuple[str, bytes]] = {}

    def add(path: str, role: str, data: bytes) -> None:
        files[path] = (role, data)

    add("proof.log", "evidence", b"passed\n")
    add("source-tree.json", "source-tree", b"{}\n")
    add("toolchain-manifest.json", "toolchain-manifest", b"{}\n")
    add("candidate.bin", "candidate-binary", b"candidate.bin\n")
    add("validator.txt", "validator", b"validator\n")
    closeout_items = [{"id": f"closeout-{index:02d}", "status": acceptance.PASSED}
                      for index in range(gate["closeout_required"])]
    closeout_state = {
        "schema": acceptance.SCHEMA, "identity_sha256": "a" * 64, "identity": {},
        "phase": "closeout", "shard_index": 0, "shard_count": 1,
        "status": acceptance.PASSED, "items": closeout_items,
        "summary": {"passed": gate["closeout_required"], "failed": 0},
    }
    add("closeout.json", "closeout",
        (json.dumps(closeout_state, sort_keys=True) + "\n").encode("utf-8"))
    for kind in sorted(REQUIRED_CONTRACTS[gate_id]):
        data = (json.dumps(_contract_payload(kind, spec), sort_keys=True) + "\n").encode("utf-8")
        add(f"contracts/{kind}.json", f"contract:{kind}", data)

    artifacts = []
    digests = {}
    for path, (role, data) in files.items():
        digest = hashlib.sha256(data).hexdigest()
        digests[path] = digest
        artifacts.append({"role": role, "path": path, "sha256": digest, "size": len(data)})
        if root is not None:
            destination = root / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)

    def ref(path: str) -> dict:
        return {"path": path, "sha256": digests[path]}

    roles = {role: path for path, (role, _) in files.items()}
    return {
        "schema": "tc-g17-evidence-v3", "gate": gate_id,
        "generated_at": "2026-12-30T00:00:00Z", "commit": "b" * 40,
        "phase_spec_sha256": canonical_spec_sha256(spec),
        "contracts": [{"kind": kind, **ref(f"contracts/{kind}.json")}
                      for kind in sorted(REQUIRED_CONTRACTS[gate_id])],
        "provenance": {
            "repository": "owner/repo", "workflow": ".github/workflows/ci.yml",
            "run_id": 1, "event": "workflow_dispatch", "ref": "refs/heads/tc-0.0.54",
            "toolchain_manifest_sha256": digests[roles["toolchain-manifest"]],
            "source_tree_sha256": digests[roles["source-tree"]],
            "candidate_binary_sha256": digests[roles["candidate-binary"]],
            "validator_sha256": digests[roles["validator"]],
            "worktree_dirty": False,
        },
        "profiles": [{"profile": profile, "result": "pass", "evidence": [ref("proof.log")]}
                      for profile in PROFILES],
        "tests": [{"name": name, "command": "ctest", "result": "pass",
                   "evidence": ref("proof.log")} for name in gate["required_test_ids"]],
        "oracles": [{"id": item["id"], "kind": item["kind"], "result": "pass",
                     "evidence": ref("proof.log")} for item in spec["oracles"]
                    if gate_id in item["gates"]],
        "adversarial_mutations": [
            {"id": item["id"], "target": item["target"],
             "expected_failure": item["expected_failure"], "killed": True,
             "evidence": ref("proof.log")} for item in spec["adversarial_mutations"]
            if gate_id in item["gates"]],
        "closeout": {"passed": gate["closeout_required"], "failed": 0,
                     "evidence": ref("closeout.json")},
        "conditional_items": [],
        "artifacts": artifacts,
        "rollback_tag": gate["tag"],
        "decision": {"result": "pass", "reason": "all required evidence passed"},
    }


def _git(root: Path, *arguments: str) -> str:
    result = subprocess.run(["git", *arguments], cwd=root, check=False,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    if result.returncode != 0:
        raise G17EvidenceError(result.stderr.decode("utf-8", "replace").strip())
    return result.stdout.decode("utf-8", "replace").strip()


def selftest() -> int:
    spec = g17_contract.validate_phase_spec(load_json(PHASE_SPEC_PATH))
    spec["status"] = "frozen"
    spec["freeze"]["frozen"] = True
    spec["freeze"]["commit"] = "a" * 40
    with tempfile.TemporaryDirectory(prefix="g17-evidence-", dir=ROOT / ".tmp") as temporary:
        root = Path(temporary)
        for gate_id in ("G17a", "G17b", "G17c", "G17d"):
            evidence_dir = root / gate_id
            payload = _sample(spec, gate_id, evidence_dir)
            validate(payload, phase_spec=spec, expected_commit="b" * 40,
                     expected_tag=payload["rollback_tag"], evidence_dir=evidence_dir)
            mutants: list[tuple[str, object]] = []
            value = copy.deepcopy(payload)
            value["profiles"][0]["result"] = "fail"
            mutants.append(("failed-profile", value))
            value = copy.deepcopy(payload)
            value["oracles"].pop()
            mutants.append(("missing-oracle", value))
            value = copy.deepcopy(payload)
            value["adversarial_mutations"][0]["killed"] = False
            mutants.append(("unkilled-mutation", value))
            value = copy.deepcopy(payload)
            value["provenance"]["worktree_dirty"] = True
            mutants.append(("dirty-worktree", value))
            value = copy.deepcopy(payload)
            value["rollback_tag"] = ("gate-v0.0.54-g17b" if gate_id == "G17a"
                                     else "gate-v0.0.54-g17a")
            mutants.append(("wrong-rollback-tag", value))
            value = copy.deepcopy(payload)
            value["closeout"]["passed"] = 0
            mutants.append(("empty-closeout", value))
            value = copy.deepcopy(payload)
            value["contracts"].pop()
            mutants.append(("missing-contract", value))
            value = copy.deepcopy(payload)
            value["provenance"]["source_tree_sha256"] = "0" * 64
            mutants.append(("provenance-drift", value))
            value = copy.deepcopy(payload)
            value["phase_spec_sha256"] = "0" * 64
            mutants.append(("phase-spec-digest", value))
            for name, mutant in mutants:
                try:
                    validate(mutant, phase_spec=spec, evidence_dir=evidence_dir)
                except G17EvidenceError:
                    continue
                raise G17EvidenceError(f"negative G17 evidence mutant accepted: {name}")
            proof = evidence_dir / "proof.log"
            proof.write_bytes(b"tampered\n")
            try:
                validate(payload, phase_spec=spec, evidence_dir=evidence_dir)
            except G17EvidenceError:
                pass
            else:
                raise G17EvidenceError("artifact drift was accepted")
            proof.write_bytes(b"passed\n")

        revision_spec = copy.deepcopy(spec)
        revision_spec["gates"][0]["tag"] = "gate-v0.0.54-g17a-r1"
        revision_dir = root / "revision"
        revision = _sample(revision_spec, "G17a", revision_dir)
        validate(revision, phase_spec=revision_spec, evidence_dir=revision_dir)

        failed = copy.deepcopy(revision)
        failed["rollback_tag"] = None
        failed["decision"] = {"result": "fail", "reason": "negative evidence"}
        validate_schema(failed)
        try:
            validate(failed, phase_spec=revision_spec, evidence_dir=revision_dir)
        except G17EvidenceError:
            pass
        else:
            raise G17EvidenceError("failed evidence was admitted")

        git_root = root / "git"
        git_root.mkdir()
        _git(git_root, "init", "-q")
        _git(git_root, "config", "user.email", "selftest@example.invalid")
        _git(git_root, "config", "user.name", "TC selftest")
        (git_root / "base").write_text("base\n", encoding="utf-8")
        _git(git_root, "add", ".")
        _git(git_root, "commit", "-qm", "base")
        commit = _git(git_root, "rev-parse", "HEAD")
        _git(git_root, "tag", "-a", "gate-v0.0.54-g17a", "-m", "G17a", commit)
        verify_tag_binding("gate-v0.0.54-g17a", commit, git_root)
        _git(git_root, "tag", "-d", "gate-v0.0.54-g17a")
        _git(git_root, "tag", "gate-v0.0.54-g17a", commit)
        try:
            verify_tag_binding("gate-v0.0.54-g17a", commit, git_root)
        except G17EvidenceError:
            pass
        else:
            raise G17EvidenceError("lightweight rollback tag was accepted")
    print(f"{CASE_ID}: G17 evidence semantics and negative mutations passed")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path, nargs="?")
    parser.add_argument("--commit")
    parser.add_argument("--tag")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            return selftest()
        if args.evidence is None:
            parser.error("evidence path is required")
        payload = load_json(args.evidence)
        validate(payload, expected_commit=args.commit, expected_tag=args.tag,
                 evidence_dir=args.evidence.parent)
        if payload["rollback_tag"] is not None:
            verify_tag_binding(payload["rollback_tag"], payload["commit"])
        print(json.dumps({"schema": payload["schema"], "gate": payload["gate"],
                          "result": "pass"}, sort_keys=True, separators=(",", ":")))
        return 0
    except (G17EvidenceError, acceptance.AcceptanceError, OSError) as exc:
        print(f"{CASE_ID}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
