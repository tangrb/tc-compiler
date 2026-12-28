#!/usr/bin/env python3
"""Run and validate the 0.0.53 frontend-performance report matrix."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import frontend_performance_contract as contract
import frontend_performance_thresholds as thresholds
from frontend_performance_baseline import atomic_write, load_json

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "tests/tools/frontend_performance_baseline.py"
DEFAULT_MANIFEST = ROOT / "tests/fixtures/frontend_performance/manifest.json"
DEFAULT_FIXTURES = ROOT / ".tmp/frontend_performance"
DEFAULT_BASELINES = ROOT / "tests/fixtures/frontend_performance/b0"
DEFAULT_PHASE_SPEC = ROOT / "docs/plans/TC-PhaseSpec-0.0.53.json"


class ReportError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ReportError(message)


def report_name(fixture_id: str, report_kind: str) -> str:
    return f"{fixture_id}-observational.json" if report_kind == "observational_full" \
        else f"{fixture_id}.json"


def metric_payload(report: dict) -> dict:
    keys = ("lookup_calls", "lookup_operations", "index_allocations",
            "index_copied_bytes", "index_peak_bytes", "cli_arena_peak_bytes")
    return {key: report[key] for key in keys}


def build_identity_payload(report: dict) -> dict:
    keys = ("commit", "build_type", "host_arch", "host_bitness", "os", "profile",
            "checked", "optimization_level", "toolchain_manifest_sha256",
            "measurement_script_sha256", "binary_sha256", "source_tree_sha256",
            "worktree_dirty", "stats_build")
    return {key: report["build"][key] for key in keys}


def validate_baseline(report: dict, baseline: dict, fixture_id: str) -> None:
    require(metric_payload(report) == metric_payload(baseline),
            f"{fixture_id}: deterministic metrics differ from B0 baseline")
    require(build_identity_payload(report) == build_identity_payload(baseline),
            f"{fixture_id}: build identity differs from B0 baseline")


def atomic_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=destination.name + ".",
                                             dir=destination.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(source.read_bytes())
        os.replace(temporary, destination)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def run(args: argparse.Namespace) -> dict:
    manifest = load_json(args.manifest)
    fixtures = contract.validate_manifest(manifest, args.fixtures_dir)
    manifest_hash = contract.file_sha256(args.manifest)
    selected = list(fixtures)
    if args.fixture:
        require(args.fixture in fixtures, f"unknown fixture {args.fixture}")
        selected = [args.fixture]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if args.write_baselines:
        require(args.phase == "B0", "only B0 reports can be written as baselines")
        args.baseline_dir.mkdir(parents=True, exist_ok=True)
    generated = []
    for fixture_id in selected:
        output = args.output_dir / report_name(fixture_id, args.report_kind)
        command = [sys.executable, str(BASELINE),
                   "--build-dir", str(args.build_dir),
                   "--phase", args.phase,
                   "--fixture", fixture_id,
                   "--profile", args.profile,
                   "--report-kind", args.report_kind,
                   "--output", str(output),
                   "--manifest", str(args.manifest),
                   "--fixtures-dir", str(args.fixtures_dir),
                   "--work-dir", str(args.work_dir / args.report_kind),
                   "--warmup", str(args.warmup)]
        if args.time_build_dir is not None:
            command.extend(["--time-build-dir", str(args.time_build_dir)])
        if args.repeat is not None:
            command.extend(["--repeat", str(args.repeat)])
        result = subprocess.run(command, cwd=ROOT, text=True,
                                capture_output=True, timeout=args.timeout,
                                check=False)
        require(result.returncode == 0,
                f"{fixture_id}: {result.stderr.strip() or result.stdout.strip()}")
        report = contract.validate_report(load_json(output), fixtures, manifest_hash)
        if args.report_kind == "deterministic_core" and args.phase == "B0":
            contract.validate_b0_model(report)
        if args.check_thresholds:
            phase_spec = load_json(args.phase_spec)
            baseline = None
            if args.phase == "Bfc" and fixture_id == "FP-SMALL":
                ref = phase_spec["measurement"]["baseline_reports"]["FP-SMALL"]["deterministic"]
                baseline = load_json(ROOT / ref["path"])
            results = thresholds.evaluate(report, phase_spec, output, baseline)
            if args.threshold_output:
                atomic_write(args.threshold_output,
                             {"schema": "tc-frontend-performance-threshold-results-v1",
                              "results": results})
            thresholds.require_all_pass(results)
        if args.compare_baselines:
            require(args.report_kind == "deterministic_core",
                    "baseline comparison requires deterministic_core")
            baseline_path = args.baseline_dir / report_name(fixture_id,
                                                            args.report_kind)
            require(baseline_path.is_file(), f"baseline report missing: {baseline_path}")
            baseline = contract.validate_report(load_json(baseline_path), fixtures,
                                                manifest_hash)
            validate_baseline(report, baseline, fixture_id)
        if args.write_baselines:
            destination = args.baseline_dir / report_name(fixture_id,
                                                          args.report_kind)
            atomic_copy(output, destination)
        generated.append(str(output))
    return {"report_kind": args.report_kind, "phase": args.phase,
            "fixtures": len(generated), "output_dir": str(args.output_dir)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--time-build-dir", type=Path)
    parser.add_argument("--phase", default="B0", choices=contract.PHASES)
    parser.add_argument("--fixture")
    parser.add_argument("--profile", default="aarch64-linux-user",
                        choices=sorted(contract.PROFILES))
    parser.add_argument("--report-kind", choices=("deterministic_core",
                                                  "observational_full"),
                        default="deterministic_core")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--fixtures-dir", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument("--work-dir", type=Path,
                        default=ROOT / ".tmp/frontend_performance_reports")
    parser.add_argument("--baseline-dir", type=Path, default=DEFAULT_BASELINES)
    parser.add_argument("--phase-spec", type=Path, default=DEFAULT_PHASE_SPEC)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--repeat", type=int)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--compare-baselines", action="store_true")
    parser.add_argument("--write-baselines", action="store_true")
    parser.add_argument("--check-thresholds", action="store_true")
    parser.add_argument("--threshold-output", type=Path)
    args = parser.parse_args(argv)
    try:
        result = run(args)
    except (ReportError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"frontend-performance reports: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
