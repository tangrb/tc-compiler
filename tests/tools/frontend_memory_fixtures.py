#!/usr/bin/env python3
"""Generate deterministic 0.0.52 frontend-memory pressure fixtures."""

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
DEFAULT_OUTPUT = ROOT / ".tmp/frontend_memory"
DEFAULT_MANIFEST = ROOT / "tests/fixtures/frontend_memory/manifest.json"
FIXTURES = (
    ("FM-00", "fm-00.tc", 524288),
    ("FM-14", "fm-14.tc", 1048576),
    ("FM-15", "fm-15.tc", 4194304),
    ("FM-SMALL", "fm-small.tc", 38),
)
SMALL_SOURCE = (
    b"#program\n"
    b"var x: int32 = copy int32, 1\n"
)


class FixtureError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise FixtureError(message)


def generate(fixture_id: str, target_bytes: int) -> tuple[bytes, dict[str, int]]:
    prefixes = {item[0]: item[2] for item in FIXTURES}
    require(fixture_id in prefixes, f"unknown fixture {fixture_id}")
    require(target_bytes == prefixes[fixture_id], f"wrong target size for {fixture_id}")
    if fixture_id == "FM-SMALL":
        require(len(SMALL_SOURCE) == target_bytes, "small fixture size drifted")
        return SMALL_SOURCE, {
            "top_level_vars": 1, "functions": 0, "structs": 0, "imports": 0,
        }
    data = bytearray(b"#program\n")
    count = 0
    while True:
        line = f"var v{count:06d}: int32 = copy int32, 0\n".encode("ascii")
        if len(data) + len(line) > target_bytes:
            break
        data.extend(line)
        count += 1
    remaining = target_bytes - len(data)
    if remaining < 4:
        require(count > 0, "fixture target is too small")
        last = f"var v{count - 1:06d}: int32 = copy int32, 0\n".encode("ascii")
        del data[-len(last):]
        count -= 1
        remaining = target_bytes - len(data)
    if remaining:
        require(remaining >= 4, "cannot align fixture with comment padding")
        data.extend(b"///" + b"x" * (remaining - 4) + b"\n")
    require(len(data) == target_bytes, "generated fixture size mismatch")
    topology = {
        "top_level_vars": count,
        "functions": 0,
        "structs": 0,
        "imports": 0,
    }
    return bytes(data), topology


def build_manifest() -> dict:
    generator_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    fixtures = []
    for fixture_id, name, size in FIXTURES:
        data, topology = generate(fixture_id, size)
        fixtures.append({
            "id": fixture_id,
            "path": name,
            "source_bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "topology": topology,
        })
    return {
        "schema": "tc-frontend-memory-fixtures-v1",
        "generator": {"path": "tests/tools/frontend_memory_fixtures.py", "sha256": generator_hash},
        "fixtures": fixtures,
    }


def validate_manifest(manifest: dict) -> None:
    require(isinstance(manifest, dict) and set(manifest) == {"schema", "generator", "fixtures"},
            "manifest fields differ")
    require(manifest["schema"] == "tc-frontend-memory-fixtures-v1", "manifest schema drifted")
    generator = manifest["generator"]
    require(isinstance(generator, dict) and set(generator) == {"path", "sha256"},
            "generator fields differ")
    require(generator["path"] == "tests/tools/frontend_memory_fixtures.py",
            "generator path drifted")
    require(generator["sha256"] == hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "generator hash drifted")
    require(isinstance(manifest["fixtures"], list) and
            [item.get("id") for item in manifest["fixtures"]] == [item[0] for item in FIXTURES],
            "fixture list/order drifted")
    for expected, item in zip(FIXTURES, manifest["fixtures"]):
        fixture_id, name, size = expected
        require(set(item) == {"id", "path", "source_bytes", "sha256", "topology"},
                f"{fixture_id} fields differ")
        require(item["path"] == name and item["source_bytes"] == size,
                f"{fixture_id} identity drifted")
        data, topology = generate(fixture_id, size)
        require(item["sha256"] == hashlib.sha256(data).hexdigest(),
                f"{fixture_id} hash drifted")
        require(item["topology"] == topology, f"{fixture_id} topology drifted")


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
    for fixture_id, name, size in FIXTURES:
        data, _ = generate(fixture_id, size)
        atomic_write(output_dir / name, data)


def check_output(output_dir: Path, manifest: dict) -> None:
    for item in manifest["fixtures"]:
        path = output_dir / item["path"]
        require(path.is_file(), f"missing materialized fixture {path}")
        data = path.read_bytes()
        require(len(data) == item["source_bytes"], f"fixture size mismatch {path}")
        require(hashlib.sha256(data).hexdigest() == item["sha256"],
                f"fixture hash mismatch {path}")


def selftest() -> dict:
    first = build_manifest()
    second = build_manifest()
    require(first == second, "fixture generation is not deterministic")
    validate_manifest(first)
    negatives = 0
    for label, mutate in (
        ("hash", lambda value: value["fixtures"][0].__setitem__("sha256", "0" * 64)),
        ("path", lambda value: value["fixtures"][0].__setitem__("path", "../escape.tc")),
        ("topology", lambda value: value["fixtures"][0]["topology"].__setitem__("top_level_vars", 0)),
    ):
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
                atomic_write(args.manifest, (json.dumps(manifest, indent=2) + "\n").encode())
                materialize(args.output_dir, manifest)
                result = {"written": str(args.manifest), "fixtures": len(manifest["fixtures"])}
            else:
                require(args.manifest.is_file(), f"manifest missing: {args.manifest}")
                stored = json.loads(args.manifest.read_text(encoding="utf-8"))
                validate_manifest(stored)
                require(stored == manifest, "manifest differs from generated fixtures")
                materialize(args.output_dir, stored)
                check_output(args.output_dir, stored)
                result = {"checked": str(args.manifest), "fixtures": len(stored["fixtures"])}
    except (FixtureError, OSError, ValueError) as exc:
        print(f"frontend-memory fixtures: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
