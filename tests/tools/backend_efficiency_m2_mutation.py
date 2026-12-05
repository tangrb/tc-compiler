#!/usr/bin/env python3
"""Checked ARM32 leaf-loop probe for the inline frame-leave mutant."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/tools"))
import backend_efficiency_m1 as m1  # noqa: E402
import backend_efficiency_perf as perf  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--qemu-arm", required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args()
    work = args.work_dir.resolve()
    work.mkdir(parents=True, exist_ok=True)
    template = perf.PERF_DIR / "call_leaf.tc"
    source = work / "root.tc"
    source.write_text(template.read_text(encoding="utf-8").replace("{{ITERATIONS}}", "40"),
                      encoding="utf-8")
    try:
        image = m1.build(args.tc_aot, "arm32-baremetal", source, "elf", work, True)
        command, input_bytes, record = perf.qemu_command(args.qemu_arm, image,
                                                         "arm32-baremetal", work)
        result = m1.run(command, work, input_bytes=input_bytes)
        text = record.read_text(encoding="utf-8", errors="replace") if record else ""
        ok = result.stdout == b"820\n" and "TC-EXIT 0 none" in text
        if not ok:
            print(f"FAIL: checked leaf loop stdout={result.stdout!r} record={text[:300]!r}",
                  file=sys.stderr)
            return 1
    except (RuntimeError, OSError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print("checked ARM32 leaf-loop frame probe passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
