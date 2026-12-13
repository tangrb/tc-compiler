#!/usr/bin/env python3
"""Collect the reproducible four-profile 0.0.50 M0b B0 baseline."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/tools"))
import inline_asm_probe as probe  # noqa: E402

PROFILES = (
    "aarch64-linux-user",
    "aarch64-baremetal",
    "arm32-baremetal",
    "riscv32-baremetal",
)
ARTIFACTS = ("asm", "elf", "flat")
BASELINE_SOURCE = "#program\n_ = writeln int32, 0\n"
RUNTIME_ARCHIVES = {
    "aarch64-linux-user": "libtc_aarch64_runtime.a",
    "aarch64-baremetal": "libtc_aarch64_baremetal_runtime.a",
    "arm32-baremetal": "libtc_arm32_runtime.a",
    "riscv32-baremetal": "libtc_riscv32_runtime.a",
}
PROTOCOL = ROOT / "tests/fixtures/inline_asm/m0a_protocol.json"
TOOL_NAMES = ("clang", "ld.lld", "llvm-ar", "llvm-nm")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run(command: list[str], timeout: int = 120,
        cwd: Path | None = None) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"command timed out: {command}") from exc
    require(result.returncode == 0,
            f"command failed ({result.returncode}): {command}\n"
            f"{result.stderr.decode('utf-8', 'replace')[-2000:]}")
    return result


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def is_sha256(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and \
        all(char in "0123456789abcdef" for char in value)


def version(tool: str) -> str:
    result = run([tool, "--version"], timeout=30)
    lines = (result.stdout + result.stderr).decode("utf-8", "replace").splitlines()
    require(bool(lines), f"empty version output: {tool}")
    return lines[0]


def build_root(tc_aot: Path, profile: str, root: Path, timeout: int) -> dict:
    root.mkdir(parents=True, exist_ok=True)
    source = root / "main.tc"
    source.write_text(BASELINE_SOURCE, encoding="utf-8")
    artifacts: dict[str, str] = {}
    for kind in ARTIFACTS:
        output = root / f"program.{kind}"
        run([str(tc_aot.resolve()), f"--profile={profile}", f"--emit={kind}",
             f"--output={output.name}", source.name], cwd=root, timeout=timeout)
        require(output.is_file(), f"missing {profile} {kind} artifact")
        artifacts[kind] = sha256(output)
    return artifacts


def validate_report(report: dict) -> None:
    require(isinstance(report, dict) and report.get("schema") == 1 and
            report.get("kind") == "M0b-B0", "invalid B0 report schema/kind")
    require(isinstance(report.get("commit"), str) and
            re.fullmatch(r"[0-9a-f]{40}", report["commit"]) is not None,
            "invalid B0 commit identity")
    require(type(report.get("worktree_dirty")) is bool, "invalid B0 worktree flag")
    require(is_sha256(report.get("diff_sha256")), "invalid B0 diff identity")
    require(is_sha256(report.get("protocol_sha256")), "invalid B0 protocol identity")
    if "m0a_report_sha256" in report:
        require(is_sha256(report["m0a_report_sha256"]), "invalid M0a report identity")

    untracked = report.get("untracked_files")
    require(isinstance(untracked, list), "invalid B0 untracked-file list")
    seen_paths = set()
    for item in untracked:
        require(isinstance(item, dict) and set(item) == {"path", "sha256"},
                "invalid B0 untracked-file entry")
        path = item["path"]
        require(isinstance(path, str) and path and not Path(path).is_absolute() and
                ".." not in Path(path).parts and path not in seen_paths,
                "invalid B0 untracked-file path")
        require(is_sha256(item["sha256"]), "invalid B0 untracked-file digest")
        seen_paths.add(path)
    require([item["path"] for item in untracked] == sorted(seen_paths),
            "B0 untracked-file list is not sorted")

    tools = report.get("tools")
    require(isinstance(tools, dict) and set(tools) == set(TOOL_NAMES),
            "B0 tool identity set mismatch")
    for name, entry in tools.items():
        require(isinstance(entry, dict) and set(entry) == {"path", "version"} and
                isinstance(entry["path"], str) and entry["path"] and
                isinstance(entry["version"], str) and entry["version"],
                f"{name}: invalid B0 tool identity")

    profiles = report.get("profiles")
    require(isinstance(profiles, dict) and set(profiles) == set(PROFILES),
            "B0 profile set mismatch")
    for profile, entry in profiles.items():
        require(isinstance(entry, dict), f"{profile}: invalid B0 entry")
        artifacts = entry.get("artifacts")
        require(isinstance(artifacts, dict) and set(artifacts) == set(ARTIFACTS) and
                all(is_sha256(value) for value in artifacts.values()),
                f"{profile}: invalid B0 artifacts")
        sections = entry.get("sections")
        require(isinstance(sections, list) and
                all(isinstance(section, dict) and set(section) == {"name", "size", "type"} and
                    isinstance(section["name"], str) and
                    type(section["size"]) is int and section["size"] >= 0 and
                    type(section["type"]) is int and section["type"] >= 0
                    for section in sections), f"{profile}: invalid B0 sections")
        require(type(entry.get("bss_size")) is int and entry["bss_size"] >= 0 and
                entry["bss_size"] == sum(section["size"] for section in sections
                                         if section["name"] == ".bss"),
                f"{profile}: invalid B0 BSS size")
        for field in ("undefined_symbols", "archive_members"):
            values = entry.get(field)
            require(isinstance(values, list) and
                    all(isinstance(value, str) and value for value in values) and
                    (bool(values) or field == "undefined_symbols"),
                    f"{profile}: invalid B0 {field}")


def validate_baseline_match(profile: str, prior: dict, entry: dict) -> None:
    require(isinstance(prior, dict) and isinstance(entry, dict), "invalid B0 baseline entry")
    require(prior.get("artifacts") == entry.get("artifacts"),
            f"{profile}: B0 artifact drift from M0a")
    require(prior.get("sections") == entry.get("sections") and
            prior.get("bss_size") == entry.get("bss_size") and
            prior.get("undefined_symbols") == entry.get("undefined_symbols"),
            f"{profile}: B0 metadata drift from M0a")


def validate_m0a_report(report: dict) -> None:
    require(isinstance(report, dict) and report.get("result") == "PASS",
            "M0a report is not PASS")
    baseline = report.get("baseline")
    require(isinstance(baseline, list) and
            all(isinstance(item, dict) for item in baseline),
            "M0a baseline is not a list of objects")
    profiles = [item.get("profile") for item in baseline]
    require(len(profiles) == len(PROFILES) and set(profiles) == set(PROFILES),
            "M0a baseline profile set mismatch")
    for item in baseline:
        artifacts = item.get("artifacts")
        require(isinstance(artifacts, dict) and set(artifacts) == set(ARTIFACTS) and
                all(is_sha256(value) for value in artifacts.values()),
                f"{item['profile']}: invalid M0a artifacts")
        require(isinstance(item.get("sections"), list) and
                type(item.get("bss_size")) is int and item["bss_size"] >= 0 and
                isinstance(item.get("undefined_symbols"), list),
                f"{item['profile']}: invalid M0a baseline metadata")


def selftest() -> dict:
    digest = "0" * 64
    report = {
        "schema": 1,
        "kind": "M0b-B0",
        "commit": "0" * 40,
        "worktree_dirty": False,
        "diff_sha256": digest,
        "untracked_files": [],
        "protocol_sha256": digest,
        "tools": {name: {"path": name, "version": "test"} for name in TOOL_NAMES},
        "profiles": {},
    }
    for profile in PROFILES:
        report["profiles"][profile] = {
            "artifacts": {kind: digest for kind in ARTIFACTS},
            "sections": [{"name": ".text", "size": 1, "type": 1}],
            "bss_size": 0,
            "undefined_symbols": [],
            "archive_members": ["runtime.o"],
        }
    validate_report(report)
    mutations = []

    def add(label: str, mutate) -> None:
        candidate = json.loads(json.dumps(report))
        mutate(candidate)
        mutations.append((label, candidate))

    add("missing-profile", lambda item: item["profiles"].pop(PROFILES[0]))
    add("extra-profile", lambda item: item["profiles"].update({"unknown": {}}))
    add("bad-digest", lambda item: item["profiles"][PROFILES[0]]["artifacts"].update({"asm": "bad"}))
    add("bad-commit", lambda item: item.update({"commit": "bad"}))
    add("untracked-path", lambda item: item.update({"untracked_files": [{"path": "../escape", "sha256": digest}]}))
    add("protocol-identity", lambda item: item.update({"protocol_sha256": "bad"}))
    add("missing-tool", lambda item: item["tools"].pop("clang"))
    add("section-shape", lambda item: item["profiles"][PROFILES[0]]["sections"][0].update({"size": True}))
    add("symbol-list", lambda item: item["profiles"][PROFILES[0]].update({"undefined_symbols": [1]}))
    add("bss-mismatch", lambda item: item["profiles"][PROFILES[0]].update({"bss_size": 1}))
    add("empty-archive", lambda item: item["profiles"][PROFILES[0]].update({"archive_members": []}))
    add("schema", lambda item: item.update({"schema": 2}))

    entry = report["profiles"][PROFILES[0]]
    prior = json.loads(json.dumps(entry))
    validate_baseline_match(PROFILES[0], prior, entry)
    baseline_mutations = []
    for label, field in (("artifact", "artifacts"), ("sections", "sections"),
                         ("bss", "bss_size"), ("undefined", "undefined_symbols")):
        candidate = json.loads(json.dumps(prior))
        if field == "artifacts":
            candidate[field]["asm"] = "1" * 64
        elif field == "sections":
            candidate[field][0]["size"] = 2
        elif field == "bss_size":
            candidate[field] = 1
        else:
            candidate[field] = ["missing"]
        baseline_mutations.append((label, candidate))
    for label, candidate in baseline_mutations:
        try:
            validate_baseline_match(PROFILES[0], candidate, entry)
        except RuntimeError:
            continue
        raise RuntimeError(f"B0 selftest accepted baseline drift: {label}")

    m0a_report = {"result": "PASS", "baseline": []}
    for profile in PROFILES:
        m0a_report["baseline"].append({"profile": profile, **json.loads(json.dumps(entry))})
    validate_m0a_report(m0a_report)
    m0a_mutations = []
    failed = json.loads(json.dumps(m0a_report))
    failed["result"] = "FAIL"
    m0a_mutations.append(("m0a-result", failed))
    missing = json.loads(json.dumps(m0a_report))
    missing["baseline"].pop(0)
    m0a_mutations.append(("m0a-profile", missing))
    bad_artifact = json.loads(json.dumps(m0a_report))
    bad_artifact["baseline"][0]["artifacts"]["asm"] = "bad"
    m0a_mutations.append(("m0a-artifact", bad_artifact))
    non_object = json.loads(json.dumps(m0a_report))
    non_object["baseline"].append(None)
    m0a_mutations.append(("m0a-non-object", non_object))
    for label, candidate in m0a_mutations:
        try:
            validate_m0a_report(candidate)
        except RuntimeError:
            continue
        raise RuntimeError(f"B0 selftest accepted {label}")
    for label, candidate in mutations:
        try:
            validate_report(candidate)
        except RuntimeError:
            continue
        raise RuntimeError(f"B0 selftest accepted {label}")
    return {"result": "PASS",
            "negative_cases": len(mutations) + len(baseline_mutations) + len(m0a_mutations)}


def collect(args: argparse.Namespace) -> dict:
    tools = {
        "clang": args.clang,
        "ld.lld": args.lld,
        "llvm-ar": args.llvm_ar,
        "llvm-nm": args.llvm_nm,
    }
    commit = run(["git", "rev-parse", "HEAD"], cwd=ROOT).stdout.decode("ascii").strip()
    require(re.fullmatch(r"[0-9a-f]{40}", commit) is not None, "invalid B0 commit identity")
    dirty = bool(run(["git", "status", "--porcelain"], cwd=ROOT).stdout)
    diff = run(["git", "diff", "--binary", "HEAD"], cwd=ROOT).stdout
    untracked_files = []
    raw_untracked = run(["git", "ls-files", "--others", "--exclude-standard", "-z"],
                        cwd=ROOT).stdout
    for raw_path in raw_untracked.split(b"\0"):
        if not raw_path:
            continue
        relative = raw_path.decode("utf-8")
        path = ROOT / relative
        require(path.is_file(), f"untracked B0 input is not a file: {relative}")
        untracked_files.append({"path": relative, "sha256": sha256(path)})
    untracked_files.sort(key=lambda item: item["path"])
    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    require(protocol.get("formal_b0") == "M0b" and
            {"untracked_files", "protocol_sha256"} <= set(protocol.get("identity", [])),
            "frozen B0 identity protocol drift")
    report = {
        "schema": 1,
        "kind": "M0b-B0",
        "commit": commit,
        "worktree_dirty": dirty,
        "diff_sha256": hashlib.sha256(diff).hexdigest(),
        "untracked_files": untracked_files,
        "protocol_sha256": sha256(PROTOCOL),
        "tools": {name: {"path": path, "version": version(path)} for name, path in tools.items()},
        "profiles": {},
    }
    m0a_path = args.m0a_report
    require(m0a_path.is_file(), f"missing M0a report: {m0a_path}")
    m0a = json.loads(m0a_path.read_text(encoding="utf-8"))
    validate_m0a_report(m0a)
    report["m0a_report_sha256"] = sha256(m0a_path)

    for profile in PROFILES:
        root_a = args.work_dir / profile / "root-a"
        root_b = args.work_dir / profile / "root-b"
        hashes_a = build_root(args.tc_aot, profile, root_a, args.timeout)
        hashes_b = build_root(args.tc_aot, profile, root_b, args.timeout)
        require(hashes_a == hashes_b, f"{profile}: B0 artifacts are not repeatable")
        elf_metrics = probe.elf_sections(root_a / "program.elf")
        undefined = run([args.llvm_nm, "--undefined-only", str(root_a / "program.elf")]).stdout.decode().splitlines()
        require(not [line for line in undefined if line.strip() and not line.startswith("W")],
                f"{profile}: unresolved B0 symbols: {undefined}")
        archive = args.tc_aot.resolve().parent / "resources" / "runtimes" / RUNTIME_ARCHIVES[profile]
        require(archive.is_file(), f"{profile}: missing runtime archive {archive}")
        members = run([args.llvm_ar, "t", str(archive)]).stdout.decode().splitlines()
        entry = {
            "artifacts": hashes_a,
            "sections": elf_metrics["sections"],
            "bss_size": elf_metrics["bss_size"],
            "undefined_symbols": undefined,
            "archive_members": members,
        }
        prior = next(item for item in m0a["baseline"] if item["profile"] == profile)
        validate_baseline_match(profile, prior, entry)
        report["profiles"][profile] = entry

    validate_report(report)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--clang", required=True)
    parser.add_argument("--lld", required=True)
    parser.add_argument("--llvm-ar", required=True)
    parser.add_argument("--llvm-nm", required=True)
    parser.add_argument("--m0a-report", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            selftest()
        report = collect(args)
    except (RuntimeError, OSError, ValueError, KeyError, StopIteration) as exc:
        print(f"inline-asm B0: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"result": "PASS", "kind": report["kind"],
                      "profiles": len(report["profiles"]), "output": str(args.output)},
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
