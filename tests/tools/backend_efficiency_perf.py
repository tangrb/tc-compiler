#!/usr/bin/env python3
"""0.0.49 M0a deterministic guest-instruction and ELF measurement prototype."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures/backend_efficiency"
MANIFEST = FIXTURES / "manifest.json"
PERF_DIR = FIXTURES / "perf_workloads"
PROFILES = ("aarch64-linux-user", "aarch64-baremetal", "arm32-baremetal", "riscv32-baremetal")
TRACE_RE = re.compile(rb"^Trace\s+[0-9]+:\s+0x[0-9a-fA-F]+\s+\[[0-9a-fA-F]+/(?P<pc>[0-9a-fA-F]+)/(?P<insn>[0-9a-fA-F]+)/[0-9a-fA-F]+\](?:\s+[^\r\n]*)?\s*$")
TARGET_INSNS = 1_000_000


class PerfError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise PerfError(message)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tree_hash(paths: list[Path], overrides: dict[str, bytes] | None = None) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths):
        relative = str(path.relative_to(ROOT))
        digest.update(relative.encode("utf-8") + b"\0")
        if overrides is not None and relative in overrides:
            content_hash = hashlib.sha256(overrides[relative]).hexdigest()
        else:
            content_hash = sha256_file(path)
        digest.update(content_hash.encode("ascii") + b"\n")
    return digest.hexdigest()


def run(command: list[str], *, cwd: Path | None = None, input_bytes: bytes = b"",
        timeout: int = 180, allowed: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(command, cwd=cwd, input=input_bytes,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise PerfError(f"command timed out: {command}") from exc
    require(result.returncode in allowed,
            f"command failed ({result.returncode}): {command}\n"
            f"{result.stderr.decode('utf-8', 'replace')[-2000:]}")
    return result


def version(tool: str) -> str:
    result = run([tool, "--version"], timeout=30)
    return (result.stdout + result.stderr).decode("utf-8", "replace").splitlines()[0]


def tool_paths(args: argparse.Namespace) -> dict[str, str]:
    return {"clang": args.clang, "llvm-ar": args.llvm_ar,
            "ld.lld": args.lld, "gdb": args.gdb,
            "qemu-system-aarch64": args.qemu_aarch64,
            "qemu-system-arm": args.qemu_arm,
            "qemu-system-riscv32": args.qemu_riscv}


def tool_records(args: argparse.Namespace) -> dict[str, dict[str, str]]:
    return {name: {"path": path, "version": version(path)}
            for name, path in tool_paths(args).items()}


def parse_trace(path: Path, stop_pc: int | None = None) -> dict:
    count = 0
    duplicates = 0
    last_pc: int | None = None
    stopped = stop_pc is None
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            if line.startswith(b"Stopped execution of TB chain before "):
                continue
            match = TRACE_RE.fullmatch(line.rstrip(b"\r\n"))
            require(match is not None, f"malformed Trace record at {path}:{number}")
            pc = int(match.group("pc"), 16)
            if pc == last_pc:
                duplicates += 1
                continue
            last_pc = pc
            count += 1
            digest.update(line)
            if not stopped and pc == stop_pc:
                stopped = True
                break
    require(count > 0, f"empty Trace log: {path}")
    require(stopped, f"Trace log did not reach the target exit instruction: {path}")
    return {"dynamic_insns": count, "duplicate_trace_records": duplicates,
            "trace_sha256": digest.hexdigest(), "trace_bytes": path.stat().st_size}


def elf_metrics(path: Path) -> dict:
    data = path.read_bytes()
    require(len(data) >= 52 and data[:4] == b"\x7fELF", f"not an ELF file: {path}")
    elf_class, encoding = data[4], data[5]
    require(encoding == 1, "only little-endian ELF is supported")
    require(elf_class in (1, 2), "unsupported ELF class")
    if elf_class == 1:
        require(len(data) >= 52, "truncated ELF32 header")
        e_shoff = struct.unpack_from("<I", data, 32)[0]
        e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", data, 46)
        section_format = "<IIIIIIIIII"
    else:
        require(len(data) >= 64, "truncated ELF64 header")
        e_shoff = struct.unpack_from("<Q", data, 40)[0]
        e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", data, 58)
        section_format = "<IIQQQQIIQQ"
    require(e_shentsize >= struct.calcsize(section_format), "invalid ELF section size")
    require(e_shnum > 0 and e_shstrndx < e_shnum, "extended ELF numbering is unsupported")
    require(e_shoff + e_shentsize * e_shnum <= len(data), "ELF section table is out of bounds")

    def section(index: int) -> tuple[int, ...]:
        return struct.unpack_from(section_format, data, e_shoff + index * e_shentsize)

    sections = [section(index) for index in range(e_shnum)]
    text_bytes = 0
    for values in sections:
        flags, size = values[2], values[5]
        if flags & 0x2 and flags & 0x4:
            text_bytes += size
    return {"elf_class": 32 if elf_class == 1 else 64,
            "text_bytes": text_bytes, "file_bytes": len(data),
            "elf_sha256": hashlib.sha256(data).hexdigest()}


def elf_symbol(path: Path, wanted: str) -> tuple[int, int]:
    data = path.read_bytes()
    require(len(data) >= 52 and data[:4] == b"\x7fELF", f"not an ELF file: {path}")
    elf_class, encoding = data[4], data[5]
    require(encoding == 1 and elf_class in (1, 2), "unsupported ELF class/encoding")
    if elf_class == 1:
        e_shoff = struct.unpack_from("<I", data, 32)[0]
        e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", data, 46)
        section_format = "<IIIIIIIIII"
        symbol_format = "<IIIBBH"
    else:
        e_shoff = struct.unpack_from("<Q", data, 40)[0]
        e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", data, 58)
        section_format = "<IIQQQQIIQQ"
        symbol_format = "<IBBHQQ"
    require(e_shentsize >= struct.calcsize(section_format) and e_shnum > 0 and
            e_shstrndx < e_shnum and e_shoff + e_shentsize * e_shnum <= len(data),
            "invalid ELF section table")

    def section(index: int) -> tuple[int, ...]:
        return struct.unpack_from(section_format, data, e_shoff + index * e_shentsize)

    sections = [section(index) for index in range(e_shnum)]
    for values in sections:
        if values[1] != 2:  # SHT_SYMTAB
            continue
        offset, size, link, entsize = values[4], values[5], values[6], values[9]
        require(link < len(sections) and entsize >= struct.calcsize(symbol_format),
                "invalid ELF symbol table")
        strings = sections[link]
        str_off, str_size = strings[4], strings[5]
        require(str_off + str_size <= len(data) and offset + size <= len(data),
                "ELF symbol/string table is out of bounds")
        table = data[str_off:str_off + str_size]
        for position in range(offset, offset + size, entsize):
            symbol = struct.unpack_from(symbol_format, data, position)
            name_offset = symbol[0]
            value, symbol_size = (symbol[1], symbol[2]) if elf_class == 1 else (symbol[4], symbol[5])
            end = table.find(b"\0", name_offset)
            require(end >= 0, "unterminated ELF symbol name")
            if table[name_offset:end].decode("utf-8", "replace") == wanted:
                return value, symbol_size
    raise PerfError(f"ELF symbol not found: {wanted}")


def elf_read_vaddr(path: Path, address: int, size: int) -> bytes:
    data = path.read_bytes()
    require(len(data) >= 52 and data[:4] == b"\x7fELF", f"not an ELF file: {path}")
    elf_class, encoding = data[4], data[5]
    require(encoding == 1 and elf_class in (1, 2), "unsupported ELF class/encoding")
    if elf_class == 1:
        phoff = struct.unpack_from("<I", data, 28)[0]
        phentsize, phnum = struct.unpack_from("<HH", data, 42)
        ph_format = "<IIIIIIII"
    else:
        phoff = struct.unpack_from("<Q", data, 32)[0]
        phentsize, phnum = struct.unpack_from("<HH", data, 54)
        ph_format = "<IIQQQQQQ"
    require(phentsize >= struct.calcsize(ph_format) and
            phoff + phentsize * phnum <= len(data), "invalid ELF program table")
    for index in range(phnum):
        values = struct.unpack_from(ph_format, data, phoff + index * phentsize)
        if elf_class == 1:
            p_type, p_offset, p_vaddr, _p_paddr, p_filesz = values[:5]
        else:
            p_type, p_offset, p_vaddr, _p_paddr, p_filesz = values[0], values[2], values[3], values[4], values[5]
        if p_type == 1 and p_vaddr <= address and address + size <= p_vaddr + p_filesz:
            start = p_offset + address - p_vaddr
            return data[start:start + size]
    raise PerfError(f"ELF virtual address is not file-backed: 0x{address:x}")


def riscv_exit_pc(path: Path) -> int:
    value, size = elf_symbol(path, "tc_rt_platform_exit")
    code = elf_read_vaddr(path, value, size)
    needle = b"\xb7\x05\x10\x00\x88\xc1"  # lui a1,0x100; sw a0,0(a1)
    offset = code.find(needle)
    require(offset >= 4, "RISC-V finisher store sequence not found")
    return value + offset + 4


def aarch64_exit_pc(path: Path) -> int:
    value, size = elf_symbol(path, "tc_rt_platform_exit")
    code = elf_read_vaddr(path, value, size)
    needle = b"\x02\x00\x00\xd4"  # hvc #0: PSCI SYSTEM_OFF
    offset = code.find(needle)
    require(offset >= 0, "AArch64 PSCI exit sequence not found")
    return value + offset


def aarch64_semihost_exit_pc(path: Path) -> int:
    value, size = elf_symbol(path, "tc_rt_platform_exit")
    code = elf_read_vaddr(path, value, size)
    needle = b"\x00\x00\x5e\xd4"  # hlt #0xf000: semihosting call
    offset = code.find(needle)
    require(offset >= 0, "AArch64 semihosting exit sequence not found")
    return value + offset


def arm32_semihost_exit_pc(path: Path) -> int:
    value, size = elf_symbol(path, "tc_rt_platform_exit")
    value &= ~1  # Thumb function symbols carry the low-bit state marker.
    code = elf_read_vaddr(path, value, size)
    needle = b"\xab\xbe"  # bkpt 0xab: semihosting call
    offset = code.find(needle)
    require(offset >= 0, "ARM32 semihosting exit sequence not found")
    return value + offset


def qemu_command(qemu: str, image: Path, profile: str, work: Path) -> tuple[list[str], bytes, Path | None]:
    work = work.resolve()
    image = image.resolve()
    machine = {"aarch64-linux-user": "virt", "aarch64-baremetal": "virt",
               "arm32-baremetal": "mps2-an500", "riscv32-baremetal": "virt"}[profile]
    cpu = {"aarch64-linux-user": "cortex-a53", "aarch64-baremetal": "cortex-a53",
           "arm32-baremetal": "cortex-m7", "riscv32-baremetal": "rv32"}[profile]
    memory = "16M" if profile == "arm32-baremetal" else "256M"
    trace = work / "trace.log"
    command = [qemu, "-M", machine, "-cpu", cpu, "-m", memory,
               "-display", "none", "-monitor", "none",
               "-accel", "tcg,one-insn-per-tb=on", "-d", "exec", "-D", str(trace)]
    if profile == "aarch64-baremetal":
        record = work / "uart1.txt"
        command += ["-serial", "stdio", "-serial", f"file:{record}"]
        return command + ["-kernel", str(image)], b"TCINTCIN" + struct.pack("<Q", 0), record
    if profile == "riscv32-baremetal":
        command += ["-bios", "none", "-serial", "stdio", "-semihosting"]
        return command + ["-kernel", str(image)], b"TCINTCIN" + struct.pack("<Q", 0), None
    if profile == "arm32-baremetal":
        record = work / "diag.txt"
        stdin_image = work / "stdin.img"
        stdin_image.write_bytes(struct.pack("<Q", 0))
        command += ["-semihosting-config", "enable=on,target=native,chardev=semio",
                    "-chardev", "stdio,id=semio", "-serial", f"file:{record}",
                    "-device", f"loader,file={stdin_image},addr=0x20000000,force-raw=on"]
        return command + ["-kernel", str(image)], b"", record
    record = work / "diag.txt"
    command += ["-semihosting-config", "enable=on,target=native,chardev=semio",
                "-chardev", "stdio,id=semio", "-serial", f"file:{record}"]
    return command + ["-kernel", str(image)], b"", record


def expected_stdout(name: str, iterations: int) -> bytes:
    if name == "empty.tc":
        return b"0\n"
    if name in ("struct_field.tc", "struct_copy.tc"):
        return f"{3 * iterations}\n".encode()
    if name == "call_leaf.tc":
        return f"{iterations * (iterations + 1) // 2}\n".encode()
    if name == "call_nested.tc":
        return f"{iterations * (iterations + 5) // 2}\n".encode()
    if name in ("float_normal_f32.tc", "float_normal_f64.tc", "float_boundary.tc"):
        return f"{iterations}\n".encode()
    if name == "checked_frame.tc":
        return f"{7 * iterations}\n".encode()
    raise PerfError(f"unknown workload {name}")


def build_image(tc_aot: Path, profile: str, name: str, iterations: int, work: Path) -> Path:
    template = (PERF_DIR / name).read_text(encoding="utf-8")
    require("{{ITERATIONS}}" in template or name == "empty.tc",
            f"workload {name} has no iteration token")
    source = work / "root.tc"
    source.write_text(template.replace("{{ITERATIONS}}", str(iterations)), encoding="utf-8")
    image = work / "program.elf"
    run([str(tc_aot.resolve()), f"--profile={profile}", "--emit=elf",
         f"--output={image}", f"--include={PERF_DIR}", str(source)], timeout=180)
    require(image.is_file(), f"AOT did not publish {image}")
    return image


def archive_trace(work: Path) -> dict:
    source = work / "trace.log"
    target = work / "trace.log.gz"
    with source.open("rb") as raw, gzip.open(target, "wb", compresslevel=6) as compressed:
        shutil.copyfileobj(raw, compressed)
    source.unlink()
    return {"trace_gz_sha256": sha256_file(target), "trace_gz_bytes": target.stat().st_size}


def measure_once(tc_aot: Path, qemu: str, profile: str, name: str,
                 iterations: int, work: Path, timeout: int) -> dict:
    work.mkdir(parents=True, exist_ok=True)
    image = build_image(tc_aot, profile, name, iterations, work)
    command, input_bytes, record = qemu_command(qemu, image, profile, work)
    result = run(command, cwd=work, input_bytes=input_bytes, timeout=timeout, allowed=(0, 1))
    expected = expected_stdout(name, iterations)
    require(result.stdout == expected,
            f"{profile}/{name} stdout mismatch: {result.stdout!r} != {expected!r}")
    if record is not None:
        text = record.read_text(encoding="utf-8", errors="replace")
        require("TC-EXIT 0 none" in text, f"{profile}/{name} missing normal exit record")
    else:
        require(b"TC-EXIT 0 none" in result.stderr,
                f"{profile}/{name} missing normal exit record")
    stop_pc = None
    if profile == "riscv32-baremetal":
        stop_pc = riscv_exit_pc(image)
    elif profile == "aarch64-baremetal":
        stop_pc = aarch64_exit_pc(image)
    elif profile == "aarch64-linux-user":
        stop_pc = aarch64_semihost_exit_pc(image)
    elif profile == "arm32-baremetal":
        stop_pc = arm32_semihost_exit_pc(image)
    parsed = parse_trace(work / "trace.log", stop_pc)
    archived = archive_trace(work)
    return {**parsed, **archived, **elf_metrics(image),
            "stdout_sha256": hashlib.sha256(result.stdout).hexdigest()}


def git_output(*args: str) -> str:
    result = run(["git", *args], cwd=ROOT, timeout=30)
    return result.stdout.decode("utf-8", "replace").strip()


def provenance(tc_aot: Path, tools: dict[str, str]) -> dict:
    baseline = git_output("rev-parse", "v0.0.48^{}")
    head = git_output("rev-parse", "HEAD")
    changed = [item for item in git_output(
        "diff", "--name-only", "v0.0.48", "--", "src", "CMakeLists.txt").splitlines()
        if not item.endswith(".md")]
    untracked = git_output("ls-files", "--others", "--exclude-standard", "src").splitlines()
    m0b_files = {
        "src/backend/common/target_caps.h", "src/backend/common/target_caps.c",
        "src/backend/common/opt_facts.h", "src/backend/common/opt_facts.c",
        "src/backend/common/frame_analysis.h", "src/backend/common/frame_analysis.c",
        "src/backend/common/opt_report.h", "src/backend/common/opt_report.c",
    }
    allowed_changed = {"src/backend/arm32/emit.c", "src/CMakeLists.txt"} | m0b_files
    require(set(changed) <= allowed_changed,
            "temporary baseline has unexpected product changes beyond approved M0a/M0b files")
    require(set(untracked) <= m0b_files,
            "temporary baseline has unexpected untracked product files")
    tracked = [item for item in git_output("ls-files", "src", "CMakeLists.txt").splitlines()
               if not item.endswith(".md")]
    source_paths = [ROOT / item for item in tracked + untracked if (ROOT / item).is_file()]
    legacy_paths = [ROOT / item for item in tracked if (ROOT / item).is_file()]
    legacy_cmake = run(["git", "show", "v0.0.48:src/CMakeLists.txt"], cwd=ROOT).stdout
    legacy_hash = tree_hash(legacy_paths, {"src/CMakeLists.txt": legacy_cmake})
    fixture_paths = [path for path in FIXTURES.rglob("*")
                     if path.is_file() and path.name not in {"calibration.json", "manifest.json"}]
    return {
        "baseline_tag": "v0.0.48", "baseline_commit": baseline, "head_commit": head,
        "baseline_patch_files": sorted(set(changed + untracked)),
        "product_source_sha256": tree_hash(source_paths),
        "legacy_product_source_sha256": legacy_hash,
        "fixture_sha256": tree_hash(fixture_paths),
        "tc_aot_sha256": sha256_file(tc_aot),
        "measurement_script_sha256": sha256_file(Path(__file__).resolve()),
        "tools": {name: {"path": path, "version": version(path)}
                  for name, path in sorted(tools.items())},
        "qemu_args": "-accel tcg,one-insn-per-tb=on -d exec -D <log>",
        "environment": {"LC_ALL": "C", "LANG": "C", "TZ": "UTC"},
    }


def perf_subcases() -> list[dict]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    case = next(item for item in manifest["cases"] if item["id"] == "TC-BE-0018")
    return case["subcases"]


def calibrate(args: argparse.Namespace) -> dict:
    tools = {"clang": args.clang, "llvm-ar": args.llvm_ar,
             "ld.lld": args.lld, "gdb": args.gdb,
             "qemu-system-aarch64": args.qemu_aarch64,
             "qemu-system-arm": args.qemu_arm,
             "qemu-system-riscv32": args.qemu_riscv}
    report = {"schema": 1, "kind": "M0a-calibration", "target_insns": TARGET_INSNS,
              "provenance": provenance(args.tc_aot, tools), "profiles": {}}
    qemu_for = {"aarch64-linux-user": args.qemu_aarch64,
                "aarch64-baremetal": args.qemu_aarch64,
                "arm32-baremetal": args.qemu_arm,
                "riscv32-baremetal": args.qemu_riscv}
    work_root = args.work_dir / "calibration"
    for profile in PROFILES:
        print(f"calibrate {profile}", file=sys.stderr)
        empty = measure_once(args.tc_aot, qemu_for[profile], profile, "empty.tc", 1,
                             work_root / profile / "empty", args.timeout)
        target = max(TARGET_INSNS, 100 * empty["dynamic_insns"])
        workloads = {"empty.tc": {"iterations": 1, **empty}}
        for subcase in perf_subcases():
            name = Path(subcase["source"]).name
            if name == "empty.tc":
                continue
            cache: dict[int, dict] = {}

            def count(n: int) -> dict:
                if n not in cache:
                    cache[n] = measure_once(args.tc_aot, qemu_for[profile], profile, name, n,
                                            work_root / profile / f"{name}-{n}", args.timeout)
                return cache[n]

            one = count(1)
            slope = one["dynamic_insns"] - empty["dynamic_insns"]
            require(slope > 0, f"{profile}/{name} has no positive per-iteration slope")
            iterations = max(1, math.ceil(target / slope))
            current = count(iterations)
            while current["dynamic_insns"] < target:
                iterations += max(1, math.ceil((target - current["dynamic_insns"]) / slope))
                current = count(iterations)
            while iterations > 1 and count(iterations - 1)["dynamic_insns"] >= target:
                iterations -= 1
                current = count(iterations)
            require(current["dynamic_insns"] >= target,
                    f"{profile}/{name} calibration missed target")
            require(100 * empty["dynamic_insns"] <= current["dynamic_insns"],
                    f"{profile}/{name} startup ratio exceeds 1%")
            require(iterations == 1 or count(iterations - 1)["dynamic_insns"] < target,
                    f"{profile}/{name} iteration count is not minimal")
            workloads[name] = {"iterations": iterations, **current}
        report["profiles"][profile] = {"empty_dynamic_insns": empty["dynamic_insns"],
                                       "calibration_target_insns": target,
                                       "workloads": workloads}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def check_calibration(path: Path, args: argparse.Namespace, *,
                      require_toolchain: bool = True) -> None:
    calibration = json.loads(path.read_text(encoding="utf-8"))
    require(calibration.get("schema") == 1 and calibration.get("kind") == "M0a-calibration",
            "invalid calibration report")
    recorded = calibration["provenance"]
    require(recorded.get("qemu_args") ==
            "-accel tcg,one-insn-per-tb=on -d exec -D <log>",
            "calibration QEMU arguments drifted")
    require(recorded.get("environment") ==
            {"LC_ALL": "C", "LANG": "C", "TZ": "UTC"},
            "calibration environment drifted")
    recorded_tools = recorded.get("tools")
    require(isinstance(recorded_tools, dict), "invalid calibration tool set")
    for name, current_tool in tool_records(args).items():
        recorded_tool = recorded_tools.get(name)
        require(isinstance(recorded_tool, dict) and
                isinstance(recorded_tool.get("path"), str) and recorded_tool["path"] and
                isinstance(recorded_tool.get("version"), str) and recorded_tool["version"],
                f"invalid calibration tool: {name}")
        if require_toolchain:
            require(recorded_tool == current_tool,
                    f"calibration tool drifted: {name}")
    for profile in PROFILES:
        entry = calibration["profiles"][profile]
        empty = entry["empty_dynamic_insns"]
        target = max(TARGET_INSNS, 100 * empty)
        require(entry["calibration_target_insns"] == target,
                f"{profile} calibration target mismatch")
        for name, item in entry["workloads"].items():
            if name == "empty.tc":
                continue
            require(item["dynamic_insns"] >= target,
                    f"{profile}/{name} is below the calibration target")
            require(100 * empty <= item["dynamic_insns"],
                    f"{profile}/{name} startup ratio exceeds 1%")
    for subcase in perf_subcases():
        name = Path(subcase["source"]).name
        for profile in PROFILES:
            require(subcase["iterations"][profile] ==
                    calibration["profiles"][profile]["workloads"][name]["iterations"],
                    f"manifest iteration mismatch for {profile}/{name}")


def run_ordered(items, worker, jobs: int):
    if jobs < 1:
        raise ValueError("jobs must be positive")
    if jobs == 1 or len(items) < 2:
        return [worker(item) for item in items]
    with ThreadPoolExecutor(max_workers=min(jobs, len(items))) as pool:
        return list(pool.map(worker, items))


def check_profile(args: argparse.Namespace, profile: str, calibration: dict,
                  qemu_for: dict[str, str], work_root: Path) -> tuple[str, dict]:
    print(f"check {profile}", file=sys.stderr)
    entry = calibration["profiles"][profile]
    results = {}
    for name in ("empty.tc", "struct_field.tc"):
        iterations = entry["workloads"][name]["iterations"]
        repeats = [measure_once(args.tc_aot, qemu_for[profile], profile, name, iterations,
                                work_root / profile / f"{name}-{index}", args.timeout)
                   for index in range(3)]
        counts = {item["dynamic_insns"] for item in repeats}
        require(len(counts) == 1, f"{profile}/{name} repeated counts differ: {counts}")
        cross = measure_once(args.tc_aot, qemu_for[profile], profile, name, iterations,
                             work_root / "cross-root" / profile / name, args.timeout)
        require(cross["dynamic_insns"] == repeats[0]["dynamic_insns"] and
                cross["elf_sha256"] == repeats[0]["elf_sha256"],
                f"{profile}/{name} cross-root result differs")
        results[name] = {"repeats": repeats, "cross_root": cross}
    startup = results["empty.tc"]["repeats"][0]["dynamic_insns"]
    workload = results["struct_field.tc"]["repeats"][0]["dynamic_insns"]
    baseline_workload = entry["workloads"]["struct_field.tc"]["dynamic_insns"]
    require(100 * startup <= baseline_workload,
            f"{profile} startup ratio exceeds 1% of the frozen baseline workload")
    return profile, {"startup_ratio": startup / workload,
                     "baseline_startup_ratio": startup / baseline_workload,
                     "results": results}


def check(args: argparse.Namespace) -> dict:
    check_calibration(args.calibration, args, require_toolchain=False)
    calibration = json.loads(args.calibration.read_text(encoding="utf-8"))
    qemu_for = {"aarch64-linux-user": args.qemu_aarch64,
                "aarch64-baremetal": args.qemu_aarch64,
                "arm32-baremetal": args.qemu_arm,
                "riscv32-baremetal": args.qemu_riscv}
    report = {"schema": 1, "kind": "M0a-protocol-check",
              "provenance": calibration["provenance"],
              "measurement_provenance": {
                  "tools": tool_records(args),
                  "qemu_args": "-accel tcg,one-insn-per-tb=on -d exec -D <log>",
                  "environment": {"LC_ALL": "C", "LANG": "C", "TZ": "UTC"},
              },
              "profiles": {}}
    work_root = args.work_dir / "protocol-check"
    results = run_ordered(
        PROFILES,
        lambda profile: check_profile(args, profile, calibration, qemu_for, work_root),
        args.jobs)
    for profile, value in results:
        report["profiles"][profile] = value
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def synthetic_elf(elf_class: int) -> bytes:
    if elf_class == 32:
        header_size, section_size, section_format = 52, 40, "<IIIIIIIIII"
        shoff = header_size
        total = shoff + 3 * section_size + 0x1334
        data = bytearray(total)
        data[:16] = b"\x7fELF\x01\x01\x01" + b"\0" * 9
        struct.pack_into("<HHIIIIIHHHHHH", data, 16, 2, 0, 1, 0, 0, shoff, 0,
                         header_size, 0, 0, section_size, 3, 0)
        struct.pack_into(section_format, data, shoff + section_size,
                         0, 0, 6, 0, 0, 0x1234, 0, 0, 0, 0)
        struct.pack_into(section_format, data, shoff + 2 * section_size,
                         0, 0, 0, 0, 0, 0x100, 0, 0, 0, 0)
        return bytes(data)
    header_size, section_size, section_format = 64, 64, "<IIQQQQIIQQ"
    shoff = header_size
    total = shoff + 3 * section_size + 0x1334
    data = bytearray(total)
    data[:16] = b"\x7fELF\x02\x01\x01" + b"\0" * 9
    struct.pack_into("<HHIQQQIHHHHHH", data, 16, 2, 0, 1, 0, 0, shoff, 0,
                     header_size, 0, 0, section_size, 3, 0)
    struct.pack_into(section_format, data, shoff + section_size,
                     0, 0, 6, 0, 0, 0x1234, 0, 0, 0, 0)
    struct.pack_into(section_format, data, shoff + 2 * section_size,
                     0, 0, 0, 0, 0, 0x100, 0, 0, 0, 0)
    return bytes(data)


def selftest() -> dict:
    import tempfile
    with tempfile.TemporaryDirectory(prefix="tc-be-perf-") as temporary:
        root = Path(temporary)
        trace = root / "trace.log"
        trace.write_bytes(b"Trace 0: 0x80000000 [00000000/00000000/00000013/00000000]\n"
                          b"Trace 0: 0x80000004 [00000000/00000004/00000013/00000000]\n")
        require(parse_trace(trace)["dynamic_insns"] == 2, "Trace parser count mismatch")
        trace.write_bytes(b"Trace 0: 0x80000000 [00000000/0000000080000000/00000013/00000000]\n"
                          b"Trace 0: 0x80000000 [00000000/0000000080000000/00000013/00000000]\n"
                          b"Trace 0: 0x80000004 [00000000/0000000080000004/c188/00000000]\n"
                          b"Trace 0: 0x80000006 [00000000/0000000080000006/a001/00000000]\n")
        stopped = parse_trace(trace, 0x80000004)
        require(stopped["dynamic_insns"] == 2, "Trace exit-boundary count mismatch")
        require(stopped["duplicate_trace_records"] == 1,
                "Trace duplicate-record count mismatch")
        trace.write_bytes(b"Trace 0: broken\n")
        try:
            parse_trace(trace)
        except PerfError:
            pass
        else:
            raise PerfError("Trace parser accepted a malformed record")
        for elf_class in (32, 64):
            path = root / f"sample{elf_class}.elf"
            path.write_bytes(synthetic_elf(elf_class))
            metrics = elf_metrics(path)
            require(metrics["text_bytes"] == 0x1234,
                    f"ELF{elf_class} text_bytes mismatch")
            require(metrics["file_bytes"] == path.stat().st_size,
                    f"ELF{elf_class} file_bytes mismatch")
    return {"trace_cases": 2, "elf_classes": [32, 64]}


def add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--tc-aot", type=Path)
    parser.add_argument("--clang")
    parser.add_argument("--llvm-ar")
    parser.add_argument("--lld")
    parser.add_argument("--gdb")
    parser.add_argument("--qemu-aarch64")
    parser.add_argument("--qemu-arm")
    parser.add_argument("--qemu-riscv")
    parser.add_argument("--work-dir", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--jobs", type=int, default=1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--selftest", action="store_true")
    mode.add_argument("--calibrate", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--calibration", type=Path)
    add_common(parser)
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if not args.selftest:
        for name in ("tc_aot", "clang", "llvm_ar", "lld", "gdb", "qemu_aarch64",
                     "qemu_arm", "qemu_riscv", "work_dir", "output"):
            require(getattr(args, name) is not None, f"--{name.replace('_', '-')} is required")
        if args.check:
            require(args.calibration is not None, "--check requires --calibration")
    try:
        if args.selftest:
            result = selftest()
        elif args.calibrate:
            result = calibrate(args)
        else:
            result = check(args)
    except (PerfError, OSError, ValueError, KeyError) as exc:
        print(f"backend-efficiency perf: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, "result": result}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
