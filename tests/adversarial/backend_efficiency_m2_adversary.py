#!/usr/bin/env python3
"""Adversarial 0.0.49 M2 frame/call evidence and trap-priority checks."""

from __future__ import annotations

import argparse
import copy
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


stage = load("be_stage_m2_adv", ROOT / "tests/tools/backend_efficiency_stage.py")
m1 = load("be_m1_m2_adv", ROOT / "tests/tools/backend_efficiency_m1.py")
perf = load("be_perf_m2_adv", ROOT / "tests/tools/backend_efficiency_perf.py")

CHECKS = 0
FAILS: list[str] = []
# Frozen profile depths from src/runtime/rt_config.h.
DEPTHS = {
    "aarch64-linux-user": 512,
    "aarch64-baremetal": 256,
    "arm32-baremetal": 32,
    "riscv32-baremetal": 64,
}


def check(condition: bool, message: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        FAILS.append(message)


def rejects(label: str, callback) -> None:
    try:
        callback()
    except (ValueError, RuntimeError):
        check(True, label)
    except Exception as exc:  # noqa: BLE001 - adversary reports unexpected failures
        check(False, f"{label}: unexpected {type(exc).__name__}: {exc}")
    else:
        check(False, f"{label}: mutation was accepted")


def valid_provenance() -> dict:
    tools = {name: {"path": f"/tools/{name}", "version": "test"}
             for name in ("clang", "llvm-ar", "ld.lld", "gdb",
                          "qemu-system-aarch64", "qemu-system-arm",
                          "qemu-system-riscv32")}
    return {
        "baseline_report_sha256": "0" * 64,
        "calibration_sha256": "0" * 64,
        "product_source_sha256": "0" * 64,
        "fixture_sha256": "0" * 64,
        "tc_aot_sha256": "0" * 64,
        "stage_script_sha256": "0" * 64,
        "measurement_script_sha256": "0" * 64,
        "head_commit": "0" * 40,
        "qemu_args": "-accel tcg,one-insn-per-tb=on -d exec -D <log>",
        "environment": {"LC_ALL": "C", "LANG": "C", "TZ": "UTC"},
        "tools": tools,
    }


def valid_b2() -> dict:
    profiles = {}
    for profile in perf.PROFILES:
        workloads = {"startup_dynamic_insns": 1_000,
                     "startup_repeats": [1_000, 1_000, 1_000]}
        for name in stage.STAGES["B2"]:
            count = 800_000 if name == "call_leaf.tc" else 700_000
            elf_class = 32 if profile in ("arm32-baremetal", "riscv32-baremetal") else 64
            workloads[name] = {
                "baseline_dynamic_insns": 1_000_000,
                "dynamic_insns": count,
                "repeats": [count, count, count],
                "baseline_elf": {"text_bytes": 10_000, "file_bytes": 20_000,
                                 "elf_class": elf_class, "elf_sha256": "0" * 64},
                "elf": {"text_bytes": 10_000, "file_bytes": 20_000,
                        "elf_class": elf_class, "elf_sha256": "0" * 64},
                "artifacts": {kind: "0" * 64 for kind in stage.b0.ARTIFACTS},
                "trace_gz_sha256": ["0" * 64] * 3,
                "duplicate_trace_records": [0, 0, 0],
            }
        profiles[profile] = workloads
    return {"schema": 1, "kind": "M2-B2", "provenance": valid_provenance(),
            "baseline_startup_dynamic_insns": {p: 1_000 for p in perf.PROFILES},
            "profiles": profiles}


def evidence_checks() -> None:
    report = valid_b2()
    stage.validate_stage_report(report, "B2")
    check(True, "valid B2 report")

    mutations = []
    item = copy.deepcopy(report)
    item["profiles"].pop("arm32-baremetal")
    mutations.append(("B2 missing profile", item))
    item = copy.deepcopy(report)
    item["profiles"]["riscv32-baremetal"]["extra.tc"] = {}
    mutations.append(("B2 extra workload", item))
    item = copy.deepcopy(report)
    item["profiles"]["arm32-baremetal"]["call_leaf.tc"]["repeats"][1] += 1
    mutations.append(("B2 repeat mismatch", item))
    item = copy.deepcopy(report)
    item["profiles"]["aarch64-baremetal"]["call_nested.tc"]["dynamic_insns"] = 950_000
    item["profiles"]["aarch64-baremetal"]["call_nested.tc"]["repeats"] = [950_000] * 3
    mutations.append(("B2 dynamic threshold", item))
    item = copy.deepcopy(report)
    item["profiles"]["aarch64-linux-user"]["call_leaf.tc"]["elf"]["text_bytes"] = 10_400
    mutations.append(("B2 text regression", item))
    item = copy.deepcopy(report)
    item["profiles"]["arm32-baremetal"]["call_nested.tc"]["elf"]["elf_sha256"] = "1" * 64
    mutations.append(("B2 ELF digest mismatch", item))
    item = copy.deepcopy(report)
    item["profiles"]["riscv32-baremetal"]["call_leaf.tc"]["trace_gz_sha256"][0] = "bad"
    mutations.append(("B2 trace digest", item))
    item = copy.deepcopy(report)
    item["profiles"]["riscv32-baremetal"]["call_leaf.tc"]["duplicate_trace_records"][0] = -1
    mutations.append(("B2 duplicate trace count", item))
    item = copy.deepcopy(report)
    item["provenance"]["baseline_report_sha256"] = "bad"
    mutations.append(("B2 provenance digest", item))
    item = copy.deepcopy(report)
    item["provenance"]["qemu_args"] = "-d exec"
    mutations.append(("B2 provenance QEMU arguments", item))
    item = copy.deepcopy(report)
    item["baseline_startup_dynamic_insns"].pop("arm32-baremetal")
    mutations.append(("B2 baseline startup profile", item))
    for label, item in mutations:
        rejects(label, lambda item=item: stage.validate_stage_report(item, "B2"))


def write_probe(work: Path, depth: int, kind: str) -> Path:
    work.mkdir(parents=True, exist_ok=True)
    if kind == "null-indirect":
        call = ("var fp: fnptr<int32, int32> = copy fnptr<int32, int32>, nullptr\n"
                "unsafe then\n"
                "var result: int32 = call_indirect fp, 1\n"
                "_ = return result\n"
                "end\n")
    elif kind == "indirect":
        call = ("var fp: fnptr<int32, int32> = funcaddr Self.id\n"
                "unsafe then\n"
                "var result: int32 = call_indirect fp, 1\n"
                "_ = return result\n"
                "end\n")
    else:
        call = ("var result: int32 = call Self.id, 1\n"
                "_ = return result\n")
    (work / "lib.tc").write_text(
        "#lib\n"
        "public func id(x: int32) int32 then\n"
        "_ = return x\n"
        "end\n"
        "public func down(n: int32) int32 then\n"
        "var zero: int32 = copy int32, 0\n"
        "var stop: bool = eq int32, n, zero\n"
        "_ = br_if stop, done\n"
        "var m: int32 = sub int32, n, 1\n"
        "var r: int32 = call Self.down, m\n"
        "_ = return r\n"
        "label done:\n" + call + "end\n",
        encoding="utf-8")
    source = work / "root.tc"
    source.write_text(
        f"#program\nimport lib\nvar r: int32 = call lib.down, {depth - 1}\n"
        "_ = writeln int32, r\n",
        encoding="utf-8")
    return source


def run_probe(tc_aot: Path, qemu: str, profile: str, work: Path,
              depth: int, kind: str) -> None:
    source = write_probe(work, depth, kind)
    image = m1.build(tc_aot, profile, source, "elf", work)
    check(image.is_file(), f"{profile}/{kind}: ELF was not produced")
    if not image.is_file():
        return
    command, input_bytes, record = perf.qemu_command(qemu, image, profile, work)
    result = m1.run(command, work, input_bytes=input_bytes)
    text = (record.read_text(encoding="utf-8", errors="replace")
            if record is not None else
            result.stderr.decode("utf-8", "replace"))
    match = re.search(r"TC-EXIT (\d+) (\S+)", text)
    expected = ("TC_RE_NULL_FUNCTION_POINTER" if kind == "null-indirect"
                else "TC_RE_STACK_OVERFLOW")
    check(result.stdout == b"", f"{profile}/{kind}: unexpected stdout {result.stdout!r}")
    check(match is not None, f"{profile}/{kind}: missing exit record: {text[:300]!r}")
    if match is not None:
        check(int(match.group(1)) == 1,
              f"{profile}/{kind}: expected trap exit 1, got {match.group(1)}")
        check(match.group(2) == expected,
              f"{profile}/{kind}: expected {expected}, got {match.group(2)}")


def run_nested_frame_probe(tc_aot: Path, qemu: str, profile: str,
                           work: Path) -> None:
    work.mkdir(parents=True, exist_ok=True)
    (work / "lib.tc").write_text(
        "#lib\n"
        "public func inner() int32 then\n"
        "var x: int32 = copy int32, 7\n"
        "var p: ptr<int32> = addr int32, x\n"
        "unsafe then\n"
        "var y: int32 = load int32, p\n"
        "_ = return y\n"
        "end\n"
        "end\n"
        "public func caller() int32 then\n"
        "var z: int32 = copy int32, 1\n"
        "var r: int32 = call Self.inner\n"
        "var q: int32 = add int32, r, z\n"
        "_ = return q\n"
        "end\n",
        encoding="utf-8")
    source = work / "root.tc"
    source.write_text(
        "#program\nimport lib\nvar r: int32 = call lib.caller\n"
        "_ = writeln int32, r\n",
        encoding="utf-8")
    image = m1.build(tc_aot, profile, source, "elf", work, checked=True)
    check(image.is_file(), f"{profile}/nested-frame: ELF was not produced")
    if not image.is_file():
        return
    command, input_bytes, record = perf.qemu_command(qemu, image, profile, work)
    result = m1.run(command, work, input_bytes=input_bytes)
    text = (record.read_text(encoding="utf-8", errors="replace")
            if record is not None else
            result.stderr.decode("utf-8", "replace"))
    match = re.search(r"TC-EXIT (\d+) (\S+)", text)
    check(result.stdout == b"8\n",
          f"{profile}/nested-frame: unexpected stdout {result.stdout!r}")
    check(match is not None,
          f"{profile}/nested-frame: missing exit record: {text[:300]!r}")
    if match is not None:
        check(int(match.group(1)) == 0,
              f"{profile}/nested-frame: expected exit 0, got {match.group(1)}")
        check(match.group(2) == "none",
              f"{profile}/nested-frame: unexpected trap {match.group(2)}")


def execution_checks(args: argparse.Namespace) -> None:
    qemu_for = {
        "aarch64-linux-user": args.qemu_aarch64,
        "aarch64-baremetal": args.qemu_aarch64,
        "arm32-baremetal": args.qemu_arm,
        "riscv32-baremetal": args.qemu_riscv,
    }
    for profile in perf.PROFILES:
        root = args.work_dir / profile
        for kind in ("null-indirect", "indirect", "direct"):
            run_probe(args.tc_aot, qemu_for[profile], profile,
                      root / kind, DEPTHS[profile], kind)
    for profile in ("aarch64-linux-user", "aarch64-baremetal"):
        run_nested_frame_probe(args.tc_aot, qemu_for[profile], profile,
                               args.work_dir / profile / "nested-frame")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--evidence-only", action="store_true")
    parser.add_argument("--tc-aot", type=Path)
    parser.add_argument("--qemu-aarch64")
    parser.add_argument("--qemu-arm")
    parser.add_argument("--qemu-riscv")
    parser.add_argument("--work-dir", type=Path,
                        default=ROOT / ".tmp/backend-efficiency-m2-adversary")
    args = parser.parse_args()
    if not args.evidence_only:
        missing = [name for name in ("tc_aot", "qemu_aarch64", "qemu_arm", "qemu_riscv")
                   if getattr(args, name) is None]
        if missing:
            parser.error("missing required execution options: " + ", ".join(missing))
    try:
        evidence_checks()
        if not args.evidence_only:
            execution_checks(args)
    except (RuntimeError, OSError, KeyError) as exc:
        FAILS.append(str(exc))
    if FAILS:
        for failure in FAILS:
            print(f"FAIL: {failure}")
        return 1
    print(f"backend-efficiency M2 adversary: {CHECKS} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
