#!/usr/bin/env python3
"""Fail-closed checks for harness deadlines, cleanup and process identity."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from harness import case_schema, runner  # noqa: E402


class EmptyPoll:
    def __init__(self):
        self.timeouts = []

    def register(self, descriptor, events):
        pass

    def poll(self, timeout):
        self.timeouts.append(timeout)
        return []


def expect_failure(label, function):
    try:
        function()
    except (TimeoutError, ValueError):
        return
    raise AssertionError(f"{label}: malformed input or mutant was accepted")


def main() -> int:
    checks = 0
    property_base = {
        "id": "TC-FZ-ADVERSARIAL-SHARD",
        "profiles": ["w64"],
        "spec": "adversarial shard schema",
        "property": {"name": "lex_random", "trials": 25, "seed": 1,
                     "shard_index": 0, "shard_count": 8},
        "expect": {"counterexamples": "empty"},
    }
    checks += 1
    case_schema.validate_case(property_base)
    for remove, patch in (
        ("shard_count", {"shard_index": 1}),
        ("shard_index", {"shard_count": 8}),
        (None, {"shard_index": -1, "shard_count": 8}),
        (None, {"shard_index": 8, "shard_count": 8}),
        (None, {"shard_index": 0, "shard_count": 0}),
        (None, {"shard_index": False, "shard_count": 8}),
        (None, {"shard_index": 0, "shard_count": True}),
    ):
        data = dict(property_base)
        data["property"] = dict(property_base["property"])
        if remove is not None:
            data["property"].pop(remove)
        data["property"].update(patch)
        checks += 1
        expect_failure(f"invalid property shard {patch}",
                       lambda data=data: case_schema.validate_case(data))

    poller = EmptyPoll()
    checks += 1
    expect_failure(
        "large timeout must clamp poll milliseconds",
        lambda: runner._read_exact(-1, 1, 1e12, clock=lambda: 0.0,
                                   poller_factory=lambda: poller),
    )
    checks += 1
    assert poller.timeouts == [runner.MAX_POLL_MS]

    poller = EmptyPoll()
    checks += 1
    expect_failure(
        "finite timeout must convert to milliseconds",
        lambda: runner._read_exact(-1, 1, 0.25, clock=lambda: 0.0,
                                   poller_factory=lambda: poller),
    )
    checks += 1
    assert poller.timeouts == [250]

    poller = EmptyPoll()
    checks += 1
    expect_failure(
        "expired deadline must not poll",
        lambda: runner._read_exact(-1, 1, 0.0, clock=lambda: 0.0,
                                   poller_factory=lambda: poller),
    )
    checks += 1
    assert poller.timeouts == []

    passed = {"decision": {"status": "pass", "details": {}}}
    checks += 1
    cleaned = runner._with_cleanup_result(passed, "deadline")
    assert cleaned["decision"]["status"] == "fail"
    assert cleaned["decision"]["details"]["cleanup_error"] == "deadline"
    failed = {"decision": {"status": "fail", "details": {"reason": "timeout"}}}
    checks += 1
    cleaned = runner._with_cleanup_result(failed, "deadline")
    assert cleaned["decision"]["details"]["reason"] == "timeout"
    assert cleaned["decision"]["details"]["cleanup_error"] == "deadline"

    original_table = runner._process_table
    original_kill = runner.os.kill
    signalled = []
    runner._process_table = lambda: {
        42: runner._ProcessInfo(1, 42, "new-identity", "R")
    }
    runner.os.kill = lambda pid, sig: signalled.append((pid, sig))
    try:
        class StaleIdentity:
            def identities(self):
                return {42: "old-identity"}

        checks += 1
        runner._signal_descendants(StaleIdentity(), 15)
        assert signalled == []
    finally:
        runner._process_table = original_table
        runner.os.kill = original_kill

    original_table = runner._process_table
    runner._process_table = lambda: {}
    try:
        class EmptyTracker:
            def identities(self):
                return {}

        checks += 1
        assert runner._has_live_descendants(EmptyTracker()) is True
    finally:
        runner._process_table = original_table

    original_table = runner._process_table
    original_sleep = runner.time.sleep
    runner._process_table = lambda: {
        42: runner._ProcessInfo(1, 42, "same-identity", "R")
    }
    runner.time.sleep = lambda seconds: (_ for _ in ()).throw(
        AssertionError("expired cleanup deadline slept")
    )
    try:
        checks += 1
        assert runner._wait_for_stop({42}, deadline=time.monotonic() - 1.0) is False
    finally:
        runner._process_table = original_table
        runner.time.sleep = original_sleep

    if sys.platform == "darwin":
        checks += 1
        first = runner._macos_proc_binding()
        assert first is not None and first is runner._macos_proc_binding()
        original_binding = runner._MACOS_PROC_BINDING
        original_loader = runner._load_macos_proc_binding
        calls = []

        def load_once():
            calls.append(1)
            return first

        runner._MACOS_PROC_BINDING = None
        runner._load_macos_proc_binding = load_once
        try:
            with ThreadPoolExecutor(max_workers=8) as pool:
                bindings = list(pool.map(lambda _: runner._macos_proc_binding(),
                                         range(32)))
            checks += 1
            assert len(calls) == 1 and all(item is first for item in bindings)
        finally:
            runner._MACOS_PROC_BINDING = original_binding
            runner._load_macos_proc_binding = original_loader

    print(f"adversarial harness-timeout: {checks} checks passed")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, ValueError) as error:
        print(f"adversarial harness-timeout: {error}", file=sys.stderr)
        raise SystemExit(1)
