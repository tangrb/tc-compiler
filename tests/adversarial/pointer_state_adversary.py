#!/usr/bin/env python3
"""Adversarial pointer-state permission matrix checks."""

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

CASES = [
    ("null_store", "#program\nvar p: ptr<int32> = copy ptr<int32>, nullptr\n"
     "unsafe then\n_ = store int32, p, 1\nend\n", {},
     "TC_RE_NULL_POINTER", b""),
    ("one_past_load", "#program\nvar a: int32 = copy int32, 7\n"
     "var p: ptr<int32> = addr int32, a\nunsafe then\n"
     "var q: ptr<int32> = ptradd int32, p, 1\n"
     "var v: int32 = load int32, q\n_ = writeln int32, v\nend\n", {},
     "TC_RE_ADDR_UNAVAILABLE", b""),
    ("one_past_zero_remains_one_past", "#program\nvar a: int32 = copy int32, 7\n"
     "var p: ptr<int32> = addr int32, a\nunsafe then\n"
     "var q: ptr<int32> = ptradd int32, p, 1\n"
     "q = ptrsub int32, q, 0\nvar v: int32 = load int32, q\nend\n", {},
     "TC_RE_ADDR_UNAVAILABLE", b""),
    ("one_past_sub_one_is_live", "#program\nvar a: int32 = copy int32, 7\n"
     "var p: ptr<int32> = addr int32, a\nunsafe then\n"
     "var q: ptr<int32> = ptradd int32, p, 1\nq = ptrsub int32, q, 1\n"
     "var v: int32 = load int32, q\n_ = writeln int32, v\nend\n", {},
     None, b"7\n"),
    ("field_one_past_sub_one_is_live", "#program\nstruct S then\n"
     "var a: int32\nvar b: int32\nend\nvar s: S = make S, 1, 2\n"
     "var p: ptr<int32> = addr int32, s.b\nunsafe then\n"
     "var q: ptr<int32> = ptradd int32, p, 1\nq = ptrsub int32, q, 1\n"
     "var v: int32 = load int32, q\n_ = writeln int32, v\nend\n", {},
     None, b"2\n"),
    ("dangling_after_return", "#program\nimport lib\n"
     "var p: ptr<int32> = call lib.leak\nunsafe then\n"
     "var v: int32 = load int32, p\nend\n",
     {"lib.tc": "#lib\npublic func leak() ptr<int32> then\n"
      "var x: int32 = copy int32, 5\nvar p: ptr<int32> = addr int32, x\n"
      "_ = return p\nend\n"},
     "TC_RE_ADDR_UNAVAILABLE", b""),
    ("memmove_null_zero", "#program\nvar a: int32 = copy int32, 1\n"
     "var p: ptr<int32> = addr int32, a\n"
     "var n: ptr<int32> = copy ptr<int32>, nullptr\n"
     "var z: usize = copy usize, 0\nunsafe then\n"
     "_ = memmove int32, n, p, z\nend\n", {},
     "TC_RE_NULL_POINTER", b""),
    ("readonly_parameter_object", "#program\nimport lib\n"
     "var s: lib.S = make lib.S, 1\n_ = call lib.touch, s\n",
     {"lib.tc": "#lib\npublic struct S then\nreadonly x: int32\nend\n"
      "public func touch(p: S) void then\n"
      "var q: ptr<int32> = addr int32, p.x\nunsafe then\n"
      "_ = store int32, q, 2\nend\nend\n"},
     "TC_RE_WRITE_PROTECTED", b""),
    ("null_load", "#program\nvar p: ptr<int32> = copy ptr<int32>, nullptr\n"
     "unsafe then\nvar v: int32 = load int32, p\n_ = writeln int32, v\nend\n",
     {}, "TC_RE_NULL_POINTER", b""),
    ("null_ptradd_zero", "#program\nvar p: ptr<int32> = copy ptr<int32>, nullptr\n"
     "var n: usize = copy usize, 0\nunsafe then\n"
     "var q: ptr<int32> = ptradd int32, p, n\nend\n",
     {}, "TC_RE_NULL_POINTER", b""),
    ("null_ptrsub_zero", "#program\nvar p: ptr<int32> = copy ptr<int32>, nullptr\n"
     "var n: usize = copy usize, 0\nunsafe then\n"
     "var q: ptr<int32> = ptrsub int32, p, n\nend\n",
     {}, "TC_RE_NULL_POINTER", b""),
    ("one_past_store", "#program\nvar a: int32 = copy int32, 7\n"
     "var p: ptr<int32> = addr int32, a\nunsafe then\n"
     "var q: ptr<int32> = ptradd int32, p, 1\n_ = store int32, q, 9\nend\n",
     {}, "TC_RE_ADDR_UNAVAILABLE", b""),
    ("one_past_ptradd_zero_allowed", "#program\nvar a: int32 = copy int32, 7\n"
     "var p: ptr<int32> = addr int32, a\nunsafe then\n"
     "var q: ptr<int32> = ptradd int32, p, 1\n"
     "var r: ptr<int32> = ptradd int32, q, 0\n"
     "var same: bool = ptreq int32, q, r\n_ = writeln bool, same\nend\n",
     {}, None, b"true\n"),

    ("ptrsub_before_object", "#program\nvar a: int32 = copy int32, 7\n"
     "var p: ptr<int32> = addr int32, a\nunsafe then\n"
     "var q: ptr<int32> = ptrsub int32, p, 1\nend\n",
     {}, "TC_RE_ADDR_UNAVAILABLE", b""),

    ("struct_pointer_span_fields_allowed", "#program\nstruct S then\n"
     "var a: int32\nvar b: int32\nend\nvar s: S = make S, 1, 2\n"
     "var ps: ptr<S> = addr S, s\nunsafe then\n"
     "var p: ptr<int64> = bitcast ptr<int64>, ps\nvar v: int64 = load int64, p\n"
     "_ = writeln int64, v\nend\n", {}, None, b"8589934593\n"),
    ("memmove_one_past_zero", "#program\nvar a: int32 = copy int32, 1\n"
     "var p: ptr<int32> = addr int32, a\nvar n: usize = copy usize, 0\nunsafe then\n"
     "var q: ptr<int32> = ptradd int32, p, 1\n_ = memmove int32, q, p, n\nend\n",
     {}, "TC_RE_ADDR_UNAVAILABLE", b""),
    ("dangling_ptradd_zero", "#program\nimport lib\n"
     "var p: ptr<int32> = call lib.leak\nvar n: usize = copy usize, 0\nunsafe then\n"
     "var q: ptr<int32> = ptradd int32, p, n\nend\n",
     {"lib.tc": "#lib\npublic func leak() ptr<int32> then\n"
      "var x: int32 = copy int32, 5\nvar p: ptr<int32> = addr int32, x\n"
      "_ = return p\nend\n"}, "TC_RE_ADDR_UNAVAILABLE", b""),
    ("dangling_compare_allowed", "#program\nimport lib\n"
     "var p: ptr<int32> = call lib.leak\nvar same: bool = ptreq int32, p, p\n"
     "_ = writeln bool, same\n",
     {"lib.tc": "#lib\npublic func leak() ptr<int32> then\n"
      "var x: int32 = copy int32, 5\nvar p: ptr<int32> = addr int32, x\n"
      "_ = return p\nend\n"}, None, b"true\n"),
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tc_vm")
    args = parser.parse_args()
    vm = str(Path(args.tc_vm).resolve())
    failures: list[str] = []
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "TMPDIR": str(TMP_ROOT)})
    with tempfile.TemporaryDirectory(prefix="adversarial-pointers-", dir=TMP_ROOT) as temporary:
        root = Path(temporary)
        for name, source, extra, trap, stdout in CASES:
            case = root / name
            case.mkdir()
            (case / "root.tc").write_text(source, encoding="utf-8")
            for relative, content in extra.items():
                (case / relative).write_text(content, encoding="utf-8")
            result = subprocess.run(
                [vm, "--checked", "--diag-format=json", str(case / "root.tc")],
                capture_output=True, timeout=30, env=env,
            )
            record = {}
            if result.stderr:
                try:
                    record = json.loads(result.stderr.decode("utf-8").splitlines()[0])
                except (ValueError, UnicodeError):
                    pass
            if trap is None:
                ok = result.returncode == 0 and result.stdout == stdout and not result.stderr
            else:
                ok = (result.returncode == 1 and result.stdout == stdout and
                      record.get("code") == trap)
            if not ok:
                failures.append(
                    f"{name}: expected trap={trap} stdout={stdout!r}, got "
                    f"rc={result.returncode} stdout={result.stdout!r} stderr={result.stderr!r}")
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        print(f"adversarial pointers: {len(failures)} failure(s)")
        return 1
    print(f"adversarial pointers: {len(CASES)} state-matrix cases passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
