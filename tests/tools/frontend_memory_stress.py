#!/usr/bin/env python3
"""Run deterministic 512 KiB, 1 MiB and 4 MiB frontend-memory pressure probes."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import sys

import frontend_memory_baseline as baseline
from frontend_memory_contract import (
    FIXTURE_MANIFEST,
    PHASE_SPEC,
    load_json,
    validate_report_thresholds,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ("FM-00", "FM-14", "FM-15")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def measure_fixture(args: argparse.Namespace, fixture_id: str) -> tuple[dict, dict]:
    fixture_args = argparse.Namespace(**vars(args))
    fixture_args.fixture = fixture_id
    fixture_args.phase = "Bfa"
    fixture_args.output = args.output_dir / f"frontend-memory-stress-{fixture_id}.json"
    first = baseline.measure(fixture_args)
    second = baseline.measure(fixture_args)
    require(first == second, f"{fixture_id}: stress probe is not deterministic")
    phase = load_json(PHASE_SPEC)
    b0 = phase["measurement"]["baseline_reports"][fixture_id]["deterministic"]
    thresholds = validate_report_thresholds(
        first, phase, load_json(ROOT / b0["path"]), require_baseline_identity=False)
    baseline.atomic_write(fixture_args.output, first)
    digest = hashlib.sha256(fixture_args.output.read_bytes()).hexdigest()
    summary = {
        "fixture_id": fixture_id,
        "path": fixture_args.output.name,
        "sha256": digest,
        "cli_arena_peak_bytes": first["cli_arena_peak_bytes"],
        "frontend_nallocations": sum(item["nallocations"] for item in first["stages"].values()),
        "driver_preflight_nallocations": first["driver_preflight"]["nallocations"],
        "thresholds": thresholds["thresholds"],
        "warnings": thresholds["warnings"],
    }
    return first, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--manifest", type=Path, default=FIXTURE_MANIFEST)
    parser.add_argument("--fixtures-dir", type=Path, default=ROOT / ".tmp/frontend_memory")
    parser.add_argument("--phase-spec", type=Path, default=PHASE_SPEC)
    parser.add_argument("--probe", type=Path)
    parser.add_argument("--profile", default="aarch64-linux-user")
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--report-kind", choices=("deterministic_core",),
                        default="deterministic_core")
    parser.add_argument("--verify-repeat", action="store_true")
    args = parser.parse_args(argv)
    if args.probe is None:
        args.probe = args.build_dir / "tests/tc_frontend_memory_probe"
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    args.phase = "Bfa"
    args.output_dir.mkdir(parents=True, exist_ok=True)
    try:
        if args.jobs == 1:
            results = [measure_fixture(args, fixture_id) for fixture_id in FIXTURES]
        else:
            with ThreadPoolExecutor(max_workers=min(args.jobs, len(FIXTURES))) as pool:
                results = list(pool.map(
                    lambda fixture_id: measure_fixture(args, fixture_id), FIXTURES))
        reports = [report for report, _ in results]
        summaries = [summary for _, summary in results]
        output = args.output_dir / "frontend-memory-stress.json"
        payload = {
            "schema": "tc-frontend-memory-stress-v1",
            "fixtures": summaries,
            "reports": reports,
        }
        baseline.atomic_write(output, payload)
    except (OSError, ValueError, baseline.BaselineError) as exc:
        print(f"frontend-memory stress: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"output": str(output), "fixtures": len(summaries)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
