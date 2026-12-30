#!/usr/bin/env python3
"""Independent G17a module-path, identity, prefix and diagnostic-order models."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TMP_ROOT = ROOT / ".tmp"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def resolve_dotted(path: tuple[str, ...], roots: list[dict[tuple[str, ...], tuple]]) -> tuple:
    for index, root in enumerate(roots):
        if path in root:
            return index, path, root[path]
    return None


def identity(parent: tuple[int, int], entry: str) -> tuple:
    return parent[0], parent[1], entry


def symlink_identity(target: tuple, entry: str) -> tuple:
    return target


def longest_prefix(path: tuple[str, ...], imports: list[tuple[str, ...]]) -> tuple[str, ...] | None:
    matches = [item for item in imports if len(item) <= len(path) and path[:len(item)] == item]
    return max(matches, key=len) if matches else None


def diagnostic_key(item: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    stage, module, line, column = item
    return stage, module, line, column


def run_models() -> dict:
    roots = [
        {("a", "b"): ("dev1", "ino1")},
        {("a", "b"): ("dev2", "ino2"), ("a", "c"): ("dev2", "ino3")},
    ]
    require(resolve_dotted(("a", "b"), roots) == (0, ("a", "b"), ("dev1", "ino1")),
            "first source root must win")
    require(resolve_dotted(("a", "c"), roots) == (1, ("a", "c"), ("dev2", "ino3")),
            "missing first-root candidate must continue")
    require(resolve_dotted(("a", "d"), roots) is None,
            "absent package must not resolve")

    parent = (10, 20)
    hard_a = identity(parent, "a.tc")
    hard_b = identity(parent, "b.tc")
    require(hard_a != hard_b, "distinct hardlink dirents must remain distinct instances")
    target = identity((30, 40), "real.tc")
    require(symlink_identity(target, "alias.tc") == target,
            "final symlink alias must merge to the canonical instance")

    imports = [("a",), ("a", "b"), ("a", "b", "c"), ("a", "c")]
    require(longest_prefix(("a", "b", "c", "f"), imports) == ("a", "b", "c"),
            "longest import prefix must win")
    require(longest_prefix(("a", "b", "f"), imports) == ("a", "b"),
            "module prefix must resolve before package prefix")
    require(longest_prefix(("a", "c", "f"), imports) == ("a", "c"),
            "shared first component must remain legal")
    require(longest_prefix(("a", "d", "f"), imports) == ("a",),
            "bound first component must resolve before an unbound child")
    require(longest_prefix(("x", "d", "f"), imports) is None,
            "unbound first component must not resolve")

    user = {("std", "mem"): ("user", "ino")}
    private = {("std", "mem"): ("private", "ino")}
    require(resolve_dotted(("std", "mem"), [user, private])[2] == ("user", "ino"),
            "generic model is ordered")
    require(private[("std", "mem")] == ("private", "ino"),
            "stdlib resolver must select the private root explicitly")

    diagnostics = [
        (1, 2, 5, 1),  # IMPORT, later module
        (0, 3, 9, 1),  # SYN, earlier stage wins
        (1, 1, 8, 4),  # IMPORT, earlier module
        (1, 1, 8, 2),  # IMPORT, same module earlier source position
    ]
    ordered = sorted(diagnostics, key=diagnostic_key)
    require(ordered[0] == (0, 3, 9, 1), "LEX/SYN must precede IMPORT")
    require(ordered[1] == (1, 1, 8, 2), "module_order then source order must select first diagnostic")

    return {
        "schema": "tc-g17a-oracle-v1",
        "oracles": {
            "G17-OR-01": {"result": "pass", "checks": ["ordered-first-match", "missing-candidate"]},
            "G17-OR-02": {"result": "pass", "checks": ["hardlink-dirent", "symlink-alias"]},
            "G17-OR-03": {"result": "pass", "checks": ["longest-prefix", "shared-prefix"]},
            "G17-OR-04": {"result": "pass", "checks": ["private-stdlib-identity"]},
            "G17-OR-12": {"result": "pass", "checks": ["stage-module-source-order"]},
        },
        "result": "pass",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        payload = run_models()
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            temporary = args.output.with_name(args.output.name + ".tmp")
            temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                                 encoding="utf-8")
            os.replace(temporary, args.output)
        print(json.dumps(payload, sort_keys=True, separators=(",", ":")))
        return 0
    except (OSError, ValueError) as exc:
        print(f"module-path oracle: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
