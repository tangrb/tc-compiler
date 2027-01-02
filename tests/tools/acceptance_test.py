#!/usr/bin/env python3
"""Focused positive checks for the acceptance runner."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests" / "tools"))
import acceptance  # noqa: E402
import acceptance_bundle  # noqa: E402
import acceptance_report  # noqa: E402
import closeout  # noqa: E402
import test_impact  # noqa: E402


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: acceptance_test.py BUILD_DIR", file=sys.stderr)
        return 2
    build_dir = Path(sys.argv[1]).resolve()
    test_jobs = acceptance.cache_value(build_dir, "TC_TEST_JOBS") or "1"
    check(acceptance.relative_path_parts("evidence/ctest/log") ==
          ("evidence", "ctest", "log"),
          "canonical POSIX evidence paths must be accepted")
    for invalid_path in (r"..\escape.json", r"foo\bar.json", r"C:\outside.json"):
        try:
            acceptance.relative_path_parts(invalid_path)
        except acceptance.AcceptanceError:
            check(True, "non-portable evidence path must be rejected")
        else:
            check(False, "non-portable evidence path must be rejected")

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
    check(all(all(left.weight >= right.weight
                  for left, right in zip(shard.items, shard.items[1:]))
              for shard in first),
          "heavy items must run first within each shard")
    stable_items = [
        acceptance.Item(id="stable-a", kind="ctest", weight=10,
                        estimated_duration_s=1.0),
        acceptance.Item(id="stable-b", kind="ctest", weight=10,
                        estimated_duration_s=100.0),
        acceptance.Item(id="stable-c", kind="ctest", weight=10,
                        estimated_duration_s=2.0),
    ]
    stable_first = acceptance.weighted_shards(stable_items, 2)
    for item in stable_items:
        item.estimated_duration_s = 50.0
    stable_second = acceptance.weighted_shards(stable_items, 2)
    check([{item.id for item in shard.items} for shard in stable_first] ==
          [{item.id for item in shard.items} for shard in stable_second],
          "history estimates must not change shard membership")
    check(acceptance.ctest_weight({"TIMEOUT": 1800}, "slow",
                                  {"slow": 12.4}) == 12,
          "historical duration must override timeout weight")
    check(acceptance.ctest_weight({"TIMEOUT": 1800}, "slow", {}) == 1800,
          "timeout weight must remain the fallback")
    lane_items = [
        acceptance.Item(id=f"core-{index}", kind="ctest", weight=index + 1)
        for index in range(6)
    ] + [
        acceptance.Item(id=f"evidence-{index}", kind="ctest", weight=10 + index,
                        metadata={"labels": ["toolchain", "evidence"]})
        for index in range(3)
    ]
    lane_shards = acceptance.weighted_shards(lane_items, 8, 2)
    check([shard.index for shard in lane_shards] == list(range(8)),
          "lane sharding must retain contiguous global shard indices")
    check(all("evidence" not in item.metadata.get("labels", [])
              for shard in lane_shards[:6] for item in shard.items),
          "evidence items must not enter correctness shards")
    check(all("evidence" in item.metadata.get("labels", [])
              for shard in lane_shards[6:] for item in shard.items),
          "evidence shards must contain only evidence items")
    check(sorted(item.id for shard in lane_shards for item in shard.items) ==
          sorted(item.id for item in lane_items),
          "lane sharding must partition every item exactly once")
    check([[item.id for item in shard.items] for shard in lane_shards] ==
          [[item.id for item in shard.items]
           for shard in acceptance.weighted_shards(list(reversed(lane_items)), 8, 2)],
          "lane sharding must be deterministic")
    check(sorted(item.id for shard in acceptance.weighted_shards(lane_items, 4)
                 for item in shard.items) == sorted(item.id for item in lane_items),
          "zero evidence shards must retain the complete default selection")
    pinned_items = [
        acceptance.Item(id=f"pinned-core-{index}", kind="ctest", weight=index + 1)
        for index in range(4)
    ] + [
        acceptance.Item(id="backend.perf", kind="ctest", weight=1,
                        metadata={"labels": ["evidence", "evidence-lane-0"]}),
        acceptance.Item(id="frontend.memory_stress", kind="ctest", weight=999,
                        metadata={"labels": ["evidence", "evidence-lane-1"]}),
        acceptance.Item(id="frontend.memory_preflight", kind="ctest", weight=999,
                        metadata={"labels": ["evidence", "evidence-lane-2"]}),
        acceptance.Item(id="frontend.memory_baseline", kind="ctest", weight=999,
                        metadata={"labels": ["evidence", "evidence-lane-3"]}),
    ]
    pinned = acceptance.weighted_shards(pinned_items, 8, 4)
    check([{item.id for item in shard.items} for shard in pinned[4:]] == [
        {"backend.perf"}, {"frontend.memory_stress"},
        {"frontend.memory_preflight"}, {"frontend.memory_baseline"},
    ], "explicit evidence lanes must override timeout weights")
    check([[item.id for item in shard.items] for shard in pinned] ==
          [[item.id for item in shard.items]
           for shard in acceptance.weighted_shards(list(reversed(pinned_items)), 8, 4)],
          "explicit evidence lanes must be deterministic")
    fallback_items = pinned_items[:4] + [
        acceptance.Item(id="evidence-auto", kind="ctest", weight=7,
                        metadata={"labels": ["evidence"]}),
    ]
    fallback = acceptance.weighted_shards(fallback_items, 8, 4)
    check(sorted(item.id for shard in fallback for item in shard.items) ==
          sorted(item.id for item in fallback_items),
          "unlabelled evidence items must retain weighted fallback")
    invalid_lane_items = (
        [acceptance.Item(id="bad-range", kind="ctest",
                         metadata={"labels": ["evidence", "evidence-lane-4"]})],
        [acceptance.Item(id="bad-duplicate", kind="ctest", metadata={"labels": [
            "evidence", "evidence-lane-0", "evidence-lane-1"]})],
        [acceptance.Item(id="bad-name", kind="ctest",
                         metadata={"labels": ["evidence", "evidence-lane-x"]})],
        [acceptance.Item(id="bad-core", kind="ctest",
                         metadata={"labels": ["evidence-lane-0"]})],
    )
    for invalid_items in invalid_lane_items:
        try:
            acceptance.weighted_shards(invalid_items, 8, 4)
        except acceptance.AcceptanceError:
            check(True, "invalid evidence lane metadata rejected")
        else:
            check(False, "invalid evidence lane metadata accepted")
    for item in acceptance.select_ctest_items(build_dir, [], [], []):
        if "evidence" in item.metadata.get("labels", []):
            check(acceptance.evidence_lane(item) is not None,
                  f"evidence test has no explicit CI lane: {item.id}")
    for invalid_count in (-1, 5):
        try:
            acceptance.weighted_shards(lane_items, 4, invalid_count)
        except acceptance.AcceptanceError:
            check(True, "invalid evidence shard count must be rejected")
        else:
            check(False, "invalid evidence shard count must be rejected")
    try:
        acceptance.check_deadline(acceptance.time.monotonic() - 1.0)
    except acceptance.AcceptanceBudgetExceeded:
        check(True, "expired soft budget must stop before the next item")
    else:
        check(False, "expired soft budget must stop before the next item")
    budget_item = acceptance.Item(id="budget-long", kind="ctest", weight=100,
                                  estimated_duration_s=100.0)
    try:
        acceptance.check_item_budget(
            budget_item, acceptance.time.monotonic() + 1.0)
    except acceptance.AcceptanceBudgetExceeded:
        check(True, "long items must be deferred when the remaining budget is too small")
    else:
        check(False, "long items must be deferred when the remaining budget is too small")

    closeout_items = acceptance.select_closeout_items(build_dir)
    check(len(closeout_items) == 51, "closeout phase must contain 51 checks")
    check(sum(bool(item.metadata.get("satisfied_by_ctest"))
              for item in closeout_items) == 48,
          "closeout must map 48 duplicate checks to CTest evidence")
    gate_items = acceptance.select_gate_items(build_dir, None)
    adversarial_names = {
        test.get("name", "") for test in acceptance.ctest_metadata(build_dir)
        if test.get("name", "").startswith("adversarial.")}
    gate_names = {item.id for item in gate_items if item.kind == "ctest"}
    fixture_setups = acceptance.ctest_fixture_setups(build_dir)
    if any(test.get("name") == "frontend.memory_baseline"
           for test in acceptance.ctest_metadata(build_dir)):
        check("toolchain.frontend_memory_fixtures" in
              fixture_setups["frontend.memory_baseline"],
              "fixture setup closure must include transitive toolchain setup")
    nested = set().union(*(fixture_setups.get(name, frozenset())
                           for name in gate_names))
    check(gate_names == adversarial_names - nested,
          "gates phase must contain all effective adversarial CTests")
    check(sum(item.kind == "command" for item in gate_items) == 1,
          "gates phase must contain the HEAD diff check")

    with tempfile.TemporaryDirectory(prefix="acceptance-test-",
                                     dir=ROOT / ".tmp") as temporary:
        root = Path(temporary)
        model_path = root / "duration-model.json"
        model_path.write_text(json.dumps({"schema": 1, "durations": {
            "ir.unit": 0.2, "backend.perf": 431.9}}), encoding="utf-8")
        check(acceptance.load_duration_model(model_path) == {
            "ir.unit": 0.2, "backend.perf": 431.9},
            "explicit duration model must load deterministically")
        model_hash = acceptance.duration_model_hash({"ir.unit": 0.2})
        identity_with_model, _ = acceptance.build_identity(
            build_dir, "ctest", 1, int(test_jobs), {}, None, 0, model_hash)
        identity_without_model, _ = acceptance.build_identity(
            build_dir, "ctest", 1, int(test_jobs), {}, None)
        check(identity_with_model["duration_model_sha256"] == model_hash and
              identity_with_model != identity_without_model,
              "duration model must be part of acceptance evidence identity")
        model_path.write_text('{"schema":1,"durations":{"bad":-1}}',
                              encoding="utf-8")
        try:
            acceptance.load_duration_model(model_path)
        except acceptance.AcceptanceError:
            check(True, "invalid duration model must be rejected")
        else:
            check(False, "invalid duration model must be rejected")
        weighted_item = acceptance.Item(id="weighted", kind="ctest", weight=1)
        weighted_record = acceptance.item_record(
            weighted_item, acceptance.PASSED, weight=999)
        weighted_state = {"items": [weighted_record],
                          "summary": acceptance.state_summary([weighted_record])}
        check(len(acceptance.validate_state_items(
                  weighted_state, [weighted_item])) == 1,
              "scheduler weight changes must not invalidate test evidence")
        junit = root / "junit.xml"
        junit.write_text(
            '<testsuite tests="3" failures="1" skipped="1" disabled="0">'
            '<testcase name="pass" time="0.1"/>'
            '<testcase name="timeout" time="1.0"><failure message="Timeout"/>'
            '</testcase><testcase name="skip"><skipped/></testcase></testsuite>',
            encoding="utf-8")
        expected = [acceptance.Item(id=name, kind="ctest")
                    for name in ("pass", "timeout", "skip")]
        observed, _ = acceptance.parse_junit(junit, expected)
        check(observed["pass"]["status"] == acceptance.PASSED,
              "passing JUnit case must pass")
        check(observed["timeout"]["status"] == acceptance.TIMEOUT,
              "Timeout failure must be classified as timeout")
        check(observed["skip"]["status"] == acceptance.FAILED,
              "SKIP must fail closed")

        fixture_junit = root / "fixture-junit.xml"
        fixture_junit.write_text(
            '<testsuite tests="2"><testcase name="selected" time="0.1"/>'
            '<testcase name="fixture-setup" time="0.2"/></testsuite>',
            encoding="utf-8")
        fixture_observed, fixture_cases = acceptance.parse_junit(
            fixture_junit, [acceptance.Item(id="selected", kind="ctest")],
            {"fixture-setup"})
        check(fixture_observed["selected"]["status"] == acceptance.PASSED and
              abs(acceptance.fixture_duration(
                  fixture_cases, {"fixture-setup"}) - 0.2) < 1e-9,
              "declared CTest fixture setups must be accepted and measured")
        fixture_junit.write_text(
            '<testsuite tests="2"><testcase name="selected" time="0.1"/>'
            '<testcase name="fixture-setup"><failure message="setup failed"/>'
            '</testcase></testsuite>', encoding="utf-8")
        try:
            acceptance.parse_junit(
                fixture_junit, [acceptance.Item(id="selected", kind="ctest")],
                {"fixture-setup"})
        except acceptance.AcceptanceError:
            check(True, "failed CTest fixture setups must fail closed")
        else:
            check(False, "failed CTest fixture setups must fail closed")
        fixture_junit.write_text(
            '<testsuite tests="2"><testcase name="selected" time="0.1"/>'
            '<testcase name="unexpected" time="0.1"/></testsuite>',
            encoding="utf-8")
        try:
            acceptance.parse_junit(
                fixture_junit, [acceptance.Item(id="selected", kind="ctest")],
                {"fixture-setup"})
        except acceptance.AcceptanceError:
            check(True, "undeclared extra JUnit testcases must still be rejected")
        else:
            check(False, "undeclared extra JUnit testcases must still be rejected")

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
             "--top", "1",
             "--output", str(report_output)],
            cwd=ROOT, check=False, capture_output=True, text=True)
        check(reported.returncode == 0 and report_output.is_file(),
              "report CLI must write a checked timing report")
        reported_payload = json.loads(report_output.read_text(encoding="utf-8"))
        check(len(reported_payload["top_items"]) == 1 and
              reported_payload["top_items"][0]["id"] == "backend.perf",
              "report CLI must expose the slowest effective-duration items")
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
        timeout_log = root / "budget-timeout.log"
        try:
            acceptance.run_logged(
                [sys.executable, "-c", "import time; time.sleep(5)"],
                acceptance.acceptance_environment(build_dir), timeout_log, 0.05)
        except acceptance.AcceptanceBudgetExceeded:
            check(True, "soft budget must terminate the active child process")
        else:
            check(False, "soft budget must terminate the active child process")

        closeout_report = root / "closeout-gates"
        gate_model = acceptance.resolve_duration_model(
            ROOT / ".tmp/acceptance", "gates", "auto", None)
        gate_items = acceptance.select_gate_items(build_dir, None, gate_model)
        gate_shards = acceptance.weighted_shards(gate_items, 2)
        gate_identity, gate_hash = acceptance.build_identity(
            build_dir, "gates", 2, int(test_jobs),
            {"adversarial_only": True}, None, 0,
            acceptance.duration_model_hash(gate_model))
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
        invalid_static = subprocess.run(
            [sys.executable, str(ROOT / "tests" / "closeout.py"),
             "--build-dir", str(build_dir), "--phase", "static",
             "--static-shards", "0"],
            cwd=ROOT, check=False, capture_output=True, text=True)
        check(invalid_static.returncode == 2,
              "closeout rejects a zero static shard count")

        reuse_report = root / "closeout-ctest-reuse"
        reuse_log = reuse_report / "ctest-shared.log"
        reuse_log.parent.mkdir(parents=True)
        reuse_log.write_bytes(b"passed\n")
        reuse_identity = {
            "head": "a" * 40,
            "worktree": "b" * 64,
            "build_dir": str(build_dir),
            "toolchain_sha256": "c" * 64,
            "cmake_cache_sha256": "d" * 64,
            "build_artifacts_sha256": "e" * 64,
            "base": None,
        }
        ctest_identity = dict(reuse_identity, phase="ctest", shard_count=1,
                              test_jobs=1, selection={})
        ctest_hash = acceptance.sha256_bytes(
            acceptance.canonical_json(ctest_identity))
        source_item = acceptance.Item(id="conformance.fake", kind="ctest")
        source_record = acceptance.item_record(
            source_item, acceptance.PASSED, duration_s=1.25,
            evidence=acceptance.evidence_record(reuse_log, reuse_report))
        acceptance.write_state(
            acceptance.state_path(reuse_report, ctest_hash, "ctest", 0, 1),
            ctest_identity, ctest_hash, "ctest", 0, 1,
            acceptance.PASSED, [source_record])
        reuse_marker = root / "closeout-reuse-command-ran"
        reuse_item = acceptance.Item(
            id="closeout:fake", kind="command", weight=1,
            command=[sys.executable, "-c",
                     f"from pathlib import Path; Path({str(reuse_marker)!r}).write_text('bad')"],
            metadata={"satisfied_by_ctest": "conformance.fake"})
        reused = acceptance.reuse_closeout_records(
            [reuse_item], reuse_identity, reuse_report)
        check(reused.get(reuse_item.id, {}).get("status") == acceptance.PASSED and
              reused[reuse_item.id].get("reused_from", {}).get("id") ==
              "conformance.fake",
              "closeout must reuse matching CTest evidence")
        check(not reuse_marker.exists(),
              "closeout must not execute a command satisfied by CTest evidence")
        mismatched = acceptance.reuse_closeout_records(
            [reuse_item], dict(reuse_identity, worktree="f" * 64), reuse_report)
        check(not mismatched,
              "closeout must not reuse CTest evidence with a different identity")
        based = acceptance.reuse_closeout_records(
            [reuse_item], dict(reuse_identity, base="9" * 40), reuse_report)
        check(bool(based),
              "branch-diff base must not invalidate CTest evidence reuse")
        reuse_state_path = acceptance.state_path(
            reuse_report, ctest_hash, "ctest", 0, 1)
        reuse_state = json.loads(reuse_state_path.read_text(encoding="utf-8"))
        reuse_state["summary"]["passed"] = 0
        reuse_state_path.write_text(json.dumps(reuse_state), encoding="utf-8")
        check(not acceptance.reuse_closeout_records(
                  [reuse_item], reuse_identity, reuse_report),
              "closeout must reject CTest state with an inconsistent summary")
        acceptance.write_state(
            reuse_state_path, ctest_identity, ctest_hash, "ctest", 0, 1,
            acceptance.PASSED, [source_record])
        reuse_log.write_bytes(b"tampered\n")
        check(not acceptance.reuse_closeout_records(
                  [reuse_item], reuse_identity, reuse_report),
              "closeout must not reuse tampered CTest evidence")

        ci_report = root / "ci-merged-report"
        ci_identity = {
            "head": "a" * 40,
            "worktree": "b" * 64,
            "build_dir": str(build_dir),
            "toolchain_sha256": "c" * 64,
            "cmake_cache_sha256": "d" * 64,
            "build_artifacts_sha256": "e" * 64,
            "base": None,
        }
        ci_ctest_identity = dict(ci_identity, phase="ctest", shard_count=2,
                                 test_jobs=1, selection={})
        ci_hash = acceptance.sha256_bytes(
            acceptance.canonical_json(ci_ctest_identity))
        ci_items = [acceptance.Item(id=name, kind="ctest")
                    for name in ("ci-alpha", "ci-beta")]
        ci_shards = acceptance.weighted_shards(ci_items, 2)
        for shard in ci_shards:
            shard_report = root / f"ci-shard-{shard.index}"
            records = []
            for item in shard.items:
                log = shard_report / f"{item.id}.log"
                log.parent.mkdir(parents=True, exist_ok=True)
                log.write_bytes(b"passed\n")
                record = acceptance.item_record(item, acceptance.PASSED)
                record["evidence"] = acceptance.evidence_record(log, shard_report)
                records.append(record)
            acceptance.write_state(
                acceptance.state_path(shard_report, ci_hash, "ctest",
                                      shard.index, 2),
                ci_ctest_identity, ci_hash, "ctest", shard.index, 2,
                acceptance.PASSED, records)
            shutil.copytree(shard_report, ci_report, dirs_exist_ok=True)
        ci_output = io.StringIO()
        with redirect_stdout(ci_output):
            ci_status = acceptance.aggregate(
                ci_report, ci_ctest_identity, ci_hash, "ctest", ci_shards, 2)
        check(ci_status == 0,
              "matrix shard artifacts must aggregate after download and merge")
        ci_closeout_identity = dict(ci_identity, phase="closeout", shard_count=1,
                                    test_jobs=1, selection={})
        ci_closeout_item = acceptance.Item(
            id="closeout:ci-alpha", kind="command", weight=1,
            metadata={"satisfied_by_ctest": "ci-alpha"})
        ci_reused = acceptance.reuse_closeout_records(
            [ci_closeout_item], ci_closeout_identity, ci_report)
        check(ci_reused.get(ci_closeout_item.id, {}).get("status") ==
              acceptance.PASSED and acceptance.evidence_valid(
                  ci_reused[ci_closeout_item.id], ci_report),
              "closeout must reuse merged matrix CTest evidence")
        check(not acceptance.reuse_closeout_records(
                  [ci_closeout_item],
                  dict(ci_closeout_identity, build_artifacts_sha256="f" * 64),
                  ci_report),
              "closeout must reject matrix evidence from another build artifact")

        parallel_items = [
            acceptance.Item(id=f"closeout:parallel:{index}", kind="command",
                            command=[sys.executable, "-c", "pass"])
            for index in range(2)
        ]
        parallel_records = acceptance.execute_command_items(
            parallel_items, acceptance.acceptance_environment(build_dir),
            root / "closeout-parallel", "closeout-parallel", 2)
        check(len(parallel_records) == 2 and all(
                  record["status"] == acceptance.PASSED
                  for record in parallel_records.values()),
              "independent closeout commands must run in bounded parallel")

        checkpoint_report = root / "itemized-checkpoint"
        checkpoint_items = [
            acceptance.Item(id=name, kind="ctest")
            for name in ("checkpoint-alpha", "checkpoint-beta")
        ]
        checkpoint_shard = acceptance.Shard(index=0, items=checkpoint_items)
        checkpoint_identity, checkpoint_hash = acceptance.build_identity(
            build_dir, "ctest", 1, int(test_jobs), {}, None)
        original_batch = acceptance.execute_ctest_batch
        batch_calls = []
        evidence_stems = {}

        def interrupted_batch(items, build, environment, jobs, report, stem,
                              deadline=None):
            check(len(items) == 1, "itemized mode must execute one CTest item per batch")
            item = items[0]
            batch_calls.append(item.id)
            evidence_stems[item.id] = stem
            log = report / f"{stem}.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_bytes(b"passed\n")
            if item.id == "checkpoint-beta":
                raise acceptance.AcceptanceInterrupted("simulated external timeout")
            return {item.id: acceptance.item_record(
                item, acceptance.PASSED,
                evidence=acceptance.evidence_record(log, report))}

        acceptance.execute_ctest_batch = interrupted_batch
        try:
            try:
                acceptance.run_shard(
                    checkpoint_shard, phase="ctest", build_dir=build_dir,
                    identity=checkpoint_identity, identity_hash=checkpoint_hash,
                    shard_count=1, test_jobs=int(test_jobs),
                    report_dir=checkpoint_report, resume=False, itemized=True)
            except acceptance.AcceptanceInterrupted:
                pass
            else:
                check(False, "itemized interruption must propagate after checkpointing")
            checkpoint_state = acceptance.load_state(
                acceptance.state_path(checkpoint_report, checkpoint_hash,
                                      "ctest", 0, 1),
                checkpoint_hash)
            checkpoint_records = {record["id"]: record
                                  for record in checkpoint_state["items"]}
            check(checkpoint_records["checkpoint-alpha"]["status"] ==
                  acceptance.PASSED and
                  checkpoint_records["checkpoint-beta"]["status"] ==
                  acceptance.INCOMPLETE,
                  "external timeout must preserve completed item evidence")

            def completed_batch(items, build, environment, jobs, report, stem,
                                deadline=None):
                item = items[0]
                batch_calls.append(item.id)
                evidence_stems[item.id] = stem
                log = report / f"{stem}.log"
                log.parent.mkdir(parents=True, exist_ok=True)
                log.write_bytes(b"passed\n")
                return {item.id: acceptance.item_record(
                    item, acceptance.PASSED,
                    evidence=acceptance.evidence_record(log, report))}

            acceptance.execute_ctest_batch = completed_batch
            checkpoint_shard.items.reverse()
            with redirect_stdout(io.StringIO()):
                resumed_status = acceptance.run_shard(
                    checkpoint_shard, phase="ctest", build_dir=build_dir,
                    identity=checkpoint_identity, identity_hash=checkpoint_hash,
                    shard_count=1, test_jobs=int(test_jobs),
                    report_dir=checkpoint_report, resume=True, itemized=True)
            check(resumed_status == 0 and batch_calls ==
                  ["checkpoint-alpha", "checkpoint-beta", "checkpoint-beta"],
                  "resume must reuse passed items and rerun only the interrupted item")
            check(evidence_stems["checkpoint-beta"] == acceptance.item_evidence_stem(
                      "ctest-shard-0-of-1", "checkpoint-beta"),
                  "item evidence names must not depend on pending order or count")
        finally:
            acceptance.execute_ctest_batch = original_batch

        batch_resume_report = root / "batch-resume-evidence"
        batch_resume_items = [
            acceptance.Item(id=name, kind="ctest")
            for name in ("batch-alpha", "batch-beta")
        ]
        batch_resume_shard = acceptance.Shard(index=0, items=batch_resume_items)
        batch_calls = []

        def batch_with_failure(items, build, environment, jobs, report, stem,
                               deadline=None):
            batch_calls.append([item.id for item in items])
            log = report / f"{stem}.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_bytes(f"call-{len(batch_calls)}\n".encode("ascii"))
            evidence = acceptance.evidence_record(log, report)
            records = {}
            for item in items:
                record = acceptance.item_record(item)
                record.update({
                    "status": (acceptance.FAILED if item.id == "batch-beta" and
                               len(batch_calls) == 1 else acceptance.PASSED),
                    "evidence": evidence,
                })
                records[item.id] = record
            return records

        acceptance.execute_ctest_batch = batch_with_failure
        try:
            with redirect_stdout(io.StringIO()):
                first_batch_status = acceptance.run_shard(
                    batch_resume_shard, phase="ctest", build_dir=build_dir,
                    identity=checkpoint_identity, identity_hash=checkpoint_hash,
                    shard_count=1, test_jobs=int(test_jobs),
                    report_dir=batch_resume_report, resume=False, itemized=False)
            first_batch_state = acceptance.load_state(
                acceptance.state_path(batch_resume_report, checkpoint_hash,
                                      "ctest", 0, 1), checkpoint_hash)
            alpha_record = next(record for record in first_batch_state["items"]
                                if record["id"] == "batch-alpha")
            alpha_log = batch_resume_report / alpha_record["evidence"]["log"]
            alpha_hash = alpha_record["evidence"]["log_sha256"]
            with redirect_stdout(io.StringIO()):
                second_batch_status = acceptance.run_shard(
                    batch_resume_shard, phase="ctest", build_dir=build_dir,
                    identity=checkpoint_identity, identity_hash=checkpoint_hash,
                    shard_count=1, test_jobs=int(test_jobs),
                    report_dir=batch_resume_report, resume=True, itemized=False)
            check(first_batch_status == 1 and second_batch_status == 0 and
                  batch_calls == [["batch-alpha", "batch-beta"], ["batch-beta"]],
                  "batch resume must rerun only failed items")
            check(alpha_log.is_file() and
                  acceptance.sha256_file(alpha_log) == alpha_hash,
                  "resuming a batch subset must not overwrite shared passed evidence")
        finally:
            acceptance.execute_ctest_batch = original_batch

        acceptance_calls = []
        original_acceptance_main = acceptance.main
        acceptance.main = lambda arguments: acceptance_calls.append(arguments) or 0
        try:
            check(closeout.run_acceptance_static(
                      build_dir, root / "static-resume", 2, True) == 0,
                  "resumable static closeout must run")
            check(closeout.run_acceptance_static(
                      build_dir, root / "static-fresh", 2, False) == 0,
                  "fresh static closeout must run")
        finally:
            acceptance.main = original_acceptance_main
        check(len(acceptance_calls) == 2 and
              acceptance_calls[0][acceptance_calls[0].index("--phase") + 1] == "closeout" and
              "--resume" in acceptance_calls[0] and
              "--resume" not in acceptance_calls[1],
              "static closeout must expose identity-bound resume control")

        wiring_calls = []
        original_gates = closeout.run_acceptance_gates
        original_static = closeout.run_acceptance_static
        closeout.run_acceptance_gates = lambda *args, **kwargs: wiring_calls.append(("gates", args, kwargs)) or 0
        closeout.run_acceptance_static = lambda *args, **kwargs: wiring_calls.append(("static", args, kwargs)) or 0
        try:
            with redirect_stdout(io.StringIO()):
                status = closeout.main([
                    "--build-dir", str(build_dir), "--phase", "all",
                    "--acceptance-report-dir", str(root / "closeout-wiring")])
        finally:
            closeout.run_acceptance_gates = original_gates
            closeout.run_acceptance_static = original_static
        check(status == 0 and [item[0] for item in wiring_calls] == ["gates", "static"],
              "closeout all-phase must run resumable gates and static checks")

        resume_items = [
            acceptance.Item(id="closeout:resume:0", kind="command", weight=1,
                            command=[sys.executable, "-c", "pass"]),
            acceptance.Item(id="closeout:resume:1", kind="command", weight=1,
                            command=[sys.executable, "-c", "pass"]),
        ]
        original_select_closeout = acceptance.select_closeout_items
        acceptance.select_closeout_items = lambda build_dir, duration_model=None: resume_items
        resume_report = root / "static-resume-evidence"
        resume_args = ["--build-dir", str(build_dir), "--phase", "closeout",
                       "--shard-count", "1", "--all-shards", "--resume",
                       "--report-dir", str(resume_report)]
        try:
            first_resume = io.StringIO()
            with redirect_stdout(first_resume):
                first_status = acceptance.main(resume_args)
            second_resume = io.StringIO()
            with redirect_stdout(second_resume):
                second_status = acceptance.main(resume_args)
        finally:
            acceptance.select_closeout_items = original_select_closeout
        check(first_status == 0 and second_status == 0 and
              "reuse closeout shard" in second_resume.getvalue(),
              "static closeout evidence must be reusable after interruption")

        partial_report = root / "static-partial-resume"
        first_marker = root / "partial-first.txt"
        second_marker = root / "partial-second.txt"
        partial_items = [
            acceptance.Item(
                id="closeout:partial:0", kind="command", weight=1,
                command=[sys.executable, "-c",
                         f"from pathlib import Path; Path({str(first_marker)!r}).write_text('ok')"]),
            acceptance.Item(
                id="closeout:partial:1", kind="command", weight=1,
                command=[sys.executable, "-c", "raise SystemExit(1)"]),
        ]
        acceptance.select_closeout_items = lambda build_dir, duration_model=None: partial_items
        partial_args = ["--build-dir", str(build_dir), "--phase", "closeout",
                        "--shard-count", "1", "--all-shards", "--resume",
                        "--report-dir", str(partial_report)]
        try:
            with redirect_stdout(io.StringIO()):
                partial_first = acceptance.main(partial_args)
            partial_items[1].command = [
                sys.executable, "-c",
                f"from pathlib import Path; Path({str(second_marker)!r}).write_text('ok')"]
            partial_second_output = io.StringIO()
            with redirect_stdout(partial_second_output):
                partial_second = acceptance.main(partial_args)
        finally:
            acceptance.select_closeout_items = original_select_closeout
        check(partial_first == 1 and partial_second == 0 and
              first_marker.is_file() and second_marker.is_file() and
              "closeout:partial:0" not in partial_second_output.getvalue() and
              "closeout:partial:1" in partial_second_output.getvalue(),
              "partial static resume must reuse passed evidence and rerun failures")

    script = ROOT / "tests" / "acceptance.py"
    report_dir = ROOT / ".tmp" / "acceptance-selftest"
    common = [sys.executable, str(script), "--build-dir", str(build_dir),
              "--include", r"^(ir\.unit|aot\.unit)$", "--shard-count", "2",
              "--test-jobs", test_jobs, "--report-dir", str(report_dir)]
    result = subprocess.run([*common, "--phase", "ctest", "--all-shards"],
                            cwd=ROOT, check=False, capture_output=True,
                            text=True)
    check(result.returncode == 0, "acceptance all-shards run failed")
    check(sum(line.startswith("[acceptance] ctest ") and "item(s)" in line
               for line in result.stdout.splitlines()) == 2,
           "fresh all-shard runs must checkpoint each CTest item by default")
    single_report = ROOT / ".tmp" / "acceptance-selftest-single"
    single = subprocess.run(
        [sys.executable, str(script), "--build-dir", str(build_dir),
         "--phase", "ctest", "--include", r"^(ir\.unit|aot\.unit)$",
         "--shard-count", "2", "--test-jobs", test_jobs,
         "--report-dir", str(single_report), "--mode", "single",
         "--all-shards"], cwd=ROOT, check=False, capture_output=True,
        text=True)
    check(single.returncode == 0 and
          sum(line.startswith("[acceptance] ctest ") and "item(s)" in line
              for line in single.stdout.splitlines()) == 1,
          "explicit single mode must retain one batched CTest invocation")
    sharded_report = ROOT / ".tmp" / "acceptance-selftest-sharded"
    sharded = subprocess.run(
        [sys.executable, str(script), "--build-dir", str(build_dir),
         "--phase", "ctest", "--include", r"^(ir\.unit|aot\.unit)$",
         "--shard-count", "2", "--test-jobs", test_jobs,
         "--report-dir", str(sharded_report), "--mode", "sharded",
         "--all-shards"], cwd=ROOT, check=False, capture_output=True,
        text=True)
    check(sharded.returncode == 0 and
          sum(line.startswith("[acceptance] ctest ") and "item(s)" in line
              for line in sharded.stdout.splitlines()) == 2,
          "explicit sharded mode must retain separate CTest invocations")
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
    invalid_single = subprocess.run(
        [sys.executable, str(script), "--phase", "ctest", "--mode", "single"],
        cwd=ROOT, check=False, capture_output=True)
    check(invalid_single.returncode == 2,
          "single mode without --all-shards must be a usage error")
    invalid_budget = subprocess.run(
        [sys.executable, str(script), "--phase", "ctest", "--max-seconds", "0"],
        cwd=ROOT, check=False, capture_output=True)
    check(invalid_budget.returncode == 2,
          "non-positive soft time budget must be a usage error")
    check(acceptance_bundle.selftest() == 0,
          "acceptance bundle create/verify selftest failed")
    check(test_impact.selftest() == 0, "test impact selftest failed")
    print("acceptance runner: positive checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
