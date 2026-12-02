#!/usr/bin/env python3
"""Slow source-mutation checks for critical TC-Compiler modules.

A private repository copy is configured once.  Each mutant is applied to that
copy, the affected target is rebuilt, and the focused test must fail.  A build
failure also kills the mutant.  The real working tree is never modified.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
TMP_ROOT = ROOT / ".tmp"
sys.path.insert(0, str(ROOT / "tests"))
import toolchain  # noqa: E402

toolchain.install()

MUTANTS = [
    {
        "name": "diagnostic-stage-order",
        "file": "src/diagnostic/diagnostic.c",
        "old": "c = cmp_u32((uint32_t)a->stage, (uint32_t)b->stage);",
        "new": "c = cmp_u32((uint32_t)b->stage, (uint32_t)a->stage);",
        "target": "tc_contract_test",
        "test": ["{build}/tests/tc_contract_test"],
    },
    {
        "name": "signed-overflow-check",
        "file": "src/runtime/semantics.c",
        "old": "int wrap = mode == TC_WRAP || !is_signed;",
        "new": "int wrap = 1;",
        "target": "tc_vm_test",
        "test": ["{build}/tests/tc_vm_test"],
    },
    {
        "name": "aarch64-composite-threshold",
        "file": "src/backend/aarch64/emit_abi.c",
        "old": "if (size <= 16u) {",
        "new": "if (size <= 8u) {",
        "target": "tc_aot_test",
        "test": ["{build}/tests/tc_aot_test"],
    },
    {
        "name": "output-identity-check",
        "file": "src/driver/aot_driver.c",
        "old": "static int same_identity(const struct stat *left, const struct stat *right) {\n"
               "    return left->st_dev == right->st_dev && left->st_ino == right->st_ino;\n"
               "}",
        "new": "static int same_identity(const struct stat *left, const struct stat *right) {\n"
               "    (void)left;\n    (void)right;\n    return 1;\n"
               "}",
        "target": "tc-aot",
        "test": [sys.executable, str(ROOT / "tests/tools/t1_observe_test.py"),
                 "{build}/src/driver/tc-vm", "{build}/src/driver/tc-aot"],
    },
    {
        "name": "release-workflow-audit",
        "file": "tests/tools/s10_release_audit.py",
        "old": "def check_release_workflow(failures: list[str], workflow: str) -> None:\n",
        "new": "def check_release_workflow(failures: list[str], workflow: str) -> None:\n"
               "    return\n",
        "target": None,
        "test": [sys.executable, "tests/tools/s10_release_audit.py", "--selftest"],
    },
    {
        "name": "null-pointer-classification",
        "file": "src/vm/memory.c",
        "old": "    if (ptr == 0) {\n"
               "        return tc_vm_trap(vm, NULL, TC_EK_NULL_POINTER);\n"
               "    }\n",
        "new": "    if (0) {\n"
               "        return tc_vm_trap(vm, NULL, TC_EK_NULL_POINTER);\n"
               "    }\n",
        "target": "tc-vm",
        "test": [sys.executable, str(ROOT / "tests/adversarial/pointer_state_adversary.py"),
                 "{build}/src/driver/tc-vm"],
    },
    {
        "name": "input-token-limit",
        "file": "src/runtime/input.c",
        "old": "#define TC_INPUT_MAX_TOKEN_BYTES 16384u",
        "new": "#define TC_INPUT_MAX_TOKEN_BYTES 16385u",
        "target": "tc-vm",
        "test": [sys.executable, str(ROOT / "tests/adversarial/semantics_oracle.py"),
                 "{build}/src/driver/tc-vm"],
    },
    {
        "name": "elf32-program-offset",
        "file": "tests/tools/runtime_size_baseline.py",
        "old": "                p_type, p_offset, _, _, p_filesz, _, _, p_align = fields",
        "new": "                p_type, _, p_offset, _, p_filesz, _, _, p_align = fields",
        "target": None,
        "test": [sys.executable, "tests/adversarial/runtime_size_adversary.py"],
    },
    {
        "name": "arena-injector-anchor",
        "file": "tests/tools/arena_capacity_check.py",
        "old": "    if anchor not in source:",
        "new": "    if False:",
        "target": None,
        "test": [sys.executable, "tests/adversarial/runtime_size_adversary.py"],
    },
]


def run(command: list[str], cwd: Path, timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, capture_output=True, timeout=timeout)


def failure_tail(result: subprocess.CompletedProcess, limit: int = 4000) -> str:
    text = (result.stdout + result.stderr).decode("utf-8", "replace")
    return text[-limit:]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []
    with tempfile.TemporaryDirectory(prefix="adversarial-mutation-", dir=TMP_ROOT) as temporary:
        work = Path(temporary)
        repo = work / "repo"
        shutil.copytree(
            ROOT, repo,
            ignore=shutil.ignore_patterns(".git", ".tmp", "build", "build-*", "__pycache__"),
        )
        build = repo / ".tmp" / "build"
        cmake = shutil.which("cmake")
        clang = toolchain.which("clang")
        if cmake is None:
            print("mutation test: cmake is required", file=sys.stderr)
            return 1
        configure = run([cmake, "-S", str(repo), "-B", str(build),
                         f"-DCMAKE_C_COMPILER={clang}",
                         "-DTC_ENABLE_AOT_TESTS=OFF"], repo, 600)
        if configure.returncode != 0:
            print("mutation test: configure failed\n" + failure_tail(configure), file=sys.stderr)
            return 1
        baseline_targets = ["tc-vm", "tc-aot", "tc_contract_test", "tc_vm_test", "tc_aot_test"]
        baseline = run([cmake, "--build", str(build), "--target", *baseline_targets,
                        "-j", str(args.jobs)], repo, 900)
        if baseline.returncode != 0:
            print("mutation test: baseline build failed\n" + failure_tail(baseline), file=sys.stderr)
            return 1
        for mutant in MUTANTS:
            path = repo / mutant["file"]
            original = path.read_text(encoding="utf-8")
            if mutant["old"] not in original:
                failures.append(f"{mutant['name']}: mutation anchor not found")
                continue
            try:
                path.write_text(original.replace(mutant["old"], mutant["new"], 1),
                                encoding="utf-8")
                future = time.time() + 5.0
                os.utime(path, (future, future))
                if mutant["target"] is not None:
                    built = run([cmake, "--build", str(build), "--clean-first",
                                 "--target", mutant["target"], "-j", str(args.jobs)],
                                repo, 900)
                    if built.returncode != 0:
                        print(f"{mutant['name']}: killed at build")
                        continue
                command = [part.format(build=build) for part in mutant["test"]]
                result = run(command, repo, 900)
                if result.returncode == 0:
                    failures.append(f"{mutant['name']}: mutant survived")
                    print(f"{mutant['name']}: SURVIVED\n{failure_tail(result, 2000)}")
                else:
                    print(f"{mutant['name']}: killed by test")
            finally:
                path.write_text(original, encoding="utf-8")
                future = time.time() + 5.0
                os.utime(path, (future, future))
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        print(f"adversarial mutation: {len(failures)} failure(s)")
        return 1
    print(f"adversarial mutation: {len(MUTANTS)} mutants killed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
