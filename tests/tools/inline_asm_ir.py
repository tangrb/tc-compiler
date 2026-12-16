#!/usr/bin/env python3
"""Validate 0.0.50 M2 raw-asm IR, printing and multi-line linemap behavior."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures/inline_asm"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run(command: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"command timed out: {command}") from exc


def build(tc_aot: Path, source: Path, profile: str, work: Path,
          label: str) -> tuple[str, dict]:
    ir = work / f"{label}.ir"
    linemap = work / f"{label}.linemap.json"
    result = run([str(tc_aot.resolve()), f"--profile={profile}", "--static-only",
                  f"--include={source.parent}", f"--dump-ir={ir}",
                  f"--dump-linemap={linemap}", str(source)])
    require(result.returncode == 0,
            f"{label}: static IR build failed: {result.stderr.decode('utf-8', 'replace').strip()}")
    require(ir.is_file() and linemap.is_file(), f"{label}: missing IR/linemap output")
    return ir.read_text(encoding="utf-8"), json.loads(linemap.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args()
    checked = 0
    try:
        args.work_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="inline-asm-ir-", dir=args.work_dir) as raw:
            work = Path(raw)
            cases = [
                ("basic", "aarch64_basic/main.tc", "aarch64-linux-user",
                 ["asm.aarch64", "out:reg:int32", "in:reg:int32"], 1),
                ("immediate", "immediate/aarch64.tc", "aarch64-linux-user",
                 ["in:imm:int64:value=5"], 1),
                ("labels", "managed_labels/main.tc", "aarch64-linux-user",
                 ["middle#1:def=2:ref=4294967295", "done#2:def=4:ref=1"], 5),
                ("multiline", "multi_line_debug/main.tc", "aarch64-linux-user",
                 ["lines=[5:1@0, 6:1@17, 7:1@40, 8:1@41]"], 4),
                ("outputs", "operands_outputs_inputs/aarch64.tc", "aarch64-linux-user",
                 ["out:reg:int32:src=_:object=o1", "out:reg:int32:src=_:object=o2"], 2),
            ]
            for label, relative, profile, needles, raw_lines in cases:
                text, linemap = build(args.tc_aot, FIXTURES / relative, profile, work, label)
                for needle in needles:
                    require(needle in text, f"{label}: missing IR detail {needle}")
                require('text="' not in text,
                        f"{label}: raw body was escaped instead of printed by line")
                if label == "multiline":
                    require(all(f"raw_line {index}:" in text
                                for index in range(1, raw_lines + 1)),
                            "multiline raw body lacks numbered raw lines")
                entries = [entry for entry in linemap["entries"] if "raw_line" in entry]
                require(len(entries) == raw_lines,
                        f"{label}: expected {raw_lines} raw-line entries, got {len(entries)}")
                require([entry["raw_line"] for entry in entries] == list(range(1, raw_lines + 1)),
                        f"{label}: raw-line numbering is not stable")
                checked += 1

            negative = work / "negative-imm.tc"
            negative.write_text(
                "#program\nvar x: int32 = copy int32, 7\nunsafe then\n"
                "    const N: int32 = -1\n"
                "    var y: int32 = asm.aarch64 in(x: reg, N: imm) then\n"
                "        add %0, %1, %2\n    end\n"
                "    _ = writeln int32, y\nend\n", encoding="utf-8")
            text, _ = build(args.tc_aot, negative, "aarch64-linux-user", work, "negative-imm")
            require("in:imm:int32:value=18446744073709551615" in text,
                    "negative signed imm was not sign-extended to 64 bits")
            checked += 1

            scale_body = "\n".join(
                f"@@L{i}:\nnop\nbl @@L{i}" for i in range(256))
            scale = work / "label-scale.tc"
            scale.write_text(
                "#program\nvar x: int32 = copy int32, 7\nunsafe then\n"
                "    var y: int32 = asm.aarch64 in(x: reg) then\n"
                f"        {scale_body}\n    end\n    _ = writeln int32, y\nend\n",
                encoding="utf-8")
            text, _ = build(args.tc_aot, scale, "aarch64-linux-user", work, "label-scale")
            require("L255#256:def=" in text,
                    "managed-label hash table lost stable source-order suffixes")
            checked += 1

            module = work / "types.tc"
            module.write_text(
                "#lib\npublic struct pair then\n    var x: int32\n    var y: int32\nend\n",
                encoding="utf-8")
            field = work / "field.tc"
            field.write_text(
                "#program\nimport types\nvar p: types.pair = make types.pair, 1, 2\n"
                "unsafe then\n    _ = asm.aarch64 out(p.x: reg) then\n"
                "        mov %0, #7\n    end\n    _ = writeln int32, p.x\nend\n",
                encoding="utf-8")
            text, _ = build(args.tc_aot, field, "aarch64-linux-user", work, "field")
            require("out:reg:int32:src=_:object=o" in text and "parent=o" in text,
                    "field output did not create a parent-linked subobject")
            checked += 1

            plain = work / "plain.tc"
            plain.write_text("#program\n_ = writeln int32, 0\n", encoding="utf-8")
            text, linemap = build(args.tc_aot, plain, "aarch64-linux-user", work, "plain")
            require(text.startswith("tc-ir 0.0.50 ") and "asm." not in text,
                    "non-asm IR header/content regressed")
            require(all("raw_line" not in entry for entry in linemap["entries"]),
                    "non-asm linemap gained raw-line fields")
            checked += 1

            first_ir, first_map = build(args.tc_aot, FIXTURES / "managed_labels/main.tc",
                                        "aarch64-linux-user", work, "repeat-a")
            second_ir, second_map = build(args.tc_aot, FIXTURES / "managed_labels/main.tc",
                                          "aarch64-linux-user", work, "repeat-b")
            require(first_ir == second_ir and first_map == second_map,
                    "asm IR/linemap output is not deterministic")
            checked += 1
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        print(f"inline-asm IR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"result": "PASS", "cases": checked}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
