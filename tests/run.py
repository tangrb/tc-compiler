#!/usr/bin/env python3
"""Unified local and CI test entry point."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
TMP = ROOT / ".tmp"


def run(command: list[str], *, capture: bool = False):
    env = dict(os.environ)
    env["TMPDIR"] = str(TMP)
    try:
        result = subprocess.run(
            command, cwd=ROOT, env=env, check=False,
            stdout=subprocess.PIPE if capture else None,
        )
        return result if capture else result.returncode
    except OSError as exc:
        print(f"tests/run.py: cannot execute {command[0]}: {exc}", file=sys.stderr)
        return None if capture else 70


def _selected_test_count(command: list[str]) -> tuple[int, int | None]:
    """Query the exact CTest selection before allowing a test run."""
    result = run(command + ["--show-only=json-v1"], capture=True)
    if result is None:
        return 70, None
    if result.returncode != 0:
        return result.returncode, None
    try:
        tests = json.loads(result.stdout.decode("utf-8"))["tests"]
        if not isinstance(tests, list):
            raise TypeError("tests is not a list")
    except (KeyError, TypeError, ValueError, UnicodeError) as exc:
        print(f"tests/run.py: cannot inspect CTest selection: {exc}", file=sys.stderr)
        return 2, None
    count = len(tests)
    if count == 0:
        print("tests/run.py: no tests selected", file=sys.stderr)
        return 2, count
    return 0, count


def _query_only_argument(arguments: list[str]) -> str | None:
    """Reject CTest modes that exit successfully without executing tests."""
    for argument in arguments:
        if argument in {"-N", "--help", "-h", "--version", "--print-labels"}:
            return argument
        if argument == "--show-only" or argument.startswith("--show-only="):
            return argument
    return None


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="tests/run.py")
    parser.add_argument("--preset",
                        choices=("fast", "ci", "release", "macos-dev", "macos-dev-full",
                                 "macos-dev-cache"),
                        help="preset for preset-managed builds; defaults to fast, "
                             "or all tests with --build-dir")
    parser.add_argument("--build-dir")
    parser.add_argument("--label", action="append", default=[])
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--configure-only", action="store_true")
    parser.add_argument("--no-build", action="store_true")
    parser.add_argument("--jobs", type=int,
                        help="parallel build jobs (default: toolchain default)")
    parser.add_argument("--test-jobs", type=int,
                        help="parallel CTest jobs (default: serial; --parallel uses 4 for fast "
                             "and 2 for macos-dev-full)")
    parser.add_argument("--parallel", action="store_true",
                        help="use up to four host CPUs for builds and fast CTest runs")
    parser.add_argument("--exec", dest="execute", action="store_true",
                        help="run an arbitrary command with the configured toolchain environment")
    parser.add_argument("ctest_args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.jobs is not None and args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.test_jobs is not None and args.test_jobs < 1:
        parser.error("--test-jobs must be positive")
    preset = args.preset or ("fast" if args.build_dir is None else "ci")
    if args.parallel:
        detected = min(4, os.cpu_count() or 1)
        if args.jobs is None:
            args.jobs = detected
        if args.test_jobs is None:
            args.test_jobs = 2 if preset == "macos-dev-full" else detected
    ctest_args = args.ctest_args
    if ctest_args and ctest_args[0] == "--":
        ctest_args = ctest_args[1:]
    if args.execute:
        if args.list or args.configure_only:
            parser.error("--exec cannot be combined with --list or --configure-only")
        if not ctest_args:
            parser.error("--exec requires a command after --")
        build_dir = str((ROOT / (args.build_dir or ".tmp/build")).resolve())
        try:
            import toolchain
        except ImportError as exc:
            print(f"tests/run.py: {exc}", file=sys.stderr)
            return 70
        try:
            environment = toolchain.toolchain_env(build_dir)
        except toolchain.ToolchainError as exc:
            print(f"tests/run.py: {exc}", file=sys.stderr)
            return 70
        environment["TMPDIR"] = str(TMP)
        try:
            result = subprocess.run(ctest_args, cwd=ROOT, env=environment,
                                    check=False)
        except OSError as exc:
            print(f"tests/run.py: cannot execute {ctest_args[0]}: {exc}",
                  file=sys.stderr)
            return 70
        return result.returncode
    query_only = _query_only_argument(ctest_args)
    if query_only is not None:
        print(
            f"tests/run.py: {query_only} does not execute tests; "
            "use --list for a CTest query",
            file=sys.stderr,
        )
        return 2
    TMP.mkdir(exist_ok=True)
    if args.list:
        if args.build_dir:
            build_dir = str((ROOT / args.build_dir).resolve())
            command = ["ctest", "--test-dir", build_dir, "--show-only=json-v1"]
        else:
            command = ["ctest", "--preset", preset, "--show-only=json-v1"]
        return run(command)
    if args.build_dir:
        build_dir = str((ROOT / args.build_dir).resolve())
        if not args.no_build:
            status = run(["cmake", "-S", str(ROOT), "-B", build_dir])
            if status != 0:
                return status
    else:
        status = run(["cmake", "--preset", preset])
        if status != 0:
            return status
    performance_time_build = None
    if preset == "macos-dev-full" and not args.no_build:
        performance_time_build = str(Path(build_dir + "-time").resolve())
        status = run([
            "cmake", "-S", str(ROOT), "-B", performance_time_build,
            "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_C_COMPILER=clang",
            "-DTC_FRONTEND_MEMORY_STATS=OFF", "-DTC_ENABLE_AOT_TESTS=OFF",
            "-DTC_TEST_JOBS=2",
        ])
        if status != 0:
            return status
    if args.configure_only:
        return 0
    if not args.no_build:
        build_command = (["cmake", "--build", build_dir] if args.build_dir else
                         ["cmake", "--build", "--preset", preset])
        if args.jobs is not None:
            build_command.extend(["-j", str(args.jobs)])
        status = run(build_command)
        if status != 0:
            return status
        if performance_time_build is not None:
            time_build_command = ["cmake", "--build", performance_time_build]
            if args.jobs is not None:
                time_build_command.extend(["-j", str(args.jobs)])
            status = run(time_build_command)
            if status != 0:
                return status
    test_command = (["ctest", "--test-dir", build_dir] if args.build_dir else
                    ["ctest", "--preset", preset])
    # A caller-supplied build directory has no implicit fast filter.  This is
    # essential for CI, which excludes only the resource-heavy long-branch case.
    labels = args.label or (["fast"] if args.build_dir is None and
                            preset == "fast" else [])
    for label in labels:
        test_command.extend(["-L", label])
    if args.test_jobs is not None:
        test_command.extend(["-j", str(args.test_jobs)])
    test_command.extend(["--output-on-failure"])
    test_command.extend(ctest_args)
    status, _ = _selected_test_count(test_command)
    if status != 0:
        return status
    return run(test_command)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
