#!/usr/bin/env python3
"""Adversarial first-diagnostic priority and position checks."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TMP_ROOT = ROOT / ".tmp"

LIB_TWO = """#lib
public func f(a: int32, b: int32) int32 then
    _ = return a
end
"""
LIB_THREE = """#lib
public func f(a: int32, b: int32, c: int32) int32 then
    _ = return a
end
"""
LIB_SAFE = """#lib
public @unsafe func u(a: int32) void then
end
public @safe func f() void then
    _ = call Self.u, true
end
"""

CASES = [
    ("missing_init", {"root.tc": "#program\nvar x: int32 = \n"},
     "TC_CE_VAR_MISSING_INIT", "SYN", "root.tc", 2, 5),
    ("undefined", {"root.tc": "#program\nvar x: int32 = copy int32, missing\n"},
     "TC_CE_UNDEFINED_NAME", "SEM", "root.tc", 2, 28),
    ("literal_type", {"root.tc": "#program\nvar x: int32 = copy int32, true\n"},
     "TC_CE_LITERAL_TYPE", "SEM", "root.tc", 2, 28),
    ("duplicate_before_unknown", {
        "root.tc": "#program\nimport lib\nvar x: int32 = call lib.f, a: 1, a: 2, z: 3\n",
        "lib.tc": LIB_TWO},
     "TC_CE_DUPLICATE_ARGUMENT", "SEM", "root.tc", 3, 34),
    ("unknown", {
        "root.tc": "#program\nimport lib\nvar x: int32 = call lib.f, a: 1, z: 2\n",
        "lib.tc": LIB_TWO},
     "TC_CE_UNKNOWN_ARGUMENT", "SEM", "root.tc", 3, 34),
    ("missing_before_count", {
        "root.tc": "#program\nimport lib\nvar x: int32 = call lib.f, 1, b: 2\n",
        "lib.tc": LIB_THREE},
     "TC_CE_MISSING_ARGUMENT", "SEM", "root.tc", 3, 16),
    ("count", {
        "root.tc": "#program\nimport lib\nvar x: int32 = call lib.f, 1, 2, 3\n",
        "lib.tc": LIB_TWO},
     "TC_CE_ARGUMENT_COUNT", "SEM", "root.tc", 3, 16),
    ("order", {
        "root.tc": "#program\nimport lib\nvar x: int32 = call lib.f, b: 2, a: 1\n",
        "lib.tc": LIB_TWO},
     "TC_CE_ARGUMENT_ORDER", "SEM", "root.tc", 3, 28),
    ("safe_before_arguments", {"root.tc": "#program\nimport lib\n", "lib.tc": LIB_SAFE},
     "TC_CE_SAFE_VIOLATION", "SEM", "lib.tc", 5, 9),
    ("ct_shift_before_overflow", {
        "root.tc": "#program\nconst X: int32 = shl int32, 2147483647, -1\n"},
     "TC_CE_CONST_SHIFT", "CT", "root.tc", 2, 7),
    ("ct_overflow", {
        "root.tc": "#program\nconst X: int32 = add int32, 2147483647, 1\n"},
     "TC_CE_CONST_OVERFLOW", "CT", "root.tc", 2, 7),
    ("source_order", {
        "root.tc": "#program\nvar x: int32 = copy int32, first\nvar y: int32 = copy int32, second\n"},
     "TC_CE_UNDEFINED_NAME", "SEM", "root.tc", 2, 28),
    ("module_order", {
        "root.tc": "#program\nimport lib\nvar x: int32 = copy int32, rootmissing\n",
        "lib.tc": "#lib\npublic func f() int32 then\n    _ = return libmissing\nend\n"},
     "TC_CE_UNDEFINED_NAME", "SEM", "root.tc", 3, 28),
    ("lex_stage_before_syn", {
        "root.tc": b"#program\nvar x: int32 = \xff\n"},
     "TC_CE_SYNTAX", "LEX", "root.tc", 2, 16),
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tc_vm")
    args = parser.parse_args()
    vm = str(Path(args.tc_vm).resolve())
    failures: list[str] = []
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "TMPDIR": str(TMP_ROOT)})
    with tempfile.TemporaryDirectory(prefix="adversarial-diagnostics-", dir=TMP_ROOT) as temporary:
        root = Path(temporary)
        for name, files, code, stage, file, line, column in CASES:
            case = root / name
            case.mkdir()
            for relative, content in files.items():
                path = case / relative
                if isinstance(content, bytes):
                    path.write_bytes(content)
                else:
                    path.write_text(content, encoding="utf-8")
            result = subprocess.run(
                [vm, "--static-only", "--diag-format=json", str(case / "root.tc")],
                capture_output=True, timeout=30, env=env,
            )
            try:
                record = json.loads(result.stderr.decode("utf-8").splitlines()[0])
            except (ValueError, UnicodeError, IndexError):
                record = {}
            expected = {"code": code, "stage": stage, "file": file,
                        "line": line, "col": column}
            actual = {key: record.get(key) for key in expected}
            if result.returncode != 1 or actual != expected:
                failures.append(
                    f"{name}: expected {expected}, got rc={result.returncode} {actual}; "
                    f"stderr={result.stderr!r}")
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        print(f"adversarial diagnostics: {len(failures)} failure(s)")
        return 1
    print(f"adversarial diagnostics: {len(CASES)} priority/position cases passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
