#!/usr/bin/env python3
"""Generate the final-commit G16a measurement set with the frozen probe script."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "tests/tools/frontend_memory_baseline.py"
REPORTS = (("B1", "FM-00"), ("B2", "FM-00"), ("B3", "FM-00"),
           ("Bfa", "FM-00"), ("Bfa", "FM-SMALL"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--repeat", type=int, default=2)
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    try:
        for phase, fixture in REPORTS:
            output = args.output_dir / f"{phase}-{fixture}.json"
            command = [sys.executable, str(BASELINE), "--build-dir", str(args.build_dir),
                       "--phase", phase, "--fixture", fixture, "--output", str(output),
                       "--repeat", str(args.repeat), "--verify-repeat", "--check-thresholds"]
            result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True,
                                    timeout=600, check=False)
            if result.returncode != 0:
                raise RuntimeError(f"{phase}/{fixture}: {result.stderr.strip()}")
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"frontend-memory gate reports: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"output": str(args.output_dir), "reports": len(REPORTS)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
