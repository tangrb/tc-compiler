#!/usr/bin/env python3
"""S2/S3 determinism and order-perturbation checks.

Repeats every S2/S3 source three times with a fixed environment, then runs the
whole harness over the S2/S3 case directories under different PYTHONHASHSEED
values and with the YAML arguments reversed.  Import/static diagnostics must
be byte-identical.

Usage:
    python3 tests/determinism/s2s3_determinism.py <tc-vm> <adapter> <suite> <workdir>
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from parallel_utils import run_ordered

FAILS = 0


def check(condition: bool, message: str) -> None:
    global FAILS
    if not condition:
        print(f"FAIL: {message}")
        FAILS += 1


def _env(hash_seed: str) -> dict:
    return {
        "LC_ALL": "C",
        "LANG": "C",
        "TZ": "UTC",
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PYTHONHASHSEED": hash_seed,
    }


def _run(argv, env, timeout=180):
    return subprocess.run(
        argv, capture_output=True, timeout=timeout, env=env, cwd=os.getcwd()
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("tc_vm")
    parser.add_argument("adapter")
    parser.add_argument("suite")
    parser.add_argument("workdir")
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    tool = Path(args.tc_vm).resolve()
    adapter = Path(args.adapter).resolve()
    suite = Path(args.suite).resolve()
    workdir = Path(args.workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    runner = Path(__file__).resolve().parents[1] / "harness" / "runner.py"
    roots = [
        suite / "static" / "sem",
        suite / "static" / "import",
        suite / "static" / "accept_s3",
    ]
    sources = sorted(path for root in roots for path in root.rglob("*.tc"))
    check(bool(sources), "no S2/S3 sources found")

    def repeat_source(source):
        runs = []
        for _ in range(3):
            proc = _run([str(tool), "--static-only", str(source)], _env("0"))
            runs.append((proc.returncode, proc.stdout, proc.stderr))
        return source, runs

    for source, runs in run_ordered(sources, repeat_source, args.jobs):
        check(
            runs[0] == runs[1] == runs[2],
            f"repeated run differs for {source.relative_to(suite)}",
        )

    reports = []
    for index, seed in enumerate(("0", "1", "42")):
        out = workdir / f"s3-report-{index}.json"
        proc = _run(
            [
                sys.executable,
                str(runner),
                *[str(root) for root in roots],
                "--adapter",
                str(adapter),
                "--json-out",
                str(out),
                "--jobs",
                str(args.jobs),
            ],
            _env(seed),
        )
        check(proc.returncode == 0, f"runner failed with hash seed {seed}")
        reports.append(out.read_bytes())
    check(
        reports[0] == reports[1] == reports[2],
        "S2/S3 harness JSON changes with PYTHONHASHSEED",
    )

    yaml_files = sorted(path for root in roots for path in root.rglob("*.yaml"))
    reversed_out = workdir / "s3-report-reversed.json"
    proc = _run(
        [
            sys.executable,
            str(runner),
            *[str(path) for path in reversed(yaml_files)],
            "--adapter",
            str(adapter),
            "--json-out",
            str(reversed_out),
            "--jobs",
            str(args.jobs),
        ],
        _env("7"),
    )
    check(proc.returncode == 0, "runner failed for reversed case order")
    check(
        reversed_out.read_bytes() == reports[0],
        "S2/S3 harness JSON changes with case argument order",
    )

    if FAILS:
        print(f"s2s3 determinism: {FAILS} failure(s)")
        return 1
    print(
        f"s2s3 determinism: {len(sources)} sources x3, {len(yaml_files)} cases "
        f"across hash seeds/order passed (jobs={args.jobs})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
