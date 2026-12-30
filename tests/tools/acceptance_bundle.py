#!/usr/bin/env python3
"""Create and verify candidate acceptance bundles for release reuse."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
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
sys.path.insert(0, str(ROOT / "tests"))
import acceptance  # noqa: E402
import review_evidence_check  # noqa: E402

CASE_ID = "TC-ACCEPTANCE-BUNDLE-0001"
SCHEMA_VERSION = 1
MANIFEST_SCHEMA = ROOT / "docs/gates/schemas/acceptance-bundle-manifest.schema.json"
PROVENANCE_SCHEMA = ROOT / "docs/gates/schemas/acceptance-bundle-provenance.schema.json"
PHASES = ("ctest", "gates", "closeout")
CONTENT_FIELDS = ("head", "worktree", "toolchain_sha256",
                  "cmake_cache_sha256", "build_artifacts_sha256")
CTEST_EXCLUDES = (r"^adversarial\.", r"^conformance\.s10_long_branch$")
HOST_CTEST_ID = "frontend.memory_time"
HOST_CTEST_IDS = frozenset({
    "frontend.memory_time",
    "frontend.performance_scale",
    "frontend.performance_time",
    "frontend.performance_final",
    "frontend.performance_source_files",
})
G16C_HOST_CTEST_IDS = HOST_CTEST_IDS - {"frontend.memory_time"}
COMMIT_RE = re.compile(r"[0-9a-f]{40}\Z")
REPOSITORY_RE = re.compile(r"[^/\s]+/[^/\s]+\Z")


class BundleError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise BundleError(message)


def sha256_file(path: Path) -> str:
    return acceptance.file_digest(path)[0]


def canonical_json(value: object) -> bytes:
    return acceptance.canonical_json(value)


def write_json(path: Path, value: object) -> None:
    acceptance.atomic_write_json(path, value)


def load_json(path: Path) -> object:
    try:
        return acceptance.load_json_file(path)
    except acceptance.AcceptanceError as exc:
        raise BundleError(str(exc)) from exc


def validate_schema(value: object, schema_path: Path) -> None:
    try:
        schema = load_json(schema_path)
        review_evidence_check.validate(value, schema)
    except review_evidence_check.EvidenceError as exc:
        raise BundleError(str(exc)) from exc


def require_repository(value: str) -> None:
    if REPOSITORY_RE.fullmatch(value) is None:
        raise BundleError("repository must be in owner/repo format")


def require_commit(value: str) -> None:
    if COMMIT_RE.fullmatch(value) is None:
        raise BundleError("commit must be a full lowercase SHA")


def resolve_inside(root: Path, relative: str) -> Path:
    try:
        parts = acceptance.relative_path_parts(relative)
    except acceptance.AcceptanceError as exc:
        raise BundleError(str(exc)) from exc
    return root.joinpath(*parts)


def copy_evidence(records: list[dict], source_root: Path,
                  output_root: Path, phase: str, namespace: str = "") -> list[dict]:
    copied = []
    copied_files: dict[Path, tuple[str, str, int]] = {}
    for original in records:
        if not acceptance.evidence_valid(original, source_root):
            raise BundleError(f"{phase}/{original.get('id')}: invalid source evidence")
        evidence = original["evidence"]
        updated = {}
        for key, hash_key in (("log", "log_sha256"),
                              ("junit", "junit_sha256")):
            relative = evidence.get(key)
            if relative is None:
                continue
            source = resolve_inside(source_root, relative)
            cached = copied_files.get(source)
            if cached is None:
                target_relative = Path("evidence") / phase
                if namespace:
                    target_relative /= namespace
                target_relative /= relative
                target = output_root / target_relative
                try:
                    digest, size = acceptance.copy_evidence_file(
                        source_root, relative, evidence[f"{key}_sha256"], target)
                except acceptance.AcceptanceError as exc:
                    raise BundleError(str(exc)) from exc
                cached = (target_relative.as_posix(), digest, size)
                copied_files[source] = cached
            elif cached[1] != evidence[f"{key}_sha256"]:
                raise BundleError(
                    f"{phase}/{original.get('id')}: conflicting evidence hash for {relative}")
            updated[key], updated[hash_key] = cached[:2]
        record = dict(original)
        record["evidence"] = updated
        copied.append(record)
    return copied


def discover_phase(report_dir: Path, phase: str) -> dict:
    report_dir = report_dir.resolve()
    paths = sorted(report_dir.glob(f"*/{phase}/shard-*-of-*.json"))
    if not paths:
        raise BundleError(f"no {phase} acceptance state found in {report_dir}")
    grouped: dict[str, list[tuple[Path, dict]]] = {}
    for path in paths:
        try:
            state = acceptance.load_state_any(path)
        except acceptance.AcceptanceError as exc:
            raise BundleError(str(exc)) from exc
        if state is None:
            raise BundleError(f"missing acceptance state: {path}")
        grouped.setdefault(state["identity_sha256"], []).append((path, state))
    if len(grouped) != 1:
        raise BundleError(f"{phase}: expected one acceptance identity, found {len(grouped)}")
    identity_hash, states = next(iter(grouped.items()))
    states.sort(key=lambda item: item[1].get("shard_index", -1))
    shard_count = states[0][1].get("shard_count")
    if isinstance(shard_count, bool) or not isinstance(shard_count, int) or shard_count < 1:
        raise BundleError(f"{phase}: invalid shard count")
    if [state.get("shard_index") for _, state in states] != list(range(shard_count)):
        raise BundleError(f"{phase}: shard indices are incomplete or duplicated")
    identity = states[0][1].get("identity")
    if not isinstance(identity, dict):
        raise BundleError(f"{phase}: missing identity")
    records: list[dict] = []
    for path, state in states:
        if state.get("phase") != phase or state.get("identity") != identity or \
                state.get("identity_sha256") != identity_hash or \
                state.get("status") != acceptance.PASSED:
            raise BundleError(f"{phase}: invalid or unpassed shard {path}")
        state_items = state.get("items")
        if not isinstance(state_items, list):
            raise BundleError(f"{phase}: shard items are not a list: {path}")
        expected = [
            acceptance.Item(id=record.get("id"), kind=record.get("kind"),
                            weight=record.get("weight"),
                            timeout_s=record.get("timeout_s"))
            for record in state_items
        ]
        try:
            validated = acceptance.validate_state_items(state, expected)
        except acceptance.AcceptanceError as exc:
            raise BundleError(f"{phase}: {exc}") from exc
        records.extend(validated)
    if len({record["id"] for record in records}) != len(records):
        raise BundleError(f"{phase}: duplicate acceptance item")
    summary = acceptance.state_summary(records)
    if summary[acceptance.PASSED] != len(records) or not records:
        raise BundleError(f"{phase}: bundle requires nonempty passing records")
    return {"identity": identity, "identity_sha256": identity_hash,
            "shard_count": shard_count, "summary": summary,
            "records": records}


def content_identity(identity: dict) -> dict:
    result = {}
    for field in CONTENT_FIELDS:
        value = identity.get(field)
        if not isinstance(value, str) or not value:
            raise BundleError(f"acceptance identity lacks {field}")
        result[field] = value
    require_commit(result["head"])
    return result


def merge_host_ctests(core: dict, hosts: list[dict]) -> dict:
    if not hosts:
        return core
    core_identity = core["identity"]
    host_records = []
    seen = set()
    for host in hosts:
        host_identity = host["identity"]
        require(host_identity.get("head") == core_identity.get("head"),
                "host ctest: commit identity does not match core ctest")
        require(host_identity.get("worktree") == core_identity.get("worktree"),
                "host ctest: worktree identity does not match core ctest")
        for record in host["records"]:
            require(record["id"] not in seen,
                    f"host ctest: duplicate host-only test {record['id']}")
            require(record["status"] == acceptance.PASSED,
                    "host ctest: evidence is not fully passing")
            seen.add(record["id"])
            host_records.append(record)
    require(seen == set(HOST_CTEST_IDS),
            "host ctest: expected the complete host-only test set")
    core_ids = {record["id"] for record in core["records"]}
    require(not (HOST_CTEST_IDS & core_ids),
            "host ctest: host-only tests duplicate core ctest evidence")
    records = list(core["records"]) + host_records
    return {**core, "records": records,
            "summary": acceptance.state_summary(records)}


def merge_host_ctest(core: dict, host: dict) -> dict:
    return merge_host_ctests(core, [host])


def create_bundle(args: argparse.Namespace) -> dict:
    require_repository(args.repository)
    if args.event not in ("push", "workflow_dispatch"):
        raise BundleError("unsupported provenance event")
    output = args.output.resolve()
    if output.exists() and any(output.iterdir()):
        raise BundleError(f"refusing to replace nonempty bundle directory {output}")
    output.mkdir(parents=True, exist_ok=True)
    reports = {"ctest": args.ctest_report_dir.resolve(),
               "gates": args.gates_report_dir.resolve()}
    if args.closeout_report_dir is not None:
        reports["closeout"] = args.closeout_report_dir.resolve()
    selected = tuple(reports)
    discovered = {phase: discover_phase(reports[phase], phase)
                  for phase in selected}
    host_ctests = []
    host_report_dirs = []
    for report_dir in args.host_ctest_report_dirs:
        host_report_dirs.append(report_dir.resolve())
        host_ctests.append(discover_phase(report_dir.resolve(), "ctest"))
    discovered["ctest"] = merge_host_ctests(discovered["ctest"], host_ctests)
    identity = content_identity(discovered["ctest"]["identity"])
    for phase in selected[1:]:
        if content_identity(discovered[phase]["identity"]) != identity:
            raise BundleError(f"{phase}: content identity does not match ctest")
    provenance = {
        "schema": SCHEMA_VERSION,
        "kind": "tc-acceptance-provenance",
        "repository": args.repository,
        "workflow": args.workflow,
        "run_id": args.run_id,
        "event": args.event,
        "ref": args.ref,
        "created_at": args.created_at or datetime.now(timezone.utc).isoformat(),
        "runner_os": args.runner_os,
        "runner_arch": args.runner_arch,
    }
    validate_schema(provenance, PROVENANCE_SCHEMA)
    write_json(output / "provenance.json", provenance)
    phases = {}
    for phase in selected:
        if phase == "ctest" and host_ctests:
            core_records = copy_evidence(
                [record for record in discovered["ctest"]["records"]
                 if record["id"] not in HOST_CTEST_IDS],
                reports[phase], output, phase)
            host_records = []
            for index, (host, report_dir) in enumerate(zip(host_ctests,
                                                           host_report_dirs)):
                host_records += copy_evidence(
                    host["records"], report_dir, output, phase,
                    namespace=f"host-{index}")
            records = core_records + host_records
        else:
            records = copy_evidence(discovered[phase]["records"], reports[phase],
                                    output, phase)
        phases[phase] = {
            "shard_count": discovered[phase]["shard_count"],
            "identity_sha256": discovered[phase]["identity_sha256"],
            "content_identity": content_identity(discovered[phase]["identity"]),
            "summary": discovered[phase]["summary"],
            "records": records,
        }
    host_reports = getattr(args, "measurement_host_reports", None) or []
    for index, source in enumerate(host_reports):
        source = Path(source).resolve()
        target_relative = Path(f"host-report-{index}.json")
        target = output / target_relative
        try:
            acceptance.copy_evidence_file(source.parent, source.name,
                                          acceptance.file_digest(source)[0], target)
        except acceptance.AcceptanceError as exc:
            raise BundleError(str(exc)) from exc
    files = []
    for path in sorted(output.rglob("*")):
        if path.is_file() and not path.is_symlink() and path.name != "manifest.json":
            digest, size = acceptance.file_digest(path)
            files.append({"path": path.relative_to(output).as_posix(),
                          "sha256": digest, "size": size})
    manifest = {"schema": SCHEMA_VERSION, "kind": "tc-acceptance-bundle",
                "commit": identity["head"], "content_identity": identity,
                "phases": phases, "files": files}
    validate_schema(manifest, MANIFEST_SCHEMA)
    write_json(output / "manifest.json", manifest)
    return manifest


def verify_files(bundle: Path, manifest: dict) -> None:
    listed = set()
    for entry in manifest["files"]:
        relative = entry["path"]
        if relative == "manifest.json":
            raise BundleError("manifest must not list itself")
        if relative in listed:
            raise BundleError(f"duplicate bundle file {relative}")
        listed.add(relative)
        path = resolve_inside(bundle, relative)
        try:
            digest, size = acceptance.file_digest(path)
        except acceptance.AcceptanceError as exc:
            raise BundleError(str(exc)) from exc
        if digest != entry["sha256"] or size != entry["size"]:
            raise BundleError(f"bundle file hash or size mismatch: {relative}")
    actual = set()
    for path in bundle.rglob("*"):
        if path.is_symlink():
            raise BundleError(f"bundle contains a symlink: {path}")
        if path.is_file() and path != bundle / "manifest.json":
            actual.add(path.relative_to(bundle).as_posix())
    if actual != listed:
        raise BundleError("bundle file set does not match manifest")


def verify_attestation(path: Path, *, repo: str, workflow: str, ref: str,
                       commit: str) -> None:
    gh = shutil.which("gh")
    if gh is None:
        raise BundleError("gh is required to verify bundle attestations")
    expected_digest = sha256_file(path)
    command = [gh, "attestation", "verify", str(path), "--repo", repo,
               "--source-digest", commit, "--source-ref", ref,
               "--cert-identity", f"https://github.com/{repo}/{workflow}@{ref}",
               "--deny-self-hosted-runners", "--format", "json"]
    try:
        proc = subprocess.run(command, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        raise BundleError(f"attestation verification failed for {path.name}: {exc}") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise BundleError(f"attestation verification failed for {path.name}: {detail}")
    try:
        payload = json.loads(proc.stdout.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise BundleError(f"gh returned invalid attestation JSON: {exc}") from exc
    if not isinstance(payload, list) or not payload:
        raise BundleError("gh returned no attestation objects")
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        verification = entry.get("verificationResult")
        statement = verification.get("statement") if isinstance(verification, dict) else None
        subjects = statement.get("subject") if isinstance(statement, dict) else None
        if not isinstance(subjects, list):
            continue
        for subject in subjects:
            if not isinstance(subject, dict):
                continue
            digest = subject.get("digest")
            value = digest.get("sha256") if isinstance(digest, dict) else None
            if value in (expected_digest, f"sha256:{expected_digest}"):
                return
    raise BundleError(f"attestation subject digest mismatch for {path.name}")


def expected_phase_ids(build_dir: Path, phase: str,
                       extra_ctest_excludes: tuple[str, ...] = ()) -> list[str]:
    build_dir = Path(build_dir).resolve()
    if phase == "ctest":
        excludes = tuple(CTEST_EXCLUDES) + tuple(extra_ctest_excludes)
        items = acceptance.select_ctest_items(
            build_dir, [], list(excludes), [])
    elif phase == "gates":
        items = acceptance.select_gate_items(build_dir, None)
    elif phase == "closeout":
        items = acceptance.select_closeout_items(build_dir)
    else:
        raise BundleError(f"unknown acceptance phase {phase!r}")
    return [item.id for item in items]


def verify_bundle(args: argparse.Namespace) -> dict:
    require_repository(args.repo)
    require_commit(args.commit)
    bundle = args.bundle.resolve()
    manifest = load_json(bundle / "manifest.json")
    provenance = load_json(bundle / "provenance.json")
    validate_schema(manifest, MANIFEST_SCHEMA)
    validate_schema(provenance, PROVENANCE_SCHEMA)
    if manifest["commit"] != args.commit:
        raise BundleError("bundle commit does not match the audited commit")
    if provenance["repository"] != args.repo or \
            provenance["workflow"] != args.workflow or \
            provenance["event"] != args.event or provenance["ref"] != args.ref:
        raise BundleError("bundle provenance does not match the expected run")
    identity = manifest["content_identity"]
    if identity["head"] != args.commit:
        raise BundleError("bundle content identity does not match the audited commit")
    verify_files(bundle, manifest)
    expected_ids = getattr(args, "expected_ids", None)
    if expected_ids is None:
        build_dir = getattr(args, "build_dir", None)
        if build_dir is None:
            raise BundleError("a build directory is required to verify completeness")
        extra_ctest_excludes = getattr(args, "ctest_excludes", None) or ()
        expected_ids = {
            phase: expected_phase_ids(Path(build_dir), phase, extra_ctest_excludes)
            for phase in PHASES
        }
    for phase in PHASES:
        if phase not in manifest["phases"]:
            if phase == "closeout" and not getattr(args, "require_closeout", False):
                continue
            raise BundleError(f"bundle is missing required phase {phase}")
        value = manifest["phases"][phase]
        if value["content_identity"] != identity:
            raise BundleError(f"{phase}: bundle content identity mismatch")
        records = value["records"]
        if not records or len({record["id"] for record in records}) != len(records):
            raise BundleError(f"{phase}: empty or duplicate bundle records")
        expected = expected_ids.get(phase)
        if not isinstance(expected, list) or not expected:
            raise BundleError(f"{phase}: missing expected acceptance item set")
        observed_ids = {record["id"] for record in records}
        if len(expected) != len(set(expected)) or observed_ids != set(expected):
            raise BundleError(
                f"{phase}: bundle records do not match the complete acceptance item set")
        summary = acceptance.state_summary(records)
        if summary != value["summary"] or summary[acceptance.PASSED] != len(records):
            raise BundleError(f"{phase}: bundle summary is not fully passing")
        for record in records:
            evidence = record.get("evidence", {})
            if record.get("status") != acceptance.PASSED or \
                    not acceptance.evidence_valid(record, bundle) or \
                    not str(evidence.get("log", "")).startswith(f"evidence/{phase}/") or \
                    ("junit" in evidence and not str(evidence["junit"]).startswith(
                        f"evidence/{phase}/")):
                raise BundleError(f"{phase}/{record.get('id')}: invalid bundle evidence")
    if not args.no_attestation:
        verify_attestation(bundle / "manifest.json", repo=args.repo,
                           workflow=args.workflow, ref=args.ref, commit=args.commit)
        verify_attestation(bundle / "provenance.json", repo=args.repo,
                           workflow=args.workflow, ref=args.ref, commit=args.commit)
    return manifest


def fake_phase(report_dir: Path, phase: str, identity: dict,
               item_id: str, kind: str, *extra_ids: str) -> None:
    report_dir.mkdir(parents=True, exist_ok=True)
    log = report_dir / f"{phase}.log"
    log.write_bytes(b"passed\n")
    records = []
    for current_id in (item_id, *extra_ids):
        item = acceptance.Item(id=current_id, kind=kind)
        records.append(acceptance.item_record(
            item, acceptance.PASSED, duration_s=0.1,
            evidence=acceptance.evidence_record(log, report_dir)))
    phase_identity = dict(identity, phase=phase, shard_count=1,
                          test_jobs=1, selection=identity.get("selection", {}),
                          evidence_shards=identity.get("evidence_shards", 0))
    identity_hash = acceptance.sha256_bytes(
        acceptance.canonical_json(phase_identity))
    acceptance.write_state(
        acceptance.state_path(report_dir, identity_hash, phase, 0, 1),
        phase_identity, identity_hash, phase, 0, 1,
        acceptance.PASSED, records)


def selftest() -> int:
    (ROOT / ".tmp").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="acceptance-bundle-",
                                     dir=ROOT / ".tmp") as temporary:
        root = Path(temporary)
        identity = {
            "head": "a" * 40,
            "worktree": "b" * 64,
            "build_dir": str(root / "build"),
            "toolchain_sha256": "c" * 64,
            "cmake_cache_sha256": "d" * 64,
            "build_artifacts_sha256": "e" * 64,
            "base": None,
        }
        reports = {phase: root / phase for phase in PHASES}
        fake_phase(reports["ctest"], "ctest", identity,
                   "conformance.fake", "ctest", "conformance.fake2")
        fake_phase(reports["gates"], "gates", identity,
                   "adversarial.fake", "ctest")
        fake_phase(reports["closeout"], "closeout", identity,
                   "closeout:fake", "command")
        host_report = root / "host-ctest"
        fake_phase(host_report, "ctest", identity, "frontend.memory_time", "ctest")
        g16c_host_report = root / "g16c-host-ctest"
        fake_phase(g16c_host_report, "ctest", identity,
                   "frontend.performance_scale", "ctest",
                   *sorted(G16C_HOST_CTEST_IDS - {"frontend.performance_scale"}))
        output = root / "bundle"
        create_args = argparse.Namespace(
            ctest_report_dir=reports["ctest"], gates_report_dir=reports["gates"],
            closeout_report_dir=reports["closeout"], output=output,
            host_ctest_report_dirs=[host_report, g16c_host_report],
            repository="owner/repo", workflow=".github/workflows/ci.yml",
            run_id=1, event="push", ref="refs/tags/v0.0.50",
            created_at="2026-12-15T00:00:00Z", runner_os="Linux",
            runner_arch="X64")
        create_bundle(create_args)
        verify_args = argparse.Namespace(
            bundle=output, repo="owner/repo", commit="a" * 40,
            workflow=".github/workflows/ci.yml", event="push",
            ref="refs/tags/v0.0.50", no_attestation=True,
            expected_ids={
                "ctest": ["conformance.fake", "conformance.fake2",
                          *sorted(HOST_CTEST_IDS)],
                "gates": ["adversarial.fake"],
                "closeout": ["closeout:fake"],
            })
        verify_bundle(verify_args)

        def expect_failure(function, message: str) -> None:
            try:
                function()
            except BundleError:
                return
            raise AssertionError(message)

        core_state = discover_phase(reports["ctest"], "ctest")
        host_state = discover_phase(host_report, "ctest")
        bad_host = {**host_state,
                    "identity": {**host_state["identity"], "head": "0" * 40}}
        expect_failure(lambda: merge_host_ctest(core_state, bad_host),
                       "host ctest with mismatched commit was accepted")

        expect_failure(lambda: verify_bundle(argparse.Namespace(
            **{**vars(verify_args), "commit": "0" * 40})),
            "wrong bundle commit was accepted")
        evidence = output / "evidence" / "ctest" / "ctest.log"
        original_evidence = evidence.read_bytes()
        evidence.write_bytes(b"tampered\n")
        expect_failure(lambda: verify_bundle(verify_args),
                       "tampered bundle evidence was accepted")
        evidence.write_bytes(original_evidence)
        linked_bundle = root / "linked-bundle"
        linked_bundle.mkdir()
        linked_outside = root / "linked-outside"
        linked_outside.mkdir()
        (linked_outside / "proof.log").write_bytes(b"ok\n")
        (linked_bundle / "evidence").symlink_to(
            linked_outside, target_is_directory=True)
        linked_manifest = {"files": [{
            "path": "evidence/proof.log",
            "sha256": acceptance.sha256_file(linked_outside / "proof.log"),
            "size": 3,
        }]}
        expect_failure(lambda: verify_files(linked_bundle, linked_manifest),
                       "bundle evidence through a symlinked directory was accepted")
        manifest_path = output / "manifest.json"
        original_manifest = manifest_path.read_bytes()
        changed = json.loads(original_manifest)
        changed["phases"]["ctest"]["summary"]["passed"] = 0
        write_json(manifest_path, changed)
        expect_failure(lambda: verify_bundle(verify_args),
                       "inconsistent bundle summary was accepted")
        manifest_path.write_bytes(original_manifest)
        changed = json.loads(original_manifest)
        changed["phases"]["ctest"]["records"].pop()
        changed["phases"]["ctest"]["summary"] = acceptance.state_summary(
            changed["phases"]["ctest"]["records"])
        write_json(manifest_path, changed)
        expect_failure(lambda: verify_bundle(verify_args),
                       "incomplete bundle record set was accepted")
        manifest_path.write_bytes(original_manifest)
        extra = output / "extra.txt"
        extra.write_text("unexpected", encoding="utf-8")
        expect_failure(lambda: verify_bundle(verify_args),
                       "unexpected bundle file was accepted")
        extra.unlink()
        provenance_path = output / "provenance.json"
        original_provenance = provenance_path.read_bytes()
        changed = json.loads(original_provenance)
        changed["ref"] = "refs/heads/other"
        write_json(provenance_path, changed)
        expect_failure(lambda: verify_bundle(verify_args),
                       "mismatched bundle provenance was accepted")
        provenance_path.write_bytes(original_provenance)

        asan_create = argparse.Namespace(**{**vars(create_args),
                                            "closeout_report_dir": None,
                                            "output": root / "bundle-asan"})
        create_bundle(asan_create)
        asan_verify = argparse.Namespace(**{**vars(verify_args),
                                            "bundle": root / "bundle-asan"})
        verify_bundle(asan_verify)
        expect_failure(lambda: verify_bundle(argparse.Namespace(
            **{**vars(asan_verify), "require_closeout": True})),
            "candidate bundle without closeout was accepted")

        with mock.patch.object(acceptance, "select_closeout_items",
                               return_value=[]) as selected:
            expected_phase_ids(Path("relative-build"), "closeout")
            selected.assert_called_once_with(Path("relative-build").resolve())
        with mock.patch.object(acceptance, "select_ctest_items",
                               return_value=[]) as selected:
            expected_phase_ids(Path("relative-build"), "ctest",
                               (r"^frontend\.memory_reproducible$",))
            selected.assert_called_once_with(
                Path("relative-build").resolve(), [],
                [r"^adversarial\.", r"^conformance\.s10_long_branch$",
                 r"^frontend\.memory_reproducible$"], [])

        original_which = shutil.which

        def verified_run(*args, **kwargs):
            command = args[0]
            path = Path(command[3])
            if "--repo" not in command or \
                    command[command.index("--repo") + 1] != "owner/repo" or \
                    command[command.index("--source-digest") + 1] != "a" * 40 or \
                    command[command.index("--source-ref") + 1] != "refs/tags/v0.0.50" or \
                    command[command.index("--cert-identity") + 1] != \
                    "https://github.com/owner/repo/.github/workflows/ci.yml@refs/tags/v0.0.50" or \
                    "--deny-self-hosted-runners" not in command:
                return subprocess.CompletedProcess(
                    command, 1, stdout=b"", stderr=b"attestation policy mismatch")
            payload = [{"verificationResult": {"statement": {"subject": [{
                "digest": {"sha256": sha256_file(path)}}]}}}]
            return subprocess.CompletedProcess(
                command, 0, stdout=json.dumps(payload).encode(), stderr=b"")

        def invalid_run(*args, **kwargs):
            command = args[0]
            payload = [{"verificationResult": {"statement": {"subject": [{
                "digest": {"sha256": "0" * 64}}]}}}]
            return subprocess.CompletedProcess(
                command, 0, stdout=json.dumps(payload).encode(), stderr=b"")

        with mock.patch.object(shutil, "which",
                               side_effect=lambda name: "/usr/bin/gh"
                               if name == "gh" else original_which(name)), \
                mock.patch.object(subprocess, "run", side_effect=verified_run):
            verify_bundle(argparse.Namespace(**{**vars(verify_args),
                                                "no_attestation": False}))
        with mock.patch.object(shutil, "which",
                               side_effect=lambda name: "/usr/bin/gh"
                               if name == "gh" else original_which(name)), \
                mock.patch.object(subprocess, "run", side_effect=invalid_run):
            expect_failure(lambda: verify_bundle(argparse.Namespace(
                **{**vars(verify_args), "no_attestation": False})),
                "invalid bundle attestation was accepted")
    print(f"{CASE_ID}: bundle create/verify and negative mutations passed")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("--ctest-report-dir", type=Path, required=True)
    create.add_argument("--gates-report-dir", type=Path, required=True)
    create.add_argument("--closeout-report-dir", type=Path)
    create.add_argument("--host-ctest-report-dir", dest="host_ctest_report_dirs",
                        action="append", type=Path, default=[])
    create.add_argument("--measurement-host-report", dest="measurement_host_reports",
                        action="append", type=Path, default=[])
    create.add_argument("--output", type=Path, required=True)
    create.add_argument("--repository", required=True)
    create.add_argument("--workflow", required=True)
    create.add_argument("--run-id", type=int, required=True)
    create.add_argument("--event", required=True)
    create.add_argument("--ref", required=True)
    create.add_argument("--created-at")
    create.add_argument("--runner-os", required=True)
    create.add_argument("--runner-arch", required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("--bundle", type=Path, required=True)
    verify.add_argument("--build-dir", type=Path, required=True)
    verify.add_argument("--repo", required=True)
    verify.add_argument("--commit", required=True)
    verify.add_argument("--workflow", required=True)
    verify.add_argument("--event", required=True)
    verify.add_argument("--ref", required=True)
    verify.add_argument("--no-attestation", action="store_true")
    verify.add_argument("--require-closeout", action="store_true")
    verify.add_argument("--ctest-exclude", dest="ctest_excludes", action="append")
    commands.add_parser("selftest")
    args = parser.parse_args(argv)
    try:
        if args.command == "selftest":
            return selftest()
        if args.command == "create":
            manifest = create_bundle(args)
            print(json.dumps({"ok": True, "commit": manifest["commit"],
                              "phases": sorted(manifest["phases"]),
                              "files": len(manifest["files"])}, sort_keys=True))
            return 0
        manifest = verify_bundle(args)
        print(json.dumps({"ok": True, "commit": manifest["commit"],
                          "phases": sorted(manifest["phases"])}, sort_keys=True))
        return 0
    except (BundleError, OSError, ValueError) as exc:
        print(f"{CASE_ID}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
