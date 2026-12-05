#!/usr/bin/env python3
"""M2 frame/call four-profile AOT execution checks."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/tools"))
import backend_efficiency_m1 as m1  # noqa: E402
import backend_efficiency_perf as perf  # noqa: E402

FIXTURES = ROOT / "tests/fixtures/backend_efficiency"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--qemu-aarch64", required=True)
    parser.add_argument("--qemu-arm", required=True)
    parser.add_argument("--qemu-riscv", required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args()
    qemu_for = {"aarch64-linux-user": args.qemu_aarch64,
                "aarch64-baremetal": args.qemu_aarch64,
                "arm32-baremetal": args.qemu_arm,
                "riscv32-baremetal": args.qemu_riscv}
    cases = (
        ("TC-BE-0005", "frame_omit", False),
        ("TC-BE-0006", "frame_escape", False),
        ("TC-BE-0007", "call_leaf", False),
        ("TC-BE-0008", "call_nested", False),
        ("TC-BE-0009", "call_recursion_d", False),
        ("TC-BE-0015", "checked_frame", True),
        ("TC-BE-0022", "frame_shadow_omit", True),
        ("TC-BE-0023", "call_indirect_null_at_depth", False),
    )
    try:
        for profile in perf.PROFILES:
            root = args.work_dir / profile
            root.mkdir(parents=True, exist_ok=True)
            for case_id, directory, checked in cases:
                suffix = "checked" if checked else "release"
                m1.execute(args.tc_aot, qemu_for[profile], profile,
                           FIXTURES / directory / "root.tc",
                           root / f"run-{directory}-{suffix}", case_id,
                           checked, 0)
    except (RuntimeError, OSError, KeyError) as exc:
        m1.FAILS.append(str(exc))
    if m1.FAILS:
        for failure in m1.FAILS:
            print(f"FAIL: {failure}")
        return 1
    print(f"backend M2: {m1.CHECKS} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
