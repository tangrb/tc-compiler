#!/usr/bin/env python3
"""Collect schema-valid adversarial review evidence for a candidate worktree."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests/tools"))
import review_evidence_check  # noqa: E402
import toolchain  # noqa: E402

SCHEMA = ROOT / "docs/gates/schemas/adversarial-review-evidence.schema.json"
RESULTS = ("success", "failure", "not_run")


def run(command: list[str], *, strip: bool = True) -> str:
    try:
        result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, check=False, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"command failed: {command[0]}: {exc}") from exc
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip())
    value = result.stdout.decode("utf-8", "replace")
    return value.strip() if strip else value


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reject_output_alias(output: Path, inputs: list[Path]) -> None:
    resolved = output.resolve()
    for path in inputs:
        try:
            aliases = output.samefile(path)
        except OSError:
            aliases = resolved == path.resolve()
        if aliases:
            raise RuntimeError(f"evidence output aliases input {path}")


def canonical_repository(value: str) -> str:
    value = value.strip().rstrip("/")
    if value.startswith("git@github.com:"):
        value = "https://github.com/" + value[len("git@github.com:"):]
    elif value.startswith("ssh://git@"):
        value = "https://" + value[len("ssh://git@"):]
    elif value.startswith("git://"):
        value = "https://" + value[len("git://"):]
    if value.endswith(".git"):
        value = value[:-4]
    return value


def current_identity() -> dict[str, str]:
    return {
        "repository": canonical_repository(run(["git", "remote", "get-url", "origin"])),
        "branch": run(["git", "rev-parse", "--abbrev-ref", "HEAD"]),
        "commit": run(["git", "rev-parse", "HEAD"]),
    }


def resolve_identity(args: argparse.Namespace) -> dict[str, str]:
    expected = current_identity()
    resolved = {}
    for field in ("repository", "branch", "commit"):
        value = getattr(args, field)
        if value is None:
            value = expected[field]
        if field == "repository":
            value = canonical_repository(value)
        if value != expected[field]:
            raise RuntimeError(f"{field} does not match the current worktree")
        resolved[field] = value
    return resolved


def result(value: str, total: int = 0, failed: int = 0) -> dict:
    if value not in RESULTS:
        raise ValueError(f"invalid result {value!r}")
    if isinstance(total, bool) or isinstance(failed, bool) or \
            not isinstance(total, int) or not isinstance(failed, int):
        raise ValueError("result counts must be integers")
    if total < 0 or failed < 0 or failed > total:
        raise ValueError("invalid result counts")
    if value == "success" and failed != 0:
        raise ValueError("success cannot contain failures")
    if value == "not_run" and (total != 0 or failed != 0):
        raise ValueError("not_run requires zero counts")
    return {"result": value, "total": total, "failed": failed}


def counted_result(value: str, total: int, failed: int, label: str) -> dict:
    if value == "success" and total <= 0:
        raise ValueError(f"{label} success requires a positive test count")
    if value == "not_run" and (total != 0 or failed != 0):
        raise ValueError(f"{label} not_run requires zero counts")
    return result(value, total, failed)


def junit_result(path: Path | None) -> dict:
    if path is None:
        return result("not_run")
    data = path.read_bytes()
    root = ET.fromstring(data)
    if root.tag not in ("testsuite", "testsuites"):
        raise ValueError(f"unsupported JUnit root {root.tag!r}")
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    problems = []

    def count(name: str, default: str | None = None) -> int:
        total = 0
        for item in suites:
            if name not in item.attrib:
                if default is None:
                    problems.append(f"missing JUnit {name} count")
                    continue
                value = default
            else:
                value = item.get(name)
            if re.fullmatch(r"[0-9]+", value) is None:
                raise ValueError(f"invalid JUnit {name} count: {value!r}")
            total += int(value)
        return total

    total = count("tests")
    failure_count = count("failures")
    error_count = count("errors", "0")
    skipped_count = count("skipped")
    disabled_count = count("disabled", "0")
    failed = failure_count + error_count
    skipped = skipped_count + disabled_count
    if not suites:
        problems.append("empty JUnit suite")
    testcases = []
    for item in suites:
        if item.findall("testsuite"):
            problems.append("nested JUnit suites are not supported")
        testcases.extend(item.findall("testcase"))
    if len(testcases) != total:
        problems.append("testcase count does not match tests count")
    names = [case.get("name") for case in testcases]
    if any(not name for name in names):
        problems.append("testcase is missing its name")
    if len(names) != len(set(names)):
        problems.append("testcase names are not unique")
    for case in testcases:
        outcomes = case.findall("failure") + case.findall("error") + case.findall("skipped")
        if len(outcomes) > 1:
            problems.append("testcase has multiple outcome nodes")
    actual_failures = sum(bool(case.findall("failure")) for case in testcases)
    actual_errors = sum(bool(case.findall("error")) for case in testcases)
    actual_skipped = sum(bool(case.findall("skipped")) for case in testcases)
    if actual_failures != failure_count:
        problems.append("failure nodes do not match failures count")
    if actual_errors != error_count:
        problems.append("error nodes do not match errors count")
    if actual_skipped != skipped_count:
        problems.append("skipped nodes do not match skipped count")
    if total <= 0:
        problems.append("empty JUnit suite")
    if failed > total:
        problems.append("failed count exceeds total")
    if skipped > total:
        problems.append("skipped count exceeds total")
    if failed + skipped > total:
        problems.append("failed plus skipped exceeds total")
    status = "failure" if failed or skipped or problems else "success"
    value = {"result": status, "total": total, "failed": failed}
    value["skipped"] = skipped
    value["sha256"] = hashlib.sha256(data).hexdigest()
    if problems:
        value["reason"] = "; ".join(problems)
    return value


def tool_version(path: str) -> str:
    try:
        return run([path, "--version"]).splitlines()[0]
    except (OSError, RuntimeError, IndexError) as error:
        return f"unavailable: {error}"


def collect(args: argparse.Namespace, *, allow_untracked: bool = False) -> dict:
    identity = resolve_identity(args)
    dirty = bool(run(["git", "status", "--porcelain"]))
    if dirty and not args.allow_dirty:
        raise RuntimeError("candidate worktree is dirty; commit it or use --allow-dirty")
    if dirty and args.technical_readiness:
        raise RuntimeError("technical readiness requires a clean worktree")
    if not allow_untracked and run(["git", "ls-files", "--others", "--exclude-standard", "-z"], strip=False):
        raise RuntimeError("untracked files are not covered by the worktree diff; "
                           "stage or remove them before collecting evidence")
    build_dir = args.build_dir.resolve()
    manifest = toolchain.load_manifest(build_dir)
    manifest_path = Path(manifest["path"])
    tools = manifest["tools"]
    missing = [name for name in ("clang", "ld.lld") if name not in tools]
    if missing:
        raise RuntimeError("toolchain manifest lacks required tools: " + ", ".join(missing))
    qemu = "; ".join(f"{name}={tool_version(path)}" for name, path in sorted(tools.items())
                     if name.startswith("qemu-system-"))
    artifacts = []
    for raw in args.artifact:
        path = Path(raw)
        if not path.is_absolute():
            path = ROOT / path
        artifacts.append({"path": str(path.resolve()), "sha256": digest(path)})
    findings = []
    if args.findings:
        findings = review_evidence_check.load_json(args.findings)
        if not isinstance(findings, list):
            raise ValueError("findings must be a JSON array")
    inputs = [manifest_path, SCHEMA]
    if args.ctest_junit is not None:
        inputs.append(Path(args.ctest_junit))
    if args.findings is not None:
        inputs.append(Path(args.findings))
    inputs.extend(Path(item["path"]) for item in artifacts)
    reject_output_alias(Path(args.output), inputs)
    diff = run(["git", "diff", "--binary", "HEAD"], strip=False)
    evidence = {
        "schema": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "repository": identity["repository"],
        "branch": identity["branch"],
        "commit": identity["commit"],
        "toolchain": {
            "clang": tool_version(tools["clang"]),
            "lld": tool_version(tools["ld.lld"]),
            "qemu": qemu,
        },
        "local_validation": {
            "build": result(args.build),
            "ctest": junit_result(args.ctest_junit),
            "closeout": counted_result(args.closeout, args.closeout_total,
                                       args.closeout_failed, "closeout"),
            "asan_ubsan": counted_result(args.asan_ubsan, args.asan_total,
                                         args.asan_failed, "ASan/UBSan"),
        },
        "remote_validation": [],
        "extra_tests": [],
        "artifacts": artifacts,
        "findings": findings,
        "decision": {
            "technical_readiness": args.technical_readiness,
            "formal_entry_to_next_version": False,
            "reason": args.reason,
        },
        "worktree_dirty": dirty,
        "worktree_diff_sha256": hashlib.sha256(diff.encode()).hexdigest(),
        "build_manifest_sha256": digest(manifest_path),
    }
    if args.technical_readiness:
        unsuccessful = [name for name, value in evidence["local_validation"].items()
                        if value["result"] != "success"]
        if unsuccessful:
            raise RuntimeError("technical readiness requires successful validation: " +
                               ", ".join(unsuccessful))
    review_evidence_check.validate_evidence(
        evidence, review_evidence_check.load_json(SCHEMA))
    return evidence


def selftest() -> int:
    (ROOT / ".tmp").mkdir(parents=True, exist_ok=True)
    identity = current_identity()
    with tempfile.TemporaryDirectory(prefix="review-evidence-", dir=ROOT / ".tmp") as raw:
        root = Path(raw)
        build = root / "build"
        build.mkdir()
        fake = root / "clang"
        fake.write_text("#!/bin/sh\nprintf 'fake clang 1\\n'\n", encoding="utf-8")
        fake.chmod(0o755)
        (build / "tc-toolchain.json").write_text(json.dumps({
            "schema": 1, "tools": {"clang": str(fake), "ld.lld": str(fake)}}),
            encoding="utf-8")
        junit = root / "ctest.xml"
        junit.write_text('<testsuite tests="2" failures="0" skipped="0">'
                         '<testcase name="a"/><testcase name="b"/></testsuite>',
                         encoding="utf-8")
        output = root / "evidence.json"
        args = argparse.Namespace(
            build_dir=build, output=output, allow_dirty=True,
            repository=identity["repository"], branch=identity["branch"],
            commit=identity["commit"], ctest_junit=junit, artifact=[], findings=None,
            build="success", closeout="success", closeout_total=51,
            closeout_failed=0, asan_ubsan="not_run", asan_total=0, asan_failed=0,
            technical_readiness=False, reason="selftest")
        evidence = collect(args, allow_untracked=True)
        output.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")
        review_evidence_check.check(SCHEMA, output)
        if evidence["local_validation"]["ctest"]["result"] != "success":
            raise AssertionError("valid JUnit report was not accepted")

        manifest_before = (build / "tc-toolchain.json").read_bytes()
        alias = argparse.Namespace(**vars(args))
        alias.output = build / "tc-toolchain.json"
        try:
            collect(alias, allow_untracked=True)
        except RuntimeError:
            pass
        else:
            raise AssertionError("evidence output aliased an input manifest")
        if (build / "tc-toolchain.json").read_bytes() != manifest_before:
            raise AssertionError("evidence output modified an input manifest")

        for field, value in (
                ("repository", "https://example.invalid/repo"),
                ("branch", "not-the-real-branch"),
                ("commit", "0" * 40)):
            forged = argparse.Namespace(**vars(args))
            setattr(forged, field, value)
            try:
                collect(forged, allow_untracked=True)
            except RuntimeError:
                pass
            else:
                raise AssertionError(f"forged {field} was accepted")

        invalid_reports = {
            "all-skip": '<testsuites><testsuite tests="2" failures="0" errors="0" '
                        'skipped="2"/></testsuites>',
            "empty": '<testsuites><testsuite tests="0" failures="0" errors="0" '
                     'skipped="0"/></testsuites>',
            "bad-count": '<testsuites><testsuite tests="1" failures="2" errors="0" '
                         'skipped="0"/></testsuites>',
            "missing-count": '<testsuites><testsuite tests="2" failures="0" '
                             'errors="0"/></testsuites>',
            "disabled": '<testsuites><testsuite tests="2" failures="0" errors="0" '
                        'skipped="0" disabled="2"/></testsuites>',
            "nested": '<testsuites><testsuite tests="2" failures="0" errors="0" '
                      'skipped="0"><testsuite tests="1" failures="1" errors="0" '
                      'skipped="0"/></testsuite></testsuites>',
            "count-only": '<testsuites><testsuite tests="2" failures="0" errors="0" '
                          'skipped="0"/></testsuites>',
            "hidden-failure": '<testsuites><testsuite tests="2" failures="0" '
                              'errors="0" skipped="0"><testcase name="a">'
                              '<failure/></testcase><testcase name="b"/></testsuite>'
                              '</testsuites>',
            "testcase-count": '<testsuites><testsuite tests="2" failures="0" '
                              'errors="0" skipped="0"><testcase name="a"/></testsuite>'
                              '</testsuites>',
            "missing-name": '<testsuites><testsuite tests="1" failures="0" errors="0" '
                            'skipped="0"><testcase/></testsuite></testsuites>',
            "duplicate-name": '<testsuite tests="2" failures="0" errors="0" '
                              'skipped="0"><testcase name="a"/>'
                              '<testcase name="a"/></testsuite>',
            "multiple-outcomes": '<testsuite tests="1" failures="1" errors="0" '
                                 'skipped="0"><testcase name="a"><failure/>'
                                 '<failure/></testcase></testsuite>',
        }
        for name, text in invalid_reports.items():
            path = root / f"{name}.xml"
            path.write_text(text, encoding="utf-8")
            if junit_result(path)["result"] != "failure":
                raise AssertionError(f"invalid JUnit report was accepted: {name}")
        readiness = argparse.Namespace(**vars(args))
        readiness.ctest_junit = root / "all-skip.xml"
        readiness.technical_readiness = True
        try:
            collect(readiness, allow_untracked=True)
        except RuntimeError:
            pass
        else:
            raise AssertionError("technical readiness accepted unsuccessful validation")

        for name, patches in (
                ("closeout", {"closeout": "success", "closeout_total": 0}),
                ("closeout-failures", {"closeout": "success", "closeout_total": 51,
                                       "closeout_failed": 1}),
                ("asan", {"asan_ubsan": "success", "asan_total": 0}),
                ("asan-failures", {"asan_ubsan": "success", "asan_total": 140,
                                   "asan_failed": 1}),
                ("not-run", {"closeout": "not_run", "closeout_total": 1})):
            invalid = argparse.Namespace(**vars(args))
            for field, value in patches.items():
                setattr(invalid, field, value)
            try:
                collect(invalid, allow_untracked=True)
            except ValueError:
                pass
            else:
                raise AssertionError(f"invalid {name} counts were accepted")
    print("review evidence collector: OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--repository")
    parser.add_argument("--branch")
    parser.add_argument("--commit")
    parser.add_argument("--allow-dirty", action="store_true")
    parser.add_argument("--ctest-junit", type=Path)
    parser.add_argument("--artifact", action="append", default=[])
    parser.add_argument("--findings", type=Path)
    parser.add_argument("--build", choices=RESULTS, default="not_run")
    parser.add_argument("--closeout", choices=RESULTS, default="not_run")
    parser.add_argument("--closeout-total", type=int, default=0)
    parser.add_argument("--closeout-failed", type=int, default=0)
    parser.add_argument("--asan-ubsan", choices=RESULTS, default="not_run")
    parser.add_argument("--asan-total", type=int, default=0)
    parser.add_argument("--asan-failed", type=int, default=0)
    parser.add_argument("--technical-readiness", action="store_true")
    parser.add_argument("--reason", default="Review evidence collected; formal release gates remain separate.")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            return selftest()
        if args.build_dir is None or args.output is None:
            parser.error("--build-dir and --output are required")
        evidence = collect(args)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n",
                               encoding="utf-8")
        review_evidence_check.check(SCHEMA, args.output)
    except (OSError, ValueError, RuntimeError, ET.ParseError,
            review_evidence_check.EvidenceError) as error:
        print(f"review evidence collector: {error}", file=sys.stderr)
        return 1
    print(f"review evidence collector: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
