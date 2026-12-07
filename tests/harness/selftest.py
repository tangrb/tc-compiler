"""Self-test for the TC 0.0.46 test harness.

Runs only in-process fakes and temporary files.  No compiler, no network and
no writes outside the system temporary directory are used.  The script exits
0 only when every named scenario behaves as specified.
"""

import contextlib
import copy
import importlib.util
import io
import json
import os
import resource
import select
import signal
import struct
import sys
import tempfile
import threading
import time

try:
    from . import case_schema, deciders, diag_codes, runner, yaml_subset
except ImportError:  # script execution: python3 tests/harness/selftest.py
    import case_schema
    import deciders
    import diag_codes
    import runner
    import yaml_subset

SCENARIOS = []


def scenario(function):
    SCENARIOS.append((function.__name__, function))
    return function


def _expect_status(case, adapter, expected, timeout=10.0):
    report = runner.execute_case(case, adapter, default_timeout=timeout)
    if report["status"] != expected:
        raise AssertionError(
            f"expected status {expected!r}, got {report['status']!r}: "
            f"{json.dumps(report['details'], ensure_ascii=False)}"
        )
    return report


class _ReadyOncePoll:
    def __init__(self):
        self.calls = 0
        self.descriptor = None

    def register(self, descriptor, events):
        self.descriptor = descriptor

    def poll(self, timeout):
        self.calls += 1
        return [(self.descriptor, select.POLLIN)] if self.calls == 1 else []


class _EmptyPoll:
    def __init__(self):
        self.timeouts = []

    def register(self, descriptor, events):
        pass

    def poll(self, timeout):
        self.timeouts.append(timeout)
        return []


def _read_pipe_byte(descriptor, timeout=5.0):
    ready, _, _ = select.select([descriptor], [], [], timeout)
    if not ready:
        raise AssertionError("timed out waiting for process readiness")
    return os.read(descriptor, 1)


