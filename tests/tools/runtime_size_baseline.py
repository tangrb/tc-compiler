#!/usr/bin/env python3
"""Fixed-fixture runtime size baseline and independent artifact inspection."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

from script_metrics import ScriptMetrics

PROFILES = ("aarch64-linux-user", "aarch64-baremetal", "arm32-baremetal",
            "riscv32-baremetal")
MACHINES = {"aarch64-linux-user": 183, "aarch64-baremetal": 183,
            "arm32-baremetal": 40, "riscv32-baremetal": 243}
CASE_IDS = [f"TC-SIZE-S11-{number:04d}" for number in range(1, 16)]
METRICS = ScriptMetrics("runtime_size_baseline")
B1_SOURCE_COMMIT = "06d5b623fb9d63157d39f6010e4bc473bf6db4fc"
B1_SHA256 = "6d1cfad5c7c436628900344507ddbde93bd97c922fb7ba6dc7e22a58979ec4af"


def fail(message: str) -> None:
    raise RuntimeError(message)


def run(command: list[str], timeout: int, stdin: bytes = b"") -> subprocess.CompletedProcess:
    try:
        return METRICS.run(command, input=stdin, capture_output=True,
                           timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        fail(f"command timed out after {timeout}s: {' '.join(command)}")
    except OSError as exc:
        fail(f"cannot execute {command[0]}: {exc}")
    raise AssertionError("unreachable")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_cases(fixtures: Path) -> list[dict]:
    manifest_path = fixtures / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        fail(f"cannot read fixture manifest: {exc}")
    if manifest.get("schema") != 1:
        fail("fixture manifest schema must be 1")
    cases = manifest.get("cases")
    if not isinstance(cases, list) or len(cases) != len(CASE_IDS):
        fail(f"fixture manifest must contain {len(CASE_IDS)} cases")
    result = []
    directories = set()
    for expected_id, case in zip(CASE_IDS, cases):
        if not isinstance(case, dict) or case.get("id") != expected_id:
            fail(f"fixture case order/id must be {expected_id}")
        directory = case.get("directory")
        if not isinstance(directory, str) or not re.fullmatch(r"[a-z0-9_]+", directory):
            fail(f"{expected_id}: invalid directory")
        if directory in directories:
            fail(f"{expected_id}: duplicate directory {directory}")
        directories.add(directory)
        root = fixtures / directory
        required = ("root.tc", "stdin.bin", "stdout.bin", "trap", "exit")
        for name in required:
            if not (root / name).is_file():
                fail(f"{expected_id}: missing {name}")
        trap = (root / "trap").read_text(encoding="ascii").strip() or "none"
        if trap != "none" and not re.fullmatch(r"TC_RE_[A-Z0-9_]+", trap):
            fail(f"{expected_id}: invalid trap sidecar")
        try:
            exit_status = int((root / "exit").read_text(encoding="ascii").strip())
        except ValueError:
            fail(f"{expected_id}: invalid exit sidecar")
        if exit_status not in (0, 1):
            fail(f"{expected_id}: unsupported exit sidecar {exit_status}")
        checked = case.get("checked")
        if not isinstance(checked, bool):
            fail(f"{expected_id}: checked must be boolean")
        result.append({**case, "path": root, "trap": trap,
                       "exit_status": exit_status,
                       "stdin": (root / "stdin.bin").read_bytes(),
                       "stdout": (root / "stdout.bin").read_bytes()})
    return result


def observed_trap(stderr: bytes) -> str:
    match = re.search(rb"\b(TC_RE_[A-Z0-9_]+)\b", stderr)
    return match.group(1).decode("ascii") if match else "none"


def check_process(result: subprocess.CompletedProcess, case: dict,
                  native: bool = False, native_profile: str | None = None) -> None:
    expected_code = case["exit_status"]
    if native and native_profile is None:
        fail("native process checking requires a profile")
    allowed = {expected_code}
    # QEMU semihosting/PSCI does not expose a reliable process status here;
    # the RISC-V test finisher does, so only that profile is status-authoritative.
    if native and native_profile != "riscv32-baremetal":
        allowed = {0, 1}
    if result.returncode not in allowed:
        fail(f"{case['id']}: exit {result.returncode}, expected {sorted(allowed)}; "
             f"stderr={result.stderr.decode(errors='replace')[-2000:]}")
    if result.stdout != case["stdout"]:
        fail(f"{case['id']}: stdout {result.stdout!r}, expected {case['stdout']!r}")
    trap = observed_trap(result.stderr)
    if native:
        records = re.findall(rb"^TC-EXIT (\d+) (TC_RE_[A-Z0-9_]+|none)$",
                             result.stderr, re.MULTILINE)
        expected_record = f"{expected_code} {case['trap']}".encode("ascii")
        if not records or list(records[-1]) != expected_record.split():
            fail(f"{case['id']}: native TC-EXIT record does not match {expected_record!r}")
    if trap != case["trap"]:
        fail(f"{case['id']}: trap {trap}, expected {case['trap']}; "
             f"stderr={result.stderr.decode(errors='replace')[-2000:]}")


def _check_range(data: bytes, offset: int, size: int, label: str) -> None:
    if offset < 0 or size < 0 or offset > len(data) or size > len(data) - offset:
        fail(f"{label} lies outside the artifact")


def elf_info(data: bytes) -> dict:
    if len(data) < 16 or data[:4] != b"\x7fELF":
        fail("artifact is not ELF")
    elf_class, endian = data[4], data[5]
    if elf_class not in (1, 2) or endian != 1:
        fail("only ELF32/ELF64 little-endian artifacts are supported")
    is64 = elf_class == 2
    header_size = 64 if is64 else 52
    if len(data) < header_size:
        fail("truncated ELF header")
    header_format = "<HHIQQQIHHHHHH" if is64 else "<HHIIIIIHHHHHH"
    header = struct.unpack_from(header_format, data, 16)
    (etype, machine, _, entry, phoff, shoff, _, _, phentsize, phnum,
     shentsize, shnum, shstr_index) = header
    sections = {}
    minimum_section_size = 64 if is64 else 40
    if shnum:
        if shentsize < minimum_section_size:
            fail("ELF section-header entry is too small")
        _check_range(data, shoff, shnum * shentsize, "ELF section table")
        for index in range(shnum):
            offset = shoff + index * shentsize
            fields = struct.unpack_from(
                "<IIQQQQIIQQ" if is64 else "<IIIIIIIIII", data, offset)
            name_offset, sh_type, _, sh_addr, sh_offset, sh_size = fields[:6]
            sh_addralign = fields[8]
            if sh_type != 8 and sh_size:
                _check_range(data, sh_offset, sh_size,
                             f"ELF section {index} data")
            sections[index] = (name_offset, sh_type, sh_addr, sh_offset, sh_size,
                               sh_addralign)
    if shstr_index >= shnum:
        fail("ELF section-name string-table index is out of range")
    names = b""
    if shstr_index in sections:
        _, sh_type, _, offset, size, _ = sections[shstr_index]
        if sh_type != 3:
            fail("ELF section-name string table has the wrong type")
        _check_range(data, offset, size, "ELF section-name string table")
        names = data[offset:offset + size]
    named = {}
    for index, (name_offset, sh_type, address, offset, size,
                section_align) in sections.items():
        if name_offset >= len(names):
            if name_offset != 0 or names:
                fail(f"ELF section {index} name is outside the string table")
            name = ""
        else:
            end = names.find(b"\0", name_offset)
            if end < 0:
                fail(f"ELF section {index} name is not NUL-terminated")
            name = names[name_offset:end].decode("ascii", errors="strict")
        if name:
            if name in named:
                fail(f"duplicate ELF section name: {name}")
            named[name] = {"index": index, "type": sh_type,
                           "address": address, "offset": offset, "size": size,
                           "align": section_align,
                           "sha256": sha256(data[offset:offset + size])}
    loads = []
    minimum_program_size = 56 if is64 else 32
    if phnum:
        if phentsize < minimum_program_size:
            fail("ELF program-header entry is too small")
        _check_range(data, phoff, phnum * phentsize, "ELF program table")
        for index in range(phnum):
            offset = phoff + index * phentsize
            fields = struct.unpack_from(
                "<IIQQQQQQ" if is64 else "<IIIIIIII", data, offset)
            if is64:
                p_type, _, p_offset, _, _, p_filesz, _, p_align = fields
            else:
                p_type, p_offset, _, _, p_filesz, _, _, p_align = fields
            if p_type == 1:
                _check_range(data, p_offset, p_filesz, "ELF PT_LOAD file range")
                loads.append({"offset": p_offset, "file_size": p_filesz,
                              "align": p_align})
    return {"elf_class": elf_class, "type": etype, "machine": machine,
            "entry": entry, "sha256": sha256(data), "bytes": len(data),
            "sections": named, "load_segments": loads}


def validate_b1_elf(info: dict, label: str) -> None:
    loads = info.get("load_segments")
    if not loads:
        fail(f"{label}: ELF has no PT_LOAD segments")
    if any(load.get("align") != 4096 for load in loads):
        fail(f"{label}: every PT_LOAD segment must be 4 KiB aligned")


def parse_archive_nm(text: str) -> dict[str, dict[str, set[str]]]:
    members: dict[str, dict[str, set[str]]] = {}
    current = None
    for line in text.splitlines():
        if line.endswith(":"):
            current = line[:-1]
            members.setdefault(current, {"defined": set(), "undefined": set()})
        elif current and line.strip():
            fields = line.split()
            symbol = fields[-1]
            if fields[0] == "U":
                members[current]["undefined"].add(symbol)
            else:
                members[current]["defined"].add(symbol)
    return members


def parse_undefined_nm(text: str) -> set[str]:
    return {line.split()[-1] for line in text.splitlines()
            if line.strip() and not line.endswith(":")}


def archive_closure_from_symbols(
        undefined: set[str],
        members: dict[str, dict[str, set[str]]]) -> list[str]:
    providers = {}
    for member, symbols in members.items():
        for symbol in symbols["defined"]:
            providers.setdefault(symbol, set()).add(member)
    pending = list(undefined)
    selected = set()
    while pending:
        symbol = pending.pop()
        for member in providers.get(symbol, ()):
            if member not in selected:
                selected.add(member)
                pending.extend(members[member]["undefined"])
    return sorted(Path(member).name for member in selected)


def archive_members(archive: Path, nm: str) -> dict[str, dict[str, set[str]]]:
    result = subprocess.run([nm, "--extern-only", str(archive)],
                            capture_output=True, text=True, check=False)
    if result.returncode != 0:
        fail(f"llvm-nm archive scan failed: {result.stderr.strip()}")
    return parse_archive_nm(result.stdout)


def undefined_symbols(obj: Path, nm: str) -> set[str]:
    result = subprocess.run([nm, "--undefined-only", str(obj)], capture_output=True,
                            text=True, check=False)
    if result.returncode != 0:
        fail(f"llvm-nm object scan failed: {result.stderr.strip()}")
    return parse_undefined_nm(result.stdout)


def archive_closure(obj: Path, archive: Path, nm: str,
                    members: dict[str, dict[str, set[str]]] | None = None) -> list[str]:
    if members is None:
        members = archive_members(archive, nm)
    return archive_closure_from_symbols(undefined_symbols(obj, nm), members)


def qemu_command(qemu: str, image: Path, profile: str, work: Path,
                 stdin: bytes) -> tuple[list[str], bytes, Path | None]:
    machine = {"aarch64-baremetal": "virt", "arm32-baremetal": "mps2-an500",
               "riscv32-baremetal": "virt", "aarch64-linux-user": "virt"}[profile]
    cpu = {"aarch64-baremetal": "cortex-a53", "arm32-baremetal": "cortex-m7",
           "riscv32-baremetal": "rv32", "aarch64-linux-user": "cortex-a53"}[profile]
    memory = "16M" if profile == "arm32-baremetal" else "256M"
    command = [qemu, "-machine", machine, "-cpu", cpu, "-m", memory,
               "-display", "none", "-monitor", "none"]
    frame = b"TCINTCIN" + struct.pack("<Q", len(stdin)) + stdin
    diagnostic = work / "native-diagnostic.txt"
    if profile == "aarch64-baremetal":
        command += ["-serial", "stdio", "-serial", f"file:{diagnostic}"]
        return command + ["-kernel", str(image)], frame, diagnostic
    if profile == "riscv32-baremetal":
        command += ["-bios", "none", "-serial", "stdio", "-semihosting"]
        return command + ["-kernel", str(image)], frame, None
    if profile == "arm32-baremetal":
        image_path = work / "stdin.img"
        image_path.write_bytes(struct.pack("<Q", len(stdin)) + stdin)
        command += ["-semihosting-config", "enable=on,target=native,chardev=semio",
                    "-chardev", "stdio,id=semio", "-serial", f"file:{diagnostic}",
                    "-device", f"loader,file={image_path},addr=0x20000000,force-raw=on"]
        return command + ["-kernel", str(image)], b"", diagnostic
    image_path = work / "stdin.img"
    image_path.write_bytes(struct.pack("<Q", len(stdin)) + stdin)
    command += ["-semihosting-config", "enable=on,target=native,chardev=semio",
                "-chardev", "stdio,id=semio", "-serial", f"file:{diagnostic}",
                "-device", f"loader,file={image_path},addr=0x41000000,force-raw=on"]
    return command + ["-kernel", str(image)], b"", diagnostic


def emit_case(case: dict, profile: str, tc_aot: Path, work: Path,
              repeat: int, nm: str | None, timeout: int, kind: str,
              archive_members_cache: dict | None = None) -> dict:
    root = case["path"]
    source = root / "root.tc"
    common = [str(tc_aot.resolve()), f"--profile={profile}"]
    if case["checked"]:
        common.append("--checked")
    outputs = {}
    for emit_kind in ("asm", "obj", "elf", "flat"):
        path = work / f"{case['id']}.{emit_kind}"
        result = run(common + [f"--emit={emit_kind}", f"--output={path}", str(source)],
                     timeout)
        if result.returncode != 0:
            fail(f"{case['id']}: {emit_kind} emission failed: "
                 f"{result.stderr.decode(errors='replace')[-2000:]}")
        outputs[emit_kind] = path
    first_elf = outputs["elf"].read_bytes()
    if repeat > 1:
        repeated = work / f"{case['id']}.repeat.elf"
        result = run(common + ["--emit=elf", f"--output={repeated}", str(source)], timeout)
        if result.returncode != 0 or repeated.read_bytes() != first_elf:
            fail(f"{case['id']}: repeated ELF is not byte-identical")
    info = elf_info(first_elf)
    if info["machine"] != MACHINES[profile]:
        fail(f"{case['id']}: ELF machine {info['machine']} does not match {profile}")
    if info["type"] != 2:
        fail(f"{case['id']}: ELF is not ET_EXEC")
    if kind == "B1":
        validate_b1_elf(info, case["id"])
    if "_start" not in info["sections"] and ".text" not in info["sections"]:
        fail(f"{case['id']}: ELF has no code section")
    record = {
        "asm_bytes": outputs["asm"].stat().st_size,
        "obj_bytes": outputs["obj"].stat().st_size,
        "elf_bytes": info["bytes"], "elf_sha256": info["sha256"],
        "flat_bytes": outputs["flat"].stat().st_size,
        "flat_sha256": sha256(outputs["flat"].read_bytes()),
        "elf": info,
    }
    if nm:
        runtime = Path(os.environ.get(
            "TC_RUNTIME_ARCHIVE",
            str(tc_aot.resolve().parent / "resources" / "runtimes" /
                {"aarch64-linux-user": "libtc_aarch64_runtime.a",
                 "aarch64-baremetal": "libtc_aarch64_baremetal_runtime.a",
                 "arm32-baremetal": "libtc_arm32_runtime.a",
                 "riscv32-baremetal": "libtc_riscv32_runtime.a"}[profile])))
        if not runtime.is_file():
            fail(f"runtime archive missing: {runtime}")
        members = None
        if archive_members_cache is not None:
            members = archive_members_cache.get(profile)
        record["archive_closure"] = archive_closure(
            outputs["obj"], runtime, nm, members)
    return record


def collect(args: argparse.Namespace, cases: list[dict]) -> dict:
    report = {
        "schema": 1, "kind": args.kind, "profiles": list(args.profiles),
        "timing_is_threshold": False, "fixture_manifest_sha256":
            sha256((args.fixtures / "manifest.json").read_bytes()),
        "cases": [],
    }
    with tempfile.TemporaryDirectory(prefix=f"tc-size-{args.kind.lower()}-",
                                     dir=args.work_dir) as temporary:
        root = Path(temporary)
        archive_cache = {}
        if args.llvm_nm:
            resources = args.tc_aot.resolve().parent / "resources" / "runtimes"
            for profile in args.profiles:
                runtime = resources / {
                    "aarch64-linux-user": "libtc_aarch64_runtime.a",
                    "aarch64-baremetal": "libtc_aarch64_baremetal_runtime.a",
                    "arm32-baremetal": "libtc_arm32_runtime.a",
                    "riscv32-baremetal": "libtc_riscv32_runtime.a",
                }[profile]
                if not runtime.is_file():
                    fail(f"runtime archive missing: {runtime}")
                archive_cache[profile] = archive_members(runtime, args.llvm_nm)

        def collect_one(task):
            profile, case = task
            work = root / profile / case["directory"]
            work.mkdir(parents=True)
            vm = [str(args.tc_vm.resolve()), f"--profile={profile}"]
            if case["checked"]:
                vm.append("--checked")
            source = str(case["path"] / "root.tc")
            static = run(vm + ["--static-only", source], args.timeout)
            if static.returncode != 0:
                fail(f"{case['id']}: static check failed: "
                     f"{static.stderr.decode(errors='replace')[-2000:]}")
            executed = run(vm + [source], args.timeout, case["stdin"])
            check_process(executed, case)
            item = {"id": case["id"], "directory": case["directory"],
                    "profile": profile, "checked": case["checked"],
                    "source_sha256": sha256((case["path"] / "root.tc").read_bytes()),
                    "vm_exit": executed.returncode,
                    "vm_trap": observed_trap(executed.stderr),
                    "vm_stdout_sha256": sha256(executed.stdout)}
            item.update(emit_case(case, profile, args.tc_aot, work,
                                  args.repeat, args.llvm_nm, args.timeout,
                                  args.kind, archive_cache))
            if args.qemu:
                command, native_stdin, diagnostic = qemu_command(
                    args.qemu, work / f"{case['id']}.elf", profile, work,
                    case["stdin"])
                native = run(command, args.timeout, native_stdin)
                stderr = native.stderr
                if diagnostic is not None and diagnostic.is_file():
                    stderr += diagnostic.read_bytes()
                native.stderr = stderr
                check_process(native, case, native=True, native_profile=profile)
                item["native_exit"] = native.returncode
                item["native_trap"] = observed_trap(native.stderr)
            return item

        tasks = [(profile, case) for profile in args.profiles for case in cases]
        if args.jobs == 1:
            results = [collect_one(task) for task in tasks]
        else:
            with ThreadPoolExecutor(max_workers=min(args.jobs, len(tasks))) as pool:
                results = list(pool.map(collect_one, tasks))
        for item in results:
            report["cases"].append(item)
            print(f"{args.kind} {item['profile']} {item['id']}: "
                  f"elf={item['elf_bytes']} "
                  f"bss={item['elf']['sections'].get('.bss', {}).get('size', 0)}",
                  file=sys.stderr)
    return report


def check_fixtures(fixtures: Path) -> int:
    cases = load_cases(fixtures)
    repo = fixtures.resolve().parents[2]
    plan = (repo / "docs" / "plans" / "TC开发计划-0.0.48.md").read_text(encoding="utf-8")
    actual = {path.name for path in fixtures.iterdir()
              if path.is_dir() and not path.name.startswith(".")}
    expected = {case["directory"] for case in cases}
    if actual != expected:
        fail(f"fixture directories differ: missing={sorted(expected - actual)}, "
             f"extra={sorted(actual - expected)}")
    for case in cases:
        if case["id"] not in plan or f"`{case['directory']}/`" not in plan:
            fail(f"{case['id']}: missing development-plan traceability")
        for name in ("root.tc", "stdin.bin", "stdout.bin", "trap", "exit"):
            if (case["path"] / name).is_symlink():
                fail(f"{case['id']}: fixture sidecar must not be a symlink")
    print(f"runtime size fixtures: {len(cases)} cases and sidecars verified")
    return 0


def load_size_report(path: Path, kind: str) -> dict:
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        fail(f"cannot read size report {path}: {exc}")
    if not isinstance(report, dict) or report.get("schema") != 1 or \
            report.get("kind") != kind:
        fail(f"{path}: expected schema 1 {kind} report")
    cases = report.get("cases")
    if not isinstance(cases, list) or len(cases) != len(PROFILES) * len(CASE_IDS):
        fail(f"{path}: expected exactly 60 profile/case records")
    expected = {(profile, case_id) for profile in PROFILES for case_id in CASE_IDS}
    seen = set()
    for item in cases:
        if not isinstance(item, dict):
            fail(f"{path}: malformed case record")
        key = (item.get("profile"), item.get("id"))
        if key not in expected or key in seen:
            fail(f"{path}: unexpected or duplicate case {key}")
        seen.add(key)
        elf_bytes = item.get("elf_bytes")
        if not isinstance(item.get("checked"), bool) or \
                not isinstance(item.get("source_sha256"), str) or \
                not isinstance(elf_bytes, int) or isinstance(elf_bytes, bool) or \
                elf_bytes < 0 or not isinstance(item.get("elf"), dict):
            fail(f"{path}: malformed case fields for {key}")
        sections = item["elf"].get("sections")
        if not isinstance(sections, dict):
            fail(f"{path}: malformed ELF sections for {key}")
        bss = sections.get(".bss", {})
        bss_size = bss.get("size", 0) if isinstance(bss, dict) else None
        if not isinstance(bss_size, int) or isinstance(bss_size, bool) or bss_size < 0:
            fail(f"{path}: malformed BSS size for {key}")
    if seen != expected:
        fail(f"{path}: incomplete profile/case coverage")
    return report


def compare_b1(baseline_path: Path, final_path: Path,
               expected_digest: str | None = B1_SHA256) -> dict:
    if expected_digest is not None:
        actual_digest = sha256(baseline_path.read_bytes())
        if actual_digest != expected_digest:
            fail("B1 report digest does not match the reviewed baseline")
    baseline = load_size_report(baseline_path, "B1")
    final = load_size_report(final_path, "final")
    provenance = baseline.get("provenance")
    if not isinstance(provenance, dict) or \
            provenance.get("stage") != "M1" or \
            provenance.get("source_commit") != B1_SOURCE_COMMIT:
        fail("B1 report lacks the required M1 source provenance")
    if baseline.get("fixture_manifest_sha256") != final.get("fixture_manifest_sha256"):
        fail("B1 and final reports use different fixture manifests")
    before = {(item["profile"], item["id"]): item for item in baseline["cases"]}
    after = {(item["profile"], item["id"]): item for item in final["cases"]}
    comparisons = []
    strict_bss_decrease = set()
    for profile in PROFILES:
        for case_id in CASE_IDS:
            key = (profile, case_id)
            old, new = before[key], after[key]
            if old["checked"] != new["checked"] or \
                    old["source_sha256"] != new["source_sha256"]:
                fail(f"{key}: source or checked mode changed between B1 and final")
            old_bss = old["elf"]["sections"].get(".bss", {}).get("size", 0)
            new_bss = new["elf"]["sections"].get(".bss", {}).get("size", 0)
            if new_bss < old_bss:
                strict_bss_decrease.add(profile)
            directory = old["directory"]
            if directory in {"min_int", "struct", "call_heavy"} and \
                    new["elf_bytes"] > old["elf_bytes"]:
                fail(f"{key}: final ELF exceeds B1 ({new['elf_bytes']} > {old['elf_bytes']})")
            if directory in {"min_int", "io_read_int"} and new_bss > old_bss:
                fail(f"{key}: final BSS exceeds B1 ({new_bss} > {old_bss})")
            comparisons.append({"profile": profile, "id": case_id,
                                "b1_elf_bytes": old["elf_bytes"],
                                "final_elf_bytes": new["elf_bytes"],
                                "b1_bss_bytes": old_bss, "final_bss_bytes": new_bss})
    missing = sorted(set(PROFILES) - strict_bss_decrease)
    if missing:
        fail(f"no strict BSS decrease for profile(s): {missing}")
    return {"schema": 1, "kind": "B1-to-final", "strict_bss_decrease": True,
            "comparisons": comparisons}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tc-vm", type=Path)
    parser.add_argument("--tc-aot", type=Path)
    parser.add_argument("--fixtures", type=Path)
    parser.add_argument("--check-fixtures", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--kind", choices=("B0", "B1", "final"), default="B0")
    parser.add_argument("--compare-b1", type=Path,
                        help="compare a final report against the saved B1 report")
    parser.add_argument("--work-dir", type=Path)
    parser.add_argument("--profiles", nargs="+", choices=PROFILES, default=list(PROFILES))
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--llvm-nm", type=Path)
    parser.add_argument("--qemu", type=Path)
    args = parser.parse_args(argv)
    if args.repeat < 1 or args.timeout < 1 or args.jobs < 1:
        parser.error("--repeat, --jobs and --timeout must be positive")
    if args.check_fixtures:
        if not args.fixtures:
            parser.error("--check-fixtures requires --fixtures")
        return check_fixtures(args.fixtures)
    if not args.tc_vm or not args.tc_aot or not args.fixtures or not args.output:
        parser.error("baseline mode requires --tc-vm, --tc-aot, --fixtures and --output")
    if args.qemu and len(args.profiles) != 1:
        parser.error("--qemu requires exactly one --profile")
    if args.compare_b1 and args.kind != "final":
        parser.error("--compare-b1 requires --kind=final")
    if args.work_dir is None:
        args.work_dir = args.output.parent
    args.work_dir.mkdir(parents=True, exist_ok=True)
    cases = load_cases(args.fixtures)
    report = collect(args, cases)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    print(f"runtime size baseline: {len(report['cases'])} cases -> {args.output}")
    if args.compare_b1:
        comparison = compare_b1(args.compare_b1, args.output)
        comparison_path = args.output.with_name(args.output.stem + "-comparison.json")
        comparison_path.write_text(json.dumps(comparison, indent=2, sort_keys=True) + "\n",
                                   encoding="utf-8")
        print(f"B1-to-final size gates passed -> {comparison_path}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, ValueError) as error:
        print(f"runtime size baseline: {error}", file=sys.stderr)
        raise SystemExit(1)
    finally:
        METRICS.finish()
