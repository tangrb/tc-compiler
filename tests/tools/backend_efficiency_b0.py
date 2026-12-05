#!/usr/bin/env python3
"""Collect the reproducible four-profile 0.0.49 M0b B0 baseline."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/tools"))
import backend_efficiency_perf as perf  # noqa: E402

ARTIFACTS = ("asm", "obj", "elf", "flat")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run(command: list[str], cwd: Path, timeout: int) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(command, cwd=cwd, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"command timed out: {command}") from exc
    require(result.returncode == 0,
            f"command failed ({result.returncode}): {command}\n"
            f"{result.stderr.decode('utf-8', 'replace')[-2000:]}")
    return result


def instantiate(template: Path, iterations: int, root: Path) -> Path:
    source = root / "root.tc"
    source.parent.mkdir(parents=True, exist_ok=True)
    text = template.read_text(encoding="utf-8")
    source.write_text(text.replace("{{ITERATIONS}}", str(iterations)), encoding="utf-8")
    return source


def build_root(tc_aot: Path, profile: str, template: Path, iterations: int,
               root: Path, timeout: int) -> dict[str, str]:
    source = instantiate(template, iterations, root)
    hashes: dict[str, str] = {}
    for kind in ARTIFACTS:
        output = root / f"program.{kind}"
        run([str(tc_aot.resolve()), f"--profile={profile}", f"--emit={kind}",
             f"--output={output.name}", f"--include={perf.PERF_DIR}", source.name],
            root, timeout)
        require(output.is_file(), f"missing {kind} artifact in {root}")
        hashes[kind] = perf.sha256_file(output)
    return hashes


def canonical_report(value: dict) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")


def valid_digest(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(
        char in "0123456789abcdef" for char in value)


def validate_b0_report(report: dict) -> None:
    require(isinstance(report, dict), "B0 report must be an object")
    require(report.get("schema") == 1 and report.get("kind") == "M0b-B0",
            "invalid B0 report schema/kind")
    require(isinstance(report.get("provenance"), dict), "missing B0 provenance")
    require(isinstance(report.get("calibration_provenance"), dict),
            "missing calibration provenance")
    profiles = report.get("profiles")
    require(isinstance(profiles, dict) and set(profiles) == set(perf.PROFILES),
            "B0 profiles do not match the four-profile matrix")
    workload_names = {Path(item["source"]).name for item in perf.perf_subcases()}
    for profile, workloads in profiles.items():
        require(isinstance(workloads, dict) and set(workloads) == workload_names,
                f"{profile}: B0 workload set mismatch")
        for name, entry in workloads.items():
            require(isinstance(entry, dict), f"{profile}/{name}: invalid B0 entry")
            artifacts = entry.get("artifacts")
            require(isinstance(artifacts, dict) and set(artifacts) == set(ARTIFACTS),
                    f"{profile}/{name}: artifact set mismatch")
            require(all(valid_digest(value) for value in artifacts.values()),
                    f"{profile}/{name}: invalid artifact digest")
            elf = entry.get("elf")
            require(isinstance(elf, dict) and elf.get("elf_class") in (32, 64),
                    f"{profile}/{name}: invalid ELF class")
            require(type(elf.get("text_bytes")) is int and elf["text_bytes"] >= 0 and
                    type(elf.get("file_bytes")) is int and elf["file_bytes"] >= 0,
                    f"{profile}/{name}: invalid ELF size metrics")
            require(valid_digest(elf.get("elf_sha256")),
                    f"{profile}/{name}: invalid ELF digest")
            require(type(entry.get("dynamic_insns")) is int and
                    entry["dynamic_insns"] > 0,
                    f"{profile}/{name}: invalid dynamic-insn count")
            require(type(entry.get("duplicate_trace_records")) is int and
                    entry["duplicate_trace_records"] >= 0,
                    f"{profile}/{name}: invalid duplicate Trace count")


def provenance(tc_aot: Path, tools: dict[str, str]) -> dict:
    baseline = perf.git_output("rev-parse", "v0.0.48^{}")
    head = perf.git_output("rev-parse", "HEAD")
    changed = [item for item in perf.git_output(
        "diff", "--name-only", "v0.0.48", "--", "src", "CMakeLists.txt").splitlines()
        if not item.endswith(".md")]
    untracked = perf.git_output("ls-files", "--others", "--exclude-standard", "src").splitlines()
    m0b_files = {
        "src/backend/common/target_caps.h", "src/backend/common/target_caps.c",
        "src/backend/common/opt_facts.h", "src/backend/common/opt_facts.c",
        "src/backend/common/frame_analysis.h", "src/backend/common/frame_analysis.c",
        "src/backend/common/opt_report.h", "src/backend/common/opt_report.c",
    }
    allowed_changed = {"src/backend/arm32/emit.c", "src/CMakeLists.txt"} | m0b_files
    allowed_untracked = m0b_files
    require(set(changed) <= allowed_changed,
            f"unexpected tracked product changes: {sorted(set(changed) - allowed_changed)}")
    require(set(untracked) <= allowed_untracked,
            f"unexpected untracked product files: {sorted(set(untracked) - allowed_untracked)}")
    tracked = [item for item in perf.git_output("ls-files", "src", "CMakeLists.txt").splitlines()
               if not item.endswith(".md")]
    source_paths = [ROOT / item for item in tracked + untracked if (ROOT / item).is_file()]
    fixture_paths = [path for path in perf.FIXTURES.rglob("*")
                     if path.is_file() and path.name not in {"calibration.json", "manifest.json"}]
    return {
        "baseline_tag": "v0.0.48", "baseline_commit": baseline, "head_commit": head,
        "baseline_patch_files": sorted(set(changed + untracked)),
        "product_source_sha256": perf.tree_hash(source_paths),
        "fixture_sha256": perf.tree_hash(fixture_paths),
        "tc_aot_sha256": perf.sha256_file(tc_aot),
        "measurement_script_sha256": perf.sha256_file(Path(__file__).resolve()),
        "tools": {name: {"path": path, "version": perf.version(path)}
                  for name, path in sorted(tools.items())},
        "qemu_args": "-accel tcg,one-insn-per-tb=on -d exec -D <log>",
        "environment": {"LC_ALL": "C", "LANG": "C", "TZ": "UTC"},
    }


def collect(args: argparse.Namespace) -> dict:
    calibration = json.loads(args.calibration.read_text(encoding="utf-8"))
    require(calibration.get("kind") == "M0a-calibration", "invalid calibration report")
    tools = {"clang": args.clang, "llvm-ar": args.llvm_ar, "ld.lld": args.lld,
             "gdb": args.gdb, "qemu-system-aarch64": args.qemu_aarch64,
             "qemu-system-arm": args.qemu_arm,
             "qemu-system-riscv32": args.qemu_riscv}
    current_provenance = provenance(args.tc_aot, tools)
    qemu_for = {"aarch64-linux-user": args.qemu_aarch64,
                "aarch64-baremetal": args.qemu_aarch64,
                "arm32-baremetal": args.qemu_arm,
                "riscv32-baremetal": args.qemu_riscv}
    report = {"schema": 1, "kind": "M0b-B0", "provenance": current_provenance,
              "calibration_provenance": calibration["provenance"],
              "calibration_sha256": perf.sha256_file(args.calibration),
              "profiles": {}}

    for subcase in perf.perf_subcases():
        name = Path(subcase["source"]).name
        for profile in perf.PROFILES:
            iterations = subcase["iterations"][profile]
            require(iterations == calibration["profiles"][profile]["workloads"][name]["iterations"],
                    f"manifest/calibration iteration mismatch for {profile}/{name}")
            print(f"B0 {profile}/{name}", file=sys.stderr)
            root_a = args.work_dir / profile / name / "root-a"
            root_b = args.work_dir / profile / name / "root-b"
            hashes_a = build_root(args.tc_aot, profile, perf.PERF_DIR / name,
                                  iterations, root_a, args.timeout)
            hashes_b = build_root(args.tc_aot, profile, perf.PERF_DIR / name,
                                  iterations, root_b, args.timeout)
            require(hashes_a == hashes_b,
                    f"cross-root artifact mismatch for {profile}/{name}: "
                    f"{hashes_a} != {hashes_b}")

            measured = perf.measure_once(args.tc_aot, qemu_for[profile], profile,
                                         name, iterations,
                                         args.work_dir / profile / name / "measure",
                                         args.timeout)
            expected = calibration["profiles"][profile]["workloads"][name]
            require(measured["dynamic_insns"] == expected["dynamic_insns"],
                    f"dynamic-insn mismatch for {profile}/{name}")
            require(measured["elf_sha256"] == hashes_a["elf"],
                    f"measured ELF differs from B0 artifact for {profile}/{name}")

            entry_a = {"artifacts": hashes_a, "elf": perf.elf_metrics(root_a / "program.elf"),
                       "dynamic_insns": measured["dynamic_insns"],
                       "duplicate_trace_records": measured["duplicate_trace_records"]}
            entry_b = {"artifacts": hashes_b, "elf": perf.elf_metrics(root_b / "program.elf"),
                       "dynamic_insns": measured["dynamic_insns"],
                       "duplicate_trace_records": measured["duplicate_trace_records"]}
            require(canonical_report(entry_a) == canonical_report(entry_b),
                    f"B0 report mismatch for {profile}/{name}")
            report["profiles"].setdefault(profile, {})[name] = entry_a

    validate_b0_report(report)
    report_bytes = canonical_report(report)
    require(canonical_report(json.loads(report_bytes)) == report_bytes,
            "B0 report serialization is not deterministic")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(report_bytes)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--clang", required=True)
    parser.add_argument("--llvm-ar", required=True)
    parser.add_argument("--lld", required=True)
    parser.add_argument("--gdb", required=True)
    parser.add_argument("--qemu-aarch64", required=True)
    parser.add_argument("--qemu-arm", required=True)
    parser.add_argument("--qemu-riscv", required=True)
    parser.add_argument("--calibration", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args(argv)
    try:
        report = collect(args)
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        print(f"backend-efficiency B0: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, "kind": report["kind"],
                      "profiles": len(report["profiles"]),
                      "workloads": sum(len(items) for items in report["profiles"].values()),
                      "output": str(args.output)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
