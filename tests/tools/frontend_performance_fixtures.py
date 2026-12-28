#!/usr/bin/env python3
"""Generate deterministic 0.0.53 frontend-performance fixtures and manifests."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / ".tmp/frontend_performance"
DEFAULT_MANIFEST = ROOT / "tests/fixtures/frontend_performance/manifest.json"
GENERATOR_PATH = "tests/tools/frontend_performance_fixtures.py"
SCALES = (("05", 524288), ("10", 1048576), ("20", 2097152), ("40", 4194304))
CATEGORIES = ("TOP", "FUN", "STRUCT", "CALL", "CTLOCAL", "SWITCH", "LONGID", "COMMENT")
IMPORT_COUNTS = (1, 4, 16, 32, 64, 128, 256)
SMALL_SOURCE = b"#program\nvar x: int32 = copy int32, 1\n"


class FixtureError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise FixtureError(message)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def empty_topology() -> dict[str, int]:
    return {
        "modules": 0,
        "members": 0,
        "fields": 0,
        "locals": 0,
        "ct_locals": 0,
        "functions": 0,
        "statics": 0,
        "labels": 0,
        "source_files": 0,
        "module_members": [],
    }


def add_topology(topology: dict[str, int], **values: int) -> None:
    for key, value in values.items():
        topology[key] += value


def count_module_members(data: bytes) -> int:
    prefixes = (b"import ", b"struct ", b"public struct ", b"const ",
                b"public const ", b"static var ", b"public static var ",
                b"func ", b"public func ")
    count = 0
    depth = 0
    for line in data.splitlines():
        stripped = line.strip()
        if stripped == b"end":
            depth = max(0, depth - 1)
            continue
        if depth:
            continue
        if stripped.startswith(prefixes):
            count += 1
            if stripped.startswith((b"struct ", b"public struct ",
                                    b"func ", b"public func ")):
                depth += 1
    return count


def padded_name(prefix: str, index: int, length: int) -> str:
    stem = f"{prefix}{index:06d}"
    require(len(stem) < length, "identifier padding is too short")
    return stem + "x" * (length - len(stem))


def pad_to(target: int, data: bytearray) -> bytes:
    remaining = target - len(data)
    require(remaining >= 0, "generated fixture exceeds target size")
    if remaining:
        data.extend(b" " * remaining)
    return bytes(data)


def single_file(kind: str, target_bytes: int) -> tuple[dict[str, bytes], dict[str, int]]:
    topology = empty_topology()
    add_topology(topology, modules=1, source_files=1)
    if kind == "SMALL":
        require(len(SMALL_SOURCE) == target_bytes, "small fixture size drifted")
        add_topology(topology, locals=1)
        return {"root.tc": SMALL_SOURCE}, topology
    if kind == "COMMENT":
        data = bytearray(b"#program\n")
        line = b"///" + b"c" * 120 + b"\n"
        while len(data) + len(line) <= target_bytes:
            data.extend(line)
        add_topology(topology, locals=0)
        return {"root.tc": pad_to(target_bytes, data)}, topology
    if kind == "TOP":
        lib = bytearray(b"#lib\n")
        root = bytearray(b"#program\nimport lib\n")
        declarations: list[tuple[str, bool]] = []
        index = 0
        while True:
            name = padded_name("C" if index % 2 == 0 else "S", index, 512)
            if index % 2 == 0:
                line = f"public const {name}: int32 = {index}\n".encode("ascii")
            else:
                line = f"public static var {name}: int32 = {index}\n".encode("ascii")
            if len(lib) + len(root) + len(line) > target_bytes // 2:
                break
            lib.extend(line)
            declarations.append((name, index % 2 == 1))
            add_topology(topology, members=1, statics=1 if index % 2 else 0)
            index += 1
        for name, _ in declarations:
            reference = f"var u{name[1:]}: int32 = copy int32, lib.{name}\n".encode("ascii")
            if len(lib) + len(root) + len(reference) > target_bytes:
                break
            root.extend(reference)
            add_topology(topology, locals=1)
        add_topology(topology, modules=1, source_files=1, members=1)
        return {"lib.tc": pad_to(target_bytes - len(root), lib),
                "root.tc": bytes(root)}, topology
    if kind == "FUN":
        lib = bytearray(b"#lib\n")
        root = bytearray(b"#program\nimport lib\n")
        functions: list[str] = []
        index = 0
        while True:
            name = padded_name("f", index, 256)
            block = (
                f"public func {name}(x: int32) int32 then\n"
                f"var r{index:06d}: int32 = add int32, x, 1\n"
                f"_ = return r{index:06d}\n"
                "end\n"
            ).encode("ascii")
            if len(lib) + len(root) + len(block) > target_bytes // 2:
                break
            lib.extend(block)
            functions.append(name)
            add_topology(topology, members=1, functions=1, locals=1)
            index += 1
        for index, name in enumerate(functions):
            call = f"var r{index:06d}: int32 = call lib.{name}, 1\n".encode("ascii")
            if len(lib) + len(root) + len(call) > target_bytes:
                break
            root.extend(call)
            add_topology(topology, locals=1)
        add_topology(topology, modules=1, source_files=1, members=1)
        return {"lib.tc": pad_to(target_bytes - len(root), lib),
                "root.tc": bytes(root)}, topology
    if kind == "LONGID":
        lib = bytearray(b"#lib\n")
        root = bytearray(b"#program\nimport lib\n")
        functions: list[str] = []
        index = 0
        while True:
            name = padded_name("f", index, 4096)
            block = (
                f"public func {name}(x: int32) int32 then\n"
                f"var r{index:06d}: int32 = add int32, x, 1\n"
                f"_ = return r{index:06d}\n"
                "end\n"
            ).encode("ascii")
            if len(lib) + len(root) + len(block) > target_bytes // 2:
                break
            lib.extend(block)
            functions.append(name)
            add_topology(topology, members=1, functions=1, locals=1)
            index += 1
        for index, name in enumerate(functions):
            call = f"var r{index:06d}: int32 = call lib.{name}, 1\n".encode("ascii")
            if len(lib) + len(root) + len(call) > target_bytes:
                break
            root.extend(call)
            add_topology(topology, locals=1)
        add_topology(topology, modules=1, source_files=1, members=1)
        return {"lib.tc": pad_to(target_bytes - len(root), lib),
                "root.tc": bytes(root)}, topology
    if kind == "STRUCT":
        data = bytearray(b"#program\n")
        fields = 32
        index = 0
        while True:
            name = padded_name("S", index, 128)
            lines = [f"struct {name} then\n"]
            for field in range(fields):
                field_name = padded_name("f", field, 64)
                lines.append(f"var {field_name}: int32\n")
            lines.append("end\n")
            block = "".join(lines).encode("ascii")
            if len(data) + len(block) > target_bytes // 2:
                break
            data.extend(block)
            add_topology(topology, members=1, fields=fields)
            index += 1
        for struct_index in range(index):
            name = padded_name("S", struct_index, 128)
            field_name = padded_name("f", fields - 1, 64)
            args = ", ".join(str(value) for value in range(fields))
            use = (
                f"var s{struct_index:06d}: {name} = make {name}, {args}\n"
                f"var v{struct_index:06d}: int32 = copy int32, s{struct_index:06d}.{field_name}\n"
            ).encode("ascii")
            if len(data) + len(use) > target_bytes:
                break
            data.extend(use)
            add_topology(topology, locals=2)
        return {"root.tc": pad_to(target_bytes, data)}, topology
    if kind == "SWITCH":
        label_counts = {"05": 64, "10": 128, "20": 256, "40": 512}
        suffix = next((key for key, value in SCALES if value == target_bytes), None)
        require(suffix is not None, "switch fixture has an unknown target size")
        count = label_counts[suffix]
        labels = [padded_name("L", index, 256) for index in range(count)]
        lib = bytearray(
            b"#lib\n"
            b"public func f() void then\n"
            b"var x: int32 = copy int32, 0\n"
        )
        lib.extend(("_ = switch x, " + ", ".join(labels) + "\n").encode("ascii"))
        for index, label in enumerate(labels):
            lib.extend(f"label {label}:\n".encode("ascii"))
            if index + 1 < count:
                lib.extend(f"_ = br {labels[index + 1]}\n".encode("ascii"))
            else:
                lib.extend(b"_ = return\n")
            add_topology(topology, labels=1)
        lib.extend(b"end\n")
        root = bytearray(b"#program\nimport lib\n_ = call lib.f\n")
        add_topology(topology, modules=1, source_files=1, members=2,
                     functions=1, locals=1)
        return {"lib.tc": pad_to(target_bytes - len(root), lib),
                "root.tc": bytes(root)}, topology
    if kind == "CTLOCAL":
        counts = {"05": 64, "10": 128, "20": 256, "40": 512}
        suffix = next((key for key, value in SCALES if value == target_bytes), None)
        require(suffix is not None, "CT-local fixture has an unknown target size")
        count = counts[suffix]
        lib = bytearray(b"#lib\npublic func f() int32 then\n")
        for index in range(count):
            if index == 0:
                lib.extend(b"const c000000: int32 = 1\n")
            else:
                lib.extend(
                    f"const c{index:06d}: int32 = add int32, c{index - 1:06d}, 1\n"
                    .encode("ascii"))
        lib.extend(f"_ = return c{count - 1:06d}\nend\n".encode("ascii"))
        root = bytearray(b"#program\nimport lib\nvar r: int32 = call lib.f\n")
        add_topology(topology, modules=1, source_files=1, members=2,
                     functions=1, locals=count, ct_locals=count)
        return {"lib.tc": pad_to(target_bytes - len(root), lib),
                "root.tc": bytes(root)}, topology
    raise FixtureError(f"unsupported single-file kind {kind}")


def generate_calls(target_bytes: int) -> tuple[dict[str, bytes], dict[str, int]]:
    topology = empty_topology()
    add_topology(topology, modules=2, source_files=2, members=1)
    lib = bytearray(b"#lib\n")
    root = bytearray(b"#program\nimport lib\n")
    index = 0
    while True:
        name = padded_name("f", index, 256)
        declaration = (
            f"public func {name}(a: int32, b: int32, c: int32, d: int32) int32 then\n"
            f"var r{index:06d}: int32 = add int32, a, b\n"
            f"_ = return r{index:06d}\n"
            "end\n"
        ).encode("ascii")
        call = f"var r{index:06d}: int32 = call lib.{name}, 1, 2, 3, 4\n".encode("ascii")
        if len(lib) + len(root) + len(declaration) + len(call) > target_bytes:
            break
        lib.extend(declaration)
        root.extend(call)
        add_topology(topology, members=1, functions=1, locals=2)
        index += 1
    return {"lib.tc": pad_to(target_bytes - len(root), lib),
            "root.tc": bytes(root)}, topology


def generate_imports(module_count: int) -> tuple[dict[str, bytes], dict[str, int]]:
    topology = empty_topology()
    add_topology(topology, modules=module_count, source_files=module_count)
    if module_count == 1:
        return {"root.tc": b"#program\n"}, topology
    root = bytearray(b"#program\n")
    files: dict[str, bytes] = {}
    for index in range(module_count - 1):
        module_name = f"lib{index:03d}"
        root.extend(f"import {module_name}\n".encode("ascii"))
        function_name = f"f{index:03d}"
        lib = (
            f"#lib\npublic func {function_name}() int32 then\n"
            f"_ = return {index}\n"
            "end\n"
        ).encode("ascii")
        files[f"{module_name}.tc"] = lib
        add_topology(topology, members=2, functions=1, locals=1)
    for index in range(module_count - 1):
        module_name = f"lib{index:03d}"
        function_name = f"f{index:03d}"
        root.extend(f"var r{index:03d}: int32 = call {module_name}.{function_name}\n".encode("ascii"))
    files["root.tc"] = bytes(root)
    return files, topology


def fixture_specs() -> list[tuple[str, str, int | None]]:
    specs: list[tuple[str, str, int | None]] = [("FP-SMALL", "SMALL", 38)]
    for category in CATEGORIES:
        for suffix, size in SCALES:
            specs.append((f"FP-{category}-{suffix}", category, size))
    for count in IMPORT_COUNTS:
        specs.append((f"FP-IMPORT-{count:03d}", "IMPORT", None))
    return specs


def generate_fixture(fixture_id: str) -> tuple[dict[str, bytes], dict[str, int]]:
    for expected_id, kind, size in fixture_specs():
        if expected_id != fixture_id:
            continue
        if kind == "CALL":
            require(size is not None, "call fixture has no target size")
            return generate_calls(size)
        if kind == "IMPORT":
            count = int(fixture_id.rsplit("-", 1)[1])
            return generate_imports(count)
        require(size is not None, f"{fixture_id} has no target size")
        return single_file(kind, size)
    raise FixtureError(f"unknown fixture {fixture_id}")


def safe_relative(path: object, label: str) -> str:
    require(isinstance(path, str) and path, f"{label} must be nonempty")
    require("\\" not in path and not Path(path).is_absolute() and
            ".." not in Path(path).parts, f"{label} must be normalized relative")
    return path


def fixture_hash(files: list[dict]) -> str:
    records = [
        {"path": item["path"], "role": item["role"], "bytes": item["bytes"],
         "sha256": item["sha256"]}
        for item in files
    ]
    return sha256_bytes(json.dumps(records, separators=(",", ":"),
                                   ensure_ascii=False).encode("utf-8"))


def build_manifest() -> dict:
    generator_hash = sha256_bytes(Path(__file__).read_bytes())
    fixtures = []
    for fixture_id, _, _ in fixture_specs():
        files, topology = generate_fixture(fixture_id)
        entries = []
        for path in sorted(files):
            data = files[path]
            manifest_path = f"{fixture_id}/{path}"
            safe_relative(manifest_path, f"{fixture_id} path")
            entries.append({
                "path": manifest_path,
                "role": "root" if path == "root.tc" else "import",
                "bytes": len(data),
                "sha256": sha256_bytes(data),
            })
        require(sum(entry["role"] == "root" for entry in entries) == 1,
                f"{fixture_id} must have one root file")
        topology["module_members"] = [
            count_module_members(files[entry["path"].split("/", 1)[1]])
            for entry in entries
        ]
        require(sum(topology["module_members"]) == topology["members"],
                f"{fixture_id} module member counts are inconsistent")
        fixtures.append({
            "id": fixture_id,
            "files": entries,
            "source_bytes": sum(item["bytes"] for item in entries),
            "sha256": fixture_hash(entries),
            "topology": topology,
            "materialized": True,
        })
    return {
        "schema": "tc-frontend-performance-fixtures-v1",
        "generator": {"path": GENERATOR_PATH, "sha256": generator_hash},
        "fixtures": fixtures,
    }


def validate_manifest(manifest: dict) -> None:
    require(isinstance(manifest, dict) and
            set(manifest) == {"schema", "generator", "fixtures"},
            "manifest fields differ")
    require(manifest["schema"] == "tc-frontend-performance-fixtures-v1",
            "manifest schema drifted")
    generator = manifest["generator"]
    require(isinstance(generator, dict) and set(generator) == {"path", "sha256"},
            "generator fields differ")
    require(generator["path"] == GENERATOR_PATH, "generator path drifted")
    require(generator["sha256"] == sha256_bytes(Path(__file__).read_bytes()),
            "generator hash drifted")
    expected_ids = [item[0] for item in fixture_specs()]
    fixtures = manifest["fixtures"]
    require(isinstance(fixtures, list) and
            [item.get("id") for item in fixtures] == expected_ids,
            "fixture list/order drifted")
    for fixture in fixtures:
        fixture_id = fixture["id"]
        require(set(fixture) == {"id", "files", "source_bytes", "sha256",
                                 "topology", "materialized"},
                f"{fixture_id} fields differ")
        files, topology = generate_fixture(fixture_id)
        expected_entries = []
        for path in sorted(files):
            data = files[path]
            manifest_path = f"{fixture_id}/{path}"
            expected_entries.append({
                "path": manifest_path,
                "role": "root" if path == "root.tc" else "import",
                "bytes": len(data),
                "sha256": sha256_bytes(data),
            })
        topology["module_members"] = [
            count_module_members(files[entry["path"].split("/", 1)[1]])
            for entry in expected_entries
        ]
        require(sum(topology["module_members"]) == topology["members"],
                f"{fixture_id} module member counts are inconsistent")
        require(fixture["files"] == expected_entries,
                f"{fixture_id} file set or hashes drifted")
        require(fixture["source_bytes"] == sum(len(data) for data in files.values()),
                f"{fixture_id} source size drifted")
        require(fixture["sha256"] == fixture_hash(expected_entries),
                f"{fixture_id} aggregate hash drifted")
        require(fixture["topology"] == topology, f"{fixture_id} topology drifted")
        require(fixture["materialized"] is True, f"{fixture_id} is not materialized")
        paths = [entry["path"] for entry in fixture["files"]]
        require(len(paths) == len(set(paths)), f"{fixture_id} has duplicate paths")
        for path in paths:
            safe_relative(path, f"{fixture_id} path")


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
    for fixture in manifest["fixtures"]:
        files, _ = generate_fixture(fixture["id"])
        for entry in fixture["files"]:
            relative = entry["path"].split("/", 1)[1]
            atomic_write(output_dir / entry["path"], files[relative])


def check_output(output_dir: Path, manifest: dict) -> None:
    for fixture in manifest["fixtures"]:
        for entry in fixture["files"]:
            path = output_dir / entry["path"]
            require(path.is_file() and not path.is_symlink(),
                    f"missing or non-regular materialized fixture {path}")
            data = path.read_bytes()
            require(len(data) == entry["bytes"], f"fixture size mismatch {path}")
            require(sha256_bytes(data) == entry["sha256"],
                    f"fixture hash mismatch {path}")


def selftest() -> dict:
    first = build_manifest()
    second = build_manifest()
    require(first == second, "fixture generation is not deterministic")
    validate_manifest(first)
    negatives = 0
    mutations = (
        ("hash", lambda value: value["fixtures"][0]["files"][0].__setitem__("sha256", "0" * 64)),
        ("path", lambda value: value["fixtures"][0]["files"][0].__setitem__("path", "../escape.tc")),
        ("role", lambda value: value["fixtures"][0]["files"][0].__setitem__("role", "import")),
        ("topology", lambda value: value["fixtures"][0]["topology"].__setitem__("modules", 0)),
        ("aggregate", lambda value: value["fixtures"][0].__setitem__("sha256", "0" * 64)),
    )
    for label, mutate in mutations:
        mutant = copy.deepcopy(first)
        mutate(mutant)
        try:
            validate_manifest(mutant)
        except FixtureError:
            negatives += 1
            continue
        raise FixtureError(f"selftest accepted {label}")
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
                require(args.manifest.is_file(), f"manifest missing: {args.manifest}")
                stored = json.loads(args.manifest.read_text(encoding="utf-8"))
                validate_manifest(stored)
                require(stored == manifest, "manifest differs from generated fixtures")
                materialize(args.output_dir, stored)
                check_output(args.output_dir, stored)
                result = {"checked": str(args.manifest),
                          "fixtures": len(stored["fixtures"])}
    except (FixtureError, OSError, ValueError) as exc:
        print(f"frontend-performance fixtures: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
