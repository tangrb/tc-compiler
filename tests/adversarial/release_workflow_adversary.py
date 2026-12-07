#!/usr/bin/env python3
"""Adversarial release/CI workflow structure and negative-mutation checks."""

from __future__ import annotations

import argparse
import copy
import importlib.util
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = (
    ".github/workflows/release.yml",
    ".github/workflows/ci.yml",
    ".github/workflows/asan.yml",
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    audit = load_audit()
    collector = load_collector()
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
            ' && \\\n                 [[ -s "$candidate/result.json" && '
            '-s "$candidate/transcript.log" ]]; then',
            ' && \\\n                 [[ -s "$candidate/result.json" ]]; then', 1)),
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
        ("duplicate-audit", release.replace(
            "          python3 tests/tools/s10_release_audit.py --check \\\n",
            "          python3 tests/tools/s10_release_audit.py --check\n"
            "          python3 tests/tools/s10_release_audit.py --check \\\n", 1)),
        ("default-write-permission", release.replace(
            "permissions:\n  contents: read\n",
            "permissions:\n  contents: write\n", 1)),
        ("unscoped-candidate-cleanup", release.replace(
            'rm -r -- "$candidate"', "rm -r -- build")),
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
    )
    for name, mutated in mutations:
        found: list[str] = []
        audit.check_release_workflow(found, mutated)
        check(bool(found), f"workflow mutation was not rejected: {name}")

    for relative in WORKFLOWS:
        text = (ROOT / relative).read_text(encoding="utf-8")
        check("pull_request_target:" not in text,
              f"{relative}: pull_request_target is forbidden")
        check("continue-on-error: true" not in text,
              f"{relative}: fail-open step is forbidden")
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

    ci = (ROOT / WORKFLOWS[1]).read_text(encoding="utf-8")
    baseline_collection = evidence_collection_failures(ci)
    check(not baseline_collection,
          f"CI evidence collection baseline rejected: {baseline_collection}")
    chown_line = '          sudo chown -R "$(id -u):$(id -g)" build\n'
    mutated_collection = ci.replace(chown_line, "", 1)
    check(mutated_collection != ci and
          bool(evidence_collection_failures(mutated_collection)),
          "CI evidence collection mutation was not rejected: build-ownership")
    baseline_ci = evidence_audit_failures(ci)
    check(not baseline_ci, f"CI evidence audit baseline rejected: {baseline_ci}")
    for name, expected in (
            ("evidence-build-dir",
             'TC_BUILD_DIR: ${{ github.workspace }}/build'),
            ("evidence-manifest",
             'TC_TOOLCHAIN_JSON: ${{ github.workspace }}/build/tc-toolchain.json')):
        mutated_ci = ci.replace(expected + "\n", "", 1)
        check(mutated_ci != ci and bool(evidence_audit_failures(mutated_ci)),
              f"CI evidence audit mutation was not rejected: {name}")
    asan = (ROOT / WORKFLOWS[2]).read_text(encoding="utf-8")
    for name, text in (("CI", ci), ("ASan", asan)):
        check('branches: [master, "tc-0.0.*"]' in text,
              f"{name}: branch trigger is missing")
        check('tags: ["v*"]' in text, f"{name}: tag trigger is missing")
        check("pull_request:" in text, f"{name}: pull_request trigger is missing")
        check("-E conformance.s10_long_branch" in text,
              f"{name}: resource-heavy long-branch exclusion is missing")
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
