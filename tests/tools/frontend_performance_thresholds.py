#!/usr/bin/env python3
"""Evaluate frozen G16c stage thresholds against performance reports."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

LOOKUPS = ("member", "field", "local", "ct_local", "function", "ct_value",
           "static", "label", "source_file")


class ThresholdError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ThresholdError(message)


def load_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ThresholdError(f"cannot read {path}: {exc}") from exc
    require(isinstance(value, dict), f"{path} must contain an object")
    return value


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def metric_value(report: dict, metric: str, baseline: dict | None = None) -> object:
    operations = report.get("lookup_operations", {})
    for name in LOOKUPS:
        if metric == f"frontend.{name}_lookup_operations":
            return (operations[f"{name}_probes"] +
                    operations[f"{name}_comparisons"] +
                    operations[f"{name}_direct_accesses"])
    if metric == "frontend.index_build_operations":
        return sum(operations[key] for key in
                   ("index_inserts", "index_growths", "index_rehashes",
                    "index_zero_slots"))
    if metric == "frontend.index_allocations":
        return report["index_allocations"]["total"]
    if metric == "frontend.index_copied_bytes":
        return report["index_copied_bytes"]["total"]
    if metric == "frontend.index_peak_bytes":
        return report["index_peak_bytes"]["combined_peak"]
    if metric == "cli.arena_peak_bytes":
        return report["cli_arena_peak_bytes"]
    if metric == "process.maxrss_bytes":
        return report["process_peak_rss_bytes"]
    if metric == "compile.wall_ns":
        return report["wall_time_ns"]
    if metric == "small_program.memory_regression_allowed":
        require(baseline is not None, "small-program regression needs its B0 baseline")
        return report["cli_arena_peak_bytes"] > baseline["cli_arena_peak_bytes"]
    raise ThresholdError(f"unsupported metric {metric}")


def compare(observed: object, comparison: str, threshold: object) -> bool:
    if comparison == "<=":
        return observed <= threshold
    if comparison == ">=":
        return observed >= threshold
    if comparison == "==":
        return observed == threshold
    raise ThresholdError(f"unsupported comparison {comparison}")


def evaluate(report: dict, phase_spec: dict, report_path: Path,
             baseline: dict | None = None) -> list[dict]:
    frozen = phase_spec["metrics"]["frozen_thresholds"]["G16c"]
    require(isinstance(frozen, dict), "frozen G16c thresholds are missing")
    results = []
    for threshold_id, item in frozen.items():
        if item["phase"] != report["phase"]:
            continue
        if item["fixture"] is not None and item["fixture"] != report["fixture_id"]:
            continue
        if item["profile"] is not None and item["profile"] != report["build"]["profile"]:
            continue
        identity = item["build_identity"]
        require(report["build"]["build_type"] == identity["build_type"],
                f"{threshold_id}: build type differs from frozen identity")
        require(report["build"]["stats_build"] is identity["stats_build"],
                f"{threshold_id}: statistics mode differs from frozen identity")
        for key in ("toolchain_manifest_sha256", "measurement_script_sha256"):
            require(report["build"][key] == identity[key],
                    f"{threshold_id}: {key} differs from frozen identity")
        require(report["fixture_manifest_sha256"] == identity["fixture_manifest_sha256"],
                f"{threshold_id}: fixture manifest differs from frozen identity")
        observed = metric_value(report, item["metric"], baseline)
        passed = compare(observed, item["comparison"], item["value"])
        results.append({
            "id": threshold_id,
            "metric": item["metric"],
            "fixture": item["fixture"],
            "profile": item["profile"],
            "phase": item["phase"],
            "comparison": item["comparison"],
            "observed": observed,
            "threshold": item["value"],
            "unit": item["unit"],
            "result": "pass" if passed else "fail",
            "evidence": {"path": str(report_path),
                         "sha256": file_sha256(report_path)},
        })
    if report["phase"] != "B0":
        require(results, f"no frozen thresholds apply to {report['phase']} report")
    return results


def require_all_pass(results: list[dict]) -> None:
    if any(item["result"] != "pass" for item in results):
        raise ThresholdError("one or more frozen thresholds failed")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--phase-spec", required=True, type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        report = load_json(args.report)
        phase_spec = load_json(args.phase_spec)
        baseline = load_json(args.baseline) if args.baseline else None
        results = evaluate(report, phase_spec, args.report, baseline)
        payload = {"schema": "tc-frontend-performance-threshold-results-v1",
                   "results": results}
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(payload, indent=2) + "\n",
                                   encoding="utf-8")
        if any(item["result"] != "pass" for item in results):
            raise ThresholdError("one or more frozen thresholds failed")
    except (ThresholdError, OSError, ValueError) as exc:
        print(f"frontend-performance thresholds: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"thresholds": len(results),
                      "failed": sum(item["result"] == "fail" for item in results)},
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
