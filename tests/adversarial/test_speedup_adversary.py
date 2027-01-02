#!/usr/bin/env python3
"""Adversarial checks for test scheduling, sharding and cache fail-closed behavior."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / ".tmp"
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests/tools"))

import acceptance  # noqa: E402
import backend_efficiency_stage as stage  # noqa: E402
import frontend_memory_gate_reports as memory_reports  # noqa: E402
import mutation_test as mutation  # noqa: E402
import test_impact as impact  # noqa: E402


def expect_failure(function, message: str) -> None:
    try:
        function()
    except (AssertionError, RuntimeError, ValueError, acceptance.AcceptanceError):
        return
    raise AssertionError(message)


def check_mutation_sharding() -> None:
    mutants = mutation.ordered_mutants()
    for count in (1, 2, 4, 7):
        buckets = mutation.partition_mutants(mutants, count)
        observed = sorted(item["name"] for bucket in buckets for item in bucket)
        if observed != sorted(item["name"] for item in mutants):
            raise AssertionError(f"mutation partition {count} is not exact")
    commit = "0" * 40
    records = [{
        "schema": "tc-g16-mutation-v1", "mutant": mutant["name"],
        "killed": True, "kill_kind": "test", "test_id": "adversary",
        "exit_code": 1, "expected_failure": True, "commit": commit,
        "file": mutant["file"], "target": mutant["target"],
    } for mutant in mutants]
    mutation.validate_records(records, mutants, commit)
    expect_failure(lambda: mutation.validate_records(records[:-1], mutants, commit),
                   "missing mutation record was accepted")
    expect_failure(lambda: mutation.validate_records([*records, records[0]], mutants, commit),
                   "duplicate mutation record was accepted")


def check_profile_aggregation() -> None:
    provenance = {"adversary": True}
    startup = {profile: 1 for profile in stage.perf.PROFILES}
    reports = [{"provenance": provenance, "baseline_startup_dynamic_insns": startup,
                "profiles": {profile: {}}} for profile in stage.perf.PROFILES]
    combined = stage.combine_profile_reports(reports, "Bf")
    if set(combined["profiles"]) != set(stage.perf.PROFILES):
        raise AssertionError("profile aggregate is incomplete")
    expect_failure(lambda: stage.combine_profile_reports(reports[:-1], "Bf"),
                   "missing profile report was accepted")
    expect_failure(lambda: stage.combine_profile_reports([*reports, reports[0]], "Bf"),
                   "duplicate profile report was accepted")
    changed = [dict(reports[0], provenance={"different": True}), *reports[1:]]
    expect_failure(lambda: stage.combine_profile_reports(changed, "Bf"),
                   "mismatched profile provenance was accepted")
    baseline = ROOT / "tests/fixtures/backend_efficiency/perf_workloads/b0.json"
    calibration = ROOT / "tests/fixtures/backend_efficiency/perf_workloads/calibration.json"
    with tempfile.TemporaryDirectory(prefix="speedup-baseline-", dir=TMP) as temporary:
        shared = Path(temporary) / "baseline.json"
        shutil.copyfile(baseline, shared)
        args = argparse.Namespace(
            shared_baseline=shared, baseline=baseline, calibration=calibration,
            stage="Bf", clang=shutil.which("clang"), llvm_ar=shutil.which("llvm-ar"),
            lld=shutil.which("ld.lld"), gdb=shutil.which("gdb"),
            qemu_aarch64=shutil.which("qemu-system-aarch64"),
            qemu_arm=shutil.which("qemu-system-arm"),
            qemu_riscv=shutil.which("qemu-system-riscv32"))
        stage.load_shared_baseline(args)
        payload = json.loads(shared.read_text(encoding="utf-8"))
        payload["calibration_sha256"] = "0" * 64
        shared.write_text(json.dumps(payload), encoding="utf-8")
        expect_failure(lambda: stage.load_shared_baseline(args),
                       "corrupted shared baseline was accepted")


def check_report_selectors(build_dir: Path) -> None:
    selected = memory_reports.select_reports(
        "all", ["Bfa:FM-00:deterministic_core"], False)
    if selected != [("Bfa", "FM-00", "deterministic_core")]:
        raise AssertionError("frontend memory report selector chose the wrong report")
    expect_failure(lambda: memory_reports.select_reports(
        "all", ["Bfa:FM-00:missing"], False),
        "unknown frontend memory report selector was accepted")
    with tempfile.TemporaryDirectory(prefix="speedup-report-", dir=TMP) as temporary:
        output = Path(temporary)
        with contextlib.redirect_stderr(io.StringIO()):
            status = memory_reports.main([
                "--build-dir", str(build_dir), "--output-dir", str(output),
                "--aggregate",
            ])
        if status == 0:
            raise AssertionError("empty frontend memory aggregate was accepted")


def check_acceptance_identity(build_dir: Path) -> None:
    tests = acceptance.ctest_metadata(build_dir)
    fixture_setups = acceptance.ctest_fixture_setups(build_dir)
    selected = acceptance.select_ctest_items(build_dir, [], [], [])
    selected_ids = {item.id for item in selected}
    registered_names = {test.get("name") for test in tests}
    for parent in ("adversarial.mutation", "backend.perf", "frontend.memory_baseline"):
        if parent not in registered_names:
            continue
        if parent not in selected_ids:
            raise AssertionError(f"missing aggregate parent {parent}")
        for setup in fixture_setups.get(parent, frozenset()):
            if setup in selected_ids:
                raise AssertionError(f"nested fixture {setup} was scheduled twice")
    model_hash = acceptance.duration_model_hash({"ir.unit": 0.2})
    with_model, _ = acceptance.build_identity(
        build_dir, "ctest", 1, 1, {}, None, 0, model_hash)
    without_model, _ = acceptance.build_identity(build_dir, "ctest", 1, 1, {}, None)
    if with_model == without_model:
        raise AssertionError("duration model is absent from evidence identity")
    if not any(test.get("name") == "adversarial.mutation" for test in tests):
        raise AssertionError("mutation parent is not registered")


def check_worktree_impact() -> None:
    with tempfile.TemporaryDirectory(prefix="speedup-git-", dir=TMP) as temporary:
        repo = Path(temporary)
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.email", "speedup@example.invalid"],
                       cwd=repo, check=True)
        subprocess.run(["git", "config", "user.name", "Speedup Adversary"],
                       cwd=repo, check=True)
        tracked = repo / "src/frontend/lex.c"
        tracked.parent.mkdir(parents=True)
        tracked.write_text("original\n", encoding="utf-8")
        subprocess.run(["git", "add", "src/frontend/lex.c"], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-qm", "baseline"], cwd=repo, check=True)
        tracked.write_text("changed\n", encoding="utf-8")
        staged = repo / "src/frontend/parse.c"
        staged.write_text("staged\n", encoding="utf-8")
        subprocess.run(["git", "add", "src/frontend/parse.c"], cwd=repo, check=True)
        untracked = repo / "src/vm/new.c"
        untracked.parent.mkdir(parents=True)
        untracked.write_text("untracked\n", encoding="utf-8")
        changed = set(impact.changed_files(None, "HEAD", True, repo))
        expected = {"src/frontend/lex.c", "src/frontend/parse.c", "src/vm/new.c"}
        if changed != expected:
            raise AssertionError(f"worktree impact missed paths: {expected - changed}")
    lexer = impact.classify(["src/frontend/lex.c"])
    if lexer["full"] or "backend.perf" in impact.select(
            ["frontend.unit", "backend.perf"], lexer)["selected"]:
        raise AssertionError("lexer impact selection leaked into backend suites")
    if not impact.classify(["src/unknown/new.c"])["full"]:
        raise AssertionError("unmapped impact path did not fail closed")


def check_resource_policy(build_dir: Path) -> None:
    allowed_serial = {
        "frontend.memory_time",
        "frontend.memory_baseline.Bfa.FM-00.observational_full",
        "frontend.memory_baseline.Bfa.FM-SMALL.observational_full",
        "frontend.memory_baseline.Bfa.FM-14.observational_full",
        "frontend.memory_baseline.Bfa.FM-15.observational_full",
        "frontend.memory_baseline.Bfb.FM-14.observational_full",
        "frontend.memory_baseline.Bfb.FM-15.observational_full",
    }
    locked = set()
    tests = acceptance.ctest_metadata(build_dir)
    registered_names = {test.get("name") for test in tests}
    for test in tests:
        name = test.get("name", "")
        properties = acceptance.test_properties(test)
        if properties.get("RUN_SERIAL", False) and name not in allowed_serial:
            raise AssertionError(f"unnecessary RUN_SERIAL remains on {name}")
        locks = properties.get("RESOURCE_LOCKS", [])
        if isinstance(locks, str):
            locks = locks.split(";")
        if "tc-heavy" in locks:
            locked.add(name)
        if name.startswith("adversarial.mutation.") or name.startswith("backend.perf."):
            groups = properties.get("RESOURCE_GROUPS", [])
            slots = sum(requirement.get("slots", 0) for group in groups
                        for requirement in group.get("requirements", []))
            if slots != 1 or properties.get("RUN_SERIAL", False):
                raise AssertionError(f"shard {name} does not use one isolated CPU slot")
    expected_locks = {"frontend.performance_source_files", "adversarial.runtime_layout",
                      "conformance.s10_long_branch"} & registered_names
    if locked != expected_locks:
        raise AssertionError("tc-heavy resource lock membership drifted")


def check_cache_fail_closed() -> None:
    presets = json.loads((ROOT / "CMakePresets.json").read_text(encoding="utf-8"))
    configure = {item["name"]: item for item in presets["configurePresets"]}
    cached = configure.get("macos-dev-cache", {})
    if cached.get("generator") != "Ninja" or \
            cached.get("cacheVariables", {}).get("TC_COMPILER_CACHE") != "AUTO":
        raise AssertionError("cached preset wiring is invalid")
    with tempfile.TemporaryDirectory(prefix="speedup-cache-", dir=TMP) as temporary:
        root = Path(temporary)
        bin_dir = root / "bin"
        bin_dir.mkdir()
        launcher = bin_dir / "ccache"
        launcher.write_text("#!/bin/sh\nexec \"$@\"\n", encoding="utf-8")
        launcher.chmod(0o755)
        environment = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
        build = root / "build"
        configured = subprocess.run([
            "cmake", "-S", str(ROOT), "-B", str(build),
            "-DCMAKE_C_COMPILER=clang", "-DTC_ENABLE_AOT_TESTS=OFF",
            "-DTC_COMPILER_CACHE=CCACHE",
        ], cwd=ROOT, capture_output=True, text=True, timeout=60, check=False,
            env=environment)
        if configured.returncode != 0:
            raise AssertionError("valid compiler cache configuration failed")
        cache_text = (build / "CMakeCache.txt").read_text(encoding="utf-8")
        if f"CMAKE_C_COMPILER_LAUNCHER:FILEPATH={launcher}" not in cache_text:
            raise AssertionError("compiler cache launcher was not recorded")
        manifest = json.loads((build / "tc-toolchain.json").read_text(encoding="utf-8"))
        if "compiler-cache" in manifest["tools"]:
            raise AssertionError("compiler cache leaked into the semantic toolchain manifest")
        disabled = subprocess.run([
            "cmake", "-S", str(ROOT), "-B", str(build),
            "-DTC_COMPILER_CACHE=OFF",
        ], cwd=ROOT, capture_output=True, text=True, timeout=60, check=False)
        if disabled.returncode != 0:
            raise AssertionError("disabling compiler cache failed")
        cache_text = (build / "CMakeCache.txt").read_text(encoding="utf-8")
        if "CMAKE_C_COMPILER_LAUNCHER:FILEPATH=\n" not in cache_text:
            raise AssertionError("disabling compiler cache left the managed launcher active")
        manifest = json.loads((build / "tc-toolchain.json").read_text(encoding="utf-8"))
        if "compiler-cache" in manifest["tools"]:
            raise AssertionError("disabled compiler cache remained in the manifest")
        result = subprocess.run([
            "cmake", "-S", str(ROOT), "-B", str(root / "invalid-build"),
            "-DCMAKE_C_COMPILER=clang", "-DTC_ENABLE_AOT_TESTS=OFF",
            "-DTC_COMPILER_CACHE=definitely-missing-speedup-cache",
        ], cwd=ROOT, capture_output=True, text=True, timeout=60, check=False)
        if result.returncode == 0 or "was not found" not in result.stderr:
            raise AssertionError("missing compiler cache did not fail closed")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build_dir", nargs="?", default=".tmp/build", type=Path)
    args = parser.parse_args()
    build_dir = args.build_dir.resolve()
    TMP.mkdir(parents=True, exist_ok=True)
    check_mutation_sharding()
    check_profile_aggregation()
    check_report_selectors(build_dir)
    check_acceptance_identity(build_dir)
    check_worktree_impact()
    check_resource_policy(build_dir)
    check_cache_fail_closed()
    print("test speedup adversary: all fail-closed checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
