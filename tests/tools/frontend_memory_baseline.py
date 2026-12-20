#!/usr/bin/env python3
"""Measure deterministic 0.0.52 frontend-memory baselines with the private probe."""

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
import subprocess
import sys
import tempfile
import time

from frontend_memory_contract import (
    load_json as load_contract_json,
    validate_report_thresholds,
)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "tests/fixtures/frontend_memory/manifest.json"
DEFAULT_FIXTURES = ROOT / ".tmp/frontend_memory"
PHASES = ("B0", "B1", "B2", "B3", "Bfa", "Bfb")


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
             ROOT / "tests/CMakeLists.txt",
             ROOT / "tests/unit/frontend_memory_probe.c"]
    paths.extend(sorted(
        path for path in (ROOT / "src").rglob("*")
        if path.is_file() and
        (path.suffix in {".c", ".h", ".S"} or path.name == "CMakeLists.txt")
    ))
    digest = hashlib.sha256()
    for path in paths:
        if not path.is_file():
            continue
        digest.update(str(path.relative_to(ROOT)).encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def worktree_dirty() -> bool:
    result = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True)
    return bool(result.strip())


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


def run_probe(probe: Path, mode: str, source: Path, profile: str) -> tuple[dict, float, float, float]:
    command = [str(probe), mode, str(source)]
    if mode in {"sem", "full"}:
        command.append(profile)
    env = dict(os.environ)
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC"})
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.perf_counter_ns()
    result = subprocess.run(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                            text=True, capture_output=True, timeout=300)
    elapsed = time.perf_counter_ns() - start
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    require(result.returncode == 0,
            f"probe {mode} failed ({result.returncode}): {result.stderr.strip()}")
    try:
        payload = json.loads(result.stdout)
    except ValueError as exc:
        raise BaselineError(f"probe {mode} returned invalid JSON: {exc}") from exc
    require(payload.get("status") == 0 and payload.get("impl") == 0 and
            payload.get("has_diag") is False,
            f"probe {mode} did not accept the fixture: {payload}")
    user = max(0.0, after.ru_utime - before.ru_utime)
    system = max(0.0, after.ru_stime - before.ru_stime)
    return payload, elapsed, user, system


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
    result = subprocess.run([compiler, "--version"], text=True, capture_output=True, timeout=30)
    require(result.returncode == 0, "cannot query clang version")
    return result.stdout.splitlines()[0]


def peak_rss_bytes() -> int:
    value = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return int(value if sys.platform == "darwin" else value * 1024)


