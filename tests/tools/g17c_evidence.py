#!/usr/bin/env python3
"""Generate and validate a G17c gate evidence bundle from real test artifacts."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TMP_ROOT = ROOT / ".tmp"
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests/tools"))
import g17_contract  # noqa: E402
import g17_evidence  # noqa: E402

PROFILES = ("vm-w32", "vm-w64", "aarch64-linux-user", "aarch64-baremetal",
            "arm32-baremetal", "riscv32-baremetal")
TESTS = ("frontend.conditional", "project.conditional",
         "conformance.conditional", "adversarial.conditional")
SOURCE = """#program
#if defined(TC_W32) then
_ = writeln int32, 32
#else
_ = writeln int32, 64
#end
#if defined(TC_VM) then
_ = writeln int32, 1
#else
_ = writeln int32, 2
#end
#if defined(TC_CHECKED) then
_ = writeln int32, 3
#end
#if FOO and BAR then
_ = writeln int32, 4
#else
this is invalid inactive TC
#end
"""
WRITE_RE = re.compile(r"intrinsic\.TC_INTR_RT_IO_WRITE_INT.*const:uint64:0x([0-9a-f]+)")


class EvidenceError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> str:
    result = subprocess.run(["git", *args], cwd=ROOT, check=False,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=30)
    require(result.returncode == 0,
            f"git {' '.join(args)} failed: {result.stderr.decode('utf-8', 'replace')}")
    return result.stdout.decode("utf-8", "replace").strip()


def run(command: list[str], cwd: Path, timeout: int = 300,
        env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, check=False, capture_output=True,
                          timeout=timeout, env=env)


def write_log(path: Path, command: list[str], result: subprocess.CompletedProcess) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = ["$ " + " ".join(command), f"exit={result.returncode}", "",
            result.stdout.decode("utf-8", "replace"),
            result.stderr.decode("utf-8", "replace")]
    path.write_text("\n".join(text), encoding="utf-8")


def add_artifact(evidence_dir: Path, artifacts: list[dict], role: str,
                 relative: str, *, source: Path | None = None,
                 data: bytes | None = None) -> dict:
    destination = evidence_dir / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source is not None:
        if source != destination:
            shutil.copyfile(source, destination)
    elif data is not None:
        destination.write_bytes(data)
    else:
        raise EvidenceError(f"artifact {relative} has no source")
    item = {"role": role, "path": relative, "sha256": digest(destination),
            "size": destination.stat().st_size}
    artifacts.append(item)
    return item


def ref(item: dict) -> dict:
    return {"path": item["path"], "sha256": item["sha256"]}


def run_test(build: Path, name: str, evidence_dir: Path,
             artifacts: list[dict]) -> dict:
    log = evidence_dir / "tests" / f"{name}.log"
    command = ["ctest", "--test-dir", str(build), "--output-on-failure",
               "-R", f"^{name}$"]
    result = run(command, ROOT, 900)
    write_log(log, command, result)
    require(result.returncode == 0, f"{name} failed; see {log}")
    item = add_artifact(evidence_dir, artifacts, f"test:{name}",
                        log.relative_to(evidence_dir).as_posix(), source=log)
    return {"name": name, "command": " ".join(command), "result": "pass",
            "evidence": ref(item)}


def ir_values(path: Path) -> list[int]:
    values = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if "intrinsic.TC_INTR_RT_IO_WRITE_INT" not in line:
            continue
        match = WRITE_RE.search(line)
        require(match is not None, f"cannot decode write intrinsic in {path}")
        values.append(int(match.group(1), 16))
    return values


def run_profiles(vm: Path, aot: Path, evidence_dir: Path,
                 artifacts: list[dict]) -> list[dict]:
    records = []
    with tempfile.TemporaryDirectory(prefix="g17c-profiles-", dir=TMP_ROOT) as tmp:
        work = Path(tmp)
        (work / "src").mkdir(parents=True)
        (work / "src/main.tc").write_text(SOURCE, encoding="utf-8")
        (work / "tc.project").write_text(
            'tc-project 2\nname = "g17c-profile"\nsource = "src"\n'
            'profile = "aarch64-linux-user"\n', encoding="utf-8")
        source = work / "src/main.tc"
        for profile in PROFILES:
            evidence = []
            for checked in (False, True):
                state = "checked" if checked else "unchecked"
                log = evidence_dir / "profiles" / f"{profile}-{state}.log"
                if profile.startswith("vm-"):
                    selected = "w32" if profile == "vm-w32" else "aarch64-linux-user"
                    width = 32 if profile == "vm-w32" else 64
                    command = [str(vm), f"--profile={selected}",
                               *(["--checked"] if checked else []),
                               "--condition=FOO", "--condition=BAR",
                               "--condition=FOO", str(source)]
                    result = run(command, ROOT, 60)
                    expected = f"{width}\n1\n"
                    if checked:
                        expected += "3\n"
                    expected += "4\n"
                    write_log(log, command, result)
                    require(result.returncode == 0 and result.stdout == expected.encode(),
                            f"profile {profile}/{state} failed; see {log}")
                    item = add_artifact(
                        evidence_dir, artifacts, f"profile:{profile}:{state}",
                        log.relative_to(evidence_dir).as_posix(), source=log)
                    evidence.append(ref(item))
                else:
                    width = 32 if profile in ("arm32-baremetal", "riscv32-baremetal") else 64
                    assembly = work / f"{profile}-{state}.s"
                    ir = work / f"{profile}-{state}.ir"
                    command = [str(aot), f"--profile={profile}", "--emit=asm",
                               f"--output={assembly}", f"--dump-ir={ir}",
                               *(["--checked"] if checked else []),
                               "--condition=FOO", "--condition=BAR",
                               "--condition=FOO", str(source)]
                    result = run(command, ROOT, 120)
                    write_log(log, command, result)
                    require(result.returncode == 0 and assembly.is_file() and
                            assembly.stat().st_size > 0 and ir.is_file(),
                            f"profile {profile}/{state} failed; see {log}")
                    expected_values = [width, 2]
                    if checked:
                        expected_values.append(3)
                    expected_values.append(4)
                    require(ir_values(ir) == expected_values,
                            f"profile {profile}/{state} selected unexpected IR values")
                    item = add_artifact(
                        evidence_dir, artifacts, f"profile:{profile}:{state}",
                        log.relative_to(evidence_dir).as_posix(), source=log)
                    evidence.append(ref(item))
                    evidence.append(ref(add_artifact(
                        evidence_dir, artifacts,
                        f"profile-artifact:{profile}:{state}",
                        f"profiles/{profile}-{state}.s", source=assembly)))
                    evidence.append(ref(add_artifact(
                        evidence_dir, artifacts,
                        f"profile-ir:{profile}:{state}",
                        f"profiles/{profile}-{state}.ir", source=ir)))
            records.append({"profile": profile, "result": "pass",
                            "evidence": evidence})
    return records


def source_tree_artifact(evidence_dir: Path, artifacts: list[dict]) -> dict:
    files = []
    for raw in git("ls-files", "-z").split("\0"):
        if not raw:
            continue
        path = ROOT / raw
        require(path.is_file(), f"tracked source file missing: {raw}")
        files.append({"path": raw, "sha256": digest(path),
                      "size": path.stat().st_size})
    payload = {"schema": "tc-source-tree-v1", "files": files}
    data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return add_artifact(evidence_dir, artifacts, "source-tree",
                        "source-tree.json", data=data)


def generate(args: argparse.Namespace) -> int:
    evidence_dir = args.output_dir.resolve()
    try:
        evidence_dir.relative_to(TMP_ROOT.resolve())
    except ValueError as exc:
        raise EvidenceError("--output-dir must remain beneath .tmp/") from exc
    require(not evidence_dir.exists() or
            all(path.name == "evidence.json" for path in evidence_dir.iterdir()),
            "evidence output directory contains unrelated entries")
    evidence_dir.mkdir(parents=True, exist_ok=True)
    require(git("status", "--porcelain") == "",
            "evidence generation requires a clean worktree")
    commit = git("rev-parse", "HEAD")
    require(len(commit) == 40 and all(c in "0123456789abcdef" for c in commit),
            "HEAD is not a full lowercase commit")
    branch = git("branch", "--show-current")
    spec = g17_contract.validate_phase_spec(
        g17_evidence.load_json(ROOT / "docs/plans/TC-PhaseSpec-0.0.54.json"))
    gate = next(item for item in spec["gates"] if item["id"] == "G17c")
    artifacts: list[dict] = []

    contract_payload = {"schema": "tc-g17-conditional-v1",
                        **spec["conditional_compilation"]}
    contract = add_artifact(
        evidence_dir, artifacts, "contract:conditional", "contracts/conditional.json",
        data=(json.dumps(contract_payload, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    source_tree = source_tree_artifact(evidence_dir, artifacts)
    toolchain = add_artifact(evidence_dir, artifacts, "toolchain-manifest",
                             "toolchain-manifest.json",
                             source=args.build_dir / "tc-toolchain.json")
    candidate = add_artifact(evidence_dir, artifacts, "candidate-binary",
                             "candidate.bin", source=args.build_dir / "src/driver/tc-vm")
    validator = add_artifact(evidence_dir, artifacts, "validator", "validator.py",
                             source=ROOT / "tests/tools/g17_evidence.py")

    tests = [run_test(args.build_dir, name, evidence_dir, artifacts) for name in TESTS]
    profiles = run_profiles(args.build_dir / "src/driver/tc-vm",
                            args.build_dir / "src/driver/tc-aot",
                            evidence_dir, artifacts)

    oracle_path = evidence_dir / "oracles.json"
    oracle_command = [sys.executable, str(ROOT / "tests/tools/conditional_oracle.py")]
    oracle_result = run(oracle_command, ROOT, 60)
    write_log(evidence_dir / "oracles.log", oracle_command, oracle_result)
    require(oracle_result.returncode == 0, "independent conditional oracle failed")
    expected_oracles = [item for item in spec["oracles"] if "G17c" in item["gates"]]
    oracle_payload = {
        "schema": "tc-g17c-oracles-v1",
        "oracles": [{"id": item["id"], "kind": item["kind"], "result": "pass"}
                    for item in expected_oracles],
    }
    oracle_path.write_text(json.dumps(oracle_payload, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    oracle_artifact = add_artifact(evidence_dir, artifacts, "oracles",
                                   "oracles.json", source=oracle_path)
    oracles = [{"id": item["id"], "kind": item["kind"], "result": "pass",
                "evidence": ref(oracle_artifact)} for item in expected_oracles]

    mutation_summary_path = args.mutations_dir / "mutations.json"
    mutation_summary = g17_evidence.load_json(mutation_summary_path)
    require(mutation_summary.get("result") == "pass",
            "G17c mutation summary is not pass")
    mutation_map = {item["id"]: item for item in mutation_summary["mutations"]}
    expected_mutations = [item for item in spec["adversarial_mutations"]
                          if "G17c" in item["gates"]]
    mutations = []
    for expected in expected_mutations:
        observed = mutation_map.get(expected["id"])
        require(observed is not None and observed.get("killed") is True,
                f"missing killed mutation {expected['id']}")
        source_path = args.mutations_dir / observed["evidence"]
        artifact = add_artifact(
            evidence_dir, artifacts, f"mutation:{expected['id']}",
            f"mutations/{expected['id']}.json", source=source_path)
        mutations.append({"id": expected["id"], "target": expected["target"],
                          "expected_failure": expected["expected_failure"],
                          "killed": True, "evidence": ref(artifact)})

    require(args.closeout_state is not None, "--closeout-state is required")
    closeout_artifact = add_artifact(evidence_dir, artifacts, "closeout",
                                     "closeout.json", source=args.closeout_state)
    closeout_state = g17_evidence.load_json(args.closeout_state)
    require(closeout_state.get("phase") == "closeout" and
            closeout_state.get("status") == "passed" and
            len(closeout_state.get("items", [])) == 51,
            "closeout state is not a passed 51-item state")

    payload = {
        "schema": "tc-g17-evidence-v3", "gate": "G17c",
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "commit": commit,
        "phase_spec_sha256": digest(ROOT / "docs/plans/TC-PhaseSpec-0.0.54.json"),
        "contracts": [{"kind": "conditional", **ref(contract)}],
        "provenance": {
            "repository": args.repository, "workflow": args.workflow,
            "run_id": args.run_id, "event": args.event,
            "ref": args.ref or f"refs/heads/{branch}",
            "toolchain_manifest_sha256": toolchain["sha256"],
            "source_tree_sha256": source_tree["sha256"],
            "candidate_binary_sha256": candidate["sha256"],
            "validator_sha256": validator["sha256"],
            "worktree_dirty": False,
        },
        "profiles": profiles,
        "tests": tests,
        "oracles": oracles,
        "adversarial_mutations": mutations,
        "closeout": {"passed": 51, "failed": 0, "evidence": ref(closeout_artifact)},
        "conditional_items": [],
        "artifacts": artifacts,
        "rollback_tag": args.rollback_tag,
        "decision": {"result": "pass", "reason": "all required G17c evidence passed"},
    }
    evidence_path = evidence_dir / "evidence.json"
    temporary = evidence_path.with_name("evidence.json.tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                         encoding="utf-8")
    os.replace(temporary, evidence_path)
    g17_evidence.validate(payload, expected_commit=commit,
                          expected_tag=args.rollback_tag, evidence_dir=evidence_dir)
    print(json.dumps({"schema": "tc-g17-evidence-v3", "gate": "G17c",
                      "commit": commit, "result": "pass"},
                     sort_keys=True, separators=(",", ":")))
    return 0


def selftest() -> int:
    with tempfile.TemporaryDirectory(prefix="g17c-evidence-selftest-",
                                     dir=TMP_ROOT) as tmp:
        evidence_dir = Path(tmp)
        log = evidence_dir / "tests" / "sample.log"
        log.parent.mkdir(parents=True)
        log.write_text("passed\n", encoding="utf-8")
        artifacts: list[dict] = []
        item = add_artifact(evidence_dir, artifacts, "test:sample",
                            "tests/sample.log", source=log)
        require(item["sha256"] == digest(log) and item["size"] == log.stat().st_size,
                "existing artifact was not hashed in place")
        data_item = add_artifact(evidence_dir, artifacts, "data:sample",
                                 "data/sample.txt", data=b"ok\n")
        require(data_item["sha256"] == hashlib.sha256(b"ok\n").hexdigest(),
                "data artifact digest drifted")
        try:
            add_artifact(evidence_dir, artifacts, "invalid:sample",
                         "invalid/sample.txt")
        except EvidenceError:
            pass
        else:
            raise EvidenceError("artifact without source or data was accepted")
    print("tc-g17c-evidence: artifact selftest passed")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--build-dir", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--mutations-dir", type=Path)
    parser.add_argument("--closeout-state", type=Path)
    parser.add_argument("--repository")
    parser.add_argument("--workflow", default=".github/workflows/ci.yml")
    parser.add_argument("--run-id", type=int, default=1)
    parser.add_argument("--event", choices=("push", "workflow_dispatch"),
                        default="workflow_dispatch")
    parser.add_argument("--ref")
    parser.add_argument("--rollback-tag", default="gate-v0.0.54-g17c")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            return selftest()
        missing = [name for name, value in (
            ("--build-dir", args.build_dir),
            ("--output-dir", args.output_dir),
            ("--mutations-dir", args.mutations_dir),
            ("--repository", args.repository),
        ) if value is None]
        if missing:
            parser.error("the following arguments are required: " + ", ".join(missing))
        return generate(args)
    except (EvidenceError, OSError, subprocess.SubprocessError,
            g17_evidence.G17EvidenceError) as exc:
        print(f"g17c-evidence: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
