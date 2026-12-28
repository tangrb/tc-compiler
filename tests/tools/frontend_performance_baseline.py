#!/usr/bin/env python3
"""Generate reproducible 0.0.53 frontend-performance B0 reports."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import resource
import statistics
import struct
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "tests/fixtures/frontend_performance/manifest.json"
DEFAULT_FIXTURES = ROOT / ".tmp/frontend_performance"
DEFAULT_WORK = ROOT / ".tmp/frontend_performance_baseline"
PROFILES = (
    "w32", "w64", "aarch64-linux-user", "aarch64-baremetal",
    "arm32-baremetal", "riscv32-baremetal",
)
PHASES = ("B0", "B1", "B2", "B3", "Bfc")


class BaselineError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise BaselineError(message)


def load_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BaselineError(f"cannot read {path}: {exc}") from exc
    require(isinstance(value, dict), f"{path} must contain an object")
    return value


def sha256(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise BaselineError(f"cannot hash {path}: {exc}") from exc


def source_tree_sha256() -> str:
    paths = [ROOT / "CMakeLists.txt", ROOT / "src/CMakeLists.txt",
             ROOT / "tests/CMakeLists.txt"]
    paths.extend(sorted(
        path for path in (ROOT / "src").rglob("*")
        if path.is_file() and
        (path.suffix in {".c", ".h", ".S"} or path.name == "CMakeLists.txt")
    ))
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.relative_to(ROOT).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def worktree_dirty() -> bool:
    result = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT,
                            text=True, capture_output=True, check=False)
    require(result.returncode == 0, "cannot inspect worktree status")
    return bool(result.stdout.strip())


def cmake_value(build_dir: Path, key: str) -> str:
    path = build_dir / "CMakeCache.txt"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise BaselineError(f"cannot read {path}: {exc}") from exc
    match = re.search(rf"^{re.escape(key)}:[^=]*=(.*)$", text, re.MULTILINE)
    return match.group(1) if match else ""


def optimization_level(build_dir: Path) -> str:
    flags = cmake_value(build_dir, "CMAKE_C_FLAGS_RELEASE")
    match = re.search(r"-O([0-3sgz])", flags)
    return f"O{match.group(1)}" if match else "O0"


def clang_version(build_dir: Path) -> str:
    manifest = build_dir / "tc-toolchain.json"
    compiler = "clang"
    if manifest.is_file():
        tools = load_json(manifest).get("tools", {})
        compiler = tools.get("clang", compiler)
    result = subprocess.run([compiler, "--version"], text=True,
                            capture_output=True, timeout=30, check=False)
    require(result.returncode == 0, "cannot query clang version")
    return result.stdout.splitlines()[0]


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


def select_fixture(manifest: dict, fixture_id: str) -> dict:
    matches = [item for item in manifest["fixtures"] if item["id"] == fixture_id]
    require(len(matches) == 1, f"unknown or duplicate fixture {fixture_id}")
    fixture = matches[0]
    roots = [item for item in fixture["files"] if item["role"] == "root"]
    require(len(roots) == 1, f"{fixture_id} must have one root file")
    return fixture


def validate_stats(payload: dict) -> dict:
    perf = payload.get("frontend_performance")
    require(isinstance(perf, dict), "statistics snapshot has no frontend_performance")
    require(perf.get("saturated") is False, "operation counters saturated")
    calls = perf.get("lookup_calls")
    operations = perf.get("lookup_operations")
    require(isinstance(calls, dict) and isinstance(operations, dict),
            "frontend performance snapshot is malformed")
    lookup_names = ("member", "field", "local", "ct_local", "function",
                    "ct_value", "static", "label", "source_file")
    require(set(calls) == set(lookup_names), "lookup call counters are incomplete")
    for name in lookup_names:
        require(type(calls[name]) is int and calls[name] >= 0,
                f"invalid lookup call counter {name}")
        for suffix in ("probes", "comparisons", "direct_accesses"):
            key = f"{name}_{suffix}"
            require(type(operations.get(key)) is int and operations[key] >= 0,
                    f"invalid operation counter {key}")
    for key in ("index_inserts", "index_growths", "index_rehashes",
                "index_zero_slots", "total"):
        require(type(operations.get(key)) is int and operations[key] >= 0,
                f"invalid index operation counter {key}")
    for key in ("index_allocations", "index_copied_bytes"):
        value = perf.get(key)
        require(isinstance(value, dict) and type(value.get("total")) is int,
                f"invalid {key}")
    peak = perf.get("index_peak_bytes")
    require(isinstance(peak, dict) and type(peak.get("combined_peak")) is int,
            "invalid index peak bytes")
    require(type(payload.get("cli_arena_peak_bytes")) is int,
            "invalid CLI arena peak")
    return perf


def run_aot(binary: Path, source: Path, artifact: Path, stats_path: Path | None,
            profile: str, timeout: int) -> tuple[dict | None, int, int, int, int]:
    command = [str(binary), "--emit=asm", f"--output={artifact}",
               f"--profile={profile}", str(source)]
    env = dict(os.environ)
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC"})
    env.pop("TC_FRONTEND_MEMORY_STATS_OUT", None)
    if stats_path is not None:
        stats_path.unlink(missing_ok=True)
        env["TC_FRONTEND_MEMORY_STATS_OUT"] = str(stats_path)
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    started = time.perf_counter_ns()
    result = subprocess.run(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                            text=True, capture_output=True, timeout=timeout,
                            check=False)
    elapsed = time.perf_counter_ns() - started
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    require(result.returncode == 0,
            f"tc-aot failed ({result.returncode}): {result.stderr.strip()}")
    require(artifact.is_file() and not artifact.is_symlink(),
            "tc-aot did not publish a regular assembly artifact")
    user = max(0.0, after.ru_utime - before.ru_utime)
    system = max(0.0, after.ru_stime - before.ru_stime)
    rss = int(after.ru_maxrss if sys.platform == "darwin"
              else after.ru_maxrss * 1024)
    payload = None
    if stats_path is not None:
        require(stats_path.is_file() and not stats_path.is_symlink(),
                "statistics snapshot was not published")
        payload = load_json(stats_path)
        validate_stats(payload)
    return payload, elapsed, int(user * 1_000_000_000), \
        int(system * 1_000_000_000), rss


def deterministic_snapshot(payload: dict) -> dict:
    perf = validate_stats(payload)
    return {
        "lookup_calls": perf["lookup_calls"],
        "lookup_operations": perf["lookup_operations"],
        "index_allocations": perf["index_allocations"],
        "index_copied_bytes": perf["index_copied_bytes"],
        "index_peak_bytes": perf["index_peak_bytes"],
        "cli_arena_peak_bytes": payload["cli_arena_peak_bytes"],
    }


def sample_payload(sample: dict) -> dict:
    return {key: value for key, value in sample.items() if key != "repeat_index"}


def collect(binary: Path, source: Path, artifact: Path, stats_path: Path | None,
            profile: str, report_kind: str, warmup: int, repeats: int,
            timeout: int) -> list[dict]:
    samples = []
    for index in range(warmup + repeats):
        payload, wall, user, system, rss = run_aot(
            binary, source, artifact, stats_path, profile, timeout)
        if index < warmup:
            continue
        if report_kind == "deterministic_core":
            require(payload is not None, "deterministic run has no statistics")
            sample = {"repeat_index": index - warmup,
                      **deterministic_snapshot(payload)}
        else:
            sample = {"repeat_index": index - warmup,
                      "process_peak_rss_bytes": rss, "wall_time_ns": wall,
                      "user_time_ns": user, "system_time_ns": system}
        samples.append(sample)
    require(len(samples) == repeats, "sample count mismatch")
    return samples


def observational_aggregate(samples: list[dict]) -> dict:
    aggregate = {}
    for key in ("wall_time_ns", "user_time_ns", "system_time_ns"):
        values = [item[key] for item in samples]
        median = int(statistics.median(values))
        mean = statistics.fmean(values)
        cv = 0.0 if mean == 0 else statistics.pstdev(values) / mean
        aggregate[key] = {"median": median, "cv": cv}
    aggregate["process_peak_rss_bytes"] = {
        "max": max(item["process_peak_rss_bytes"] for item in samples)
    }
    return aggregate


def build_identity(build_dir: Path, binary: Path, profile: str,
                   stats_build: bool) -> dict:
    require(binary.is_file(), f"tc-aot binary is missing: {binary}")
    actual_stats = cmake_value(build_dir, "TC_FRONTEND_MEMORY_STATS") == "ON"
    require(actual_stats is stats_build,
            "build statistics mode does not match report kind")
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                            capture_output=True, check=False)
    require(commit.returncode == 0, "cannot resolve source commit")
    return {
        "commit": commit.stdout.strip(),
        "build_type": cmake_value(build_dir, "CMAKE_BUILD_TYPE") or "Release",
        "clang_version": clang_version(build_dir),
        "host_arch": platform.machine(),
        "host_bitness": struct.calcsize("P") * 8,
        "os": platform.system(),
        "profile": profile,
        "checked": False,
        "optimization_level": optimization_level(build_dir),
        "toolchain_manifest_sha256": sha256(build_dir / "tc-toolchain.json"),
        "measurement_script_sha256": sha256(Path(__file__)),
        "binary_sha256": sha256(binary),
        "source_tree_sha256": source_tree_sha256(),
        "worktree_dirty": worktree_dirty(),
        "stats_build": stats_build,
    }


def measure(args: argparse.Namespace) -> dict:
    manifest = load_json(args.manifest)
    fixture = select_fixture(manifest, args.fixture)
    root_file = next(item for item in fixture["files"] if item["role"] == "root")
    source = args.fixtures_dir / root_file["path"]
    require(source.is_file(), f"fixture is not materialized: {source}")
    data = source.read_bytes()
    require(len(data) == root_file["bytes"], "fixture size drifted")
    require(hashlib.sha256(data).hexdigest() == root_file["sha256"],
            "fixture hash drifted")

    stats_build = args.report_kind == "deterministic_core"
    build_dir = args.build_dir if stats_build else args.time_build_dir
    binary = build_dir / "src/driver/tc-aot"
    repeats = args.repeat
    if repeats is None:
        repeats = 3 if fixture["source_bytes"] >= 2 * 1024 * 1024 else 5
    work_dir = args.work_dir / args.fixture
    work_dir.mkdir(parents=True, exist_ok=True)
    artifact = work_dir / "artifact.s"
    stats_path = work_dir / "stats.json" if stats_build else None
    samples = collect(binary, source, artifact, stats_path, args.profile,
                      args.report_kind, args.warmup, repeats, args.timeout)
    if stats_build:
        require(all(sample_payload(sample) == sample_payload(samples[0])
                    for sample in samples),
                "deterministic samples differ")
        if args.verify_repeat:
            repeated = collect(binary, source, artifact, stats_path, args.profile,
                               args.report_kind, args.warmup, repeats, args.timeout)
            require([sample_payload(item) for item in repeated] ==
                    [sample_payload(item) for item in samples],
                    "deterministic measurement repeat differs")

    sampling = {"warmup": args.warmup, "repeats": repeats, "samples": samples}
    if not stats_build:
        sampling["aggregate"] = observational_aggregate(samples)
    report = {
        "schema": "tc-frontend-performance-v1",
        "report_kind": args.report_kind,
        "phase": args.phase,
        "fixture_id": args.fixture,
        "sources": [
            {"display_path": item["path"], "bytes": item["bytes"],
             "sha256": item["sha256"]}
            for item in fixture["files"]
        ],
        "build": build_identity(build_dir, binary, args.profile, stats_build),
        "fixture_manifest_sha256": sha256(args.manifest),
        "topology": fixture["topology"],
        "sampling": sampling,
    }
    if stats_build:
        report.update({key: value for key, value in samples[0].items()
                       if key != "repeat_index"})
    else:
        aggregate = sampling["aggregate"]
        report.update({
            "process_peak_rss_bytes": aggregate["process_peak_rss_bytes"]["max"],
            "wall_time_ns": aggregate["wall_time_ns"]["median"],
            "user_time_ns": aggregate["user_time_ns"]["median"],
            "system_time_ns": aggregate["system_time_ns"]["median"],
        })
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--time-build-dir", type=Path)
    parser.add_argument("--phase", required=True, choices=PHASES)
    parser.add_argument("--fixture", required=True)
    parser.add_argument("--profile", default="aarch64-linux-user", choices=PROFILES)
    parser.add_argument("--report-kind", choices=("deterministic_core",
                                                  "observational_full"),
                        default="deterministic_core")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--fixtures-dir", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK)
    parser.add_argument("--repeat", type=int)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--verify-repeat", action="store_true")
    args = parser.parse_args(argv)
    if args.time_build_dir is None:
        args.time_build_dir = args.build_dir.parent / (args.build_dir.name + "-time")
    if args.warmup < 0 or (args.repeat is not None and args.repeat < 1):
        parser.error("warmup must be nonnegative and repeat must be positive")
    try:
        report = measure(args)
        atomic_write(args.output, report)
    except (BaselineError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"frontend-performance baseline: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"output": str(args.output), "fixture": args.fixture,
                      "report_kind": args.report_kind,
                      "repeats": report["sampling"]["repeats"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
