#!/usr/bin/env python3
"""Collect schema-valid adversarial review evidence for a candidate worktree."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests/tools"))
import review_evidence_check  # noqa: E402

SCHEMA = ROOT / "docs/gates/schemas/adversarial-review-evidence.schema.json"
RESULTS = ("success", "failure", "not_run")


def run(command: list[str]) -> str:
    result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, check=False, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip())
    return result.stdout.decode("utf-8", "replace").strip()


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def result(value: str, total: int = 0, failed: int = 0) -> dict:
    if value not in RESULTS:
        raise ValueError(f"invalid result {value!r}")
    return {"result": value, "total": total, "failed": failed}


def junit_result(path: Path | None) -> dict:
    if path is None:
        return result("not_run")
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    total = sum(int(item.get("tests", "0")) for item in suites)
    failed = sum(int(item.get("failures", "0")) + int(item.get("errors", "0"))
                 for item in suites)
    return result("failure" if failed else "success", total, failed)


def tool_version(path: str) -> str:
    try:
        return run([path, "--version"]).splitlines()[0]
    except (OSError, RuntimeError, IndexError) as error:
        return f"unavailable: {error}"


def collect(args: argparse.Namespace) -> dict:
    dirty = bool(run(["git", "status", "--porcelain"]))
    if dirty and not args.allow_dirty:
        raise RuntimeError("candidate worktree is dirty; commit it or use --allow-dirty")
    build_dir = args.build_dir.resolve()
    manifest_path = build_dir / "tc-toolchain.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    tools = manifest["tools"]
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
        findings = json.loads(args.findings.read_text(encoding="utf-8"))
        if not isinstance(findings, list):
            raise ValueError("findings must be a JSON array")
    diff = run(["git", "diff", "--binary", "HEAD"])
    evidence = {
        "schema": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "repository": args.repository,
        "branch": args.branch,
        "commit": args.commit,
        "toolchain": {
            "clang": tool_version(tools["clang"]),
            "lld": tool_version(tools["ld.lld"]),
            "qemu": qemu,
        },
        "local_validation": {
            "build": result(args.build),
            "ctest": junit_result(args.ctest_junit),
            "closeout": result(args.closeout, args.closeout_total),
            "asan_ubsan": result(args.asan_ubsan, args.asan_total, args.asan_failed),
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
    }
    review_evidence_check.validate(evidence, json.loads(SCHEMA.read_text(encoding="utf-8")))
    return evidence


def selftest() -> int:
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
        junit.write_text('<testsuites><testsuite tests="2" failures="0" errors="0"/>'
                         '</testsuites>', encoding="utf-8")
        output = root / "evidence.json"
        args = argparse.Namespace(
            build_dir=build, output=output, allow_dirty=True,
            repository="selftest", branch="selftest", commit=run(["git", "rev-parse", "HEAD"]),
            ctest_junit=junit, artifact=[], findings=None, build="success",
            closeout="success", closeout_total=51, asan_ubsan="not_run",
            asan_total=0, asan_failed=0, technical_readiness=False, reason="selftest")
        evidence = collect(args)
        output.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")
        review_evidence_check.check(SCHEMA, output)
    print("review evidence collector: OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--repository", default="https://github.com/tangrb/tc-compiler")
    parser.add_argument("--branch")
    parser.add_argument("--commit")
    parser.add_argument("--allow-dirty", action="store_true")
    parser.add_argument("--ctest-junit", type=Path)
    parser.add_argument("--artifact", action="append", default=[])
    parser.add_argument("--findings", type=Path)
    parser.add_argument("--build", choices=RESULTS, default="not_run")
    parser.add_argument("--closeout", choices=RESULTS, default="not_run")
    parser.add_argument("--closeout-total", type=int, default=0)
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
        if args.branch is None:
            args.branch = run(["git", "branch", "--show-current"])
        if args.commit is None:
            args.commit = run(["git", "rev-parse", "HEAD"])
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
