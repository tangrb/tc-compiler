#!/usr/bin/env python3
"""Adversarial release/CI workflow structure and negative-mutation checks."""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = (
    ".github/workflows/release.yml",
    ".github/workflows/ci.yml",
    ".github/workflows/asan.yml",
    ".github/workflows/gdb-evidence.yml",
    ".github/workflows/nightly.yml",
    ".github/workflows/release-evidence.yml",
    ".github/workflows/g17a-evidence.yml",
    ".github/workflows/g17b-evidence.yml",
    ".github/workflows/g17c-evidence.yml",
)


def load_audit():
    path = ROOT / "tests/tools/s10_release_audit.py"
    spec = importlib.util.spec_from_file_location("s10_release_audit", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def load_collector():
    path = ROOT / "tests/tools/review_evidence_collect.py"
    spec = importlib.util.spec_from_file_location("review_evidence_collect", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def load_toolchain():
    path = ROOT / "tests/toolchain.py"
    spec = importlib.util.spec_from_file_location("tc_test_toolchain", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def load_release_catalog():
    path = ROOT / "tests/tools/release_catalog.py"
    spec = importlib.util.spec_from_file_location("release_catalog", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def shell_blocks(text: str) -> list[str]:
    lines = text.splitlines()
    blocks: list[str] = []
    index = 0
    while index < len(lines):
        match = re.match(r"^(\s*)run: \|\s*$", lines[index])
        if match is None:
            index += 1
            continue
        base = len(match.group(1))
        index += 1
        block: list[str] = []
        while index < len(lines):
            line = lines[index]
            if line.strip() and len(line) - len(line.lstrip()) <= base:
                break
            block.append(line)
            index += 1
        nonempty = [len(line) - len(line.lstrip()) for line in block if line.strip()]
        indent = min(nonempty) if nonempty else base + 2
        blocks.append("\n".join(line[indent:] if line.strip() else ""
                                for line in block) + "\n")
    return blocks


def evidence_collection_failures(text: str) -> list[str]:
    marker = "      - name: Collect real GDB evidence\n"
    if marker not in text:
        return ["signed-evidence collection step is missing"]
    section = text.split(marker, 1)[1].split("\n      - name:", 1)[0]
    expected = 'sudo chown -R "$(id -u):$(id -g)" build'
    if expected not in section:
        return ["container build output is not returned to the runner user"]
    return []


def evidence_audit_failures(text: str) -> list[str]:
    marker = "      - name: Verify signed evidence and release audit\n"
    if marker not in text:
        return ["signed-evidence audit step is missing"]
    section = text.split(marker, 1)[1].split("\n      - name:", 1)[0]
    blocks = [block for block in shell_blocks(section)
              if "--require-g11-evidence=build/gdb-e2e" in block]
    if len(blocks) != 1:
        return [f"expected one signed-evidence audit block, found {len(blocks)}"]
    failures: list[str] = []
    for expected in (
            'TC_BUILD_DIR: ${{ github.workspace }}/build',
            'TC_TOOLCHAIN_JSON: ${{ github.workspace }}/build/tc-toolchain.json'):
        if expected not in section:
            failures.append(f"signed-evidence audit is not bound to {expected}")
    return failures


def release_audit_failures(text: str) -> list[str]:
    marker = "      - name: Run release audit\n"
    if marker not in text:
        return ["release audit step is missing"]
    section = text.split(marker, 1)[1].split("\n  build:", 1)[0]
    blocks = [block for block in shell_blocks(section)
              if "--require-g11-evidence=build/gdb-e2e" in block]
    if len(blocks) != 1:
        return [f"expected one release audit block, found {len(blocks)}"]
    failures: list[str] = []
    for expected in (
            'TC_BUILD_DIR: ${{ github.workspace }}/build',
            'TC_TOOLCHAIN_JSON: ${{ github.workspace }}/build/tc-toolchain.json'):
        if expected not in section:
            failures.append(f"release audit is not bound to {expected}")
    return failures


def release_layout_failures(text: str) -> list[str]:
    marker = "      - name: Verify relocated release layout\n"
    if marker not in text:
        return ["release layout step is missing"]
    section = text.split(marker, 1)[1].split("\n      - name:", 1)[0]
    blocks = [block for block in shell_blocks(section)
              if "tests/tools/release_layout_test.py" in block]
    if len(blocks) != 1:
        return [f"expected one release layout block, found {len(blocks)}"]
    failures: list[str] = []
    for expected in (
            'TC_BUILD_DIR: ${{ github.workspace }}/build',
            'TC_TOOLCHAIN_JSON: ${{ github.workspace }}/build/tc-toolchain.json'):
        if expected not in section:
            failures.append(f"release layout check is not bound to {expected}")
    return failures


def ci_structure_failures(text: str) -> list[str]:
    failures = dependency_failures(text)
    failures.extend(ci_matrix_failures(text))
    if 'tags: ["v*"]' in text:
        failures.append("CI release tags must not rerun the full matrix")
    for needle in (
            "test-pr:", "test-host:", "tests/tools/test_impact.py",
            "workflow_dispatch:",
            "if: github.event_name == 'pull_request'",
            "vars.TC_RELEASE_MACOS_RUNNER", "macos-15", "test-core:", "test-gates:",
            "test-closeout:", "test-gdb-peer:", "--require-cross-user",
            "needs: [test-core, test-gates, test-host, test-gdb-peer, test-closeout, g16-evidence, g16c-evidence]",
            "candidate-bundle:",
            "g16-evidence:",
            "g16c-evidence:",
            "G16C_HOST_EXCLUDE",
              "tests/tools/frontend_performance_fixtures.py",
             "tests/tools/frontend_performance_reports.py",
             "tests/tools/frontend_performance_final.py",
             "tests/tools/frontend_performance_evidence.py",
              "name: g16c-host-ctest",
              "name: g16c-mutations",
              "name: g16c-reports",
              "name: g16c-asan",
             "name: g16c-evidence-bundle",
             "subject-path: .tmp/g16c-evidence/evidence.json",
             "tests/tools/frontend_memory_fixtures.py",
            "tests/tools/frontend_memory_stage_reports.py",
            "tests/tools/frontend_memory_evidence.py",
            "tests/tools/frontend_memory_reproducible.py",
             "path: .tmp/frontend-memory-mutations.jsonl\n",
             "path: .tmp/frontend-memory-mutations\n",
             "--mutation-jsonl .tmp/frontend-memory-mutations/frontend-memory-mutations.jsonl",
             "Run isolated long-branch evidence",
             "g16-long-branch",
             "--long-branch-log .tmp/g16-long-branch/g16-long-branch.log",
             "--long-branch-junit .tmp/g16-long-branch/g16-long-branch.xml",
            "name: g16a-evidence-bundle",
            "subject-path: .tmp/g16a-evidence/g16-evidence.json",
            "name: g16b-evidence-bundle",
            "subject-path: .tmp/g16b-evidence/g16-evidence.json",
            "inputs.release_evidence",
            "test-gdb-peer:\n    if: >-",
            "candidate-bundle:\n    if: >-"):
        if needle not in text:
            failures.append(f"CI workflow lacks {needle!r}")
    for job in ("candidate-bundle", "test-gdb-peer"):
        section = job_section(text, job)
        if "github.event_name == 'push'" not in section or \
                "inputs.release_evidence" not in section:
            failures.append(f"CI {job} does not support push and release-evidence dispatch")
    if len(re.findall(r"(?m)^\s*--long-branch-log\s", text)) != 2 or \
            len(re.findall(r"(?m)^\s*--long-branch-junit\s", text)) != 2:
        failures.append("CI must bind long-branch evidence in both G16a and G16b bundles")
    if text.count("--host-ctest-report-dir") != 5:
        failures.append("CI must bind host evidence in G16a, G16b, G16c and candidate bundles")
    for job in ("test-core-shards", "test-evidence-shards", "test-core",
                "test-gates-shards", "test-gates", "test-closeout", "g16-evidence",
                "g16c-evidence"):
        if "github.event_name == 'workflow_dispatch'" not in job_section(text, job):
            failures.append(f"CI {job} does not support manual verification")
    return failures


def job_section(text: str, name: str) -> str:
    match = re.search(
        rf"(?ms)^  {re.escape(name)}:\n.*?(?=^  [A-Za-z0-9_-]+:\n|\Z)", text)
    return match.group(0) if match else ""


def ci_matrix_failures(text: str) -> list[str]:
    failures = []
    required = {
        "build-linux-stats": (
            "name: build-linux-stats", "build-artifact.py pack",
            "-DCMAKE_BUILD_TYPE=Release",
            ".tmp/build-linux-stats.tar.gz",
            ".tmp/build-linux-stats.tar.gz.sha256"),
        "test-core-shards": (
            "needs: build-linux-stats", "shard_index: [0, 1, 2, 3]",
            '--shard-index "${{ matrix.shard_index }}" --shard-count 8',
            "--evidence-shards 4",
            '--exclude "$G16C_HOST_EXCLUDE"',
            "name: build-linux-stats", "build-artifact.py unpack"),
        "test-evidence-shards": (
            "needs: build-linux-stats", "shard_index: [4, 5, 6, 7]",
            '--shard-index "${{ matrix.shard_index }}" --shard-count 8',
            "--evidence-shards 4",
            '--exclude "$G16C_HOST_EXCLUDE"',
            "name: build-linux-stats", "build-artifact.py unpack"),
        "test-core": (
            "needs: [build-linux-stats, test-core-shards, test-evidence-shards]",
            "pattern: acceptance-reports-core-Linux-*",
            "--phase aggregate", "--target-phase ctest",
            "--shard-count 8", "--evidence-shards 4",
            '--exclude "$G16C_HOST_EXCLUDE"',
            "name: acceptance-reports-core-Linux", "build-artifact.py unpack"),
        "test-gates-shards": (
            "needs: build-linux-stats", "shard_index: [0, 1]",
            '--shard-index "${{ matrix.shard_index }}" --shard-count 2',
            "name: build-linux-stats", "build-artifact.py unpack"),
        "test-gates": (
            "needs: [build-linux-stats, test-gates-shards]",
            "pattern: acceptance-reports-gates-Linux-*",
            "--phase aggregate", "--target-phase gates",
            "name: acceptance-reports-gates-Linux",
            "name: frontend-memory-mutations", "build-artifact.py unpack"),
        "test-gdb-peer": (
            "needs: build-linux-stats", "name: build-linux-stats",
            "build-artifact.py unpack"),
        "test-closeout": (
            "needs: [build-linux-stats, test-core]",
            "name: build-linux-stats", "build-artifact.py unpack",
            "name: acceptance-reports-core-Linux\n          path: .tmp/acceptance/ci-closeout"),
        "test-pr": (
            "if: github.event_name == 'pull_request'",
            "needs: build-linux-stats", "name: build-linux-stats",
            "build-artifact.py unpack", '--exclude "$G16C_HOST_EXCLUDE"'),
        "test-host": (
            "vars.TC_RELEASE_MACOS_RUNNER", "name: build-macos-stats",
            "build-artifact.py pack", ".tmp/build-macos-stats.tar.gz",
            ".tmp/build-macos-stats.tar.gz.sha256", "name: acceptance-reports-host-macOS",
            "tests/acceptance.py --build-dir build --phase ctest",
            "--include '^frontend\\.memory_time$'",
            "--report-dir .tmp/acceptance/ci-host", "name: g16-host-ctest",
            "path: .tmp/acceptance/ci-host/",
            "--include '^frontend\\.performance_(scale|time|final|source_files)$'",
            "--report-dir .tmp/acceptance/ci-g16c-host", "name: g16c-host-ctest",
            "name: build-macos-time", "build-artifact.py pack",
            "tests/tools/frontend_performance_reports.py",
            "tests/tools/frontend_performance_final.py",
            "name: g16c-reports", "name: g16c-asan",
            '-j "$TC_TEST_JOBS"', "tests/tools/frontend_memory_stage_reports.py",
            "tests/tools/frontend_memory_gate_reports.py", "tests/tools/frontend_memory_stress.py",
            "tests/tools/frontend_memory_reproducible.py", "cmake -S . -B build-asan",
            "name: g16-prepared-reports", "name: g16-prepared-stress",
            "name: g16-prepared-asan", "name: measurement-host-report",
            "tc-measurement-host-v1", '"test_ids": sorted(test_ids)',
            'state.get("identity", {}).get("head")'),
        "g16-evidence": (
            "needs: [test-core, test-gates, test-closeout, test-host]",
            "runs-on: ubuntu-26.04",
            "name: build-macos-stats", "build-artifact.py unpack",
            "name: g16-host-ctest", "path: .tmp/acceptance/ci-host",
            "--host-ctest-report-dir .tmp/acceptance/ci-host",
            "name: g16-prepared-reports", "name: g16-prepared-stress",
            "name: g16-prepared-asan", "tests/tools/frontend_memory_evidence.py"),
        "g16c-evidence": (
            "needs: [test-core, test-gates, test-closeout, test-host]",
            "runs-on: ubuntu-26.04", "name: build-macos-stats",
            "name: build-macos-time", "build-artifact.py unpack",
            "name: g16c-host-ctest", "name: g16c-mutations",
            "name: g16c-reports", "name: g16c-asan",
            "--host-ctest-report-dir .tmp/acceptance/ci-g16c-host",
            "tests/tools/frontend_performance_evidence.py",
            "--rollback-tag \"$G16C_TAG\"",
            "subject-path: .tmp/g16c-evidence/evidence.json",
            "name: g16c-evidence-bundle"),
        "candidate-bundle": (
            "needs: [test-core, test-gates, test-host, test-gdb-peer, test-closeout, g16-evidence, g16c-evidence]",
            "name: g16-host-ctest", "path: .tmp/acceptance/ci-host",
            "--host-ctest-report-dir .tmp/acceptance/ci-host",
            "name: g16c-host-ctest", "path: .tmp/acceptance/ci-g16c-host",
            "--host-ctest-report-dir .tmp/acceptance/ci-g16c-host",
            "tests/tools/acceptance_bundle.py create"),
    }
    sections = {}
    for job, needles in required.items():
        section = job_section(text, job)
        sections[job] = section
        if not section:
            failures.append(f"CI job is missing: {job}")
            continue
        for needle in needles:
            if needle not in section:
                failures.append(f"CI {job} lacks {needle!r}")
    for job in ("test-core-shards", "test-evidence-shards", "test-gates-shards"):
        if "--all-shards" in sections.get(job, ""):
            failures.append(f"CI {job} must execute one matrix shard, not all shards")
        if "--max-seconds" not in sections.get(job, ""):
            failures.append(f"CI {job} has no wall-clock budget")
    if sections.get("test-host", "").count('-j "$TC_TEST_JOBS"') != 2:
        failures.append("CI macOS host smoke does not parallelize both CTest runs")
    host_section = sections.get("test-host", "")
    acceptance_step = host_section.find("Record macOS frontend memory time evidence")
    pack_step = host_section.find("Pack macOS statistics build")
    if acceptance_step < 0 or pack_step < 0 or acceptance_step > pack_step:
        failures.append("CI macOS time acceptance must run before packing the build artifact")
    if host_section.count("--include '^frontend\\.memory_time$'") != 1:
        failures.append("CI macOS time acceptance is not an isolated single-test run")
    host_acceptance = host_section.find("- name: Record macOS G16c host acceptance")
    host_report = host_section.find("- name: Record measurement host identity")
    host_upload = host_section.find("- name: Upload measurement host report")
    if not 0 <= host_acceptance < host_report < host_upload:
        failures.append("CI measurement host report must follow host acceptance")
    if '"test_ids": [' in host_section:
        failures.append("CI measurement host test_ids must be derived from acceptance")
    expected_label = (
        "HOST_RUNNER_LABEL: ${{ github.event_name == 'workflow_dispatch' && "
        "inputs.release_evidence && vars.TC_RELEASE_MACOS_RUNNER || 'macos-15' }}")
    if expected_label not in host_section:
        failures.append("CI measurement runner label must match the scheduling expression")
    if text.count("vars.TC_RELEASE_MACOS_RUNNER") != 2:
        failures.append("CI must bind the release macOS runner for scheduling and measurement identity")
    if re.search(r"(?m)^\s*runs-on:\s*macos-15\s*$", text):
        failures.append("CI must not add a second literal macOS host job")
    for script in ("frontend_memory_stage_reports.py",
                   "frontend_memory_gate_reports.py",
                   "frontend_memory_stress.py",
                   "frontend_memory_reproducible.py"):
        if script in sections.get("g16-evidence", ""):
            failures.append(f"CI g16-evidence still runs prepared workload {script}")
    pr_section = sections.get("test-pr", "")
    if "--shard-count 4 --all-shards --mode single" not in pr_section or \
            "--max-seconds 1100" not in pr_section:
        failures.append("CI PR full fallback is not budgeted single-run verification")
    if text.count("cmake --build build -j") != 2:
        failures.append("CI must build the Linux statistics configuration exactly once")
    return failures


def asan_matrix_failures(text: str) -> list[str]:
    failures = []
    if 'tags: ["v*"]' in text:
        failures.append("ASan release tags must not rerun the full matrix")
    required = {
        "build-asan": (
            "name: build-linux-asan", "build-artifact.py pack",
            ".tmp/build-linux-asan.tar.gz",
            ".tmp/build-linux-asan.tar.gz.sha256"),
        "asan-core-shards": (
            "needs: build-asan", "shard_index: [0, 1, 2, 3]",
            '--shard-index "${{ matrix.shard_index }}" --shard-count 8',
            "--evidence-shards 4",
            "--exclude '^frontend\\.memory_reproducible$'",
            '--exclude "$G16C_HOST_EXCLUDE"',
            "name: build-linux-asan", "build-artifact.py unpack"),
        "asan-evidence-shards": (
            "needs: build-asan", "shard_index: [4, 5, 6, 7]",
            '--shard-index "${{ matrix.shard_index }}" --shard-count 8',
            "--evidence-shards 4",
            "--exclude '^frontend\\.memory_reproducible$'",
            '--exclude "$G16C_HOST_EXCLUDE"',
            "name: build-linux-asan", "build-artifact.py unpack"),
        "asan-core": (
            "needs: [build-asan, asan-core-shards, asan-evidence-shards]",
            "pattern: acceptance-reports-asan-core-*",
            "--phase aggregate", "--target-phase ctest",
            "--shard-count 8", "--evidence-shards 4",
            "--exclude '^frontend\\.memory_reproducible$'",
            '--exclude "$G16C_HOST_EXCLUDE"',
            "name: acceptance-reports-asan-core", "build-artifact.py unpack"),
        "asan-gates-shards": (
            "needs: build-asan", "shard_index: [0, 1]",
            '--shard-index "${{ matrix.shard_index }}" --shard-count 2',
            "name: build-linux-asan", "build-artifact.py unpack"),
        "asan-gates": (
            "needs: [build-asan, asan-gates-shards]",
            "pattern: acceptance-reports-asan-gates-*",
            "--phase aggregate", "--target-phase gates",
            "name: acceptance-reports-asan-gates", "build-artifact.py unpack"),
        "asan-bundle": ("needs: [asan-core, asan-gates]",),
    }
    sections = {}
    for job, needles in required.items():
        section = job_section(text, job)
        sections[job] = section
        if not section:
            failures.append(f"ASan job is missing: {job}")
            continue
        for needle in needles:
            if needle not in section:
                failures.append(f"ASan {job} lacks {needle!r}")
    for job in ("asan-core-shards", "asan-evidence-shards", "asan-gates-shards"):
        if "--all-shards" in sections.get(job, ""):
            failures.append(f"ASan {job} must execute one matrix shard, not all shards")
        if "--max-seconds" not in sections.get(job, ""):
            failures.append(f"ASan {job} has no wall-clock budget")
    if text.count("cmake --build build-asan -j") != 1:
        failures.append("ASan must build the sanitizer configuration exactly once")
    if text.count("      - name: Install dependencies\n        timeout-minutes: 15") != 4:
        failures.append("ASan dependency installation must have a bounded step timeout")
    if text.count("Acquire::Retries=3") != 8:
        failures.append("ASan apt commands must use bounded retries")
    if "timeout-minutes: 30" not in sections.get("asan-gates-shards", ""):
        failures.append("ASan gates shards need the full 30-minute job budget")
    return failures


def dependency_failures(text: str) -> list[str]:
    failures = []
    if "qemu-system-arm" not in text:
        failures.append("required qemu-system-arm dependency is missing")
    if "qemu-system-riscv" not in text:
        failures.append("required qemu-system-riscv dependency is missing")
    for block in shell_blocks(text):
        if "apt-get install" in block and "qemu-system-aarch64" in block:
            failures.append("invalid Ubuntu qemu-system-aarch64 package")
    if ".github/scripts/required-tools.sh" not in text:
        failures.append("required-tool fail-fast check is missing")
    return failures


def nightly_structure_failures(text: str) -> list[str]:
    failures = []
    for needle in (
            "schedule:", "cron:", "workflow_dispatch:",
            "backend\\.perf", "toolchain\\.backend_efficiency_perf",
            "conformance\\.s10_longterm", "conformance\\.s10_long_branch",
            "s8_abi_fuzz.py", "s10_abi_fuzz.py"):
        if needle not in text:
            failures.append(f"nightly workflow lacks {needle!r}")
    return failures


def release_evidence_structure_failures(text: str) -> list[str]:
    failures = []
    for needle in (
            "workflow_dispatch:", "train:", "candidate_commit:", "ref:",
            "permissions:\n  contents: read",
            "id-token: write", "attestations: write",
            "ref: ${{ inputs.candidate_commit }}", "fetch-depth: 0",
            'test "$CANDIDATE_COMMIT" = "$GITHUB_SHA"',
            "candidate_branch=", "select(.headBranch",
            "release_catalog.py --check --verify-git --fetch",
            "release_catalog.py --query-release-tag",
            "gh run list --workflow ci.yml",
            "gh run list --workflow asan.yml",
            "gh run list --workflow gdb-evidence.yml",
            "gh workflow run ci.yml", "-f release_evidence=true",
            "gh workflow run asan.yml", "gh run watch",
            '--commit "$CANDIDATE_COMMIT" --event workflow_dispatch --status success',
            "release_evidence.py collect",
            "release_evidence.py verify",
            "--build-dir build",
            "TC_FRONTEND_MEMORY_STATS=ON",
            "g11_evidence.py --check",
            "actions: write",
            "--fetch --no-attestation",
            "subject-path: .tmp/release-evidence/release-evidence.json",
            "name: release-evidence-bundle"):
        if needle not in text:
            failures.append(f"release evidence workflow lacks {needle!r}")
    if "pull_request:" in text or "push:" in text:
        failures.append("release evidence workflow must be manual-only")
    if "TC_ENABLE_AOT_TESTS=OFF" in text:
        failures.append("release evidence build must retain full CTest registration")
    for inferred in ("--host-os", "--host-arch", "--host-runner"):
        if inferred in text:
            failures.append(f"release evidence must not infer {inferred}")
    if text.count("select(.headBranch") != 5:
        failures.append("release evidence must bind dispatched CI/ASan and G11 runs to the candidate branch")
    return failures


def g17a_structure_failures(text: str) -> list[str]:
    failures: list[str] = []
    for needle in (
            "workflow_dispatch:",
            "permissions:\n  contents: read",
            "id-token: write", "attestations: write",
            "fetch-depth: 0",
            ".github/scripts/required-tools.sh",
            "-DCMAKE_BUILD_TYPE=Release",
            "-DTC_FRONTEND_MEMORY_STATS=ON",
            "tests/closeout.py",
            "--closeout-state",
            "tests/tools/g17a_evidence.py",
            '--repository "$GITHUB_REPOSITORY"',
            "--workflow .github/workflows/g17a-evidence.yml",
            '--run-id "$GITHUB_RUN_ID"',
            '--event "$GITHUB_EVENT_NAME"',
            '--ref "$GITHUB_REF"',
            "--rollback-tag gate-v0.0.54-g17a-r2",
            "subject-path: .tmp/g17a-evidence/evidence.json",
            "name: g17a-evidence"):
        if needle not in text:
            failures.append(f"G17a evidence workflow lacks {needle!r}")
    if "pull_request:" in text or "push:" in text:
        failures.append("G17a evidence workflow must be manual-only")
    if "TC_ENABLE_AOT_TESTS=OFF" in text:
        failures.append("G17a evidence build must retain full CTest registration")
    if "continue-on-error" in text:
        failures.append("G17a evidence workflow must not fail open")
    return failures


def g17b_structure_failures(text: str) -> list[str]:
    failures: list[str] = []
    for needle in (
            "workflow_dispatch:",
            "permissions:\n  contents: read",
            "id-token: write", "attestations: write",
            "fetch-depth: 0",
            ".github/scripts/required-tools.sh",
            "-DCMAKE_BUILD_TYPE=Release",
            "-DTC_FRONTEND_MEMORY_STATS=ON",
            "tests/closeout.py",
            "--closeout-state",
            "tests/tools/g17b_evidence.py",
            '--repository "$GITHUB_REPOSITORY"',
            "--workflow .github/workflows/g17b-evidence.yml",
            '--run-id "$GITHUB_RUN_ID"',
            '--event "$GITHUB_EVENT_NAME"',
            '--ref "$GITHUB_REF"',
            "--rollback-tag gate-v0.0.54-g17b-r2",
            "subject-path: .tmp/g17b-evidence/evidence.json",
            "name: g17b-evidence"):
        if needle not in text:
            failures.append(f"G17b evidence workflow lacks {needle!r}")
    if "pull_request:" in text or "push:" in text:
        failures.append("G17b evidence workflow must be manual-only")
    if "TC_ENABLE_AOT_TESTS=OFF" in text:
        failures.append("G17b evidence build must retain full CTest registration")
    if "continue-on-error" in text:
        failures.append("G17b evidence workflow must not fail open")
    return failures


def g17c_structure_failures(text: str) -> list[str]:
    failures: list[str] = []
    for needle in (
            "workflow_dispatch:",
            "permissions:\n  contents: read",
            "id-token: write", "attestations: write",
            "actions/checkout@11d5960a326750d5838078e36cf38b85af677262",
            ".github/scripts/required-tools.sh",
            "-DCMAKE_BUILD_TYPE=Release",
            "-DTC_FRONTEND_MEMORY_STATS=ON",
            "tests/closeout.py",
            "--closeout-state",
            "tests/tools/g17c_evidence.py",
            '--repository "$GITHUB_REPOSITORY"',
            "--workflow .github/workflows/g17c-evidence.yml",
            '--run-id "$GITHUB_RUN_ID"',
            '--event "$GITHUB_EVENT_NAME"',
            '--ref "$GITHUB_REF"',
            "--rollback-tag gate-v0.0.54-g17c",
            "subject-path: .tmp/g17c-evidence/evidence.json",
            "name: g17c-evidence"):
        if needle not in text:
            failures.append(f"G17c evidence workflow lacks {needle!r}")
    if "pull_request:" in text or "push:" in text:
        failures.append("G17c evidence workflow must be manual-only")
    if "TC_ENABLE_AOT_TESTS=OFF" in text:
        failures.append("G17c evidence build must retain full CTest registration")
    if "continue-on-error" in text:
        failures.append("G17c evidence workflow must not fail open")
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    audit = load_audit()
    collector = load_collector()
    release_catalog = load_release_catalog()
    failures: list[str] = []
    checks = 0

    def check(condition: bool, message: str) -> None:
        nonlocal checks
        checks += 1
        if not condition:
            failures.append(message)

    identity = collector.current_identity()
    for field, value in (
            ("repository", "https://example.invalid/repo"),
            ("branch", "not-the-real-branch"),
            ("commit", "0" * 40)):
        args = argparse.Namespace(
            repository=identity["repository"], branch=identity["branch"],
            commit=identity["commit"])
        setattr(args, field, value)
        try:
            collector.resolve_identity(args)
        except RuntimeError:
            check(True, f"forged review-evidence {field} rejected")
        else:
            check(False, f"forged review-evidence {field} accepted")

    (ROOT / ".tmp").mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="review-evidence-adv-",
                                     dir=ROOT / ".tmp") as temporary:
        reports = {
            "valid": ('<testsuite tests="2" failures="0" skipped="0">'
                      '<testcase name="a"/><testcase name="b"/></testsuite>',
                      "success"),
            "all-skip": ('<testsuites><testsuite tests="2" failures="0" errors="0" '
                         'skipped="2"/></testsuites>', "failure"),
            "empty": ('<testsuites><testsuite tests="0" failures="0" errors="0" '
                      'skipped="0"/></testsuites>', "failure"),
            "bad-count": ('<testsuites><testsuite tests="1" failures="2" errors="0" '
                          'skipped="0"/></testsuites>', "failure"),
            "missing-count": ('<testsuites><testsuite tests="2" failures="0" '
                              'errors="0"/></testsuites>', "failure"),
            "disabled": ('<testsuites><testsuite tests="2" failures="0" errors="0" '
                         'skipped="0" disabled="2"/></testsuites>', "failure"),
            "nested": ('<testsuites><testsuite tests="2" failures="0" errors="0" '
                       'skipped="0"><testsuite tests="1" failures="1" errors="0" '
                       'skipped="0"/></testsuite></testsuites>', "failure"),
            "count-only": ('<testsuites><testsuite tests="2" failures="0" '
                           'errors="0" skipped="0"/></testsuites>', "failure"),
            "hidden-failure": ('<testsuites><testsuite tests="2" failures="0" '
                               'errors="0" skipped="0"><testcase name="a">'
                               '<failure/></testcase><testcase name="b"/>'
                               '</testsuite></testsuites>', "failure"),
            "testcase-count": ('<testsuites><testsuite tests="2" failures="0" '
                               'errors="0" skipped="0"><testcase name="a"/>'
                               '</testsuite></testsuites>', "failure"),
            "missing-name": ('<testsuites><testsuite tests="1" failures="0" '
                             'errors="0" skipped="0"><testcase/></testsuite>'
                             '</testsuites>', "failure"),
            "duplicate-name": ('<testsuite tests="2" failures="0" errors="0" '
                               'skipped="0"><testcase name="a"/>'
                               '<testcase name="a"/></testsuite>', "failure"),
            "multiple-outcomes": ('<testsuite tests="1" failures="1" errors="0" '
                                  'skipped="0"><testcase name="a"><failure/>'
                                  '<failure/></testcase></testsuite>', "failure"),
        }
        for name, (text, expected) in reports.items():
            path = Path(temporary) / f"{name}.xml"
            path.write_text(text, encoding="utf-8")
            observed = collector.junit_result(path)
            check(observed["result"] == expected,
                  f"review-evidence JUnit {name} was not {expected}")
            check(len(observed.get("sha256", "")) == 64,
                  f"review-evidence JUnit {name} has no digest")

    checker = collector.review_evidence_check
    schema = checker.load_json(checker.SCHEMA)
    example = checker.load_json(checker.EXAMPLE)
    invalid_evidence = []
    for name, field, value in (
            ("commit-newline", ("commit",), "a" * 40 + "\n"),
            ("date-only", ("generated_at",), "2026-12-07"),
            ("date-time-without-zone", ("generated_at",), "2026-12-07T12:00:00"),
            ("boolean-count", ("local_validation", "ctest", "total"), True),
            ("negative-count", ("local_validation", "ctest", "failed"), -1)):
        invalid_evidence.append((name, field, value))
    for name, field, value in (
            ("remote-commit-newline", ("remote_validation", 0, "commit"),
             "b" * 40 + "\n"),
            ("artifact-digest-newline", ("artifacts", 0, "sha256"),
             "b" * 64 + "\n"),
            ("extra-test-digest-newline", ("extra_tests", 0, "source_sha256"),
             "b" * 64 + "\n")):
        invalid_evidence.append((name, field, value))
    for name, field, value in invalid_evidence:
        evidence = copy.deepcopy(example)
        if field[0] == "artifacts":
            evidence["artifacts"] = [{"path": "artifact.bin", "sha256": "b" * 64}]
        elif field[0] == "extra_tests":
            evidence["extra_tests"] = [{
                "name": "extra", "command": "true",
                "result": {"result": "success", "total": 1, "failed": 0},
                "source_sha256": "b" * 64,
            }]
        target = evidence
        for part in field[:-1]:
            target = target[part]
        target[field[-1]] = value
        try:
            checker.validate(evidence, schema)
        except checker.EvidenceError:
            check(True, f"malformed review evidence rejected: {name}")
        else:
            check(False, f"malformed review evidence accepted: {name}")

    binding_directory = tempfile.TemporaryDirectory(
        prefix="review-evidence-binding-", dir=ROOT / ".tmp")
    temporary = Path(binding_directory.name)
    bound = copy.deepcopy(example)
    bound.update({
        "worktree_dirty": False,
        "worktree_diff_sha256": "a" * 64,
        "build_manifest_sha256": "b" * 64,
    })
    valid_bound = Path(temporary) / "valid-bound.json"
    valid_bound.write_text(json.dumps(bound), encoding="utf-8")
    try:
        checker.check(checker.SCHEMA, valid_bound)
    except checker.EvidenceError as error:
        check(False, f"valid bound review evidence rejected: {error}")
    else:
        check(True, "valid bound review evidence accepted")

    invalid_bound = {
        "boolean-schema": lambda value: value.__setitem__("schema", True),
        "success-with-failures": lambda value: value["local_validation"]["closeout"].update(
            result="success", total=51, failed=1),
        "success-without-tests": lambda value: value["local_validation"]["ctest"].update(
            result="success", total=0, failed=0),
        "failed-exceeds-total": lambda value: value["local_validation"]["closeout"].update(
            result="failure", total=1, failed=2),
        "not-run-with-counts": lambda value: value["local_validation"]["asan_ubsan"].update(
            result="not_run", total=1, failed=0),
        "readiness-dirty": lambda value: value.__setitem__("worktree_dirty", True),
        "readiness-remote-in-progress": lambda value: value["remote_validation"][0].update(
            result="in_progress"),
        "readiness-extra-failure": lambda value: value.__setitem__("extra_tests", [{
            "name": "extra", "command": "true",
            "result": {"result": "failure", "total": 1, "failed": 1},
        }]),
        "readiness-local-failure": lambda value: value["local_validation"]["closeout"].update(
            result="failure", total=51, failed=1),
        "missing-worktree-binding": lambda value: value.pop("worktree_dirty"),
        "invalid-worktree-digest": lambda value: value.__setitem__(
            "worktree_diff_sha256", "a" * 63),
    }
    for name, mutate in invalid_bound.items():
        evidence = copy.deepcopy(bound)
        mutate(evidence)
        path = Path(temporary) / f"{name}.json"
        path.write_text(json.dumps(evidence), encoding="utf-8")
        try:
            checker.check(checker.SCHEMA, path)
        except checker.EvidenceError:
            check(True, f"invalid bound review evidence rejected: {name}")
        else:
            check(False, f"invalid bound review evidence accepted: {name}")

    for name, text in (
            ("duplicate-json-key", '{"schema": 1, "schema": 1}'),
            ("nonfinite-json", '{"value": NaN}')):
        path = Path(temporary) / f"{name}.json"
        path.write_text(text, encoding="utf-8")
        try:
            checker.load_json(path)
        except checker.EvidenceError:
            check(True, f"invalid JSON rejected: {name}")
        else:
            check(False, f"invalid JSON accepted: {name}")
    for name, invalid_schema in (
            ("unsupported-keyword", {"type": "object", "unevaluatedProperties": False}),
            ("unsupported-format", {"type": "string", "format": "regex"}),
            ("boolean-schema", True),
            ("invalid-items", {"type": "array", "items": []}),
            ("invalid-pattern", {"type": "string", "pattern": "["})):
        try:
            checker.validate({}, invalid_schema)
        except checker.EvidenceError:
            check(True, f"unsupported schema rejected: {name}")
        else:
            check(False, f"unsupported schema accepted: {name}")

    toolchain = load_toolchain()
    fake_tool = Path(temporary) / "fake-clang"
    fake_tool.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_tool.chmod(0o755)
    manifest_path = Path(temporary) / "tc-toolchain.json"
    for name, schema_value in (("boolean-schema", True), ("float-schema", 1.0)):
        manifest_path.write_text(json.dumps({
            "schema": schema_value, "tools": {"clang": str(fake_tool)},
        }), encoding="utf-8")
        try:
            toolchain.load_manifest(temporary)
        except toolchain.ToolchainError:
            check(True, f"invalid toolchain manifest rejected: {name}")
        else:
            check(False, f"invalid toolchain manifest accepted: {name}")
    manifest_path.write_text(
        '{"schema": 1, "schema": 1, "tools": {}}', encoding="utf-8")
    try:
        toolchain.load_manifest(temporary)
    except toolchain.ToolchainError:
        check(True, "duplicate-key toolchain manifest rejected")
    else:
        check(False, "duplicate-key toolchain manifest accepted")

    directories = toolchain._path_prefix({"clang": "clang"}, {})
    check("." not in directories,
          "bare toolchain command injected the current directory into PATH")
    manifest_path.write_text(json.dumps({
        "schema": 1, "tools": {"clang": str(fake_tool)},
    }), encoding="utf-8")
    with mock.patch.dict(os.environ, {
            "TC_TOOLCHAIN_JSON": str(manifest_path),
            "TC_TARGET_CLANG": str(Path(temporary) / "missing-clang")}):
        try:
            toolchain.which("clang")
        except toolchain.ToolchainError:
            check(True, "invalid explicit tool override rejected")
        else:
            check(False, "invalid explicit tool override fell back to another tool")

    custom_build = Path(temporary) / "custom-build"
    custom_build.mkdir()
    matching_build = Path(temporary) / "matching-build"
    configured_product = matching_build / "src" / "driver" / "tc-aot"
    configured_product.parent.mkdir(parents=True)
    configured_product.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    configured_product.chmod(0o755)
    path_bin = Path(temporary) / "path-bin"
    path_bin.mkdir()
    path_product = path_bin / "tc-aot"
    path_product.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    path_product.chmod(0o755)
    manifest_path.write_text(json.dumps({"schema": 1, "tools": {}}),
                             encoding="utf-8")
    with mock.patch.dict(os.environ, {
            "TC_BUILD_DIR": str(custom_build),
            "TC_TOOLCHAIN_JSON": str(manifest_path),
            "TC_AOT": "",
            "PATH": str(path_bin)}):
        try:
            toolchain.which("tc-aot")
        except toolchain.ToolchainError:
            check(True, "missing configured product did not fall back to PATH")
        else:
            check(False, "missing configured product fell back to PATH")

    with mock.patch.dict(os.environ, {
            "TC_BUILD_DIR": str(matching_build),
            "TC_TOOLCHAIN_JSON": str(manifest_path),
            "TC_AOT": "",
            "PATH": ""}):
        try:
            toolchain.which("tc-aot")
        except toolchain.ToolchainError:
            check(True, "mismatched build and manifest roots rejected")
        else:
            check(False, "mismatched build and manifest roots were mixed")

    binding_directory.cleanup()
    release = (ROOT / WORKFLOWS[0]).read_text(encoding="utf-8")
    baseline: list[str] = []
    audit.check_release_workflow(baseline, release)
    check(not baseline, f"release workflow baseline rejected: {baseline}")
    baseline_release_layout = release_layout_failures(release)
    check(not baseline_release_layout,
          f"release layout baseline rejected: {baseline_release_layout}")
    layout_marker = "      - name: Verify relocated release layout\n"
    layout_start = release.index(layout_marker)
    layout_end = release.index("\n      - name:", layout_start + len(layout_marker))
    layout_section = release[layout_start:layout_end]
    for name, expected in (
            ("release-layout-build-dir",
             'TC_BUILD_DIR: ${{ github.workspace }}/build'),
            ("release-layout-manifest",
             'TC_TOOLCHAIN_JSON: ${{ github.workspace }}/build/tc-toolchain.json')):
        mutated_section = layout_section.replace(expected + "\n", "", 1)
        mutated_release = release[:layout_start] + mutated_section + release[layout_end:]
        check(mutated_section != layout_section and
              bool(release_layout_failures(mutated_release)),
              f"release layout mutation was not rejected: {name}")
    baseline_release_audit = release_audit_failures(release)
    check(not baseline_release_audit,
          f"release audit baseline rejected: {baseline_release_audit}")
    mutated_gate = release.replace("tests/tools/acceptance_bundle.py verify",
                                   "true", 1)
    gate_failures: list[str] = []
    audit.check_release_workflow(gate_failures, mutated_gate)
    check(mutated_gate != release and bool(gate_failures),
          "release acceptance bundle mutation was not rejected")
    for name, expected in (
            ("release-audit-build-dir",
             'TC_BUILD_DIR: ${{ github.workspace }}/build'),
            ("release-audit-manifest",
             'TC_TOOLCHAIN_JSON: ${{ github.workspace }}/build/tc-toolchain.json')):
        mutated_release = release.replace(expected + "\n", "", 1)
        check(mutated_release != release and
              bool(release_audit_failures(mutated_release)),
              f"release audit mutation was not rejected: {name}")

    mutations = (
        ("manual-tag-guard", release.replace(
            'if [[ "$GITHUB_EVENT_NAME" == "workflow_dispatch" && '
            '"$GITHUB_REF_TYPE" != "tag" ]]; then', "if false; then", 1)),
        ("transcript-required", release.replace(
            "test -s build/gdb-e2e/transcript.log", "true", 1)),
        ("build-commit-output", release.replace(
            "ref: ${{ needs.gate.outputs.release_commit }}",
            "ref: ${{ github.sha }}", 1)),
        ("publish-tag-output", release.replace(
            "tag_name: ${{ needs.gate.outputs.release_tag }}",
            "tag_name: ${{ github.event.workflow_run.head_branch }}", 1)),
        ("concurrency", release.replace(
            "concurrency:\n"
            "  group: release-${{ github.event.workflow_run.head_branch || github.ref_name }}\n"
            "  cancel-in-progress: false\n\n", "", 1)),
        ("fail-open", release.replace(
            "    needs: [gate, build]\n",
            "    needs: [gate, build]\n    continue-on-error: true\n", 1)),
        ("unpinned-action", re.sub(
            r"(uses: actions/checkout@)[0-9a-f]{40}", r"\1v4", release, count=1)),
        ("pull-request-target", release.replace(
            "  workflow_dispatch:\n", "  workflow_dispatch:\n  pull_request_target:\n", 1)),
        ("evidence-query", release.replace(
            '--commit "$RELEASE_COMMIT" --event workflow_dispatch',
            "--event workflow_dispatch", 1)),
        ("evidence-workflow", release.replace(
            "--workflow release-evidence.yml", "--workflow ci.yml", 1)),
        ("bundle-verify", release.replace(
            "tests/tools/acceptance_bundle.py verify", "true", 1)),
        ("bundle-build-dir", release.replace(
            "            --build-dir build \\\n", "", 1)),
        ("bundle-artifact", release.replace(
            "candidate-acceptance-bundle", "forged-candidate-bundle", 1)),
            ("asan-bundle-reproducible-included", release.replace(
                "            --ctest-exclude '^frontend\\.memory_reproducible$' \\\n", "", 1)),
        ("asan-bundle-performance-time-included", release.replace(
            '            --ctest-exclude "$G16C_HOST_EXCLUDE" \\\n', "", 1)),
        ("generic-gate-artifact", release.replace(
            "release-evidence-bundle", "forged-bundle", 1)),
        ("generic-gate-build-dir", release.replace(
            "--build-dir build", "--build-dir forged")),
        ("release-build-order", release.replace(
            "- name: Configure and build audited commit",
            "- name: Configure and build audited commit disabled", 1)),
        ("generic-gate-verifier-bypass", release.replace(
            "release_gate_evidence.py", "true", 1)),
        ("generic-gate-commit", release.replace(
            '--release-commit "$RELEASE_COMMIT"',
            '--release-commit "0000000000000000000000000000000000000000"', 1)),
        ("g16-release-build-type", release.replace(
            "cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang",
            "cmake -S . -B build -DCMAKE_C_COMPILER=clang", 1)),
        ("release-only-long-branch", release.replace(
            "conformance\\.s10_long_branch", "conformance\\.s10_longterm", 1)),
        ("duplicate-audit", release.replace(
            "          python3 tests/tools/s10_release_audit.py --check \\\n",
            "          python3 tests/tools/s10_release_audit.py --check\n"
            "          python3 tests/tools/s10_release_audit.py --check \\\n", 1)),
        ("default-write-permission", release.replace(
            "permissions:\n  contents: read\n",
            "permissions:\n  contents: write\n", 1)),
        ("unscoped-candidate-cleanup", release.replace(
            "rm -r -- .tmp/release-evidence", "rm -r -- build", 1)),
        ("evidence-status", release.replace(
            "--status success", "--status completed", 1)),
        ("evidence-event", release.replace(
            "--event workflow_dispatch", "--event push", 1)),
        ("publish-read-only", release.replace(
            "    permissions:\n      contents: write\n",
            "    permissions:\n      contents: read\n", 1)),
        ("build-without-gate", release.replace(
            "  build:\n    needs: gate\n",
            "  build:\n    needs: []\n", 1)),
        ("publish-without-build", release.replace(
            "    needs: [gate, build]\n",
            "    needs: [gate]\n", 1)),
        ("tag-create-bypass", release.replace(
            'git tag -a "$RELEASE_TAG"', "true", 1)),
        ("tag-push-bypass", release.replace(
            'git push origin "$RELEASE_TAG"', "true", 1)),
        ("tag-commit-mismatch", release.replace(
            'if [[ "$tag_commit" != "$RELEASE_COMMIT" ]]; then', "if false; then", 1)),
        ("auto-tag-creation-guard", release.replace(
            'if [[ "$GITHUB_EVENT_NAME" != "workflow_run" ]]; then', "if false; then", 1)),
        ("duplicate-release-guard", release.replace(
            "Release $RELEASE_TAG is already published",
            "replacing existing release", 1)),
        ("gate-catalog-query", release.replace(
            'train_id="$(python3 tests/tools/release_catalog.py --query-train "$RELEASE_TAG")"',
            'train_id="R2"', 1)),
        ("gate-evidence-bypass", release.replace(
            "python3 tests/tools/release_gate_evidence.py", "true", 1)),
        ("release-evidence-bypass", release.replace(
            "python3 tests/tools/release_evidence.py verify", "true", 1)),
        ("release-evidence-attestation-workflow", release.replace(
            "--attestation-workflow .github/workflows/release-evidence.yml",
            "--attestation-workflow .github/workflows/ci.yml", 1)),
        ("candidate-ref-drift", release.replace(
            '--ref "$CANDIDATE_REF"', '--ref "refs/tags/$RELEASE_TAG"', 1)),
        ("release-evidence-tag-required", release.replace(
            "--fetch --require-release-tag", "--fetch", 1)),
        ("g11-evidence-copy-missing", release.replace(
            "cp -R .tmp/release-evidence/gdb-e2e-evidence build/gdb-e2e", "true", 1)),
        ("gate-release-commit", release.replace(
            '--release-commit "$RELEASE_COMMIT"', "")),
        ("gate-fetch", release.replace("--fetch", "")),
        ("release-direct-query", release.replace(
            'gh release view "$RELEASE_TAG"',
            "gh release list --limit 100", 1)),
        ("release-query-fail-open", release.replace(
            'elif [[ "$release_state" == *"release not found"* ]]; then\n'
            '            release_state=""\n'
            '          else\n'
            '            echo "$release_state" >&2\n'
            '            exit 1',
            'else\n            release_state=""', 1)),
        ("draft-auto-recovery", release.replace(
            'if [[ "$release_state" == "true" && "$GITHUB_EVENT_NAME" != "workflow_dispatch" ]]; then',
            "if false; then", 1)),
    )
    for name, mutated in mutations:
        found: list[str] = []
        audit.check_release_workflow(found, mutated)
        check(bool(found), f"workflow mutation was not rejected: {name}")

    for relative in WORKFLOWS:
        text = (ROOT / relative).read_text(encoding="utf-8")
        check(re.search(r"(?m)^permissions:\s*\n\s+contents: read\s*$", text) is not None,
              f"{relative}: default token permissions are not read-only")
        check("pull_request_target:" not in text,
              f"{relative}: pull_request_target is forbidden")
        check("continue-on-error: true" not in text,
              f"{relative}: fail-open step is forbidden")
        check(not dependency_failures(text),
              f"{relative}: dependency baseline rejected: {dependency_failures(text)}")
        actions = re.findall(r"(?m)^\s*uses:\s*(\S+)", text)
        check(bool(actions), f"{relative}: no actions found")
        for action in actions:
            reference = action.rsplit("@", 1)[-1]
            check(re.fullmatch(r"[0-9a-f]{40}", reference) is not None,
                  f"{relative}: action is not SHA-pinned: {action}")
        blocks = shell_blocks(text)
        check(bool(blocks), f"{relative}: no shell blocks found")
        for index, block in enumerate(blocks, 1):
            result = subprocess.run(["bash", "-n"], input=block, text=True,
                                    capture_output=True, timeout=30)
            check(result.returncode == 0,
                  f"{relative}: shell block {index} failed bash -n: {result.stderr}")

    required_script = ROOT / ".github/scripts/required-tools.sh"
    check(required_script.is_file(), "required-tools script is missing")
    required_text = required_script.read_text(encoding="utf-8")
    check('exit "$missing"' in required_text,
          "required-tools script does not fail closed")
    required_fixtures = (
        "tests/fixtures/inline_asm/external_symbol_root/asm_test_root.S",
        "tests/fixtures/inline_asm/external_symbol_allowlist/asm_test_root.S",
        "tests/fixtures/inline_asm/external_symbol_allowlist/my_tc_x.S",
        "tests/fixtures/inline_asm/external_symbol_allowlist/foo.tc_bar.S",
    )
    for fixture in required_fixtures:
        check(fixture in required_text,
              f"required-tools script does not check tracked fixture {fixture}")
    check(".github/scripts/build-artifact.py" in required_text,
          "required-tools script does not check the build artifact helper")
    missing_tool = subprocess.run(
        ["/bin/bash", str(required_script)], cwd=ROOT,
        env={**os.environ, "PATH": "/nonexistent"},
        capture_output=True, text=True, timeout=30)
    check(missing_tool.returncode != 0 and "MISS clang" in missing_tool.stderr,
          "required-tools script did not fail fast on a missing tool")
    with tempfile.TemporaryDirectory(prefix="required-tools-index-",
                                     dir=ROOT / ".tmp") as temporary:
        index = Path(temporary) / "index"
        index_env = {**os.environ, "GIT_INDEX_FILE": str(index)}
        subprocess.run(["git", "read-tree", "HEAD"], cwd=ROOT, env=index_env,
                       check=True, capture_output=True, timeout=30)
        for fixture in required_fixtures:
            subprocess.run(["git", "update-index", "--force-remove", fixture],
                           cwd=ROOT, env=index_env, check=True,
                           capture_output=True, timeout=30)
        untracked = subprocess.run(
            ["/bin/bash", str(required_script)], cwd=ROOT, env=index_env,
            capture_output=True, text=True, timeout=30)
        check(untracked.returncode != 0 and "MISS tracked" in untracked.stderr,
              "required-tools script accepted untracked inline-asm fixtures")

    ci = (ROOT / WORKFLOWS[1]).read_text(encoding="utf-8")
    check(not ci_structure_failures(ci),
          f"CI layered structure baseline rejected: {ci_structure_failures(ci)}")
    for name, mutated in (
            ("pr-impact-bypass", ci.replace("tests/tools/test_impact.py", "true", 1)),
            ("long-branch-evidence-bypass", ci.replace(
                "--long-branch-log", "--long-branch-log-disabled", 1)),
            ("candidate-not-push-only", ci.replace("inputs.release_evidence", "false")),
            ("gdb-peer-not-push-only", ci.replace("inputs.release_evidence", "false")),
            ("macos-host-missing", ci.replace(
                "vars.TC_RELEASE_MACOS_RUNNER", "ubuntu-26.04")),
            ("macos-host-serial", ci.replace('-j "$TC_TEST_JOBS"', "", 1)),
            ("macos-g16-split-job", ci.replace(
                "  g16-evidence:\n",
                "  g16-prepare-reports:\n    runs-on: macos-15\n\n  g16-evidence:\n", 1)),
            ("g16-evidence-macos", ci.replace(
                "    needs: [test-core, test-gates, test-closeout, test-host]\n"
                "    runs-on: ubuntu-26.04",
                "    needs: [test-core, test-gates, test-closeout, test-host]\n"
                "    runs-on: macos-15", 1)),
            ("macos-host-g16-missing", ci.replace(
                "tests/tools/frontend_memory_stage_reports.py", "", 1)),
            ("macos-host-time-acceptance-missing", ci.replace(
                "python3 tests/acceptance.py --build-dir build --phase ctest \\\n"
                "            --include '^frontend\\.memory_time$' \\\n",
                "true \\\n", 1)),
            ("macos-host-time-selection-broad", ci.replace(
                "--include '^frontend\\.memory_time$'", "--include '.*'", 1)),
            ("macos-host-report-order", ci.replace(
                "- name: Record measurement host identity",
                "- name: Disabled measurement host identity", 1)),
            ("macos-host-test-ids-hardcoded", ci.replace(
                '"test_ids": sorted(test_ids)',
                '"test_ids": ["frontend.memory_time"]', 1)),
            ("macos-host-runner-label", ci.replace(
                "HOST_RUNNER_LABEL: ${{ github.event_name == 'workflow_dispatch' && "
                "inputs.release_evidence && vars.TC_RELEASE_MACOS_RUNNER || 'macos-15' }}",
                "HOST_RUNNER_LABEL: ${{ vars.TC_RELEASE_MACOS_RUNNER || 'macos-15' }}", 1)),
            ("macos-host-time-artifact-missing", ci.replace(
                "name: g16-host-ctest", "name: forged-g16-host-ctest", 1)),
            ("macos-host-time-download-missing", ci.replace(
                "name: g16-host-ctest\n          path: .tmp/acceptance/ci-host\n",
                "name: g16-host-ctest\n          path: .tmp/forged-host-ctest\n", 1)),
            ("macos-host-time-argument-missing", ci.replace(
                "            --host-ctest-report-dir .tmp/acceptance/ci-host \\\n", "", 1)),
            ("gdb-peer-gate-missing", ci.replace("test-gdb-peer:", "test-gdb-peer-disabled:", 1)),
            ("gdb-peer-not-required", ci.replace("--require-cross-user", "", 1)),
            ("gdb-peer-not-candidate-dependency", ci.replace(
                  "needs: [test-core, test-gates, test-host, test-gdb-peer, test-closeout, g16-evidence, g16c-evidence]",
                  "needs: [test-core, test-gates, test-host, test-closeout, g16-evidence, g16c-evidence]", 1)),
             ("g16-not-candidate-dependency", ci.replace(
                  "needs: [test-core, test-gates, test-host, test-gdb-peer, test-closeout, g16-evidence, g16c-evidence]",
                  "needs: [test-core, test-gates, test-host, test-gdb-peer, test-closeout, g16c-evidence]", 1)),
             ("g16c-not-candidate-dependency", ci.replace(
                  "needs: [test-core, test-gates, test-host, test-gdb-peer, test-closeout, g16-evidence, g16c-evidence]",
                  "needs: [test-core, test-gates, test-host, test-gdb-peer, test-closeout, g16-evidence]", 1)),
             ("g16-job-missing", ci.replace("g16-evidence:", "g16-evidence-disabled:", 1)),
             ("workflow-dispatch-missing", ci.replace("  workflow_dispatch:\n", "", 1)),
             ("g16-finalizer-heavy-work", ci.replace(
                  "      - name: Create G16a evidence bundle\n",
                 "      - name: Rebuild stage reports and binaries\n"
                 "        run: python3 tests/tools/frontend_memory_stage_reports.py "
                 "--output-dir .tmp/g16-stages --jobs 4 --repeat 2\n\n"
                  "      - name: Create G16a evidence bundle\n", 1)),
             ("pr-full-fallback-itemized", ci.replace(
                 "--shard-count 4 --all-shards --mode single",
                 "--shard-count 4 --all-shards", 1)),
             ("core-budget-missing", ci.replace("--max-seconds 1500", "", 1)),
              ("g16-fixtures-missing", ci.replace(
                   "tests/tools/frontend_memory_fixtures.py", "")),
              ("g16-artifact-missing", ci.replace("name: g16a-evidence-bundle", "name: forged-g16a-bundle", 1)),
              ("g16b-artifact-missing", ci.replace("name: g16b-evidence-bundle", "name: forged-g16b-bundle", 1)),
               ("g16-mutation-upload-path", ci.replace(
                   "path: .tmp/frontend-memory-mutations.jsonl",
                   "path: build/frontend-memory-mutations.jsonl", 1)),
              ("g16-mutation-download-path", ci.replace(
                  "path: .tmp/frontend-memory-mutations",
                  "path: .tmp/frontend-memory-mutations.jsonl", 1)),
             ("g16-attestation-missing", ci.replace(
                   "subject-path: .tmp/g16a-evidence/g16-evidence.json", "", 1)),
              ("g16b-attestation-missing", ci.replace(
                   "subject-path: .tmp/g16b-evidence/g16-evidence.json", "", 1)),
             ("host-not-candidate-dependency", ci.replace(
                  "needs: [test-core, test-gates, test-host, test-gdb-peer, test-closeout, g16-evidence, g16c-evidence]",
                  "needs: [test-core, test-gates, test-gdb-peer, test-closeout, g16-evidence, g16c-evidence]", 1)),
            ("linux-build-artifact-missing", ci.replace(
                "name: build-linux-stats", "name: forged-build-linux-stats", 1)),
            ("linux-build-checksum-missing", ci.replace(
                ".tmp/build-linux-stats.tar.gz.sha256", "")),
            ("linux-build-unpack-missing", ci.replace(
                "build-artifact.py unpack", "true", 1)),
            ("linux-release-missing", ci.replace("-DCMAKE_BUILD_TYPE=Release ", "", 1)),
            ("linux-time-gate-included", ci.replace(
                '--exclude "$G16C_HOST_EXCLUDE"', "", 1)),
            ("core-shard-matrix-missing", ci.replace(
                "shard_index: [0, 1, 2, 3]", "shard_index: [0]", 1)),
            ("evidence-lane-missing", ci.replace(
                "test-evidence-shards:", "test-evidence-shards-disabled:", 1)),
            ("evidence-shard-count-drift", ci.replace(
                "--evidence-shards 4", "--evidence-shards 2", 1)),
            ("evidence-matrix-overlap", ci.replace(
                "shard_index: [4, 5, 6, 7]", "shard_index: [0, 1]", 1)),
            ("gates-shard-matrix-missing", ci.replace(
                "shard_index: [0, 1]", "shard_index: [0]", 1)),
            ("core-aggregate-missing", ci.replace(
                "--phase aggregate", "--phase ctest", 1)),
            ("core-all-shards-regression", ci.replace(
                '--shard-index "${{ matrix.shard_index }}" --shard-count 8',
                "--shard-count 8 --all-shards", 1)),
            ("closeout-reuse-missing", ci.replace(
                "name: acceptance-reports-core-Linux\n          path: .tmp/acceptance/ci-closeout",
                "name: acceptance-reports-core-Linux\n          path: .tmp/acceptance/ci-core", 1)),
            ("pr-build-reuse-missing", ci.replace(
                "test-pr:\n    if: github.event_name == 'pull_request'\n    needs: build-linux-stats",
                "test-pr:\n    if: github.event_name == 'pull_request'", 1)),
            ("g16-build-artifact-missing", ci.replace(
                "name: build-macos-stats", "name: forged-build-macos-stats", 1)),
            ("release-tag-matrix-rerun", ci.replace(
                '  push:\n    branches: [master, "tc-0.0.*"]\n',
                '  push:\n    branches: [master, "tc-0.0.*"]\n    tags: ["v*"]\n', 1)),
            ("arm-qemu-missing", ci.replace("qemu-system-arm", "")),
            ("invalid-aarch64-package", ci.replace(
                "qemu-system-arm", "qemu-system-arm qemu-system-aarch64", 1))):
        check(mutated != ci and bool(ci_structure_failures(mutated)),
              f"CI layered mutation was not rejected: {name}")
    nightly = (ROOT / WORKFLOWS[4]).read_text(encoding="utf-8")
    check(not nightly_structure_failures(nightly),
          f"nightly baseline rejected: {nightly_structure_failures(nightly)}")
    for name, mutated in (
            ("nightly-schedule-missing", nightly.replace("schedule:", "disabled:", 1)),
            ("nightly-performance-missing", nightly.replace("backend\\.perf", "backend\\.unit", 1))):
        check(mutated != nightly and bool(nightly_structure_failures(mutated)),
              f"nightly mutation was not rejected: {name}")
    gdb = (ROOT / WORKFLOWS[3]).read_text(encoding="utf-8")
    check("workflow_dispatch:" in gdb and "push:" not in gdb and
          "pull_request:" not in gdb,
          "GDB evidence workflow must be manual-only")
    baseline_collection = evidence_collection_failures(gdb)
    check(not baseline_collection,
          f"GDB evidence collection baseline rejected: {baseline_collection}")
    chown_line = '          sudo chown -R "$(id -u):$(id -g)" build\n'
    mutated_collection = gdb.replace(chown_line, "", 1)
    check(mutated_collection != gdb and
          bool(evidence_collection_failures(mutated_collection)),
          "GDB evidence collection mutation was not rejected: build-ownership")
    baseline_gdb = evidence_audit_failures(gdb)
    check(not baseline_gdb, f"GDB evidence audit baseline rejected: {baseline_gdb}")
    for name, expected in (
            ("evidence-build-dir",
             'TC_BUILD_DIR: ${{ github.workspace }}/build'),
            ("evidence-manifest",
             'TC_TOOLCHAIN_JSON: ${{ github.workspace }}/build/tc-toolchain.json')):
        mutated_gdb = gdb.replace(expected + "\n", "", 1)
        check(mutated_gdb != gdb and bool(evidence_audit_failures(mutated_gdb)),
              f"GDB evidence audit mutation was not rejected: {name}")
    release_evidence = (ROOT / WORKFLOWS[5]).read_text(encoding="utf-8")
    check(not release_evidence_structure_failures(release_evidence),
          f"release evidence baseline rejected: {release_evidence_structure_failures(release_evidence)}")
    for name, mutated in (
            ("release-evidence-catalog-bypass", release_evidence.replace(
                "release_catalog.py --check --verify-git --fetch", "true", 1)),
            ("release-evidence-commit-guard", release_evidence.replace(
                'test "$CANDIDATE_COMMIT" = "$GITHUB_SHA"', "true", 1)),
            ("release-evidence-branch-selector", release_evidence.replace(
                "select(.headBranch", "select(.databaseId")),
            ("release-evidence-host-runner", release_evidence.replace(
                "release_evidence.py collect",
                "release_evidence.py collect --host-os forged", 1)),
            ("release-evidence-query-commit", release_evidence.replace(
                '--commit "$CANDIDATE_COMMIT" --event workflow_dispatch',
                "--event workflow_dispatch")),
            ("release-evidence-dispatch-bypass", release_evidence.replace(
                "gh workflow run ci.yml", "true", 1)),
            ("release-evidence-actions-permission", release_evidence.replace(
                "      actions: write\n", "", 1)),
            ("release-evidence-watch-bypass", release_evidence.replace(
                "gh run watch", "true")),
            ("release-evidence-collect-bypass", release_evidence.replace(
                "release_evidence.py collect", "true", 1)),
            ("release-evidence-verify-bypass", release_evidence.replace(
                "release_evidence.py verify", "true", 1)),
            ("release-evidence-build-dir", release_evidence.replace(
                "--build-dir build", "--build-dir forged", 1)),
            ("release-evidence-aot-off", release_evidence.replace(
                "-DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=ON\n",
                "-DCMAKE_C_COMPILER=clang -DTC_ENABLE_AOT_TESTS=OFF "
                "-DTC_FRONTEND_MEMORY_STATS=ON\n", 1)),
            ("release-evidence-stats-off", release_evidence.replace(
                " -DTC_FRONTEND_MEMORY_STATS=ON", "", 1)),
            ("release-evidence-attestation-missing", release_evidence.replace(
                "subject-path: .tmp/release-evidence/release-evidence.json", "", 1)),
            ("release-evidence-artifact-drift", release_evidence.replace(
                "name: release-evidence-bundle", "name: forged-release-evidence", 1))):
        check(mutated != release_evidence and
              bool(release_evidence_structure_failures(mutated)),
              f"release evidence mutation was not rejected: {name}")

    g17a = (ROOT / WORKFLOWS[6]).read_text(encoding="utf-8")
    check(not g17a_structure_failures(g17a),
          f"G17a evidence baseline rejected: {g17a_structure_failures(g17a)}")
    for name, mutated in (
            ("g17a-manual-only", g17a.replace(
                "  workflow_dispatch:\n", "  workflow_dispatch:\n  push:\n", 1)),
            ("g17a-attestation-missing", g17a.replace(
                "subject-path: .tmp/g17a-evidence/evidence.json", "", 1)),
            ("g17a-artifact-drift", g17a.replace(
                "name: g17a-evidence", "name: forged-g17a-evidence", 1)),
            ("g17a-closeout-missing", g17a.replace(
                "tests/closeout.py", "true", 1)),
            ("g17a-generator-bypass", g17a.replace(
                "tests/tools/g17a_evidence.py", "true", 1)),
            ("g17a-aot-off", g17a.replace(
                "-DTC_FRONTEND_MEMORY_STATS=ON",
                "-DTC_ENABLE_AOT_TESTS=OFF -DTC_FRONTEND_MEMORY_STATS=ON", 1)),
            ("g17a-default-write", g17a.replace(
                "permissions:\n  contents: read\n",
                "permissions:\n  contents: write\n", 1))):
        check(mutated != g17a and bool(g17a_structure_failures(mutated)),
              f"G17a evidence mutation was not rejected: {name}")

    g17b = (ROOT / WORKFLOWS[7]).read_text(encoding="utf-8")
    check(not g17b_structure_failures(g17b),
          f"G17b evidence baseline rejected: {g17b_structure_failures(g17b)}")
    for name, mutated in (
            ("g17b-manual-only", g17b.replace(
                "  workflow_dispatch:\n", "  workflow_dispatch:\n  push:\n", 1)),
            ("g17b-attestation-missing", g17b.replace(
                "subject-path: .tmp/g17b-evidence/evidence.json", "", 1)),
            ("g17b-artifact-drift", g17b.replace(
                "name: g17b-evidence", "name: forged-g17b-evidence", 1)),
            ("g17b-closeout-missing", g17b.replace(
                "tests/closeout.py", "true", 1)),
            ("g17b-generator-bypass", g17b.replace(
                "tests/tools/g17b_evidence.py", "true", 1)),
            ("g17b-aot-off", g17b.replace(
                "-DTC_FRONTEND_MEMORY_STATS=ON",
                "-DTC_ENABLE_AOT_TESTS=OFF -DTC_FRONTEND_MEMORY_STATS=ON", 1)),
            ("g17b-default-write", g17b.replace(
                "permissions:\n  contents: read\n",
                "permissions:\n  contents: write\n", 1))):
        check(mutated != g17b and bool(g17b_structure_failures(mutated)),
              f"G17b evidence mutation was not rejected: {name}")

    g17c = (ROOT / WORKFLOWS[8]).read_text(encoding="utf-8")
    check(not g17c_structure_failures(g17c),
          f"G17c evidence baseline rejected: {g17c_structure_failures(g17c)}")
    for name, mutated in (
            ("g17c-manual-only", g17c.replace(
                "  workflow_dispatch:\n", "  workflow_dispatch:\n  push:\n", 1)),
            ("g17c-attestation-missing", g17c.replace(
                "subject-path: .tmp/g17c-evidence/evidence.json", "", 1)),
            ("g17c-artifact-drift", g17c.replace(
                "name: g17c-evidence", "name: forged-g17c-evidence", 1)),
            ("g17c-closeout-missing", g17c.replace(
                "tests/closeout.py", "true", 1)),
            ("g17c-generator-bypass", g17c.replace(
                "tests/tools/g17c_evidence.py", "true", 1)),
            ("g17c-aot-off", g17c.replace(
                "-DTC_FRONTEND_MEMORY_STATS=ON",
                "-DTC_ENABLE_AOT_TESTS=OFF -DTC_FRONTEND_MEMORY_STATS=ON", 1)),
            ("g17c-default-write", g17c.replace(
                "permissions:\n  contents: read\n",
                "permissions:\n  contents: write\n", 1))):
        check(mutated != g17c and bool(g17c_structure_failures(mutated)),
              f"G17c evidence mutation was not rejected: {name}")

    catalog = release_catalog.load_catalog()
    check(release_catalog.find_release(catalog, "v0.0.56")["id"] == "R2",
          "catalog does not resolve R2 release")
    try:
        release_catalog.find_release(catalog, "v0.0.53")
    except release_catalog.ReleaseCatalogError:
        check(True, "phase version was rejected as a release tag")
    else:
        check(False, "phase version was accepted as a release tag")

    modern = copy.deepcopy(catalog)
    phase = next(item for train in modern["trains"] if train["id"] == "R2"
                 for item in train["phases"] if item["version"] == "0.0.54")
    gate = next(item for item in phase["gates"] if item["id"] == "G17a")
    gate.update({
        "status": "passed", "commit": "a" * 40,
        "tag": "gate-v0.0.54-g17a-corrective-1",
        "evidence": {
            "schema": "tc-gate-evidence-ref-v1",
            "workflow": ".github/workflows/ci.yml", "run_id": 1,
            "event": "workflow_dispatch", "ref": "refs/heads/tc-0.0.54",
            "artifact": "g17a-evidence", "path": "evidence.json",
            "sha256": "b" * 64,
        },
    })
    try:
        release_catalog.validate_catalog(modern)
    except release_catalog.ReleaseCatalogError:
        check(True, "0.0.54 corrective gate tag was rejected")
    else:
        check(False, "0.0.54 corrective gate tag was accepted")
    gate["tag"] = "gate-v0.0.54-g17a-r1"
    release_catalog.validate_catalog(modern)
    check(True, "0.0.54 revision gate tag was accepted")

    with tempfile.TemporaryDirectory(prefix="release-catalog-adv-", dir=ROOT / ".tmp") as temporary:
        root = Path(temporary)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.email", "adv@example.invalid"],
                       cwd=root, check=True)
        subprocess.run(["git", "config", "user.name", "TC adversarial"],
                       cwd=root, check=True)
        (root / "base").write_text("base\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "base"], cwd=root, check=True)
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root,
                                         text=True).strip()
        subprocess.run(["git", "tag", "-a", "gate-v0.0.51", "-m", "G15", commit],
                       cwd=root, check=True)
        subprocess.run(["git", "tag", "-a", "v0.0.51", "-m", "release", commit],
                       cwd=root, check=True)
        remote = root / "remote.git"
        clone = root / "clone"
        subprocess.run(["git", "clone", "--bare", "-q", str(root), str(remote)], check=True)
        subprocess.run(["git", "clone", "--no-tags", "-q", str(remote), str(clone)],
                       check=True)
        mini = {
            "schema": "tc-release-catalog-v2", "catalog_revision": 1,
            "trains": [{
                "id": "R0", "status": "released",
                "release": {"version": "0.0.51", "tag": "v0.0.51", "commit": commit},
                "phases": [{
                    "version": "0.0.51", "status": "passed", "phase_spec": None,
                    "gates": [{"id": "G15", "status": "passed",
                               "tag": "gate-v0.0.51", "commit": commit}],
                }],
            }],
        }
        try:
            release_catalog.verify_git_bindings(mini, root=clone, fetch=False)
        except release_catalog.ReleaseCatalogError:
            check(True, "missing local tags failed closed")
        else:
            check(False, "missing local tags were accepted")
        release_catalog.verify_git_bindings(mini, root=clone, fetch=True)
        check(True, "remote tag fetch repaired a clean no-tags clone")
    asan = (ROOT / WORKFLOWS[2]).read_text(encoding="utf-8")
    asan_failures = asan_matrix_failures(asan)
    check(not asan_failures,
          f"ASan matrix/build reuse baseline rejected: {asan_failures}")
    for name, mutated in (
            ("asan-build-artifact-missing", asan.replace(
                "name: build-linux-asan", "name: forged-build-linux-asan", 1)),
            ("asan-build-checksum-missing", asan.replace(
                ".tmp/build-linux-asan.tar.gz.sha256", "")),
            ("asan-build-unpack-missing", asan.replace(
                "build-artifact.py unpack", "true", 1)),
            ("asan-reproducible-included", asan.replace(
                "--exclude '^frontend\\.memory_reproducible$'", "", 1)),
        ("asan-performance-time-included", asan.replace(
            '--exclude "$G16C_HOST_EXCLUDE"', "", 1)),
            ("asan-core-matrix-missing", asan.replace(
                "shard_index: [0, 1, 2, 3]", "shard_index: [0]", 1)),
            ("asan-evidence-lane-missing", asan.replace(
                "asan-evidence-shards:", "asan-evidence-shards-disabled:", 1)),
            ("asan-evidence-shard-count-drift", asan.replace(
                "--evidence-shards 4", "--evidence-shards 2", 1)),
            ("asan-evidence-matrix-overlap", asan.replace(
                "shard_index: [4, 5, 6, 7]", "shard_index: [0, 1]", 1)),
            ("asan-gates-matrix-missing", asan.replace(
                "shard_index: [0, 1]", "shard_index: [0]", 1)),
            ("asan-core-aggregate-missing", asan.replace(
                "--phase aggregate", "--phase ctest", 1)),
            ("asan-core-budget-missing", asan.replace("--max-seconds 1500", "", 1)),
            ("asan-bundle-dependency-missing", asan.replace(
                "needs: [asan-core, asan-gates]", "needs: [asan-core]", 1)),
            ("asan-dependency-timeout-missing", asan.replace(
                "      - name: Install dependencies\n        timeout-minutes: 15",
                "      - name: Install dependencies", 1)),
            ("asan-dependency-retry-missing", asan.replace(
                "Acquire::Retries=3", "Acquire::Retries=0", 1))):
        check(mutated != asan and bool(asan_matrix_failures(mutated)),
              f"ASan matrix mutation was not rejected: {name}")
    check('tags: ["v*"]' not in asan,
          "ASan release tags must not rerun the full matrix")
    for name, text in (("CI", ci), ("ASan", asan)):
        check('branches: [master, "tc-0.0.*"]' in text,
              f"{name}: branch trigger is missing")
        check('tags: ["v*"]' not in text,
              f"{name}: release tags must not rerun the full matrix")
        check("pull_request:" in text, f"{name}: pull_request trigger is missing")
        check("--exclude '^conformance\\.s10_long_branch$'" in text,
              f"{name}: resource-heavy long-branch exclusion is missing")
        check("--phase ctest" in text and
              "--exclude '^adversarial\\.'" in text,
              f"{name}: core CTest phase does not exclude adversarial tests")
        check("--phase gates" in text,
              f"{name}: adversarial gate phase is missing")
        check("tests/closeout.py" not in text,
              f"{name}: adversarial tests are still run through a duplicate gate")
    check("UBScan" not in ci + asan + release,
          "UBScan must not be claimed as a configured workflow")

    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        print(f"adversarial workflows: {len(failures)} failure(s), {checks} checks")
        return 1
    print(f"adversarial workflows: {checks} structure/mutation/shell checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