def measure(args: argparse.Namespace) -> dict:
    manifest = load_json(args.manifest)
    fixture = next((item for item in manifest["fixtures"] if item["id"] == args.fixture), None)
    require(fixture is not None, f"unknown fixture {args.fixture}")
    source = args.fixtures_dir / fixture["path"]
    require(source.is_file(), f"fixture is not materialized: {source}")
    data = source.read_bytes()
    require(len(data) == fixture["source_bytes"], "fixture size drifted")
    require(hashlib.sha256(data).hexdigest() == fixture["sha256"], "fixture hash drifted")
    require(args.probe.is_file(), f"probe is missing: {args.probe}")

    full_runs = []
    preflight_runs = []
    timings = []
    for _ in range(args.repeat):
        full, full_ns, full_user, full_system = run_probe(
            args.probe, "full", source, args.profile)
        preflight, pre_ns, pre_user, pre_system = run_probe(
            args.probe, "preflight", source, args.profile)
        full_runs.append(full)
        preflight_runs.append(preflight)
        timings.append((full_ns + pre_ns, full_user + pre_user, full_system + pre_system))
    require(all(item == full_runs[0] for item in full_runs),
            "full probe output is not deterministic")
    require(all(item == preflight_runs[0] for item in preflight_runs),
            "preflight probe output is not deterministic")

    full = full_runs[0]
    preflight = preflight_runs[0]
    require(full["cli_arena_peak_bytes"] >= full["stages"]["lex"]["peak"],
            "full arena peak is inconsistent")
    report = {
        "schema": "tc-frontend-memory-v1",
        "report_kind": args.report_kind,
        "phase": args.phase,
        "fixture_id": args.fixture,
        "source": {
            "display_path": fixture["path"],
            "bytes": fixture["source_bytes"],
            "sha256": fixture["sha256"],
        },
        "build": {
            "commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
            "build_type": cmake_value(args.build_dir, "CMAKE_BUILD_TYPE") or "Release",
            "clang_version": clang_version(args.build_dir),
            "host_arch": platform.machine(),
            "os": platform.system(),
            "profile": args.profile,
            "checked": False,
            "optimization_level": optimization_level(args.build_dir),
            "toolchain_manifest_sha256": sha256(args.build_dir / "tc-toolchain.json"),
            "measurement_script_sha256": sha256(Path(__file__)),
            "binary_sha256": sha256(args.probe),
            "source_tree_sha256": source_tree_sha256(),
            "worktree_dirty": worktree_dirty(),
            "stats_build": True,
        },
        "fixture_manifest_sha256": sha256(args.manifest),
        "driver_preflight": preflight["driver_preflight"],
        "stages": full["stages"],
        "vectors": full["vectors"],
        "sem_di": full["sem_di"],
        "struct_sizes": full["struct_sizes"],
        "cli_arena_peak_bytes": max(full["cli_arena_peak_bytes"],
                                    preflight["cli_arena_peak_bytes"]),
        "builder_copied_bytes": full["stages"]["lex"]["copied"] +
                                full["stages"]["parse"]["copied"],
    }
    if args.report_kind == "observational_full":
        report.update({
            "process_peak_rss_bytes": peak_rss_bytes(),
            "wall_time_ns": int(statistics.median(item[0] for item in timings)),
            "user_time_ns": int(statistics.median(item[1] for item in timings) * 1_000_000_000),
            "system_time_ns": int(statistics.median(item[2] for item in timings) * 1_000_000_000),
        })
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--phase", required=True, choices=PHASES)
    parser.add_argument("--fixture", default="FM-00",
                        choices=("FM-00", "FM-14", "FM-15", "FM-SMALL"))
    parser.add_argument("--profile", default="aarch64-linux-user")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--fixtures-dir", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument("--probe", type=Path)
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--report-kind", choices=("deterministic_core", "observational_full"),
                        default="deterministic_core")
    parser.add_argument("--verify-repeat", action="store_true")
    parser.add_argument("--check-thresholds", action="store_true")
    parser.add_argument("--phase-spec", type=Path,
                        default=ROOT / "docs/plans/TC-PhaseSpec-0.0.52.json")
    args = parser.parse_args(argv)
    if args.probe is None:
        args.probe = args.build_dir / "tests/tc_frontend_memory_probe"
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    try:
        report = measure(args)
        if args.verify_repeat:
            require(args.report_kind == "deterministic_core",
                    "repeat verification requires deterministic_core")
            require(report == measure(args), "deterministic report repeat differs")
        summary = {"output": str(args.output), "phase": args.phase,
                   "fixture": args.fixture, "repeat": args.repeat}
        if args.check_thresholds:
            phase = load_contract_json(args.phase_spec)
            baseline = None
            baseline_observational = None
            if args.phase != "B0":
                pair = phase["measurement"]["baseline_reports"][args.fixture]
                baseline = load_contract_json(ROOT / pair["deterministic"]["path"])
                if args.report_kind == "observational_full":
                    baseline_observational = load_contract_json(
                        ROOT / pair["observational"]["path"])
            summary.update(validate_report_thresholds(
                report, phase, baseline, baseline_observational))
        atomic_write(args.output, report)
    except (BaselineError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"frontend-memory baseline: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