def _wait_for_paths(paths, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not all(os.path.exists(path) for path in paths):
        if time.monotonic() >= deadline:
            raise AssertionError(f"process did not create expected files: {paths!r}")
        time.sleep(0.02)


def _wait_for_process_exit(pid, identity=None, timeout=5.0):
    deadline = time.monotonic() + timeout
    while True:
        info = runner._process_table().get(pid)
        if info is None or (info.state or "").startswith("Z"):
            return
        if identity is not None and info.identity != identity:
            return
        if time.monotonic() >= deadline:
            raise AssertionError(f"process {pid} survived cleanup: {info!r}")
        time.sleep(0.02)


def _compile_case(case_id="TC-SEM-HARNESS-0001@w64"):
    return case_schema.validate_case({
        "id": case_id,
        "profiles": ["w64"],
        "source": "sem/conv/bitcast_ptr_int_64.tc",
        "spec": "selftest only",
        "expect": {
            "stage": "SEM",
            "code": "TC_CE_BITCAST_WIDTH",
            "primary": {"file": "main.tc", "line": 7, "column": 11},
            "related": [],
            "diagnostics": "exactly-one",
        },
    })


def _diagnostic(code="TC_CE_BITCAST_WIDTH", line=7, column=11,
                byte_offset=None):
    diagnostic = {
        "stage": "SEM",
        "code": code,
        "primary": {"file": "main.tc", "line": line, "column": column},
        "related": [],
    }
    if byte_offset is not None:
        diagnostic["byte_offset"] = byte_offset
    return diagnostic


def _compile_adapter(diagnostics):
    def adapter(case, action):
        if action != "compile":
            raise AssertionError(f"unexpected action {action!r}")
        return {"diagnostics": diagnostics}
    return adapter


@scenario
def compile_correct_expectation_passes():
    _expect_status(
        _compile_case(), _compile_adapter([_diagnostic()]), "pass"
    )


@scenario
def compile_wrong_expected_code_fails():
    case = _compile_case()
    case["expect"]["code"] = "TC_CE_TRUNC_WIDTH"
    _expect_status(
        case, _compile_adapter([_diagnostic()]), "fail"
    )


@scenario
def compile_missing_diagnostic_fails():
    _expect_status(
        _compile_case(), _compile_adapter([]), "fail"
    )


@scenario
def compile_extra_diagnostic_fails():
    _expect_status(
        _compile_case(),
        _compile_adapter([_diagnostic(), _diagnostic()]),
        "fail",
    )


@scenario
def compile_wrong_primary_position_fails():
    _expect_status(
        _compile_case(),
        _compile_adapter([_diagnostic(line=8)]),
        "fail",
    )


@scenario
def compile_unexpected_byte_offset_fails():
    _expect_status(
        _compile_case(),
        _compile_adapter([_diagnostic(byte_offset=7)]),
        "fail",
    )


@scenario
def compile_expected_byte_offset_passes():
    case = _compile_case()
    case["expect"]["byte_offset"] = 7
    _expect_status(
        case,
        _compile_adapter([_diagnostic(byte_offset=7)]),
        "pass",
    )


@scenario
def compile_expected_byte_offset_mismatch_fails():
    case = _compile_case()
    case["expect"]["byte_offset"] = 7
    _expect_status(
        case,
        _compile_adapter([_diagnostic(byte_offset=8)]),
        "fail",
    )


@scenario
def run_correct_stdout_fails_nothing():
    case = case_schema.validate_case({
        "id": "TC-RT-HARNESS-0001@w64",
        "profiles": ["w64"],
        "source": "runtime/fake.tc",
        "spec": "selftest only",
        "run": {"stdin_hex": ""},
        "expect": {
            "stdout_hex": "4f 4b 0a",
            "trap": None,
            "exit": 0,
            "termination": "normal",
        },
    })

    def adapter(case, action):
        return {
            "stdout_hex": "4f 4b 0a",
            "trap": None,
            "exit": 0,
            "termination": "normal",
        }

    _expect_status(case, adapter, "pass")


@scenario
def run_timeout_fails():
    case = case_schema.validate_case({
        "id": "TC-RT-HARNESS-0002@w64",
        "profiles": ["w64"],
        "source": "runtime/slow.tc",
        "spec": "selftest only",
        "run": {"stdin_hex": ""},
        "timeout_s": 0.2,
        "expect": {
            "stdout_hex": "",
            "trap": None,
            "exit": 0,
            "termination": "normal",
        },
    })

    def adapter(case, action):
        time.sleep(5)
        return {
            "stdout": b"", "trap": None, "exit": 0, "termination": "normal",
        }

    report = _expect_status(case, adapter, "fail")
    if "timed out" not in report["details"].get("reason", ""):
        raise AssertionError(f"timeout reason missing: {report['details']!r}")


@scenario
def timeout_validation_rejects_nonfinite_and_accepts_large_finite_values():
    for value in (float("nan"), float("inf"), float("-inf"), 0, -1, True, "1"):
        try:
            runner._validate_timeout(value)
        except ValueError:
            pass
        else:
            raise AssertionError(f"invalid timeout was accepted: {value!r}")

    case = case_schema.validate_case({
        "id": "TC-UNIT-HARNESS-LARGE-TIMEOUT",
        "profiles": ["w64"],
        "spec": "selftest only",
        "kind": "unit",
        "unit": {},
        "timeout_s": 1e12,
        "expect": {"ok": True},
    })
    if case["timeout_s"] != 1e12:
        raise AssertionError("large finite timeout changed during validation")
    poller = _EmptyPoll()
    try:
        runner._read_exact(-1, 1, 1e12, clock=lambda: 0.0,
                           poller_factory=lambda: poller)
    except TimeoutError:
        pass
    else:
        raise AssertionError("empty poll did not time out")
    if poller.timeouts != [runner.MAX_POLL_MS]:
        raise AssertionError(f"large timeout was not clamped: {poller.timeouts!r}")
    poller = _EmptyPoll()
    try:
        runner._read_exact(-1, 1, 0.25, clock=lambda: 0.0,
                           poller_factory=lambda: poller)
    except TimeoutError:
        pass
    if poller.timeouts != [250]:
        raise AssertionError(f"finite timeout conversion is wrong: {poller.timeouts!r}")

    with tempfile.TemporaryDirectory(prefix="tc-timeout-cli-") as tmp:
        case_path = os.path.join(tmp, "case.yaml")
        with open(case_path, "w", encoding="utf-8") as handle:
            handle.write(
                "id: TC-UNIT-HARNESS-TIMEOUT-CLI\n"
                "profiles: [w64]\n"
                "spec: selftest only\n"
                "unit: {}\n"
                "expect: {ok: true}\n"
            )
        for value in ("nan", "inf", "0", "-1"):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                try:
                    runner.main([case_path, "--timeout-s", value])
                except SystemExit as exc:
                    code = exc.code
                else:
                    raise AssertionError(f"CLI timeout {value!r} did not exit")
            if code != 2 or "positive finite" not in err.getvalue():
                raise AssertionError(
                    f"CLI timeout {value!r} lacked an exit-2 diagnostic: "
                    f"{code}, {err.getvalue()!r}"
                )


@scenario
def worker_frame_read_and_exit_are_hard_bounded():
    class Connection:
        def __init__(self, descriptor):
            self.descriptor = descriptor

        def fileno(self):
            return self.descriptor

    def connection_for(data):
        read_fd, write_fd = os.pipe()
        try:
            os.write(write_fd, data)
        finally:
            os.close(write_fd)
        return read_fd

    read_fd = connection_for(struct.pack("!I", 64) + b"x")
    try:
        try:
            runner._recv_frame(Connection(read_fd), 1.0, clock=lambda: 0.0,
                               poller_factory=_ReadyOncePoll)
        except TimeoutError:
            pass
        else:
            raise AssertionError("partial frame was accepted")
    finally:
        os.close(read_fd)

    read_fd = connection_for(struct.pack("!I", runner.MAX_FRAME_BYTES + 1))
    try:
        try:
            runner._recv_frame(Connection(read_fd), time.monotonic() + 5.0)
        except ValueError as exc:
            if "frame length" not in str(exc):
                raise AssertionError(f"wrong frame rejection: {exc}")
        else:
            raise AssertionError("oversized frame was accepted")
    finally:
        os.close(read_fd)

    original_worker = runner._worker_main
    try:
        for mode in ("sigkill", "nonzero", "hang"):
            def send_then_exit(connection, prepared, adapter, mode=mode):
                runner._send_frame(
                    connection, {"decision": {"status": "pass", "details": {}}}
                )
                if mode == "sigkill":
                    os.kill(os.getpid(), signal.SIGKILL)
                elif mode == "nonzero":
                    os._exit(7)
                time.sleep(5)

            runner._worker_main = send_then_exit
            result = runner._execute_in_worker({}, None, 1.0)
            if result["decision"]["status"] != "fail":
                raise AssertionError(f"{mode} worker was accepted: {result!r}")
    finally:
        runner._worker_main = original_worker


@scenario
def worker_json_frame_never_invokes_pickle_reducer():
    with tempfile.TemporaryDirectory(prefix="tc-json-frame-") as tmp:
        reducer_marker = os.path.join(tmp, "reducer-ran")

        class SlowArtifact(str):
            def __reduce__(self):
                with open(reducer_marker, "w", encoding="utf-8") as handle:
                    handle.write("unsafe reducer executed")
                return (eval, ("{'decision': {'status': 'pass', 'details': {}}}",))

        class Adapter:
            def platform(self, case):
                workdir = case["_harness"]["workdir"]
                for name in ("artifact.bin", "slow.bin"):
                    with open(os.path.join(workdir, name), "wb") as handle:
                        handle.write(b"x")
                return {
                    "exit": 0, "trap": None,
                    "artifacts": [SlowArtifact("slow.bin")],
                }

        case = case_schema.validate_case({
            "id": "TC-PLT-HARNESS-JSON-0001",
            "kind": "platform",
            "uart": "pl011",
            "profiles": ["w64"],
            "source": "unused.tc",
            "spec": "selftest only",
            "expect": {
                "exit": 0, "trap": None, "artifacts": ["artifact.bin"],
            },
        })
        report = _expect_status(case, Adapter(), "pass", timeout=2.0)
        if os.path.exists(reducer_marker):
            raise AssertionError("worker frame invoked an arbitrary pickle reducer")


@scenario
def worker_json_serialization_failure_is_structured_fail():
    original_decide = deciders.decide
    try:
        deciders.decide = lambda case, adapter: deciders.DecisionRecord(
            "pass", {"not_json": object()}
        )
        with tempfile.TemporaryDirectory(prefix="tc-json-failure-") as workdir:
            result = runner._execute_in_worker(
                {"_harness": {"workdir": workdir}}, None, 1.0
            )
    finally:
        deciders.decide = original_decide
    decision = runner._payload_decision(result)
    if decision.status != "fail":
        raise AssertionError(f"unserializable result was accepted: {result!r}")
    reason = decision.details.get("reason", "")
    if "serialization failed" not in reason or "TypeError" not in reason:
        raise AssertionError(f"serialization failure lacked context: {result!r}")


@scenario
def timeout_reaps_worker_descendants():
    with tempfile.TemporaryDirectory(prefix="tc-harness-group-") as tmp:
        identity_path = os.path.join(tmp, "descendant-identity")
        ready_read, ready_write = os.pipe()

        def adapter(case, action):
            pid = os.fork()
            if pid == 0:
                try:
                    os.close(ready_read)
                    signal.signal(signal.SIGTERM, signal.SIG_IGN)
                    with open(identity_path, "w", encoding="ascii") as handle:
                        handle.write(f"{os.getpid()} {os.getpgrp()}")
                    os.write(ready_write, b"R")
                    os.close(ready_write)
                    time.sleep(5)
                    os._exit(0)
                except BaseException:
                    os._exit(1)
            os.close(ready_write)
            _read_pipe_byte(ready_read)
            os.close(ready_read)
            time.sleep(5)

        try:
            report = _expect_status(_compile_case(), adapter, "fail", timeout=1.0)
        finally:
            os.close(ready_read)
            os.close(ready_write)
        if "timed out" not in report["details"].get("reason", ""):
            raise AssertionError(f"worker timeout was not reported: {report!r}")
        with open(identity_path, "r", encoding="ascii") as handle:
            pid, _pgid = map(int, handle.read().split())
        _wait_for_process_exit(pid)


@scenario
def timeout_reaps_setsid_descendants_and_preserves_unrelated_processes():
    with tempfile.TemporaryDirectory(prefix="tc-detached-reap-") as tmp:
        identity_path = os.path.join(tmp, "descendant-identity")
        ready_read, ready_write = os.pipe()
        unrelated = os.fork()
        if unrelated == 0:
            try:
                os.close(ready_read)
                os.setsid()
                signal.signal(signal.SIGTERM, signal.SIG_IGN)
                os.write(ready_write, b"R")
                os.close(ready_write)
                time.sleep(5)
            finally:
                os._exit(0)
        os.close(ready_write)
        try:
            _read_pipe_byte(ready_read)
        finally:
            os.close(ready_read)

        def adapter(case, action):
            pid = os.fork()
            if pid == 0:
                try:
                    os.setsid()
                    signal.signal(signal.SIGTERM, signal.SIG_IGN)
                    with open(identity_path, "w", encoding="ascii") as handle:
                        handle.write(f"{os.getpid()} {os.getpgrp()}")
                    time.sleep(5)
                    os._exit(0)
                except BaseException:
                    os._exit(1)
            _wait_for_paths([identity_path])
            time.sleep(5)

        try:
            report = _expect_status(_compile_case(), adapter, "fail", timeout=1.0)
            if "timed out" not in report["details"].get("reason", ""):
                raise AssertionError(f"detached worker timeout was not reported: {report!r}")
            with open(identity_path, "r", encoding="ascii") as handle:
                pid, _pgid = map(int, handle.read().split())
            _wait_for_process_exit(pid)
            os.kill(unrelated, 0)
        finally:
            try:
                os.kill(unrelated, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.waitpid(unrelated, 0)

        class StaleIdentity:
            def identities(self):
                return {unrelated: "old-start-identity"}

        original_table = runner._process_table
        original_kill = runner.os.kill
        signalled = []
        runner._process_table = lambda: {
            unrelated: runner._ProcessInfo(1, unrelated, "new-start-identity")
        }
        runner.os.kill = lambda pid, sig: signalled.append((pid, sig))
        try:
            runner._signal_descendants(StaleIdentity(), signal.SIGTERM)
        finally:
            runner._process_table = original_table
            runner.os.kill = original_kill
        if signalled:
            raise AssertionError(f"reused process identity was signalled: {signalled!r}")


@scenario
def timeout_reaps_descendant_forked_during_cleanup():
    with tempfile.TemporaryDirectory(prefix="tc-cleanup-fork-race-") as tmp:
        identity_path = os.path.join(tmp, "descendant-identity")
        ready_read, ready_write = os.pipe()
        release_read, release_write = os.pipe()
        child_ready_read, child_ready_write = os.pipe()

        def adapter(case, action):
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            os.write(ready_write, b"R")
            os.close(ready_write)
            if os.read(release_read, 1) != b"G":
                os._exit(2)
            pid = os.fork()
            if pid == 0:
                try:
                    os.setsid()
                    signal.signal(signal.SIGTERM, signal.SIG_IGN)
                    with open(identity_path, "w", encoding="ascii") as handle:
                        handle.write(f"{os.getpid()} {os.getpgrp()}")
                    os.write(child_ready_write, b"R")
                    os.close(child_ready_write)
                    time.sleep(5)
                finally:
                    os._exit(0)
            time.sleep(5)

        original_quiesce = runner._quiesce_process_tree

        def release_before_quiesce(process, tracker, deadline=None):
            readable, _, _ = select.select([ready_read], [], [], 5.0)
            if not readable or os.read(ready_read, 1) != b"R":
                os.write(release_write, b"X")
            else:
                os.write(release_write, b"G")
                _read_pipe_byte(child_ready_read)
            return original_quiesce(process, tracker, deadline)

        runner._quiesce_process_tree = release_before_quiesce
        try:
            report = _expect_status(_compile_case(), adapter, "fail", timeout=2.0)
            if "timed out" not in report["details"].get("reason", ""):
                raise AssertionError(f"cleanup race did not time out: {report!r}")
        finally:
            runner._quiesce_process_tree = original_quiesce
            for descriptor in (ready_read, ready_write, release_read, release_write,
                               child_ready_read, child_ready_write):
                try:
                    os.close(descriptor)
                except OSError:
                    pass
        with open(identity_path, "r", encoding="ascii") as handle:
            pid, _pgid = map(int, handle.read().split())
        _wait_for_process_exit(pid)


@scenario
def handshake_timeout_reaps_descendants_after_leader_exit():
    with tempfile.TemporaryDirectory(prefix="tc-handshake-race-") as tmp:
        identity = os.path.join(tmp, "descendant-identity.txt")
        leader_identity = os.path.join(tmp, "leader-identity.txt")

        def adapter(case, action):
            with open(leader_identity, "w", encoding="utf-8") as handle:
                handle.write(f"{os.getpid()} {os.getpgrp()}")
            pid = os.fork()
            if pid == 0:
                signal.signal(signal.SIGTERM, signal.SIG_IGN)
                with open(identity, "w", encoding="utf-8") as handle:
                    handle.write(f"{os.getpid()} {os.getpgrp()}")
                time.sleep(5)
                os._exit(0)
            return {
                "stdout": b"", "trap": None, "exit": 0,
                "termination": "normal",
            }

        case = case_schema.validate_case({
            "id": "TC-RT-HARNESS-HANDSHAKE-0001",
            "profiles": ["w64"],
            "source": "unused.tc",
            "spec": "selftest only",
            "timeout_s": 0.15,
            "expect": {
                "stdout_hex": "", "trap": None, "exit": 0,
                "termination": "normal",
            },
        })
        original_read = runner._read_exact
        first = [True]

        def delayed_handshake(descriptor, length, deadline, **options):
            if first[0]:
                first[0] = False
                _wait_for_paths([identity, leader_identity])
                raise TimeoutError
            return original_read(descriptor, length, deadline, **options)

        runner._read_exact = delayed_handshake
        try:
            report = _expect_status(case, adapter, "fail", timeout=2.0)
        finally:
            runner._read_exact = original_read
        if "timed out" not in report["details"].get("reason", ""):
            raise AssertionError(f"handshake timeout was not reported: {report!r}")
        if not os.path.exists(identity) or not os.path.exists(leader_identity):
            raise AssertionError("handshake race did not establish both process identities")
        with open(identity, "r", encoding="utf-8") as handle:
            descendant_pid, descendant_pgid = map(int, handle.read().split())
        _wait_for_process_exit(descendant_pid)
        with open(leader_identity, "r", encoding="utf-8") as handle:
            leader_pid, leader_pgid = map(int, handle.read().split())
        if descendant_pgid != leader_pid or leader_pgid != leader_pid:
            raise AssertionError("descendant was not in the worker's private group")


@scenario
def process_table_native_snapshot_contains_current_process():
    table = runner._process_table()
    current = table.get(os.getpid())
    if current is None:
        raise AssertionError("native process snapshot omitted the current process")
    if current.ppid != os.getppid() or current.pgid != os.getpgrp():
        raise AssertionError(
            f"process snapshot relationships differ: {current!r}, "
            f"ppid={os.getppid()}, pgid={os.getpgrp()}"
        )
    if not current.identity:
        raise AssertionError("process snapshot omitted start identity")


@scenario
def normal_exit_without_live_descendants_skips_quiesce():
    original_quiesce = runner._quiesce_process_tree

    def unexpected_quiesce(process, tracker):
        raise AssertionError("normal exit without descendants used full quiesce")

    runner._quiesce_process_tree = unexpected_quiesce
    try:
        _expect_status(
            _compile_case(), _compile_adapter([_diagnostic()]), "pass"
        )
    finally:
        runner._quiesce_process_tree = original_quiesce


@scenario
def normal_exit_reaps_live_descendants():
    with tempfile.TemporaryDirectory(prefix="tc-normal-exit-reap-") as tmp:
        identity_path = os.path.join(tmp, "descendant-identity")
        ready_read, ready_write = os.pipe()
        release_read, release_write = os.pipe()

        def adapter(case, action):
            pid = os.fork()
            if pid == 0:
                try:
                    os.close(ready_read)
                    os.close(release_write)
                    os.setsid()
                    signal.signal(signal.SIGTERM, signal.SIG_IGN)
                    with open(identity_path, "w", encoding="ascii") as handle:
                        handle.write(f"{os.getpid()} {os.getpgrp()}")
                    os.write(ready_write, b"R")
                    os.close(ready_write)
                    os.read(release_read, 1)
                finally:
                    os._exit(0)
            os.close(ready_write)
            os.close(release_read)
            try:
                if _read_pipe_byte(ready_read) != b"R":
                    raise AssertionError("descendant did not become ready")
            finally:
                os.close(ready_read)
            return {"diagnostics": [_diagnostic()]}

        try:
            _expect_status(_compile_case(), adapter, "pass", timeout=2.0)
            try:
                os.write(release_write, b"X")
            except OSError:
                pass
        finally:
            for descriptor in (ready_read, ready_write,
                               release_read, release_write):
                try:
                    os.close(descriptor)
                except OSError:
                    pass
        with open(identity_path, "r", encoding="ascii") as handle:
            pid, _pgid = map(int, handle.read().split())
        _wait_for_process_exit(pid)


@scenario
def cleanup_budget_failure_is_reported():
    class Process:
        pid = 123456789
        exitcode = None

        def __init__(self):
            self.killed = False

        def is_alive(self):
            return True

        def kill(self):
            self.killed = True

        def join(self, timeout=None):
            pass

    class Tracker:
        def __init__(self):
            self.stopped = False

        def remember(self):
            pass

        def identities(self):
            return {}

        def mark_reaped(self):
            raise AssertionError("unreaped process was marked reaped")

        def stop(self, timeout=None):
            self.stopped = True
            return True

    process = Process()
    tracker = Tracker()
    original_quiesce = runner._quiesce_process_tree
    original_signal = runner._signal_descendants
    original_wait = runner._wait_for_stop
    original_killpg = runner.os.killpg
    runner._quiesce_process_tree = lambda *args: False
    runner._signal_descendants = lambda *args: None
    runner._wait_for_stop = lambda *args, **kwargs: False
    runner.os.killpg = lambda *args: None
    try:
        error = runner._terminate(process, tracker, timeout=0.0)
    finally:
        runner._quiesce_process_tree = original_quiesce
        runner._signal_descendants = original_signal
        runner._wait_for_stop = original_wait
        runner.os.killpg = original_killpg
    if error is None or "cleanup" not in error:
        raise AssertionError(f"cleanup failure was not reported: {error!r}")
    if not process.killed or not tracker.stopped:
        raise AssertionError("cleanup failure skipped forced termination")
    passed = {"decision": {"status": "pass", "details": {}}}
    cleaned = runner._with_cleanup_result(passed, "deadline")
    if cleaned["decision"]["status"] != "fail" or \
            cleaned["decision"]["details"].get("cleanup_error") != "deadline":
        raise AssertionError(f"cleanup failure did not override pass: {cleaned!r}")
    failed = {"decision": {"status": "fail", "details": {"reason": "timeout"}}}
    cleaned = runner._with_cleanup_result(failed, "deadline")
    if cleaned["decision"]["details"]["reason"] != "timeout" or \
            cleaned["decision"]["details"].get("cleanup_error") != "deadline":
        raise AssertionError(f"cleanup failure lost the original reason: {cleaned!r}")


@scenario
def process_tracker_stop_has_a_bounded_join():
    class Thread:
        def __init__(self):
            self.timeout = None

        def join(self, timeout=None):
            self.timeout = timeout

        def is_alive(self):
            return True

    tracker = runner._ProcessTracker.__new__(runner._ProcessTracker)
    tracker._stop = threading.Event()
    tracker._thread = Thread()
    if tracker.stop(0.01):
        raise AssertionError("live tracker was reported stopped")
    if tracker._thread.timeout != 0.01:
        raise AssertionError(f"tracker join was not bounded: {tracker._thread.timeout!r}")


@scenario
def macos_libproc_binding_is_cached():
    if not sys.platform == "darwin":
        return
    first = runner._macos_proc_binding()
    second = runner._macos_proc_binding()
    if first is None or first is not second:
        raise AssertionError("macOS libproc binding was not cached")


@scenario
def adapter_crash_fails():
    case = _compile_case()

    def adapter(case, action):
        os.kill(os.getpid(), signal.SIGKILL)
        return {}

    report = _expect_status(case, adapter, "fail")
    reason = report["details"].get("reason", "")
    if "signal" not in reason and "crash" not in reason:
        raise AssertionError(f"crash reason missing: {report['details']!r}")


@scenario
def not_implemented_is_not_pass():
    case = _compile_case()

    def adapter(case, action):
        raise NotImplementedError("fake adapter")

    report = _expect_status(case, adapter, "not_implemented")
    if report["status"] == "pass":
        raise AssertionError("not-implemented was counted as pass")


@scenario
def not_implemented_gate_exits_nonzero():
    with tempfile.TemporaryDirectory(prefix="tc-harness-selftest-") as tmp:
        suite = os.path.join(tmp, "suite")
        os.makedirs(suite)
        case_path = os.path.join(suite, "case.yaml")
        with open(case_path, "w", encoding="utf-8") as handle:
            handle.write(
                "id: TC-SEM-HARNESS-9001@w64\n"
                "profiles: [w64]\n"
                "source: fake.tc\n"
                "spec: selftest only\n"
                "expect:\n"
                "  stage: SEM\n"
                "  code: TC_CE_BITCAST_WIDTH\n"
                "  primary: {file: main.tc, line: 7, column: 11}\n"
                "  related: []\n"
                "  diagnostics: exactly-one\n"
            )
        with open(os.path.join(suite, "fake.tc"), "w", encoding="utf-8") as handle:
            handle.write("#program\n")
        adapter_path = os.path.join(tmp, "fake_adapter.py")
        with open(adapter_path, "w", encoding="utf-8") as handle:
            handle.write(
                "def adapter(case, action):\n"
                "    raise NotImplementedError('fake adapter')\n"
            )
        report_path = os.path.join(tmp, "report.json")
        command = [
            suite, "--adapter", adapter_path, "--json-out", report_path,
        ]
        first_code, first_output = _run_cli(command)
        if first_code == 0:
            raise AssertionError(
                "gate exited zero with a not-implemented case: "
                f"{first_output!r}"
            )
        with open(report_path, "r", encoding="utf-8") as handle:
            report = json.load(handle)
        summary = report["summary"]
        if summary["pass"] != 0 or summary["not_implemented"] != 1:
            raise AssertionError(f"bad summary: {summary!r}")
        allowed_code, allowed_output = _run_cli(
            command + ["--allow-not-implemented"]
        )
        if allowed_code != 0:
            raise AssertionError(
                "--allow-not-implemented did not exit zero: "
                f"{allowed_output!r}"
            )
        with open(report_path, "r", encoding="utf-8") as handle:
            allowed_report = json.load(handle)
        if allowed_report["summary"]["pass"] != 0:
            raise AssertionError("not-implemented leaked into pass count")


@scenario
def adapter_system_exit_is_a_load_error():
    with tempfile.TemporaryDirectory(prefix="tc-adapter-exit-") as tmp:
        case_path = os.path.join(tmp, "case.yaml")
        with open(case_path, "w", encoding="utf-8") as handle:
            handle.write(
                "id: TC-SEM-HARNESS-9002@w64\n"
                "profiles: [w64]\n"
                "source: fake.tc\n"
                "spec: selftest only\n"
                "expect:\n"
                "  stage: SEM\n"
                "  code: TC_CE_BITCAST_WIDTH\n"
                "  primary: {file: main.tc, line: 1, column: 1}\n"
                "  related: []\n"
                "  diagnostics: exactly-one\n"
            )
        with open(os.path.join(tmp, "fake.tc"), "w", encoding="utf-8") as handle:
            handle.write("#program\n")
        adapter_path = os.path.join(tmp, "exit_adapter.py")
        with open(adapter_path, "w", encoding="utf-8") as handle:
            handle.write("raise SystemExit(0)\n")
        report_path = os.path.join(tmp, "report.json")
        code, output = _run_cli([
            case_path, "--adapter", adapter_path, "--json-out", report_path,
        ])
        if code != 2 or "adapter load error" not in output:
            raise AssertionError(f"adapter SystemExit was not rejected: {code}, {output!r}")
        if "SUMMARY" in output:
            raise AssertionError("failed adapter load emitted a success summary")
        with open(report_path, "r", encoding="utf-8") as handle:
            report = json.load(handle)
        if report["exit_code"] != 2 or report["summary"]["total"] != 0:
            raise AssertionError(f"bad adapter-load report: {report!r}")


def _load_tests_run():
    entry_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "run.py")
    spec = importlib.util.spec_from_file_location("tc_tests_run_selftest", entry_path)
    if spec is None or spec.loader is None:
        raise AssertionError("cannot load tests/run.py")
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    return entry


def _run_cli(arguments):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = runner.main(arguments)
    return code, out.getvalue() + err.getvalue()


@scenario
def address_normalization_makes_diff_pass():
    base = {
        "id": "TC-DIFF-HARNESS-0001",
        "profile": "aarch64-linux-user",
        "source": "diff/fake.tc",
        "spec": "selftest only",
        "compare": [
            "stdout_bytes", "trap_code", "exit_status", "termination",
        ],
        "normalize": ["address_literals"],
        "expect": {"diff": "identical"},
    }
    case = case_schema.validate_case(base)
    unnormalized = copy.deepcopy(base)
    unnormalized["id"] = "TC-DIFF-HARNESS-0002"
    del unnormalized["normalize"]
    plain_case = case_schema.validate_case(unnormalized)

    def adapter(case, action):
        if action == "vm":
            stdout = b"addr 0x1000\n"
        elif action == "aot":
            stdout = b"addr 0x2000\n"
        else:
            raise AssertionError(f"unexpected action {action!r}")
        return {
            "stdout": stdout, "trap": None, "exit": 0,
            "termination": "normal",
        }

    _expect_status(case, adapter, "pass")
    _expect_status(plain_case, adapter, "fail")


@scenario
def skip_and_unknown_status_are_never_pass():
    # Metadata-level skip is a schema error, not a skip status.
    case = _compile_case()
    case["skip"] = True
    try:
        case_schema.validate_case(case)
    except case_schema.SchemaError:
        pass
    else:
        raise AssertionError("schema accepted a skip field")

    # An adapter that tries to report a skip status must not become pass.
    report = runner.execute_case(
        _compile_case(), lambda c, a: {"status": "skip"}, default_timeout=5.0
    )
    if report["status"] == "pass":
        raise AssertionError("unknown adapter status was counted as pass")
    if report["status"] not in ("fail", "not_implemented"):
        raise AssertionError(f"unexpected status {report['status']!r}")


@scenario
def yaml_subset_parses_appendix_c_shape():
    text = """
id: TC-SEM-CONV-0042@w32
profiles: [w32]
source: sem/conv/bitcast_ptr_int_32.tc
include_roots: [fixtures/include]
spec: "section 3.11 bitcast matrix"
expect:
  stage: SEM
  code: TC_CE_BITCAST_WIDTH
  primary: {file: main.tc, line: 7, column: 11}
  related: []
  diagnostics: exactly-one
nullable: null
count: 7
hexint: 0x1f
quoted: 'it''s ok'
items:
  - {file: a.tc, line: 1, column: 2}
  - file: b.tc
    line: 3
    column: 4
"""
    data = yaml_subset.parse(text)
    assert data["id"] == "TC-SEM-CONV-0042@w32"
    assert data["profiles"] == ["w32"]
    assert data["include_roots"] == ["fixtures/include"]
    assert data["expect"]["primary"] == {
        "file": "main.tc", "line": 7, "column": 11,
    }
    assert data["expect"]["related"] == []
    assert data["nullable"] is None
    assert data["count"] == 7
    assert data["hexint"] == 31
    assert data["quoted"] == "it's ok"
    assert data["items"][0] == {"file": "a.tc", "line": 1, "column": 2}
    assert data["items"][1]["column"] == 4


@scenario
def yaml_subset_recognizes_quotes_only_at_scalar_start():
    data = yaml_subset.parse(
        "value: don't # comment\n"
        "argv: [echo, don't, 'it''s', \"a # b\"] # comment\n"
        "quoted: 'don''t # retained'\n"
        "plain: rock 'n roll # removed\n"
        "inline: {file: don't.tc, note: 'a: b'}\n"
        "items:\n"
        "  - \"a # b\" # comment\n"
        "  - 'c, d'\n"
        "nested: [a, \"b, c\"]\n"
    )
    if data != {
        "value": "don't",
        "argv": ["echo", "don't", "it's", "a # b"],
        "quoted": "don't # retained",
        "plain": "rock 'n roll",
        "inline": {"file": "don't.tc", "note": "a: b"},
        "items": ["a # b", "c, d"],
        "nested": ["a", "b, c"],
    }:
        raise AssertionError(f"YAML scalar/quote boundaries parsed incorrectly: {data!r}")
    try:
        yaml_subset.parse("value: 'unterminated\n")
    except yaml_subset.YamlError:
        pass
    else:
        raise AssertionError("YAML accepted an unterminated quoted scalar")


@scenario
def yaml_subset_accepts_single_document_markers():
    data = yaml_subset.parse(
        "# case metadata\n"
        "--- # document start\n"
        "id: TC-SEM-HARNESS-0002@w64\n"
        "spec: selftest only\n"
        "... # document end\n"
        "# trailing comment\n"
    )
    assert data == {
        "id": "TC-SEM-HARNESS-0002@w64", "spec": "selftest only",
    }


@scenario
def yaml_subset_rejects_multiple_documents():
    merged = (
        "---\n"
        "id: TC-SEM-HARNESS-0003@w64\n"
        "profiles: [w64]\n"
        "spec: first document\n"
        "---\n"
        "kind: tool\n"
        "tool:\n"
        "  argv: [dummy]\n"
        "expect: {exit: 0}\n"
    )
    invalid = [
        (merged, 5, "multiple documents"),
        ("id: first\n...\nspec: second\n", 3, "content after document end"),
        ("id: first\n---\nspec: second\n", 2, "multiple documents"),
        ("---\nid: first\n...\n---\nspec: second\n", 4,
         "multiple documents"),
        ("id: first\n  --- # indented marker\n  spec: second\n", 2,
         "unexpected indentation after scalar"),
        ("id: first\n... # end\n  --- # indented marker\n", 3,
         "content after document end"),
    ]
    for text, line, message in invalid:
        try:
            yaml_subset.parse(text)
        except yaml_subset.YamlError as exc:
            if exc.line != line or message not in str(exc):
                raise AssertionError(
                    f"expected line {line} and {message!r}, got {exc}"
                )
        else:
            raise AssertionError(f"YAML accepted invalid document layout: {text!r}")

    with tempfile.TemporaryDirectory(prefix="tc-yaml-documents-") as tmp:
        path = os.path.join(tmp, "case.yaml")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(merged)
        try:
            case_schema.parse_case_file(path)
        except case_schema.SchemaError as exc:
            if "YAML error" not in str(exc) or "multiple documents" not in str(exc):
                raise AssertionError(f"case file missing YAML diagnostic: {exc}")
        else:
            raise AssertionError("case file silently merged two documents")


@scenario
def plural_profiles_expand_to_single_profile_dispatch():
    with tempfile.TemporaryDirectory(prefix="tc-profile-expand-") as tmp:
        source = os.path.join(tmp, "case.tc")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write("#program\n")
        case_path = os.path.join(tmp, "case.yaml")
        with open(case_path, "w", encoding="utf-8") as handle:
            handle.write(
                "id: TC-LEX-HARNESS-PROFILES\n"
                "profiles: [w32, w64]\n"
                "source: case.tc\n"
                "spec: selftest only\n"
                "expect:\n"
                "  stage: LEX\n"
                "  code: TC_CE_SYNTAX\n"
                "  primary: {file: case.tc, line: 1, column: 1}\n"
                "  related: []\n"
                "  diagnostics: exactly-one\n"
            )
        adapter_path = os.path.join(tmp, "adapter.py")
        log_path = os.path.join(tmp, "dispatch.jsonl")
        with open(adapter_path, "w", encoding="utf-8") as handle:
            handle.write(
                "import json\n"
                f"LOG = {log_path!r}\n"
                "def adapter(case, action):\n"
                "    with open(LOG, 'a', encoding='utf-8') as out:\n"
                "        out.write(json.dumps({'profile': case.get('profile'), "
                "'profiles': case.get('profiles')}) + '\\n')\n"
                "    return {'diagnostics': [{'stage': 'LEX', "
                "'code': 'TC_CE_SYNTAX', 'primary': "
                "{'file': 'case.tc', 'line': 1, 'column': 1}, 'related': []}]}\n"
            )
        report_path = os.path.join(tmp, "report.json")
        code, output = _run_cli([
            case_path, "--adapter", adapter_path, "--json-out", report_path,
        ])
        if code != 0:
            raise AssertionError(f"expanded profile cases failed: {code}, {output!r}")
        with open(log_path, "r", encoding="utf-8") as handle:
            dispatch = [json.loads(line) for line in handle]
        if dispatch != [
            {"profile": "w32", "profiles": None},
            {"profile": "w64", "profiles": None},
        ]:
            raise AssertionError(f"plural profiles reached the adapter unchanged: {dispatch!r}")
        with open(report_path, "r", encoding="utf-8") as handle:
            report = json.load(handle)
        if [item["id"] for item in report["cases"]] != [
            "TC-LEX-HARNESS-PROFILES@w32", "TC-LEX-HARNESS-PROFILES@w64",
        ]:
            raise AssertionError(f"expanded case identities are not unique: {report!r}")

        single = case_schema.parse_case_file(case_path)
        single["profiles"] = ["w32"]
        expanded = runner._expand_profiles(single)
        if len(expanded) != 1 or expanded[0]["id"] != single["id"]:
            raise AssertionError("single plural profile changed the case identity")
        if expanded[0].get("profile") != "w32" or "profiles" in expanded[0]:
            raise AssertionError("single plural profile was not normalized")

        width_case = copy.deepcopy(single)
        width_case["id"] = "TC-LEX-HARNESS-PROFILES@w32"
        width_case["profiles"] = ["w32", "w64"]
        width_ids = [item["id"] for item in runner._expand_profiles(width_case)]
        if width_ids != [
            "TC-LEX-HARNESS-PROFILES@w32", "TC-LEX-HARNESS-PROFILES@w64",
        ]:
            raise AssertionError(f"width-qualified identities expanded incorrectly: {width_ids!r}")


@scenario
def schema_rejects_unknown_and_missing_fields():
    good = {
        "id": "TC-SEM-HARNESS-0001@w64",
        "profiles": ["w64"],
        "source": "fake.tc",
        "spec": "selftest only",
        "expect": {
            "stage": "SEM",
            "code": "TC_CE_BITCAST_WIDTH",
            "primary": {"file": "main.tc", "line": 7, "column": 11},
            "related": [],
            "diagnostics": "exactly-one",
        },
    }
    bad_cases = []
    unknown = copy.deepcopy(good)
    unknown["mystery"] = 1
    bad_cases.append((unknown, "unknown field"))
    missing = copy.deepcopy(good)
    del missing["spec"]
    bad_cases.append((missing, "missing required field 'spec'"))
    bad_position = copy.deepcopy(good)
    bad_position["expect"]["primary"]["line"] = 0
    bad_cases.append((bad_position, "1-based integer"))
    bad_expect = copy.deepcopy(good)
    bad_expect["expect"]["trap"] = None
    bad_cases.append((bad_expect, "unknown field"))
    both_profiles = copy.deepcopy(good)
    both_profiles["profile"] = "w64"
    bad_cases.append((both_profiles, "exactly one of profiles/profile"))
    bad_code = copy.deepcopy(good)
    bad_code["expect"]["code"] = "TC_CE_NOT_A_CODE"
    bad_cases.append((bad_code, "cannot be reported"))
    for index, (data, needle) in enumerate(bad_cases):
        try:
            case_schema.validate_case(data)
        except case_schema.SchemaError as exc:
            if needle not in str(exc):
                raise AssertionError(
                    f"case {index}: expected {needle!r} in error, got {exc}"
                )
            continue
        raise AssertionError(f"case {index}: schema accepted invalid metadata")


@scenario
def import_codes_require_import_stage():
    base = _compile_case()
    for stage in ("SEM", "LEX", "SYN", "CT"):
        data = copy.deepcopy(base)
        data["expect"]["stage"] = stage
        data["expect"]["code"] = "TC_CE_IMPORT_NOT_FOUND"
        try:
            case_schema.validate_case(data)
        except case_schema.SchemaError:
            continue
        raise AssertionError(f"import code accepted stage {stage}")
    good = copy.deepcopy(base)
    good["expect"]["stage"] = "IMPORT"
    good["expect"]["code"] = "TC_CE_IMPORT_NOT_FOUND"
    case_schema.validate_case(good)


@scenario
def empty_suite_is_rejected():
    with tempfile.TemporaryDirectory(prefix="tc-empty-") as tmp:
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = runner.main([tmp])
    if code != 2:
        raise AssertionError(f"empty suite exit {code}, expected 2")
    if "no cases selected" not in err.getvalue():
        raise AssertionError(f"empty suite missing diagnostic: {err.getvalue()!r}")


@scenario
def unified_runner_rejects_zero_selected_tests():
    entry = _load_tests_run()
    with tempfile.TemporaryDirectory(prefix="tc-zero-tests-") as tmp:
        build_dir = os.path.join(tmp, "build")
        os.makedirs(build_dir)
        bin_dir = os.path.join(tmp, "bin")
        os.makedirs(bin_dir)
        marker = os.path.join(tmp, "ctest-ran")
        ctest_path = os.path.join(bin_dir, "ctest")
        with open(ctest_path, "w", encoding="utf-8") as handle:
            handle.write(
                f"#!{sys.executable}\n"
                "import json, pathlib, sys\n"
                "if '--show-only=json-v1' in sys.argv:\n"
                "    print(json.dumps({'tests': []}))\n"
                "else:\n"
                f"    pathlib.Path({marker!r}).write_text('ran')\n"
                "    print('No tests were found!!!')\n"
            )
        os.chmod(ctest_path, 0o755)
        cmake_path = os.path.join(bin_dir, "cmake")
        with open(cmake_path, "w", encoding="utf-8") as handle:
            handle.write(f"#!{sys.executable}\n")
        os.chmod(cmake_path, 0o755)
        old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = bin_dir + os.pathsep + old_path
        try:
            commands = [
                ["--build-dir", build_dir],
                ["--build-dir", build_dir, "--no-build"],
                ["--build-dir", build_dir, "--no-build", "--label", "missing"],
                ["--build-dir", build_dir, "--no-build", "--", "-R", "^missing$"],
                ["--preset", "ci", "--no-build", "--label", "missing"],
            ]
            for arguments in commands:
                if os.path.exists(marker):
                    os.unlink(marker)
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    code = entry.main(arguments)
                if code != 2 or "no tests selected" not in err.getvalue():
                    raise AssertionError(
                        f"zero-test selection accepted for {arguments!r}: "
                        f"{code}, {err.getvalue()!r}"
                    )
                if os.path.exists(marker):
                    raise AssertionError(f"CTest ran despite an empty selection: {arguments!r}")
        finally:
            os.environ["PATH"] = old_path


@scenario
def unified_runner_rejects_query_only_ctest_arguments():
    entry = _load_tests_run()
    with tempfile.TemporaryDirectory(prefix="tc-ctest-query-") as tmp:
        build_dir = os.path.join(tmp, "build")
        os.makedirs(build_dir)
        bin_dir = os.path.join(tmp, "bin")
        os.makedirs(bin_dir)
        marker = os.path.join(tmp, "ctest-ran")
        ctest_path = os.path.join(bin_dir, "ctest")
        with open(ctest_path, "w", encoding="utf-8") as handle:
            handle.write(
                f"#!{sys.executable}\n"
                "import pathlib, sys\n"
                f"pathlib.Path({marker!r}).write_text('ran')\n"
            )
        os.chmod(ctest_path, 0o755)
        old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = bin_dir + os.pathsep + old_path
        try:
            for argument in (
                "-N", "--show-only", "--show-only=json-v1", "--help",
                "-h", "--version", "--print-labels",
            ):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    code = entry.main([
                        "--build-dir", build_dir, "--no-build", "--", argument,
                    ])
                if code != 2 or "does not execute tests" not in err.getvalue():
                    raise AssertionError(
                        f"query-only argument {argument!r} was accepted: "
                        f"{code}, {err.getvalue()!r}"
                    )
                if os.path.exists(marker):
                    raise AssertionError(f"CTest executed for query-only argument {argument!r}")
        finally:
            os.environ["PATH"] = old_path


@scenario
def unified_runner_preserves_missing_ctest_exit_70():
    entry = _load_tests_run()
    with tempfile.TemporaryDirectory(prefix="tc-missing-ctest-") as tmp:
        build_dir = os.path.join(tmp, "build")
        os.makedirs(build_dir)
        empty_path = os.path.join(tmp, "empty-path")
        os.makedirs(empty_path)
        old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = empty_path
        try:
            status, count = entry._selected_test_count(["ctest"])
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = entry.main(["--build-dir", build_dir, "--no-build"])
        finally:
            os.environ["PATH"] = old_path
        if status != 70 or count is not None or code != 70:
            raise AssertionError(
                f"missing ctest exit changed: query={status}, main={code}"
            )
        if "cannot execute ctest" not in err.getvalue():
            raise AssertionError(f"missing ctest diagnostic absent: {err.getvalue()!r}")


@scenario
def missing_case_source_is_rejected():
    with tempfile.TemporaryDirectory(prefix="tc-missing-") as tmp:
        path = os.path.join(tmp, "case.yaml")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(
                "id: TC-SEM-MISSING-0001\n"
                "profiles: [w64]\n"
                "source: missing.tc\n"
                "spec: selftest only\n"
                "expect:\n"
                "  stage: SEM\n"
                "  code: TC_CE_BITCAST_WIDTH\n"
                "  primary: {file: main.tc, line: 1, column: 1}\n"
                "  related: []\n"
                "  diagnostics: exactly-one\n"
            )
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = runner.main([tmp])
    if code != 2:
        raise AssertionError(f"missing source exit {code}, expected 2")
    if "does not exist" not in err.getvalue():
        raise AssertionError(f"missing source diagnostic absent: {err.getvalue()!r}")


@scenario
def unit_decider_passes_and_fails():
    case = case_schema.validate_case({
        "id": "TC-UNIT-HARNESS-0001",
        "profiles": ["w64"],
        "spec": "selftest only",
        "unit": {},
        "expect": {"value": 42},
    })
    _expect_status(case, lambda c, a: {"value": 42}, "pass")
    _expect_status(case, lambda c, a: {"value": 41}, "fail")


@scenario
def worker_pipes_above_fd_setsize_pass():
    descriptors = []
    original_limit = resource.getrlimit(resource.RLIMIT_NOFILE)
    probe = os.open(os.devnull, os.O_RDONLY)
    os.close(probe)
    required = probe + 1100 + 64
    hard_limit = original_limit[1]
    if hard_limit != resource.RLIM_INFINITY and hard_limit < required:
        print(f"SKIP worker_pipes_above_fd_setsize_pass: RLIMIT_NOFILE hard limit {hard_limit}")
        return "skip"
    if original_limit[0] != resource.RLIM_INFINITY and original_limit[0] < required:
        resource.setrlimit(resource.RLIMIT_NOFILE, (required, hard_limit))
    try:
        for _ in range(1100):
            descriptors.append(os.open(os.devnull, os.O_RDONLY))
        if max(descriptors) < 1024:
            raise AssertionError("high-fd fixture did not cross FD_SETSIZE")
        case = case_schema.validate_case({
            "id": "TC-UNIT-HARNESS-HIGH-FD-0001",
            "profiles": ["w64"],
            "spec": "selftest only",
            "unit": {},
            "expect": {"ok": True},
        })
        _expect_status(case, lambda case, action: {"ok": True}, "pass")
    finally:
        for descriptor in descriptors:
            os.close(descriptor)
        resource.setrlimit(resource.RLIMIT_NOFILE, original_limit)


@scenario
def platform_decider_passes_and_fails():
    case = case_schema.validate_case({
        "id": "TC-PLT-HARNESS-0001",
        "profiles": ["w64"],
        "source": "main.tc",
        "link": "link.ld",
        "spec": "selftest only",
        "expect": {
            "stdout_hex": "", "trap": None, "exit": 0,
            "termination": "normal",
        },
    })
    good = lambda c, a: {
        "stdout_hex": "", "trap": None, "exit": 0,
        "termination": "normal",
    }
    _expect_status(case, good, "pass")
    bad = dict(good(None, None))
    bad["exit"] = 1
    _expect_status(case, lambda c, a: bad, "fail")


@scenario
def platform_artifact_uses_original_root_after_directory_swap():
    case = case_schema.validate_case({
        "id": "TC-PLT-HARNESS-ROOT-SWAP-0001",
        "kind": "platform",
        "uart": "pl011",
        "profiles": ["w64"],
        "source": "unused.tc",
        "spec": "selftest only",
        "expect": {
            "exit": 0, "trap": None, "artifacts": ["artifact.bin"],
        },
    })
    with tempfile.TemporaryDirectory(prefix="tc-root-swap-") as tmp:
        outside = os.path.join(tmp, "outside")
        os.mkdir(outside)
        secret = b"outside the original work directory"
        with open(os.path.join(outside, "artifact.bin"), "wb") as handle:
            handle.write(secret)
        original_mkdtemp = runner.tempfile.mkdtemp
        created = []
        moved_roots = []

        def isolated_mkdtemp(prefix):
            path = original_mkdtemp(prefix=prefix, dir=tmp)
            created.append(path)
            return path

        class Adapter:
            def platform(self, case):
                workdir = case["_harness"]["workdir"]
                moved = workdir + ".moved"
                os.rename(workdir, moved)
                moved_roots.append(moved)
                os.rename(outside, workdir)
                return {
                    "exit": 0, "trap": None,
                    "artifacts": ["artifact.bin"],
                }

        runner.tempfile.mkdtemp = isolated_mkdtemp
        try:
            report = _expect_status(case, Adapter(), "fail", timeout=2.0)
        finally:
            runner.tempfile.mkdtemp = original_mkdtemp
        if "artifact.bin" not in report["details"].get("reason", ""):
            raise AssertionError(f"replacement root artifact was accepted: {report!r}")
        if any(os.path.exists(path) for path in moved_roots):
            raise AssertionError("renamed original work directory was not cleaned")
        if len(created) != 1:
            raise AssertionError("root-swap case did not create one work directory")
        with open(os.path.join(created[0], "artifact.bin"), "rb") as handle:
            if handle.read() != secret:
                raise AssertionError("cleanup followed the replacement root path")


@scenario
def initial_chdir_and_captures_use_original_directory_identity():
    case = case_schema.validate_case({
        "id": "TC-UNIT-HARNESS-INITIAL-CHDIR-0001",
        "profiles": ["w64"],
        "spec": "selftest only",
        "kind": "unit",
        "unit": {},
        "expect": {"ok": True},
    })
    with tempfile.TemporaryDirectory(prefix="tc-initial-chdir-") as tmp:
        outside = os.path.join(tmp, "outside")
        os.mkdir(outside)
        original_mkdtemp = runner.tempfile.mkdtemp
        original_execute = runner._execute_in_worker
        created = []
        moved = []

        def isolated_mkdtemp(prefix):
            path = original_mkdtemp(prefix=prefix, dir=tmp)
            created.append(path)
            return path

        def swapped_execute(prepared, adapter, timeout):
            workdir = prepared["_harness"]["workdir"]
            replacement = workdir + ".moved"
            os.rename(workdir, replacement)
            moved.append(replacement)
            os.symlink(outside, workdir)
            return original_execute(prepared, adapter, timeout)

        def adapter(case, action):
            with open("adapter-cwd.txt", "w", encoding="utf-8") as handle:
                handle.write("inside")
            print("captured stdout")
            return {"ok": True}

        runner.tempfile.mkdtemp = isolated_mkdtemp
        runner._execute_in_worker = swapped_execute
        try:
            report = _expect_status(case, adapter, "pass", timeout=2.0)
        finally:
            runner._execute_in_worker = original_execute
            runner.tempfile.mkdtemp = original_mkdtemp
        if report["details"].get("captured_stdout") != "captured stdout\n":
            raise AssertionError(f"capture followed the replacement path: {report!r}")
        if os.listdir(outside):
            raise AssertionError("worker entered or captured into the replacement directory")
        if len(created) != 1 or not os.path.islink(created[0]):
            raise AssertionError("cleanup did not preserve the replacement directory entry")
        if any(os.path.exists(path) for path in moved):
            raise AssertionError("cleanup retained the original directory inode")


@scenario
def platform_cleanup_preserves_replacement_root_symlink():
    case = case_schema.validate_case({
        "id": "TC-PLT-HARNESS-ROOT-SYMLINK-0001",
        "kind": "platform",
        "uart": "pl011",
        "profiles": ["w64"],
        "source": "unused.tc",
        "spec": "selftest only",
        "expect": {
            "exit": 0, "trap": None, "artifacts": ["artifact.bin"],
        },
    })
    with tempfile.TemporaryDirectory(prefix="tc-root-symlink-") as tmp:
        outside = os.path.join(tmp, "outside")
        os.mkdir(outside)
        secret = b"outside the original work directory"
        with open(os.path.join(outside, "artifact.bin"), "wb") as handle:
            handle.write(secret)
        original_mkdtemp = runner.tempfile.mkdtemp
        created = []
        moved_roots = []

        def isolated_mkdtemp(prefix):
            path = original_mkdtemp(prefix=prefix, dir=tmp)
            created.append(path)
            return path

        class Adapter:
            def platform(self, case):
                workdir = case["_harness"]["workdir"]
                moved = workdir + ".moved"
                os.rename(workdir, moved)
                moved_roots.append(moved)
                os.symlink(outside, workdir)
                return {
                    "exit": 0, "trap": None,
                    "artifacts": ["artifact.bin"],
                }

        runner.tempfile.mkdtemp = isolated_mkdtemp
        try:
            report = _expect_status(case, Adapter(), "fail", timeout=2.0)
        finally:
            runner.tempfile.mkdtemp = original_mkdtemp
        if "artifact.bin" not in report["details"].get("reason", ""):
            raise AssertionError(f"symlink root artifact was accepted: {report!r}")
        if any(os.path.lexists(path) for path in moved_roots):
            raise AssertionError("renamed original work directory was not cleaned")
        if len(created) != 1 or not os.path.islink(created[0]):
            raise AssertionError("cleanup removed or replaced the non-original root entry")
        if os.readlink(created[0]) != outside:
            raise AssertionError("replacement root symlink identity changed")
        with open(os.path.join(outside, "artifact.bin"), "rb") as handle:
            if handle.read() != secret:
                raise AssertionError("cleanup followed the replacement root symlink")


@scenario
def tool_repeat_deep_copies_expect_and_tool():
    case = case_schema.validate_case({
        "id": "TC-TOOL-HARNESS-DEEP-COPY-0001",
        "profiles": ["w64"],
        "spec": "selftest only",
        "tool": {"argv": ["tc-vm"], "repeat": 2},
        "expect": {"exit": 0, "stdout_hex": "", "stderr_hex": ""},
    })
    with tempfile.TemporaryDirectory(prefix="tc-repeat-copy-") as tmp:
        log_path = os.path.join(tmp, "expectations.txt")

        class Adapter:
            def tool(self, case):
                expected_exit = case["expect"]["exit"]
                with open(log_path, "a", encoding="utf-8") as handle:
                    handle.write(f"{expected_exit}\n")
                case["expect"]["exit"] = 7
                case["tool"]["argv"].append("mutated")
                return {
                    "exit": expected_exit, "stdout_hex": "", "stderr_hex": "",
                }

        _expect_status(case, Adapter(), "pass")
        with open(log_path, "r", encoding="utf-8") as handle:
            seen = [int(line) for line in handle]
    if seen != [0, 0]:
        raise AssertionError(f"repeat expectations were shared: {seen!r}")
    if case["expect"]["exit"] != 0 or case["tool"]["argv"] != ["tc-vm"]:
        raise AssertionError("adapter mutated the original case")


@scenario
def tool_cwd_and_cleanup_survive_parent_directory_rename():
    case = case_schema.validate_case({
        "id": "TC-TOOL-HARNESS-CWD-RENAME-0001",
        "profiles": ["w64"],
        "spec": "selftest only",
        "tool": {"argv": ["tc-vm"], "repeat": 2},
        "expect": {"exit": 0, "stdout_hex": "", "stderr_hex": ""},
    })
    with tempfile.TemporaryDirectory(prefix="tc-cwd-rename-") as tmp:
        original_mkdtemp = runner.tempfile.mkdtemp
        created = []

        def isolated_mkdtemp(prefix):
            path = original_mkdtemp(prefix=prefix, dir=tmp)
            created.append(path)
            return path

        class Adapter:
            def tool(self, case):
                parent = os.path.dirname(case["_harness"]["workdir"])
                if os.path.exists(parent):
                    os.rename(parent, parent + ".moved")
                return {"exit": 0, "stdout_hex": "", "stderr_hex": ""}

        runner.tempfile.mkdtemp = isolated_mkdtemp
        try:
            report = _expect_status(case, Adapter(), "pass", timeout=2.0)
            if "worker crashed" in report["details"].get("reason", ""):
                raise AssertionError(f"cwd restoration failed: {report!r}")
            if len(created) != 1 or os.path.lexists(created[0]):
                raise AssertionError("renamed work directory was not cleaned")
            if os.path.lexists(created[0] + ".moved"):
                raise AssertionError("renamed work directory entry was not cleaned")
            if os.listdir(tmp):
                raise AssertionError("renamed temporary parent retained case files")
        finally:
            runner.tempfile.mkdtemp = original_mkdtemp


def _tool_artifact_case(case_id):
    return case_schema.validate_case({
        "id": case_id,
        "profiles": ["w64"],
        "spec": "selftest only",
        "tool": {"argv": ["tc-vm"], "repeat": 2},
        "expect": {"exit": 0, "artifacts": ["artifact.bin"]},
    })


@scenario
def tool_decider_passes_and_fails():
    case = case_schema.validate_case({
        "id": "TC-TOOL-HARNESS-0001",
        "profiles": ["w64"],
        "spec": "selftest only",
        "tool": {"argv": ["tc-vm"]},
        "expect": {"exit": 0, "stdout_hex": "", "stderr_hex": ""},
    })
    good = lambda c, a: {"exit": 0, "stdout_hex": "", "stderr_hex": ""}
    _expect_status(case, good, "pass")
    _expect_status(case, lambda c, a: {"exit": 7, "stdout_hex": "", "stderr_hex": ""}, "fail")


@scenario
def tool_repeat_rejects_stale_expected_artifact():
    case = _tool_artifact_case("TC-TOOL-HARNESS-0002")

    class ArtifactAdapter:
        def __init__(self, write_runs):
            self.write_runs = write_runs
            self.calls = 0

        def tool(self, case):
            self.calls += 1
            if self.calls in self.write_runs:
                path = os.path.join(
                    case["_harness"]["workdir"], "artifact.bin"
                )
                with open(path, "wb") as handle:
                    handle.write(b"current run")
            return {"exit": 0, "stdout_hex": "", "stderr_hex": "",
                    "artifacts": []}

    _expect_status(case, ArtifactAdapter({1, 2}), "pass")
    report = _expect_status(case, ArtifactAdapter({1}), "fail")
    if "artifact.bin" not in report["details"].get("reason", ""):
        raise AssertionError(f"stale artifact was not rejected: {report!r}")


@scenario
def tool_artifact_rejects_symlink_escape():
    case = _tool_artifact_case("TC-TOOL-HARNESS-0003")

    class SymlinkAdapter:
        def tool(self, case):
            workdir = case["_harness"]["workdir"]
            outside = os.path.join(os.path.dirname(workdir), "outside.bin")
            with open(outside, "wb") as handle:
                handle.write(b"outside the repeat work directory")
            os.symlink(
                "../outside.bin", os.path.join(workdir, "artifact.bin")
            )
            return {"exit": 0, "stdout_hex": "", "stderr_hex": "",
                    "artifacts": ["artifact.bin"]}

    report = _expect_status(case, SymlinkAdapter(), "fail")
    reason = report["details"].get("reason", "")
    if "safely open" not in reason and "must not contain" not in reason:
        raise AssertionError(f"symlink escape was not rejected: {report!r}")


@scenario
def tool_artifact_rejects_symlink_swap_before_open():
    case = _tool_artifact_case("TC-TOOL-HARNESS-0004")
    with tempfile.TemporaryDirectory(prefix="tc-artifact-race-") as tmp:
        workdir = os.path.join(tmp, "workdir")
        os.mkdir(workdir)
        outside = os.path.join(tmp, "outside.bin")
        with open(outside, "wb") as handle:
            handle.write(b"outside the repeat work directory")
        case["_harness"] = {"workdir": workdir}

        class RaceAdapter:
            def tool(self, case):
                path = os.path.join(
                    case["_harness"]["workdir"], "artifact.bin"
                )
                with open(path, "wb") as handle:
                    handle.write(b"inside the repeat work directory")
                return {"exit": 0, "stdout_hex": "", "stderr_hex": "",
                        "artifacts": ["artifact.bin"]}

        original_open = deciders.os.open

        def swap_before_final_open(path, flags, mode=0o777, *, dir_fd=None):
            if path == "artifact.bin" and dir_fd is not None:
                os.unlink(path, dir_fd=dir_fd)
                os.symlink(outside, path, dir_fd=dir_fd)
            return original_open(path, flags, mode, dir_fd=dir_fd)

        deciders.os.open = swap_before_final_open
        try:
            decision = deciders.decide_tool(case, RaceAdapter())
        finally:
            deciders.os.open = original_open
        if decision.status != "fail":
            raise AssertionError(f"symlink swap was accepted: {decision!r}")


@scenario
def tool_artifact_rejects_workdir_symlink_swap():
    case = _tool_artifact_case("TC-TOOL-HARNESS-0005")
    with tempfile.TemporaryDirectory(prefix="tc-artifact-root-race-") as tmp:
        workdir = os.path.join(tmp, "workdir")
        outside = os.path.join(tmp, "outside")
        os.mkdir(workdir)
        os.mkdir(outside)
        with open(os.path.join(outside, "artifact.bin"), "wb") as handle:
            handle.write(b"outside the original work directory")
        case["_harness"] = {"workdir": workdir}

        class RootSwapAdapter:
            def tool(self, case):
                path = case["_harness"]["workdir"]
                os.rename(path, path + ".moved")
                os.symlink(outside, path)
                return {"exit": 0, "stdout_hex": "", "stderr_hex": "",
                        "artifacts": ["artifact.bin"]}

        decision = deciders.decide_tool(case, RootSwapAdapter())
        if decision.status != "fail":
            raise AssertionError(f"workdir symlink swap was accepted: {decision!r}")


@scenario
def property_decider_passes_and_fails():
    case = case_schema.validate_case({
        "id": "TC-FZ-HARNESS-0001",
        "profiles": ["w64"],
        "spec": "selftest only",
        "property": {"name": "selftest"},
        "expect": {"counterexamples": "empty"},
    })
    _expect_status(case, lambda c, a: [], "pass")
    _expect_status(case, lambda c, a: [{"input": 1}], "fail")


@scenario
def property_shard_schema_validation():
    base = {
        "id": "TC-FZ-HARNESS-SHARD",
        "profiles": ["w64"],
        "spec": "selftest only",
        "property": {"name": "lex_random", "trials": 25, "seed": 1,
                     "shard_index": 7, "shard_count": 8},
        "expect": {"counterexamples": "empty"},
    }
    case_schema.validate_case(base)
    invalid = [
        ("shard_count", {"shard_index": 0},
         "shard_index and shard_count must appear together"),
        ("shard_index", {"shard_count": 8},
         "shard_index and shard_count must appear together"),
        (None, {"shard_index": 0, "shard_count": 0}, "positive integer"),
        (None, {"shard_index": -1, "shard_count": 8}, "nonnegative integer"),
        (None, {"shard_index": 8, "shard_count": 8}, "less than shard_count"),
        (None, {"shard_index": True, "shard_count": 8}, "nonnegative integer"),
        (None, {"shard_index": 0, "shard_count": True}, "positive integer"),
    ]
    for remove, patch, needle in invalid:
        data = copy.deepcopy(base)
        if remove is not None:
            data["property"].pop(remove)
        data["property"].update(patch)
        try:
            case_schema.validate_case(data)
        except case_schema.SchemaError as exc:
            if needle not in str(exc):
                raise AssertionError(f"expected {needle!r} in error, got {exc}")
            continue
        raise AssertionError(f"schema accepted invalid shard metadata: {patch}")


@scenario
def missing_include_and_link_paths_are_rejected():
    with tempfile.TemporaryDirectory(prefix="tc-paths-") as tmp:
        include_root = os.path.join(tmp, "include-root")
        os.makedirs(include_root)
        source = os.path.join(include_root, "main.tc")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write("#program\n")
        include_case = os.path.join(include_root, "case.yaml")
        with open(include_case, "w", encoding="utf-8") as handle:
            handle.write(
                "id: TC-SEM-INCLUDE-0001\n"
                "profiles: [w64]\n"
                "source: main.tc\n"
                "include_roots: [missing-dir]\n"
                "spec: selftest only\n"
                "expect:\n"
                "  stage: SEM\n"
                "  code: TC_CE_BITCAST_WIDTH\n"
                "  primary: {file: main.tc, line: 1, column: 1}\n"
                "  related: []\n"
                "  diagnostics: exactly-one\n"
            )
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = runner.main([include_root])
        if code != 2 or "include_roots" not in err.getvalue():
            raise AssertionError(f"missing include root not rejected: {code}, {err.getvalue()!r}")

    with tempfile.TemporaryDirectory(prefix="tc-link-") as tmp:
        source = os.path.join(tmp, "main.tc")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write("#program\n")
        with open(os.path.join(tmp, "case.yaml"), "w", encoding="utf-8") as handle:
            handle.write(
                "id: TC-PLT-LINK-0001\n"
                "profiles: [w64]\n"
                "source: main.tc\n"
                "link: missing.ld\n"
                "spec: selftest only\n"
                "expect:\n"
                "  stdout_hex: \"\"\n"
                "  trap: null\n"
                "  exit: 0\n"
            )
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = runner.main([tmp])
        if code != 2 or "link" not in err.getvalue():
            raise AssertionError(f"missing link not rejected: {code}, {err.getvalue()!r}")


@scenario
def frozen_diagnostic_table_counts():
    if len(diag_codes.DIAGNOSTIC_CODES) != 80:
        raise AssertionError("diagnostic table is not 80 codes")
    if len(diag_codes.CE_CODES) != 65 or len(diag_codes.RE_CODES) != 15:
        raise AssertionError("diagnostic table is not 65 CE + 15 RE")
    if len(diag_codes.IMPORT_CODES) != 5:
        raise AssertionError("IMPORT code set is not 5 codes")


def main():
    passed = 0
    failed = 0
    skipped = 0
    for name, function in SCENARIOS:
        try:
            result = function()
        except Exception as exc:
            failed += 1
            print(f"FAIL {name}: {type(exc).__name__}: {exc}")
        else:
            if result == "skip":
                skipped += 1
                print(f"SKIP {name}")
            else:
                passed += 1
                print(f"PASS {name}")
    print(
        f"selftest: {passed} passed, {failed} failed, {skipped} skipped, "
        f"{passed + failed + skipped} scenarios"
    )
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
