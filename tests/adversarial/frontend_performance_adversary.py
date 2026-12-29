#!/usr/bin/env python3
"""Negative checks for 0.0.53 frontend-performance evidence validation."""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/tools"))
import frontend_performance_baseline as baseline
import frontend_performance_boundary_fixtures as boundary_fixtures
import frontend_performance_contract as contract
import frontend_performance_reports as reports
import frontend_performance_thresholds as thresholds

CONTRACT = ROOT / "tests/tools/frontend_performance_contract.py"
BASELINE = ROOT / "tests/tools/frontend_performance_baseline.py"
MANIFEST = ROOT / "tests/fixtures/frontend_performance/manifest.json"
PHASE_SPEC = ROOT / "docs/plans/TC-PhaseSpec-0.0.53.json"
EVIDENCE = ROOT / "tests/tools/frontend_performance_evidence.py"


class AdversaryError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AdversaryError(message)


def run(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=ROOT, text=True, capture_output=True,
                          timeout=300, check=False)


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--work-dir", type=Path,
                        default=ROOT / ".tmp/frontend-performance-adversary")
    args = parser.parse_args(argv)
    args.work_dir.mkdir(parents=True, exist_ok=True)
    try:
        result = run([sys.executable, str(CONTRACT), "--selftest"])
        require(result.returncode == 0,
                f"contract selftest failed: {result.stderr.strip()}")

        report_path = args.work_dir / "FP-SMALL.json"
        result = run([sys.executable, str(BASELINE),
                      "--build-dir", str(args.build_dir),
                      "--phase", "B0", "--fixture", "FP-SMALL",
                      "--report-kind", "deterministic_core",
                      "--output", str(report_path), "--repeat", "1",
                      "--warmup", "0", "--work-dir", str(args.work_dir / "baseline")])
        require(result.returncode == 0,
                f"baseline generation failed: {result.stderr.strip()}")
        valid_report = json.loads(report_path.read_text(encoding="utf-8"))

        cases = []

        mutant = copy.deepcopy(valid_report)
        mutant["lookup_operations"]["total"] += 1
        mutant_path = args.work_dir / "report-total.json"
        write_json(mutant_path, mutant)
        result = run([sys.executable, str(CONTRACT), "--check",
                      "--manifest", str(MANIFEST), "--report", str(mutant_path)])
        require(result.returncode != 0, "report total mutation was accepted")
        cases.append("report-total")

        mutant = copy.deepcopy(valid_report)
        mutant["build"]["profile"] = "unknown-profile"
        mutant_path = args.work_dir / "report-profile.json"
        write_json(mutant_path, mutant)
        result = run([sys.executable, str(CONTRACT), "--check",
                      "--manifest", str(MANIFEST), "--report", str(mutant_path)])
        require(result.returncode != 0, "report profile mutation was accepted")
        cases.append("report-profile")

        stats_path = args.work_dir / "baseline" / "FP-SMALL" / "stats.json"
        stats_payload = json.loads(stats_path.read_text(encoding="utf-8"))
        baseline.validate_stats(stats_payload)
        mutant = copy.deepcopy(stats_payload)
        mutant["frontend_performance"]["saturated"] = True
        try:
            baseline.validate_stats(mutant)
        except baseline.BaselineError:
            cases.append("saturated-counters")
        else:
            raise AdversaryError("saturated counters were accepted")

        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        mutant = copy.deepcopy(manifest)
        mutant["fixtures"][0]["files"][0]["sha256"] = "0" * 64
        mutant_path = args.work_dir / "manifest.json"
        write_json(mutant_path, mutant)
        result = run([sys.executable, str(CONTRACT), "--check",
                      "--manifest", str(mutant_path)])
        require(result.returncode != 0, "manifest hash mutation was accepted")
        cases.append("manifest-hash")

        empty_dir = args.work_dir / "missing-fixtures"
        empty_dir.mkdir(exist_ok=True)
        result = run([sys.executable, str(CONTRACT), "--check",
                      "--manifest", str(MANIFEST),
                      "--fixtures-dir", str(empty_dir)])
        require(result.returncode != 0, "missing fixture set was accepted")
        cases.append("missing-fixtures")

        phase = json.loads(PHASE_SPEC.read_text(encoding="utf-8"))
        phase["status"] = "frozen"
        phase["freeze"]["frozen"] = True
        phase["freeze"]["commit"] = run(
            ["git", "rev-parse", "HEAD"]).stdout.strip()
        phase["metrics"]["threshold_metrics"] = {}
        phase["metrics"]["frozen_thresholds"]["G16c"] = {}
        phase["measurement"]["baseline_reports"] = {}
        mutant_path = args.work_dir / "phase-spec.json"
        write_json(mutant_path, phase)
        result = run([sys.executable, str(CONTRACT), "--check",
                      "--phase-spec", str(mutant_path)])
        require(result.returncode != 0, "empty frozen thresholds were accepted")
        cases.append("empty-thresholds")

        phase = json.loads(PHASE_SPEC.read_text(encoding="utf-8"))
        call40 = json.loads((ROOT / "tests/fixtures/frontend_performance/b0/FP-CALL-40.json")
                            .read_text(encoding="utf-8"))
        call40["phase"] = "B1"
        local_limit = phase["metrics"]["frozen_thresholds"]["G16c"][
            "local_lookup_operations_max"]["value"]
        call40["lookup_operations"]["local_probes"] = local_limit + 1
        call40["lookup_operations"]["total"] = sum(
            value for key, value in call40["lookup_operations"].items() if key != "total")
        mutant_path = args.work_dir / "B1-FP-CALL-40.json"
        write_json(mutant_path, call40)
        results = thresholds.evaluate(call40, phase, mutant_path)
        require(any(item["result"] == "fail" for item in results),
                "scale threshold mutation was not detected")
        try:
            thresholds.require_all_pass(results)
        except thresholds.ThresholdError:
            cases.append("scale-threshold")
        else:
            raise AdversaryError("failed scale thresholds were accepted")

        stored_baseline = json.loads(
            (ROOT / "tests/fixtures/frontend_performance/b0/FP-SMALL.json")
            .read_text(encoding="utf-8"))
        mutant = copy.deepcopy(stored_baseline)
        mutant["build"]["binary_sha256"] = "0" * 64
        try:
            reports.validate_baseline(valid_report, mutant, "FP-SMALL")
        except reports.ReportError:
            cases.append("reproducible-baseline")
        else:
            raise AdversaryError("reproducible baseline drift was accepted")

        observational = json.loads(
            (ROOT / "tests/fixtures/frontend_performance/b0/FP-SMALL-observational.json")
            .read_text(encoding="utf-8"))
        mutant = copy.deepcopy(observational)
        mutant["sampling"]["aggregate"]["wall_time_ns"]["median"] += 1
        try:
            contract.validate_report(mutant, {"FP-SMALL": manifest["fixtures"][0]},
                                     contract.file_sha256(MANIFEST))
        except contract.ContractError:
            cases.append("time-aggregate")
        else:
            raise AdversaryError("observational aggregate drift was accepted")

        mutant = copy.deepcopy(call40)
        mutant["build"]["toolchain_manifest_sha256"] = "0" * 64
        try:
            thresholds.evaluate(mutant, phase, mutant_path)
        except thresholds.ThresholdError:
            cases.append("threshold-identity")
        else:
            raise AdversaryError("threshold build identity drift was accepted")

        boundary_manifest = json.loads(
            (ROOT / "tests/fixtures/frontend_performance/boundary/manifest.json")
            .read_text(encoding="utf-8"))
        mutant = copy.deepcopy(boundary_manifest)
        sentinel = next(item for item in mutant["fixtures"]
                        if item["id"] == "FP-BOUNDARY-SENTINEL")
        sentinel["metadata"]["reserved"] = ["0"]
        try:
            boundary_fixtures.validate_manifest(mutant)
        except boundary_fixtures.BoundaryError:
            cases.append("boundary-sentinel")
        else:
            raise AdversaryError("boundary sentinel drift was accepted")

        mutant = copy.deepcopy(valid_report)
        mutant["fixture_id"] = "FP-CALL-40"
        try:
            contract.validate_report(mutant, {"FP-SMALL": manifest["fixtures"][0]},
                                     contract.file_sha256(MANIFEST))
        except contract.ContractError:
            cases.append("wrong-fixture")
        else:
            raise AdversaryError("wrong fixture identity was accepted")

        result = run([sys.executable, str(EVIDENCE), "selftest"])
        require(result.returncode == 0,
                f"G16c evidence selftest failed: {result.stderr.strip()}")
        cases.append("g16c-evidence-selftest")

        print(json.dumps({"cases": cases, "killed": len(cases)}, sort_keys=True))
        return 0
    except (AdversaryError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"frontend-performance adversary: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
