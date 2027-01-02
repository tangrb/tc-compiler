#!/usr/bin/env python3
"""Report acceptance timing and timeout calibration without changing gates."""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
import acceptance  # noqa: E402

SEMANTIC_DEADLINE = re.compile(
    r"^(?:harness\.|project\.test_runner$|adversarial\.harness_timeout$|"
    r"toolchain\.reduce$)")


class ReportError(RuntimeError):
    pass


def percentile(values: list[float], percent: float) -> float:
    if not values:
        return 0.0
    if not 0 <= percent <= 100:
        raise ValueError("percent must be in [0, 100]")
    ordered = sorted(values)
    rank = max(1, math.ceil(percent / 100 * len(ordered)))
    return ordered[rank - 1]


def deadline_class(item_id: str) -> str:
    return "semantic" if SEMANTIC_DEADLINE.search(item_id) else "infrastructure"


def read_state(path: Path) -> dict:
    try:
        state = acceptance.load_state_any(path)
    except acceptance.AcceptanceError as exc:
        raise ReportError(f"cannot read state {path}: {exc}") from exc
    if state is None:
        raise ReportError(f"missing state: {path}")
    if not isinstance(state, dict):
        raise ReportError(f"state root must be an object: {path}")
    return state


def load_run(report_dir: Path, phase: str, shard_count: int,
             identity_hash: str | None) -> tuple[dict, list[dict], list[str]]:
    if shard_count < 1:
        raise ReportError("shard count must be positive")
    if identity_hash is None:
        paths = sorted(report_dir.glob(f"*/{phase}/shard-*-of-{shard_count}.json"))
    else:
        paths = sorted((report_dir / identity_hash / phase).glob(
            f"shard-*-of-{shard_count}.json"))
    if not paths:
        raise ReportError("no acceptance state files found")

    grouped: dict[str, list[tuple[Path, dict]]] = {}
    for path in paths:
        state = read_state(path)
        if state.get("schema") != acceptance.SCHEMA:
            raise ReportError(f"unsupported state schema: {path}")
        if state.get("phase") != phase or state.get("shard_count") != shard_count:
            raise ReportError(f"state phase/shard mismatch: {path}")
        current_hash = state.get("identity_sha256")
        if not isinstance(current_hash, str) or not re.fullmatch(r"[0-9a-f]{64}",
                                                                 current_hash):
            raise ReportError(f"invalid identity hash: {path}")
        grouped.setdefault(current_hash, []).append((path, state))

    if identity_hash is None and len(grouped) != 1:
        raise ReportError(f"multiple acceptance identities found: {sorted(grouped)}")
    if identity_hash is not None and identity_hash not in grouped:
        raise ReportError(f"identity not found: {identity_hash}")
    selected_hash = identity_hash or next(iter(grouped))
    states = grouped[selected_hash]
    failures: list[str] = []
    indices = [state.get("shard_index") for _, state in states]
    if any(isinstance(index, bool) or not isinstance(index, int)
           for index in indices) or sorted(indices) != list(range(shard_count)):
        failures.append("shard indices are missing, duplicated or invalid")
    identity = states[0][1].get("identity")
    if not isinstance(identity, dict):
        raise ReportError("state identity is missing")
    computed_hash = acceptance.sha256_bytes(
        acceptance.canonical_json(identity))
    if computed_hash != selected_hash:
        raise ReportError("state identity hash does not match its identity")

    records: dict[str, dict] = {}
    for path, state in states:
        if state.get("identity") != identity:
            failures.append(f"identity mismatch between shards: {path}")
        state_items = state.get("items")
        if not isinstance(state_items, list):
            failures.append(f"state items are not a list: {path}")
            continue
        try:
            expected_summary = acceptance.state_summary(state_items)
        except acceptance.AcceptanceError as exc:
            failures.append(f"invalid state summary: {path}: {exc}")
            continue
        if state.get("summary") != expected_summary:
            failures.append(f"state summary mismatch: {path}")
        for record in state_items:
            try:
                acceptance.validate_record_shape(record)
            except acceptance.AcceptanceError as exc:
                failures.append(f"invalid state item: {path}: {exc}")
                continue
            item_id = record.get("id")
            if not isinstance(item_id, str) or not item_id:
                failures.append(f"invalid item id: {path}")
                continue
            if item_id in records:
                failures.append(f"duplicate item: {item_id}")
                continue
            if record.get("status") not in acceptance.STATUSES:
                failures.append(f"invalid status for {item_id}")
            if record.get("status") == acceptance.PASSED and \
                    not acceptance.evidence_valid(record, report_dir):
                failures.append(f"invalid evidence for {item_id}")
            records[item_id] = record
    return identity, [records[key] for key in sorted(records)], failures


