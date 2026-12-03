"""Runner and execution control for the TC 0.0.46 test harness.

The runner discovers YAML cases, validates them, and executes one decider per
case in a forked worker.  The worker runs with a fixed environment and an
isolated temporary working directory; the parent enforces a hard timeout and
kills the worker on expiry.  Any crash, exception, timeout or malformed
adapter result is a failure.
"""

import argparse
import concurrent.futures
import copy
import fnmatch
import importlib
import importlib.util
import json
import math
import multiprocessing
import os
import select
import signal
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from collections import namedtuple

try:
    from . import case_schema, deciders
    from .deciders import DecisionRecord, STATUSES
except ImportError:  # script execution
    import case_schema
    import deciders
    from deciders import DecisionRecord, STATUSES

DEFAULT_TIMEOUT_S = 10.0
CAPTURE_LIMIT = 8192
MAX_FRAME_BYTES = 1024 * 1024
TERM_GRACE_S = 0.1
PROCESS_POLL_S = 0.05
CLEANUP_POLL_S = 0.02
MAX_POLL_MS = 2_147_483_647
MAX_JOIN_S = 1.0
CLEANUP_TIMEOUT_S = 2.0
CLEANUP_KILL_GRACE_S = 0.25
_PARALLEL_ADAPTER = None
_MACOS_PROC_BINDING = None
_MACOS_PROC_LOCK = threading.Lock()
_ProcessInfo = namedtuple("_ProcessInfo", "ppid pgid identity state", defaults=[None])
_DIRECTORY_FLAGS = (
    os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | os.O_NOFOLLOW |
    getattr(os, "O_CLOEXEC", 0)
)
_PARENT_DIRECTORY_FLAGS = (
    os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) |
    getattr(os, "O_CLOEXEC", 0)
)


# --------------------------------------------------------------------------
# Public execution API


