#!/usr/bin/env python3
"""Create a fail-closed G16 frontend-memory evidence bundle from real artifacts."""

from __future__ import annotations

import argparse
import ast
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

from frontend_memory_contract import (
    FIXTURE_MANIFEST,
    PHASE_SPEC,
    ROOT,
    SCHEMAS,
    ContractError,
    file_sha256,
    load_json,
    safe_relative,
    validate_evidence,
    validate_report_thresholds,
    validate_test_artifact,
    validate_mutation_artifact,
)

MUTATION_MAP = {
    "DI candidate omission": "di-candidate-omission",
    "chunked DI sequence reordering": "di-cross-block-target-order",
    "linear CFG false equivalence": "di-linear-force",
    "token string early release": "token-string-early-release",
    "IR builder scratch use after freeze": "m3-ir-shallow-args",
    "arena mark reuse or cross-arena release": "arena-mark-generation-check",
    "SmallVec finalize partial mutation": "smallvec-finalize-partial-mutation",
    "ChunkVec compact count or overflow error": "chunkvec-compact-capacity",
    "hash collision ordering dependency": "string-pool-dense-rehash",
    "driver preflight file identity alias": "frontend-preflight-identity-bypass",
}
REQUIRED_MEASUREMENTS = {
    "G16a": {("FM-00", kind) for kind in ("B0", "B1", "B2", "B3", "Bfa")} |
            {("FM-SMALL", "B0"), ("FM-SMALL", "Bfa")},
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def copy_artifact(source: Path, target: Path) -> str:
    require(source.is_file() and not source.is_symlink(), f"invalid artifact: {source}")
    data = source.read_bytes()
    require(bool(data), f"empty artifact: {source}")
    atomic_write(target, data)
    return sha256_bytes(data)


def parse_measurement(value: str) -> tuple[str, str, Path]:
    match = re.fullmatch(r"(B0|B1|B2|B3|Bfa|Bfb):(FM-00|FM-14|FM-15|FM-SMALL)=(.+)", value)
    require(match is not None, f"invalid measurement: {value}")
    kind, fixture, path = match.groups()
    return kind, fixture, Path(path)


def testcases(path: Path) -> dict[str, ET.Element]:
    require(path.is_file() and not path.is_symlink(), f"invalid JUnit: {path}")
    root = ET.parse(path).getroot()
    require(root.tag in {"testsuite", "testsuites"}, f"invalid JUnit root: {path}")
    result = {}
    for case in root.findall(".//testcase"):
        name = case.get("name")
        require(bool(name) and name not in result, f"duplicate or unnamed testcase: {path}")
        require(not case.findall("failure") and not case.findall("error") and
                not case.findall("skipped") and not case.findall("disabled"),
                f"non-passing testcase {name}: {path}")
        result[name] = case
    require(bool(result), f"JUnit has no testcases: {path}")
    return result


def write_testcase(path: Path, case: ET.Element) -> str:
    suite = ET.Element("testsuite", {"tests": "1", "failures": "0", "errors": "0",
                                     "skipped": "0", "disabled": "0"})
    suite.append(copy.deepcopy(case))
    atomic_write(path, ET.tostring(suite, encoding="utf-8", xml_declaration=True))
    validate_test_artifact(path)
    return file_sha256(path)


def write_testcases(path: Path, cases: dict[str, ET.Element]) -> str:
    require(bool(cases), "cannot write an empty JUnit suite")
    suite = ET.Element("testsuite", {"tests": str(len(cases)), "failures": "0",
                                     "errors": "0", "skipped": "0", "disabled": "0"})
    for name in sorted(cases):
        suite.append(copy.deepcopy(cases[name]))
    atomic_write(path, ET.tostring(suite, encoding="utf-8", xml_declaration=True))
    validate_test_artifact(path)
    return file_sha256(path)


def closeout_testcase(log: Path) -> ET.Element:
    require(log.is_file() and not log.is_symlink(), f"invalid closeout log: {log}")
    text = log.read_text(encoding="utf-8", errors="replace")
    require("closeout: acceptance gates verified" in text and
            re.search(r"closeout: 51 checks passed", text) is not None,
            "closeout log does not record all 51 checks and gates passing")
    case = ET.Element("testcase", {"name": "closeout", "classname": "closeout"})
    output = ET.SubElement(case, "system-out")
    output.text = "closeout: acceptance gates verified\ncloseout: 51 checks passed\n"
    return case


def mutation_kill(line: str) -> bool:
    return re.search(r": killed (?:by test|at build)$", line.strip()) is not None


def expected_tests(phase: dict, gate: str) -> set[str]:
    tests = {"ctest.full_regression", "ctest.adversarial", "closeout",
             "release.s10_audit", "docs.cleanup"}
    for criterion in phase["acceptance_criteria"]:
        if criterion["gate"] == gate:
            tests.update(criterion["tests"])
    return tests


def validate_stress_report(path: Path) -> dict:
    require(path.is_file() and not path.is_symlink(), f"invalid stress report: {path}")
    report = load_json(path)
    require(report.get("schema") == "tc-frontend-memory-stress-v1",
            "stress report schema drifted")
    require([item.get("fixture_id") for item in report.get("fixtures", [])] ==
            ["FM-00", "FM-14", "FM-15"], "stress report fixture set drifted")
    require(isinstance(report.get("reports"), list) and len(report["reports"]) == 3,
            "stress report embedded measurement set drifted")
    phase = load_json(PHASE_SPEC)
    for index, item in enumerate(report["fixtures"]):
        relative = safe_relative(item.get("path"), "stress measurement path")
        measured = path.parent / relative
        try:
            measured.resolve(strict=True).relative_to(path.parent.resolve(strict=True))
        except (OSError, ValueError) as exc:
            raise ValueError(f"stress measurement escapes report root: {relative}") from exc
        require(measured.is_file() and not measured.is_symlink(),
                f"stress measurement is missing: {measured}")
        require(file_sha256(measured) == item["sha256"],
                f"stress measurement hash drifted: {measured}")
        embedded = load_json(measured)
        require(embedded == report["reports"][index],
                f"stress embedded measurement differs: {item['fixture_id']}")
        b0 = load_json(ROOT / phase["measurement"]["baseline_reports"][item["fixture_id"]]
                       ["deterministic"]["path"])
        validate_report_thresholds(embedded, phase, b0)
    return report


def generate(args: argparse.Namespace) -> dict:
    phase = load_json(PHASE_SPEC)
    manifest = load_json(FIXTURE_MANIFEST)
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    require(commit == args.commit, "evidence commit is not HEAD")
    status = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True)
    require(not status.strip(), "evidence generation requires a clean worktree")
    require(not args.output_dir.is_symlink(), "evidence output directory cannot be a symlink")
    require(not args.output_dir.exists() or not any(args.output_dir.iterdir()),
            "evidence output directory must be new or empty")
    output_dir = args.output_dir.resolve()
    try:
        output_dir.relative_to((ROOT / ".tmp").resolve())
    except ValueError as exc:
        raise ValueError("evidence output must remain beneath .tmp/") from exc
    output_dir.mkdir(parents=True, exist_ok=True)

    supplied = {}
    for value in args.measurement:
        kind, fixture, path = parse_measurement(value)
        key = (fixture, kind)
        require(key not in supplied, f"duplicate measurement: {fixture}/{kind}")
        supplied[key] = path
    required = REQUIRED_MEASUREMENTS[args.gate]
    required_candidate = {key for key in required if key[1] != "B0"}
    require(set(supplied) == required_candidate,
            f"candidate measurement set differs for {args.gate}")

    measurements = []
    for fixture, kind in sorted(required):
        if kind == "B0":
            source = ROOT / phase["measurement"]["baseline_reports"][fixture]["deterministic"]["path"]
        else:
            source = supplied[(fixture, kind)]
        target = output_dir / "evidence/measurements" / f"{fixture}-{kind}.json"
        digest = copy_artifact(source, target)
        measurements.append({"kind": kind, "fixture_id": fixture,
                             "path": target.relative_to(output_dir).as_posix(),
                             "sha256": digest, "report_schema": "tc-frontend-memory-v1"})
        if kind != "B0":
            report = load_json(source)
            b0 = load_json(ROOT / phase["measurement"]["baseline_reports"][fixture]
                           ["deterministic"]["path"])
            validate_report_thresholds(report, phase, b0)

    full_cases = testcases(args.ctest_junit)
    if args.adversarial_junit is None:
        adversarial_cases = {name: case for name, case in full_cases.items()
                             if name.startswith("adversarial.")}
        require(bool(adversarial_cases), "full CTest evidence has no adversarial testcases")
    else:
        adversarial_cases = testcases(args.adversarial_junit)
    tests = []
    for index, name in enumerate(sorted(expected_tests(phase, args.gate))):
        target = output_dir / "evidence/tests" / f"{index:02d}-{re.sub(r'[^A-Za-z0-9_.-]', '_', name)}.xml"
        if name == "ctest.full_regression":
            digest = copy_artifact(args.ctest_junit, target)
            validate_test_artifact(target)
        elif name == "ctest.adversarial":
            if args.adversarial_junit is None:
                digest = write_testcases(target, adversarial_cases)
            else:
                digest = copy_artifact(args.adversarial_junit, target)
                validate_test_artifact(target)
        elif name == "closeout":
            digest = write_testcase(target, closeout_testcase(args.closeout_log))
        else:
            case = full_cases.get(name, adversarial_cases.get(name))
            require(case is not None, f"missing CTest evidence: {name}")
            digest = write_testcase(target, case)
        tests.append({"name": name, "result": "pass",
                      "evidence": target.relative_to(output_dir).as_posix(), "sha256": digest})

    require(args.mutation_log.is_file() and not args.mutation_log.is_symlink(),
            f"invalid mutation log: {args.mutation_log}")
    mutation_lines = args.mutation_log.read_text(encoding="utf-8", errors="replace").splitlines()
    mutations = []
    for index, label in enumerate(phase["adversarial_mutations"]):
        mutant = MUTATION_MAP[label]
        matches = [line for line in mutation_lines if line.startswith(mutant + ":")]
        require(len(matches) == 1 and mutation_kill(matches[0]),
                f"mutation was not killed exactly once: {label} ({mutant})")
        target = output_dir / "evidence/mutations" / f"{index:02d}.log"
        atomic_write(target, (matches[0] + "\n").encode("utf-8"))
        validate_mutation_artifact(target)
        mutations.append({"id": label, "killed": True,
                          "evidence": target.relative_to(output_dir).as_posix(),
                          "sha256": file_sha256(target)})

    stress = validate_stress_report(args.stress_report)
    artifact_sources = [args.ctest_junit, args.adversarial_junit, args.closeout_log,
                        args.mutation_log, args.stress_report, args.build_dir / "tc-toolchain.json"]
    artifact_sources = [source for source in artifact_sources if source is not None]
    artifact_sources.extend(args.stress_report.parent / item["path"]
                            for item in stress["fixtures"])
    artifact_sources.extend(args.artifact)
    artifact_sources.append(args.asan_log)
    artifacts = []
    seen = set()
    for index, source in enumerate(artifact_sources):
        require(source.is_file() and not source.is_symlink(), f"invalid artifact: {source}")
        source = source.resolve()
        require(source not in seen, f"duplicate artifact source: {source}")
        seen.add(source)
        target = output_dir / "evidence/artifacts" / f"{index:02d}-{source.name}"
        digest = copy_artifact(source, target)
        artifacts.append({"path": target.relative_to(output_dir).as_posix(), "sha256": digest})

    fixture_ids = {"FM-00", "FM-SMALL"}
    fixtures = [{"id": item["id"], "source_bytes": item["source_bytes"],
                 "sha256": item["sha256"]} for item in manifest["fixtures"]
                if item["id"] in fixture_ids]
    b0 = load_json(ROOT / phase["measurement"]["baseline_reports"][sorted(fixture_ids)[0]]
                   ["deterministic"]["path"])
    generated_at = args.generated_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    bundle = {
        "schema": "tc-g16-evidence-v1", "gate": args.gate,
        "generated_at": generated_at, "commit": commit,
        "phase_spec_sha256": file_sha256(PHASE_SPEC),
        "provenance": {
            "memory_report_schema_sha256": file_sha256(SCHEMAS["memory_report"]),
            "gate_evidence_schema_sha256": file_sha256(SCHEMAS["gate_evidence"]),
            "fixture_manifest_sha256": file_sha256(FIXTURE_MANIFEST),
            "fixture_manifest_schema_sha256": file_sha256(SCHEMAS["fixture_manifest"]),
            "phase_spec_schema_sha256": file_sha256(SCHEMAS["phase_spec"]),
            "toolchain_manifest_sha256": file_sha256(args.build_dir / "tc-toolchain.json"),
            "measurement_script_sha256": file_sha256(ROOT / "tests/tools/frontend_memory_baseline.py"),
            "baseline_binary_sha256": b0["build"]["binary_sha256"],
        },
        "fixtures": fixtures, "measurements": measurements, "tests": tests,
        "adversarial_mutations": mutations, "conditional_items": [],
        "artifacts": artifacts, "rollback_tag": f"gate-v0.0.52-{args.gate.lower()}",
        "decision": {"result": "pass", "reason": "all frozen G16 artifacts validated"},
    }
    result = validate_evidence(bundle, phase, expected_tests(phase, args.gate),
                               set(phase["adversarial_mutations"]), evidence_root=output_dir)
    bundle_path = output_dir / "g16-evidence.json"
    atomic_write(bundle_path, (json.dumps(bundle, indent=2) + "\n").encode("utf-8"))
    return {"output": str(bundle_path), **result}