def duration_stats(records: list[dict]) -> dict:
    durations = []
    for record in records:
        effective = record.get("effective_duration_s", record.get("duration_s"))
        if not isinstance(effective, bool) and isinstance(effective, (int, float)):
            durations.append(float(effective))
    if not durations:
        return {"count": 0, "p50": 0.0, "p95": 0.0, "p99": 0.0,
                "max": 0.0, "total": 0.0}
    return {"count": len(durations),
            "p50": round(percentile(durations, 50), 6),
            "p95": round(percentile(durations, 95), 6),
            "p99": round(percentile(durations, 99), 6),
            "max": round(max(durations), 6),
            "total": round(sum(durations), 6)}


def calibration_suggestions(records: list[dict]) -> list[dict]:
    suggestions = []
    for record in records:
        if deadline_class(record["id"]) != "infrastructure":
            continue
        timeout = record.get("timeout_s")
        duration = record.get("duration_s")
        if not isinstance(timeout, (int, float)) or timeout <= 0 or \
                not isinstance(duration, (int, float)):
            continue
        if duration < timeout * 0.7:
            continue
        suggested = max(int(math.ceil(timeout)),
                        int(math.ceil(duration * 1.5 / 30.0) * 30))
        suggestions.append({"id": record["id"], "current_timeout_s": timeout,
                            "observed_duration_s": duration,
                            "suggested_timeout_s": suggested,
                            "reason": "infrastructure observation only; not a gate threshold"})
    return suggestions


def build_report(identity: dict, records: list[dict], failures: list[str],
                 phase: str, shard_count: int, identity_hash: str) -> dict:
    items = []
    for record in records:
        items.append({"id": record["id"], "kind": record.get("kind"),
                      "status": record.get("status"),
                      "duration_s": record.get("duration_s"),
                       "fixture_duration_s": record.get("fixture_duration_s"),
                       "effective_duration_s": (
                           (record.get("duration_s") or 0.0) +
                           (record.get("fixture_duration_s") or 0.0)),
                      "timeout_s": record.get("timeout_s"),
                      "weight": record.get("weight"),
                      "reused": bool(record.get("reused_from")),
                      "deadline_class": deadline_class(record["id"]),
                      "reason": record.get("reason")})
    by_class = {}
    for name in ("semantic", "infrastructure"):
        selected = [record for record in records
                    if deadline_class(record["id"]) == name]
        by_class[name] = duration_stats(selected)
    by_kind = {}
    for kind in sorted({str(record.get("kind")) for record in records}):
        by_kind[kind] = duration_stats([record for record in records
                                        if str(record.get("kind")) == kind])
    return {"schema": 1, "identity_sha256": identity_hash,
            "identity": identity, "phase": phase, "shard_count": shard_count,
            "summary": acceptance.state_summary(records),
            "duration": duration_stats(records), "by_deadline_class": by_class,
            "by_kind": by_kind, "items": items,
            "calibration_suggestions": calibration_suggestions(records),
            "failures": failures,
            "status": acceptance.FAILED if failures or any(
                record.get("status") != acceptance.PASSED
                for record in records) else acceptance.PASSED}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-dir", default=".tmp/acceptance")
    parser.add_argument("--phase", choices=acceptance.PHASES, required=True)
    parser.add_argument("--shard-count", type=int, required=True)
    parser.add_argument("--identity-hash")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check", action="store_true",
                        help="fail when any item is not passed or evidence is invalid")
    parser.add_argument("--top", type=int, default=10,
                        help="number of slowest effective-duration items to include")
    args = parser.parse_args(argv)
    if args.top < 0:
        print("acceptance report: --top must be non-negative", file=sys.stderr)
        return 2
    if args.identity_hash is not None and \
            re.fullmatch(r"[0-9a-f]{64}", args.identity_hash) is None:
        print("acceptance report: invalid identity hash", file=sys.stderr)
        return 2
    report_dir = (ROOT / args.report_dir).resolve()
    try:
        identity, records, failures = load_run(report_dir, args.phase,
                                               args.shard_count,
                                               args.identity_hash)
    except ReportError as exc:
        print(f"acceptance report: {exc}", file=sys.stderr)
        return 70
    identity_hash = acceptance.sha256_bytes(
        acceptance.canonical_json(identity))
    if args.identity_hash is not None and identity_hash != args.identity_hash:
        print("acceptance report: identity hash does not match state identity",
              file=sys.stderr)
        return 70
    report = build_report(identity, records, failures, args.phase,
                          args.shard_count, identity_hash)
    report["top_items"] = sorted(
        report["items"], key=lambda item: item["effective_duration_s"],
        reverse=True)[:args.top]
    if args.output is not None:
        output = (ROOT / args.output).resolve()
        acceptance.atomic_write_json(output, report)
    print(acceptance.canonical_json(report).decode("utf-8"))
    if args.check and (failures or any(record.get("status") != acceptance.PASSED
                                       for record in records)):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
