#!/usr/bin/env python3
"""Validate CMake presets, the unified runner, and the fixed CTest label set."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
ALLOWED = {
    "unit", "conformance", "determinism", "toolchain", "aot", "slow", "fast", "evidence",
    "evidence-lane-0", "evidence-lane-1", "evidence-lane-2", "evidence-lane-3",
}
FAST_FORBIDDEN = re.compile(
    r"(^|\.)(gdb|qemu|aot_debug|debug_smoke|codegen_invariance)|"
    r"long_branch|longterm|frontend_scale|fuzz|release\.s10_audit"
)
FIXED_LABELS = {
    "t1.observe": {"unit", "toolchain", "fast"},
    "t4.diag": {"unit", "toolchain", "fast"},
    "toolchain.diag_json": {"unit", "toolchain", "fast"},
    "determinism.s1_runner": {"determinism", "toolchain", "fast"},
    "toolchain.performance_baseline": {"toolchain", "aot"},
    "toolchain.runtime_size_fixtures": {"toolchain", "fast"},
    "toolchain.arena_prototype": {"toolchain", "slow"},
    "toolchain.size_baseline": {"toolchain", "aot", "slow"},
    "toolchain.runtime_layout": {"toolchain", "aot", "slow"},
    "runtime.allocator": {"unit", "fast"},
    "conformance.s11_artifact": {"conformance", "aot", "slow"},
    "conformance.s11_runtime_alloc": {"conformance", "aot", "slow"},
    "determinism.s11": {"conformance", "aot", "slow"},
    "adversarial.runtime_layout": {"toolchain", "aot", "slow"},
    "adversarial.semantics_oracle": {"unit", "fast"},
    "adversarial.diagnostics": {"conformance", "fast"},
    "adversarial.pointer_state": {"conformance", "fast"},
    "adversarial.frontend_local_index": {"toolchain", "fast"},
    "adversarial.frontend_member_index": {"toolchain", "fast"},
    "adversarial.frontend_source_file": {"toolchain", "aot", "slow"},
    "adversarial.filesystem": {"toolchain", "fast"},
    "adversarial.security_hardening": {"toolchain", "fast"},
    "adversarial.release_workflow": {"toolchain", "fast"},
    "adversarial.runtime_size": {"toolchain", "fast"},
    "adversarial.mutation": {"toolchain", "slow"},
    "adversarial.backend_efficiency_m2": {"toolchain", "aot", "slow"},
    "adversarial.backend_efficiency_m4": {"toolchain", "aot", "slow"},
    "toolchain.backend_efficiency_fp_state": {"toolchain", "aot", "slow"},
    "backend.perf": {"toolchain", "aot", "slow", "evidence", "evidence-lane-0"},
    "toolchain.backend_efficiency_perf": {
        "toolchain", "aot", "slow", "evidence", "evidence-lane-3"},
    "adversarial.harness_timeout": {"toolchain", "fast"},
    "harness.selftest_stress": {"conformance", "slow"},
    "toolchain.inline_asm_fd": {"toolchain", "fast"},
    "adversarial.inline_asm_gate": {"toolchain", "fast"},
    "adversarial.inline_asm_m0b": {"toolchain", "fast"},
    "toolchain.inline_asm_m0a": {"toolchain", "aot", "slow"},
    "toolchain.inline_asm_b0": {"toolchain", "aot", "slow"},
    "frontend.inline_asm": {"unit", "fast"},
    "ir.asm_intrinsics": {"unit", "fast"},
    "runtime.intrinsics": {"unit", "fast"},
    "backend.inline_asm_shape": {"conformance", "aot", "slow"},
    "backend.asm_execution": {"conformance", "aot", "slow"},
    "conformance.s12_inline_asm": {"conformance", "aot", "slow"},
    "determinism.s12": {"conformance", "aot", "slow"},
    "adversarial.inline_asm": {"toolchain", "aot", "slow"},
    "toolchain.implementation_evidence": {"toolchain", "fast"},
    "toolchain.source_size": {"toolchain", "fast"},
    "toolchain.frontend_memory_evidence": {"toolchain", "fast"},
    "toolchain.frontend_memory_attestation": {"toolchain", "fast"},
    "frontend.memory_preflight_fd": {"toolchain", "fast"},
    "frontend.memory_di": {"unit", "toolchain", "fast"},
    "frontend.memory_di_w32": {"unit", "toolchain", "fast"},
    "frontend.memory_lifecycle": {"unit", "toolchain", "fast"},
    "frontend.memory_baseline": {"toolchain", "slow", "evidence", "evidence-lane-3"},
    "frontend.memory_stress": {"toolchain", "slow", "evidence", "evidence-lane-1"},
    "frontend.memory_time": {"toolchain", "slow", "evidence", "evidence-lane-3"},
    "frontend.memory_reproducible": {"toolchain", "slow", "evidence", "evidence-lane-3"},
    "frontend.memory_preflight": {"unit", "slow", "evidence", "evidence-lane-2"},
    "adversarial.frontend_memory_lifecycle": {"toolchain", "fast"},
    "toolchain.frontend_performance_contract": {"toolchain", "fast"},
    "toolchain.frontend_performance_fixtures": {"toolchain", "fast"},
    "toolchain.frontend_performance_evidence": {"toolchain", "fast"},
    "frontend.performance_unit": {"unit", "toolchain", "fast"},
    "frontend.performance_scale": {"toolchain", "slow"},
    "frontend.performance_time": {"toolchain", "slow"},
    "frontend.performance_reproducible": {"toolchain", "slow"},
    "frontend.performance_source_files": {"toolchain", "slow"},
    "frontend.performance_final": {"toolchain", "slow"},
    "adversarial.frontend_performance": {"toolchain", "slow"},
    "adversarial.frontend_performance_mutations": {"toolchain", "slow"},
}
TOTAL_CTESTS = 204
FAST_CTESTS = 108
INTERNAL_PARALLEL_TESTS = {
    "adversarial.module_path",
    "adversarial.enum",
    "adversarial.conditional",
    "adversarial.frontend_performance_mutations",
    "harness.selftest_stress",
    "frontend.performance_scale",
    "frontend.performance_time",
    "frontend.performance_final",
    "frontend.performance_reproducible",
    "frontend.memory_reproducible",
    "frontend.memory_stress",
    "frontend.memory_preflight",
    "toolchain.size_baseline",
    "toolchain.runtime_layout",
    "toolchain.backend_efficiency_perf",
    "conformance.s11_artifact",
    "conformance.s11_runtime_alloc",
    "conformance.s9_arm32",
    "conformance.s10_riscv32",
    "conformance.s10_abi_fuzz",
    "determinism.s1",
    "determinism.s2s3",
    "determinism.s4",
    "determinism.s5",
    "determinism.s6",
    "harness.conformance",
    "toolchain.acceptance",
}
CHECKS = 0
FAILS = 0


def check(condition: bool, message: str) -> None:
    global CHECKS, FAILS
    CHECKS += 1
    if not condition:
        FAILS += 1
        print(f"FAIL: {message}")


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} BUILD_DIR", file=sys.stderr)
        return 2
    build_dir = Path(sys.argv[1]).resolve()
    try:
        presets = json.loads((ROOT / "CMakePresets.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"FAIL: cannot read CMakePresets.json: {exc}")
        return 1
    check(presets.get("version") == 3, "preset schema version is 3")
    configure = {item.get("name"): item for item in presets.get("configurePresets", [])}
    build = {item.get("name"): item for item in presets.get("buildPresets", [])}
    test = {item.get("name"): item for item in presets.get("testPresets", [])}
    for name in ("fast", "ci", "release", "macos-dev", "macos-dev-full",
                 "macos-dev-cache"):
        check(name in configure, f"missing configure preset {name}")
        check(name in build, f"missing build preset {name}")
        check(name in test, f"missing test preset {name}")
        if name in configure:
            check(".tmp/" in configure[name].get("binaryDir", ""),
                  f"preset {name} builds beneath .tmp")
    check(test.get("fast", {}).get("filter", {}).get("include", {}).get("label") == "^fast$",
          "fast test preset selects the fast label")
    for name in ("macos-dev", "macos-dev-full", "macos-dev-cache"):
        variables = configure[name].get("cacheVariables", {})
        check(variables.get("CMAKE_BUILD_TYPE") == "Release",
              f"{name} uses Release builds")
        check(variables.get("TC_FRONTEND_MEMORY_STATS") == "ON",
              f"{name} enables frontend memory statistics")
        expected_internal = 2 if name == "macos-dev-full" else 4
        check(variables.get("TC_TEST_JOBS") == str(expected_internal),
              f"{name} bounds internal test parallelism")
        expected_jobs = 2 if name == "macos-dev-full" else 4
        check(test[name].get("execution", {}).get("jobs") == expected_jobs,
              f"{name} uses {expected_jobs} CTest jobs")
        if name == "macos-dev-full":
            check(variables.get("TC_FRONTEND_PERFORMANCE_TIME_BUILD") ==
                  "${sourceDir}/.tmp/build-macos-dev-full-time",
                  "macOS full preset binds the Stats-OFF companion build")
        if name == "macos-dev-cache":
            check(configure[name].get("generator") == "Ninja",
                  "cached macOS preset uses Ninja")
            check(variables.get("TC_COMPILER_CACHE") == "AUTO",
                  "cached macOS preset enables automatic compiler cache discovery")
    check(test["macos-dev"].get("filter", {}).get("include", {}).get("label") == "^fast$",
          "macOS dev preset selects the fast label")
    check(test["macos-dev-cache"].get("filter", {}).get("include", {}).get("label") ==
          "^fast$", "cached macOS dev preset selects the fast label")
    check("filter" not in test["macos-dev-full"],
          "macOS full dev preset retains the complete selection")
    ci_execution = test.get("ci", {}).get("execution", {})
    ci_filter = test.get("ci", {}).get("filter", {})
    check("exclude" not in ci_execution,
          "ci test preset does not put exclude under execution")
    check(ci_filter.get("exclude", {}).get("name") ==
          "conformance.s10_long_branch",
          "ci test preset excludes long_branch through filter")

    root_cmake = (ROOT / "CMakeLists.txt").read_text(encoding="utf-8")
    for setting in ("set(CMAKE_C_STANDARD 11)",
                    "set(CMAKE_C_STANDARD_REQUIRED ON)",
                    "set(CMAKE_C_EXTENSIONS OFF)",
                    "set(CMAKE_EXPORT_COMPILE_COMMANDS ON)"):
        check(setting in root_cmake, f"CMake enforces {setting}")
    src_cmake = (ROOT / "src" / "CMakeLists.txt").read_text(encoding="utf-8")
    check(src_cmake.count("-std=c11") == 3,
          "all three target runtime profiles explicitly compile as C11")
    check("-std=gnu" not in root_cmake and "-std=gnu" not in src_cmake,
          "CMake does not select GNU C language modes")

    compile_commands_path = build_dir / "compile_commands.json"
    check(compile_commands_path.is_file(), "compile_commands.json is exported")
    if compile_commands_path.is_file():
        commands = json.loads(compile_commands_path.read_text(encoding="utf-8"))
        check(bool(commands), "compile command database is nonempty")
        for item in commands:
            arguments = item.get("arguments") or shlex.split(item.get("command", ""))
            check("-c" in arguments and "-std=c11" in arguments,
                  f"host compile uses required C11 mode: {item.get('file', '?')}")
            check(not any(arg.startswith("-std=gnu") for arg in arguments),
                  f"host compile does not use GNU C mode: {item.get('file', '?')}")

    manifest_path = build_dir / "tc-toolchain.json"
    check(manifest_path.is_file(), "configure writes tc-toolchain.json")
    manifest_tools = {}
    test_jobs = None
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            manifest = {}
        check(manifest.get("schema") == 1, "toolchain manifest schema is 1")
        raw_tools = manifest.get("tools")
        if isinstance(raw_tools, dict):
            manifest_tools = raw_tools
        check(isinstance(raw_tools, dict), "toolchain manifest has a tools object")
        cache_path = build_dir / "CMakeCache.txt"
        cache_text = (cache_path.read_text(encoding="utf-8", errors="replace")
                      if cache_path.is_file() else "")

        def cache_value(name: str) -> str | None:
            match = re.search(rf"(?m)^{re.escape(name)}:[^=]+=(.*)$", cache_text)
            return match.group(1) if match else None

        test_jobs = cache_value("TC_TEST_JOBS")
        check(test_jobs is not None and re.fullmatch(r"[1-9][0-9]*", test_jobs) is not None,
              "TC_TEST_JOBS is a positive integer")
        resource_path = build_dir / "ctest-resources.json"
        check(resource_path.is_file(), "configure writes ctest-resources.json")
        if resource_path.is_file():
            try:
                resource_spec = json.loads(resource_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                resource_spec = {}
            version = resource_spec.get("version", {})
            check(version == {"major": 1, "minor": 0},
                  "CTest resource spec uses schema version 1.0")
            local = resource_spec.get("local", [])
            cpus = local[0].get("cpus", []) if isinstance(local, list) and \
                len(local) == 1 and isinstance(local[0], dict) else []
            check(isinstance(cpus, list) and len(cpus) == 1 and
                  isinstance(cpus[0], dict) and
                  cpus[0].get("slots") == int(test_jobs or "0"),
                  "CTest resource spec exposes TC_TEST_JOBS CPU slots")

        for tool, variable in (("clang", "TC_TARGET_CLANG"),
                               ("llvm-ar", "TC_LLVM_ARCHIVER"),
                               ("llvm-nm", "TC_LLVM_NM"),
                               ("ld.lld", "TC_LLD")):
            expected = cache_value(variable)
            if expected:
                check(manifest_tools.get(tool) == expected,
                      f"toolchain manifest records CMake-selected {tool}")

    probe_code = (
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "import toolchain; print(toolchain.which('clang'))"
    )
    polluted = dict(os.environ)
    polluted["PATH"] = os.pathsep.join(("/usr/bin", "/bin"))
    polluted["TC_TOOLCHAIN_JSON"] = str(manifest_path)
    polluted["TC_BUILD_DIR"] = str(build_dir)
    polluted.pop("TC_TARGET_CLANG", None)
    expected_clang = manifest_tools.get("clang")
    if expected_clang:
        probe = subprocess.run(
            [sys.executable, "-c", probe_code, str(ROOT / "tests")],
            cwd=ROOT, env=polluted, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, check=False)
        check(probe.returncode == 0 and
              probe.stdout.decode("utf-8", "replace").strip() == expected_clang,
              "toolchain resolver prefers the manifest over a polluted PATH")

        executed = subprocess.run(
            [sys.executable, str(ROOT / "tests/run.py"),
             "--build-dir", str(build_dir), "--exec", "--",
             sys.executable, "-c", probe_code, str(ROOT / "tests")],
            cwd=ROOT, env=polluted, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, check=False)
        check(executed.returncode == 0 and
              executed.stdout.decode("utf-8", "replace").strip() == expected_clang,
              "tests/run.py --exec uses the configured toolchain")

        layout_probe = ROOT / "tests/unit/rt_alloc_layout_probe.c"
        for label, flags in (
            ("ARM32 ILP32", ["-target", "thumbv7em-none-eabihf",
                             "-mcpu=cortex-m7", "-mfloat-abi=softfp",
                             "-mfpu=fpv5-d16"]),
            ("RISC-V32 ILP32", ["-target", "riscv32-unknown-elf",
                                "-march=rv32imafdc", "-mabi=ilp32"]),
        ):
            compiled = subprocess.run(
                [expected_clang, "-std=c11", "-fsyntax-only",
                 f"-I{ROOT / 'src'}", *flags, str(layout_probe)],
                cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                check=False)
            check(compiled.returncode == 0,
                  f"{label} runtime allocator layout assertions pass")

    with tempfile.TemporaryDirectory(prefix="toolchain-env-",
                                     dir=ROOT / ".tmp") as temporary:
        work = Path(temporary)
        fake = work / "clang"
        fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake.chmod(0o755)
        fake_manifest = work / "tc-toolchain.json"
        fake_manifest.write_text(json.dumps({"schema": 1,
                                             "tools": {"clang": str(fake)}}),
                                 encoding="utf-8")
        fake_env = dict(polluted)
        fake_env["TC_TOOLCHAIN_JSON"] = str(fake_manifest)
        fake_probe = subprocess.run(
            [sys.executable, "-c", probe_code, str(ROOT / "tests")],
            cwd=ROOT, env=fake_env, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, check=False)
        check(fake_probe.returncode == 0 and
              fake_probe.stdout.decode("utf-8", "replace").strip() == str(fake),
              "toolchain manifest wins over PATH for synthetic tools")

        custom_build = work / "custom-build"
        vm = custom_build / "src" / "driver" / "tc-vm"
        vm.parent.mkdir(parents=True)
        vm.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        vm.chmod(0o755)
        custom_manifest = custom_build / "tc-toolchain.json"
        custom_manifest.write_text(fake_manifest.read_text(encoding="utf-8"),
                                   encoding="utf-8")
        product_env = dict(polluted)
        product_env["TC_BUILD_DIR"] = str(custom_build)
        product_env["TC_TOOLCHAIN_JSON"] = str(custom_manifest)
        product_env["PATH"] = "/usr/bin:/bin"
        product_env.pop("TC_VM", None)
        product_probe = subprocess.run(
            [sys.executable, "-c",
             "import sys; sys.path.insert(0, sys.argv[1]); "
             "import toolchain; print(toolchain.which('tc-vm'))", str(ROOT / "tests")],
            cwd=ROOT, env=product_env, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, check=False)
        check(product_probe.returncode == 0 and
              product_probe.stdout.decode("utf-8", "replace").strip() == str(vm),
              "product tools resolve from TC_BUILD_DIR")

        empty = work / "empty"
        empty.mkdir()
        missing_manifest = subprocess.run(
            [sys.executable, str(ROOT / "tests/run.py"),
             "--build-dir", str(empty), "--exec", "--",
             sys.executable, "-c", "pass"],
            cwd=ROOT, env=polluted, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, check=False)
        check(missing_manifest.returncode == 70 and
              b"manifest not found" in missing_manifest.stderr,
              "missing toolchain manifest fails closed")

        empty_manifest = work / "empty-toolchain.json"
        empty_manifest.write_text(json.dumps({"schema": 1, "tools": {}}),
                                  encoding="utf-8")
        missing_env = dict(polluted)
        missing_env["TC_TOOLCHAIN_JSON"] = str(empty_manifest)
        missing_env["PATH"] = str(empty)
        missing_tool = subprocess.run(
            [sys.executable, "-c", probe_code, str(ROOT / "tests")],
            cwd=ROOT, env=missing_env, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, check=False)
        check(missing_tool.returncode != 0 and
              b"not found" in missing_tool.stderr,
              "missing configured tool fails closed")

    no_command = subprocess.run(
        [sys.executable, str(ROOT / "tests/run.py"), "--exec"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    check(no_command.returncode == 2, "tests/run.py --exec requires a command")
    closeout = subprocess.run(
        [sys.executable, str(ROOT / "tests/closeout.py"),
         "--build-dir", str(build_dir), "--list"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    check(closeout.returncode == 0 and
          len(closeout.stdout.decode("utf-8", "replace").splitlines()) == 51,
          "tests/closeout.py lists all 51 closing checks")
    static_only_list = subprocess.run(
        [sys.executable, str(ROOT / "tests/closeout.py"),
         "--build-dir", str(build_dir), "--phase", "static", "--list"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    check(static_only_list.returncode == 0 and
          len(static_only_list.stdout.decode("utf-8", "replace").splitlines()) == 51,
          "tests/closeout.py --phase static lists the 51 closing checks")
    gates_only_list = subprocess.run(
        [sys.executable, str(ROOT / "tests/closeout.py"),
         "--build-dir", str(build_dir), "--phase", "gates", "--list"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    check(gates_only_list.returncode == 0 and
          len(gates_only_list.stdout.decode("utf-8", "replace").splitlines()) == 2,
          "tests/closeout.py --phase gates lists the two automation gates")
    no_build_docs = subprocess.run(
        [sys.executable, str(ROOT / "tests/tools/docs_cleanup_check.py"),
         str(build_dir / "no-such-build-directory")],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    check(no_build_docs.returncode == 0,
          "docs.cleanup fallback counts pass without a build directory")
    docs_selftest = subprocess.run(
        [sys.executable, str(ROOT / "tests/tools/docs_cleanup_check.py"), "--selftest"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    check(docs_selftest.returncode == 0,
          "docs.cleanup external-evidence independence selftest passes")
    privilege_check = subprocess.run(
        [sys.executable, str(ROOT / "tests/harness/privilege.py")],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    check(privilege_check.returncode == 0,
          "permission-negative child privilege selftest passes")

    evidence_collector = subprocess.run(
        [sys.executable, str(ROOT / "tests/tools/review_evidence_collect.py"), "--selftest"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    check(evidence_collector.returncode == 0,
          "review evidence collector selftest passes")

    evidence_checker = ROOT / "tests/tools/review_evidence_check.py"
    for arguments in (["--selftest"], ["--check", str(
            ROOT / "tests/fixtures/adversarial_review/schema-example.json")]):
        evidence_result = subprocess.run(
            [sys.executable, str(evidence_checker), *arguments],
            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
            check=False)
        check(evidence_result.returncode == 0,
              f"review evidence schema gate passes: {arguments}")
    closeout_text = (ROOT / "tests/closeout.py").read_text(encoding="utf-8")
    invalid_base = subprocess.run(
        [sys.executable, str(ROOT / "tests/closeout.py"),
         "--build-dir", str(build_dir), "--base", "not-a-revision", "--list"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    check(invalid_base.returncode == 2,
          "closeout rejects an invalid branch-diff base")
    missing_git_env = dict(os.environ)
    missing_git_env["PATH"] = "/nonexistent"
    missing_git = subprocess.run(
        [sys.executable, str(ROOT / "tests/closeout.py"),
         "--build-dir", str(build_dir), "--base", "HEAD", "--list"],
        cwd=ROOT, env=missing_git_env, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, check=False)
    check(missing_git.returncode == 70,
          "closeout maps a missing git executable to unavailable status")
    closeout_spec = importlib.util.spec_from_file_location(
        "closeout_gate_model", ROOT / "tests/closeout.py")
    closeout_module = importlib.util.module_from_spec(closeout_spec)
    assert closeout_spec.loader is not None
    closeout_spec.loader.exec_module(closeout_module)
    base_commit = "a" * 40
    gates = closeout_module.automation_gates(build_dir, base_commit)
    check(len(gates) == 3 and gates[-1][0] == "branch diff --check" and
          gates[-1][1] == ["git", "diff", "--check", f"{base_commit}..HEAD"],
          "closeout --base adds the committed branch-diff gate")
    for required in ('"--gates-only"', '"--base"', '"--phase"',
                     '"--reuse-gates"', '"--no-reuse-gates"', '"--gate-shards"',
                     '"--static-shards"', '"--resume-static"',
                     '"--no-resume-static"', 'run_acceptance_gates',
                     'run_acceptance_static', 'r"^adversarial\\."',
                     '["git", "diff", "--check", "HEAD"]'):
        check(required in closeout_text,
              f"closeout automation gate is wired: {required}")
    acceptance_text = (ROOT / "tests" / "acceptance.py").read_text(encoding="utf-8")
    for required in ('"--mode"', '"--weight-mode"', 'def run_single(',
                     'def execute_ctest_batch(', 'itemized=itemized',
                     '"--max-seconds"', 'def check_deadline(',
                     'def check_item_budget(',
                     'def reuse_closeout_records(', 'def execute_command_items(',
                     'def history_duration_model('):
        check(required in acceptance_text,
              f"acceptance scheduling/reuse is wired: {required}")
    bundle_text = (ROOT / "tests" / "tools" / "acceptance_bundle.py").read_text(
        encoding="utf-8")
    for required in ("def create_bundle(", "def verify_bundle(",
                     "def verify_attestation("):
        check(required in bundle_text,
              f"acceptance bundle verification is wired: {required}")
    for schema in ("acceptance-bundle-manifest.schema.json",
                   "acceptance-bundle-provenance.schema.json"):
        check((ROOT / "docs" / "gates" / "schemas" / schema).is_file(),
              f"acceptance bundle schema is missing: {schema}")
    impact_text = (ROOT / "tests" / "tools" / "test_impact.py").read_text(
        encoding="utf-8")
    for required in ("def classify(", "def select(", "def selftest(",
                     "empty change set", "failing closed to full"):
        check(required in impact_text,
              f"PR impact analysis is wired: {required}")
    for workflow in ("ci.yml", "asan.yml"):
        text = (ROOT / ".github/workflows" / workflow).read_text(encoding="utf-8")
        check("Run adversarial and diff gate" in text,
              f"{workflow} runs the explicit adversarial gate")
        check("--phase aggregate" in text,
              f"{workflow} aggregates matrix shard evidence")
        check("--evidence-shards 4" in text,
              f"{workflow} reserves evidence lane shards")
        check("build-artifact.py pack" in text and
              "build-artifact.py unpack" in text,
              f"{workflow} uses verified build archives")
    artifact_script = ROOT / ".github/scripts/build-artifact.py"
    check(artifact_script.is_file(), "build artifact pack/unpack script exists")
    if artifact_script.is_file():
        artifact_selftest = subprocess.run(
            [sys.executable, str(artifact_script), "selftest"],
            cwd=ROOT, check=False, capture_output=True, text=True)
        check(artifact_selftest.returncode == 0,
              "build artifact pack/unpack selftest failed")
    asan_text = (ROOT / ".github/workflows/asan.yml").read_text(encoding="utf-8")
    for required in ("build-asan:", "name: build-linux-asan",
                     "asan-core-shards:", "asan-evidence-shards:",
                     "asan-gates-shards:"):
        check(required in asan_text,
              f"ASan build/matrix reuse is wired: {required}")
    check(".github/scripts/asan-options.sh" in asan_text,
          "ASan workflow selects platform options through the shared script")
    check("ASAN_OPTIONS: detect_leaks=1" not in asan_text,
          "ASan workflow does not hard-code Linux leak detection")
    asan_options = ROOT / ".github/scripts/asan-options.sh"
    check(asan_options.is_file(), "shared ASan options script exists")
    if asan_options.is_file():
        with tempfile.TemporaryDirectory(prefix="asan-options-",
                                         dir=ROOT / ".tmp") as temporary:
            fake_bin = Path(temporary)
            fake_uname = fake_bin / "uname"
            for platform, expected in (
                    ("Darwin", "detect_leaks=0:halt_on_error=1\n"),
                    ("Linux", "detect_leaks=1:halt_on_error=1\n")):
                fake_uname.write_text(
                    f"#!/bin/sh\nprintf '%s\\n' '{platform}'\n", encoding="utf-8")
                fake_uname.chmod(0o755)
                environment = dict(os.environ)
                environment["PATH"] = str(fake_bin) + os.pathsep + environment.get("PATH", "")
                result = subprocess.run(
                    ["sh", str(asan_options)], cwd=ROOT, env=environment,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
                check(result.returncode == 0 and
                      result.stdout.decode("utf-8", "replace") == expected and
                      not result.stderr,
                      f"ASan options select the expected {platform} policy")
            fake_uname.write_text("#!/bin/sh\nprintf '%s\\n' 'FreeBSD'\n",
                                  encoding="utf-8")
            fake_uname.chmod(0o755)
            environment = dict(os.environ)
            environment["PATH"] = str(fake_bin) + os.pathsep + environment.get("PATH", "")
            unsupported = subprocess.run(
                ["sh", str(asan_options)], cwd=ROOT, env=environment,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            check(unsupported.returncode != 0 and
                  b"unsupported ASan platform" in unsupported.stderr,
                  "ASan options fail closed on unsupported platforms")
    release_text = (ROOT / ".github/workflows/release.yml").read_text(
        encoding="utf-8")
    check("Verify candidate acceptance bundles" in release_text,
          "release workflow verifies candidate acceptance bundles")
    check("Run release-only verification" in release_text,
          "release workflow retains release-only verification")
    ci_text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    for required in ("test-pr:", "test-host:", "tests/tools/test_impact.py",
                     "if: github.event_name == 'pull_request'",
                     "build-linux-stats:", "test-core-shards:",
                     "test-evidence-shards:",
                     "test-gates-shards:", "name: build-macos-stats",
                     "name: acceptance-reports-core-Linux\n          path: .tmp/acceptance/ci-closeout"):
        check(required in ci_text,
              f"CI layered verification is wired: {required}")
    nightly_text = (ROOT / ".github/workflows/nightly.yml").read_text(
        encoding="utf-8")
    for required in ("schedule:", "backend\\.perf", "conformance\\.s10_longterm",
                     "s8_abi_fuzz.py", "s10_abi_fuzz.py"):
        check(required in nightly_text,
              f"nightly verification is wired: {required}")

    gnu_sources = []
    default_sources = []
    forbidden_sources = []
    non_format_attributes = []
    section_attribute_sources = {
        "src/backend/common/runtime_input.c",
        "src/backend/common/runtime_core.c",
        "src/backend/common/runtime_memory.c",
        "src/backend/common/rt_alloc_int.c",
        "src/backend/common/rt_alloc_float.c",
    }
    missing_xopen_sources = []
    macro_pattern = re.compile(r"^\s*#\s*define\s+(_GNU_SOURCE|_DEFAULT_SOURCE)\b",
                               re.MULTILINE)
    xopen_pattern = re.compile(r"^\s*#\s*define\s+_XOPEN_SOURCE\s+700\b",
                               re.MULTILINE)
    realpath_pattern = re.compile(r"\brealpath\s*\(")
    forbidden_pattern = re.compile(
        r"\b(?:__builtin_(?:add|sub|mul)_overflow|__builtin_clz(?:ll)?|"
        r"__int128|mkstemps|renameatx_np|MSG_NOSIGNAL)\b|"
        r"__attribute__\s*\(\(\s*(?:noreturn|aligned)\b"
    )
    attribute_pattern = re.compile(r"__attribute__\s*\(\(\s*([a-z_]+)")
    for directory in (ROOT / "src", ROOT / "tests"):
        for source in sorted(directory.rglob("*")):
            if source.suffix not in {".c", ".h"}:
                continue
            text = source.read_text(encoding="utf-8")
            macros = macro_pattern.findall(text)
            relative = source.relative_to(ROOT).as_posix()
            if "_GNU_SOURCE" in macros:
                gnu_sources.append(relative)
            if "_DEFAULT_SOURCE" in macros:
                default_sources.append(relative)
            if forbidden_pattern.search(text):
                forbidden_sources.append(relative)
            if realpath_pattern.search(text) and not xopen_pattern.search(text):
                missing_xopen_sources.append(relative)
            for attribute in attribute_pattern.findall(text):
                if attribute == "format":
                    continue
                if attribute == "section" and relative in section_attribute_sources:
                    continue
                non_format_attributes.append(f"{relative}: {attribute}")
    check(gnu_sources == ["src/driver/aot_build.c", "src/vm/gdb_peer.c"],
          "GNU feature exposure is limited to the Linux executable-path fallback and GDB peer credentials")
    check(default_sources == [],
          "translation units do not enable the broad glibc default feature set")
    check(forbidden_sources == [],
          f"portable C11/POSIX replacements are not bypassed: {forbidden_sources}")
    check(missing_xopen_sources == [],
          f"realpath users enable X/Open 700 declarations: {missing_xopen_sources}")
    check(non_format_attributes == [],
          "compiler attributes are limited to format checking and frozen "
          f"runtime sections: {non_format_attributes}")

    result = subprocess.run(
        ["ctest", "--test-dir", str(build_dir), "--show-only=json-v1"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    check(result.returncode == 0, "ctest --show-only=json-v1 succeeds")
    if result.returncode != 0:
        return 1
    report = json.loads(result.stdout.decode("utf-8"))
    tests = report.get("tests", [])
    check(bool(tests), "CTest registers tests")
    aot_enabled = (not cache_path.is_file() or
                   "TC_ENABLE_AOT_TESTS:BOOL=OFF" not in
                   cache_path.read_text(encoding="utf-8", errors="replace"))
    if aot_enabled:
        stats_enabled = (cache_path.is_file() and
                         "TC_FRONTEND_MEMORY_STATS:BOOL=ON" in
                         cache_path.read_text(encoding="utf-8", errors="replace"))
        expected_tests = TOTAL_CTESTS + (29 if stats_enabled else 0)
        check(len(tests) == expected_tests,
              f"CTest registers {expected_tests} tests, got {len(tests)}")
    fast_count = 0
    names = [item.get("name", "") for item in tests]
    check(len(names) == len(set(names)), "CTest names are unique")
    for required in ("toolchain.reduce", "toolchain.presets"):
        check(required in names, f"missing required test {required}")
    for item in tests:
        name = item.get("name", "")
        properties = {prop.get("name"): prop.get("value")
                      for prop in item.get("properties", [])}
        raw_labels = properties.get("LABELS", [])
        if isinstance(raw_labels, str):
            raw_labels = raw_labels.split(";")
        labels = set(filter(None, raw_labels))
        check(bool(labels), f"{name} has at least one label")
        check(labels <= ALLOWED, f"{name} uses only fixed labels")
        expected_slots = int(test_jobs or "0") if name in INTERNAL_PARALLEL_TESTS else 1
        raw_resources = properties.get("RESOURCE_GROUPS", [])
        requested_slots = 0
        if isinstance(raw_resources, list):
            for group in raw_resources:
                for requirement in group.get("requirements", []):
                    if requirement.get(".type") == "cpus":
                        requested_slots += requirement.get("slots", 0)
        check(requested_slots == expected_slots,
              f"{name} requests cpus:{expected_slots}")
        if name in FIXED_LABELS:
            check(labels == FIXED_LABELS[name],
                  f"{name} has fixed labels {sorted(FIXED_LABELS[name])}")
        if name == "conformance.s11_runtime_alloc":
            check(properties.get("TIMEOUT") == 600.0,
                  "conformance.s11_runtime_alloc keeps its 600 second timeout")
            check(properties.get("RUN_SERIAL") is not True,
                  "conformance.s11_runtime_alloc uses resource scheduling")
        check(not ("fast" in labels and "slow" in labels),
              f"{name} fast and slow are mutually exclusive")
        raw_environment = properties.get("ENVIRONMENT", [])
        if isinstance(raw_environment, str):
            raw_environment = raw_environment.split(";")
        for entry in raw_environment:
            if not isinstance(entry, str):
                continue
            check(entry != "NOTFOUND" and "=" in entry and
                  bool(entry.split("=", 1)[0]),
                  f"{name} environment entry {entry!r} is NAME=value")
        if "fast" in labels:
            fast_count += 1
            check("aot" not in labels, f"{name} fast does not require AOT tooling")
            check(not FAST_FORBIDDEN.search(name), f"{name} fast excludes slow/tooling cases")
    expected_fast = FAST_CTESTS + (6 if stats_enabled else 0)
    check(fast_count == expected_fast,
          f"fast label selects {expected_fast} tests, got {fast_count}")
    runner = subprocess.run(
        [sys.executable, str(ROOT / "tests" / "run.py"), "--list",
         "--build-dir", str(build_dir)],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    check(runner.returncode == 0, "tests/run.py --list succeeds")
    check(runner.stdout.lstrip().startswith(b"{"), "tests/run.py --list emits CTest JSON")
    parallel_runner = subprocess.run(
        [sys.executable, str(ROOT / "tests" / "run.py"),
         "--build-dir", str(build_dir), "--no-build", "--parallel", "--list"],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    check(parallel_runner.returncode == 0 and
          parallel_runner.stdout.lstrip().startswith(b"{"),
          "tests/run.py --parallel preserves CTest JSON queries")
    for option in ("--jobs", "--test-jobs"):
        invalid = subprocess.run(
            [sys.executable, str(ROOT / "tests" / "run.py"), option, "0"],
            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        check(invalid.returncode == 2, f"tests/run.py rejects {option}=0")
    print(f"toolchain.presets: {CHECKS} checks, {FAILS} failures")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
