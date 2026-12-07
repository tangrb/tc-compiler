#!/usr/bin/env python3
"""Validate adversarial-review evidence against the repository JSON schema."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "docs/gates/schemas/adversarial-review-evidence.schema.json"
EXAMPLE = ROOT / "tests/fixtures/adversarial_review/schema-example.json"


class EvidenceError(ValueError):
    pass


DATE_TIME_PATTERN = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]+)?(?:[Zz]|[+-][0-9]{2}:[0-9]{2})$"
)


def _matches_type(value, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "null":
        return value is None
    raise EvidenceError(f"unsupported schema type {expected!r}")


def _resolve(schema: dict, root: dict) -> dict:
    reference = schema.get("$ref")
    if reference is None:
        return schema
    if not reference.startswith("#/"):
        raise EvidenceError(f"unsupported schema reference {reference!r}")
    target = root
    for part in reference[2:].split("/"):
        target = target[part.replace("~1", "/").replace("~0", "~")]
    return target


def validate(value, schema: dict, root: dict | None = None, path: str = "$") -> None:
    if root is None:
        root = schema
    schema = _resolve(schema, root)
    expected = schema.get("type")
    if expected is not None and not _matches_type(value, expected):
        raise EvidenceError(f"{path}: expected {expected}")
    if "const" in schema and value != schema["const"]:
        raise EvidenceError(f"{path}: expected constant {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        raise EvidenceError(f"{path}: value is outside the allowed enum")
    if "pattern" in schema and isinstance(value, str) and \
            re.search(schema["pattern"], value) is None:
        raise EvidenceError(f"{path}: string does not match {schema['pattern']!r}")
    if "minLength" in schema and isinstance(value, str) and \
            len(value) < schema["minLength"]:
        raise EvidenceError(f"{path}: string is shorter than {schema['minLength']}")
    if "maxLength" in schema and isinstance(value, str) and \
            len(value) > schema["maxLength"]:
        raise EvidenceError(f"{path}: string is longer than {schema['maxLength']}")
    if "minimum" in schema and isinstance(value, (int, float)) and \
            not isinstance(value, bool) and value < schema["minimum"]:
        raise EvidenceError(f"{path}: value is below minimum {schema['minimum']}")
    if schema.get("format") == "date-time" and isinstance(value, str):
        if DATE_TIME_PATTERN.fullmatch(value) is None:
            raise EvidenceError(f"{path}: invalid date-time")
        normalized = value[:-1] + "+00:00" if value[-1] in "Zz" else value
        try:
            datetime.fromisoformat(normalized)
        except ValueError as exc:
            raise EvidenceError(f"{path}: invalid date-time") from exc
    if isinstance(value, dict):
        for required in schema.get("required", []):
            if required not in value:
                raise EvidenceError(f"{path}: missing required property {required!r}")
        properties = schema.get("properties", {})
        for name, child in value.items():
            if name in properties:
                validate(child, properties[name], root, f"{path}.{name}")
    if isinstance(value, list) and "items" in schema:
        for index, child in enumerate(value):
            validate(child, schema["items"], root, f"{path}[{index}]")


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise EvidenceError(f"cannot read JSON {path}: {exc}") from exc


def check(schema_path: Path, evidence_path: Path) -> None:
    schema = load_json(schema_path)
    evidence = load_json(evidence_path)
    validate(evidence, schema)


def selftest() -> int:
    check(SCHEMA, EXAMPLE)
    invalid = load_json(EXAMPLE)
    invalid["commit"] = "not-a-commit"
    try:
        validate(invalid, load_json(SCHEMA))
    except EvidenceError:
        pass
    else:
        raise EvidenceError("selftest accepted an invalid commit")
    invalid = load_json(EXAMPLE)
    del invalid["toolchain"]
    try:
        validate(invalid, load_json(SCHEMA))
    except EvidenceError:
        pass
    else:
        raise EvidenceError("selftest accepted a missing toolchain")
    print("review evidence schema: valid example accepted; invalid examples rejected")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", type=Path, default=SCHEMA)
    parser.add_argument("--check", type=Path)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.check is None:
        parser.error("--check or --selftest is required")
    check(args.schema, args.check)
    print(f"review evidence schema: {args.check} is valid")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except EvidenceError as error:
        print(f"review evidence schema: {error}", file=sys.stderr)
        raise SystemExit(1)