def selftest() -> dict:
    phase = load_json(PHASE_SPEC)
    require(set(MUTATION_MAP) == set(phase["adversarial_mutations"]),
            "mutation map does not cover the frozen PhaseSpec")
    mutation_tree = ast.parse((ROOT / "tests/adversarial/mutation_test.py").read_text(
        encoding="utf-8"))
    mutant_names = set()
    for node in ast.walk(mutation_tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and key.value == "name" and \
                        isinstance(value, ast.Constant) and isinstance(value.value, str):
                    mutant_names.add(value.value)
    require(bool(mutant_names) and set(MUTATION_MAP.values()) <= mutant_names,
            "mutation map references unknown mutants")
    require(parse_measurement("Bfa:FM-00=.tmp/report.json") ==
            ("Bfa", "FM-00", Path(".tmp/report.json")), "measurement parser failed")
    try:
        parse_measurement("../escape")
    except ValueError:
        pass
    else:
        raise ValueError("measurement parser accepted an invalid value")
    require(mutation_kill("di-candidate-omission: killed by test"), "kill parser failed")
    require(not mutation_kill("di-candidate-omission: SURVIVED"), "kill parser accepted survival")
    require("frontend.memory_stress" in expected_tests(phase, "G16a"),
            "G16a test set is missing the stress entry")
    with tempfile.TemporaryDirectory(prefix="frontend-evidence-selftest-", dir=ROOT / ".tmp") as tmp:
        root = Path(tmp)
        passing = root / "pass.xml"
        passing.write_text('<testsuite><testcase name="pass"/></testsuite>', encoding="utf-8")
        require(set(testcases(passing)) == {"pass"}, "JUnit extraction failed")
        failing = root / "fail.xml"
        failing.write_text('<testsuite><testcase name="fail"><failure/></testcase></testsuite>',
                           encoding="utf-8")
        try:
            testcases(failing)
        except (ValueError, ET.ParseError):
            pass
        else:
            raise ValueError("JUnit extraction accepted a failure")
        escaping = root / "escaping-stress.json"
        escaping.write_text(json.dumps({
            "schema": "tc-frontend-memory-stress-v1",
            "fixtures": [{"fixture_id": fixture, "path": "../escape.json",
                          "sha256": "0" * 64} for fixture in ("FM-00", "FM-14", "FM-15")],
            "reports": [{}, {}, {}],
        }), encoding="utf-8")
        try:
            validate_stress_report(escaping)
        except ValueError:
            pass
        else:
            raise ValueError("stress report accepted a path escape")
    return {"mutations": len(MUTATION_MAP), "negative_cases": 4}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gate", choices=("G16a",), default="G16a")
    parser.add_argument("--build-dir", type=Path, default=ROOT / ".tmp/build-0.0.52")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--commit", default="")
    parser.add_argument("--measurement", action="append", default=[])
    parser.add_argument("--ctest-junit", type=Path)
    parser.add_argument("--adversarial-junit", type=Path)
    parser.add_argument("--closeout-log", type=Path)
    parser.add_argument("--mutation-log", type=Path)
    parser.add_argument("--stress-report", type=Path)
    parser.add_argument("--asan-log", type=Path)
    parser.add_argument("--artifact", action="append", type=Path, default=[])
    parser.add_argument("--generated-at")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            result = selftest()
        else:
            if args.output_dir is None:
                parser.error("--output-dir is required")
            required = ("ctest_junit", "closeout_log",
                        "mutation_log", "stress_report", "asan_log")
            for name in required:
                if getattr(args, name) is None:
                    parser.error(f"--{name.replace('_', '-')} is required")
            if not args.commit:
                args.commit = subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
            result = generate(args)
    except (OSError, ValueError, ContractError, ET.ParseError, subprocess.SubprocessError) as exc:
        print(f"frontend-memory evidence: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
