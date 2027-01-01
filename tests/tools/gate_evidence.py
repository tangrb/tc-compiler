#!/usr/bin/env python3
"""Dispatch immutable gate evidence verification by gate identity."""

from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests" / "tools"))
import acceptance  # noqa: E402
import acceptance_bundle  # noqa: E402
import g17_evidence  # noqa: E402

CASE_ID = "TC-GATE-EVIDENCE-0001"


class GateEvidenceError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise GateEvidenceError(message)


def _run(command: list[str]) -> None:
    try:
        result = subprocess.run(command, cwd=ROOT, check=False,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        raise GateEvidenceError(f"cannot run {command[0]}: {exc}") from exc
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise GateEvidenceError(f"gate evidence verifier failed: {detail}")


def verify(gate_id: str, evidence_dir: Path, *, expected_commit: str,
           expected_tag: str, repository: str, workflow: str, run_id: int,
           event: str, ref: str, require_attestation: bool = True,
           build_dir: Path | None = None,
           evidence_name: str = "evidence.json",
           phase_spec: dict | None = None,
           git_root: Path | None = None) -> None:
    evidence_dir = evidence_dir.resolve()
    if gate_id in {"G17a", "G17b", "G17c", "G17d"}:
        path = evidence_dir / evidence_name
        payload = g17_evidence.load_json(path)
        g17_evidence.validate(payload, expected_commit=expected_commit,
                              expected_tag=expected_tag,
                              evidence_dir=evidence_dir,
                              phase_spec=phase_spec)
        g17_evidence.verify_tag_binding(expected_tag, expected_commit,
                                        git_root if git_root is not None else ROOT)
        provenance = payload["provenance"]
        require(provenance["repository"] == repository and
                provenance["workflow"] == workflow and
                provenance["run_id"] == run_id and
                provenance["event"] == event and provenance["ref"] == ref,
                "G17 evidence provenance does not match catalog reference")
        if require_attestation:
            acceptance_bundle.verify_attestation(
                path, repo=repository, workflow=workflow, ref=ref,
                commit=expected_commit)
        return
    if gate_id in {"G16a", "G16b"}:
        require(build_dir is not None, "G16 memory verification requires a build directory")
        _run([sys.executable, str(ROOT / "tests/tools/frontend_memory_attestation.py"),
              "--gate", gate_id, "--check", str(evidence_dir),
              "--build-dir", str(build_dir), "--repo", repository,
              "--workflow", workflow, "--ref", ref, "--commit", expected_commit])
        return
    if gate_id == "G16c":
        command = [sys.executable,
                   str(ROOT / "tests/tools/frontend_performance_evidence.py"),
                   "verify", "--bundle", str(evidence_dir), "--repo", repository,
                   "--workflow", workflow, "--ref", ref,
                   "--commit", expected_commit]
        if require_attestation:
            command.append("--require-attestation")
        _run(command)
        return
    raise GateEvidenceError(f"no gate evidence verifier registered for {gate_id}")


def selftest() -> int:
    evidence = ROOT / ".tmp/gate-evidence-selftest"
    evidence.mkdir(parents=True, exist_ok=True)
    try:
        verify("G99", evidence, expected_commit="a" * 40,
               expected_tag="gate-v0.0.54-g99", repository="owner/repo",
               workflow=".github/workflows/ci.yml", run_id=1,
               event="workflow_dispatch", ref="refs/heads/tc-0.0.54",
               require_attestation=False)
    except GateEvidenceError as exc:
        require("no gate evidence verifier" in str(exc),
                "unknown gate failure was misclassified")
    else:
        raise GateEvidenceError("unknown gate was accepted")
    print(f"{CASE_ID}: gate evidence dispatcher selftest passed")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gate")
    parser.add_argument("--evidence-dir", type=Path)
    parser.add_argument("--commit")
    parser.add_argument("--tag")
    parser.add_argument("--repository")
    parser.add_argument("--workflow")
    parser.add_argument("--run-id", type=int)
    parser.add_argument("--event")
    parser.add_argument("--ref")
    parser.add_argument("--build-dir", type=Path)
    parser.add_argument("--no-attestation", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            return selftest()
        if any(getattr(args, name) is None for name in
               ("gate", "evidence_dir", "commit", "tag", "repository",
                "workflow", "run_id", "event", "ref")):
            parser.error("--gate, --evidence-dir, --commit, --tag, --repository, "
                         "--workflow, --run-id, --event and --ref are required")
        verify(args.gate, args.evidence_dir, expected_commit=args.commit,
               expected_tag=args.tag, repository=args.repository,
               workflow=args.workflow, run_id=args.run_id, event=args.event,
               ref=args.ref, require_attestation=not args.no_attestation,
               build_dir=args.build_dir)
        print(f"{CASE_ID}: {args.gate} evidence passed")
        return 0
    except (GateEvidenceError, acceptance.AcceptanceError, OSError) as exc:
        print(f"{CASE_ID}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
