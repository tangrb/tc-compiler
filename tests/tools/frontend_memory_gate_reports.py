#!/usr/bin/env python3
"""Generate final G16a deterministic and time-threshold measurements."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

from frontend_memory_contract import (
    PHASE_SPEC,
    ROOT,
    load_json,
    validate_report_thresholds,
)

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "tests/tools/frontend_memory_baseline.py"
REPORTS = (
    ("Bfa", "FM-00", "deterministic_core"),
    ("Bfa", "FM-00", "observational_full"),
    ("Bfa", "FM-SMALL", "deterministic_core"),
    ("Bfa", "FM-SMALL", "observational_full"),
)


def uses_sanitizer(build_dir: Path) -> bool:
    cache = build_dir / "CMakeCache.txt"
    try:
        text = cache.read_text(encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"cannot read {cache}: {exc}") from exc
    return any(line.startswith("CMAKE_C_FLAGS:") and "-fsanitize=" in line
               for line in text.splitlines())


def formal_time_enabled(time_only: bool, sanitizer: bool) -> bool:
    return time_only and not sanitizer


def require_time_iterations(phase_spec: dict, repeat: int) -> None:
    expected = phase_spec["metrics"]["time_policy"]["parameters"]["iterations"]
    if repeat != expected:
        raise RuntimeError(
            f"time repeat {repeat} differs from frozen iteration count {expected}")


def validate_core_report(path: Path, fixture: str, *, check_time: bool = False,
                         require_baseline_identity: bool = False) -> None:
    phase = load_json(PHASE_SPEC)
    report = load_json(path)
    pair = phase["measurement"]["baseline_reports"][fixture]
    baseline = load_json(ROOT / pair["deterministic"]["path"])
    baseline_observational = load_json(ROOT / pair["observational"]["path"]) \
        if report["report_kind"] == "observational_full" else None
    validate_report_thresholds(report, phase, baseline, baseline_observational,
                               check_time=check_time,
                               require_baseline_identity=require_baseline_identity)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--time-repeat", type=int, default=5)
    parser.add_argument("--time-only", action="store_true")
    args = parser.parse_args(argv)
    if args.repeat < 1 or args.time_repeat < 1:
        parser.error("--repeat and --time-repeat must be positive")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    try:
        sanitizer = uses_sanitizer(args.build_dir)
        formal_time = formal_time_enabled(args.time_only, sanitizer)
        if formal_time:
            require_time_iterations(load_json(PHASE_SPEC), args.time_repeat)
        for phase, fixture, report_kind in REPORTS:
            if args.time_only and report_kind != "observational_full":
                continue
            suffix = "-observational" if report_kind == "observational_full" else ""
            output = args.output_dir / f"{phase}-{fixture}{suffix}.json"
            repeat = args.time_repeat if report_kind == "observational_full" else args.repeat
            command = [sys.executable, str(BASELINE), "--build-dir", str(args.build_dir),
                       "--phase", phase, "--fixture", fixture, "--output", str(output),
                       "--report-kind", report_kind, "--repeat", str(repeat)]
            if report_kind == "deterministic_core":
                command.append("--verify-repeat")
            if formal_time:
                command.append("--check-thresholds")
            result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True,
                                    timeout=600, check=False)
            if result.returncode != 0:
                raise RuntimeError(f"{phase}/{fixture}: {result.stderr.strip()}")
            validate_core_report(output, fixture, check_time=formal_time,
                                 require_baseline_identity=formal_time)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"frontend-memory gate reports: {exc}", file=sys.stderr)
        return 1
    count = 2 if args.time_only else len(REPORTS)
    print(json.dumps({"output": str(args.output_dir), "reports": count}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
