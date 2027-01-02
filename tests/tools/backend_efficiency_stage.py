#!/usr/bin/env python3
"""Collect deterministic 0.0.49 B1/B2/B3/Bf stage reports against B0."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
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


def stage_workloads(stage: str, profile: str) -> set[str]:
    return {"empty.tc"} | {name for name in STAGES[stage]
                           if applicable(stage, profile, name)}


def calibration_environment_matches(calibration: dict,
                                    args: argparse.Namespace) -> bool:
    recorded = calibration["provenance"]
    if not all(recorded["tools"][name]["version"] == current["version"]
               for name, current in perf.tool_records(args).items()):
        return False
    if recorded.get("measurement_script_sha256") != perf.sha256_file(
            ROOT / "tests/tools/backend_efficiency_perf.py"):
        return False
    fixture_paths = [path for path in perf.FIXTURES.rglob("*")
                     if path.is_file() and path.name not in
                     {"b0.json", "calibration.json", "manifest.json"}]
    return recorded.get("fixture_sha256") == perf.tree_hash(fixture_paths)


def validate_environment_baseline_report(report: dict, stage: str,
                                         calibration_path: Path,
                                         calibration: dict,
                                         expected_commit: str | None = None) -> None:
    require(isinstance(report, dict) and report.get("schema") == 1 and
            report.get("kind") == "M0b-B0-environment",
            "invalid environment B0 report")
    require(report.get("iteration_policy") ==
            "frozen-minimum/current-environment",
            "invalid environment B0 iteration policy")
    require(valid_commit(report.get("baseline_commit")),
            "invalid environment B0 baseline commit")
    if expected_commit is not None:
        require(report.get("baseline_commit") == expected_commit,
                "environment B0 baseline commit mismatch")
    require(report.get("stage") == stage, "environment B0 stage mismatch")
    require(report.get("baseline_tag") == calibration["provenance"]["baseline_tag"],
            "environment B0 baseline tag mismatch")
    require(report.get("baseline_tag_commit") ==
            calibration["provenance"]["baseline_commit"],
            "environment B0 baseline tag commit mismatch")
    require(b0.valid_digest(report.get("fixture_sha256")),
            "invalid environment B0 fixture digest")
    require(report.get("measurement_script_sha256") ==
            perf.sha256_file(ROOT / "tests/tools/backend_efficiency_perf.py"),
            "environment B0 measurement script digest mismatch")
    require(report.get("stage_script_sha256") ==
            perf.sha256_file(Path(__file__).resolve()),
            "environment B0 stage script digest mismatch")
    require(report.get("qemu_args") ==
            "-accel tcg,one-insn-per-tb=on -d exec -D <log>",
            "invalid environment B0 QEMU arguments")
    require(report.get("environment") ==
            {"LC_ALL": "C", "LANG": "C", "TZ": "UTC"},
            "invalid environment B0 environment")
    require(report.get("calibration_sha256") == perf.sha256_file(calibration_path),
            "environment B0 calibration digest mismatch")
    require(report.get("calibration_provenance") == calibration.get("provenance"),
            "environment B0 calibration provenance mismatch")
    tools = report.get("tools")
    required_tools = {"clang", "llvm-ar", "ld.lld", "gdb",
                      "qemu-system-aarch64", "qemu-system-arm", "qemu-system-riscv32"}
    require(isinstance(tools, dict) and required_tools <= set(tools),
            "incomplete environment B0 tool set")
    for name in sorted(required_tools):
        tool = tools[name]
        require(isinstance(tool, dict) and
                isinstance(tool.get("path"), str) and tool["path"] and
                isinstance(tool.get("version"), str) and tool["version"],
                f"invalid environment B0 tool {name}")
    profiles = report.get("profiles")
    require(isinstance(profiles, dict) and set(profiles) == set(perf.PROFILES),
            "environment B0 profiles do not match the four-profile matrix")
    for profile, workloads in profiles.items():
        expected = stage_workloads(stage, profile)
        require(isinstance(workloads, dict) and set(workloads) == expected,
                f"{profile}: environment B0 workload set mismatch")
        empty = workloads["empty.tc"]
        require(isinstance(empty, dict) and
                type(empty.get("dynamic_insns")) is int and empty["dynamic_insns"] > 0,
                f"{profile}: invalid environment B0 startup count")
        expected_class = 32 if profile in ("arm32-baremetal", "riscv32-baremetal") else 64
        for name, entry in workloads.items():
            require(isinstance(entry, dict) and
                    type(entry.get("dynamic_insns")) is int and entry["dynamic_insns"] > 0 and
                    type(entry.get("duplicate_trace_records")) is int and
                    entry["duplicate_trace_records"] >= 0,
                    f"{profile}/{name}: invalid environment B0 measurement")
            iterations = entry.get("iterations")
            frozen_iterations = calibration["profiles"][profile]["workloads"][name]["iterations"]
            require(type(iterations) is int and iterations >= frozen_iterations,
                    f"{profile}/{name}: environment iterations fell below frozen calibration")
            elf = entry.get("elf")
            require(isinstance(elf, dict) and elf.get("elf_class") == expected_class and
                    b0.valid_digest(elf.get("elf_sha256")) and
                    type(elf.get("text_bytes")) is int and elf["text_bytes"] >= 0 and
                    type(elf.get("file_bytes")) is int and elf["file_bytes"] >= 0,
                    f"{profile}/{name}: invalid environment B0 ELF metrics")
            if name != "empty.tc":
                require(100 * empty["dynamic_insns"] <= entry["dynamic_insns"],
                        f"{profile}/{name}: environment B0 startup ratio exceeds 1%")


def canonical_report(value: dict) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")


def valid_commit(value: object) -> bool:
    return (isinstance(value, str) and len(value) == 40 and
            all(character in "0123456789abcdef" for character in value))


def validate_provenance(value: object) -> None:
    require(isinstance(value, dict), "missing stage provenance")
    for field in ("baseline_report_sha256", "calibration_sha256",
                  "product_source_sha256", "fixture_sha256", "tc_aot_sha256",
                  "stage_script_sha256", "measurement_script_sha256"):
        require(b0.valid_digest(value.get(field)), f"invalid provenance {field}")
    require(valid_commit(value.get("head_commit")), "invalid provenance head commit")
    require(value.get("qemu_args") ==
            "-accel tcg,one-insn-per-tb=on -d exec -D <log>",
            "invalid provenance QEMU arguments")
    environment = value.get("environment")
    require(isinstance(environment, dict) and
            environment.get("LC_ALL") == "C" and
            environment.get("LANG") == "C" and
            environment.get("TZ") == "UTC",
            "invalid provenance environment")
    tools = value.get("tools")
    required_tools = {"clang", "llvm-ar", "ld.lld", "gdb",
                      "qemu-system-aarch64", "qemu-system-arm",
                      "qemu-system-riscv32"}
    require(isinstance(tools, dict) and required_tools <= set(tools),
            "incomplete provenance tool set")
    for name in sorted(required_tools):
        tool = tools[name]
        require(isinstance(tool, dict) and
                isinstance(tool.get("path"), str) and tool["path"] and
                isinstance(tool.get("version"), str) and tool["version"],
                f"invalid provenance tool {name}")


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


def validate_stage_report(report: dict, stage: str,
                          expected_profiles: set[str] | None = None) -> None:
    if expected_profiles is None:
        expected_profiles = set(perf.PROFILES)
    require(isinstance(report, dict), "stage report must be an object")
    require(report.get("schema") == 1 and report.get("kind") == stage_kind(stage),
            "invalid stage report schema/kind")
    validate_provenance(report.get("provenance"))
    baseline_startup = report.get("baseline_startup_dynamic_insns")
    require(isinstance(baseline_startup, dict) and
            set(baseline_startup) == set(perf.PROFILES) and
            all(type(value) is int and value > 0
                for value in baseline_startup.values()),
            "invalid baseline startup counts")
    profiles = report.get("profiles")
    require(isinstance(profiles, dict) and set(profiles) == expected_profiles,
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
            trace_digests = entry.get("trace_gz_sha256")
            require(isinstance(trace_digests, list) and len(trace_digests) == 3 and
                    all(b0.valid_digest(value) for value in trace_digests),
                    f"{profile}/{name}: invalid trace digest set")
            duplicate_records = entry.get("duplicate_trace_records")
            require(isinstance(duplicate_records, list) and len(duplicate_records) == 3 and
                    all(type(value) is int and value >= 0
                        for value in duplicate_records),
                    f"{profile}/{name}: invalid duplicate trace record counts")
            elf = entry.get("elf")
            baseline_elf = entry.get("baseline_elf")
            require(isinstance(elf, dict) and isinstance(baseline_elf, dict),
                    f"{profile}/{name}: missing ELF metrics")
            expected_elf_class = 32 if profile in ("arm32-baremetal", "riscv32-baremetal") else 64
            require(elf.get("elf_class") == expected_elf_class and
                    baseline_elf.get("elf_class") == expected_elf_class,
                    f"{profile}/{name}: ELF class differs from profile")
            require(b0.valid_digest(baseline_elf.get("elf_sha256")),
                    f"{profile}/{name}: invalid baseline ELF digest")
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


def combine_profile_reports(reports: list[dict], stage: str) -> dict:
    by_profile: dict[str, dict] = {}
    first = None
    for report in reports:
        require(isinstance(report, dict), "profile report must be an object")
        profiles = report.get("profiles")
        require(isinstance(profiles, dict) and len(profiles) == 1,
                "profile report must contain exactly one profile")
        profile = next(iter(profiles))
        require(profile in perf.PROFILES and profile not in by_profile,
                f"invalid or duplicate profile report: {profile}")
        if first is None:
            first = report
        else:
            require(report.get("provenance") == first.get("provenance"),
                    "profile report provenance mismatch")
            require(report.get("baseline_startup_dynamic_insns") ==
                    first.get("baseline_startup_dynamic_insns"),
                    "profile report baseline startup mismatch")
        by_profile[profile] = profiles[profile]
    require(first is not None and set(by_profile) == set(perf.PROFILES),
            "profile reports do not cover the four-profile matrix")
    combined = dict(first)
    combined["profiles"] = {profile: by_profile[profile] for profile in perf.PROFILES}
    return combined


def write_report(path: Path, report: dict) -> None:
    encoded = canonical_report(report)
    require(canonical_report(json.loads(encoded)) == encoded,
            "stage report serialization is not deterministic")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encoded)


def build_environment_baseline(args: argparse.Namespace,
                               calibration: dict) -> tuple[Path, Path]:
    frozen_baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    expected_commit = frozen_baseline["provenance"]["head_commit"]
    require(frozen_baseline["provenance"]["baseline_commit"] ==
            calibration["provenance"]["baseline_commit"],
            "environment B0 baseline tag does not match calibration")
    baseline_ref = getattr(args, "baseline_ref", None) or expected_commit
    baseline_commit = perf.git_output("rev-parse", f"{baseline_ref}^{{}}")
    require(baseline_commit == expected_commit,
            "environment B0 baseline commit does not match frozen B0")
    tools = perf.tool_records(args)
    identity = {
        "baseline_commit": baseline_commit,
        "tools": tools,
        "measurement_script_sha256": perf.sha256_file(
            ROOT / "tests/tools/backend_efficiency_perf.py"),
        "stage_script_sha256": perf.sha256_file(Path(__file__).resolve()),
    }
    key = hashlib.sha256(canonical_report(identity)).hexdigest()[:24]
    root = args.work_dir / "environment-baseline" / key
    marker = root / "complete.json"
    tc_aot = root / "build/src/driver/tc-aot"
    if marker.is_file() and tc_aot.is_file():
        return tc_aot, root
    if root.exists():
        shutil.rmtree(root)
    source = root / "source"
    source.mkdir(parents=True)
    archive = perf.run(["git", "archive", "--format=tar", baseline_ref],
                       cwd=ROOT, timeout=60).stdout
    perf.run(["tar", "-xf", "-", "-C", str(source)], cwd=ROOT,
             input_bytes=archive, timeout=60)
    cmake = getattr(args, "cmake", "cmake")
    configure = [cmake, "-S", str(source), "-B", str(root / "build"),
                 f"-DCMAKE_C_COMPILER={args.clang}",
                 "-DTC_ENABLE_AOT_TESTS=OFF",
                 f"-DTC_TARGET_CLANG={args.clang}",
                 f"-DTC_LLVM_ARCHIVER={args.llvm_ar}",
                 f"-DTC_AARCH64_LINKER={args.lld}",
                 f"-DTC_LLD={args.lld}"]
    perf.run(configure, cwd=ROOT, timeout=180)
    perf.run([cmake, "--build", str(root / "build"), "--target", "tc-aot",
              "-j", str(getattr(args, "jobs", 4))], cwd=ROOT, timeout=900)
    require(tc_aot.is_file(), "environment B0 build did not publish tc-aot")
    marker.write_text(json.dumps(identity, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")
    return tc_aot, root


def measure_environment_workload(args: argparse.Namespace, tc_aot: Path,
                                 qemu: str, profile: str, name: str,
                                 frozen_iterations: int, empty_count: int,
                                 work: Path) -> tuple[int, dict]:
    target = max(perf.TARGET_INSNS, 100 * empty_count)
    one = perf.measure_once(tc_aot, qemu, profile, name, 1,
                            work / "calibrate-1", args.timeout)
    shutil.rmtree(work / "calibrate-1")
    slope = one["dynamic_insns"] - empty_count
    require(slope > 0, f"{profile}/{name}: environment slope is not positive")
    iterations = max(frozen_iterations, (target + slope - 1) // slope)
    cache = {1: one}

    def count(value: int) -> dict:
        if value not in cache:
            measured = perf.measure_once(
                tc_aot, qemu, profile, name, value,
                work / f"calibrate-{value}", args.timeout)
            shutil.rmtree(work / f"calibrate-{value}")
            cache[value] = measured
        return cache[value]

    current = count(iterations)
    while current["dynamic_insns"] < target or \
            100 * empty_count > current["dynamic_insns"]:
        if current["dynamic_insns"] < target:
            iterations += max(
                1, (target - current["dynamic_insns"] + slope - 1) // slope)
        else:
            iterations += 1
        current = count(iterations)
    return iterations, current


def collect_environment_baseline(args: argparse.Namespace,
                                 calibration: dict) -> tuple[Path, dict]:
    tc_aot, root = build_environment_baseline(args, calibration)
    qemu_for = {"aarch64-linux-user": args.qemu_aarch64,
                "aarch64-baremetal": args.qemu_aarch64,
                "arm32-baremetal": args.qemu_arm,
                "riscv32-baremetal": args.qemu_riscv}
    fixture_paths = [path for path in perf.PERF_DIR.rglob("*") if path.is_file()]
    frozen_baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    output = args.work_dir / "environment-b0.json"
    measurement_sha256 = perf.sha256_file(ROOT / "tests/tools/backend_efficiency_perf.py")
    stage_sha256 = perf.sha256_file(Path(__file__).resolve())
    if output.is_file():
        cached = json.loads(output.read_text(encoding="utf-8"))
        try:
            validate_environment_baseline_report(
                cached, args.stage, args.calibration, calibration,
                frozen_baseline["provenance"]["head_commit"])
        except (RuntimeError, OSError, ValueError, KeyError):
            cached = None
        if (cached is not None and cached.get("tools") == perf.tool_records(args) and
                cached.get("stage") == args.stage and
                cached.get("measurement_script_sha256") == measurement_sha256 and
                cached.get("stage_script_sha256") == stage_sha256 and
                cached.get("fixture_sha256") == perf.tree_hash(fixture_paths)):
            return output, cached
    report = {
        "schema": 1,
        "kind": "M0b-B0-environment",
        "baseline_tag": frozen_baseline["provenance"]["baseline_tag"],
        "baseline_commit": frozen_baseline["provenance"]["head_commit"],
        "baseline_tag_commit": calibration["provenance"]["baseline_commit"],
        "calibration_sha256": perf.sha256_file(args.calibration),
        "calibration_provenance": calibration["provenance"],
        "fixture_sha256": perf.tree_hash(fixture_paths),
        "measurement_script_sha256": measurement_sha256,
        "stage_script_sha256": stage_sha256,
        "iteration_policy": "frozen-minimum/current-environment",
        "tools": perf.tool_records(args),
        "qemu_args": "-accel tcg,one-insn-per-tb=on -d exec -D <log>",
        "environment": {"LC_ALL": "C", "LANG": "C", "TZ": "UTC"},
        "stage": args.stage,
        "profiles": {},
    }
    for profile in perf.PROFILES:
        print(f"environment B0 {profile}", file=sys.stderr)
        workloads = {}
        names = ["empty.tc"] + [name for name in STAGES[args.stage]
                                if applicable(args.stage, profile, name)]
        empty_iterations = calibration["profiles"][profile]["workloads"]["empty.tc"]["iterations"]
        empty_work = root / "measure" / profile / "empty.tc"
        empty = perf.measure_once(tc_aot, qemu_for[profile], profile, "empty.tc",
                                  empty_iterations, empty_work, args.timeout)
        workloads["empty.tc"] = {
            "iterations": empty_iterations,
            "dynamic_insns": empty["dynamic_insns"],
            "duplicate_trace_records": empty["duplicate_trace_records"],
            "elf": {key: empty[key] for key in
                    ("elf_class", "elf_sha256", "file_bytes", "text_bytes")},
        }
        shutil.rmtree(empty_work)
        for name in names[1:]:
            frozen_iterations = calibration["profiles"][profile]["workloads"][name]["iterations"]
            work = root / "measure" / profile / name
            iterations, measured = measure_environment_workload(
                args, tc_aot, qemu_for[profile], profile, name,
                frozen_iterations, empty["dynamic_insns"], work)
            workloads[name] = {
                "iterations": iterations,
                "dynamic_insns": measured["dynamic_insns"],
                "duplicate_trace_records": measured["duplicate_trace_records"],
                "elf": {key: measured[key] for key in
                        ("elf_class", "elf_sha256", "file_bytes", "text_bytes")},
            }
            shutil.rmtree(work)
        report["profiles"][profile] = workloads
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(canonical_report(report))
    validate_environment_baseline_report(
        report, args.stage, args.calibration, calibration,
        frozen_baseline["provenance"]["head_commit"])
    return output, report


def validate_measurement_inputs(args: argparse.Namespace) -> tuple[dict, dict, Path]:
    baseline_path = args.baseline
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    b0.validate_b0_report(baseline)
    perf.check_calibration(args.calibration, args, require_toolchain=False)
    calibration = json.loads(args.calibration.read_text(encoding="utf-8"))
    require(calibration.get("kind") == "M0a-calibration", "invalid calibration report")
    require(baseline.get("calibration_sha256") == perf.sha256_file(args.calibration),
            "B0 calibration digest mismatch")
    require(baseline.get("calibration_provenance") == calibration.get("provenance"),
            "B0 calibration provenance mismatch")
    if (not getattr(args, "force_environment_baseline", False) and
            calibration_environment_matches(calibration, args)):
        return baseline, calibration, baseline_path
    baseline_path, baseline = collect_environment_baseline(args, calibration)
    return baseline, calibration, baseline_path


def load_shared_baseline(args: argparse.Namespace) -> tuple[dict, dict, Path]:
    if args.shared_baseline is None:
        return validate_measurement_inputs(args)
    baseline_path = args.shared_baseline
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    calibration = json.loads(args.calibration.read_text(encoding="utf-8"))
    require(calibration.get("kind") == "M0a-calibration", "invalid calibration report")
    if baseline.get("kind") == "M0b-B0-environment":
        frozen = json.loads(args.baseline.read_text(encoding="utf-8"))
        validate_environment_baseline_report(
            baseline, args.stage, args.calibration, calibration,
            frozen["provenance"]["head_commit"])
    else:
        b0.validate_b0_report(baseline)
        perf.check_calibration(args.calibration, args, require_toolchain=False)
        require(baseline.get("calibration_sha256") == perf.sha256_file(args.calibration),
                "B0 calibration digest mismatch")
        require(baseline.get("calibration_provenance") == calibration.get("provenance"),
                "B0 calibration provenance mismatch")
    return baseline, calibration, baseline_path


def prepare_baseline(args: argparse.Namespace) -> dict:
    baseline, _calibration, baseline_path = validate_measurement_inputs(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(baseline_path.read_bytes())
    return baseline


def measure_profile(args: argparse.Namespace, profile: str, baseline: dict,
                    calibration: dict, qemu_for: dict[str, str]) -> tuple[str, dict]:
    print(f"{args.stage} {profile}", file=sys.stderr)
    profile_dir = args.work_dir / profile
    empty_iterations = baseline["profiles"][profile]["empty.tc"].get(
        "iterations",
        calibration["profiles"][profile]["workloads"]["empty.tc"]["iterations"])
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
        iterations = baseline["profiles"][profile][name].get(
            "iterations",
            calibration["profiles"][profile]["workloads"][name]["iterations"])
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
    return profile, workloads


def collect(args: argparse.Namespace) -> dict:
    baseline, calibration, baseline_path = load_shared_baseline(args)
    tools = {"clang": args.clang, "llvm-ar": args.llvm_ar, "ld.lld": args.lld,
             "gdb": args.gdb, "qemu-system-aarch64": args.qemu_aarch64,
             "qemu-system-arm": args.qemu_arm,
             "qemu-system-riscv32": args.qemu_riscv}
    qemu_for = {"aarch64-linux-user": args.qemu_aarch64,
                "aarch64-baremetal": args.qemu_aarch64,
                "arm32-baremetal": args.qemu_arm,
                "riscv32-baremetal": args.qemu_riscv}
    report = {"schema": 1, "kind": stage_kind(args.stage),
              "provenance": provenance(args.tc_aot, tools, baseline_path, args.calibration),
              "baseline_startup_dynamic_insns": {
                  profile: baseline["profiles"][profile]["empty.tc"]["dynamic_insns"]
                  for profile in perf.PROFILES},
              "profiles": {}}
    profiles = [args.profile] if args.profile is not None else list(perf.PROFILES)
    results = perf.run_ordered(
        profiles,
        lambda profile: measure_profile(args, profile, baseline, calibration, qemu_for),
        args.jobs)
    for profile, workloads in results:
        report["profiles"][profile] = workloads
    validate_stage_report(report, args.stage, set(profiles))
    write_report(args.output, report)
    return report


def aggregate(args: argparse.Namespace) -> dict:
    if args.partial_dir is None:
        raise RuntimeError("--aggregate requires --partial-dir")
    reports = []
    for profile in perf.PROFILES:
        path = args.partial_dir / f"{profile}.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        validate_stage_report(report, args.stage, {profile})
        reports.append(report)
    report = combine_profile_reports(reports, args.stage)
    validate_stage_report(report, args.stage)
    write_report(args.output, report)
    return report


def selftest() -> int:
    reports = []
    provenance = {"selftest": True}
    startup = {profile: 1 for profile in perf.PROFILES}
    for profile in perf.PROFILES:
        reports.append({"provenance": provenance,
                        "baseline_startup_dynamic_insns": startup,
                        "profiles": {profile: {}}})
    combined = combine_profile_reports(reports, "Bf")
    require(set(combined["profiles"]) == set(perf.PROFILES),
            "selftest failed to combine profile reports")
    invalid_cases = [
        reports[:-1],
        [*reports, reports[0]],
        [dict(reports[0], provenance={"different": True}), *reports[1:]],
    ]
    for invalid in invalid_cases:
        try:
            combine_profile_reports(invalid, "Bf")
        except RuntimeError:
            pass
        else:
            raise AssertionError("invalid profile aggregate was accepted")
    print("backend-efficiency stage: profile aggregation checks passed")
    return 0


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
    parser.add_argument("--baseline-ref")
    parser.add_argument("--cmake", default="cmake")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--force-environment-baseline", action="store_true")
    parser.add_argument("--profile", choices=perf.PROFILES)
    parser.add_argument("--partial-dir", type=Path)
    parser.add_argument("--shared-baseline", type=Path)
    parser.add_argument("--prepare-baseline", action="store_true")
    parser.add_argument("--aggregate", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            return selftest()
        if args.prepare_baseline:
            if args.aggregate or args.profile is not None:
                raise RuntimeError(
                    "--prepare-baseline cannot be combined with --aggregate or --profile")
            report = prepare_baseline(args)
            print(json.dumps({"ok": True, "kind": report.get("kind"),
                              "output": str(args.output)}, sort_keys=True))
            return 0
        if args.aggregate:
            if args.profile is not None:
                raise RuntimeError("--aggregate cannot be combined with --profile")
            report = aggregate(args)
        else:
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
