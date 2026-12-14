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
import acceptance  # noqa: E402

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
        malformed = {"items": [{"id": "alpha", "kind": "ctest",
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

        state_path = acceptance.state_path(report, identity_hash, "ctest", 0, 2)
        state_path.write_text('{"schema":1,"schema":1}', encoding="utf-8")
        expect_error(lambda: acceptance.load_state(state_path, identity_hash),
                     "duplicate JSON keys must be rejected")
        state_path.write_text('{"schema":1,"identity_sha256":"wrong"}',
                              encoding="utf-8")
        expect_error(lambda: acceptance.load_state(state_path, identity_hash),
                     "state identity mismatch must be rejected")

    print(f"acceptance adversary: {CHECKS} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
