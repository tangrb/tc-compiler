#!/usr/bin/env python3
"""Ensure the Stats-OFF companion build and run G16c observational reports."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "tests/tools/frontend_performance_reports.py"


class TimeBuildError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise TimeBuildError(message)


def cmake_value(build_dir: Path, key: str) -> str:
    path = build_dir / "CMakeCache.txt"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise TimeBuildError(f"cannot read {path}: {exc}") from exc
    match = re.search(rf"^{re.escape(key)}:[^=]*=(.*)$", text, re.MULTILINE)
    return match.group(1) if match else ""


def run(command: list[str], timeout: int) -> None:
    result = subprocess.run(command, cwd=ROOT, text=True,
                            capture_output=True, timeout=timeout, check=False)
    require(result.returncode == 0,
            f"command failed ({result.returncode}): {' '.join(command)}\n"
            f"{result.stderr.strip()}")


def ensure_companion(build_dir: Path, time_build_dir: Path, jobs: int) -> None:
    compiler = cmake_value(build_dir, "CMAKE_C_COMPILER")
    require(bool(compiler), "cannot identify the candidate C compiler")
    run(["cmake", "-S", str(ROOT), "-B", str(time_build_dir),
         "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_C_COMPILER={compiler}",
         "-DTC_FRONTEND_MEMORY_STATS=OFF", "-DTC_ENABLE_AOT_TESTS=OFF",
         "-DTC_TEST_JOBS=2"], 600)
    run(["cmake", "--build", str(time_build_dir), "-j", str(jobs)], 900)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--time-build-dir", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--phase", choices=("B0", "B1", "B2", "B3", "Bfc"),
                        default="B0")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    time_build = args.time_build_dir or Path(str(args.build_dir) + "-time")
    try:
        ensure_companion(args.build_dir, time_build, args.jobs)
        command = [sys.executable, str(REPORTS),
                   "--build-dir", str(args.build_dir),
                   "--time-build-dir", str(time_build),
                   "--phase", args.phase, "--report-kind", "observational_full",
                   "--output-dir", str(args.output_dir),
                   "--work-dir", str(args.work_dir),
                   "--timeout", str(args.timeout)]
        run(command, 1800)
    except (TimeBuildError, OSError, subprocess.SubprocessError) as exc:
        print(f"frontend-performance time: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
