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


def _reject_json_constant(value: str):
    raise EvidenceError(f"invalid JSON constant {value!r}")


def _unique_object(pairs):
    value = {}
    for key, child in pairs:
        if key in value:
            raise EvidenceError(f"duplicate JSON object key {key!r}")
        value[key] = child
    return value


def _json_equal(left, right) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, list):
        return len(left) == len(right) and all(
            _json_equal(a, b) for a, b in zip(left, right))
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            _json_equal(left[key], right[key]) for key in left)
    return left == right


DATE_TIME_PATTERN = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]+)?(?:[Zz]|[+-][0-9]{2}:[0-9]{2})$"
)
SUPPORTED_SCHEMA_KEYWORDS = frozenset({
    "$schema", "$id", "$ref", "$defs", "title", "description", "type",
    "const", "enum", "pattern", "minLength", "maxLength", "minimum",
    "maximum", "format", "required", "properties", "items", "minItems",
    "maxItems", "uniqueItems", "additionalProperties", "allOf", "anyOf", "oneOf",
    "contains", "if", "then", "else",
})


def _matches_type(value, expected) -> bool:
    if isinstance(expected, list):
        return any(_matches_type(value, item) for item in expected)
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
    try:
        for part in reference[2:].split("/"):
            target = target[part.replace("~1", "/").replace("~0", "~")]
    except (KeyError, TypeError) as exc:
        raise EvidenceError(f"unresolved schema reference {reference!r}") from exc
    return target


def _schema_matches(value: object, schema: dict, root: dict, path: str) -> bool:
    try:
        validate(value, schema, root, path)
    except EvidenceError:
        return False
    return True


def validate(value, schema: dict, root: dict | None = None, path: str = "$") -> None:
    if root is None:
        root = schema
    if not isinstance(schema, dict):
        raise EvidenceError(f"{path}: schema must be an object")
    schema = _resolve(schema, root)
    if not isinstance(schema, dict):
        raise EvidenceError(f"{path}: resolved schema must be an object")
    if "items" in schema and not isinstance(schema["items"], dict):
        raise EvidenceError(f"{path}: items schema must be an object")
    unsupported = sorted(set(schema) - SUPPORTED_SCHEMA_KEYWORDS)
    if unsupported:
        raise EvidenceError(f"{path}: unsupported schema keyword(s): {', '.join(unsupported)}")
    if "format" in schema and schema["format"] != "date-time":
        raise EvidenceError(f"{path}: unsupported schema format {schema['format']!r}")
    expected = schema.get("type")
    if expected is not None and not _matches_type(value, expected):
        raise EvidenceError(f"{path}: expected {expected}")
    if "const" in schema and not _json_equal(value, schema["const"]):
        raise EvidenceError(f"{path}: expected constant {schema['const']!r}")
    if "enum" in schema and not any(_json_equal(value, item) for item in schema["enum"]):
        raise EvidenceError(f"{path}: value is outside the allowed enum")
    if "pattern" in schema and isinstance(value, str):
        try:
            matched = re.search(schema["pattern"], value) is not None
        except re.error as exc:
            raise EvidenceError(f"{path}: invalid schema pattern") from exc
        if not matched:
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
    if "maximum" in schema and isinstance(value, (int, float)) and \
            not isinstance(value, bool) and value > schema["maximum"]:
        raise EvidenceError(f"{path}: value is above maximum {schema['maximum']}")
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
            elif schema.get("additionalProperties") is False:
                raise EvidenceError(f"{path}: unexpected property {name!r}")
            elif isinstance(schema.get("additionalProperties"), dict):
                validate(child, schema["additionalProperties"], root, f"{path}.{name}")
    if isinstance(value, list) and "items" in schema:
        for index, child in enumerate(value):
            validate(child, schema["items"], root, f"{path}[{index}]")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            raise EvidenceError(f"{path}: too few items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            raise EvidenceError(f"{path}: too many items")
        if schema.get("uniqueItems") is True:
            for index, child in enumerate(value):
                if any(_json_equal(child, previous) for previous in value[:index]):
                    raise EvidenceError(f"{path}: duplicate array item")
        if "contains" in schema and not any(
                _schema_matches(child, schema["contains"], root, f"{path}[{index}]")
                for index, child in enumerate(value)):
            raise EvidenceError(f"{path}: required contains item is missing")
    for child in schema.get("allOf", []):
        validate(value, child, root, path)
    if "anyOf" in schema and not any(
            _schema_matches(value, child, root, path) for child in schema["anyOf"]):
        raise EvidenceError(f"{path}: no anyOf alternative matched")
    if "oneOf" in schema and sum(
            _schema_matches(value, child, root, path) for child in schema["oneOf"]) != 1:
        raise EvidenceError(f"{path}: expected exactly one oneOf alternative to match")
    if "if" in schema and _schema_matches(value, schema["if"], root, path):
        if "then" in schema:
            validate(value, schema["then"], root, path)
    elif "if" in schema and "else" in schema:
        validate(value, schema["else"], root, path)


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"),
                          object_pairs_hook=_unique_object,
                          parse_constant=_reject_json_constant)
    except (OSError, ValueError) as exc:
        raise EvidenceError(f"cannot read JSON {path}: {exc}") from exc


