#!/usr/bin/env python3
"""Fail-closed self-test for the static-check harness adapter.

Uses fake tc-vm scripts to verify that the adapter accepts exactly one clean
diagnostic from `--static-only` and rejects junk stderr, a diagnostic for
another file, stdout output in static mode, and junk on the property path.
This is the fail-closed regression test for the adapter.

Usage:
    python3 tests/adapters/adapter_selftest.py <configured adapter path>
"""

from __future__ import annotations

import importlib.util
import os
import stat
import sys
import tempfile
from pathlib import Path

FAILS = 0


def check(condition: bool, message: str) -> None:
    global FAILS
    if not condition:
        print(f"FAIL: {message}")
        FAILS += 1


def write_tool(path: Path, *, diag: bool, junk: bool = False,
               stdout_junk: bool = False, other_file: bool = False,
               exit_code: int = 1, stage: str = "LEX",
               code: str = "TC_CE_SYNTAX", note: str | None = None) -> None:
    lines = ["#!/bin/sh"]
    if stdout_junk:
        lines.append("printf 'STDOUT JUNK\\n'")
    if diag:
        if other_file:
            lines.append(
                f"printf 'other.tc:1:1: error[{stage}]: {code}: Error\\n' >&2"
            )
        else:
            lines.append(
                f"printf '%s:1:1: error[{stage}]: {code}: Error\\n' \"$2\" >&2"
            )
    if note is not None:
        lines.append(note)
    if junk:
        lines.append("printf 'UNEXPECTED TOOL JUNK\\n' >&2")
    lines.append(f"exit {exit_code}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def load_adapter(path: Path):
    spec = importlib.util.spec_from_file_location("tc_adapter_selftest", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load adapter {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: adapter_selftest.py <configured adapter path>",
              file=sys.stderr)
        return 2
    adapter_path = Path(sys.argv[1]).resolve()
    module = load_adapter(adapter_path)
    adapter = module.ADAPTER
    original_vm = module.TC_VM

    expected_inputs = module.lex_random_inputs(1, 200)
    sharded_inputs = []
    for shard_index in range(8):
        sharded_inputs.extend(
            module.lex_random_shard(1, 25, shard_index, 8)
        )
    check(sharded_inputs == expected_inputs,
          "8x25 lex_random shards must equal the original 200 inputs")
    for arguments in ((1, 25, 8, 8), (1, 25, -1, 8),
                      (1, 0, 0, 1), (1, 25, 0, 0)):
        try:
            module.lex_random_shard(*arguments)
        except ValueError:
            pass
        else:
            check(False, f"invalid lex_random shard accepted: {arguments}")

    with tempfile.TemporaryDirectory(prefix="tc-adapter-selftest-") as tmp:
        work = Path(tmp)
        source_path = work / "main.tc"
        source_path.write_text("#program\n", encoding="utf-8")
        property_case = {
            "id": "TC-ADAPTER-SELFTEST-0001",
            "kind": "property",
            "profile": "common",
            "property": {"name": "lex_random", "trials": 1, "seed": 1},
            "_harness": {"workdir": str(work)},
        }
        compile_case = {
            "id": "TC-ADAPTER-SELFTEST-0002",
            "kind": "compile",
            "profile": "common",
            "source": "main.tc",
            "_harness": {
                "workdir": str(work),
                "source_path": str(source_path),
            },
        }

        good = work / "fake-good"
        junk = work / "fake-junk"
        zero_junk = work / "fake-zero-junk"
        other = work / "fake-other"
        compile_junk = work / "fake-compile-junk"
        stdout_junk = work / "fake-stdout-junk"
        offset_good = work / "fake-offset-good"
        offset_other = work / "fake-offset-other"
        offset_bad_pos = work / "fake-offset-bad-pos"
        offset_sem = work / "fake-offset-sem"
        write_tool(good, diag=True)
        write_tool(
            offset_good, diag=True,
            note="printf '%s:1:1: note: invalid byte offset 7\\n' \"$2\" >&2",
        )
        write_tool(
            offset_other, diag=True,
            note="printf 'other.tc:1:1: note: invalid byte offset 7\\n' >&2",
        )
        write_tool(
            offset_bad_pos, diag=True,
            note="printf '%s:2:1: note: invalid byte offset 7\\n' \"$2\" >&2",
        )
        write_tool(
            offset_sem, diag=True, stage="SEM", code="TC_CE_UNDEFINED_NAME",
            note="printf '%s:1:1: note: invalid byte offset 7\\n' \"$2\" >&2",
        )
        write_tool(junk, diag=True, junk=True)
        write_tool(zero_junk, diag=False, junk=True, exit_code=0)
        write_tool(other, diag=True, other_file=True)
        write_tool(compile_junk, diag=True, junk=True)
        write_tool(stdout_junk, diag=True, stdout_junk=True)

        module.TC_VM = str(good)
        result = adapter.property(dict(property_case))
        check(result == [], "clean property diagnostic must pass")

        module.TC_VM = str(junk)
        result = adapter.property(dict(property_case))
        check(isinstance(result, list) and len(result) > 0,
              "property diagnostic + junk must fail")

        sharded_case = dict(property_case)
        sharded_case["property"] = {
            "name": "lex_random", "trials": 2, "seed": 1,
            "shard_index": 3, "shard_count": 8,
        }
        result = adapter.property(sharded_case)
        check(isinstance(result, list) and
              [item.get("trial") for item in result] == [6, 7],
              "sharded counterexamples use global trial numbers")
        check(isinstance(result, list) and
              all(item.get("shard_index") == 3 and
                  item.get("shard_count") == 8 for item in result),
              "sharded counterexamples retain shard identity")

        module.TC_VM = str(zero_junk)
        result = adapter.property(dict(property_case))
        check(isinstance(result, list) and len(result) > 0,
              "property exit 0 with stderr junk must fail")

        module.TC_VM = str(good)
        result = adapter.compile(dict(compile_case))
        diagnostics = result.get("diagnostics") if isinstance(result, dict) else None
        check(isinstance(diagnostics, list) and len(diagnostics) == 1,
              "clean compile diagnostic must parse")
        if isinstance(diagnostics, list) and len(diagnostics) == 1:
            check(diagnostics[0]["stage"] == "LEX", "compile stage")
            check(diagnostics[0]["code"] == "TC_CE_SYNTAX", "compile code")
            check(diagnostics[0]["primary"]["file"] == "main.tc",
                  "compile primary file maps to metadata source")

        module.TC_VM = str(offset_good)
        result = adapter.compile(dict(compile_case))
        diagnostics = result.get("diagnostics") if isinstance(result, dict) else None
        check(
            isinstance(diagnostics, list)
            and len(diagnostics) == 1
            and diagnostics[0].get("byte_offset") == 7,
            "matching byte-offset note must parse",
        )

        for fake, label in (
            (offset_other, "note for another file"),
            (offset_bad_pos, "note with a different position"),
            (offset_sem, "note on a non-LEX diagnostic"),
        ):
            module.TC_VM = str(fake)
            try:
                adapter.compile(dict(compile_case))
            except RuntimeError:
                pass
            else:
                check(False, f"{label} must raise")

        module.TC_VM = str(other)
        try:
            adapter.compile(dict(compile_case))
        except RuntimeError:
            pass
        else:
            check(False, "compile diagnostic for another file must raise")

        module.TC_VM = str(compile_junk)
        try:
            adapter.compile(dict(compile_case))
        except RuntimeError:
            pass
        else:
            check(False, "compile diagnostic + junk must raise")

        module.TC_VM = str(stdout_junk)
        try:
            adapter.compile(dict(compile_case))
        except RuntimeError:
            pass
        else:
            check(False, "compile stdout output must raise")

    module.TC_VM = original_vm
    if FAILS:
        print(f"adapter selftest: {FAILS} failure(s)")
        return 1
    print("adapter selftest: all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