def _validate_timeout(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("timeout must be a positive finite number")
    try:
        timeout = float(value)
    except (OverflowError, ValueError) as exc:
        raise ValueError("timeout must be a positive finite number") from exc
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be a positive finite number")
    return timeout


def execute_case(case, adapter, default_timeout=DEFAULT_TIMEOUT_S,
                 suite_root=None, case_file=None):
    """Execute one validated case and return a JSON-able report dict."""
    timeout = _validate_timeout(case.get("timeout_s", default_timeout))
    workdir = tempfile.mkdtemp(prefix="tc-harness-")
    workdir_fd = parent_fd = None
    try:
        # Keep the original directory identities across fork.  Paths are only
        # hints to the adapter; validation and cleanup use these descriptors.
        workdir_fd = os.open(workdir, _DIRECTORY_FLAGS)
        parent_fd = os.open(
            os.path.dirname(workdir), _PARENT_DIRECTORY_FLAGS
        )
        prepared = _prepare_case(case, workdir, suite_root, case_file, timeout)
        prepared["_harness"]["workdir_fd"] = workdir_fd
        if adapter is None:
            decision = DecisionRecord(
                "not_implemented", {"reason": "no adapter configured"}
            )
            return _report(case, decision)
        payload = _execute_in_worker(prepared, adapter, timeout)
        return _report(case, _payload_decision(payload))
    finally:
        _cleanup_workdir(workdir, workdir_fd, parent_fd)
        for descriptor in (workdir_fd, parent_fd):
            if descriptor is not None:
                try:
                    os.close(descriptor)
                except OSError:
                    pass


def _cleanup_workdir(workdir, root_fd, parent_fd):
    """Remove only the original temporary directory, never a path replacement."""
    try:
        opened_root = root_fd is None
        if opened_root:
            if not stat.S_ISDIR(os.lstat(workdir).st_mode):
                return
            root_fd = os.open(workdir, _DIRECTORY_FLAGS)
        try:
            identity = os.fstat(root_fd)
            _clear_directory(root_fd)
            opened_parent = parent_fd is None
            if opened_parent:
                parent_fd = os.open(
                    os.path.dirname(workdir), _PARENT_DIRECTORY_FLAGS
                )
            try:
                _remove_original_root(
                    parent_fd, os.path.basename(workdir), identity
                )
            finally:
                if opened_parent:
                    os.close(parent_fd)
        finally:
            if opened_root:
                os.close(root_fd)
    except OSError:
        # Cleanup is best effort, but every operation above is fd-relative and
        # refuses symlinks so a replacement path cannot redirect deletion.
        pass


def _clear_directory(directory_fd):
    for name in os.listdir(directory_fd):
        try:
            mode = os.stat(
                name, dir_fd=directory_fd, follow_symlinks=False
            ).st_mode
        except FileNotFoundError:
            continue
        if stat.S_ISDIR(mode):
            child_fd = os.open(name, _DIRECTORY_FLAGS, dir_fd=directory_fd)
            try:
                _clear_directory(child_fd)
            finally:
                os.close(child_fd)
            os.rmdir(name, dir_fd=directory_fd)
        else:
            os.unlink(name, dir_fd=directory_fd)


def _remove_original_root(parent_fd, basename, identity):
    def matches(name):
        try:
            current = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            return False
        return (current.st_dev, current.st_ino) == (
            identity.st_dev, identity.st_ino
        )

    if matches(basename):
        _remove_original_entry(parent_fd, basename, identity)
        return
    # An adapter may rename the root before exiting.  Its descriptor still
    # identifies the one directory this case owns, even if its name changed.
    for name in sorted(os.listdir(parent_fd)):
        if matches(name):
            _remove_original_entry(parent_fd, name, identity)


def _remove_original_entry(parent_fd, name, identity):
    child_fd = os.open(name, _DIRECTORY_FLAGS, dir_fd=parent_fd)
    try:
        current = os.fstat(child_fd)
        if (current.st_dev, current.st_ino) != (
            identity.st_dev, identity.st_ino
        ):
            return
        _clear_directory(child_fd)
    finally:
        os.close(child_fd)
    os.rmdir(name, dir_fd=parent_fd)


def _report(case, decision):
    return {
        "id": case["id"],
        "kind": case["kind"],
        "status": decision.status,
        "details": decision.details,
    }


def _init_parallel_worker(adapter):
    global _PARALLEL_ADAPTER
    _PARALLEL_ADAPTER = adapter


def _parallel_case(task):
    case, default_timeout, suite_root, case_file = task
    try:
        return execute_case(
            case, _PARALLEL_ADAPTER,
            default_timeout=default_timeout,
            suite_root=suite_root,
            case_file=case_file,
        )
    except Exception as exc:
        return {
            "id": case["id"], "kind": case["kind"], "status": "fail",
            "details": {
                "reason": f"harness exception: {type(exc).__name__}: {exc}"
            },
        }


def _payload_decision(payload):
    if not isinstance(payload, dict):
        return DecisionRecord("fail", {"reason": "worker returned no result"})
    if "exception" in payload:
        return DecisionRecord(
            "fail",
            {
                "reason": f"worker crashed: {payload['exception']}",
                "traceback": payload.get("traceback", ""),
            },
        )
    raw = payload.get("decision")
    if not isinstance(raw, dict) or raw.get("status") not in STATUSES:
        return DecisionRecord(
            "fail", {"reason": "worker returned a malformed decision record"}
        )
    details = raw.get("details")
    if not isinstance(details, dict):
        return DecisionRecord(
            "fail", {"reason": "worker returned malformed decision details"}
        )
    if payload.get("captured_stdout"):
        details["captured_stdout"] = payload["captured_stdout"]
    if payload.get("captured_stderr"):
        details["captured_stderr"] = payload["captured_stderr"]
    return DecisionRecord(raw["status"], details)


def _prepare_case(case, workdir, suite_root, case_file, timeout):
    prepared = copy.deepcopy(case)
    origin = case.get("_origin")
    case_dir = os.path.dirname(origin) if origin else (suite_root or os.getcwd())
    harness = {
        "suite_root": suite_root,
        "case_file": case_file or origin,
        "workdir": workdir,
        "timeout_s": timeout,
    }
    if "source" in case:
        harness["source_path"] = case_schema.resolve_relative(
            case["source"], case_dir, suite_root
        )
    if case.get("include_roots"):
        harness["include_roots"] = [
            case_schema.resolve_relative(root, case_dir, suite_root)
            for root in case["include_roots"]
        ]
    if "link" in case:
        harness["link_path"] = case_schema.resolve_relative(
            case["link"], case_dir, suite_root
        )
    if "run" in case:
        harness["stdin_hex"] = case["run"].get("stdin_hex", "")
    if "tool" in case:
        harness["stdin_hex"] = case["tool"].get("stdin_hex", "")
    prepared["_harness"] = harness
    return prepared


def _execute_in_worker(prepared, adapter, timeout):
    timeout = _validate_timeout(timeout)
    context = _fork_context()
    parent_conn, child_conn = context.Pipe(duplex=False)
    ready_parent, ready_child = context.Pipe(duplex=False)
    exit_read, exit_write = context.Pipe(duplex=False)
    process = context.Process(
        target=_worker_entry,
        args=(child_conn, ready_child, exit_read, exit_write, prepared, adapter),
    )
    tracker = None
    try:
        process.start()
        tracker = _ProcessTracker(process.pid)
    except BaseException:
        parent_conn.close()
        child_conn.close()
        ready_parent.close()
        ready_child.close()
        exit_read.close()
        exit_write.close()
        _terminate(process, tracker)
        raise
    child_conn.close()
    ready_child.close()
    exit_read.close()
    deadline = time.monotonic() + timeout
    normal_exit = False
    result = None
    try:
        try:
            # The child calls setsid() before this acknowledgement.  Descendant
            # identities are sampled independently of process-group membership.
            _read_exact(ready_parent.fileno(), 1, deadline)
            payload = _recv_frame(parent_conn, deadline)
        except TimeoutError:
            result = _failure_decision(
                f"case timed out after {timeout:g}s", timeout_s=timeout
            )
        except (EOFError, OSError):
            result = _failure_decision(_crash_reason(process))
        except Exception as exc:
            result = _failure_decision(f"worker returned a malformed frame: {exc}")
        else:
            try:
                tracker.remember()
                try:
                    os.write(exit_write.fileno(), b"X")
                except OSError:
                    pass
                finally:
                    exit_write.close()
                while process.is_alive():
                    process.join(min(_remaining(deadline), MAX_JOIN_S))
            except TimeoutError:
                result = _failure_decision(
                    f"case timed out after {timeout:g}s", timeout_s=timeout
                )
            else:
                tracker.mark_reaped()
                if process.exitcode != 0:
                    reason = _exit_reason(process)
                    result = _failure_decision(
                        f"{reason} after sending a decision record"
                    )
                else:
                    normal_exit = True
                    result = payload
    finally:
        parent_conn.close()
        ready_parent.close()
        exit_write.close()
        cleanup_error = _terminate(process, tracker, normal=normal_exit)
    return _with_cleanup_result(result, cleanup_error)


def _failure_decision(reason, **details):
    return {"decision": {"status": "fail", "details": {"reason": reason, **details}}}


def _with_cleanup_result(result, cleanup_error):
    if cleanup_error is None:
        return result
    if result is not None and result.get("decision", {}).get("status") == "fail":
        result["decision"]["details"]["cleanup_error"] = cleanup_error
        return result
    return _failure_decision("worker cleanup failed", cleanup_error=cleanup_error)


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    return remaining


def _reject_json_constant(value):
    raise ValueError(f"invalid JSON constant {value}")


def _recv_frame(connection, deadline, *, clock=None, poller_factory=None):
    """Read one bounded UTF-8 JSON frame without running arbitrary reducers."""
    descriptor = connection.fileno()
    clock = clock or time.monotonic
    options = {"clock": clock, "poller_factory": poller_factory}
    if deadline - clock() <= 0:
        raise TimeoutError
    header = _read_exact(descriptor, 4, deadline, **options)
    length = struct.unpack("!I", header)[0]
    if length <= 0 or length > MAX_FRAME_BYTES:
        raise ValueError(f"invalid worker frame length {length}")
    if deadline - clock() <= 0:
        raise TimeoutError
    data = _read_exact(descriptor, length, deadline, **options)
    if deadline - clock() <= 0:
        raise TimeoutError
    payload = json.loads(
        data.decode("utf-8"), parse_constant=_reject_json_constant
    )
    _remaining(deadline)
    return payload


def _send_frame(connection, payload):
    """Write the same bounded JSON format consumed by the parent."""
    data = json.dumps(
        payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")
    if len(data) <= 0 or len(data) > MAX_FRAME_BYTES:
        raise ValueError(f"invalid worker frame length {len(data)}")
    descriptor = connection.fileno()
    frame = memoryview(struct.pack("!I", len(data)) + data)
    while frame:
        written = os.write(descriptor, frame)
        if written <= 0:
            raise OSError("worker frame write made no progress")
        frame = frame[written:]


def _read_exact(descriptor, length, deadline, *, clock=None, poller_factory=None):
    clock = clock or time.monotonic
    poller = (poller_factory or select.poll)()
    poller.register(descriptor, select.POLLIN)
    chunks = bytearray()
    while len(chunks) < length:
        remaining = deadline - clock()
        if remaining <= 0:
            raise TimeoutError
        # poll(2) accepts a C int milliseconds count.  Recheck the deadline
        # after each bounded wait so large finite case timeouts remain valid.
        if remaining >= MAX_POLL_MS / 1000:
            timeout_ms = MAX_POLL_MS
        else:
            timeout_ms = max(1, math.ceil(remaining * 1000))
        if not poller.poll(timeout_ms):
            raise TimeoutError
        chunk = os.read(descriptor, min(65536, length - len(chunks)))
        if not chunk:
            raise EOFError
        chunks.extend(chunk)
    if deadline - clock() <= 0:
        raise TimeoutError
    return bytes(chunks)


def _fork_context():
    try:
        return multiprocessing.get_context("fork")
    except ValueError as exc:
        raise RuntimeError(
            "hard per-case timeout requires a platform with fork()"
        ) from exc


def _process_table_ps():
    """Portable fallback when no native process snapshot is available."""
    try:
        result = subprocess.run(
            ["ps", "-axo", "pid=,ppid=,pgid=,stat=,lstart="],
            capture_output=True, text=True, check=False, timeout=2.0,
            env={**os.environ, "LC_ALL": "C"},
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if result.returncode != 0:
        return {}
    table = {}
    for line in result.stdout.splitlines():
        fields = line.split(None, 8)
        if len(fields) != 9:
            continue
        try:
            pid, ppid = int(fields[0]), int(fields[1])
            pgid = int(fields[2])
        except ValueError:
            continue
        if pid > 0:
            table[pid] = _ProcessInfo(
                ppid, pgid, " ".join(fields[4:]), fields[3]
            )
    return table


def _process_table_linux():
    """Read process relationships directly from procfs."""
    table = {}
    try:
        entries = os.scandir("/proc")
    except OSError:
        return {}
    with entries:
        for entry in entries:
            if not entry.name.isdigit():
                continue
            try:
                with open(os.path.join(entry.path, "stat"), "r",
                          encoding="ascii") as handle:
                    data = handle.read()
            except OSError:
                continue
            # The command name is parenthesized and may contain spaces or ')'.
            # Fields after the final ')' start with state (field 3).
            close = data.rfind(")")
            if close < 0:
                continue
            fields = data[close + 2:].split()
            if len(fields) < 20:
                continue
            try:
                pid = int(entry.name)
                ppid = int(fields[1])
                pgid = int(fields[2])
            except ValueError:
                continue
            table[pid] = _ProcessInfo(ppid, pgid, fields[19], fields[0])
    return table


def _macos_proc_binding():
    """Load and configure libproc once per harness process."""
    global _MACOS_PROC_BINDING
    if _MACOS_PROC_BINDING is None:
        with _MACOS_PROC_LOCK:
            if _MACOS_PROC_BINDING is None:
                _MACOS_PROC_BINDING = _load_macos_proc_binding()
    return _MACOS_PROC_BINDING


def _load_macos_proc_binding():
    import ctypes
    import ctypes.util

    class ProcBsdInfo(ctypes.Structure):
        _fields_ = [
            ("pbi_flags", ctypes.c_uint32),
            ("pbi_status", ctypes.c_uint32),
            ("pbi_xstatus", ctypes.c_uint32),
            ("pbi_pid", ctypes.c_uint32),
            ("pbi_ppid", ctypes.c_uint32),
            ("pbi_uid", ctypes.c_uint32),
            ("pbi_gid", ctypes.c_uint32),
            ("pbi_ruid", ctypes.c_uint32),
            ("pbi_rgid", ctypes.c_uint32),
            ("pbi_svuid", ctypes.c_uint32),
            ("pbi_svgid", ctypes.c_uint32),
            ("rfu_1", ctypes.c_uint32),
            ("pbi_comm", ctypes.c_char * 16),
            ("pbi_name", ctypes.c_char * 32),
            ("pbi_nfiles", ctypes.c_uint32),
            ("pbi_pgid", ctypes.c_uint32),
            ("pbi_pjobc", ctypes.c_uint32),
            ("e_tdev", ctypes.c_uint32),
            ("e_tpgid", ctypes.c_uint32),
            ("pbi_nice", ctypes.c_int32),
            ("pbi_start_tvsec", ctypes.c_uint64),
            ("pbi_start_tvusec", ctypes.c_uint64),
        ]

    try:
        library = ctypes.util.find_library("proc") or "/usr/lib/libproc.dylib"
        libproc = ctypes.CDLL(library, use_errno=True)
    except OSError:
        return {}
    libproc.proc_listpids.argtypes = [
        ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_int,
    ]
    libproc.proc_listpids.restype = ctypes.c_int
    libproc.proc_pidinfo.argtypes = [
        ctypes.c_int, ctypes.c_int, ctypes.c_uint64,
        ctypes.c_void_p, ctypes.c_int,
    ]
    libproc.proc_pidinfo.restype = ctypes.c_int
    return libproc, ProcBsdInfo, ctypes.sizeof(ProcBsdInfo), ctypes


def _process_table_macos():
    """Read process relationships through cached libproc bindings."""
    binding = _macos_proc_binding()
    if binding is None:
        return {}
    libproc, ProcBsdInfo, size, ctypes = binding
    capacity = 4096
    while True:
        buffer = (ctypes.c_uint32 * capacity)()
        count = libproc.proc_listpids(1, 0, buffer, ctypes.sizeof(buffer))
        if count <= 0:
            return {}
        if count < capacity:
            break
        capacity *= 2
        if capacity > 1024 * 1024:
            return {}

    table = {}
    for pid in buffer[:count]:
        info = ProcBsdInfo()
        if libproc.proc_pidinfo(pid, 3, 0, ctypes.byref(info), size) != size:
            continue
        if info.pbi_status == 5:  # SZOMB
            state = "Z"
        elif info.pbi_status == 4:  # SSTOP
            state = "T"
        else:
            state = "R"
        identity = f"{info.pbi_start_tvsec}:{info.pbi_start_tvusec}"
        table[pid] = _ProcessInfo(info.pbi_ppid, info.pbi_pgid, identity, state)
    return table


def _process_table():
    """Return pid -> parent/group/start identity and state for cleanup."""
    if sys.platform.startswith("linux"):
        table = _process_table_linux()
    elif sys.platform == "darwin":
        table = _process_table_macos()
    else:
        table = {}
    if table and os.getpid() in table:
        return table
    return _process_table_ps()


class _ProcessTracker:
    """Remember worker descendants and revalidate identity before signalling."""

    def __init__(self, root_pid):
        self.root_pid = root_pid
        self._known = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._root_reaped = False
        self.remember()
        self._thread = threading.Thread(
            target=self._watch, name="tc-harness-descendants", daemon=True
        )
        self._thread.start()

    def _watch(self):
        while not self._stop.wait(PROCESS_POLL_S):
            self.remember()

    def remember(self):
        table = _process_table()
        children = {}
        for pid, info in table.items():
            children.setdefault(info.ppid, []).append(pid)
        with self._lock:
            roots = [] if self._root_reaped else [self.root_pid]
            roots.extend(
                pid for pid, identity in self._known.items()
                if pid in table and table[pid].identity == identity
            )
            track_group = not self._root_reaped
        pending = list(roots)
        visited = set()
        discovered = {}
        while pending:
            parent = pending.pop()
            if parent in visited:
                continue
            visited.add(parent)
            for pid in children.get(parent, []):
                if pid == self.root_pid or pid in visited:
                    continue
                discovered[pid] = table[pid].identity
                pending.append(pid)
        if track_group:
            # Group membership still proves ancestry after the leader exits or
            # a child is reparented.  The unreaped worker pid cannot be reused.
            for pid, info in table.items():
                if pid != self.root_pid and info.pgid == self.root_pid:
                    discovered[pid] = info.identity
        with self._lock:
            for pid, identity in discovered.items():
                self._known.setdefault(pid, identity)

    def identities(self):
        with self._lock:
            return dict(self._known)

    def mark_reaped(self):
        with self._lock:
            self._root_reaped = True

    def stop(self, timeout=None):
        self._stop.set()
        self._thread.join(timeout)
        return not self._thread.is_alive()


def _signal_descendants(tracker, sig):
    table = _process_table()
    for pid, identity in sorted(tracker.identities().items()):
        current = table.get(pid)
        if current is None or current.identity != identity:
            continue
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError):
            pass


def _wait_for_stop(pids, timeout=TERM_GRACE_S, deadline=None):
    pending = {pid for pid in pids if pid > 0}
    if deadline is None:
        deadline = time.monotonic() + timeout
    while pending:
        table = _process_table()
        for pid in list(pending):
            info = table.get(pid)
            if (info is None or info.state is None or
                    info.state.startswith(("T", "Z"))):
                pending.discard(pid)
        remaining = deadline - time.monotonic()
        if not pending or remaining <= 0:
            return not pending
        time.sleep(min(CLEANUP_POLL_S, remaining))
    return True


def _quiesce_process_tree(process, tracker, deadline=None):
    """Freeze the worker and known descendants before the final snapshot."""
    if deadline is None:
        deadline = time.monotonic() + CLEANUP_TIMEOUT_S
    if process.is_alive():
        try:
            os.kill(process.pid, signal.SIGSTOP)
        except ProcessLookupError:
            pass
        if not _wait_for_stop([process.pid], deadline=deadline):
            return False
    tracker.remember()
    # A descendant may have forked before its stop was delivered.  Stop any
    # newly discovered children and resample until the tree is quiescent.
    for _ in range(3):
        if time.monotonic() >= deadline:
            return False
        known = set(tracker.identities())
        _signal_descendants(tracker, signal.SIGSTOP)
        if not _wait_for_stop(known, deadline=deadline):
            return False
        tracker.remember()
        if set(tracker.identities()) == known:
            break
    return time.monotonic() < deadline


def _has_live_descendants(tracker):
    table = _process_table()
    if not table:
        # Fail closed: without a process snapshot, use the full cleanup path.
        return True
    for pid, identity in tracker.identities().items():
        current = table.get(pid)
        if current is not None and current.identity == identity:
            return True
    return False


def _terminate(process, tracker=None, normal=False, timeout=CLEANUP_TIMEOUT_S):
    """Stop and reap the worker tree within an independent cleanup budget."""
    if tracker is None:
        tracker = _ProcessTracker(process.pid)
    started = time.monotonic()
    deadline = started + max(0.0, timeout)
    quiesce_deadline = deadline - min(CLEANUP_KILL_GRACE_S, max(0.0, timeout))
    error = None
    try:
        clean_normal_exit = normal and process.exitcode == 0
        if clean_normal_exit:
            # Resample known live descendants before stopping the watcher, so a
            # grandchild forked after the worker sent its result is discovered.
            tracker.remember()
            clean_normal_exit = not _has_live_descendants(tracker)
        if not clean_normal_exit:
            if not _quiesce_process_tree(process, tracker, quiesce_deadline):
                error = "cleanup deadline exceeded while quiescing the process tree"
            _signal_descendants(tracker, signal.SIGKILL)
            if process.is_alive():
                process.kill()
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
            remaining = max(0.0, deadline - time.monotonic())
            process.join(min(remaining, MAX_JOIN_S))
            if process.is_alive():
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
                process.join(min(0.1, max(0.0, deadline - time.monotonic())))
            if process.is_alive():
                error = error or "worker did not exit within the cleanup budget"
            else:
                tracker.mark_reaped()
            tracker.remember()
            _signal_descendants(tracker, signal.SIGKILL)
            known = set(tracker.identities())
            if not _wait_for_stop(known, deadline=deadline):
                error = error or "worker descendants did not stop within the cleanup budget"
    finally:
        remaining = max(0.0, deadline - time.monotonic())
        if not tracker.stop(remaining) and error is None:
            error = "process tracker did not stop within the cleanup budget"
    return error


def _exit_reason(process):
    code = process.exitcode
    if code is None:
        return "worker crashed without a decision record"
    if code < 0:
        return f"worker killed by signal {-code}"
    return f"worker exited with status {code} without a decision record"


def _crash_reason(process):
    return _exit_reason(process)


def _worker_entry(connection, ready_connection, exit_connection, exit_write,
                  case, adapter):
    os.setsid()
    exit_write.close()
    try:
        os.write(ready_connection.fileno(), b"R")
    finally:
        ready_connection.close()
    try:
        _worker_main(connection, case, adapter)
    finally:
        # Keep the worker alive until the parent has sampled its descendants.
        # Closing the pipe on timeout/crash releases this wait with EOF.
        try:
            os.read(exit_connection.fileno(), 1)
        finally:
            exit_connection.close()


def _open_capture(name, root_fd):
    descriptor = os.open(
        name,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW |
        getattr(os, "O_CLOEXEC", 0),
        0o600, dir_fd=root_fd,
    )
    return os.fdopen(descriptor, "wb")


def _worker_main(connection, case, adapter):
    harness = case["_harness"]
    workdir = harness["workdir"]
    out_path = os.path.join(workdir, ".harness.stdout")
    err_path = os.path.join(workdir, ".harness.stderr")
    workdir_fd = harness.get("workdir_fd")
    opened_workdir = workdir_fd is None
    if opened_workdir:
        workdir_fd = os.open(workdir, _DIRECTORY_FLAGS)
    inherited_path = os.environ.get("PATH")
    payload = {}
    saved_out = saved_err = None
    try:
        os.fchdir(workdir_fd)
        os.environ.clear()
        fixed = {"LC_ALL": "C", "LANG": "C", "TZ": "UTC"}
        if inherited_path:
            fixed["PATH"] = inherited_path
        os.environ.update(fixed)
        saved_out = os.dup(1)
        saved_err = os.dup(2)
        with _open_capture(".harness.stdout", workdir_fd) as out, \
                _open_capture(".harness.stderr", workdir_fd) as err:
            os.dup2(out.fileno(), 1)
            os.dup2(err.fileno(), 2)
            try:
                decision = deciders.decide(case, adapter)
                payload["decision"] = decision.to_dict()
            except BaseException as exc:  # adapter SystemExit included
                payload["exception"] = f"{type(exc).__name__}: {exc}"
                payload["traceback"] = traceback.format_exc(limit=8)
            finally:
                sys.stdout.flush()
                sys.stderr.flush()
    except BaseException as exc:
        payload.setdefault("exception", f"{type(exc).__name__}: {exc}")
        payload.setdefault("traceback", traceback.format_exc(limit=8))
    finally:
        if saved_out is not None:
            try:
                os.dup2(saved_out, 1)
            except OSError:
                pass
            os.close(saved_out)
        if saved_err is not None:
            try:
                os.dup2(saved_err, 2)
            except OSError:
                pass
            os.close(saved_err)
        payload["captured_stdout"] = _read_capture(out_path, workdir_fd)
        payload["captured_stderr"] = _read_capture(err_path, workdir_fd)
        if opened_workdir:
            os.close(workdir_fd)
    try:
        _send_frame(connection, payload)
    except BaseException as exc:
        # A result that cannot be represented as bounded JSON is a worker
        # failure.  Send a small, plain failure record instead of its payload.
        failure = {
            "exception": f"worker result serialization failed: {type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(limit=8),
        }
        try:
            _send_frame(connection, failure)
        except BaseException:
            pass
    finally:
        connection.close()


def _read_capture(path, root_fd=None):
    try:
        if root_fd is None:
            handle = open(path, "rb")
        else:
            descriptor = os.open(
                os.path.basename(path), os.O_RDONLY | os.O_NOFOLLOW |
                getattr(os, "O_CLOEXEC", 0), dir_fd=root_fd,
            )
            handle = os.fdopen(descriptor, "rb")
        with handle:
            data = handle.read(CAPTURE_LIMIT + 1)
    except OSError:
        return ""
    truncated = len(data) > CAPTURE_LIMIT
    text = data[:CAPTURE_LIMIT].decode("utf-8", "replace")
    if truncated:
        text += "\n[harness capture truncated]"
    return text


# --------------------------------------------------------------------------
# Discovery, filtering and loading


def discover_cases(inputs):
    """Return [(absolute file, suite_root)] sorted deterministically."""
    found = {}
    for item in inputs:
        path = os.path.abspath(item)
        if os.path.isdir(path):
            root = path
            for directory, dirnames, filenames in os.walk(path):
                dirnames[:] = sorted(
                    name for name in dirnames if not name.startswith(".")
                )
                for filename in sorted(filenames):
                    if filename.startswith("."):
                        continue
                    if not filename.endswith((".yaml", ".yml")):
                        continue
                    file_path = os.path.join(directory, filename)
                    found.setdefault(file_path, root)
        elif os.path.isfile(path):
            found.setdefault(path, os.path.dirname(path))
        else:
            raise FileNotFoundError(f"case path does not exist: {item}")
    return sorted(found.items())


def _expand_profiles(case):
    """Expand plural metadata into the single-profile adapter contract."""
    if "profile" in case:
        return [case]
    profiles = case["profiles"]
    expanded = []
    for profile in profiles:
        item = copy.deepcopy(case)
        del item["profiles"]
        item["profile"] = profile
        if len(profiles) > 1:
            suffix = f"@{profile}"
            if not item["id"].endswith(suffix):
                for width in ("@w32", "@w64"):
                    position = item["id"].find(width)
                    if position < 0:
                        continue
                    tail = item["id"][position + len(width):]
                    if tail in ("", "-release", "-checked"):
                        item["id"] = item["id"][:position] + suffix + tail
                        break
                else:
                    item["id"] += suffix
        expanded.append(item)
    return expanded


def load_cases(entries):
    cases = []
    errors = []
    for path, root in entries:
        try:
            case = case_schema.parse_case_file(path)
            if "timeout_s" in case:
                _validate_timeout(case["timeout_s"])
        except (case_schema.SchemaError, ValueError) as exc:
            errors.append(f"{os.path.abspath(path)}: {exc}")
            continue
        case["_origin"] = os.path.abspath(path)
        case["_suite_root"] = root
        cases.extend(_expand_profiles(case))
    seen = {}
    for case in cases:
        previous = seen.get(case["id"])
        if previous is not None:
            errors.append(
                f"duplicate case id {case['id']!r}: {previous} and "
                f"{case['_origin']}"
            )
        else:
            seen[case["id"]] = case["_origin"]
    cases.sort(key=lambda item: (item["id"], item["_origin"]))
    return cases, errors


def filter_cases(cases, pattern):
    if not pattern:
        return cases
    wildcard = any(char in pattern for char in "*?[")
    selected = []
    for case in cases:
        if wildcard:
            match = fnmatch.fnmatchcase(case["id"], pattern)
        else:
            match = pattern in case["id"] or pattern in case["_origin"]
        if match:
            selected.append(case)
    return selected


def load_adapter(spec):
    try:
        return _load_adapter(spec)
    except (Exception, SystemExit) as exc:
        raise RuntimeError(
            f"adapter load error: {type(exc).__name__}: {exc}"
        ) from exc


def _load_adapter(spec):
    if spec is None:
        return None
    if ":" in spec and not os.path.exists(spec):
        module_part, attribute = spec.rsplit(":", 1)
        module = _load_adapter_target(module_part)
        try:
            return getattr(module, attribute)
        except AttributeError as exc:
            raise RuntimeError(
                f"adapter module has no attribute {attribute!r}"
            ) from exc
    return _load_adapter_target(spec)


def _load_adapter_target(target):
    if os.path.isfile(target):
        path = os.path.abspath(target)
        adapter_dir = os.path.dirname(path)
        if adapter_dir not in sys.path:
            sys.path.insert(0, adapter_dir)
        name = "tc_harness_adapter"
        module_spec = importlib.util.spec_from_file_location(name, path)
        if module_spec is None or module_spec.loader is None:
            raise RuntimeError(f"cannot load adapter file {target}")
        module = importlib.util.module_from_spec(module_spec)
        sys.modules[name] = module
        module_spec.loader.exec_module(module)
        return _adapter_object(module)
    try:
        module = importlib.import_module(target)
    except Exception as exc:
        raise RuntimeError(f"cannot import adapter {target!r}: {exc}") from exc
    return _adapter_object(module)


def _adapter_object(module):
    for name in ("ADAPTER", "adapter"):
        if hasattr(module, name):
            return getattr(module, name)
    return module


# --------------------------------------------------------------------------
# CLI


def build_parser():
    parser = argparse.ArgumentParser(
        prog="tc-harness",
        description="TC 0.0.46 metadata harness (standard library only)",
    )
    parser.add_argument(
        "paths", nargs="+",
        help="YAML case file(s) or directories searched recursively",
    )
    parser.add_argument(
        "--adapter",
        help="adapter file.py, module, or module:attribute "
             "(callable or object); omit to mark all cases not-implemented",
    )
    parser.add_argument(
        "--filter", default=None,
        help="case-id substring, or an fnmatch pattern containing * ? [",
    )
    parser.add_argument(
        "--list", action="store_true", dest="list_cases",
        help="list selected cases and exit without running them",
    )
    parser.add_argument(
        "--json-out", default=None,
        help="write a deterministic JSON report to this path",
    )
    parser.add_argument(
        "--allow-not-implemented", action="store_true",
        help="exit 0 when only not_implemented cases remain (still not pass)",
    )
    parser.add_argument(
        "--timeout-s", type=float, default=DEFAULT_TIMEOUT_S,
        help=f"default hard timeout per case (default {DEFAULT_TIMEOUT_S:g})",
    )
    parser.add_argument(
        "--jobs", type=int, default=1,
        help="number of forked case workers (default: 1)",
    )
    return parser


def _validate_case_paths(cases):
    """Validate source/include/link paths for selected cases before execution.

    Paths are resolved against the suite root (the directory passed to the
    runner, or the case file's directory for an explicit file).  This keeps a
    missing fixture from silently becoming a not-implemented/pass case.
    """
    errors = []
    for case in cases:
        root = os.path.abspath(case["_suite_root"])
        case_dir = os.path.dirname(case.get("_origin") or root)
        checks = []
        if "source" in case:
            checks.append(("source", case["source"]))
        for index, value in enumerate(case.get("include_roots", [])):
            checks.append((f"include_roots[{index}]", value))
        if "link" in case:
            checks.append(("link", case["link"]))
        for label, value in checks:
            if not isinstance(value, str) or not value:
                errors.append(f"{case['id']}: {label} is empty")
                continue
            path = case_schema.resolve_relative(value, case_dir, root)
            if not os.path.exists(path):
                errors.append(f"{case['id']}: {label} does not exist: {value}")
    return errors


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.timeout_s = _validate_timeout(args.timeout_s)
    except ValueError as exc:
        parser.error(f"--timeout-s {exc}")
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    try:
        entries = discover_cases(args.paths)
    except FileNotFoundError as exc:
        print(f"tc-harness: {exc}", file=sys.stderr)
        return 2
    cases, errors = load_cases(entries)
    if errors:
        for error in errors:
            print(f"SCHEMA-ERROR {error}", file=sys.stderr)
        _write_report(
            args.json_out,
            {"errors": errors, "cases": [], "summary": _summary([]),
             "exit_code": 2},
        )
        return 2
    selected = filter_cases(cases, args.filter)
    if args.filter and not selected:
        print(
            f"tc-harness: filter {args.filter!r} matched no cases",
            file=sys.stderr,
        )
        return 2
    if not selected:
        # Fail closed: an empty suite must not look like a successful run.
        print("tc-harness: no cases selected", file=sys.stderr)
        return 2
    path_errors = _validate_case_paths(selected)
    if path_errors:
        for error in path_errors:
            print(f"PATH-ERROR {error}", file=sys.stderr)
        _write_report(
            args.json_out,
            {"errors": path_errors, "cases": [], "summary": _summary([]),
             "exit_code": 2},
        )
        return 2
    if args.list_cases:
        for case in selected:
            print(f"{case['id']}\t{case['kind']}\t{case['_origin']}")
        return 0
    try:
        adapter = load_adapter(args.adapter)
    except (RuntimeError, OSError, SystemExit) as exc:
        print(f"tc-harness: {exc}", file=sys.stderr)
        _write_report(
            args.json_out,
            {"errors": [str(exc)], "cases": [], "summary": _summary([]),
             "exit_code": 2},
        )
        return 2
    if args.jobs == 1 or adapter is None or len(selected) < 2:
        reports = []
        for case in selected:
            try:
                reports.append(
                    execute_case(
                        case, adapter,
                        default_timeout=args.timeout_s,
                        suite_root=case["_suite_root"],
                        case_file=case["_origin"],
                    )
                )
            except Exception as exc:  # harness failure is still a case failure
                reports.append({
                    "id": case["id"], "kind": case["kind"], "status": "fail",
                    "details": {
                        "reason": f"harness exception: {type(exc).__name__}: {exc}"
                    },
                })
    else:
        tasks = [
            (case, args.timeout_s, case["_suite_root"], case["_origin"])
            for case in selected
        ]
        context = _fork_context()
        with concurrent.futures.ProcessPoolExecutor(
                max_workers=min(args.jobs, len(tasks)),
                mp_context=context,
                initializer=_init_parallel_worker,
                initargs=(adapter,)) as pool:
            reports = list(pool.map(_parallel_case, tasks))
    reports.sort(key=lambda report: report["id"])
    summary = _summary(reports)
    fail_count = summary["fail"]
    ni_count = summary["not_implemented"]
    exit_code = 1 if fail_count or (ni_count and not args.allow_not_implemented) else 0
    for report in reports:
        if report["status"] == "pass":
            print(f"PASS            {report['id']} [{report['kind']}]")
        elif report["status"] == "not_implemented":
            reason = report["details"].get("reason", "")
            print(f"NOT-IMPLEMENTED {report['id']} [{report['kind']}]: {reason}")
        else:
            reason = report["details"].get("reason", "failed")
            print(f"FAIL            {report['id']} [{report['kind']}]: {reason}")
    print(
        "SUMMARY "
        f"pass={summary['pass']} fail={summary['fail']} "
        f"not_implemented={summary['not_implemented']} total={summary['total']}"
        + (" (not-implemented allowed)" if args.allow_not_implemented else "")
    )
    payload = {
        "cases": reports,
        "summary": summary,
        "exit_code": exit_code,
        "allow_not_implemented": bool(args.allow_not_implemented),
    }
    if not _write_report(args.json_out, payload):
        return 2
    return exit_code


def _summary(reports):
    summary = {
        "pass": 0, "fail": 0, "not_implemented": 0, "total": len(reports),
    }
    for report in reports:
        summary[report["status"]] += 1
    return summary


def _write_report(path, payload):
    if not path:
        return True
    try:
        directory = os.path.dirname(os.path.abspath(path))
        if directory and not os.path.isdir(directory):
            raise OSError(f"report directory does not exist: {directory}")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2,
                      sort_keys=True, allow_nan=False)
            handle.write("\n")
    except (OSError, ValueError) as exc:
        print(f"tc-harness: cannot write --json-out: {exc}", file=sys.stderr)
        return False
    return True


if __name__ == "__main__":
    sys.exit(main())
