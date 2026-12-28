#!/usr/bin/env python3
"""Generate deterministic G16c semantic-boundary fixtures and manifest."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

from frontend_performance_fixtures import count_module_members

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / ".tmp/frontend_performance_boundary"
DEFAULT_MANIFEST = ROOT / "tests/fixtures/frontend_performance/boundary/manifest.json"
GENERATOR_PATH = "tests/tools/frontend_performance_boundary_fixtures.py"


class BoundaryError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise BoundaryError(message)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sem_name_hash(text: str) -> int:
    value = 1469598103934665603
    for byte in text.encode("ascii"):
        value ^= byte
        value = (value * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return value


def colliding_names(prefix: str, count: int, mask: int) -> list[str]:
    result = []
    index = 0
    while len(result) < count:
        name = f"{prefix}{index}"
        if sem_name_hash(name) & mask == 0:
            result.append(name)
        index += 1
    return result


def source_files_fixture(count: int) -> dict[str, bytes]:
    files = {"root.tc": b"#program\n"}
    for index in range(count - 1):
        files[f"lib{index:03d}.tc"] = (
            f"#lib\npublic func f{index:03d}() int32 then\n"
            "_ = trap\n"
            f"_ = return {index}\n"
            "end\n"
        ).encode("ascii")
    for index in range(count - 1):
        files["root.tc"] += f"import lib{index:03d}\n".encode("ascii")
    files["root.tc"] += b"_ = trap\n"
    return files


def hash_fixture(count: int, capacity: int) -> tuple[dict[str, bytes], dict]:
    names = colliding_names("n", count, capacity - 1)
    data = bytearray(b"#lib\n")
    for index, name in enumerate(names):
        data.extend(f"public const {name}: int32 = {index}\n".encode("ascii"))
    return {"lib.tc": bytes(data), "root.tc": b"#program\nimport lib\n"}, {
        "hash": "sem_name_hash",
        "capacity": capacity,
        "initial_slot": 0,
        "names": names,
    }


def source_case(fixture_id: str, files: dict[str, bytes], expected: dict,
                topology: dict, metadata: dict | None = None) -> dict:
    return {"id": fixture_id, "kind": "source", "files": files,
            "expected": expected, "topology": topology,
            "metadata": metadata or {}}


def base_topology(**values: int) -> dict:
    topology = {"modules": 1, "members": 0, "fields": 0, "locals": 0,
                "ct_locals": 0, "functions": 0, "statics": 0, "labels": 0,
                "source_files": 1, "module_members": [0]}
    topology.update(values)
    return topology


def cases() -> list[dict]:
    result = [
        source_case("FP-BOUNDARY-EMPTY", {"root.tc": b"#program\n"},
                    {"status": "accept"}, base_topology(), {"boundary": "empty"}),
        source_case("FP-BOUNDARY-SINGLE", {
            "root.tc": (b"#program\nstruct S then\nvar x: int32\nend\n"
                        b"var s: S = make S, 1\nlabel done:\n")},
            {"status": "accept"},
            base_topology(members=1, fields=1, locals=1, labels=1,
                          module_members=[1]), {"boundary": "single"}),
        source_case("FP-BOUNDARY-DUP-MEMBER", {
            "root.tc": b"#program\nimport lib\n",
            "lib.tc": (b"#lib\npublic const X: int32 = 1\n"
                       b"public const X: int32 = 2\n")},
            {"status": "diagnostic", "stage": "SEM",
             "code": "TC_CE_DUPLICATE_MEMBER"},
            base_topology(modules=2, members=3, source_files=2,
                          module_members=[1, 2]), {"boundary": "duplicate_member"}),
        source_case("FP-BOUNDARY-DUP-FIELD", {
            "root.tc": (b"#program\nstruct S then\nvar x: int32\n"
                        b"var x: int32\nend\n")},
            {"status": "diagnostic", "stage": "SEM",
             "code": "TC_CE_DUPLICATE_FIELD"},
            base_topology(members=1, fields=2, module_members=[1]),
            {"boundary": "duplicate_field"}),
        source_case("FP-BOUNDARY-DUP-LOCAL", {
            "root.tc": (b"#program\nvar x: int32 = copy int32, 1\n"
                        b"var x: int32 = copy int32, 2\n")},
            {"status": "diagnostic", "stage": "SEM",
             "code": "TC_CE_DUPLICATE_NAME"},
            base_topology(locals=2), {"boundary": "duplicate_local"}),
        source_case("FP-BOUNDARY-DUP-LABEL", {
            "root.tc": b"#program\nlabel L:\nlabel L:\n"},
            {"status": "diagnostic", "stage": "SEM",
             "code": "TC_CE_DUPLICATE_LABEL"},
            base_topology(labels=2), {"boundary": "duplicate_label"}),
        source_case("FP-BOUNDARY-VIS-BEFORE", {
            "root.tc": (b"#program\nvar x: int32 = copy int32, y\n"
                        b"var y: int32 = copy int32, 1\n")},
            {"status": "diagnostic", "stage": "SEM",
             "code": "TC_CE_UNDEFINED_NAME"},
            base_topology(locals=2), {"boundary": "visibility_before"}),
        source_case("FP-BOUNDARY-VIS-INIT", {
            "root.tc": b"#program\nvar x: int32 = copy int32, x\n"},
            {"status": "diagnostic", "stage": "SEM",
             "code": "TC_CE_UNDEFINED_NAME"},
            base_topology(locals=1), {"boundary": "visibility_initializer"}),
        source_case("FP-BOUNDARY-VIS-AFTER", {
            "root.tc": (b"#program\nvar y: int32 = copy int32, 1\n"
                        b"var x: int32 = copy int32, y\n")},
            {"status": "accept"}, base_topology(locals=2),
            {"boundary": "visibility_after"}),
        source_case("FP-BOUNDARY-MULTI-MODULE", {
            "root.tc": (b"#program\nimport lib\nimport other\n"
                        b"var x: int32 = add int32, lib.X, other.X\n"),
            "lib.tc": b"#lib\npublic const X: int32 = 1\n",
            "other.tc": b"#lib\npublic const X: int32 = 2\n"},
            {"status": "accept"},
            base_topology(modules=3, members=4, locals=1, source_files=3,
                          module_members=[2, 1, 1]),
            {"boundary": "multi_module_same_name"}),
    ]
    for count in (255, 256, 257):
        files = source_files_fixture(count)
        result.append(source_case(
            f"FP-BOUNDARY-SOURCEFILES-{count}", files,
            {"status": "accept" if count <= 256 else "target_accept_b0_limit",
             "b0_status": "accept" if count <= 256 else "capability_limit",
             "target_status": "accept"},
            base_topology(modules=count, members=2 * (count - 1),
                          functions=count - 1, source_files=count,
                          module_members=[count - 1] + [1] * (count - 1)),
            {"boundary": "source_files", "source_files": count}))
    for count, capacity in ((16, 16), (64, 64)):
        files, metadata = hash_fixture(count, capacity)
        metadata["boundary"] = "hash_collision" if count == 16 else "hash_growth"
        result.append(source_case(
            f"FP-BOUNDARY-HASH-{count}", files, {"status": "accept"},
            base_topology(modules=2, members=count + 1, source_files=2,
                          module_members=[count, 1]), metadata))
    long_name = "n" + "x" * 4096
    result.append(source_case(
        "FP-BOUNDARY-LONGID", {
            "lib.tc": f"#lib\npublic const {long_name}: int32 = 1\n".encode("ascii"),
            "root.tc": b"#program\nimport lib\n"},
        {"status": "accept"},
        base_topology(modules=2, members=2, source_files=2,
                      module_members=[1, 1]),
        {"boundary": "long_identifier", "identifier_bytes": len(long_name)}))
    result.append({
        "id": "FP-BOUNDARY-SENTINEL", "kind": "probe", "files": {},
        "expected": {"status": "pass", "test": "tc_frontend_performance_policy_unit"},
        "topology": base_topology(modules=0, source_files=0, module_members=[]),
        "metadata": {"boundary": "sentinel",
                     "reserved": ["SIZE_MAX", "UINT32_MAX"]},
    })
    return result


def safe_relative(path: object, label: str) -> str:
    require(isinstance(path, str) and path, f"{label} must be nonempty")
    require("\\" not in path and not Path(path).is_absolute() and
            ".." not in Path(path).parts, f"{label} must be normalized relative")
    return path


def fixture_hash(files: list[dict]) -> str:
    records = [{"path": item["path"], "role": item["role"],
                "bytes": item["bytes"], "sha256": item["sha256"]}
               for item in files]
    return sha256_bytes(json.dumps(records, separators=(",", ":"),
                                   ensure_ascii=False).encode("utf-8"))


def build_manifest() -> dict:
    fixtures = []
    for case in cases():
        files = case["files"]
        entries = []
        for path in sorted(files):
            data = files[path]
            manifest_path = f"{case['id']}/{path}"
            safe_relative(manifest_path, f"{case['id']} path")
            entries.append({
                "path": manifest_path,
                "role": "root" if path == "root.tc" else "import",
                "bytes": len(data),
                "sha256": sha256_bytes(data),
            })
        topology = copy.deepcopy(case["topology"])
        if case["kind"] == "source":
            require(sum(entry["role"] == "root" for entry in entries) == 1,
                    f"{case['id']} must have one root file")
            topology["module_members"] = [
                count_module_members(files[entry["path"].split("/", 1)[1]])
                for entry in entries
            ]
            require(sum(topology["module_members"]) == topology["members"],
                    f"{case['id']} module member counts are inconsistent")
        fixtures.append({
            "id": case["id"],
            "kind": case["kind"],
            "files": entries,
            "source_bytes": sum(item["bytes"] for item in entries),
            "sha256": fixture_hash(entries),
            "topology": topology,
            "materialized": True,
            "expected": case["expected"],
            "metadata": case["metadata"],
        })
    return {
        "schema": "tc-frontend-performance-boundaries-v1",
        "generator": {"path": GENERATOR_PATH,
                      "sha256": sha256_bytes(Path(__file__).read_bytes())},
        "fixtures": fixtures,
    }


def validate_manifest(manifest: dict) -> None:
    require(isinstance(manifest, dict) and
            set(manifest) == {"schema", "generator", "fixtures"},
            "boundary manifest fields differ")
    require(manifest["schema"] == "tc-frontend-performance-boundaries-v1",
            "boundary manifest schema drifted")
    generator = manifest["generator"]
    require(isinstance(generator, dict) and set(generator) == {"path", "sha256"},
            "boundary generator fields differ")
    require(generator["path"] == GENERATOR_PATH, "boundary generator path drifted")
    require(generator["sha256"] == sha256_bytes(Path(__file__).read_bytes()),
            "boundary generator hash drifted")
    require(manifest == build_manifest(), "boundary manifest differs from generated cases")


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def materialize(output_dir: Path, manifest: dict) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    generated = {item["id"]: item for item in cases()}
    for fixture in manifest["fixtures"]:
        if fixture["kind"] == "probe":
            continue
        case = generated[fixture["id"]]
        for entry in fixture["files"]:
            relative = entry["path"].split("/", 1)[1]
            atomic_write(output_dir / entry["path"], case["files"][relative])


def check_output(output_dir: Path, manifest: dict) -> None:
    for fixture in manifest["fixtures"]:
        if fixture["kind"] == "probe":
            continue
        for entry in fixture["files"]:
            path = output_dir / entry["path"]
            require(path.is_file() and not path.is_symlink(),
                    f"missing boundary fixture {path}")
            data = path.read_bytes()
            require(len(data) == entry["bytes"], f"boundary size mismatch {path}")
            require(sha256_bytes(data) == entry["sha256"],
                    f"boundary hash mismatch {path}")


def selftest() -> dict:
    first = build_manifest()
    second = build_manifest()
    require(first == second, "boundary generation is not deterministic")
    validate_manifest(first)
    negatives = 0
    for label, mutate in (
        ("hash", lambda value: value["fixtures"][0]["files"][0].__setitem__("sha256", "0" * 64)),
        ("path", lambda value: value["fixtures"][0]["files"][0].__setitem__("path", "../escape.tc")),
        ("expected", lambda value: value["fixtures"][2]["expected"].__setitem__("code", "TC_CE_UNDEFINED_NAME")),
    ):
        mutant = copy.deepcopy(first)
        mutate(mutant)
        try:
            validate_manifest(mutant)
        except BoundaryError:
            negatives += 1
            continue
        raise BoundaryError(f"selftest accepted {label}")
    return {"fixtures": len(first["fixtures"]), "negative_cases": negatives}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write-manifest", action="store_true")
    mode.add_argument("--selftest", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            result = selftest()
        else:
            manifest = build_manifest()
            validate_manifest(manifest)
            if args.write_manifest:
                atomic_write(args.manifest,
                             (json.dumps(manifest, indent=2) + "\n").encode("utf-8"))
                materialize(args.output_dir, manifest)
                result = {"written": str(args.manifest),
                          "fixtures": len(manifest["fixtures"])}
            else:
                require(args.manifest.is_file(), f"boundary manifest missing: {args.manifest}")
                stored = json.loads(args.manifest.read_text(encoding="utf-8"))
                validate_manifest(stored)
                materialize(args.output_dir, stored)
                check_output(args.output_dir, stored)
                result = {"checked": str(args.manifest),
                          "fixtures": len(stored["fixtures"])}
    except (BoundaryError, OSError, ValueError) as exc:
        print(f"frontend-performance boundaries: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
