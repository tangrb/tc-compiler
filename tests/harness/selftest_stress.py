#!/usr/bin/env python3
"""Repeat harness self-tests concurrently to expose timing-sensitive regressions."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def run_repeat(index: int) -> tuple[int, int, str]:
    command = [sys.executable, str(ROOT / "tests/harness/selftest.py")]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                            timeout=180, check=False,
                            env={**os.environ, "LC_ALL": "C", "TZ": "UTC"})
    return index, result.returncode, result.stdout + result.stderr


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=4)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if args.repeat < 1 or args.jobs < 1:
        parser.error("--repeat and --jobs must be positive")
    failures = []
    with ThreadPoolExecutor(max_workers=min(args.jobs, args.repeat)) as pool:
        for index, code, output in pool.map(run_repeat, range(args.repeat)):
            if code != 0 or "selftest: " not in output or " 0 failed," not in output:
                failures.append((index, output))
    if failures:
        for index, output in failures:
            print(f"harness stress repeat {index} failed:\n{output}", file=sys.stderr)
        return 1
    print(f"harness stress: {args.repeat} concurrent repeats passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