def validate_evidence(value, schema: dict, root: dict | None = None) -> None:
    if root is None:
        root = schema
    validate(value, schema, root)

    def check_result(item: dict, path: str, require_positive: bool = False) -> None:
        status = item["result"]
        total = item["total"]
        failed = item["failed"]
        if failed > total:
            raise EvidenceError(f"{path}: failed count exceeds total")
        if status == "success" and failed != 0:
            raise EvidenceError(f"{path}: success cannot contain failures")
        if status == "not_run" and (total != 0 or failed != 0):
            raise EvidenceError(f"{path}: not_run requires zero counts")
        if require_positive and status == "success" and total <= 0:
            raise EvidenceError(f"{path}: success requires a positive test count")

    local = value["local_validation"]
    check_result(local["build"], "$.local_validation.build")
    for name in ("ctest", "closeout", "asan_ubsan"):
        check_result(local[name], f"$.local_validation.{name}", require_positive=True)
    for index, item in enumerate(value["extra_tests"]):
        check_result(item["result"], f"$.extra_tests[{index}].result")

    if not value["decision"]["technical_readiness"]:
        return
    if value["worktree_dirty"]:
        raise EvidenceError("$.worktree_dirty: technical readiness requires a clean worktree")
    for name, item in local.items():
        if item["result"] != "success":
            raise EvidenceError(
                f"$.local_validation.{name}: technical readiness requires success")
    for index, item in enumerate(value["remote_validation"]):
        if item["result"] != "success":
            raise EvidenceError(
                f"$.remote_validation[{index}].result: technical readiness requires success")
        if item["commit"] != value["commit"]:
            raise EvidenceError(
                f"$.remote_validation[{index}].commit: technical readiness commit mismatch")
    for index, item in enumerate(value["extra_tests"]):
        if item["result"]["result"] != "success":
            raise EvidenceError(
                f"$.extra_tests[{index}].result: technical readiness requires success")


def check(schema_path: Path, evidence_path: Path) -> None:
    schema = load_json(schema_path)
    evidence = load_json(evidence_path)
    validate_evidence(evidence, schema)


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
    invalid = load_json(EXAMPLE)
    invalid["unexpected"] = True
    try:
        validate(invalid, {"type": "object", "additionalProperties": False})
    except EvidenceError:
        pass
    else:
        raise EvidenceError("selftest accepted an additional property")
    for name, mutate in (
            ("boolean schema", lambda value: value.__setitem__("schema", True)),
            ("success with failures", lambda value: value["local_validation"]["closeout"].update(
                result="success", total=51, failed=1)),
            ("dirty readiness", lambda value: value.__setitem__("worktree_dirty", True))):
        invalid = load_json(EXAMPLE)
        mutate(invalid)
        try:
            validate_evidence(invalid, load_json(SCHEMA))
        except EvidenceError:
            pass
        else:
            raise EvidenceError(f"selftest accepted {name}")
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
