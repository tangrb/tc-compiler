#!/usr/bin/env python3
"""Generate the G16c Bfc scale, fit, and paired final-candidate report."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys

import frontend_performance_baseline as baseline
import frontend_performance_contract as contract
import frontend_performance_reports as reports
import frontend_performance_thresholds as thresholds

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "tests/tools/frontend_performance_reports.py"
DEFAULT_MANIFEST = ROOT / "tests/fixtures/frontend_performance/manifest.json"
DEFAULT_FIXTURES = ROOT / ".tmp/frontend_performance"
DEFAULT_PHASE_SPEC = ROOT / "docs/plans/TC-PhaseSpec-0.0.53.json"


class FinalError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise FinalError(message)


def file_sha256(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise FinalError(f"cannot hash {path}: {exc}") from exc


def cmake_value(build_dir: Path, key: str) -> str:
    return baseline.cmake_value(build_dir, key)


def validate_build(build_dir: Path, *, stats: bool) -> None:
    require(cmake_value(build_dir, "CMAKE_BUILD_TYPE") == "Release",
            f"{build_dir}: Bfc requires a Release build")
    actual = cmake_value(build_dir, "TC_FRONTEND_MEMORY_STATS") == "ON"
    require(actual is stats, f"{build_dir}: unexpected statistics mode")
    require((build_dir / "src/driver/tc-aot").is_file(),
            f"{build_dir}: tc-aot is missing")


def ensure_time_build(args: argparse.Namespace) -> None:
    compiler = cmake_value(args.build_dir, "CMAKE_C_COMPILER")
    require(bool(compiler), "cannot identify the candidate C compiler")
    configure = subprocess.run(
        ["cmake", "-S", str(ROOT), "-B", str(args.time_build_dir),
         "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_C_COMPILER={compiler}",
         "-DTC_FRONTEND_MEMORY_STATS=OFF", "-DTC_ENABLE_AOT_TESTS=OFF"],
        cwd=ROOT, text=True, capture_output=True, timeout=600, check=False)
    require(configure.returncode == 0,
            f"cannot configure Stats-OFF companion build: {configure.stderr.strip()}")
    built = subprocess.run(
        ["cmake", "--build", str(args.time_build_dir), "-j", str(args.jobs)],
        cwd=ROOT, text=True, capture_output=True, timeout=900, check=False)
    require(built.returncode == 0,
            f"cannot build Stats-OFF companion build: {built.stderr.strip()}")


def run_reports(args: argparse.Namespace, report_kind: str) -> Path:
    output_dir = args.output_dir / report_kind
    work_dir = args.work_dir / report_kind
    command = [
        sys.executable, str(REPORTS),
        "--build-dir", str(args.build_dir),
        "--time-build-dir", str(args.time_build_dir),
        "--phase", "Bfc", "--report-kind", report_kind,
        "--output-dir", str(output_dir),
        "--work-dir", str(work_dir),
        "--manifest", str(args.manifest),
        "--fixtures-dir", str(args.fixtures_dir),
        "--phase-spec", str(args.phase_spec),
        "--timeout", str(args.timeout),
        "--check-thresholds",
    ]
    if args.repeat is not None:
        command.extend(["--repeat", str(args.repeat)])
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True,
                            timeout=max(args.timeout * 60, 1800), check=False)
    require(result.returncode == 0,
            f"Bfc {report_kind} failed: {result.stderr.strip() or result.stdout.strip()}")
    return output_dir


def fixture_category(fixture_id: str) -> str:
    if fixture_id == "FP-SMALL":
        return "SMALL"
    match = re.fullmatch(r"FP-([A-Z]+)-[0-9]+", fixture_id)
    require(match is not None, f"unknown fixture category: {fixture_id}")
    return match.group(1)


def operation_total(report: dict) -> int:
    return report["lookup_operations"]["total"]


def linear_fit(points: list[dict]) -> dict:
    require(len(points) >= 2, "a scale fit needs at least two points")
    unique = {}
    for point in points:
        size = point["source_bytes"]
        require(size > 0, "scale fit source size must be positive")
        require(size not in unique or unique[size] == point["operations"],
                "duplicate scale point has inconsistent operations")
        unique[size] = point["operations"]
    xs = [math.log2(size) for size in sorted(unique)]
    ys = [math.log2(unique[size]) for size in sorted(unique)]
    x_mean = sum(xs) / len(xs)
    y_mean = sum(ys) / len(ys)
    denominator = sum((x - x_mean) ** 2 for x in xs)
    require(denominator > 0, "scale fit has no independent size points")
    slope = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys)) / denominator
    intercept = y_mean - slope * x_mean
    predicted = [intercept + slope * x for x in xs]
    residual = sum((y - value) ** 2 for y, value in zip(ys, predicted))
    total = sum((y - y_mean) ** 2 for y in ys)
    r_squared = 1.0 if total == 0 else 1.0 - residual / total
    return {"points": len(points), "unique_sizes": len(unique),
            "log2_slope": slope, "log2_intercept": intercept,
            "r_squared": r_squared, "observational_only": True}


def build_fits(deterministic: dict[str, dict]) -> list[dict]:
    grouped: dict[str, list[dict]] = {}
    for fixture_id, report in deterministic.items():
        category = fixture_category(fixture_id)
        if category == "SMALL":
            continue
        source_bytes = sum(item["bytes"] for item in report["sources"])
        grouped.setdefault(category, []).append({
            "fixture_id": fixture_id,
            "source_bytes": source_bytes,
            "modules": report["topology"]["modules"],
            "operations": operation_total(report),
            "operations_per_byte": operation_total(report) / source_bytes,
        })
    fits = []
    for category in sorted(grouped):
        points = sorted(grouped[category], key=lambda item: item["source_bytes"])
        fits.append({"category": category, "fixtures": points,
                     "fit": linear_fit(points)})
    return fits


def baseline_report(phase_spec: dict, fixture_id: str, kind: str) -> dict:
    key = "deterministic" if kind == "deterministic_core" else "observational"
    reference = phase_spec["measurement"]["baseline_reports"][fixture_id][key]
    return contract.load_json(ROOT / reference["path"])


def paired_reports(phase_spec: dict, deterministic: dict[str, dict],
                   observational: dict[str, dict]) -> list[dict]:
    policy = phase_spec["metrics"]["time_policy"]
    parameters = policy["parameters"]
    pairs = []
    for fixture_id in sorted(deterministic):
        b0_core = baseline_report(phase_spec, fixture_id, "deterministic_core")
        bfc_core = deterministic[fixture_id]
        b0_obs = baseline_report(phase_spec, fixture_id, "observational_full")
        bfc_obs = observational[fixture_id]
        for key in ("toolchain_manifest_sha256", "measurement_script_sha256"):
            require(bfc_core["build"][key] == b0_core["build"][key],
                    f"{fixture_id}: deterministic {key} differs from B0")
            require(bfc_obs["build"][key] == b0_obs["build"][key],
                    f"{fixture_id}: observational {key} differs from B0")
        require(bfc_core["fixture_manifest_sha256"] ==
                b0_core["fixture_manifest_sha256"],
                f"{fixture_id}: fixture manifest differs from B0")
        require(bfc_obs["fixture_manifest_sha256"] ==
                b0_obs["fixture_manifest_sha256"],
                f"{fixture_id}: observational fixture manifest differs from B0")
        b0_wall = b0_obs["wall_time_ns"]
        bfc_wall = bfc_obs["wall_time_ns"]
        delta_pct = 0.0 if b0_wall == 0 else (bfc_wall - b0_wall) * 100.0 / b0_wall
        review = max(b0_wall * (100 + parameters["review_pct"]) // 100,
                     b0_wall + parameters["absolute_floor_ns"])
        failure = max(b0_wall * (100 + parameters["fail_pct"]) // 100,
                      b0_wall + parameters["absolute_floor_ns"])
        if bfc_wall > failure:
            time_band = "failure_band_observed"
        elif bfc_wall > review:
            time_band = "review_band_observed"
        else:
            time_band = "within_review_band"
        pairs.append({
            "fixture_id": fixture_id,
            "deterministic": {
                "b0_operations": operation_total(b0_core),
                "bfc_operations": operation_total(bfc_core),
                "operation_delta": operation_total(bfc_core) - operation_total(b0_core),
                "b0_cli_arena_peak_bytes": b0_core["cli_arena_peak_bytes"],
                "bfc_cli_arena_peak_bytes": bfc_core["cli_arena_peak_bytes"],
                "cli_arena_peak_delta_bytes": bfc_core["cli_arena_peak_bytes"] -
                                               b0_core["cli_arena_peak_bytes"],
            },
            "observational": {
                "b0_wall_time_ns": b0_wall,
                "bfc_wall_time_ns": bfc_wall,
                "wall_time_delta_percent": delta_pct,
                "review_band_ns": review,
                "failure_band_ns": failure,
                "band": time_band,
                "blocking": policy["mode"] == "dual_threshold",
            },
        })
    return pairs


def collect_thresholds(phase_spec: dict, deterministic: dict[str, dict],
                       observational: dict[str, dict],
                       deterministic_dir: Path,
                       observational_dir: Path) -> list[dict]:
    results = []
    for fixture_id in sorted(deterministic):
        for kind, report, directory in (
                ("deterministic_core", deterministic[fixture_id], deterministic_dir),
                ("observational_full", observational[fixture_id], observational_dir)):
            path = directory / reports.report_name(fixture_id, kind)
            baseline_report_value = baseline_report(phase_spec, fixture_id, kind) \
                if fixture_id == "FP-SMALL" else None
            evaluated = thresholds.evaluate(report, phase_spec, path,
                                            baseline_report_value)
            results.extend(evaluated)
    unique = {}
    for item in results:
        require(item["id"] not in unique, f"duplicate threshold result {item['id']}")
        unique[item["id"]] = item
    expected = {key for key, item in
                phase_spec["metrics"]["frozen_thresholds"]["G16c"].items()
                if item["phase"] == "Bfc"}
    require(set(unique) == expected,
            f"Bfc threshold set differs: {sorted(expected - set(unique))}")
    thresholds.require_all_pass(list(unique.values()))
    return [unique[key] for key in sorted(unique)]


def load_report_set(directory: Path, fixtures: dict, manifest_hash: str,
                    report_kind: str) -> dict[str, dict]:
    loaded = {}
    for fixture_id in fixtures:
        path = directory / reports.report_name(fixture_id, report_kind)
        report = contract.validate_report(contract.load_json(path), fixtures,
                                          manifest_hash)
        require(report["phase"] == "Bfc" and
                report["fixture_id"] == fixture_id and
                report["report_kind"] == report_kind,
                f"unexpected Bfc report identity: {path}")
        loaded[fixture_id] = report
    return loaded


def generate(args: argparse.Namespace) -> dict:
    validate_build(args.build_dir, stats=True)
    ensure_time_build(args)
    validate_build(args.time_build_dir, stats=False)
    phase_spec = contract.load_json(args.phase_spec)
    manifest = contract.load_json(args.manifest)
    fixtures = contract.validate_manifest(manifest, args.fixtures_dir)
    manifest_hash = contract.file_sha256(args.manifest)
    contract.validate_phase_spec(phase_spec, fixtures, manifest_hash)
    require(phase_spec["status"] == "frozen", "Bfc requires a frozen PhaseSpec")
    try:
        args.output_dir.resolve().relative_to((ROOT / ".tmp").resolve())
    except ValueError as exc:
        raise FinalError("Bfc output must remain beneath .tmp/") from exc
    args.output_dir.mkdir(parents=True, exist_ok=True)
    allowed = {"deterministic_core", "observational_full", "final.json"}
    require(all(path.name in allowed for path in args.output_dir.iterdir()),
            "Bfc output directory contains unrelated entries")

    deterministic_dir = run_reports(args, "deterministic_core")
    observational_dir = run_reports(args, "observational_full")
    deterministic = load_report_set(deterministic_dir, fixtures, manifest_hash,
                                    "deterministic_core")
    observational = load_report_set(observational_dir, fixtures, manifest_hash,
                                    "observational_full")
    threshold_results = collect_thresholds(
        phase_spec, deterministic, observational, deterministic_dir,
        observational_dir)
    fits = build_fits(deterministic)
    pairs = paired_reports(phase_spec, deterministic, observational)
    commit = deterministic["FP-SMALL"]["build"]["commit"]
    require(all(report["build"]["commit"] == commit
                for report in deterministic.values()),
            "deterministic Bfc reports do not share one commit")
    require(all(report["build"]["commit"] == commit
                for report in observational.values()),
            "observational Bfc reports do not share one commit")

    fixture_records = []
    for fixture_id in sorted(fixtures):
        core_path = deterministic_dir / reports.report_name(fixture_id,
                                                           "deterministic_core")
        obs_path = observational_dir / reports.report_name(fixture_id,
                                                          "observational_full")
        fixture_records.append({
            "id": fixture_id,
            "category": fixture_category(fixture_id),
            "source_bytes": sum(item["bytes"] for item in fixtures[fixture_id]["files"]),
            "sha256": fixtures[fixture_id]["sha256"],
            "deterministic": {
                "path": core_path.relative_to(args.output_dir).as_posix(),
                "sha256": file_sha256(core_path),
            },
            "observational": {
                "path": obs_path.relative_to(args.output_dir).as_posix(),
                "sha256": file_sha256(obs_path),
            },
        })
    payload = {
        "schema": "tc-frontend-performance-final-v1",
        "phase": "Bfc",
        "commit": commit,
        "fixture_manifest_sha256": manifest_hash,
        "build": {
            "deterministic": deterministic["FP-SMALL"]["build"],
            "observational": observational["FP-SMALL"]["build"],
        },
        "fixtures": fixture_records,
        "fits": fits,
        "pairs": pairs,
        "threshold_results": threshold_results,
        "time_policy": {
            "mode": phase_spec["metrics"]["time_policy"]["mode"],
            "blocking": phase_spec["metrics"]["time_policy"]["mode"] ==
                        "dual_threshold",
        },
        "result": "pass",
    }
    output = args.output_dir / "final.json"
    baseline.atomic_write(output, payload)
    return {"output": str(output), "fixtures": len(fixture_records),
            "fits": len(fits), "thresholds": len(threshold_results),
            "result": payload["result"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--time-build-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--phase-spec", type=Path, default=DEFAULT_PHASE_SPEC)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--fixtures-dir", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument("--repeat", type=int)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args(argv)
    if args.repeat is not None and args.repeat < 1:
        parser.error("--repeat must be positive")
    if args.timeout < 1:
        parser.error("--timeout must be positive")
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    try:
        result = generate(args)
    except (FinalError, contract.ContractError, thresholds.ThresholdError,
            OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"frontend-performance final: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
