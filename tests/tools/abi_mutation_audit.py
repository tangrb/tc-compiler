#!/usr/bin/env python3
"""Mutation audit for the ABI argument planners.

This is a development audit, not a ctest gate.  It copies the source tree,
injects one classification bug into an ``emit_abi.c`` file, builds a mutant
``tc-aot`` in the copy, and checks whether an independent C-interop suite
detects it.  A survivor is either a test gap or an equivalent mutant; it must
be classified, not ignored.

The VM/AOT differential is not the primary oracle here: the VM has no ABI and
a TC-to-TC call uses the same planner on both sides, so a classification bug
can be self-consistent.  The C caller/callee suites are the kill criterion.

Run:
    python3 tests/tools/abi_mutation_audit.py --check
    python3 tests/tools/abi_mutation_audit.py --mutant a64_hfa_exhaust --keep
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
import toolchain  # noqa: E402

toolchain.install()
CLANG = toolchain.which("clang")
LLD = toolchain.which("ld.lld")
QEMU_A64 = toolchain.which("qemu-system-aarch64")
QEMU_ARM = toolchain.which("qemu-system-arm")
QEMU_RISCV32 = toolchain.which("qemu-system-riscv32")

MUTANTS = [
    {
        "name": "a64_b4_threshold",
        "file": "src/backend/aarch64/emit_abi.c",
        "old": "if (size <= 16u) {\n                unsigned chunks =",
        "new": "if (size <= 24u) {\n                unsigned chunks =",
        "count": 1,
        "suites": ["tests/conformance/abi/reverse_interop_cases.py"],
        "expect": "24-byte composite is passed by value instead of by pointer",
    },
    {
        "name": "a64_hfa_exhaust",
        "file": "src/backend/aarch64/emit_abi.c",
        "old": "if (nsrn + hfa <= 8u) {",
        "new": "if (nsrn + hfa <= 9u) {",
        "count": 1,
        "suites": ["tests/conformance/abi/reverse_interop_cases.py"],
        "expect": "HFA after seven v registers stays in v7/v8 instead of stack",
    },
    {
        "name": "a64_composite_ngrn",
        "file": "src/backend/aarch64/emit_abi.c",
        "old": "ngrn += chunks;",
        "new": "ngrn += 0;",
        "count": 1,
        "suites": ["tests/conformance/abi/s8_interop_cases.py"],
        "expect": "following arguments reuse the composite's x registers",
    },
    {
        "name": "riscv_split_aggregate",
        "file": "src/backend/riscv32/emit_abi.c",
        "old": "if (*ncrn == 7u && words == 2u) {",
        "new": "if (0) {",
        "count": 1,
        "suites": ["tests/conformance/abi/s10_riscv32_interop.py"],
        "expect": "one-register 2*XLEN aggregate is not split to the stack",
    },
    {
        "name": "arm32_c5_underflow",
        "file": "src/backend/arm32/emit_abi.c",
        "old": "unsigned reg_words = 4u - *ncrn;",
        "new": "unsigned reg_words = 4u - *ncrn - 1u;",
        "count": 1,
        "suites": ["tests/conformance/abi/s9_arm32_interop.py"],
        "expect": "Rule C.5 split puts one too many composite words on the stack",
    },
]


def copy_tree(target: Path) -> None:
    shutil.copytree(
        ROOT, target,
        ignore=shutil.ignore_patterns(
            ".git", ".tmp", "build", "build-*", "__pycache__", "*.pyc", "*.pyo"))


def configure_and_build(source: Path, build: Path) -> tuple[bool, str]:
    configure = subprocess.run(
        ["cmake", "-S", str(source), "-B", str(build),
         f"-DCMAKE_C_COMPILER={CLANG}", "-DTC_ENABLE_AOT_TESTS=ON"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
    if configure.returncode != 0:
        return False, configure.stdout.decode("utf-8", "replace")
    built = subprocess.run(
        ["cmake", "--build", str(build), "--target", "tc-aot",
         "tc_aarch64_runtime", "tc_arm32_runtime", "tc_riscv32_runtime",
         "-j", "8"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1800)
    return built.returncode == 0, built.stdout.decode("utf-8", "replace")


def classify_suite_result(returncode: int, text: str, *, timed_out: bool = False) -> str:
    if timed_out:
        return "timeout"
    if returncode == 0:
        return "pass"
    lowered = text.lower()
    if "toolchainerror" in lowered or "required tool" in lowered or \
            "command not found" in lowered:
        return "tool_missing"
    if "timed out" in lowered or "timeout" in lowered:
        return "timeout"
    if "traceback" in lowered or "infrastructure" in lowered:
        return "infrastructure_error"
    return "semantic_failure"


def classifier_selftest() -> None:
    cases = (
        (0, "", False, "pass"),
        (1, "observable result mismatch", False, "semantic_failure"),
        (1, "qemu-system-aarch64 timed out", False, "timeout"),
        (1, "required tool 'qemu-system-aarch64' not found", False, "tool_missing"),
        (1, "ToolchainError: configured tool is not executable", False, "tool_missing"),
        (1, "Traceback (most recent call last)", False, "infrastructure_error"),
        (1, "", True, "timeout"),
    )
    for returncode, text, timed_out, expected in cases:
        actual = classify_suite_result(returncode, text, timed_out=timed_out)
        if actual != expected:
            raise RuntimeError(
                f"mutation classifier selftest: {expected} != {actual} for {text!r}")


def run_suite(source: Path, build: Path, suite: str) -> tuple[str, str]:
    env = dict(os.environ)
    env["TC_AOT"] = str(build / "src/driver/tc-aot")
    env["TC_AOT_LINKER"] = LLD or env.get("TC_AOT_LINKER", "")
    env["TC_AOT_QEMU_SYSTEM"] = QEMU_A64 or env.get("TC_AOT_QEMU_SYSTEM", "")
    env["TC_AOT_QEMU_SYSTEM_ARM"] = QEMU_ARM or env.get(
        "TC_AOT_QEMU_SYSTEM_ARM", "")
    env["TC_AOT_QEMU_SYSTEM_RISCV32"] = QEMU_RISCV32 or env.get(
        "TC_AOT_QEMU_SYSTEM_RISCV32", "")
    try:
        proc = subprocess.run(
            [sys.executable, str(source / suite), "--check"],
            cwd=str(source), env=env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=900)
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or b""
        if isinstance(output, str):
            text = output
        else:
            text = output.decode("utf-8", "replace")
        return "timeout", text
    text = proc.stdout.decode("utf-8", "replace")
    return classify_suite_result(proc.returncode, text), text


def file_digest(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_object(build: Path, source: Path, path: Path) -> Path:
    relative = path.relative_to(source / "src")
    return build / "src/CMakeFiles/tc_core.dir" / (str(relative) + ".o")


def build_tc_aot(source: Path, build: Path) -> tuple[bool, str]:
    built = subprocess.run(
        ["cmake", "--build", str(build), "--target", "tc-aot", "-j", "8"],
        cwd=str(source), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        timeout=1800)
    return built.returncode == 0, built.stdout.decode("utf-8", "replace")


def run_mutant(mutant: dict, source: Path, build: Path) -> bool:
    path = source / mutant["file"]
    original = path.read_text(encoding="utf-8")
    if original.count(mutant["old"]) != mutant["count"]:
        print(f"{mutant['name']}: patch site count mismatch")
        return False
    binary = build / "src/driver/tc-aot"
    before = file_digest(binary)
    try:
        path.write_text(original.replace(mutant["old"], mutant["new"],
                                         mutant["count"]), encoding="utf-8")
        future = time.time() + 5.0
        os.utime(path, (future, future))
        print(f"{mutant['name']}: building ({mutant['file']})")
        object_path = source_object(build, source, path)
        if object_path.is_file():
            object_path.unlink()
        if binary.is_file():
            binary.unlink()
        core_library = build / "src/libtc_core.a"
        if core_library.is_file():
            core_library.unlink()
        ok, log = build_tc_aot(source, build)
        if not ok:
            print(f"{mutant['name']}: build failed")
            print("\n".join(log.splitlines()[-20:]))
            return False
        if before is not None and file_digest(binary) == before:
            print(f"{mutant['name']}: incremental build did not change tc-aot")
            return False
        for suite in mutant["suites"]:
            status, output = run_suite(source, build, suite)
            if status == "semantic_failure":
                print(f"{mutant['name']}: KILLED by {suite} (semantic_failure)")
                tail = "\n".join(output.splitlines()[-8:])
                print(tail)
                return True
            if status == "pass":
                print(f"{mutant['name']}: survived {suite}")
                continue
            print(f"{mutant['name']}: INCONCLUSIVE by {suite} ({status})")
            tail = "\n".join(output.splitlines()[-8:])
            if tail:
                print(tail)
            return False
        print(f"{mutant['name']}: SURVIVED ({mutant['expect']})")
        return False
    finally:
        path.write_text(original, encoding="utf-8")
        future = time.time() + 5.0
        os.utime(path, (future, future))


def audit_one(mutant: dict, keep: bool) -> bool:
    temp = Path(tempfile.mkdtemp(prefix=f"tc-mutant-{mutant['name']}-"))
    source = temp / "src-tree"
    build = temp / "build"
    try:
        copy_tree(source)
        ok, log = configure_and_build(source, build)
        if not ok:
            print(f"{mutant['name']}: baseline build failed")
            print("\n".join(log.splitlines()[-20:]))
            return False
        return run_mutant(mutant, source, build)
    finally:
        if keep:
            print(f"{mutant['name']}: kept {temp}")
        else:
            shutil.rmtree(temp, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--mutant", action="append", choices=[m["name"] for m in MUTANTS])
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()
    if not args.check and not args.mutant:
        parser.error("use --check or --mutant NAME")
    if CLANG is None or LLD is None:
        print("mutation.audit: clang and ld.lld are required")
        return 1
    classifier_selftest()
    selected = [m for m in MUTANTS
                if args.mutant is None or m["name"] in args.mutant]
    survivors = 0
    if args.keep:
        for mutant in selected:
            if not audit_one(mutant, True):
                survivors += 1
    else:
        temp = Path(tempfile.mkdtemp(prefix="tc-abi-mutation-audit-"))
        source = temp / "src-tree"
        build = temp / "build"
        try:
            copy_tree(source)
            ok, log = configure_and_build(source, build)
            if not ok:
                print("mutation.audit: baseline build failed")
                print("\n".join(log.splitlines()[-20:]))
                return 1
            for mutant in selected:
                if not run_mutant(mutant, source, build):
                    survivors += 1
        finally:
            shutil.rmtree(temp, ignore_errors=True)
    if survivors:
        print(f"mutation.audit: {survivors} survivor(s) of {len(selected)}")
        return 1
    print(f"mutation.audit: all {len(selected)} mutant(s) killed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
