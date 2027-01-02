#!/usr/bin/env python3
"""S10 release audit (test plan S10 / design §12/§14/§15).

Checks the release surface of the 0.0.54 toolchain with frozen 0.0.54
language contracts:

  * closed diagnostic set (80 TC_CE_* + 15 TC_RE_*), no extra codes;
  * private tc_core static library, no install/export rule, hidden symbols;
  * exactly three private tool entry points (tc, tc-vm, tc-aot), no C host
    public library or embedding API;
  * documented implementation limits use the internal-error channel, not
    TC_ERR_OUT_OF_MEMORY;
  * the freestanding RISC-V image has no undefined/libc symbols;
  * version and documentation consistency (current capabilities, gate state,
    changelog, links, target list);
  * release workflow binding of validated tag/commit outputs and mandatory
    signed G11 evidence for automatic and manual releases.

Run:
    python3 tests/tools/s10_release_audit.py --check
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(HERE))
import toolchain  # noqa: E402
import release_gate_evidence  # noqa: E402

CASE_ID = "TC-REL-S10-0001"


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def strip_cmake_comments(text: str) -> str:
    def blank(match: re.Match[str]) -> str:
        return "".join("\n" if char == "\n" else " "
                       for char in match.group(0))

    text = re.sub(r"#\[(?P<equals>=*)\[.*?\](?P=equals)\]", blank, text,
                  flags=re.S)
    lines = []
    for line in text.splitlines(keepends=True):
        chars = list(line)
        quoted = False
        escaped = False
        for index, char in enumerate(chars):
            if quoted:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    quoted = False
            elif char == '"':
                quoted = True
            elif char == "#":
                for comment in range(index, len(chars)):
                    if chars[comment] == "\n":
                        break
                    chars[comment] = " "
                break
        lines.append("".join(chars))
    return "".join(lines)


def cmake(relative: str) -> str:
    return strip_cmake_comments(read(relative))


def tool(name: str, env: str) -> str:
    value = os.environ.get(env)
    if value:
        return value
    try:
        return toolchain.which(name)
    except toolchain.ToolchainError:
        if name in {"tc", "tc-vm", "tc-aot", "tc-reduce"} and \
                (os.environ.get("TC_BUILD_DIR") or os.environ.get("TC_TOOLCHAIN_JSON")):
            raise SystemExit(f"configured product tool '{name}' not found (set {env})")
        found = shutil.which(name)
        if not found:
            raise SystemExit(f"required tool '{name}' not found (set {env})")
        return found


def llvm_tool(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    for hint in ("/opt/homebrew/opt/llvm/bin", "/usr/local/opt/llvm/bin",
                 "/opt/homebrew/bin", "/usr/bin"):
        candidate = Path(hint) / name
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def run_nm(command: list[str], failures: list[str],
           label: str) -> bytes | None:
    proc = subprocess.run(command, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=60)
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        failures.append(f"{CASE_ID}: {label} failed: {detail}")
        return None
    return proc.stdout


def check_codes(failures: list[str]) -> None:
    sys.path.insert(0, str(ROOT / "tests" / "traceability"))
    from gen_codes import parse_standard_codes  # noqa: E402

    standard_codes = {
        entry["code"]
        for entry in parse_standard_codes(read("docs/standards/TC语言及编译器标准-0.0.54.md"))
    }
    codes = read("src/diagnostic/codes.inc")
    ce = re.findall(r"\bTC_CE_[A-Z0-9_]+\b", codes)
    re_codes = re.findall(r"\bTC_RE_[A-Z0-9_]+\b", codes)
    implementation_codes = set(ce) | set(re_codes)
    if len(set(ce)) != 80:
        failures.append(f"{CASE_ID}: {len(set(ce))} TC_CE_* codes, expected 80")
    if len(set(re_codes)) != 15:
        failures.append(
            f"{CASE_ID}: {len(set(re_codes))} TC_RE_* codes, expected 15")
    if implementation_codes != standard_codes:
        failures.append(
            f"{CASE_ID}: implementation diagnostic names differ from the standard: "
            f"missing={sorted(standard_codes - implementation_codes)}, "
            f"extra={sorted(implementation_codes - standard_codes)}")
    payload = json.loads(read("tests/traceability/codes.json"))
    json_codes = {entry["code"] for entry in payload["codes"]}
    if json_codes != standard_codes:
        failures.append(
            f"{CASE_ID}: traceability diagnostic names differ from the standard: "
            f"missing={sorted(standard_codes - json_codes)}, "
            f"extra={sorted(json_codes - standard_codes)}")
    if "TC_ERR_OUT_OF_MEMORY" in implementation_codes:
        failures.append(f"{CASE_ID}: TC_ERR_OUT_OF_MEMORY entered the language set")


def check_release_workflow(failures: list[str], workflow: str) -> None:
    def require(needle: str, message: str) -> None:
        if needle not in workflow:
            failures.append(f"{CASE_ID}: {message}")

    def require_pattern(pattern: str, message: str, flags: int = 0) -> None:
        if re.search(pattern, workflow, flags) is None:
            failures.append(f"{CASE_ID}: {message}")

    for needle in (
            "dist/package/tc",
            "dist/package/tc-vm",
            "dist/package/tc-aot",
            "cp -R build/src/driver/resources dist/package/resources",
            "tests/tools/release_layout_test.py",
            "COPYFILE_DISABLE=1 tar -czf dist/tc-${{ matrix.platform }}.tar.gz -C dist/package .",
            "path: dist/tc-${{ matrix.platform }}.tar.gz"):
        require(needle, f"release workflow lacks {needle!r}")
    for needle in (
            "workflow_run:", 'workflows: ["Release Evidence"]', "workflow_dispatch:",
            "contents: write", "actions: read", "attestations: read",
            "    permissions:\n      contents: write\n      actions: read\n      attestations: read",
            "workflow_run.head_repository.full_name == github.repository",
            "github.event.workflow_run.event == 'workflow_dispatch'",
            "github.event.workflow_run.conclusion == 'success'",
             "      - name: Configure and build audited commit\n",
            "      - name: Download final release evidence\n",
            "release-evidence-bundle",
            "git tag -a \"$RELEASE_TAG\"",
            "git push origin \"$RELEASE_TAG\"",
            "CANDIDATE_REF", "CI_RUN_ID", "ASAN_RUN_ID",
            "CI_EVENT", "ASAN_EVENT", '--event "$CI_EVENT"', '--event "$ASAN_EVENT"',
            "tests/tools/acceptance_bundle.py verify",
            "--build-dir build",
            "candidate-acceptance-bundle",
            "asan-acceptance-bundle",
            "--workflow .github/workflows/ci.yml",
            '--ref "$CANDIDATE_REF"',
            '--commit "$RELEASE_COMMIT"',
            "--require-closeout",
            "--ctest-exclude '^frontend\\.memory_reproducible$'",
            '--ctest-exclude "$G16C_HOST_EXCLUDE"',
            "conformance\\.s10_long_branch",
            "git diff --check \"$RELEASE_BASE_COMMIT..HEAD\"",
            "cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang",
            '-DTC_TEST_JOBS="$TC_TEST_JOBS"',
            "      - name: Run release audit\n"
            "        env:\n"
            "          GH_TOKEN: ${{ github.token }}",
            "Release $RELEASE_TAG is already published",
            'gh release view "$RELEASE_TAG"',
            "--json isDraft --jq '.isDraft'",
            'elif [[ "$release_state" == *"release not found"* ]]; then',
            'echo "$release_state" >&2',
            'train_id="$(python3 tests/tools/release_catalog.py --query-train "$RELEASE_TAG")"',
            "python3 tests/tools/release_catalog.py --check --verify-git --fetch",
            "python3 tests/tools/release_gate_evidence.py",
            '--train "$train_id"',
            '--release-tag "$RELEASE_TAG"',
            '--release-commit "$RELEASE_COMMIT"',
            "--fetch",
            "python3 tests/tools/release_evidence.py verify",
            "--attestation-workflow .github/workflows/release-evidence.yml",
            '--attestation-ref "refs/heads/$EVIDENCE_BRANCH"',
            "--require-release-tag",
            'if [[ "$release_state" == "true" && "$GITHUB_EVENT_NAME" != "workflow_dispatch" ]]; then',
            "cp -R .tmp/release-evidence/gdb-e2e-evidence build/gdb-e2e",
            "test -s build/gdb-e2e/result.json",
            "test -s build/gdb-e2e/transcript.log"):
        require(needle, f"release workflow lacks gate {needle!r}")
    for forbidden in (
            "Wait for tag CI and ASan", "timed out waiting for tag CI and ASan",
            "gh run list --workflow ci.yml", "gh run list --workflow asan.yml",
            '--ref "refs/tags/$RELEASE_TAG"', "continue-on-error: true",
            "pull_request_target:"):
        if forbidden in workflow:
            failures.append(f"{CASE_ID}: release workflow must not contain {forbidden!r}")
    if "gh release list --limit 100" in workflow:
        failures.append(f"{CASE_ID}: release lookup must bind the tag directly")
    if 'gate_tag="gate-v${release_version%%[-+]*}"' in workflow:
        failures.append(f"{CASE_ID}: release must not use the obsolete single-gate check")
    if workflow.count("python3 tests/tools/release_gate_evidence.py") != 1:
        failures.append(f"{CASE_ID}: release gate evidence must use the catalog train exactly once")
    if workflow.count("python3 tests/tools/release_evidence.py verify") != 2:
        failures.append(f"{CASE_ID}: release must verify final evidence before and after tag creation")
    if workflow.count("--attestation-workflow .github/workflows/release-evidence.yml") != 2:
        failures.append(f"{CASE_ID}: both Release Evidence checks must bind the evidence workflow")
    if "--phase ctest" in workflow or "--phase gates" in workflow:
        failures.append(f"{CASE_ID}: release must reuse candidate bundles, not rerun full phases")
    if workflow.count("tests/tools/acceptance_bundle.py verify") != 2:
        failures.append(f"{CASE_ID}: release must verify both candidate and ASan bundles")
    if workflow.count("--build-dir build") != 4:
        failures.append(f"{CASE_ID}: bundle verification must bind the audited build")
    for legacy in ("g16a-evidence-bundle", "g16b-evidence-bundle",
                   "g16c-evidence-bundle", ".tmp/g16a-evidence",
                   ".tmp/g16b-evidence", ".tmp/g16c-evidence"):
        if legacy in workflow:
            failures.append(f"{CASE_ID}: release must consume catalog gate evidence, not {legacy}")
    require(
        "group: release-${{ github.event.workflow_run.head_branch || github.ref_name }}\n"
        "  cancel-in-progress: false",
        "release workflow does not serialize the same candidate")
    require("release_commit: ${{ steps.release.outputs.commit }}",
            "gate does not export the validated commit")
    require("release_tag: ${{ steps.release.outputs.tag }}",
            "gate does not export the validated tag")
    require("RELEASE_COMMIT: ${{ github.event.workflow_run.head_sha || github.sha }}",
            "release commit is not bound to the triggering commit")
    require("MANUAL_RELEASE_TAG: ${{ github.ref_name }}",
            "manual release tag is not bound to the selected ref")
    require("id: evidence", "release evidence download step has no stable id")
    require("id: release", "release validation step has no stable id")
    require('if [[ "$GITHUB_EVENT_NAME" != "workflow_run" ]]; then',
            "automatic tag creation is not restricted to workflow_run")
    require("rm -r -- .tmp/release-evidence",
            "release evidence cleanup is not scoped to its bundle directory")
    require_pattern(
        r"gh run list --workflow release-evidence\.yml.*?"
        r"--commit \"\$RELEASE_COMMIT\" --event workflow_dispatch.*?"
        r"--status success",
        "manual release evidence query is not bound to commit, event and success",
        re.S)
    require('[[ "$GITHUB_EVENT_NAME" == "workflow_dispatch" && '
            '"$GITHUB_REF_TYPE" != "tag" ]]',
            "manual release is not restricted to tag refs")
    require("release evidence contains an invalid release tag",
            "release tag syntax is not validated")
    require("release commit must be a full lowercase SHA",
            "release commit shape is not validated")
    require('tag_commit="$(git rev-list -n 1 "${RELEASE_TAG}^{commit}")"',
            "release tag is not resolved to its commit")
    require('[[ "$tag_commit" != "$RELEASE_COMMIT" ]]',
            "release tag/commit mismatch is not rejected")
    require("refusing to replace an existing evidence directory",
            "evidence publication can merge into an existing directory")
    require("printf 'commit=%s\\ntag=%s\\n'",
            "gate does not write validated outputs")
    require("steps.release.outputs.base_commit",
            "release gate does not export the validated branch-diff base")
    require('git diff --check "$RELEASE_BASE_COMMIT..HEAD"',
            "release gate does not check the committed branch diff")
    require("a previous stable release tag is required",
            "release branch-diff base is not bound to a previous stable tag")
    evidence_download = workflow.find("- name: Download final release evidence")
    evidence_verify = workflow.find("python3 tests/tools/release_evidence.py verify")
    build_step = workflow.find("- name: Configure and build audited commit")
    tag_create = workflow.find('git tag -a "$RELEASE_TAG"')
    gate_check = workflow.find('train_id="$(python3 tests/tools/release_catalog.py --query-train "$RELEASE_TAG")"')
    bundle_step = workflow.find("- name: Verify candidate acceptance bundles")
    output_write = workflow.find("printf 'commit=%s\\ntag=%s\\n'")
    if not 0 <= build_step < evidence_download < evidence_verify < tag_create < \
            gate_check < output_write < bundle_step:
        failures.append(f"{CASE_ID}: release evidence, tag, gate and bundle checks are out of order")
    require_pattern(
        r"s10_release_audit\.py\s+--check\s+\\\s*\n\s*"
        r"--require-g11-evidence=build/gdb-e2e",
        "release audit has an evidence bypass")
    require('--g11-repo="$GITHUB_REPOSITORY"',
            "release audit does not bind the evidence repository")
    if workflow.count("s10_release_audit.py --check") != 1 or \
            workflow.count("--require-g11-evidence=build/gdb-e2e") != 1:
        failures.append(f"{CASE_ID}: release audit must run exactly once with evidence")
    uses = re.findall(r"(?m)^\s*uses:\s*(\S+)", workflow)
    if not uses:
        failures.append(f"{CASE_ID}: release workflow has no pinned actions")
    for action in uses:
        reference = action.rsplit("@", 1)[-1]
        if re.fullmatch(r"[0-9a-f]{40}", reference) is None:
            failures.append(f"{CASE_ID}: release action is not SHA-pinned: {action}")
    require_pattern(r"(?m)^permissions:\n  contents: read",
                    "release workflow does not default to read-only permissions")
    require_pattern(r"  build:\n    needs: gate\n",
                    "release build does not depend on the gate")
    require("ref: ${{ needs.gate.outputs.release_commit }}",
            "release build does not check out the validated commit")
    require_pattern(r"  publish:\n    if: \$\{\{ needs\.gate\.outputs\.release_tag != '' \}\}\n"
                    r"    needs: \[gate, build\]",
                    "release publish is not gated by validated outputs")
    require("tag_name: ${{ needs.gate.outputs.release_tag }}",
            "release publish does not use the validated tag")
    require_pattern(r"  publish:\n(?:.*\n)*?    permissions:\n      contents: write",
                    "release publish lacks contents write permission", re.S)
    install = workflow.find("sudo apt-get install")
    verify = workflow.find("- name: Download final release evidence")
    if install < 0 or verify < 0 or install > verify:
        failures.append(f"{CASE_ID}: gate dependencies are not installed before evidence collection")

def check_gdb_workflow(failures: list[str]) -> None:
    workflow = read(".github/workflows/gdb-evidence.yml")
    for needle in (
            "workflow_dispatch:",
            "container_digest:",
            "tests/tools/g11_evidence.py",
            "--collect build/gdb-e2e",
            "subject-path: build/gdb-e2e/result.json",
            "subject-path: build/gdb-e2e/transcript.log",
            "name: gdb-e2e-evidence",
            "id-token: write",
            "attestations: write"):
        if needle not in workflow:
            failures.append(f"{CASE_ID}: GDB evidence workflow lacks {needle!r}")
    for forbidden in ("push:", "pull_request:", "continue-on-error: true"):
        if forbidden in workflow:
            failures.append(
                f"{CASE_ID}: GDB evidence workflow must not contain {forbidden!r}")


def check_release_evidence_workflow(failures: list[str]) -> None:
    path = ROOT / ".github" / "workflows" / "release-evidence.yml"
    if not path.is_file():
        failures.append(f"{CASE_ID}: release evidence workflow is missing")
        return
    text = read(".github/workflows/release-evidence.yml")
    for needle in (
            "workflow_dispatch:", "candidate_commit:", "train:", "ref:",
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
            "release_evidence.py collect", "release_evidence.py verify",
             "--build-dir build",
             "TC_FRONTEND_MEMORY_STATS=ON",
            "g11_evidence.py --check",
            "actions: write",
            "--fetch --no-attestation",
            "subject-path: .tmp/release-evidence/release-evidence.json",
            "name: release-evidence-bundle"):
        if needle not in text:
            failures.append(f"{CASE_ID}: release evidence workflow lacks {needle!r}")
    if "pull_request:" in text or "push:" in text:
        failures.append(f"{CASE_ID}: release evidence workflow must be manual-only")
    if "TC_ENABLE_AOT_TESTS=OFF" in text:
        failures.append(f"{CASE_ID}: release evidence build must retain full CTest registration")
    for inferred in ("--host-os", "--host-arch", "--host-runner"):
        if inferred in text:
            failures.append(f"{CASE_ID}: release evidence must not infer {inferred}")
    if text.count("select(.headBranch") != 5:
        failures.append(f"{CASE_ID}: release evidence must bind CI, ASan and G11 runs to the candidate branch")


def check_release_gate_surface(failures: list[str]) -> None:
    script = ROOT / "tests/tools/release_gate_evidence.py"
    if not script.is_file():
        failures.append(f"{CASE_ID}: release gate evidence script is missing")
        return
    for relative in ("docs/gates/schemas/gate-na.schema.json",
                     "docs/gates/schemas/gate-conditional.schema.json"):
        if not (ROOT / relative).is_file():
            failures.append(f"{CASE_ID}: conditional evidence schema is missing: {relative}")
    for relative, version, item in (
            ("docs/gates/TC-0.0.52-M4-NA.json", "0.0.52", "M4"),
            ("docs/gates/TC-0.0.53-streaming_lexer-NA.json", "0.0.53",
             "streaming_lexer")):
        try:
            payload = json.loads((ROOT / relative).read_text(encoding="utf-8"))
            release_gate_evidence.validate_na_record(payload, version, item, ROOT)
        except (OSError, ValueError, release_gate_evidence.GateEvidenceError) as exc:
            failures.append(f"{CASE_ID}: invalid conditional N/A record {relative}: {exc}")
    phase_spec = ROOT / "docs/plans/TC-PhaseSpec-0.0.52.json"
    try:
        payload = json.loads(phase_spec.read_text(encoding="utf-8"))
        gates, conditional = release_gate_evidence.validate_phase_spec(payload, "0.0.52")
    except (OSError, ValueError, release_gate_evidence.GateEvidenceError) as exc:
        failures.append(f"{CASE_ID}: invalid release PhaseSpec: {exc}")
        return
    if [gate["id"] for gate in gates] != ["G16a", "G16b"]:
        failures.append(f"{CASE_ID}: release PhaseSpec gate set drifted")
    if [item["id"] for item in conditional] != ["M4"]:
        failures.append(f"{CASE_ID}: release PhaseSpec conditional set drifted")


def check_release_surface(failures: list[str]) -> None:
    cmake_text = cmake("src/CMakeLists.txt")
    if "add_library(tc_core STATIC" not in cmake_text:
        failures.append(f"{CASE_ID}: tc_core is not a static private library")
    if "C_VISIBILITY_PRESET hidden" not in cmake_text:
        failures.append(f"{CASE_ID}: tc_core symbols are not hidden")
    if re.search(
            r"target_include_directories\s*\(\s*tc_core\s+[^)]*\b(?:PUBLIC|INTERFACE)\b",
            cmake_text, re.S):
        failures.append(f"{CASE_ID}: tc_core exposes internal include requirements")
    for relative in ("CMakeLists.txt", "src/CMakeLists.txt",
                     "src/driver/CMakeLists.txt", "tests/CMakeLists.txt"):
        text = cmake(relative)
        if re.search(r"(?m)^\s*install\s*\(", text):
            failures.append(f"{CASE_ID}: {relative} contains an install rule")
    host = cmake_text + cmake("CMakeLists.txt")
    if re.search(r"add_library\([^)]*SHARED", host):
        failures.append(f"{CASE_ID}: a shared host library is built")
    driver = cmake("src/driver/CMakeLists.txt")
    if driver.count("add_executable(") != 3:
        failures.append(
            f"{CASE_ID}: src/driver builds {driver.count('add_executable(')} "
            "executables, expected 3")
    resources = {
        "TC_AARCH64_RUNTIME_LIB": "resources/runtimes/libtc_aarch64_runtime.a",
        "TC_AARCH64_BAREMETAL_RUNTIME_LIB":
            "resources/runtimes/libtc_aarch64_baremetal_runtime.a",
        "TC_ARM32_RUNTIME_LIB": "resources/runtimes/libtc_arm32_runtime.a",
        "TC_RISCV32_RUNTIME_LIB": "resources/runtimes/libtc_riscv32_runtime.a",
        "TC_AARCH64_LINKER_SCRIPT": "resources/linker-scripts/aarch64.ld",
        "TC_ARM32_LINKER_SCRIPT": "resources/linker-scripts/arm32.ld",
        "TC_RISCV32_LINKER_SCRIPT": "resources/linker-scripts/riscv32.ld",
    }
    for macro, relative in resources.items():
        if f'{macro}="{relative}"' not in cmake_text:
            failures.append(
                f"{CASE_ID}: {macro} is not the portable relative resource "
                f"path {relative}"
            )
    for macro, command in (("TC_TARGET_ASSEMBLER", "clang"),
                           ("TC_TARGET_LINKER", "ld.lld")):
        if f'{macro}="{command}"' not in cmake_text:
            failures.append(
                f"{CASE_ID}: {macro} is not the portable command {command}")
    if not re.search(
            r"\bset\s*\(\s*TC_AOT_RESOURCE_DIR\s+"
            r"\$\{CMAKE_CURRENT_BINARY_DIR\}/driver/resources\s*\)",
            cmake_text):
        failures.append(
            f"{CASE_ID}: AOT resources do not stage beside tc-aot")
    staged = {
        "TC_AARCH64_RUNTIME_RESOURCE": resources["TC_AARCH64_RUNTIME_LIB"],
        "TC_AARCH64_BAREMETAL_RUNTIME_RESOURCE":
            resources["TC_AARCH64_BAREMETAL_RUNTIME_LIB"],
        "TC_ARM32_RUNTIME_RESOURCE": resources["TC_ARM32_RUNTIME_LIB"],
        "TC_RISCV32_RUNTIME_RESOURCE": resources["TC_RISCV32_RUNTIME_LIB"],
        "TC_AARCH64_LINKER_RESOURCE": resources["TC_AARCH64_LINKER_SCRIPT"],
        "TC_ARM32_LINKER_RESOURCE": resources["TC_ARM32_LINKER_SCRIPT"],
        "TC_RISCV32_LINKER_RESOURCE": resources["TC_RISCV32_LINKER_SCRIPT"],
    }
    targets = re.findall(r"add_custom_target\s*\((.*?)\)", cmake_text, re.S)
    resource_target = next(
        (body for body in targets
         if re.match(r"\s*tc_aot_resources\b", body)), "")
    if not re.match(r"\s*tc_aot_resources\s+ALL\b", resource_target):
        failures.append(f"{CASE_ID}: tc_aot_resources is not an ALL target")
    for variable, relative in staged.items():
        staged_suffix = relative.split("/", 1)[1]
        if not re.search(
                rf"\bset\s*\(\s*{variable}\s+[^)]*"
                rf"{re.escape(staged_suffix)}\s*\)",
                cmake_text, re.S):
            failures.append(
                f"{CASE_ID}: {variable} does not stage {relative}")
        if not re.search(
                rf"copy_if_different[^)]*\$\{{{variable}\}}|"
                rf"\$\{{{variable}\}}[^)]*copy_if_different",
                resource_target, re.S):
            failures.append(
                f"{CASE_ID}: no copy command stages {variable}")
    dependencies = (resource_target.split("DEPENDS", 1)[1]
                    if "DEPENDS" in resource_target else "")
    for target in ("tc_aarch64_runtime", "tc_arm32_runtime",
                   "tc_riscv32_runtime"):
        if not re.search(rf"\b{target}\b", dependencies):
            failures.append(
                f"{CASE_ID}: tc_aot_resources does not depend on {target}")
    if not re.search(
            r"add_dependencies\s*\(\s*tc-aot\b[^)]*\btc_aot_resources\b",
            driver, re.S):
        failures.append(f"{CASE_ID}: tc-aot does not depend on staged resources")
    tests = cmake("tests/CMakeLists.txt")
    if not re.search(r"add_test\s*\(\s*NAME\s+release\.layout\b", tests, re.S):
        failures.append(f"{CASE_ID}: relocated release-layout test is not registered")
    if "--jsonl ${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-mutations.jsonl" not in tests:
        failures.append(
            f"{CASE_ID}: frontend-memory mutation records must remain beneath .tmp/")
    for needle in (
            "--output-dir ${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-time",
            "--output-dir ${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-reproducible",
            "--output-dir ${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-stress",
            "--output ${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-di.json",
            "--output ${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-preflight.json",
            "FIXTURES_SETUP frontend-memory-fixtures",
            "FIXTURES_REQUIRED frontend-memory-fixtures",
            "FIXTURES_SETUP inline-asm-m0a",
            "FIXTURES_REQUIRED inline-asm-m0a"):
        if needle not in tests:
            failures.append(f"{CASE_ID}: tests/CMakeLists.txt lacks {needle!r}")
    if not re.search(
            r"set\(TC_FRONTEND_MEMORY_BASELINE_DIR\s+"
            r"\$\{PROJECT_SOURCE_DIR\}/\.tmp/frontend-memory-gate\)",
            tests) or "--output-dir ${TC_FRONTEND_MEMORY_BASELINE_DIR}" not in tests:
        failures.append(
            f"{CASE_ID}: frontend-memory baseline output must remain beneath .tmp/")
    workflow = read(".github/workflows/release.yml")
    check_release_workflow(failures, workflow)
    check_release_gate_surface(failures)
    check_gdb_workflow(failures)
    check_release_evidence_workflow(failures)
    ci_workflow = read(".github/workflows/ci.yml")
    asan_workflow = read(".github/workflows/asan.yml")
    for name, text in (("CI", ci_workflow), ("ASan", asan_workflow)):
        if 'tags: ["v*"]' in text:
            failures.append(f"{CASE_ID}: {name} must not rerun the full matrix for release tags")
    for needle in ("release_evidence:", "vars.TC_RELEASE_MACOS_RUNNER",
                   "(github.event_name == 'workflow_dispatch' && inputs.release_evidence)"):
        if needle not in ci_workflow:
            failures.append(f"{CASE_ID}: CI lacks Release Evidence dispatch binding {needle!r}")
    if "if: github.event_name == 'push' || github.event_name == 'workflow_dispatch'" not in asan_workflow:
        failures.append(f"{CASE_ID}: ASan bundle is not generated for manual release-evidence runs")
    if "needs: [test-core, test-gates, test-host, test-gdb-peer, test-closeout, g16-evidence, g16c-evidence]" not in ci_workflow:
        failures.append(
            f"{CASE_ID}: candidate bundle does not depend on the macOS host job")
    for needle in (
            "g16-evidence:",
            "tests/tools/frontend_memory_fixtures.py",
            "tests/tools/frontend_memory_stage_reports.py",
            "tests/tools/frontend_memory_evidence.py",
            "tests/tools/frontend_memory_reproducible.py",
             "path: .tmp/frontend-memory-mutations.jsonl\n",
             "path: .tmp/frontend-memory-mutations\n",
             "--mutation-jsonl .tmp/frontend-memory-mutations/frontend-memory-mutations.jsonl",
            "name: g16a-evidence-bundle",
            "subject-path: .tmp/g16a-evidence/g16-evidence.json",
            "name: g16b-evidence-bundle",
             "subject-path: .tmp/g16b-evidence/g16-evidence.json",
            "g16c-evidence:",
            "G16C_HOST_EXCLUDE",
            "name: g16c-host-ctest",
            "name: g16c-mutations",
            "name: g16c-reports",
            "name: g16c-asan",
            "name: g16c-evidence-bundle",
            "subject-path: .tmp/g16c-evidence/evidence.json",
            "tests/tools/frontend_performance_evidence.py",
            "--host-ctest-report-dir .tmp/acceptance/ci-g16c-host",
             "measurement-host-report",
             "tc-measurement-host-v1",
             "--measurement-host-report .tmp/measurement-host/host-report.json",
            "--rollback-tag \"$G16C_TAG\"",
             "name: g16-host-ctest",
             "--host-ctest-report-dir .tmp/acceptance/ci-host"):
        if needle not in ci_workflow:
            failures.append(f"{CASE_ID}: CI workflow lacks G16 evidence gate {needle!r}")
    if ci_workflow.count("--host-ctest-report-dir .tmp/acceptance/ci-host") != 3:
        failures.append(
            f"{CASE_ID}: CI must bind host time evidence in G16a, G16b and candidate bundles")
    if ci_workflow.count("--host-ctest-report-dir .tmp/acceptance/ci-g16c-host") != 2:
        failures.append(
            f"{CASE_ID}: CI must bind G16c host evidence in the G16c and candidate bundles")
    host_acceptance = ci_workflow.find("- name: Record macOS G16c host acceptance")
    host_report = ci_workflow.find("- name: Record measurement host identity")
    host_upload = ci_workflow.find("- name: Upload measurement host report")
    if not 0 <= host_acceptance < host_report < host_upload:
        failures.append(f"{CASE_ID}: measurement host report must follow host acceptance")
    host_section = ci_workflow[ci_workflow.find("  test-host:"):]
    host_section = host_section.split("\n  candidate-bundle:", 1)[0]
    for needle in (
            'HOST_RUNNER_LABEL: ${{ github.event_name == '
            "'workflow_dispatch' && inputs.release_evidence && "
            "vars.TC_RELEASE_MACOS_RUNNER || 'macos-15' }}",
            'state.get("identity", {}).get("head")',
            '"test_ids": sorted(test_ids)'):
        if needle not in host_section:
            failures.append(f"{CASE_ID}: measurement host identity lacks {needle!r}")
    if '"test_ids": [' in host_section:
        failures.append(f"{CASE_ID}: measurement host test_ids must be derived from acceptance")
    for name in ("tc", "tc-vm", "tc-aot"):
        if f"add_executable({name} " not in driver:
            failures.append(f"{CASE_ID}: missing CLI entry point {name}")
    sources = list((ROOT / "src").rglob("*.c"))
    mains = []
    for path in sources:
        text = path.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"\bint\s+main\s*\(", text):
            mains.append(str(path.relative_to(ROOT)))
    if sorted(mains) != ["src/driver/tc-aot.c", "src/driver/tc-vm.c",
                         "src/driver/tc.c"]:
        failures.append(f"{CASE_ID}: unexpected main() definitions: {mains}")
    if (ROOT / "src/include").exists() or (ROOT / "include").exists():
        failures.append(f"{CASE_ID}: a public include directory exists")
    for header in (ROOT / "src").rglob("*.h"):
        text = header.read_text(encoding="utf-8", errors="ignore")
        if 'visibility("default")' in text or "TC_PUBLIC_API" in text:
            failures.append(
                f"{CASE_ID}: {header.relative_to(ROOT)} exports a public API")
    if "TC_ERR_OUT_OF_MEMORY" in read("src/frontend/input.h"):
        failures.append(f"{CASE_ID}: TC_ERR_OUT_OF_MEMORY used as a limit")
    limits = read("src/frontend/input.h")
    for needle in ("4u * 1024u * 1024u", "16384u", "256u"):
        if needle not in limits:
            failures.append(f"{CASE_ID}: documented limit {needle} is missing")
    if "tc_source_limit_violation" not in read("src/frontend/input.c"):
        failures.append(f"{CASE_ID}: source limit check is missing")
    driver_text = read("src/driver/tc-vm.c") + read("src/driver/tc-aot.c")
    if "tc_error_internal" not in driver_text:
        failures.append(f"{CASE_ID}: limits do not use tc_error_internal")


def check_debug_reproducibility(failures: list[str]) -> None:
    driver = read("src/driver/aot_driver.c")
    for flag in ("-gdwarf-4", "-fdebug-compilation-dir=."):
        if flag not in driver:
            failures.append(f"{CASE_ID}: debug toolchain lacks {flag}")
    tests = cmake("tests/CMakeLists.txt")
    if "determinism/t6_reproducibility.py" not in tests:
        failures.append(f"{CASE_ID}: T6 reproducibility gate is not registered")


def check_artifacts(failures: list[str]) -> None:
    sys.path.insert(0, str(ROOT / "tests"))
    from diff import arm32_engine as engine  # noqa: E402

    directory = engine.temporary_directory("tc-s10-audit-")
    try:
        (directory / "root.tc").write_text(
            "#program\nvar x: int64 = mul int64, 3037000499, 3037000499\n"
            "_ = writeln int64, x\n", encoding="utf-8")
        elf = directory / "out.elf"
        aot = Path(tool("tc-aot", "TC_AOT")).resolve()
        runtime = aot.parents[1] / "riscv32-runtime" / "libtc_riscv32_runtime.a"
        proc = subprocess.run(
            [str(aot), "--profile=riscv32-baremetal",
             "--emit=elf", f"--output={elf}", f"--include={directory}",
             f"--runtime={runtime}",
             f"--linker-script={ROOT / 'src/backend/riscv32/link.ld'}",
             f"--ld={tool('ld.lld', 'TC_AOT_LINKER')}",
             str(directory / "root.tc")],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
        if proc.returncode != 0:
            failures.append(
                f"{CASE_ID}: RISC-V release image build failed: "
                f"{proc.stderr.decode('utf-8', 'replace').strip()}")
            return
        data = elf.read_bytes()
        if data[:4] != b"\x7fELF" or data[4] != 1:
            failures.append(f"{CASE_ID}: release image is not ELF32")
        nm = llvm_tool("llvm-nm") or "nm"
        output = run_nm([nm, "-u", str(elf)], failures,
                        "undefined-symbol audit")
        if output is None:
            return
        undefined = [line.split()[-1] for line in
                     output.decode("utf-8", "replace").splitlines()
                     if line.split()[:1] == ["U"]]
        if undefined:
            failures.append(
                f"{CASE_ID}: freestanding image has undefined symbols: "
                f"{undefined[:8]}")
        forbidden = {"printf", "malloc", "free", "strlen", "memcmp",
                     "abort", "exit", "__libc_start_main"}
        output = run_nm([nm, str(elf)], failures, "defined-symbol audit")
        if output is None:
            return
        defined = {line.split()[-1] for line in
                   output.decode("utf-8", "replace").splitlines()
                   if len(line.split()) >= 3}
        leaked = forbidden & defined
        if leaked:
            failures.append(
                f"{CASE_ID}: libc symbols in freestanding image: "
                f"{sorted(leaked)}")
    finally:
        shutil.rmtree(directory, ignore_errors=True)
    versions = {
        "tc": ("TC_PROJECT", "tc 0.0.54 (language 0.0.54; project tool)\n"),
        "tc-vm": ("TC_VM", "tc-vm 0.0.54 (language 0.0.54; reference VM)\n"),
        "tc-aot": ("TC_AOT", "tc-aot 0.0.54 (language 0.0.54; native AOT)\n"),
    }
    for name, (env, expected) in versions.items():
        proc = subprocess.run([tool(name, env), "--version"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=30)
        if proc.returncode != 0 or proc.stderr or \
                proc.stdout.decode("utf-8", "replace") != expected:
            failures.append(f"{CASE_ID}: {name} has an incorrect dual-version line")


def check_review_evidence_schema(failures: list[str]) -> None:
    try:
        result = subprocess.run(
            [sys.executable, str(ROOT / "tests/tools/review_evidence_check.py"),
             "--check", str(ROOT / "tests/fixtures/adversarial_review/schema-example.json")],
            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
            check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        failures.append(f"{CASE_ID}: review evidence schema validator unavailable: {exc}")
        return
    if result.returncode != 0:
        failures.append(f"{CASE_ID}: review evidence schema validation failed: "
                        f"{result.stderr.decode(errors='replace').strip()}")


def check_docs(failures: list[str]) -> None:
    check_review_evidence_schema(failures)
    required = {
        "README.md": ["riscv32-baremetal", "RISC-V", "t2.debug", "t2.gdb",
                      "--dump-linemap", "--gdb-stdout-journal", "vm.gdb.protocol"],
        "README.en.md": ["riscv32", "RISC-V", "t2.debug", "t2.gdb",
                         "--dump-linemap", "--gdb-stdout-journal", "vm.gdb.protocol"],
        "AGENTS.md": ["riscv32", "S10", "t2.debug", "t2.gdb",
                      "--gdb-stdout-journal", "vm.gdb.protocol"],
        "src/README.md": ["riscv32", "--dump-linemap", "DWARF v4",
                          "--gdb-stdout-journal", "gdb_rsp"],
        "tests/README.md": ["S10", "riscv32", "t2.debug", "t2.gdb",
                            "gdb_journal.unit", "vm.gdb.protocol",
                            "vm.gdb.semantics", "vm.gdb.e2e"],
        "docs/README.md": ["RISC-V", "riscv32", "t2.debug", "t2.gdb",
                           "vm.gdb.protocol"],
        "docs/gates/README.md": ["G10", "PASS", "t2.debug", "t2.gdb",
                                 "vm.gdb.protocol"],
        "src/CONTRACTS.md": ["riscv32", "TC_DEBUG_CODE_BASE",
                             "--dump-linemap"],
    }
    for relative, needles in required.items():
        text = read(relative)
        for needle in needles:
            if needle not in text:
                failures.append(f"{CASE_ID}: {relative} lacks {needle!r}")
    if "TC开发调试工具链-0.0.47.md" not in read("docs/README.md"):
        failures.append(f"{CASE_ID}: docs/README.md lacks the toolchain design link")
    stale = {
        "README.md": ["未实现**：RISC-V", "RISC-V 等后续目标",
                      "P4b、P5 与 T3–T6 尚未开始",
                      "`--dump-linemap` 尚未开始"],
        "README.en.md": ["Not implemented: later targets such as RISC-V",
                         "P4b, P5 and T3–T6 have not started",
                         "`--dump-linemap` have not started"],
        "AGENTS.md": ["未实现：RISC-V", "P4b、P5 与 T3–T6 尚未开始"],
        "src/README.md": ["riscv32 not implemented", "remains a future target",
                          "Public `tc-aot --debug`/`--dump-linemap`"],
        "tests/README.md": ["0.0.47 CTest 注册总数 83"],
        "docs/README.md": ["T3–T6 尚未开始"],
        "CONTRIBUTING.md": ["P4b、P5 与 T3–T6 尚未开始"],
        "CONTRIBUTING.en.md": ["P4b, P5 and T3–T6 have not started"],
    }
    for relative, needles in stale.items():
        text = read(relative)
        for needle in needles:
            if needle in text:
                failures.append(
                    f"{CASE_ID}: {relative} still says {needle!r}")
    process = read("docs/process/TC发布流程.md")
    if "TC语言及编译器标准-0.0.54.md" not in process:
        failures.append(f"{CASE_ID}: release process does not cite the 0.0.54 standard")
    if "TC语言及编译器标准-0.0.46.md" in process:
        failures.append(f"{CASE_ID}: release process still cites the 0.0.46 standard")
    for needle in ("release-evidence.yml", "release_catalog.py", "release_evidence.py",
                   "Release Evidence", "列车全部 passed gate", "not_applicable", "R2"):
        if needle not in process:
            failures.append(f"{CASE_ID}: release process does not require {needle}")
    release_steps = re.findall(
        r"(?m)^## (\d+)\. (快进 master|生成签名 G11 证据|生成 Release Evidence|创建并推送发布 tag)$",
        process)
    if release_steps != [
            ("6", "快进 master"),
            ("7", "生成签名 G11 证据"),
            ("8", "生成 Release Evidence"),
            ("9", "创建并推送发布 tag")]:
        failures.append(
            f"{CASE_ID}: release process must fast-forward master before signed evidence, Release Evidence and tag")
    frontend_docs = read("tests/README.md")
    for needle in ("冻结子用例", "扩展对抗样本"):
        if needle not in frontend_docs:
            failures.append(f"{CASE_ID}: tests/README.md lacks {needle!r}")
    adversarial_docs = read("tests/adversarial/README.md")
    for needle in ("frozen raw-asm", "expanded samples",
                   "structure/mutation/shell checks"):
        if needle not in adversarial_docs:
            failures.append(f"{CASE_ID}: adversarial/README.md lacks {needle!r}")
    gate = ROOT / "docs/gates/TC-G0-G10门禁报告-0.0.46.md"
    if not gate.is_file():
        failures.append(f"{CASE_ID}: missing 0.0.46 gate record")
    elif "G0" not in read("docs/gates/TC-G0-G10门禁报告-0.0.46.md") or \
            "G10" not in read("docs/gates/TC-G0-G10门禁报告-0.0.46.md"):
        failures.append(f"{CASE_ID}: incomplete 0.0.46 gate record")
    g15 = ROOT / "docs/gates/TC-G15门禁报告-0.0.51.md"
    if not g15.is_file():
        failures.append(f"{CASE_ID}: missing G15 gate record")
    g16 = ROOT / "docs/gates/TC-G16门禁报告-0.0.52.md"
    if not g16.is_file():
        failures.append(f"{CASE_ID}: missing 0.0.52 gate record")
    elif "G16a" not in read("docs/gates/TC-G16门禁报告-0.0.52.md") or \
            "G16b" not in read("docs/gates/TC-G16门禁报告-0.0.52.md"):
        failures.append(f"{CASE_ID}: incomplete 0.0.52 gate record")
    for relative in ("docs/plans/TC开发计划-0.0.51.md",
                     "docs/designs/TC发布编排详细设计-0.0.51.md"):
        if "重建版草案" in read(relative):
            failures.append(f"{CASE_ID}: {relative} is still a draft")
    if 'SIGNER_REF = "refs/heads/tc-0.0.52"' not in read("tests/tools/g11_evidence.py"):
        failures.append(f"{CASE_ID}: G11 signer ref is not the 0.0.52 release branch")
    if "| 工具链版本 | `0.0.54` |" not in read("README.md"):
        failures.append(f"{CASE_ID}: README.md has a stale toolchain version")
    if "| Toolchain version | `0.0.54` |" not in read("README.en.md"):
        failures.append(f"{CASE_ID}: README.en.md has a stale toolchain version")
    for relative, needle in (
            ("AGENTS.md", "版本：0.0.54 工具链"),
            ("src/CONTRACTS.md", "Toolchain version: 0.0.54")):
        if needle not in read(relative):
            failures.append(f"{CASE_ID}: {relative} has a stale toolchain version")
    version_h = read("src/base/version.h")
    if '#define TC_LANGUAGE_VERSION "0.0.54"' not in version_h:
        failures.append(f"{CASE_ID}: language version is not 0.0.54")
    if '#define TC_TOOLCHAIN_VERSION "0.0.54"' not in version_h:
        failures.append(f"{CASE_ID}: toolchain version is not 0.0.54")
    if "#define TC_CONTRACT_VERSION 3" not in version_h:
        failures.append(f"{CASE_ID}: contract version is not 3")
    if not re.search(r"(?m)^\s*project\s*\([^)]*\bVERSION\s+0\.0\.54(?:\s|\))",
                     read("CMakeLists.txt")):
        failures.append(f"{CASE_ID}: CMake project version is not 0.0.54")
    for changelog in ("CHANGELOG.md", "CHANGELOG.en.md"):
        text = read(changelog)
        if "0.0.54" not in text:
            failures.append(f"{CASE_ID}: {changelog} lacks the language version")
        if "## [Unreleased]" not in text:
            failures.append(f"{CASE_ID}: {changelog} lacks the current Unreleased entry")
        for version in ("0.0.50", "0.0.51"):
            if len(re.findall(rf"(?m)^## \[{re.escape(version)}\](?:\s|$)", text)) != 1:
                failures.append(
                    f"{CASE_ID}: {changelog} lacks one exact {version} heading")
        headings = re.findall(r"(?m)^#{1,3} .*?(\d+\.\d+\.\d+)", text)
        duplicates = {item for item in headings if headings.count(item) > 1}
        if duplicates:
            failures.append(
                f"{CASE_ID}: {changelog} repeats versions {sorted(duplicates)}")
    for relative in ("README.md", "README.en.md", "docs/README.md",
                     "docs/gates/README.md", "AGENTS.md", "src/README.md"):
        text = read(relative)
        for target in re.findall(r"\]\(([^)#]+)\)", text):
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            if not (ROOT / relative).parent.joinpath(target).exists():
                failures.append(
                    f"{CASE_ID}: {relative} has a broken link {target!r}")


def check_g11_evidence(failures: list[str], artifact_dir: Path,
                       repo: str) -> None:
    sys.path.insert(0, str(HERE))
    from g11_evidence import signer_workflow, verify_evidence  # noqa: E402

    try:
        proc = subprocess.run(["git", "rev-parse", "HEAD"],
                              cwd=ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=30)
    except (OSError, subprocess.SubprocessError) as error:
        failures.append(f"{CASE_ID}: cannot determine audited commit: {error}")
        return
    commit = proc.stdout.decode("ascii", "replace").strip()
    if proc.returncode != 0 or re.fullmatch(r"[0-9a-f]{40}", commit) is None:
        failures.append(f"{CASE_ID}: cannot determine audited commit")
        return
    try:
        workflow = signer_workflow(repo)
    except ValueError as error:
        failures.append(f"{CASE_ID}: {error}")
        return
    failures.extend(verify_evidence(artifact_dir, repo, workflow, commit))


def selftest() -> int:
    original_read = read

    def comment_first(text: str, pattern: str) -> str:
        match = re.search(pattern, text, re.S)
        if match is None:
            return text
        commented = "\n".join(f"# {line}" for line in match.group(0).splitlines())
        return text[:match.start()] + commented + text[match.end():]

    def run_with_read(target: str, replacement, checker) -> list[str]:
        failures: list[str] = []

        def mutated(relative: str) -> str:
            text = original_read(relative)
            return replacement(text) if relative == target else text

        globals()["read"] = mutated
        try:
            checker(failures)
        finally:
            globals()["read"] = original_read
        return failures

    for checker in (check_codes, check_release_surface,
                    check_debug_reproducibility, check_docs):
        failures: list[str] = []
        checker(failures)
        if failures:
            for failure in failures:
                print(failure)
            return 1

    mutations = (
        ("src/diagnostic/codes.inc",
         lambda text: re.sub(r"\bTC_CE_[A-Z0-9_]+\b", "TC_CE_MUTATED",
                             text, count=1), check_codes),
        ("src/driver/aot_driver.c",
         lambda text: text.replace("-fdebug-compilation-dir=.",
                                   "-fdebug-compilation-dir=/tmp"),
         check_debug_reproducibility),
        ("src/CMakeLists.txt",
         lambda text: text.replace("target_include_directories(tc_core PRIVATE",
                                   "target_include_directories(tc_core PUBLIC"),
         check_release_surface),
        ("src/CMakeLists.txt",
         lambda text: text.replace(
             'TC_AARCH64_RUNTIME_LIB="resources/runtimes/libtc_aarch64_runtime.a"',
             'TC_AARCH64_RUNTIME_LIB="/build/src/aarch64-runtime/libtc_aarch64_runtime.a"'),
         check_release_surface),
        ("src/CMakeLists.txt",
         lambda text: text.replace('TC_TARGET_LINKER="ld.lld"',
                                   'TC_TARGET_LINKER="/build/bin/ld.lld"'),
         check_release_surface),
        ("src/CMakeLists.txt",
         lambda text: text.replace(
             "            ${TC_AARCH64_RUNTIME_LIB} "
             "${TC_AARCH64_RUNTIME_RESOURCE}\n", ""),
         check_release_surface),
        ("src/CMakeLists.txt",
         lambda text: text.replace(
             "${CMAKE_CURRENT_BINARY_DIR}/driver/resources",
             "/tmp/release-resources"),
         check_release_surface),
        ("src/driver/CMakeLists.txt",
         lambda text: comment_first(
             text, r"add_dependencies\s*\(\s*tc-aot\b.*?\)"),
         check_release_surface),
        ("src/driver/CMakeLists.txt",
         lambda text: text.replace(
             "tc_riscv32_runtime tc_aot_resources)", "tc_riscv32_runtime)"),
         check_release_surface),
        ("tests/CMakeLists.txt",
         lambda text: comment_first(
             text, r"add_test\s*\(\s*NAME\s+release\.layout\b.*?\)"),
         check_release_surface),
        ("tests/CMakeLists.txt",
         lambda text: re.sub(
             r"add_test\s*\(\s*NAME\s+release\.layout\b.*?\)", "",
             text, count=1, flags=re.S),
         check_release_surface),
        ("tests/CMakeLists.txt",
         lambda text: text.replace(
             "${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-reproducible",
             "${CMAKE_BINARY_DIR}/frontend-memory-reproducible", 1),
         check_release_surface),
        ("tests/CMakeLists.txt",
         lambda text: text.replace(
             "${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-gate",
             "${CMAKE_BINARY_DIR}/frontend-memory-gate", 1),
         check_release_surface),
        ("tests/CMakeLists.txt",
         lambda text: text.replace(
             "FIXTURES_REQUIRED frontend-memory-fixtures", ""),
         check_release_surface),
        ("tests/CMakeLists.txt",
         lambda text: text.replace("FIXTURES_REQUIRED inline-asm-m0a", "", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace("  build:\n    needs: gate\n",
                                   "  build:\n", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "github.event.workflow_run.head_repository.full_name == github.repository &&\n",
             "", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "      - name: Run release audit\n"
             "        env:\n"
             "          GH_TOKEN: ${{ github.token }}\n",
             "      - name: Run release audit\n"
             "        env:\n", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "    if: ${{ needs.gate.outputs.release_tag != '' }}\n",
             "    if: true\n", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             'if [[ "$GITHUB_EVENT_NAME" == "workflow_dispatch" && '
             '"$GITHUB_REF_TYPE" != "tag" ]]; then',
             "if false; then", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "test -s build/gdb-e2e/transcript.log", "true", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "ref: ${{ needs.gate.outputs.release_commit }}",
             "ref: ${{ github.sha }}", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "tag_name: ${{ needs.gate.outputs.release_tag }}",
             "tag_name: ${{ github.event.workflow_run.head_branch }}", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "concurrency:\n"
             "  group: release-${{ github.event.workflow_run.head_branch || github.ref_name }}\n"
             "  cancel-in-progress: false\n\n", "", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "      release_commit: ${{ steps.release.outputs.commit }}\n"
             "      release_tag: ${{ steps.release.outputs.tag }}\n", "", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "refusing to replace an existing evidence directory",
             "replacing existing evidence", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "cp -R build/src/driver/resources dist/package/resources", ""),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "COPYFILE_DISABLE=1 tar -czf dist/tc-${{ matrix.platform }}.tar.gz -C dist/package .",
             ""),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "path: dist/tc-${{ matrix.platform }}.tar.gz", "path: dist/"),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             'git diff --check "$RELEASE_BASE_COMMIT..HEAD"', "", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "a previous stable release tag is required", "optional release base", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace("--workflow release-evidence.yml",
                                   "--workflow ci.yml", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace("tests/tools/acceptance_bundle.py verify",
                                   "true", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace("release_gate_evidence.py", "true", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace("--build-dir build", "--build-dir forged", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace("release-evidence-bundle",
                                   "forged-bundle", 1),
         check_release_surface),
        (".github/workflows/ci.yml",
         lambda text: text.replace("g16-evidence:", "g16-evidence-disabled:", 1),
         check_release_surface),
        (".github/workflows/ci.yml",
         lambda text: text.replace("g16c-evidence:", "g16c-evidence-disabled:", 1),
         check_release_surface),
        (".github/workflows/ci.yml",
         lambda text: text.replace("name: g16c-host-ctest",
                                   "name: missing-g16c-host"),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace("            --build-dir build \\\n", "", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace("candidate-acceptance-bundle",
                                   "forged-candidate-bundle", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace("--require-closeout", "", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "            --ctest-exclude '^frontend\\.memory_reproducible$' \\\n", "", 1),
         check_release_surface),
         (".github/workflows/release.yml",
          lambda text: text.replace(
              '            --ctest-exclude "$G16C_HOST_EXCLUDE" \\\n', "", 1),
          check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace("conformance\\.s10_long_branch",
                                   "conformance\\.s10_longterm", 1),
         check_release_surface),
        (".github/workflows/gdb-evidence.yml",
         lambda text: text.replace("workflow_dispatch:", "push:", 1),
         check_release_surface),
        (".github/workflows/gdb-evidence.yml",
         lambda text: text.replace(
             "subject-path: build/gdb-e2e/transcript.log", "", 1),
         check_release_surface),
        (".github/workflows/gdb-evidence.yml",
         lambda text: text.replace("name: gdb-e2e-evidence",
                                   "name: forged-evidence", 1),
         check_release_surface),
        (".github/workflows/release-evidence.yml",
         lambda text: text.replace(
             "release_catalog.py --check --verify-git --fetch", "true", 1),
         check_release_surface),
        (".github/workflows/release-evidence.yml",
         lambda text: text.replace("gh workflow run ci.yml", "true", 1),
         check_release_surface),
        (".github/workflows/release-evidence.yml",
         lambda text: text.replace("      actions: write\n", "", 1),
         check_release_surface),
        (".github/workflows/release-evidence.yml",
         lambda text: text.replace("gh run watch", "true"),
         check_release_surface),
        (".github/workflows/release-evidence.yml",
         lambda text: text.replace(
             'test "$CANDIDATE_COMMIT" = "$GITHUB_SHA"', "true", 1),
         check_release_surface),
        (".github/workflows/release-evidence.yml",
         lambda text: text.replace("select(.headBranch", "select(.databaseId", 1),
         check_release_surface),
        (".github/workflows/release-evidence.yml",
         lambda text: text.replace("release_evidence.py collect",
                                   "release_evidence.py collect --host-os forged", 1),
         check_release_surface),
        (".github/workflows/release-evidence.yml",
         lambda text: text.replace(
             "ref: ${{ inputs.candidate_commit }}", "ref: ${{ github.sha }}", 1),
         check_release_surface),
        (".github/workflows/release-evidence.yml",
         lambda text: text.replace("release_evidence.py collect", "true", 1),
         check_release_surface),
        (".github/workflows/release-evidence.yml",
         lambda text: text.replace(
             "subject-path: .tmp/release-evidence/release-evidence.json", "", 1),
         check_release_surface),
        (".github/workflows/release-evidence.yml",
         lambda text: text.replace("name: release-evidence-bundle",
                                   "name: forged-release-evidence", 1),
         check_release_surface),
        ("CMakeLists.txt",
          lambda text: text.replace("VERSION 0.0.54", "VERSION 0.0.540"),
         check_docs),
        ("src/base/version.h",
          lambda text: text.replace('TC_TOOLCHAIN_VERSION "0.0.54"',
                                    'TC_TOOLCHAIN_VERSION "0.0.50"', 1),
         check_docs),
        ("tests/tools/g11_evidence.py",
         lambda text: text.replace('SIGNER_REF = "refs/heads/tc-0.0.52"',
                                   'SIGNER_REF = "refs/heads/tc-0.0.50"', 1),
         check_docs),
        ("README.md",
          lambda text: text.replace("| 工具链版本 | `0.0.54` |",
                                    "| 工具链版本 | `0.0.50` |", 1),
         check_docs),
        ("docs/plans/TC开发计划-0.0.51.md",
         lambda text: text.replace("文档状态：已冻结", "文档状态：重建版草案", 1),
         check_docs),
        ("CHANGELOG.md",
         lambda text: text.replace("## [0.0.50]", "### [0.0.50]"),
         check_docs),
        ("CHANGELOG.en.md",
         lambda text: text.replace("## [0.0.50]", "### [0.0.50]"),
         check_docs),
        ("docs/README.md",
         lambda text: text.replace("TC开发调试工具链-0.0.47.md", "missing.md"),
         check_docs),
        ("README.md",
         lambda text: text.replace("t2.gdb", "missing-t2-gdb"),
         check_docs),
        ("README.md",
         lambda text: text.replace("vm.gdb.protocol", "missing-vm-gdb-protocol"),
         check_docs),
        ("tests/README.md",
         lambda text: text.replace("t2.debug", "missing-t2-debug"),
         check_docs),
        (".github/workflows/release.yml",
         lambda text: text.replace('git tag -a "$RELEASE_TAG"', "true", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace('git push origin "$RELEASE_TAG"', "true", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace("Release $RELEASE_TAG is already published",
                                   "replacing existing release", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             'train_id="$(python3 tests/tools/release_catalog.py --query-train "$RELEASE_TAG")"',
             'train_id="R2"', 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace("python3 tests/tools/release_gate_evidence.py",
                                   "true", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace("python3 tests/tools/release_evidence.py verify",
                                   "true", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "--attestation-workflow .github/workflows/release-evidence.yml",
             "--attestation-workflow .github/workflows/ci.yml", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace('--ref "$CANDIDATE_REF"',
                                   '--ref "refs/tags/$RELEASE_TAG"', 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace("--fetch --require-release-tag", "--fetch", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "cp -R .tmp/release-evidence/gdb-e2e-evidence build/gdb-e2e", "true", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             "    permissions:\n      contents: write\n      actions: read\n      attestations: read",
             "    permissions:\n      contents: read\n      actions: read\n      attestations: read", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace('--release-commit "$RELEASE_COMMIT"', ""),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace("--fetch", ""),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace('gh release view "$RELEASE_TAG"',
                                   "gh release list --limit 100", 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             'elif [[ "$release_state" == *"release not found"* ]]; then\n'
             '            release_state=""\n'
             '          else\n'
             '            echo "$release_state" >&2\n'
             '            exit 1',
             'else\n            release_state=""', 1),
         check_release_surface),
        (".github/workflows/release.yml",
         lambda text: text.replace(
             'if [[ "$release_state" == "true" && "$GITHUB_EVENT_NAME" != "workflow_dispatch" ]]; then',
             "if false; then", 1),
         check_release_surface),
        (".github/workflows/ci.yml",
         lambda text: text.replace(
             "needs: [test-core, test-gates, test-host, test-gdb-peer, test-closeout, g16-evidence, g16c-evidence]",
             "needs: [test-core, test-gates, test-gdb-peer, test-closeout, g16-evidence, g16c-evidence]", 1),
         check_release_surface),
        (".github/workflows/ci.yml",
         lambda text: text.replace(
             "--host-ctest-report-dir .tmp/acceptance/ci-host",
             "--host-ctest-report-dir .tmp/missing-host", 1),
         check_release_surface),
        (".github/workflows/ci.yml",
         lambda text: text.replace(
             '  push:\n    branches: [master, "tc-0.0.*"]\n',
             '  push:\n    branches: [master, "tc-0.0.*"]\n    tags: ["v*"]\n', 1),
         check_release_surface),
        (".github/workflows/ci.yml",
         lambda text: text.replace("release_evidence:", "release_evidence_disabled:", 1),
         check_release_surface),
        (".github/workflows/ci.yml",
         lambda text: text.replace("vars.TC_RELEASE_MACOS_RUNNER", "macos-15"),
         check_release_surface),
        (".github/workflows/ci.yml",
         lambda text: text.replace("inputs.release_evidence", "false"),
         check_release_surface),
        (".github/workflows/asan.yml",
         lambda text: text.replace(
             "if: github.event_name == 'push' || github.event_name == 'workflow_dispatch'",
             "if: github.event_name == 'push'", 1),
         check_release_surface),
        (".github/workflows/asan.yml",
         lambda text: text.replace(
             '  push:\n    branches: [master, "tc-0.0.*"]\n',
             '  push:\n    branches: [master, "tc-0.0.*"]\n    tags: ["v*"]\n', 1),
         check_release_surface),
        ("docs/process/TC发布流程.md",
          lambda text: text.replace("TC语言及编译器标准-0.0.54.md",
                                   "TC语言及编译器标准-0.0.46.md"),
         check_docs),
        ("docs/process/TC发布流程.md",
          lambda text: text.replace("## 6. 快进 master", "## 7. 快进 master", 1)
          .replace("## 7. 生成签名 G11 证据", "## 6. 生成签名 G11 证据", 1),
         check_docs),
         ("docs/process/TC发布流程.md",
          lambda text: text.replace("Release Evidence", "release notes"),
          check_docs),
        ("tests/README.md",
         lambda text: text.replace("扩展对抗样本", "扩展样本", 1),
         check_docs),
        ("tests/adversarial/README.md",
         lambda text: text.replace("expanded samples", "samples", 1),
         check_docs),
        ("tests/adversarial/README.md",
             lambda text: text.replace("structure/mutation/shell checks",
                                       "structure checks", 1),
         check_docs),
    )
    for index, (target, replacement, checker) in enumerate(mutations):
        failures = run_with_read(target, replacement, checker)
        if not failures:
            print(f"release audit selftest: mutation {index} was not rejected: {target}")
            return 1

    original_run = subprocess.run
    failures = []
    try:
        subprocess.run = lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0], 1, stdout=b"", stderr=b"nm failed")
        output = run_nm(["nm"], failures, "undefined-symbol audit")
    finally:
        subprocess.run = original_run
    if output is not None or not failures:
        print("release audit selftest: nm failure was not rejected")
        return 1

    if release_gate_evidence.selftest() != 0:
        print("release audit selftest: gate evidence selftest failed")
        return 1

    original_which = toolchain.which
    original_aot = os.environ.get("TC_AOT")
    current = ROOT / ".tmp" / "build" / "src" / "driver" / "tc-aot"
    try:
        os.environ.pop("TC_AOT", None)
        toolchain.which = lambda name: str(current)
        if tool("tc-aot", "TC_AOT") != str(current):
            print("release audit selftest: configured build tree was not preferred")
            return 1
        toolchain.which = lambda name: "/receiver/bin/tc-aot"
        if tool("tc-aot", "TC_AOT") != "/receiver/bin/tc-aot":
            print("release audit selftest: resolved build tree was not selected")
            return 1
        os.environ["TC_AOT"] = "/explicit/tc-aot"
        if tool("tc-aot", "TC_AOT") != "/explicit/tc-aot":
            print("release audit selftest: TC_AOT did not take priority")
            return 1
    finally:
        toolchain.which = original_which
        if original_aot is None:
            os.environ.pop("TC_AOT", None)
        else:
            os.environ["TC_AOT"] = original_aot
    print("release audit selftest: all mutations rejected; tool discovery verified")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--selftest", action="store_true")
    parser.add_argument("--require-g11-evidence", type=Path)
    parser.add_argument("--g11-repo", default=os.environ.get("GITHUB_REPOSITORY"))
    args = parser.parse_args()
    if args.selftest:
        return selftest()
    failures: list[str] = []
    check_codes(failures)
    check_release_surface(failures)
    check_debug_reproducibility(failures)
    check_artifacts(failures)
    check_docs(failures)
    if args.require_g11_evidence is not None:
        if not args.g11_repo:
            failures.append(
                f"{CASE_ID}: --g11-repo or GITHUB_REPOSITORY is required with "
                "--require-g11-evidence")
        else:
            check_g11_evidence(failures, args.require_g11_evidence.resolve(),
                               args.g11_repo)
    if failures:
        for item in failures:
            print(item)
        print(f"{CASE_ID}: {len(failures)} release-audit failure(s)")
        return 1
    print(f"{CASE_ID}: release audit passed (codes, private core, three CLIs, "
          "freestanding symbols, docs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
