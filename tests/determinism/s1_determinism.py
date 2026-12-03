#!/usr/bin/env python3
"""LEX/SYN determinism and order-perturbation checks.

The default run checks every source three times and compares complete harness
JSON across hash seeds and reversed case order.  --phase selects one stage;
--shard-index/--shard-count partition both sources and cases deterministically
for shorter local feedback.  Shards are not a replacement for the full run.

Usage:
  python3 tests/determinism/s1_determinism.py <tc-vm> <adapter> <suite> <workdir>
      [--phase repeated|harness|order] [--shard-index N --shard-count M]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from parallel_utils import run_ordered

FAILS = 0
HARNESS_TIMEOUT_S = 600


def check(condition: bool, message: str) -> None:
    global FAILS
    if not condition:
        print(f"FAIL: {message}", flush=True)
        FAILS += 1


def _env(hash_seed: str) -> dict:
    return {
        "LC_ALL": "C",
        "LANG": "C",
        "TZ": "UTC",
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PYTHONHASHSEED": hash_seed,
    }


def _run(argv, env, timeout=60):
    return subprocess.run(
        argv, capture_output=True, timeout=timeout, env=env, cwd=os.getcwd()
    )


def _shard(values: list[Path], index: int, count: int) -> list[Path]:
    return values[index::count]


def _report_path(workdir: Path, name: str, suffix: str) -> Path:
    return workdir / f"{name}{suffix}.json"


def _run_harness(runner: Path, suite: Path, adapter: Path, cases: list[Path],
                 output: Path, seed: str, directory: bool = False,
                 jobs: int = 1) -> bool:
    print(f"determinism: harness {output.name} ({len(cases)} cases, jobs={jobs})",
          flush=True)
    inputs = [str(suite)] if directory else [str(path) for path in cases]
    proc = _run(
        [sys.executable, str(runner), *inputs,
         "--adapter", str(adapter), "--json-out", str(output),
         "--jobs", str(jobs)],
        _env(seed), timeout=HARNESS_TIMEOUT_S,
    )
    check(proc.returncode == 0, f"runner failed for {output.name}")
    return proc.returncode == 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tc_vm")
    parser.add_argument("adapter")
    parser.add_argument("suite")
    parser.add_argument("workdir")
    parser.add_argument("--phase", choices=("all", "repeated", "harness", "order"),
                        default="all")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--shard-index", type=int, default=0)
    parser.add_argument("--shard-count", type=int, default=1)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.shard_count < 1 or not 0 <= args.shard_index < args.shard_count:
        parser.error("shards require --shard-count >= 1 and "
                     "0 <= --shard-index < --shard-count")

    tool = Path(args.tc_vm).resolve()
    adapter = Path(args.adapter).resolve()
    suite = Path(args.suite).resolve()
    workdir = Path(args.workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    runner = Path(__file__).resolve().parents[1] / "harness" / "runner.py"
    suffix = (f"-shard-{args.shard_index}-of-{args.shard_count}"
              if args.shard_count > 1 else "")

    all_sources = sorted(suite.rglob("*.tc"))
    all_cases = sorted(suite.rglob("*.yaml"))
    check(bool(all_sources), "no conformance sources found")
    sources = _shard(all_sources, args.shard_index, args.shard_count)
    cases = _shard(all_cases, args.shard_index, args.shard_count)
    if args.shard_count > 1:
        check(bool(sources), "source shard is empty")
        if args.phase in ("all", "harness", "order"):
            check(bool(cases), "case shard is empty")

    if args.phase in ("all", "repeated"):
        print(f"determinism: repeated {len(sources)}/{len(all_sources)} sources "
              f"(jobs={args.jobs})", flush=True)

        def repeat_source(source):
            runs = []
            for _ in range(3):
                proc = _run([str(tool), "--syntax-only", str(source)],
                            _env("0"), timeout=20)
                runs.append((proc.returncode, proc.stdout, proc.stderr))
            return source, runs

        repeated = run_ordered(sources, repeat_source, args.jobs)
        for number, (source, runs) in enumerate(repeated, 1):
            check(runs[0] == runs[1] == runs[2],
                  f"repeated run differs for {source.relative_to(suite)}")
            if number % 100 == 0 or number == len(sources):
                print(f"determinism: repeated {number}/{len(sources)}", flush=True)

    reports = []
    if args.phase in ("all", "harness"):
        for index, seed in enumerate(("0", "1", "42")):
            output = _report_path(workdir, f"report-{index}", suffix)
            if _run_harness(runner, suite, adapter, cases, output, seed,
                            args.shard_count == 1, args.jobs):
                reports.append(output.read_bytes())
        if len(reports) == 3:
            check(reports[0] == reports[1] == reports[2],
                  "harness JSON changes with PYTHONHASHSEED")

    if args.phase in ("all", "order"):
        baseline = _report_path(workdir, "report-0", suffix)
        if args.phase == "order" or len(reports) != 3:
            if _run_harness(runner, suite, adapter, cases, baseline, "0",
                            args.shard_count == 1, args.jobs):
                reports = [baseline.read_bytes()]
        if not reports:
            print("determinism: no baseline report available")
            return 1
        reversed_out = _report_path(workdir, "report-reversed", suffix)
        if _run_harness(runner, suite, adapter, list(reversed(cases)),
                        reversed_out, "7", jobs=args.jobs):
            check(reversed_out.read_bytes() == reports[0],
                  "harness JSON changes with case argument order")

    if FAILS:
        print(f"determinism: {FAILS} failure(s)")
        return 1
    print(f"determinism: {len(sources)} sources, {len(cases)} cases, "
          f"phase={args.phase}, shard={args.shard_index + 1}/{args.shard_count} passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
