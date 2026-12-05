#!/usr/bin/env python3
"""Collect deterministic 0.0.49 B1/B2/B3/Bf stage reports against frozen B0."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/tools"))
import backend_efficiency_b0 as b0  # noqa: E402
import backend_efficiency_perf as perf  # noqa: E402

STAGES = {
    "B1": {"struct_field.tc": 15, "struct_copy.tc": 12},
    "B2": {"call_leaf.tc": 10, "call_nested.tc": 6},
    "B3": {"float_normal_f32.tc": 20, "float_normal_f64.tc": 20},
    "Bf": {"struct_field.tc": 15, "struct_copy.tc": 12,
           "call_leaf.tc": 10, "call_nested.tc": 6,
           "float_normal_f32.tc": 20, "float_normal_f64.tc": 20},
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def stage_kind(stage: str) -> str:
    return "M4-Bf" if stage == "Bf" else f"M{stage[1]}-{stage}"


def applicable(stage: str, profile: str, name: str) -> bool:
    return name in STAGES[stage] and not (
        stage in ("B3", "Bf") and name == "float_normal_f64.tc" and
        profile == "arm32-baremetal")


def canonical_report(value: dict) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")


def provenance(tc_aot: Path, tools: dict[str, str], baseline: Path,
               calibration: Path) -> dict:
    tracked = perf.git_output("ls-files", "src", "CMakeLists.txt").splitlines()
    untracked = perf.git_output("ls-files", "--others", "--exclude-standard", "src").splitlines()
    source_paths = [ROOT / item for item in tracked + untracked if (ROOT / item).is_file()]
    fixture_paths = [path for path in perf.FIXTURES.rglob("*")
                     if path.is_file() and path.name not in
                     {"b0.json", "calibration.json", "manifest.json"}]
    return {
        "baseline_report_sha256": perf.sha256_file(baseline),
        "calibration_sha256": perf.sha256_file(calibration),
        "head_commit": perf.git_output("rev-parse", "HEAD"),
        "product_source_sha256": perf.tree_hash(source_paths),
        "fixture_sha256": perf.tree_hash(fixture_paths),
        "tc_aot_sha256": perf.sha256_file(tc_aot),
        "stage_script_sha256": perf.sha256_file(Path(__file__).resolve()),
        "measurement_script_sha256": perf.sha256_file(ROOT / "tests/tools/backend_efficiency_perf.py"),
        "tools": {name: {"path": path, "version": perf.version(path)}
                  for name, path in sorted(tools.items())},
        "qemu_args": "-accel tcg,one-insn-per-tb=on -d exec -D <log>",
        "environment": {"LC_ALL": "C", "LANG": "C", "TZ": "UTC"},
    }


def validate_stage_report(report: dict, stage: str) -> None:
    require(isinstance(report, dict), "stage report must be an object")
    require(report.get("schema") == 1 and report.get("kind") == stage_kind(stage),
            "invalid stage report schema/kind")
    require(isinstance(report.get("provenance"), dict), "missing stage provenance")
    profiles = report.get("profiles")
    require(isinstance(profiles, dict) and set(profiles) == set(perf.PROFILES),
            "stage profiles do not match the four-profile matrix")
    for profile, workloads in profiles.items():
        expected = {name for name in STAGES[stage] if applicable(stage, profile, name)}
        require(isinstance(workloads, dict) and
                set(workloads) == expected | {"startup_dynamic_insns", "startup_repeats"},
                f"{profile}: stage workload set mismatch")
        require(type(workloads.get("startup_dynamic_insns")) is int and
                workloads["startup_dynamic_insns"] > 0,
                f"{profile}: invalid startup count")
        require(workloads.get("startup_repeats") ==
                [workloads["startup_dynamic_insns"]] * 3,
                f"{profile}: invalid startup repeats")
        for name in expected:
            entry = workloads[name]
            require(isinstance(entry, dict), f"{profile}/{name}: invalid stage entry")
            require(type(entry.get("baseline_dynamic_insns")) is int and
                    entry["baseline_dynamic_insns"] > 0,
                    f"{profile}/{name}: invalid baseline count")
            require(type(entry.get("dynamic_insns")) is int and entry["dynamic_insns"] > 0,
                    f"{profile}/{name}: invalid stage count")
            repeats = entry.get("repeats")
            require(isinstance(repeats, list) and len(repeats) == 3 and
                    all(type(item) is int and item > 0 for item in repeats),
                    f"{profile}/{name}: exactly three positive repeats are required")
            require(len(set(repeats)) == 1 and repeats[0] == entry["dynamic_insns"],
                    f"{profile}/{name}: repeated counts differ")
            baseline_startup = report.get("baseline_startup_dynamic_insns", {}).get(profile)
            require(type(baseline_startup) is int and baseline_startup > 0,
                    f"{profile}: missing baseline startup count")
            require(100 * baseline_startup <= entry["baseline_dynamic_insns"],
                    f"{profile}/{name}: baseline startup ratio exceeds 1%")
            require(100 * (entry["baseline_dynamic_insns"] - entry["dynamic_insns"]) >=
                    STAGES[stage][name] * entry["baseline_dynamic_insns"],
                    f"{profile}/{name}: dynamic-insn threshold failed")
            artifacts = entry.get("artifacts")
            require(isinstance(artifacts, dict) and set(artifacts) == set(b0.ARTIFACTS) and
                    all(b0.valid_digest(value) for value in artifacts.values()),
                    f"{profile}/{name}: invalid artifact digest set")
            elf = entry.get("elf")
            baseline_elf = entry.get("baseline_elf")
            require(isinstance(elf, dict) and isinstance(baseline_elf, dict),
                    f"{profile}/{name}: missing ELF metrics")
            for metric in ("text_bytes", "file_bytes"):
                current_value = elf.get(metric)
                baseline_value = baseline_elf.get(metric)
                require(type(current_value) is int and current_value >= 0 and
                        type(baseline_value) is int and baseline_value >= 0,
                        f"{profile}/{name}: invalid {metric}")
                require(100 * (current_value - baseline_value) <=
                        3 * max(baseline_value, 4096),
                        f"{profile}/{name}: {metric} regression exceeds 3%")
            require(elf.get("elf_sha256") == artifacts.get("elf"),
                    f"{profile}/{name}: measured ELF digest mismatch")


def collect(args: argparse.Namespace) -> dict:
    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    b0.validate_b0_report(baseline)
    calibration = json.loads(args.calibration.read_text(encoding="utf-8"))
    require(calibration.get("kind") == "M0a-calibration", "invalid calibration report")
    tools = {"clang": args.clang, "llvm-ar": args.llvm_ar, "ld.lld": args.lld,
             "gdb": args.gdb, "qemu-system-aarch64": args.qemu_aarch64,
             "qemu-system-arm": args.qemu_arm,
             "qemu-system-riscv32": args.qemu_riscv}
    qemu_for = {"aarch64-linux-user": args.qemu_aarch64,
                "aarch64-baremetal": args.qemu_aarch64,
                "arm32-baremetal": args.qemu_arm,
                "riscv32-baremetal": args.qemu_riscv}
    report = {"schema": 1, "kind": stage_kind(args.stage),
              "provenance": provenance(args.tc_aot, tools, args.baseline, args.calibration),
              "baseline_startup_dynamic_insns": {
                  profile: baseline["profiles"][profile]["empty.tc"]["dynamic_insns"]
                  for profile in perf.PROFILES},
              "profiles": {}}
    for profile in perf.PROFILES:
        print(f"{args.stage} {profile}", file=sys.stderr)
        profile_dir = args.work_dir / profile
        empty_iterations = calibration["profiles"][profile]["workloads"]["empty.tc"]["iterations"]
        empty = [perf.measure_once(args.tc_aot, qemu_for[profile], profile, "empty.tc",
                                   empty_iterations, profile_dir / f"empty-{index}",
                                   args.timeout) for index in range(3)]
        require(len({item["dynamic_insns"] for item in empty}) == 1,
                f"{profile}: repeated empty counts differ")
        workloads = {"startup_dynamic_insns": empty[0]["dynamic_insns"],
                     "startup_repeats": [item["dynamic_insns"] for item in empty]}
        for name in STAGES[args.stage]:
            if not applicable(args.stage, profile, name):
                continue
            iterations = calibration["profiles"][profile]["workloads"][name]["iterations"]
            root_a = profile_dir / name / "root-a"
            root_b = profile_dir / name / "root-b"
            hashes_a = b0.build_root(args.tc_aot, profile, perf.PERF_DIR / name,
                                     iterations, root_a, args.timeout)
            hashes_b = b0.build_root(args.tc_aot, profile, perf.PERF_DIR / name,
                                     iterations, root_b, args.timeout)
            require(hashes_a == hashes_b, f"{profile}/{name}: cross-root artifacts differ")
            repeats = [perf.measure_once(args.tc_aot, qemu_for[profile], profile, name,
                                         iterations, profile_dir / name / f"measure-{index}",
                                         args.timeout) for index in range(3)]
            counts = [item["dynamic_insns"] for item in repeats]
            require(len(set(counts)) == 1, f"{profile}/{name}: repeated counts differ: {counts}")
            require(all(item["elf_sha256"] == hashes_a["elf"] for item in repeats),
                    f"{profile}/{name}: measured ELF differs from cross-root artifact")
            baseline_entry = baseline["profiles"][profile][name]
            workloads[name] = {
                "baseline_dynamic_insns": baseline_entry["dynamic_insns"],
                "dynamic_insns": counts[0], "repeats": counts,
                "baseline_elf": baseline_entry["elf"],
                "elf": perf.elf_metrics(root_a / "program.elf"),
                "artifacts": hashes_a,
                "trace_gz_sha256": [item["trace_gz_sha256"] for item in repeats],
                "duplicate_trace_records": [item["duplicate_trace_records"] for item in repeats],
            }
        report["profiles"][profile] = workloads
    validate_stage_report(report, args.stage)
    encoded = canonical_report(report)
    require(canonical_report(json.loads(encoded)) == encoded,
            "stage report serialization is not deterministic")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(encoded)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--stage", choices=tuple(STAGES), required=True)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--clang", required=True)
    parser.add_argument("--llvm-ar", required=True)
    parser.add_argument("--lld", required=True)
    parser.add_argument("--gdb", required=True)
    parser.add_argument("--qemu-aarch64", required=True)
    parser.add_argument("--qemu-arm", required=True)
    parser.add_argument("--qemu-riscv", required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--calibration", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args(argv)
    try:
        report = collect(args)
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        print(f"backend-efficiency {args.stage}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, "kind": report["kind"],
                      "profiles": len(report["profiles"]),
                      "output": str(args.output)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
