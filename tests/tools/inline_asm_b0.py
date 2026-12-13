#!/usr/bin/env python3
"""Collect the reproducible four-profile 0.0.50 M0b B0 baseline."""

from __future__ import annotations

import argparse
import hashlib
import json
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
    profiles = report.get("profiles")
    require(isinstance(profiles, dict) and set(profiles) == set(PROFILES),
            "B0 profile set mismatch")
    for profile, entry in profiles.items():
        require(isinstance(entry, dict), f"{profile}: invalid B0 entry")
        artifacts = entry.get("artifacts")
        require(isinstance(artifacts, dict) and set(artifacts) == set(ARTIFACTS),
                f"{profile}: B0 artifact set mismatch")
        require(all(isinstance(value, str) and len(value) == 64 and
                    all(char in "0123456789abcdef" for char in value)
                    for value in artifacts.values()), f"{profile}: invalid B0 digest")
        require(isinstance(entry.get("sections"), list) and
                type(entry.get("bss_size")) is int and entry["bss_size"] >= 0 and
                isinstance(entry.get("undefined_symbols"), list) and
                isinstance(entry.get("archive_members"), list),
                f"{profile}: invalid B0 metadata")


def selftest() -> dict:
    digest = "0" * 64
    report = {"schema": 1, "kind": "M0b-B0", "profiles": {}}
    for profile in PROFILES:
        report["profiles"][profile] = {
            "artifacts": {kind: digest for kind in ARTIFACTS},
            "sections": [], "bss_size": 0, "undefined_symbols": [],
            "archive_members": [],
        }
    validate_report(report)
    mutations = []
    missing = json.loads(json.dumps(report))
    missing["profiles"].pop(PROFILES[0])
    mutations.append(("missing-profile", missing))
    bad_digest = json.loads(json.dumps(report))
    bad_digest["profiles"][PROFILES[0]]["artifacts"]["asm"] = "bad"
    mutations.append(("bad-digest", bad_digest))
    for label, candidate in mutations:
        try:
            validate_report(candidate)
        except RuntimeError:
            continue
        raise RuntimeError(f"B0 selftest accepted {label}")
    return {"result": "PASS", "negative_cases": len(mutations)}


def collect(args: argparse.Namespace) -> dict:
    tools = {
        "clang": args.clang,
        "ld.lld": args.lld,
        "llvm-ar": args.llvm_ar,
        "llvm-nm": args.llvm_nm,
    }
    commit = run(["git", "rev-parse", "HEAD"], cwd=ROOT).stdout.decode("ascii").strip()
    dirty = bool(run(["git", "status", "--porcelain"], cwd=ROOT).stdout)
    diff = run(["git", "diff", "--binary", "HEAD"], cwd=ROOT).stdout
    report = {
        "schema": 1,
        "kind": "M0b-B0",
        "commit": commit,
        "worktree_dirty": dirty,
        "diff_sha256": hashlib.sha256(diff).hexdigest(),
        "tools": {name: {"path": path, "version": version(path)} for name, path in tools.items()},
        "profiles": {},
    }
    m0a_path = args.m0a_report
    m0a = json.loads(m0a_path.read_text(encoding="utf-8")) if m0a_path.is_file() else None
    if m0a is not None:
        require(m0a.get("result") == "PASS", "M0a report is not PASS")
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
        if m0a is not None:
            prior = next(item for item in m0a["baseline"] if item["profile"] == profile)
            require(prior["artifacts"] == hashes_a, f"{profile}: B0 artifact drift from M0a")
            require(prior["sections"] == entry["sections"] and
                    prior["bss_size"] == entry["bss_size"] and
                    prior["undefined_symbols"] == entry["undefined_symbols"],
                    f"{profile}: B0 metadata drift from M0a")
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
