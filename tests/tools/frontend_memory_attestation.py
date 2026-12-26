#!/usr/bin/env python3
"""Verify a G16 evidence bundle and its CI attestation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/tools"))

import acceptance_bundle  # noqa: E402
import frontend_memory_contract as contract  # noqa: E402


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def expected_tests(phase: dict, gate: str) -> set[str]:
    tests = {"ctest.full_regression", "ctest.adversarial", "closeout",
             "release.s10_audit", "docs.cleanup"}
    for criterion in phase["acceptance_criteria"]:
        if criterion["gate"] == gate:
            tests.update(criterion["tests"])
    return tests


def verify(bundle: Path, repo: str, workflow: str, ref: str, commit: str, *,
           no_attestation: bool = False, build_dir: Path | None = None,
           expected_gate: str | None = None) -> dict:
    bundle = bundle.resolve()
    evidence_path = bundle / "g16-evidence.json"
    require(evidence_path.is_file() and not evidence_path.is_symlink(),
            f"missing G16 evidence bundle: {evidence_path}")
    evidence = contract.load_json(evidence_path)
    phase = contract.load_json(contract.PHASE_SPEC)
    gate = evidence.get("gate")
    require(gate in contract.GATES, "invalid G16 evidence gate")
    if expected_gate is not None:
        require(gate == expected_gate, "G16 evidence gate does not match the requested gate")
    require(evidence.get("commit") == commit,
            "G16 evidence commit does not match the audited commit")
    expected_full = expected_adversarial = None
    if build_dir is not None:
        contract.validate_evidence_build(build_dir)
        registered = contract.ctest_test_names(build_dir)
        expected_full = registered - {"conformance.s10_long_branch"}
        expected_adversarial = {name for name in registered
                                if name.startswith("adversarial.")}
    result = contract.validate_evidence(
        evidence, phase, expected_tests(phase, gate), set(phase["adversarial_mutations"]),
        evidence_root=bundle, require_gate_tag=True,
        expected_full_tests=expected_full,
        expected_adversarial_tests=expected_adversarial)
    if not no_attestation:
        acceptance_bundle.verify_attestation(
            evidence_path, repo=repo, workflow=workflow, ref=ref, commit=commit)
    return {"commit": commit, "gate": result["gate"], "attested": not no_attestation}


def selftest() -> int:
    evidence = {"commit": "a" * 40, "gate": "G16a"}
    phase = {"acceptance_criteria": [], "adversarial_mutations": []}
    with tempfile.TemporaryDirectory(prefix="g16-attestation-", dir=ROOT / ".tmp") as tmp:
        root = Path(tmp)
        (root / "g16-evidence.json").write_text(json.dumps(evidence), encoding="utf-8")
        with mock.patch.object(contract, "load_json", side_effect=[evidence, phase]), \
                mock.patch.object(contract, "validate_evidence", return_value={"gate": "G16a"}) as validate, \
                mock.patch.object(acceptance_bundle, "verify_attestation") as attest:
            result = verify(root, "owner/repo", ".github/workflows/ci.yml",
                            "refs/tags/v0.0.52", "a" * 40)
            require(result["attested"], "attestation was not reported")
            require(validate.call_args.kwargs["require_gate_tag"] is True,
                    "gate-tag validation was disabled")
            require(attest.call_args.kwargs["commit"] == "a" * 40,
                    "attestation was not bound to the audited commit")
        evidence["gate"] = "G16b"
        (root / "g16-evidence.json").write_text(json.dumps(evidence), encoding="utf-8")
        with mock.patch.object(contract, "load_json", side_effect=[evidence, phase]), \
                mock.patch.object(contract, "validate_evidence", return_value={"gate": "G16b"}) as validate, \
                mock.patch.object(acceptance_bundle, "verify_attestation"):
            result = verify(root, "owner/repo", ".github/workflows/ci.yml",
                            "refs/tags/v0.0.52", "a" * 40, expected_gate="G16b")
            require(result["gate"] == "G16b", "G16b gate was not reported")
            require(validate.call_args.args[2] == expected_tests(phase, "G16b"),
                    "G16b attestation used the wrong test set")
        with mock.patch.object(contract, "load_json", side_effect=[evidence, phase]), \
                mock.patch.object(contract, "validate_evidence", return_value={"gate": "G16a"}), \
                mock.patch.object(acceptance_bundle, "verify_attestation",
                                  side_effect=RuntimeError("forged")):
            try:
                verify(root, "owner/repo", ".github/workflows/ci.yml",
                       "refs/tags/v0.0.52", "a" * 40)
            except RuntimeError:
                pass
            else:
                raise AssertionError("invalid attestation was accepted")
        with mock.patch.object(contract, "load_json", side_effect=[evidence, phase]):
            try:
                verify(root, "owner/repo", ".github/workflows/ci.yml",
                       "refs/tags/v0.0.52", "b" * 40, no_attestation=True)
            except ValueError:
                pass
            else:
                raise AssertionError("commit mismatch was accepted")
    print("frontend-memory attestation: selftest passed")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", type=Path)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--workflow", required=True)
    parser.add_argument("--ref", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--build-dir", type=Path)
    parser.add_argument("--gate", choices=("G16a", "G16b"))
    parser.add_argument("--no-attestation", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            return selftest()
        if args.check is None:
            parser.error("--check is required unless --selftest is used")
        if args.build_dir is None:
            parser.error("--build-dir is required with --check")
        result = verify(args.check, args.repo, args.workflow, args.ref,
                        args.commit, no_attestation=args.no_attestation,
                        build_dir=args.build_dir, expected_gate=args.gate)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"frontend-memory attestation: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
