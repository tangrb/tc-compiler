#!/usr/bin/env python3
"""Focused positive checks for the acceptance runner."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
import acceptance  # noqa: E402
import acceptance_report  # noqa: E402


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: acceptance_test.py BUILD_DIR", file=sys.stderr)
        return 2
    build_dir = Path(sys.argv[1]).resolve()
    test_jobs = acceptance.cache_value(build_dir, "TC_TEST_JOBS") or "1"

    items = [acceptance.Item(id=f"item-{index}", kind="ctest",
                             weight=weight)
             for index, weight in enumerate((1, 2, 3, 4, 5, 6, 7, 8))]
    first = acceptance.weighted_shards(items, 4)
    second = acceptance.weighted_shards(list(reversed(items)), 4)
    flat = [item.id for shard in first for item in shard.items]
    check(len(flat) == len(items) == len(set(flat)),
          "weighted sharding must partition every item exactly once")
    check([[item.id for item in shard.items] for shard in first] ==
          [[item.id for item in shard.items] for shard in second],
          "weighted sharding must be deterministic")

    closeout_items = acceptance.select_closeout_items(build_dir)
    check(len(closeout_items) == 51, "closeout phase must contain 51 checks")
    gate_items = acceptance.select_gate_items(build_dir, None)
    check(sum(item.kind == "ctest" for item in gate_items) == 19,
          "gates phase must contain all adversarial CTests")
    check(sum(item.kind == "command" for item in gate_items) == 1,
          "gates phase must contain the HEAD diff check")

    with tempfile.TemporaryDirectory(prefix="acceptance-test-",
                                     dir=ROOT / ".tmp") as temporary:
        root = Path(temporary)
        junit = root / "junit.xml"
        junit.write_text(
            '<testsuite tests="3" failures="1" skipped="1" disabled="0">'
            '<testcase name="pass" time="0.1"/>'
            '<testcase name="timeout" time="1.0"><failure message="Timeout"/>'
            '</testcase><testcase name="skip"><skipped/></testcase></testsuite>',
            encoding="utf-8")
        expected = [acceptance.Item(id=name, kind="ctest")
                    for name in ("pass", "timeout", "skip")]
        observed = acceptance.parse_junit(junit, expected)
        check(observed["pass"]["status"] == acceptance.PASSED,
              "passing JUnit case must pass")
        check(observed["timeout"]["status"] == acceptance.TIMEOUT,
              "Timeout failure must be classified as timeout")
        check(observed["skip"]["status"] == acceptance.FAILED,
              "SKIP must fail closed")

        check(acceptance_report.percentile([1, 2, 3, 4], 95) == 4,
              "report percentile must use nearest-rank ordering")
        check(acceptance_report.deadline_class("harness.selftest") == "semantic",
              "harness deadlines must remain semantic")
        check(acceptance_report.deadline_class("backend.perf") == "infrastructure",
              "backend watchdog must remain infrastructure")
        semantic = acceptance.item_record(
            acceptance.Item(id="harness.selftest", kind="ctest",
                            timeout_s=100.0),
            acceptance.PASSED, duration_s=80.0)
        infrastructure = acceptance.item_record(
            acceptance.Item(id="backend.perf", kind="ctest",
                            timeout_s=100.0),
            acceptance.PASSED, duration_s=80.0)
        suggestions = acceptance_report.calibration_suggestions(
            [semantic, infrastructure])
        check(len(suggestions) == 1 and suggestions[0]["id"] == "backend.perf" and
              suggestions[0]["suggested_timeout_s"] == 120,
              "calibration must only suggest infrastructure watchdog changes")

        report = root / "report"
        log = report / "pass.log"
        log.parent.mkdir(parents=True)
        log.write_bytes(b"ok\n")
        record = acceptance.item_record(expected[0], acceptance.PASSED)
        record["evidence"] = acceptance.evidence_record(log, report)
        check(acceptance.evidence_valid(record, report),
              "valid evidence must be accepted")
        mismatched = acceptance.item_record(expected[0], acceptance.PASSED)
        mismatched["kind"] = "command"
        try:
            acceptance.validate_state_items(
                {"items": [mismatched], "summary": acceptance.state_summary([mismatched])},
                expected[:1])
        except acceptance.AcceptanceError:
            check(True, "state metadata mismatch must be rejected")
        else:
            check(False, "state metadata mismatch must be rejected")
        log.write_bytes(b"tampered\n")
        check(not acceptance.evidence_valid(record, report),
              "tampered evidence must be rejected")

        identity = {"schema": acceptance.SCHEMA}
        identity_hash = acceptance.sha256_bytes(
            acceptance.canonical_json(identity))
        shards = acceptance.weighted_shards(expected[:1], 1)
        state_dir = acceptance.state_path(report, identity_hash, "ctest", 0, 1)
        acceptance.write_state(state_dir, identity, identity_hash, "ctest", 0, 1,
                               acceptance.PASSED,
                               [acceptance.item_record(expected[0],
                                                       acceptance.PASSED,
                                                       evidence=record["evidence"])])
        output = io.StringIO()
        with redirect_stdout(output):
            status = acceptance.aggregate(report, identity, identity_hash,
                                          "ctest", shards, 1)
        check(status == 1 and "invalid evidence" in output.getvalue(),
              "aggregation must reject invalid evidence")

        telemetry = root / "telemetry"
        telemetry_log = telemetry / "backend-perf.log"
        telemetry_log.parent.mkdir(parents=True)
        telemetry_log.write_bytes(b"measured\n")
        telemetry_item = acceptance.Item(id="backend.perf", kind="ctest",
                                         weight=1800, timeout_s=100.0)
        telemetry_record = acceptance.item_record(
            telemetry_item, acceptance.PASSED, duration_s=80.0,
            evidence=acceptance.evidence_record(telemetry_log, telemetry))
        acceptance.write_state(
            acceptance.state_path(telemetry, identity_hash, "ctest", 0, 1),
            identity, identity_hash, "ctest", 0, 1,
            acceptance.PASSED, [telemetry_record])
        loaded_identity, loaded_records, load_failures = \
            acceptance_report.load_run(telemetry, "ctest", 1, None)
        check(loaded_identity == identity and not load_failures and
              len(loaded_records) == 1,
              "report loader must accept a complete valid shard")
        telemetry_report = acceptance_report.build_report(
            loaded_identity, loaded_records, load_failures, "ctest", 1,
            identity_hash)
        check(telemetry_report["duration"]["p95"] == 80.0 and
              telemetry_report["by_deadline_class"]["infrastructure"]["count"] == 1 and
              len(telemetry_report["calibration_suggestions"]) == 1,
              "report must expose timing and infrastructure calibration data")
        report_script = ROOT / "tests" / "tools" / "acceptance_report.py"
        report_output = root / "telemetry-report.json"
        reported = subprocess.run(
            [sys.executable, str(report_script), "--report-dir", str(telemetry),
             "--phase", "ctest", "--shard-count", "1", "--check",
             "--output", str(report_output)],
            cwd=ROOT, check=False, capture_output=True, text=True)
        check(reported.returncode == 0 and report_output.is_file(),
              "report CLI must write a checked timing report")
        timed_out = acceptance.item_record(
            telemetry_item, acceptance.TIMEOUT, duration_s=100.0,
            reason="Timeout")
        acceptance.write_state(
            acceptance.state_path(telemetry, identity_hash, "ctest", 0, 1),
            identity, identity_hash, "ctest", 0, 1,
            acceptance.FAILED, [timed_out])
        rejected = subprocess.run(
            [sys.executable, str(report_script), "--report-dir", str(telemetry),
             "--phase", "ctest", "--shard-count", "1", "--check"],
            cwd=ROOT, check=False, capture_output=True, text=True)
        check(rejected.returncode == 1,
              "report --check must reject a timed-out item")

        command_report = root / "command-report"
        command_item = acceptance.Item(
            id="command:selftest", kind="command", weight=1,
            command=[sys.executable, "-c", "pass"])
        command_record = acceptance.execute_command_item(
            command_item, acceptance.acceptance_environment(build_dir),
            command_report, "command-selftest")
        check(command_record["id"] == command_item.id and
              command_record["kind"] == "command" and
              command_record["status"] == acceptance.PASSED,
              "command execution must retain item metadata")

        closeout_report = root / "closeout-gates"
        gate_items = acceptance.select_gate_items(build_dir, None)
        gate_shards = acceptance.weighted_shards(gate_items, 2)
        gate_identity, gate_hash = acceptance.build_identity(
            build_dir, "gates", 2, int(test_jobs),
            {"adversarial_only": True}, None)
        for shard in gate_shards:
            records = []
            for item in shard.items:
                gate_log = closeout_report / f"{item.id.replace(':', '_')}.log"
                gate_log.parent.mkdir(parents=True, exist_ok=True)
                gate_log.write_bytes(b"passed\n")
                gate_record = acceptance.item_record(item, acceptance.PASSED)
                gate_record["evidence"] = acceptance.evidence_record(
                    gate_log, closeout_report)
                records.append(gate_record)
            acceptance.write_state(
                acceptance.state_path(closeout_report, gate_hash, "gates",
                                      shard.index, 2),
                gate_identity, gate_hash, "gates", shard.index, 2,
                acceptance.PASSED, records)
        reused_gates = subprocess.run(
            [sys.executable, str(ROOT / "tests" / "closeout.py"),
             "--build-dir", str(build_dir), "--phase", "gates",
             "--gate-shards", "2", "--acceptance-report-dir",
             str(closeout_report)],
            cwd=ROOT, check=False, capture_output=True, text=True)
        check(reused_gates.returncode == 0,
              "closeout must verify and reuse matching acceptance gates evidence")
        static_list = subprocess.run(
            [sys.executable, str(ROOT / "tests" / "closeout.py"),
             "--build-dir", str(build_dir), "--phase", "static", "--list"],
            cwd=ROOT, check=False, capture_output=True, text=True)
        check(static_list.returncode == 0 and
              len(static_list.stdout.splitlines()) == 51,
              "closeout --phase static lists the 51 static checks")
        gate_list = subprocess.run(
            [sys.executable, str(ROOT / "tests" / "closeout.py"),
             "--build-dir", str(build_dir), "--phase", "gates", "--list"],
            cwd=ROOT, check=False, capture_output=True, text=True)
        check(gate_list.returncode == 0 and
              len(gate_list.stdout.splitlines()) == 2,
              "closeout --phase gates lists the two automation gates")

    script = ROOT / "tests" / "acceptance.py"
    report_dir = ROOT / ".tmp" / "acceptance-selftest"
    common = [sys.executable, str(script), "--build-dir", str(build_dir),
              "--include", r"^(ir\.unit|aot\.unit)$", "--shard-count", "2",
              "--test-jobs", test_jobs, "--report-dir", str(report_dir)]
    result = subprocess.run([*common, "--phase", "ctest", "--all-shards"],
                            cwd=ROOT, check=False)
    check(result.returncode == 0, "acceptance all-shards run failed")
    result = subprocess.run([*common, "--phase", "aggregate",
                             "--target-phase", "ctest"],
                            cwd=ROOT, check=False)
    check(result.returncode == 0, "acceptance aggregation failed")
    resumed = subprocess.run([*common, "--phase", "ctest", "--shard-index", "0",
                              "--resume"], cwd=ROOT, check=False,
                             capture_output=True, text=True)
    check(resumed.returncode == 0 and "reuse ctest shard" in resumed.stdout,
          "resume must reuse a passing shard")
    invalid = subprocess.run([sys.executable, str(script), "--phase", "ctest",
                              "--shard-count", "0"], cwd=ROOT, check=False,
                             capture_output=True)
    check(invalid.returncode == 2, "invalid shard count must be a usage error")
    print("acceptance runner: positive checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
