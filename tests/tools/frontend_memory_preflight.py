#!/usr/bin/env python3
"""Measure the 0.0.52 driver preflight across a deterministic stdio matrix."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import errno
from functools import partial
import hashlib
import itertools
import json
import os
from pathlib import Path
import pty
import subprocess
import sys
import tempfile

from frontend_memory_contract import validate_preflight_matrix

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "tests/fixtures/frontend_memory/manifest.json"
MODES = ("file", "pipe", "devnull", "closed", "tty")


class PreflightError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise PreflightError(message)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_json(path: Path) -> dict:
    def unique_object(pairs):
        value = {}
        for key, child in pairs:
            if key in value:
                raise PreflightError(f"duplicate JSON key {key!r}")
            value[key] = child
        return value

    def reject_constant(value: str):
        raise PreflightError(f"invalid JSON constant {value!r}")

    return json.loads(path.read_text(encoding="utf-8"),
                      object_pairs_hook=unique_object,
                      parse_constant=reject_constant)


def atomic_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def run_case(tc_vm: Path, source: Path, work_dir: Path, index: int,
             stdin_mode: str, stdout_mode: str, stderr_mode: str) -> dict:
    case_id = f"stdio-{index:02d}-{stdin_mode}-{stdout_mode}-{stderr_mode}"
    stats_path = work_dir / f"{case_id}.json"
    empty_path = work_dir / f"{case_id}.stdin"
    stdout_path = work_dir / f"{case_id}.stdout"
    stderr_path = work_dir / f"{case_id}.stderr"
    empty_path.write_bytes(b"")
    close_fds = []
    if stdin_mode == "closed":
        close_fds.append(0)
    if stdout_mode == "closed":
        close_fds.append(1)
    if stderr_mode == "closed":
        close_fds.append(2)

    def child_setup() -> None:
        for fd in close_fds:
            try:
                os.close(fd)
            except OSError:
                pass

    stdin = subprocess.PIPE if stdin_mode == "pipe" else subprocess.DEVNULL
    stdout = subprocess.PIPE if stdout_mode == "pipe" else subprocess.DEVNULL
    stderr = subprocess.PIPE if stderr_mode == "pipe" else subprocess.DEVNULL
    tty_pairs = []
    if stdin_mode == "tty":
        master, slave = pty.openpty()
        tty_pairs.append((master, slave))
        stdin = slave
    if stdout_mode == "tty":
        master, slave = pty.openpty()
        tty_pairs.append((master, slave))
        stdout = slave
    if stderr_mode == "tty":
        master, slave = pty.openpty()
        tty_pairs.append((master, slave))
        stderr = slave
    if stdin_mode == "file":
        stdin = empty_path.open("rb")
    if stdout_mode == "file":
        stdout = stdout_path.open("wb")
    if stderr_mode == "file":
        stderr = stderr_path.open("wb")
    env = dict(os.environ)
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC"})
    env["TC_FRONTEND_MEMORY_STATS_OUT"] = str(stats_path)
    try:
        result = subprocess.run(
            [str(tc_vm), "--static-only", str(source)],
            cwd=ROOT, env=env, stdin=stdin, stdout=stdout, stderr=stderr,
            preexec_fn=child_setup if close_fds else None,
            timeout=120, check=False)
    finally:
        for stream in (stdin, stdout, stderr):
            if hasattr(stream, "close"):
                stream.close()
        for _, slave in tty_pairs:
            try:
                os.close(slave)
            except OSError:
                pass
        for master, _ in tty_pairs:
            try:
                os.set_blocking(master, False)
                while True:
                    try:
                        if not os.read(master, 4096):
                            break
                    except BlockingIOError:
                        break
                    except OSError as exc:
                        if exc.errno == errno.EIO:
                            break
                        raise
            finally:
                os.close(master)
    require(stats_path.is_file(), f"missing stats output for {case_id}")
    stats = load_json(stats_path)
    expected_exit = 2 if (
        (stdin_mode == "devnull" and stderr_mode == "devnull") or
        (stdout_mode == "devnull" and
         (stdin_mode == "devnull" or stderr_mode == "devnull"))
    ) else 0
    return {
        "id": case_id,
        "stdin": stdin_mode,
        "stdout": stdout_mode,
        "stderr": stderr_mode,
        "expected_exit_code": expected_exit,
        "exit_code": result.returncode,
        "driver_preflight": stats["driver_preflight"],
        "cli_arena_peak_bytes": stats["cli_arena_peak_bytes"],
    }


def run_case_spec(tc_vm: Path, source: Path, work_dir: Path,
                  spec: tuple[int, str, str, str]) -> dict:
    return run_case(tc_vm, source, work_dir, *spec)


def measure(args: argparse.Namespace) -> dict:
    manifest = load_json(args.manifest)
    fixture = next((item for item in manifest["fixtures"] if item["id"] == args.fixture), None)
    require(fixture is not None, "unknown fixture")
    source = args.fixtures_dir / fixture["path"]
    require(source.is_file(), "fixture is not materialized")
    require(source.stat().st_size == fixture["source_bytes"], "fixture size drifted")
    require(sha256(source) == fixture["sha256"], "fixture hash drifted")
    require(args.tc_vm.is_file(), "tc-vm is missing")
    args.work_dir.mkdir(parents=True, exist_ok=True)
    case_specs = []
    index = 0
    for stdin_mode, stdout_mode, stderr_mode in itertools.product(MODES, repeat=3):
        index += 1
        case_specs.append((index, stdin_mode, stdout_mode, stderr_mode))
    if args.jobs == 1:
        cases = [run_case(args.tc_vm, source, args.work_dir, *spec)
                 for spec in case_specs]
    else:
        with ProcessPoolExecutor(max_workers=min(args.jobs, len(case_specs))) as pool:
            cases = list(pool.map(
                partial(run_case_spec, args.tc_vm, source, args.work_dir),
                case_specs))
    failures = [item["id"] for item in cases
                if item["exit_code"] != item["expected_exit_code"]]
    require(not failures, f"stdio matrix cases failed: {failures}")
    return {
        "schema": "tc-frontend-memory-preflight-v1",
        "fixture_id": args.fixture,
        "source_bytes": fixture["source_bytes"],
        "source_sha256": fixture["sha256"],
        "toolchain_manifest_sha256": sha256(args.build_dir / "tc-toolchain.json"),
        "binary_sha256": sha256(args.tc_vm),
        "cases": cases,
    }


def validate_report(report: dict) -> None:
    require(isinstance(report, dict) and set(report) == {
        "schema", "fixture_id", "source_bytes", "source_sha256",
        "toolchain_manifest_sha256", "binary_sha256", "cases",
    }, "preflight report fields differ")
    require(report["schema"] == "tc-frontend-memory-preflight-v1", "invalid preflight schema")
    require(len(report["cases"]) == 125, "preflight matrix must contain 125 cases")
    seen = set()
    for item in report["cases"]:
        require(set(item) == {"id", "stdin", "stdout", "stderr", "expected_exit_code", "exit_code",
                              "driver_preflight", "cli_arena_peak_bytes"},
                "preflight case fields differ")
        require(item["id"] not in seen, "duplicate preflight case")
        seen.add(item["id"])
        require(item["stdin"] in MODES and item["stdout"] in MODES and
                item["stderr"] in MODES, "invalid stdio mode")
        require(item["expected_exit_code"] in {0, 2}, "invalid expected exit code")
        require(item["exit_code"] == item["expected_exit_code"],
                "preflight case exit mismatch")
        require(set(item["driver_preflight"]) == {
            "requested", "peak", "lines_scanned", "nallocations",
        }, "preflight stats fields differ")
        require(type(item["cli_arena_peak_bytes"]) is int and
                item["cli_arena_peak_bytes"] >= 0, "invalid CLI arena peak")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--tc-vm", type=Path)
    parser.add_argument("--fixture", default="FM-00",
                        choices=("FM-00", "FM-14", "FM-15", "FM-SMALL"))
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--fixtures-dir", type=Path, default=ROOT / ".tmp/frontend_memory")
    parser.add_argument("--work-dir", type=Path, default=ROOT / ".tmp/frontend_memory/preflight")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.tc_vm is None:
        args.tc_vm = args.build_dir / "src/driver/tc-vm"
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    try:
        if args.check:
            report = load_json(args.output)
            validate_report(report)
            manifest = load_json(args.manifest)
            validate_preflight_matrix(report, manifest)
            require(report["binary_sha256"] == sha256(args.tc_vm),
                    "preflight binary hash drifted")
            require(report["toolchain_manifest_sha256"] ==
                    sha256(args.build_dir / "tc-toolchain.json"),
                    "preflight toolchain hash drifted")
        else:
            report = measure(args)
            validate_report(report)
            validate_preflight_matrix(report, load_json(args.manifest))
            atomic_write(args.output, report)
    except (PreflightError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"frontend-memory preflight: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"output": str(args.output), "cases": len(report["cases"])},
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
