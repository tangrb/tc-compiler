#!/usr/bin/env python3
"""Validate 0.0.50 private runtime-intrinsic IR, VM/AOT parity and failures."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "tests/tools"))
import inline_asm_fixtures as intrinsic_fixtures  # noqa: E402
import toolchain  # noqa: E402
from diff import arm32_engine, engine  # noqa: E402
from harness import diag_codes  # noqa: E402

TRAP_RE = re.compile(r"error\[RT\]: (TC_RE_[A-Z0-9_]+)")
DRIVER_MAGIC = b"TCIRv1\0\0"
DRIVER_PROFILES = {
    "aarch64-linux-user": 0,
    "aarch64-baremetal": 1,
    "arm32-baremetal": 2,
    "riscv32-baremetal": 3,
    "w32": 4,
    "w64": 5,
}
TYPE_TAGS = {
    "int8": 0,
    "int16": 1,
    "int32": 2,
    "int64": 3,
    "uint8": 4,
    "uint16": 5,
    "uint32": 6,
    "uint64": 7,
    "isize": 8,
    "usize": 9,
    "float32": 10,
    "float64": 11,
    "bool": 12,
    "void": 13,
    "ptr<uint8>": 14,
}
RUNTIME_TRAPS = (
    "TC_RE_INTEGER_OVERFLOW",
    "TC_RE_DIV_ZERO",
    "TC_RE_NEGATIVE_SHIFT",
    "TC_RE_FLOAT_OVERFLOW",
    "TC_RE_FLOAT_UNDERFLOW",
    "TC_RE_FLOAT_INVALID",
    "TC_RE_CAST_OVERFLOW",
    "TC_RE_NULL_POINTER",
    "TC_RE_PTRDIFF_OVERFLOW",
    "TC_RE_WRITE_PROTECTED",
    "TC_RE_ADDR_UNAVAILABLE",
    "TC_RE_STACK_OVERFLOW",
    "TC_RE_NULL_FUNCTION_POINTER",
    "TC_RE_IO",
    "TC_RE_TRAP",
)
TARGET_INFO = {
    "aarch64-linux-user": (
        "aarch64-none-elf", (), "aarch64elf", (),
        "aarch64-runtime/libtc_aarch64_runtime.a", "aarch64/link.ld"),
    "aarch64-baremetal": (
        "aarch64-none-elf", (), "aarch64elf", (),
        "aarch64-runtime/libtc_aarch64_baremetal_runtime.a", "aarch64/link.ld"),
    "arm32-baremetal": (
        "thumbv7em-none-eabihf", (), "armelf", (),
        "arm32-runtime/libtc_arm32_runtime.a", "arm32/link.ld"),
    "riscv32-baremetal": (
        "riscv32-unknown-elf", ("-march=rv32imafdc", "-mabi=ilp32", "-mno-relax"),
        "elf32lriscv", ("--no-relax",),
        "riscv32-runtime/libtc_riscv32_runtime.a", "riscv32/link.ld"),
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run(command: list[str], *, stdin: bytes = b"", timeout: int = 120) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, input=stdin, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"command timed out: {command}") from exc


def build(tc_aot: Path, source: Path, profile: str, output: Path,
          cc: str, ld: str, *extra: str) -> subprocess.CompletedProcess:
    return run([str(tc_aot.resolve()), f"--profile={profile}", f"--cc={cc}",
                f"--ld={ld}", f"--emit={output.suffix[1:]}",
                f"--output={output}", f"--include={source.parent}", *extra,
                str(source)])


def run_vm(tc_vm: Path, source: Path, stdin: bytes, checked: bool,
           profile: str = "aarch64-linux-user") -> tuple[bytes, int, str | None]:
    command = [str(tc_vm.resolve()), f"--profile={profile}",
               f"--include={source.parent}"]
    if checked:
        command.append("--checked")
    command.append(str(source))
    result = run(command, stdin=stdin)
    match = TRAP_RE.search(result.stderr.decode("utf-8", "replace"))
    trap = match.group(1) if match else None
    return result.stdout, result.returncode, trap


def run_aot(tc_aot: Path, source: Path, profile: str, stdin: bytes,
            checked: bool, work: Path, cc: str, ld: str) -> tuple[bytes, int, str | None]:
    output = work / f"{source.stem}-{profile}-{'checked' if checked else 'release'}.elf"
    extra = ["--checked"] if checked else []
    result = build(tc_aot, source, profile, output, cc, ld, *extra)
    require(result.returncode == 0 and output.is_file(),
            f"{source.name}/{profile}: AOT build failed: "
            f"{result.stderr.decode('utf-8', 'replace').strip()}")
    if profile == "aarch64-linux-user":
        obs = engine.run_elf(output, stdin, work / f"{output.stem}.diag", work)
    elif profile == "aarch64-baremetal":
        obs = arm32_engine.run_aarch64_baremetal_elf(output, stdin, work)
    elif profile == "arm32-baremetal":
        obs = arm32_engine.run_arm32_elf(output, stdin, work)
    else:
        obs = arm32_engine.run_riscv32_elf(output, stdin, work)
    return obs.stdout, obs.exit, obs.trap


def validate_intrinsic_expectation(sub: dict, descriptor: dict) -> None:
    intrinsic_fixtures.validate_intrinsic_descriptor(sub, descriptor)
    expected = descriptor["expected"]
    if sub["execution_mode"] in {"vm", "aot"} and "trap" in expected:
        require(sub.get("trap") == expected["trap"] and
                sub.get("exit_code") == 1,
                f"{sub['id']}: sidecar trap/exit contradicts descriptor")
    if "exit_code" in expected:
        require(sub.get("exit_code") == expected["exit_code"],
                f"{sub['id']}: sidecar exit contradicts descriptor")
    if expected.get("emission") == "forbidden":
        require(sub.get("exit_code") == 71,
                f"{sub['id']}: reserved intrinsic must fail with 71")


def load_intrinsic_cases() -> list[tuple[Path, dict, dict]]:
    fixtures = ROOT / "tests/fixtures/inline_asm"
    manifest = json.loads((fixtures / "manifest.json").read_text(encoding="utf-8"))
    result = []
    for case in manifest["cases"]:
        case_dir = fixtures / case["directory"]
        sidecar = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
        require(sidecar.get("case_id") == case["id"],
                f"sidecar identity mismatch: {case['id']}")
        for sub in sidecar["subcases"]:
            if sub["fixture_kind"] != "intrinsic-ir":
                continue
            descriptor = json.loads((case_dir / sub["source"]).read_text(encoding="utf-8"))
            validate_intrinsic_expectation(sub, descriptor)
            result.append((case_dir, sub, descriptor))
    require(len(result) == 12, f"expected 12 intrinsic-IR subcases, got {len(result)}")
    return result


def encode_intrinsic_descriptor(descriptor: dict, profile: str, checked: bool,
                                optimization: str) -> bytes:
    require(profile in DRIVER_PROFILES, f"unknown intrinsic driver profile: {profile}")
    require(optimization in {"O0", "O2"}, f"unknown optimization level: {optimization}")
    ir = descriptor["ir"]
    params = ir["params"]
    require(len(params) <= 4, "intrinsic descriptor has too many parameters")
    flags = (1 if checked else 0) | (2 if optimization == "O2" else 0)
    data = bytearray(struct.pack("<8sIIII", DRIVER_MAGIC, DRIVER_PROFILES[profile],
                                 ir["intrinsic_id"], len(params), flags))
    for param in params:
        type_name = param["type"]
        require(type_name in TYPE_TAGS, f"unknown intrinsic parameter type: {type_name}")
        value = param["value"]
        bits = 0 if value is None else int(value)
        require(0 <= bits < (1 << 64), f"invalid intrinsic parameter bits: {bits}")
        name = param.get("name", "")
        require(isinstance(name, str), "intrinsic parameter name must be text")
        if type_name == "ptr<uint8>":
            require(name != "", "ptr<uint8> intrinsic parameter requires a file name")
        encoded = name.encode("utf-8")
        require(len(encoded) < 256, "intrinsic file name is too long")
        data.extend(struct.pack("<IQI", TYPE_TAGS[type_name], bits, len(encoded)))
        data.extend(encoded)
    return bytes(data)


def parse_intrinsic_vm_output(output: str) -> tuple[bytes, int, str | None, str]:
    match = re.fullmatch(
        r"status=(\d+) impl=(\d+) trapped=(\d+) kind=(\d+) "
        r"span=([^\s]+):(\d+):(\d+) stdout_hex=([0-9a-f]*)",
        output.strip())
    require(match is not None, f"invalid intrinsic VM driver output: {output!r}")
    status, impl, trapped, kind = (int(match.group(i)) for i in range(1, 5))
    span = f"{match.group(5)}:{match.group(6)}:{match.group(7)}"
    stdout = bytes.fromhex(match.group(8))
    require(impl == 0, f"intrinsic VM driver reported implementation error: {impl}")
    if trapped:
        index = kind - len(diag_codes.CE_CODES)
        require(0 <= index < len(RUNTIME_TRAPS),
                f"invalid intrinsic runtime trap code: {kind}")
        return stdout, 1, RUNTIME_TRAPS[index], span
    require(status == 0, f"unexpected intrinsic VM status: {status}")
    return stdout, 0, None, span


def build_intrinsic_elf(driver: Path, binary: Path, profile: str, work: Path,
                        cc: str, ld: str) -> Path:
    require(profile in TARGET_INFO, f"unsupported intrinsic AOT profile: {profile}")
    triple, assembler_flags, emulation, linker_flags, runtime_name, script_name = \
        TARGET_INFO[profile]
    assembly = work / "intrinsic.s"
    obj = work / "intrinsic.o"
    elf = work / "intrinsic.elf"
    result = run([str(driver.resolve()), str(binary), f"--asm={assembly}"])
    require(result.returncode == 0 and assembly.is_file(),
            f"intrinsic IR assembly emission failed: "
            f"{result.stderr.decode('utf-8', 'replace').strip()}")
    runtime = driver.resolve().parents[1] / "src" / runtime_name
    script = ROOT / "src/backend" / script_name
    require(runtime.is_file(), f"missing intrinsic test runtime: {runtime}")
    require(script.is_file(), f"missing intrinsic test linker script: {script}")
    result = run([cc, "-target", triple, *assembler_flags, "-c", "-x",
                  "assembler", str(assembly), "-o", str(obj)])
    require(result.returncode == 0 and obj.is_file(),
            f"intrinsic IR assembly failed: "
            f"{result.stderr.decode('utf-8', 'replace').strip()}")
    result = run([ld, "-m", emulation, "-static", "-nostdlib", *linker_flags,
                  "--icf=none", "--gc-sections", "-z", "max-page-size=4096",
                  "-T", str(script), "-o", str(elf), str(obj), str(runtime)])
    require(result.returncode == 0 and elf.is_file(),
            f"intrinsic IR link failed: "
            f"{result.stderr.decode('utf-8', 'replace').strip()}")
    return elf


def observe_intrinsic_elf(elf: Path, profile: str, stdin: bytes,
                          work: Path):
    if profile == "aarch64-linux-user":
        return engine.run_elf(elf, stdin, work / "intrinsic.diag", work)
    if profile == "aarch64-baremetal":
        return arm32_engine.run_aarch64_baremetal_elf(elf, stdin, work)
    if profile == "arm32-baremetal":
        return arm32_engine.run_arm32_elf(elf, stdin, work)
    return arm32_engine.run_riscv32_elf(elf, stdin, work)


def descriptor_trap_span(descriptor: dict) -> str | None:
    if descriptor["ir"]["name"] != "TC_INTR_RT_PLATFORM_TRAP":
        return None
    params = descriptor["ir"]["params"]
    return f"{params[3]['name']}:{params[1]['value']}:{params[2]['value']}"


def check_frozen_intrinsic_fixtures(driver: Path, work: Path, cc: str,
                                    ld: str) -> int:
    checked = 0
    assembly_by_mode = {}
    for case_dir, sub, descriptor in load_intrinsic_cases():
        expected_stdout = sub.get("stdout", "").encode("utf-8")
        for profile in sub["profiles"]:
            for mode in sub["build_modes"]:
                checked_mode = mode == "checked"
                for optimization in sub["optimization_levels"]:
                    label = f"{sub['id']}/{profile}/{mode}/{optimization}"
                    binary = work / f"{sub['id']}-{profile}-{mode}-{optimization}.tcir"
                    binary.write_bytes(encode_intrinsic_descriptor(
                        descriptor, profile, checked_mode, optimization))
                    if sub["execution_mode"] == "vm":
                        result = run([str(driver.resolve()), str(binary), "--vm"])
                        if sub["exit_code"] == 71:
                            require(result.returncode == 71,
                                    f"{label}: reserved intrinsic did not fail closed")
                            checked += 1
                            continue
                        require(result.returncode == 0,
                                f"{label}: VM driver failed: "
                                f"{result.stderr.decode('utf-8', 'replace').strip()}")
                        stdout, exit_code, trap, span = parse_intrinsic_vm_output(
                            result.stdout.decode("utf-8"))
                        require((stdout, exit_code, trap) ==
                                (expected_stdout, sub["exit_code"], sub.get("trap")),
                                f"{label}: observable result mismatch: "
                                f"{stdout!r}/{exit_code}/{trap}")
                        expected_span = descriptor_trap_span(descriptor)
                        if expected_span is not None:
                            require(expected_span in span,
                                    f"{label}: trap span mismatch: {span!r}")
                    elif sub["execution_mode"] == "aot":
                        elf = build_intrinsic_elf(driver, binary, profile, work,
                                                  cc, ld)
                        obs = observe_intrinsic_elf(
                            elf, profile, sub.get("stdin", "").encode("utf-8"), work)
                        require((obs.stdout, obs.exit, obs.trap) ==
                                (expected_stdout, sub["exit_code"], sub.get("trap")),
                                f"{label}: AOT observable result mismatch: "
                                f"{obs.stdout!r}/{obs.exit}/{obs.trap} "
                                f"diag={obs.diagnostic!r}")
                        expected_span = descriptor_trap_span(descriptor)
                        if expected_span is not None:
                            require(expected_span in obs.diagnostic,
                                    f"{label}: AOT trap span mismatch: "
                                    f"{obs.diagnostic!r}")
                    else:
                        result = run([str(driver.resolve()), str(binary),
                                      "--validate"])
                        if sub["exit_code"] == 71:
                            require(result.returncode == 71,
                                    f"{label}: reserved intrinsic validated")
                        else:
                            require(result.returncode == 0,
                                    f"{label}: intrinsic validation failed")
                        assembly = work / f"{sub['id']}-{profile}-{mode}.s"
                        result = run([str(driver.resolve()), str(binary),
                                      f"--asm={assembly}"])
                        if sub["exit_code"] == 71:
                            require(result.returncode == 71 and not assembly.exists(),
                                    f"{label}: reserved intrinsic emitted an artifact")
                        else:
                            require(result.returncode == 0 and assembly.is_file(),
                                    f"{label}: intrinsic emission failed")
                            key = (sub["id"], profile, mode)
                            if key in assembly_by_mode:
                                require(assembly_by_mode[key] == assembly.read_bytes(),
                                        f"{label}: zero-pass O0/O2 assembly diverged")
                            else:
                                assembly_by_mode[key] = assembly.read_bytes()
                        checked += 1
                    checked += 1
    return checked


def check_intrinsic_driver_rejections(driver: Path, work: Path) -> int:
    bad = work / "bad-intrinsic.tcir"
    bad.write_bytes(b"not-an-intrinsic-descriptor")
    require(run([str(driver.resolve()), str(bad), "--validate"]).returncode == 71,
            "corrupt intrinsic descriptor was accepted")
    require(run([str(driver.resolve()), str(work / "missing.tcir"),
                 "--validate"]).returncode == 70,
            "missing intrinsic descriptor did not fail through I/O")
    _, sub, descriptor = load_intrinsic_cases()[0]
    mismatched = copy.deepcopy(sub)
    mismatched["trap"] = None
    rejected = False
    try:
        validate_intrinsic_expectation(mismatched, descriptor)
    except RuntimeError:
        rejected = True
    require(rejected, "intrinsic sidecar/descriptor expectation mismatch was accepted")
    write_case = next(item for item in load_intrinsic_cases()
                      if item[2]["ir"]["name"] == "TC_INTR_RT_IO_WRITE_INT")
    bad_bits = copy.deepcopy(write_case[2])
    bad_bits["ir"]["params"][2]["value"] = 0x100
    binary = work / "bad-bits.tcir"
    binary.write_bytes(encode_intrinsic_descriptor(
        bad_bits, "aarch64-linux-user", False, "O0"))
    require(run([str(driver.resolve()), str(binary),
                 "--validate"]).returncode == 71,
            "non-zero-extended intrinsic bits were accepted")
    return 4


def check_trap_span(tc_aot: Path, tc_vm: Path, work: Path, cc: str, ld: str) -> int:
    source = work / "trap-span.tc"
    source.write_text("#program\n_ = trap\n", encoding="utf-8")
    vm = run([str(tc_vm.resolve()), "--profile=aarch64-linux-user",
              f"--include={source.parent}", str(source)])
    require(vm.returncode == 1 and b"trap-span.tc:2:5" in vm.stderr,
            f"VM platform-trap span mismatch: {vm.stderr!r}")
    output = work / "trap-span.elf"
    result = build(tc_aot, source, "aarch64-linux-user", output, cc, ld)
    require(result.returncode == 0, "platform-trap span AOT build failed")
    obs = engine.run_elf(output, b"", work / "trap-span.diag", work)
    require(obs.trap == "TC_RE_TRAP" and
            "trap-span.tc:2:5" in obs.diagnostic,
            f"AOT platform-trap span mismatch: {obs.diagnostic!r}")
    return 2


def check_private_symbols(elf: Path) -> int:
    nm = toolchain.which("llvm-nm") or toolchain.which("nm")
    require(nm is not None, "nm is required for the private-symbol audit")
    result = run([nm, str(elf)])
    require(result.returncode == 0 and b"tc_rt_i_" not in result.stdout,
            f"private intrinsic symbol leaked: {result.stdout!r}")
    return 1


def check_function_io(tc_aot: Path, tc_vm: Path, work: Path, cc: str, ld: str) -> int:
    (work / "io_lib.tc").write_text(
        "#lib\n"
        "public func echo(x: int32) int32 then\n"
        "    var y: int32 = read int32\n"
        "    _ = write int32, x\n"
        "    var sum: int32 = add int32, x, y\n"
        "    _ = return sum\n"
        "end\n"
        "public func fail() void then\n"
        "    _ = trap\n"
        "end\n", encoding="utf-8")
    cases = [
        ("function-io", "#program\nimport io_lib\nvar r: int32 = call io_lib.echo, 5\n_ = writeln int32, r\n",
         b"7\n", b"512\n", 0, None),
        ("function-trap", "#program\nimport io_lib\n_ = call io_lib.fail\n",
         b"", b"", 1, "TC_RE_TRAP"),
        ("field-io", "#program\nstruct S then\n    var x: int32\nend\nvar s: S = make S, 0\nunsafe then\n    s.x = read int32\n    _ = write int32, s.x\nend\n",
         b"9\n", b"9", 0, None),
    ]
    checked = 0
    profiles = ("aarch64-linux-user", "aarch64-baremetal",
                "arm32-baremetal", "riscv32-baremetal")
    for name, text, stdin, expected_stdout, expected_exit, expected_trap in cases:
        source = work / f"{name}.tc"
        source.write_text(text, encoding="utf-8")
        for checked_mode in (False, True):
            for vm_profile in ("aarch64-linux-user", "w32"):
                result = run_vm(tc_vm, source, stdin, checked_mode, vm_profile)
                require(result == (expected_stdout, expected_exit, expected_trap),
                        f"{name}/{vm_profile}/{checked_mode}: {result!r}")
                if name == "function-trap":
                    command = [str(tc_vm.resolve()), f"--profile={vm_profile}",
                               f"--include={work}", str(source)]
                    observed = run(command)
                    require(b"io_lib.tc:9:9" in observed.stderr and
                            b"func=fail" in observed.stderr,
                            f"function trap span/identity mismatch: {observed.stderr!r}")
                checked += 1
            for profile in profiles:
                result = run_aot(tc_aot, source, profile, stdin, checked_mode,
                                 work, cc, ld)
                require(result == (expected_stdout, expected_exit, expected_trap),
                        f"{name}/{profile}/{checked_mode}: {result!r}")
                if name == "function-trap" and profile == "aarch64-linux-user":
                    output = work / f"{name}-{profile}-{'checked' if checked_mode else 'release'}.elf"
                    obs = engine.run_elf(output, stdin, work / f"{name}-{profile}.diag", work)
                    require("io_lib.tc:9:9" in obs.diagnostic,
                            f"function trap AOT span mismatch: {obs.diagnostic!r}")
                if name == "function-io" and profile == "aarch64-linux-user" and not checked_mode:
                    output = work / f"{name}-{profile}-release.elf"
                    checked += check_private_symbols(output)
                checked += 1
    return checked


def check_ir(tc_aot: Path, work: Path, cc: str, ld: str) -> int:
    source = work / "ir-io.tc"
    source.write_text(
        "#program\nvar x: int32 = read int32\n_ = write int32, x\n"
        "    _ = writeln bool, true\n", encoding="utf-8")
    dump = work / "ir-io.ir"
    result = run([str(tc_aot.resolve()), "--profile=aarch64-linux-user",
                  "--static-only", f"--dump-ir={dump}", str(source)])
    require(result.returncode == 0, "intrinsic IR control build failed")
    text = dump.read_text(encoding="utf-8")
    for name in ("TC_INTR_RT_IO_READ_INT", "TC_INTR_RT_IO_WRITE_INT",
                 "TC_INTR_RT_PLATFORM_EXIT"):
        require(f"intrinsic.{name}" in text, f"missing intrinsic {name}")
    require(re.search(r" = (read|write|writeln) ", text) is None,
            "source I/O opcode survived intrinsic migration")

    trap = work / "ir-trap.tc"
    trap.write_text("#program\n_ = trap\n", encoding="utf-8")
    trap_dump = work / "ir-trap.ir"
    result = run([str(tc_aot.resolve()), "--profile=aarch64-linux-user",
                  "--static-only", f"--dump-ir={trap_dump}", str(trap)])
    require(result.returncode == 0, "platform trap IR control build failed")
    trap_text = trap_dump.read_text(encoding="utf-8")
    require("intrinsic.TC_INTR_RT_PLATFORM_TRAP" in trap_text and
            "intrinsic.TC_INTR_RT_PLATFORM_EXIT" not in trap_text,
            "platform trap terminator shape is incorrect")
    return 2


def check_case(case, args: argparse.Namespace, cc: str, ld: str,
               work: Path) -> int:
    name, text, stdin, expected_stdout, expected_exit, expected_trap = case
    case_work = work / name
    case_work.mkdir(parents=True, exist_ok=True)
    source = case_work / f"{name}.tc"
    source.write_text(text, encoding="utf-8")
    checked = 0
    profiles = ("aarch64-linux-user", "aarch64-baremetal",
                "arm32-baremetal", "riscv32-baremetal")
    for checked_mode in (False, True):
        vm_results = {}
        for vm_profile in ("aarch64-linux-user", "w32"):
            vm_result = run_vm(args.tc_vm, source, stdin, checked_mode,
                               vm_profile)
            require(vm_result == (expected_stdout, expected_exit, expected_trap),
                    f"{name}/{vm_profile}/{checked_mode}: {vm_result!r}")
            vm_results[vm_profile] = vm_result
            checked += 1
        for profile in profiles:
            aot_result = run_aot(args.tc_aot, source, profile, stdin,
                                 checked_mode, case_work, cc, ld)
            require(aot_result == (expected_stdout, expected_exit, expected_trap),
                    f"{name}/{profile}/{checked_mode}: {aot_result!r}")
            if profile == "aarch64-linux-user":
                require(aot_result == vm_results["aarch64-linux-user"],
                        f"{name}/{checked_mode}: VM/AOT divergence")
            checked += 1
    return checked


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--tc-vm", type=Path, required=True)
    parser.add_argument("--intrinsic-driver", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    try:
        toolchain.install()
        cc = toolchain.which("clang")
        ld = toolchain.which("ld.lld")
        args.work_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="runtime-intrinsics-", dir=args.work_dir) as raw:
            work = Path(raw)
            checked = check_ir(args.tc_aot, work, cc, ld)
            checked += check_trap_span(args.tc_aot, args.tc_vm, work, cc, ld)
            checked += check_function_io(args.tc_aot, args.tc_vm, work, cc, ld)
            checked += check_frozen_intrinsic_fixtures(
                args.intrinsic_driver, work, cc, ld)
            checked += check_intrinsic_driver_rejections(args.intrinsic_driver, work)
            cases = [
                ("read-i32", "#program\nvar x: int32 = read int32\n_ = writeln int32, x\n",
                 b"42\n", b"42\n", 0, None),
                ("read-u8", "#program\nvar x: uint8 = read uint8\n_ = writeln uint8, x\n",
                 b"255\n", b"255\n", 0, None),
                ("read-u32", "#program\nvar x: uint32 = read uint32\n_ = writeln uint32, x\n",
                 b"4294967295\n", b"4294967295\n", 0, None),
                ("read-i64-min", "#program\nvar x: int64 = read int64\n_ = writeln int64, x\n",
                 b"-9223372036854775808\n", b"-9223372036854775808\n", 0, None),
                ("read-bool", "#program\nvar x: bool = read bool\n_ = writeln bool, x\n",
                 b"true\n", b"true\n", 0, None),
                ("read-i8", "#program\nvar x: int8 = read int8\n_ = writeln int8, x\n",
                 b"-8\n", b"-8\n", 0, None),
                ("read-i16", "#program\nvar x: int16 = read int16\n_ = writeln int16, x\n",
                 b"-1234\n", b"-1234\n", 0, None),
                ("read-u16", "#program\nvar x: uint16 = read uint16\n_ = writeln uint16, x\n",
                 b"65530\n", b"65530\n", 0, None),
                ("read-isize", "#program\nvar x: isize = read isize\n_ = writeln isize, x\n",
                 b"-42\n", b"-42\n", 0, None),
                ("read-usize", "#program\nvar x: usize = read usize\n_ = writeln usize, x\n",
                 b"42\n", b"42\n", 0, None),
                ("read-u64", "#program\nvar x: uint64 = read uint64\n_ = writeln uint64, x\n",
                 b"18446744073709551615\n", b"18446744073709551615\n", 0, None),
                ("read-f32", "#program\nvar x: float32 = read float32\n_ = writeln float32, x\n",
                 b"1.5\n", b"1.5\n", 0, None),
                ("read-f64", "#program\nvar x: float64 = read float64\n_ = writeln float64, x\n",
                 b"1.5\n", b"1.5\n", 0, None),
                ("read-i8-bits", "#program\nvar x: int8 = read int8\nvar u: uint8 = bitcast uint8, x\n_ = writeln uint8, u\n",
                 b"-8\n", b"248\n", 0, None),
                ("read-f32-bits", "#program\nvar x: float32 = read float32\nvar u: uint32 = bitcast uint32, x\n_ = writeln uint32, u\n",
                 b"1.5\n", b"1069547520\n", 0, None),
                ("read-f64-bits", "#program\nvar x: float64 = read float64\nvar u: uint64 = bitcast uint64, x\n_ = writeln uint64, u\n",
                 b"1.5\n", b"4609434218613702656\n", 0, None),
                ("read-f32-neg-zero", "#program\nvar x: float32 = read float32\nvar u: uint32 = bitcast uint32, x\n_ = writeln uint32, u\n",
                 b"-0\n", b"2147483648\n", 0, None),
                ("read-f64-neg-zero", "#program\nvar x: float64 = read float64\nvar u: uint64 = bitcast uint64, x\n_ = writeln uint64, u\n",
                 b"-0\n", b"9223372036854775808\n", 0, None),
                ("read-f32-nan", "#program\nvar x: float32 = read float32\nvar u: uint32 = bitcast uint32, x\n_ = writeln uint32, u\n",
                 b"nan\n", b"2143289344\n", 0, None),
                ("read-f64-nan", "#program\nvar x: float64 = read float64\nvar u: uint64 = bitcast uint64, x\n_ = writeln uint64, u\n",
                 b"nan\n", b"9221120237041090560\n", 0, None),
                ("read-i8-range", "#program\nvar x: int8 = read int8\n_ = writeln int8, x\n",
                 b"128\n", b"", 1, "TC_RE_IO"),
                ("read-u8-range", "#program\nvar x: uint8 = read uint8\n_ = writeln uint8, x\n",
                 b"-1\n", b"", 1, "TC_RE_IO"),
                ("write-no-newline", "#program\n_ = write int32, 7\n_ = writeln bool, true\n",
                 b"", b"7true\n", 0, None),
                ("read-discard", "#program\n_ = read int32\n_ = writeln int32, 1\n",
                 b"9\n", b"1\n", 0, None),
                ("read-failure", "#program\n_ = writeln int32, 7\nvar x: int32 = read int32\n_ = writeln int32, x\n",
                 b"", b"7\n", 1, "TC_RE_IO"),
                ("bool-invalid", "#program\nvar x: bool = read bool\n_ = writeln bool, x\n",
                 b"yes\n", b"", 1, "TC_RE_IO"),
                ("source-trap", "#program\n_ = writeln int32, 7\n_ = trap\n",
                 b"", b"7\n", 1, "TC_RE_TRAP"),
                ("normal-exit", "#program\n", b"", b"", 0, None),
                ("conditional-exit",
                 "#program\nlabel loop:\nvar c: bool = copy bool, false\n"
                 "_ = br_if c, loop\n",
                 b"", b"", 0, None),
            ]
            if args.jobs == 1:
                case_results = [check_case(case, args, cc, ld, work)
                                for case in cases]
            else:
                with ThreadPoolExecutor(max_workers=min(args.jobs, len(cases))) as pool:
                    case_results = list(pool.map(
                        lambda case: check_case(case, args, cc, ld, work), cases))
            checked += sum(case_results)
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        print(f"runtime intrinsics: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"result": "PASS", "checks": checked}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
