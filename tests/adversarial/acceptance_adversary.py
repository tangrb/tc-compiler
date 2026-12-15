#!/usr/bin/env python3
"""Fail-closed adversaries for acceptance state and evidence handling."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests" / "tools"))
import acceptance  # noqa: E402
import acceptance_bundle  # noqa: E402
import test_impact  # noqa: E402

CHECKS = 0


def check(condition: bool, message: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        raise AssertionError(message)


def expect_error(function, message: str) -> None:
    try:
        function()
    except acceptance.AcceptanceError:
        check(True, message)
    else:
        check(False, message)


def aggregate_status(report: Path, identity: dict, identity_hash: str,
                     shards: list[acceptance.Shard], count: int) -> tuple[int, str]:
    output = io.StringIO()
    with redirect_stdout(output):
        status = acceptance.aggregate(report, identity, identity_hash, "ctest",
                                      shards, count)
    return status, output.getvalue()


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="acceptance-adversary-",
                                     dir=ROOT / ".tmp") as temporary:
        root = Path(temporary)
        report = root / "report"
        identity = {"schema": acceptance.SCHEMA, "case": "adversary"}
        identity_hash = acceptance.sha256_bytes(
            acceptance.canonical_json(identity))
        items = [acceptance.Item(id=name, kind="ctest")
                 for name in ("alpha", "beta")]
        shards = acceptance.weighted_shards(items, 2)

        status, output = aggregate_status(report, identity, identity_hash,
                                          shards, 2)
        check(status == 1 and "missing shard" in output,
              "missing shards must fail aggregation")

        records = []
        for item in items:
            log = report / f"{item.id}.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_bytes(b"ok\n")
            record = acceptance.item_record(item, acceptance.PASSED)
            record["evidence"] = acceptance.evidence_record(log, report)
            records.append(record)
        record_by_id = {record["id"]: record for record in records}
        for shard in shards:
            acceptance.write_state(
                acceptance.state_path(report, identity_hash, "ctest",
                                      shard.index, 2),
                identity, identity_hash, "ctest", shard.index, 2,
                acceptance.PASSED,
                [record_by_id[item.id] for item in shard.items])
        status, output = aggregate_status(report, identity, identity_hash,
                                          shards, 2)
        check(status == 0, "valid shard set must aggregate successfully")

        (report / "alpha.log").write_bytes(b"tampered\n")
        status, output = aggregate_status(report, identity, identity_hash,
                                          shards, 2)
        check(status == 1 and "invalid evidence" in output,
              "evidence tampering must fail aggregation")
        (report / "alpha.log").write_bytes(b"ok\n")

        duplicate = acceptance.item_record(items[0], acceptance.PASSED)
        duplicate["evidence"] = records[0]["evidence"]
        acceptance.write_state(
            acceptance.state_path(report, identity_hash, "ctest", 1, 2),
            identity, identity_hash, "ctest", 1, 2,
            acceptance.PASSED, [duplicate])
        status, output = aggregate_status(report, identity, identity_hash,
                                          shards, 2)
        check(status == 1 and ("duplicate item alpha" in output or
                               "invalid shard" in output),
              "duplicate items must fail aggregation")
        acceptance.write_state(
            acceptance.state_path(report, identity_hash, "ctest", 1, 2),
            identity, identity_hash, "ctest", 1, 2,
            acceptance.PASSED, [records[1]])

        junit = root / "outcomes.xml"
        junit.write_text(
            '<testsuite tests="3" failures="1" skipped="1" disabled="1">'
            '<testcase name="timeout"><failure message="Timeout"/></testcase>'
            '<testcase name="skip"><skipped/></testcase>'
            '<testcase name="disabled"><disabled/></testcase></testsuite>',
            encoding="utf-8")
        expected = [acceptance.Item(id=name, kind="ctest")
                    for name in ("timeout", "skip", "disabled")]
        observed = acceptance.parse_junit(junit, expected)
        check(observed["timeout"]["status"] == acceptance.TIMEOUT,
              "timeout classification must remain distinct")
        check(observed["skip"]["status"] == acceptance.FAILED and
              observed["disabled"]["status"] == acceptance.FAILED,
              "SKIP and disabled must fail closed")

        traversal = acceptance.item_record(items[0], acceptance.PASSED)
        traversal["evidence"] = {"log": "../outside.log",
                                 "log_sha256": "0" * 64}
        check(not acceptance.evidence_valid(traversal, report),
              "evidence path traversal must be rejected")

        failed = acceptance.item_record(items[0], acceptance.FAILED)
        incomplete = acceptance.item_record(items[1], acceptance.INCOMPLETE)
        previous = {"status": acceptance.INCOMPLETE,
                    "items": [failed, incomplete]}
        check(acceptance.reusable_records(previous, items, report) == {},
              "failed and incomplete records must not be reused")
        malformed = {"items": [{"id": "alpha", "kind": "command",
                                "status": acceptance.PASSED, "weight": 999,
                                "timeout_s": None}],
                     "summary": {"passed": 1, "failed": 0, "timeout": 0,
                                 "incomplete": 0, "not_run": 0}}
        try:
            acceptance.validate_state_items(malformed, items[:1])
        except acceptance.AcceptanceError:
            check(True, "state metadata mismatch must be rejected")
        else:
            check(False, "state metadata mismatch must be rejected")

        command_a = [sys.executable, str(ROOT / "tests/tools/example.py"),
                     "--check", "--jobs", "4"]
        command_b = [sys.executable, str(ROOT / "tests/tools/example.py"),
                     "--check"]
        command_c = [sys.executable, str(ROOT / "tests/tools/example.py"),
                     "--check", "--profile=riscv32-baremetal"]
        check(acceptance.python_command_key(command_a) ==
              acceptance.python_command_key(command_b),
              "CTest jobs must not change closeout command equivalence")
        check(acceptance.python_command_key(command_a) !=
              acceptance.python_command_key(command_c),
              "profile arguments must prevent closeout evidence reuse")
        invalid_model = root / "invalid-duration.json"
        invalid_model.write_text(
            '{"schema":1,"durations":{"bad":-1}}', encoding="utf-8")
        expect_error(lambda: acceptance.load_duration_model(invalid_model),
                     "invalid explicit duration model must be rejected")
        corrupt_history = root / "corrupt-history" / "identity" / "ctest"
        corrupt_history.mkdir(parents=True)
        (corrupt_history / "shard-0-of-1.json").write_text(
            '{"schema":1,"schema":1}', encoding="utf-8")
        check(acceptance.history_duration_model(
                  root / "corrupt-history", "ctest") == {},
              "corrupt optional history must not affect timeout fallback")

        reuse_report = root / "closeout-reuse-report"
        reuse_log = reuse_report / "shared.log"
        reuse_log.parent.mkdir(parents=True)
        reuse_log.write_bytes(b"ok\n")
        reuse_identity = {
            "head": "1" * 40,
            "worktree": "2" * 64,
            "build_dir": str(root / "build"),
            "toolchain_sha256": "3" * 64,
            "cmake_cache_sha256": "4" * 64,
            "build_artifacts_sha256": "5" * 64,
            "base": None,
        }
        source_identity = dict(reuse_identity, phase="ctest", shard_count=1,
                               test_jobs=1, selection={})
        source_hash = acceptance.sha256_bytes(
            acceptance.canonical_json(source_identity))
        source_item = acceptance.Item(id="conformance.source", kind="ctest")
        source_record = acceptance.item_record(
            source_item, acceptance.PASSED,
            evidence=acceptance.evidence_record(reuse_log, reuse_report))
        acceptance.write_state(
            acceptance.state_path(reuse_report, source_hash, "ctest", 0, 1),
            source_identity, source_hash, "ctest", 0, 1,
            acceptance.PASSED, [source_record])
        closeout_item = acceptance.Item(
            id="closeout:source", kind="command",
            command=[sys.executable, "-c", "raise SystemExit(99)"],
            metadata={"satisfied_by_ctest": "conformance.source"})
        check(bool(acceptance.reuse_closeout_records(
                      [closeout_item], reuse_identity, reuse_report)),
              "matching CTest evidence must satisfy closeout")
        check(not acceptance.reuse_closeout_records(
                  [closeout_item], dict(reuse_identity, head="0" * 40),
                  reuse_report),
              "closeout evidence from another commit must be rejected")
        check(bool(acceptance.reuse_closeout_records(
                      [closeout_item], dict(reuse_identity, base="8" * 40),
                      reuse_report)),
              "branch-diff base must not affect CTest evidence identity")
        source_state_path = acceptance.state_path(
            reuse_report, source_hash, "ctest", 0, 1)
        source_state = acceptance.load_state_any(source_state_path)
        source_state["summary"]["passed"] = 0
        acceptance.atomic_write_json(source_state_path, source_state)
        check(not acceptance.reuse_closeout_records(
                  [closeout_item], reuse_identity, reuse_report),
              "inconsistent CTest state summary must prevent reuse")
        acceptance.write_state(
            source_state_path, source_identity, source_hash, "ctest", 0, 1,
            acceptance.PASSED, [source_record])
        reuse_log.write_bytes(b"tampered\n")
        check(not acceptance.reuse_closeout_records(
                  [closeout_item], reuse_identity, reuse_report),
              "tampered CTest evidence must not satisfy closeout")

        state_path = acceptance.state_path(report, identity_hash, "ctest", 0, 2)
        state_path.write_text('{"schema":1,"schema":1}', encoding="utf-8")
        expect_error(lambda: acceptance.load_state(state_path, identity_hash),
                     "duplicate JSON keys must be rejected")
        state_path.write_text('{"schema":1,"identity_sha256":"wrong"}',
                              encoding="utf-8")
        expect_error(lambda: acceptance.load_state(state_path, identity_hash),
                     "state identity mismatch must be rejected")

    check(acceptance_bundle.selftest() == 0,
          "acceptance bundle adversary selftest failed")
    check(test_impact.selftest() == 0, "test impact adversary selftest failed")
    print(f"acceptance adversary: {CHECKS} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
