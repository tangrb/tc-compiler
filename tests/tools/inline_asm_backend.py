#!/usr/bin/env python3
"""Validate 0.0.50 M3 raw-asm backend shape, execution and failure closing."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures/inline_asm"
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests/tools"))
import inline_asm_fixtures as fixtures  # noqa: E402
import toolchain  # noqa: E402
from diff import arm32_engine, engine  # noqa: E402


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run(command: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"command timed out: {command}") from exc


def load_cases() -> list[tuple[Path, dict]]:
    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    result = []
    for case in manifest["cases"]:
        case_dir = FIXTURES / case["directory"]
        sidecar = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
        require(sidecar.get("case_id") == case["id"], f"sidecar identity mismatch: {case['id']}")
        result.extend((case_dir, sub) for sub in sidecar["subcases"])
    return result


def build(tc_aot: Path, source: Path, case_dir: Path, profile: str,
          output: Path, emit: str, cc: str, ld: str, *extra: str) -> subprocess.CompletedProcess:
    command = [str(tc_aot.resolve()), f"--profile={profile}", f"--cc={cc}",
               f"--ld={ld}", f"--emit={emit}", f"--output={output}",
               f"--include={case_dir}", f"--include={source.parent}", *extra,
               str(source)]
    return run(command)


def no_placeholders(text: str, label: str) -> None:
    require(re.search(r"%[0-9]", text) is None, f"{label}: unresolved numeric placeholder")
    require(re.search(r"@@[A-Za-z_]", text) is None, f"{label}: unresolved managed label")


def allow_args(sub: dict) -> list[str]:
    return [f"--allow-symbol={name}" for name in sub.get("asm_external_symbols", [])]


def shape(tc_aot: Path, allowlist: Path, work: Path, cc: str, ld: str) -> dict:
    checked = 0
    for case_dir, sub in load_cases():
        if sub.get("diagnostic") is not None or sub.get("source_kind") != "tc":
            continue
        source = fixtures.materialize_source(case_dir, sub, work)
        for profile in sub.get("profiles", []):
            label = f"{sub['id']}/{profile}"
            output = work / f"{sub['id']}-{profile}.s"
            result = build(tc_aot, source, case_dir, profile, output, "asm", cc, ld)
            require(result.returncode == 0 and output.is_file(),
                    f"{label}: assembly emission failed: {result.stderr.decode('utf-8', 'replace').strip()}")
            text = output.read_text(encoding="utf-8")
            no_placeholders(text, label)
            checked += 1

            if sub.get("asm_external_symbols"):
                obj = work / f"{sub['id']}-{profile}.o"
                result = build(allowlist, source, case_dir, profile, obj, "obj",
                               cc, ld, *allow_args(sub))
                require(result.returncode == 0 and obj.is_file(),
                        f"{label}: private allowlist object build failed: "
                        f"{result.stderr.decode('utf-8', 'replace').strip()}")
                checked += 1
            elif sub.get("exit_code") == 70:
                obj = work / f"{sub['id']}-{profile}.o"
                if obj.exists():
                    obj.unlink()
                failed = build(tc_aot, source, case_dir, profile, obj, "obj", cc, ld)
                require(failed.returncode == 70 and not obj.exists(),
                        f"{label}: expected fail-closed object build without output")
                checked += 1

    def emitted(relative: str, profile: str, name: str, *extra: str) -> str:
        if name.startswith("TC-"):
            case_dir, sub = next((d, s) for d, s in load_cases()
                                 if s["id"] == name)
        else:
            case_dir, sub = next((d, s) for d, s in load_cases()
                                 if d.name == relative)
        source = fixtures.materialize_source(case_dir, sub, work)
        output = work / f"shape-{name}-{profile}.s"
        result = build(tc_aot, source, case_dir, profile, output, "asm", cc, ld, *extra)
        require(result.returncode == 0, f"{name}: focused shape build failed")
        return output.read_text(encoding="utf-8")

    a64_outputs = emitted("operands_outputs_inputs", "aarch64-linux-user", "TC-ASM-0004.01")
    require("add w9, w11, #1" in a64_outputs and "add w10, w11, #2" in a64_outputs,
            "AArch64 multi-output allocation is not lowest-distinct")
    arm_outputs = emitted("operands_outputs_inputs", "arm32-baremetal", "TC-ASM-0004.02")
    require("add r0, r2, #1" in arm_outputs and "add r1, r2, #2" in arm_outputs,
            "ARM32 multi-output allocation is not lowest-distinct")
    arm_push = next((line for line in arm_outputs.splitlines()
                     if line.strip().startswith("push {")), "")
    require(all(reg in arm_push for reg in ("r9", "r10", "r11", "lr")),
            "ARM32 asm address scratch r11 was not preserved by the prologue")
    rv_outputs = emitted("operands_outputs_inputs", "riscv32-baremetal", "TC-ASM-0004.03")
    require("add t0, t2, 1" in rv_outputs and "add t1, t2, 2" in rv_outputs,
            "RISC-V32 multi-output allocation is not lowest-distinct")
    checked += 3

    unaligned_input = work / "riscv-unaligned-input.tc"
    unaligned_input.write_text(
        "#program\nstruct S then\nvar a: int8 @padding(0)\nvar b: int32\nend\n"
        "var s: S = make S, 0, 11\nunsafe then\n"
        "    var y: int32 = asm.riscv32 in(s.b: reg) then\n"
        "        mv %0, %1\n    end\n"
        "    _ = writeln int32, y\nend\n", encoding="utf-8")
    unaligned_input_asm = work / "riscv-unaligned-input.s"
    require(build(tc_aot, unaligned_input, work, "riscv32-baremetal",
                  unaligned_input_asm, "asm", cc, ld).returncode == 0,
            "RISC-V32 unaligned input assembly build failed")
    unaligned_input_text = unaligned_input_asm.read_text(encoding="utf-8")
    require("lbu" in unaligned_input_text and
            "lw t1, 0(a0)" not in unaligned_input_text,
            "RISC-V32 unaligned asm input used a native word load")
    checked += 1

    unaligned_output = work / "riscv-unaligned-output.tc"
    unaligned_output.write_text(
        "#program\nstruct S then\nvar a: int8 @padding(0)\nvar b: int32\nend\n"
        "var s: S = make S, 0, 0\nunsafe then\n"
        "    _ = asm.riscv32 out(s.b: reg) then\n"
        "        li %0, 22\n    end\n"
        "    _ = writeln int32, s.b\nend\n", encoding="utf-8")
    unaligned_output_asm = work / "riscv-unaligned-output.s"
    require(build(tc_aot, unaligned_output, work, "riscv32-baremetal",
                  unaligned_output_asm, "asm", cc, ld).returncode == 0,
            "RISC-V32 unaligned output assembly build failed")
    unaligned_output_text = unaligned_output_asm.read_text(encoding="utf-8")
    require("sw t0, 0(a0)" not in unaligned_output_text,
            "RISC-V32 unaligned asm output used a native word store")
    checked += 1

    caller = emitted("clobber_caller_saved", "aarch64-linux-user", "TC-ASM-0007.01")
    require("add w10, w11, #1" in caller,
            "caller-saved clobber was not removed before allocation")
    callee = emitted("clobber_callee_saved", "aarch64-linux-user", "TC-ASM-0008.01")
    require("str x19, [sp]" in callee and "ldr x19, [sp]" in callee,
            "callee-saved clobber was not saved/restored")
    require(callee.index("ldr x19, [sp]") < callee.index("str w9, [x20"),
            "frame base was not restored before output writeback")
    checked += 2

    scale = work / "clobber-scale.tc"
    scale.write_text(
        "#program\nvar x: int32 = copy int32, 7\nunsafe then\n"
        "    var y: int32 = asm.aarch64 in(x: reg) "
        "clobber(x19, x20, x21, x22, x23, x24, x25, x26, x27, x28) then\n"
        "        add %0, %1, #1\n    end\n"
        "    _ = writeln int32, y\nend\n", encoding="utf-8")
    scale_asm = work / "clobber-scale.s"
    require(build(tc_aot, scale, work, "aarch64-linux-user", scale_asm,
                  "asm", cc, ld).returncode == 0,
            "callee-saved clobber scale build failed")
    scale_text = scale_asm.read_text(encoding="utf-8")
    for reg in range(19, 29):
        require(f"str x{reg}, [sp]" in scale_text and
                f"ldr x{reg}, [sp]" in scale_text,
                f"callee-saved x{reg} was not saved/restored")
    checked += 1

    labels = emitted("managed_labels", "aarch64-linux-user", "TC-ASM-0011.01")
    require(".Ltc_asm_" in labels and "@@" not in labels,
            "managed labels were not uniquely emitted")
    debug = emitted("multi_line_debug", "aarch64-linux-user", "TC-ASM-0012.01", "--debug")
    require(debug.count("  .loc ") >= 4, "raw-line debug locations were not emitted")
    checked += 2

    for target, profile, instruction in (
            ("aarch64", "aarch64-linux-user", "ldr x0, =0x12345678"),
            ("arm32", "arm32-baremetal", "ldr r0, =0x12345678")):
        source = work / f"literal-pool-{target}.tc"
        source.write_text(
            "#program\nunsafe then\n    _ = asm." + target + " then\n"
            "        " + instruction + "\n    end\nend\n", encoding="utf-8")
        output = work / f"literal-pool-{target}.s"
        result = build(tc_aot, source, work, profile, output, "asm", cc, ld)
        require(result.returncode == 0 and output.is_file(),
                f"{target}: literal-pool assembly build failed")
        text = output.read_text(encoding="utf-8")
        branch = "  b .Ltc_asm_0_0_pool_done\n"
        require(branch in text and "  .ltorg\n" in text and
                text.index(branch) < text.index("  .ltorg\n") <
                text.index(".Ltc_asm_0_0_raw_end:\n"),
                f"{target}: literal pool is not skipped and source-attributed")
        checked += 1

    raw_scale = work / "raw-line-scale.tc"
    raw_scale.write_text(
        "#program\nunsafe then\n    _ = asm.aarch64 then\n" +
        "        nop\n" * 100000 + "    end\nend\n", encoding="utf-8")
    raw_scale_output = work / "raw-line-scale.s"
    require(build(tc_aot, raw_scale, work, "aarch64-linux-user",
                  raw_scale_output, "asm", cc, ld, "--debug").returncode == 0,
            "100k raw-line debug build failed")
    with raw_scale_output.open(encoding="utf-8") as stream:
        locations = sum(1 for line in stream if line.startswith("  .loc "))
    require(locations >= 100000, "100k raw-line debug locations were not emitted")
    checked += 1

    write_scale = work / "intrinsic-write-scale.tc"
    write_scale.write_text(
        "#program\n" + "_ = writeln int32, 1\n" * 20000,
        encoding="utf-8")
    write_scale_output = work / "intrinsic-write-scale.s"
    require(build(tc_aot, write_scale, work, "aarch64-linux-user",
                  write_scale_output, "asm", cc, ld).returncode == 0,
            "20k intrinsic-write assembly build failed")
    require(write_scale_output.read_text(encoding="utf-8").count(
                "tc_rt_write_int") >= 20000,
            "20k intrinsic-write output is incomplete")
    checked += 1

    asm_block_scale = work / "empty-asm-block-scale.tc"
    asm_block_scale.write_text(
        "#program\nunsafe then\n" +
        "    _ = asm.aarch64 then\n    end\n" * 20000 + "end\n",
        encoding="utf-8")
    asm_block_scale_output = work / "empty-asm-block-scale.o"
    require(build(tc_aot, asm_block_scale, work, "aarch64-linux-user",
                  asm_block_scale_output, "obj", cc, ld).returncode == 0 and
            asm_block_scale_output.is_file(),
            "20k empty-asm-block object build failed")
    checked += 1

    label_scale = work / "managed-label-scale.tc"
    label_scale.write_text(
        "#program\nunsafe then\n    _ = asm.aarch64 then\n" +
        "".join(f"        @@L{i}:\n" for i in range(20000)) +
        "".join(f"        b @@L{i}\n" for i in range(20000)) +
        "    end\nend\n", encoding="utf-8")
    label_scale_output = work / "managed-label-scale.s"
    require(build(tc_aot, label_scale, work, "aarch64-linux-user",
                  label_scale_output, "asm", cc, ld).returncode == 0,
            "20k managed-label/reference build failed")
    require(label_scale_output.read_text(encoding="utf-8").count(
                ".Ltc_asm_") >= 40000,
            "20k managed-label/reference output is incomplete")
    checked += 1

    for name, profile in [("TC-ASM-0001.01", "aarch64-linux-user"),
                          ("TC-ASM-0011.01", "aarch64-linux-user"),
                          ("TC-ASM-0004.02", "arm32-baremetal")]:
        case_dir, sub = next((d, s) for d, s in load_cases() if s["id"] == name)
        source = fixtures.materialize_source(case_dir, sub, work)
        first = work / f"det-{name}-1.s"
        second = work / f"det-{name}-2.s"
        require(build(tc_aot, source, case_dir, profile, first, "asm", cc, ld).returncode == 0 and
                build(tc_aot, source, case_dir, profile, second, "asm", cc, ld).returncode == 0 and
                first.read_bytes() == second.read_bytes(),
                f"{name}: assembly output is not deterministic")
        checked += 1
    return {"mode": "shape", "result": "PASS", "checks": checked}


def execute(tc_aot: Path, allowlist: Path, work: Path, cc: str, ld: str) -> dict:
    checked = 0
    for case_dir, sub in load_cases():
        if sub.get("diagnostic") is not None or sub.get("source_kind") != "tc":
            continue
        source = fixtures.materialize_source(case_dir, sub, work)
        driver = allowlist if sub.get("asm_external_symbols") else tc_aot
        for profile in sub.get("profiles", []):
            label = f"{sub['id']}/{profile}"
            if sub.get("asm_external_symbols"):
                output = work / f"{sub['id']}-{profile}-allowed.o"
                result = build(driver, source, case_dir, profile, output, "obj",
                               cc, ld, *allow_args(sub))
                require(result.returncode == 0 and output.is_file(),
                        f"{label}: private allowlist object build failed: "
                        f"{result.stderr.decode('utf-8', 'replace').strip()}")
                checked += 1
                continue
            if sub.get("exit_code") == 70:
                output = work / f"{sub['id']}-{profile}-fail.elf"
                if output.exists():
                    output.unlink()
                result = build(driver, source, case_dir, profile, output, "elf", cc, ld)
                require(result.returncode == 70 and not output.exists(),
                        f"{label}: expected fail-closed ELF build without output")
                checked += 1
                continue
            modes = [("release", "O0")]
            if "checked" in sub.get("build_modes", []):
                modes.append(("checked", "O2"))
            for mode, opt in modes:
                output = work / f"{sub['id']}-{profile}-{mode}.elf"
                extra = [f"--opt={opt}"] + (["--checked"] if mode == "checked" else []) + allow_args(sub)
                result = build(driver, source, case_dir, profile, output, "elf", cc, ld, *extra)
                require(result.returncode == 0 and output.is_file(),
                        f"{label}/{mode}: ELF build failed: {result.stderr.decode('utf-8', 'replace').strip()}")
                stdin = sub.get("stdin", "").encode()
                if profile == "aarch64-linux-user":
                    obs = engine.run_elf(output, stdin, work / f"{sub['id']}-{mode}.diag", work)
                elif profile == "aarch64-baremetal":
                    obs = arm32_engine.run_aarch64_baremetal_elf(output, stdin, work)
                elif profile == "arm32-baremetal":
                    obs = arm32_engine.run_arm32_elf(output, stdin, work)
                else:
                    obs = arm32_engine.run_riscv32_elf(output, stdin, work)
                require(obs.stdout == sub.get("stdout", "").encode() and
                        obs.exit == sub.get("exit_code", 0) and
                        obs.trap == sub.get("trap"),
                        f"{label}/{mode}: observable result mismatch: "
                        f"stdout={obs.stdout!r} exit={obs.exit} trap={obs.trap} "
                        f"diag={obs.diagnostic!r}")
                checked += 1

    padding = "".join(f"var pad{i}: int32 = copy int32, 0\n" for i in range(1100))
    arm_source = work / "large-offset-arm32.tc"
    arm_source.write_text(
        "#program\n" + padding +
        "var y: int32 = copy int32, 0\nvar z: int32 = copy int32, 0\n"
        "var a: int32 = copy int32, 0\nvar b: int32 = copy int32, 0\n"
        "var c: int32 = copy int32, 0\nunsafe then\n"
        "    _ = asm.arm32 out(y: reg, z: reg, a: reg, b: reg, c: reg) then\n"
        "        mov %0, #1\n        mov %1, #2\n        mov %2, #3\n"
        "        mov %3, #4\n        mov %4, #5\n    end\n"
        "    _ = writeln int32, y\n    _ = writeln int32, z\n"
        "    _ = writeln int32, a\n    _ = writeln int32, b\n"
        "    _ = writeln int32, c\nend\n", encoding="utf-8")
    arm_elf = work / "large-offset-arm32.elf"
    require(build(tc_aot, arm_source, work, "arm32-baremetal", arm_elf,
                  "elf", cc, ld).returncode == 0,
            "ARM32 large-offset multi-output build failed")
    arm_obs = arm32_engine.run_arm32_elf(arm_elf, b"", work)
    require(arm_obs.stdout == b"1\n2\n3\n4\n5\n" and arm_obs.exit == 0,
            f"ARM32 large-offset writeback clobbered an operand: {arm_obs.stdout!r}")
    checked += 1

    rv_source = work / "large-offset-riscv32.tc"
    rv_source.write_text(
        "#program\n" + padding +
        "var y: int32 = copy int32, 0\nvar z: int32 = copy int32, 0\nunsafe then\n"
        "    _ = asm.riscv32 out(y: reg, z: reg) then\n"
        "        li %0, 1\n        li %1, 2\n    end\n"
        "    _ = writeln int32, y\n    _ = writeln int32, z\nend\n",
        encoding="utf-8")
    rv_elf = work / "large-offset-riscv32.elf"
    require(build(tc_aot, rv_source, work, "riscv32-baremetal", rv_elf,
                  "elf", cc, ld).returncode == 0,
            "RISC-V32 large-offset multi-output build failed")
    rv_obs = arm32_engine.run_riscv32_elf(rv_elf, b"", work)
    require(rv_obs.stdout == b"1\n2\n" and rv_obs.exit == 0,
            f"RISC-V32 large-offset writeback clobbered an operand: {rv_obs.stdout!r}")
    checked += 1

    rv_input_padding = "".join(
        f"var pad{i}: int32 = copy int32, 0\n" for i in range(512))
    rv_input_source = work / "large-offset-riscv32-input.tc"
    rv_input_source.write_text(
        "#program\n" + rv_input_padding +
        "var a: int32 = copy int32, 11\nunsafe then\n"
        "    var y: int32 = asm.riscv32 in(a: reg) then\n"
        "        nop\n    end\n"
        "    _ = writeln int32, y\nend\n", encoding="utf-8")
    rv_input_elf = work / "large-offset-riscv32-input.elf"
    require(build(tc_aot, rv_input_source, work, "riscv32-baremetal",
                  rv_input_elf, "elf", cc, ld).returncode == 0,
            "RISC-V32 large-offset input build failed")
    rv_input_obs = arm32_engine.run_riscv32_elf(rv_input_elf, b"", work)
    require(rv_input_obs.stdout == b"0\n" and rv_input_obs.exit == 0,
            f"RISC-V32 large-offset input clobbered a pure output: {rv_input_obs.stdout!r}")
    checked += 1

    rv_unaligned_source = work / "riscv-unaligned-operands.tc"
    rv_unaligned_source.write_text(
        "#program\nstruct S then\nvar a: int8 @padding(0)\nvar b: int32\nend\n"
        "var s: S = make S, 0, 11\nunsafe then\n"
        "    var y: int32 = asm.riscv32 in(s.b: reg) then\n"
        "        mv %0, %1\n    end\n"
        "    _ = asm.riscv32 out(s.b: reg) then\n"
        "        li %0, 22\n    end\n"
        "    _ = writeln int32, y\n    _ = writeln int32, s.b\nend\n",
        encoding="utf-8")
    rv_unaligned_elf = work / "riscv-unaligned-operands.elf"
    require(build(tc_aot, rv_unaligned_source, work, "riscv32-baremetal",
                  rv_unaligned_elf, "elf", cc, ld).returncode == 0,
            "RISC-V32 unaligned operand build failed")
    rv_unaligned_obs = arm32_engine.run_riscv32_elf(rv_unaligned_elf, b"", work)
    require(rv_unaligned_obs.stdout == b"11\n22\n" and rv_unaligned_obs.exit == 0,
            f"RISC-V32 unaligned operand result mismatch: {rv_unaligned_obs.stdout!r}")
    checked += 1

    for target, profile, instruction in (
            ("aarch64", "aarch64-linux-user", "ldr x0, =0x12345678"),
            ("arm32", "arm32-baremetal", "ldr r0, =0x12345678")):
        source = work / f"literal-pool-fallthrough-{target}.tc"
        source.write_text(
            "#program\nunsafe then\n    _ = asm." + target + " then\n"
            "        " + instruction + "\n    end\n"
            "    _ = writeln int32, 7\nend\n", encoding="utf-8")
        output = work / f"literal-pool-fallthrough-{target}.elf"
        result = build(tc_aot, source, work, profile, output, "elf", cc, ld)
        require(result.returncode == 0 and output.is_file(),
                f"{target}: literal-pool fallthrough build failed")
        obs = (engine.run_elf(output, b"", work / f"literal-{target}.diag", work)
               if profile == "aarch64-linux-user"
               else arm32_engine.run_arm32_elf(output, b"", work))
        require(obs.stdout == b"7\n" and obs.exit == 0,
                f"{target}: execution fell into literal pool: {obs.stdout!r}")
        checked += 1
    return {"mode": "execution", "result": "PASS", "checks": checked}


def artifact_invariants(elf: Path) -> None:
    readelf = toolchain.which("llvm-readelf") or toolchain.which("readelf")
    nm = toolchain.which("llvm-nm") or toolchain.which("nm")
    sections = run([readelf, "-S", str(elf)])
    require(sections.returncode == 0 and b".tc_asm_sources" not in sections.stdout,
            "private asm source-map section leaked into the final ELF")
    undefined = run([nm, "-u", str(elf)])
    require(undefined.returncode == 0 and undefined.stdout.strip() == b"",
            f"final ELF has undefined symbols: {undefined.stdout!r}")


def section_dump(elf: Path, section: str) -> bytes:
    readelf = toolchain.which("llvm-readelf") or toolchain.which("readelf")
    result = run([readelf, "-x", section, str(elf)])
    require(result.returncode == 0,
            f"cannot dump {section} from {elf}: {result.stderr!r}")
    return result.stdout


def asm_label_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if ".Ltc_asm_" in line]


def determinism(tc_aot: Path, work: Path, cc: str, ld: str) -> dict:
    checked = 0
    selected = [("TC-ASM-0001.01", "aarch64-linux-user"),
                ("TC-ASM-0011.01", "aarch64-linux-user"),
                ("TC-ASM-0004.02", "arm32-baremetal"),
                ("TC-ASM-0004.03", "riscv32-baremetal")]
    for name, profile in selected:
        case_dir, sub = next((d, s) for d, s in load_cases() if s["id"] == name)
        source = fixtures.materialize_source(case_dir, sub, work)
        for emit in ("asm", "elf"):
            first = work / f"det-{name}-{emit}-1.{emit}"
            second = work / f"det-{name}-{emit}-2.{emit}"
            one = build(tc_aot, source, case_dir, profile, first, emit, cc, ld)
            two = build(tc_aot, source, case_dir, profile, second, emit, cc, ld)
            require(one.returncode == 0 and two.returncode == 0 and
                    first.read_bytes() == second.read_bytes(),
                    f"{name}/{emit}: repeated output is not byte-identical")
            if emit == "elf":
                artifact_invariants(first)
            checked += 1

    case_dir, sub = next((d, s) for d, s in load_cases()
                         if s["id"] == "TC-ASM-0012.01")
    source = fixtures.materialize_source(case_dir, sub, work)
    release_asm = work / "debug-release.s"
    debug_asm = work / "debug-enabled.s"
    release_elf = work / "debug-release.elf"
    debug_elf = work / "debug-enabled.elf"
    require(build(tc_aot, source, case_dir, "aarch64-linux-user", release_asm,
                  "asm", cc, ld).returncode == 0 and
            build(tc_aot, source, case_dir, "aarch64-linux-user", debug_asm,
                  "asm", cc, ld, "--debug").returncode == 0 and
            build(tc_aot, source, case_dir, "aarch64-linux-user", release_elf,
                  "elf", cc, ld).returncode == 0 and
            build(tc_aot, source, case_dir, "aarch64-linux-user", debug_elf,
                  "elf", cc, ld, "--debug").returncode == 0,
            "debug/release control builds failed")
    require(asm_label_lines(release_asm.read_text(encoding="utf-8")) ==
            asm_label_lines(debug_asm.read_text(encoding="utf-8")),
            "debug mode changed managed-label spelling or order")
    require(section_dump(release_elf, ".text") == section_dump(debug_elf, ".text"),
            "debug mode changed target code bytes")
    readelf = toolchain.which("llvm-readelf") or toolchain.which("readelf")
    debug_sections = run([readelf, "-S", str(debug_elf)])
    require(debug_sections.returncode == 0 and b".debug_line" in debug_sections.stdout,
            "debug ELF did not contain DWARF line information")
    artifact_invariants(debug_elf)
    checked += 1

    root1 = work / "cross-root-1"
    root2 = work / "cross-root-2"
    root1.mkdir()
    root2.mkdir()
    source1 = fixtures.materialize_source(case_dir, sub, root1)
    source2 = fixtures.materialize_source(case_dir, sub, root2)
    cross_asm1 = root1 / "program.s"
    cross_asm2 = root2 / "program.s"
    cross_elf1 = root1 / "program.elf"
    cross_elf2 = root2 / "program.elf"
    require(build(tc_aot, source1, case_dir, "aarch64-linux-user", cross_asm1,
                  "asm", cc, ld).returncode == 0 and
            build(tc_aot, source2, case_dir, "aarch64-linux-user", cross_asm2,
                  "asm", cc, ld).returncode == 0 and
            build(tc_aot, source1, case_dir, "aarch64-linux-user", cross_elf1,
                  "elf", cc, ld).returncode == 0 and
            build(tc_aot, source2, case_dir, "aarch64-linux-user", cross_elf2,
                  "elf", cc, ld).returncode == 0,
            "cross-root control builds failed")
    require(asm_label_lines(cross_asm1.read_text(encoding="utf-8")) ==
            asm_label_lines(cross_asm2.read_text(encoding="utf-8")),
            "cross-root build changed managed labels")
    require(section_dump(cross_elf1, ".text") == section_dump(cross_elf2, ".text"),
            "cross-root build changed target code bytes")
    checked += 1
    return {"mode": "determinism", "result": "PASS", "checks": checked}


def assemble_aarch64(cc: str, assembly: Path, obj: Path) -> subprocess.CompletedProcess:
    return run([cc, "-target", "aarch64-none-elf", "-c", "-x", "assembler",
                str(assembly), "-o", str(obj)])


def audit_object(allowlist: Path, obj: Path, *allowed: str,
                 raw_text: str | None = None) -> subprocess.CompletedProcess:
    command = [str(allowlist.resolve()), f"--audit-object={obj}"]
    command.extend(f"--allow-symbol={name}" for name in allowed)
    if raw_text is not None:
        command.append(f"--audit-raw-text={raw_text}")
    return run(command)


def adversarial(tc_aot: Path, allowlist: Path, work: Path, cc: str, ld: str) -> dict:
    checked = 0
    readelf = toolchain.which("llvm-readelf") or toolchain.which("readelf")
    rv_padding = "".join(
        f"var pad{i}: int32 = copy int32, 0\n" for i in range(512))
    rv_source = work / "adv-riscv-large-offset-input.tc"
    rv_source.write_text(
        "#program\n" + rv_padding +
        "var a: int32 = copy int32, 11\nunsafe then\n"
        "    var y: int32 = asm.riscv32 in(a: reg) then\n"
        "        nop\n    end\n"
        "    _ = writeln int32, y\nend\n", encoding="utf-8")
    rv_elf = work / "adv-riscv-large-offset-input.elf"
    require(build(tc_aot, rv_source, work, "riscv32-baremetal", rv_elf,
                  "elf", cc, ld).returncode == 0,
            "adversarial RISC-V32 large-offset input build failed")
    rv_obs = arm32_engine.run_riscv32_elf(rv_elf, b"", work)
    require(rv_obs.stdout == b"0\n" and rv_obs.exit == 0,
            f"adversarial RISC-V32 input clobbered a pure output: {rv_obs.stdout!r}")
    checked += 1
    for name in ("TC-ASM-0025.01", "TC-ASM-0046.02"):
        case_dir, sub = next((d, s) for d, s in load_cases() if s["id"] == name)
        source = fixtures.materialize_source(case_dir, sub, work)
        for profile in sub["profiles"]:
            output = work / f"adv-{name}-{profile}.elf"
            if output.exists():
                output.unlink()
            result = build(tc_aot, source, case_dir, profile, output, "elf", cc, ld)
            require(result.returncode == 70 and not output.exists(),
                    f"{name}/{profile}: adversarial build did not fail closed")
            checked += 1

    for target, profile, instruction in (
            ("aarch64", "aarch64-linux-user", "ldr x0, =memcpy"),
            ("arm32", "arm32-baremetal", "ldr r0, =memcpy")):
        source = work / f"adv-literal-{target}.tc"
        source.write_text(
            "#program\nunsafe then\n    _ = asm." + target + " then\n"
            "        " + instruction + "\n    end\nend\n", encoding="utf-8")
        rejected = work / f"adv-literal-{target}.o"
        if rejected.exists():
            rejected.unlink()
        result = build(tc_aot, source, work, profile, rejected, "obj", cc, ld)
        require(result.returncode == 70 and not rejected.exists(),
                f"{target}: literal-pool external symbol bypassed the empty allowlist")
        checked += 1
        allowed = work / f"adv-literal-{target}-allowed.o"
        result = build(allowlist, source, work, profile, allowed, "obj", cc, ld,
                       "--allow-symbol=memcpy")
        require(result.returncode == 0 and allowed.is_file(),
                f"{target}: explicit literal-pool allowlist was rejected")
        relocations = run([readelf, "-r", str(allowed)])
        require(relocations.returncode == 0 and b"memcpy" in relocations.stdout,
                f"{target}: allowed literal-pool relocation was not independently observed")
        checked += 2

    for target, profile, symbol in (
            ("aarch64", "aarch64-linux-user", "$foo"),
            ("aarch64", "aarch64-linux-user", "$d"),
            ("arm32", "arm32-baremetal", "$a"),
            ("arm32", "arm32-baremetal", "$t"),
            ("riscv32", "riscv32-baremetal", "$xrvfoo")):
        source = work / f"adv-mapping-{target}-{symbol[1:]}.tc"
        source.write_text(
            "#program\nunsafe then\n    _ = asm." + target + " then\n"
            f"        {symbol}:\n        nop\n    end\nend\n", encoding="utf-8")
        rejected = work / f"adv-mapping-{target}-{symbol[1:]}.o"
        if rejected.exists():
            rejected.unlink()
        result = build(tc_aot, source, work, profile, rejected, "obj", cc, ld)
        require(result.returncode == 70 and not rejected.exists(),
                f"{target}/{symbol}: raw mapping-symbol definition was not rejected")
        checked += 1

    comment_mapping = work / "adv-comment-mapping.tc"
    comment_mapping.write_text(
        "#program\nunsafe then\n    _ = asm.aarch64 then\n"
        "        // $d:\n        ldr x0, =0x12345678\n    end\nend\n",
        encoding="utf-8")
    comment_mapping_obj = work / "adv-comment-mapping.o"
    require(build(tc_aot, comment_mapping, work, "aarch64-linux-user",
                  comment_mapping_obj, "obj", cc, ld).returncode == 0 and
            comment_mapping_obj.is_file(),
            "mapping-symbol text in a comment rejected a legal literal pool")
    checked += 1

    comment_helper = work / "adv-comment-compiler-helper.tc"
    comment_helper.write_text(
        "#program\nstruct S then\nvar a: int8\nvar b: int16\n"
        "var c: int32\nvar d: int64\nend\n"
        "var s: S = make S, 1, 2, 3, 4\nunsafe then\n"
        "    _ = asm.aarch64 then\n"
        "        // memset memcpy memmove are compiler helpers\n"
        "        nop\n    end\nend\n", encoding="utf-8")
    comment_helper_asm = work / "adv-comment-compiler-helper.s"
    require(build(tc_aot, comment_helper, work, "aarch64-linux-user",
                  comment_helper_asm, "asm", cc, ld).returncode == 0 and
            "memset" in comment_helper_asm.read_text(encoding="utf-8"),
            "compiler-helper comment control did not emit memset")
    comment_helper_obj = work / "adv-comment-compiler-helper.o"
    require(build(tc_aot, comment_helper, work, "aarch64-linux-user",
                  comment_helper_obj, "obj", cc, ld).returncode == 0 and
            comment_helper_obj.is_file(),
            "compiler-helper names in a comment were treated as raw references")
    checked += 2

    multi_range = work / "adv-multi-range.tc"
    multi_range.write_text(
        "#program\nunsafe then\n"
        "    _ = asm.aarch64 then\n        ldr x0, =0x12345678\n    end\n"
        "    _ = asm.aarch64 then\n        ldr x1, =memcpy\n    end\nend\n",
        encoding="utf-8")
    multi_range_obj = work / "adv-multi-range.o"
    if multi_range_obj.exists():
        multi_range_obj.unlink()
    result = build(tc_aot, multi_range, work, "aarch64-linux-user",
                   multi_range_obj, "obj", cc, ld)
    require(result.returncode == 70 and not multi_range_obj.exists(),
            "second raw-asm range bypassed the external-symbol allowlist")
    checked += 1

    multi_section_lib = work / "adv_multi_section_lib.tc"
    multi_section_root = work / "adv_multi_section_root.tc"
    multi_section_lib.write_text(
        "#lib\npublic func f0() int32 then\n    unsafe then\n"
        "        var y: int32 = asm.aarch64 then\n"
        "            ldr x0, =0x12345678\n        end\n"
        "        _ = return y\n    end\nend\n"
        "public func f1() int32 then\n    unsafe then\n"
        "        var y: int32 = asm.aarch64 then\n"
        "            ldr x0, =memcpy\n        end\n"
        "        _ = return y\n    end\nend\n", encoding="utf-8")
    multi_section_root.write_text(
        "#program\nimport adv_multi_section_lib\n_ = writeln int32, 0\n",
        encoding="utf-8")
    multi_section_obj = work / "adv-multi-section.o"
    if multi_section_obj.exists():
        multi_section_obj.unlink()
    result = build(tc_aot, multi_section_root, work, "aarch64-linux-user",
                   multi_section_obj, "obj", cc, ld)
    require(result.returncode == 70 and not multi_section_obj.exists(),
            "raw-asm range in a second section bypassed the allowlist")
    checked += 1

    case_dir, sub = next((d, s) for d, s in load_cases()
                         if s["id"] == "TC-ASM-0001.01")
    source = fixtures.materialize_source(case_dir, sub, work)
    output = work / "adv-basic.elf"
    require(build(tc_aot, source, case_dir, "aarch64-linux-user", output,
                  "elf", cc, ld).returncode == 0,
            "adversarial artifact control build failed")
    artifact_invariants(output)
    checked += 1
    case_dir, sub = next((d, s) for d, s in load_cases()
                         if s["id"] == "TC-ASM-0027.01")
    source = fixtures.materialize_source(case_dir, sub, work)
    allowed = work / "adv-allowed.o"
    result = build(allowlist, source, case_dir, "aarch64-linux-user", allowed,
                   "obj", cc, ld, *allow_args(sub))
    require(result.returncode == 0 and allowed.is_file(),
            "private external-symbol allowlist control build failed")
    checked += 1

    case_dir, sub = next((d, s) for d, s in load_cases()
                         if s["id"] == "TC-ASM-0001.01")
    source = fixtures.materialize_source(case_dir, sub, work)
    base_asm = work / "adv-base.s"
    require(build(tc_aot, source, case_dir, "aarch64-linux-user", base_asm,
                  "asm", cc, ld).returncode == 0,
            "adversarial assembly control build failed")
    base_text = base_asm.read_text(encoding="utf-8")
    start_marker = ".Ltc_asm_0_1_raw_start:\n"
    end_marker = ".Ltc_asm_0_1_raw_end:\n"
    require(start_marker in base_text and end_marker in base_text,
            "adversarial assembly control lost raw-range markers")
    base_obj = work / "adv-base.o"
    require(assemble_aarch64(cc, base_asm, base_obj).returncode == 0,
            "adversarial object control assembly failed")
    require(audit_object(allowlist, base_obj).returncode == 0,
            "adversarial object control audit failed")
    checked += 1

    def mutated(name: str, insertion: str, expected: int,
                *allowed: str, remove_map: bool = False,
                raw_text: str | None = None) -> None:
        nonlocal checked
        text = base_text
        if remove_map:
            text = re.sub(r"\n  \.section \.tc_asm_sources.*?\n  \.previous\n",
                          "\n", text, count=1, flags=re.S)
        else:
            text = text.replace(start_marker, start_marker + insertion, 1)
        assembly = work / f"adv-{name}.s"
        obj = work / f"adv-{name}.o"
        assembly.write_text(text, encoding="utf-8")
        assembled = assemble_aarch64(cc, assembly, obj)
        require(assembled.returncode == 0,
                f"{name}: mutation did not assemble: {assembled.stderr!r}")
        audited = audit_object(allowlist, obj, *allowed, raw_text=raw_text)
        require(audited.returncode == expected,
                f"{name}: expected audit exit {expected}, got {audited.returncode}: "
                f"{audited.stderr.decode('utf-8', 'replace').strip()}")
        checked += 1

    mutated("raw-definition", "foo:\n", 70)
    local_insertion = "adrp x0, :got:.Lreview_raw\n.Lreview_raw:\n nop\n"
    mutated("raw-local-definition", local_insertion, 70,
            raw_text=local_insertion)
    mutated("raw-absolute-definition", "foo = 1\n", 70)
    mutated("raw-section-reference", "adrp x0, .text\n", 70)
    mutated("raw-reserved-reference", "bl tc_rt_secret\n", 70)
    mutated("raw-allowed-reference", "bl asm_test_root\n", 0, "asm_test_root")
    mutated("raw-disallowed-reference", "bl asm_test_root\n", 70)
    mutated("raw-weak-definition", ".weak foo\nfoo:\n", 70)
    mutated("missing-source-map", "", 71, remove_map=True)

    outside = base_text.replace(start_marker,
                                start_marker + "ldr x0, =memcpy\n", 1)
    outside = outside.replace("  .ltorg\n", "", 1)
    outside = outside.replace(end_marker, end_marker + "  .ltorg\n", 1)
    outside_asm = work / "adv-literal-pool-outside-range.s"
    outside_obj = work / "adv-literal-pool-outside-range.o"
    outside_asm.write_text(outside, encoding="utf-8")
    require(assemble_aarch64(cc, outside_asm, outside_obj).returncode == 0,
            "out-of-range literal-pool mutation did not assemble")
    audited = audit_object(allowlist, outside_obj,
                           raw_text="ldr x0, =memcpy\n")
    require(audited.returncode == 71,
            "out-of-range raw relocation was not rejected as unattributed")
    outside_relocs = run([readelf, "-r", str(outside_obj)])
    require(outside_relocs.returncode == 0 and b"memcpy" in outside_relocs.stdout,
            "out-of-range literal-pool relocation was not independently observed")
    checked += 2

    local_obj = work / "adv-raw-local-definition.o"
    local_symbols = run([readelf, "-s", str(local_obj)])
    local_relocs = run([readelf, "-r", str(local_obj)])
    require(local_symbols.returncode == 0 and b".Lreview_raw" in local_symbols.stdout,
            "raw local-symbol mutation was not independently observed")
    require(local_relocs.returncode == 0 and b".Lreview_raw" in local_relocs.stdout,
            "raw local-symbol relocation was not independently observed")
    checked += 2

    truncated = work / "adv-truncated.o"
    truncated.write_bytes(b"\x7fELF\x02\x01\x01" + b"\0" * 9)
    require(audit_object(allowlist, truncated).returncode == 71,
            "truncated ELF object was not rejected as internal")
    checked += 1
    require(audit_object(allowlist, base_obj, "$d").returncode == 71,
            "invalid mapping-symbol allowlist entry was not rejected")
    require(audit_object(allowlist, base_obj, "asm_test_root", "asm_test_root").returncode == 71,
            "duplicate allowlist entry was not rejected")
    checked += 2
    return {"mode": "adversarial", "result": "PASS", "checks": checked}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("shape", "execution", "conformance",
                                          "determinism", "adversarial"), required=True)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--tc-aot-allowlist", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        toolchain.install()
        cc = toolchain.which("clang")
        ld = toolchain.which("ld.lld")
        args.work_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f"inline-asm-{args.mode}-", dir=args.work_dir) as raw:
            if args.mode == "shape":
                result = shape(args.tc_aot, args.tc_aot_allowlist, Path(raw), cc, ld)
            elif args.mode in {"execution", "conformance"}:
                result = execute(args.tc_aot, args.tc_aot_allowlist, Path(raw), cc, ld)
                result["mode"] = args.mode
            elif args.mode == "determinism":
                result = determinism(args.tc_aot, Path(raw), cc, ld)
            else:
                result = adversarial(args.tc_aot, args.tc_aot_allowlist,
                                     Path(raw), cc, ld)
    except (RuntimeError, OSError, ValueError, KeyError, StopIteration) as exc:
        print(f"inline-asm backend {args.mode}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
