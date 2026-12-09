#!/usr/bin/env python3
"""Fail-closed adversarial checks for runtime measurement tools."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TMP_ROOT = ROOT / ".tmp"
sys.path.insert(0, str(ROOT / "tests/tools"))
BASELINE_PATH = ROOT / "tests/tools/runtime_size_baseline.py"
ARENA_PATH = ROOT / "tests/tools/arena_capacity_check.py"
FIXTURES = ROOT / "tests/fixtures/runtime_size"
PLAN = ROOT / "docs/plans/TC开发计划-0.0.48.md"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


baseline = load_module("runtime_size_baseline", BASELINE_PATH)
arena = load_module("arena_capacity_check", ARENA_PATH)


def make_elf(is64: bool) -> bytes:
    ident = bytearray(16)
    ident[:4] = b"\x7fELF"
    ident[4] = 2 if is64 else 1
    ident[5] = 1
    ident[6] = 1
    machine = 183 if is64 else 40
    entry = 0x400000 if is64 else 0x10000
    names = b"\0.shstrtab\0.text\0"
    data_offset = 0x200
    if is64:
        phoff, shoff = 64, 120
        header = struct.pack(
            "<16sHHIQQQIHHHHHH", bytes(ident), 2, machine, 1, entry,
            phoff, shoff, 0, 64, 56, 1, 64, 3, 1)
        program = struct.pack("<IIQQQQQQ", 1, 5, data_offset, entry,
                              entry, 4, 4, 0x1000)
        null_section = b"\0" * 64
        shstr = struct.pack("<IIQQQQIIQQ", 1, 3, 0, 0, data_offset,
                            len(names), 0, 0, 1, 0)
        text = struct.pack("<IIQQQQIIQQ", names.index(b".text"), 1, 6,
                           entry, data_offset + len(names), 4, 0, 0, 4, 0)
    else:
        phoff, shoff = 52, 84
        header = struct.pack(
            "<16sHHIIIIIHHHHHH", bytes(ident), 2, machine, 1, entry,
            phoff, shoff, 0, 52, 32, 1, 40, 3, 1)
        program = struct.pack("<IIIIIIII", 1, data_offset, entry,
                              entry, 4, 4, 5, 0x1000)
        null_section = b"\0" * 40
        shstr = struct.pack("<IIIIIIIIII", 1, 3, 0, 0, data_offset,
                            len(names), 0, 0, 1, 0)
        text = struct.pack("<IIIIIIIIII", names.index(b".text"), 1, 6,
                           entry, data_offset + len(names), 4, 0, 0, 4, 0)
    image = header + program + null_section + shstr + text
    image += b"\0" * (data_offset - len(image))
    return image + names + b"\x01\x02\x03\x04"


def patch_u32(data: bytearray, offset: int, value: int) -> None:
    struct.pack_into("<I", data, offset, value)


def patch_u64(data: bytearray, offset: int, value: int) -> None:
    struct.pack_into("<Q", data, offset, value)


def expect_failure(label: str, function) -> None:
    try:
        function()
    except Exception:
        return
    raise AssertionError(f"{label}: malformed input was accepted")


def cli(*arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(BASELINE_PATH), *arguments],
                          capture_output=True, timeout=30, check=False)


def copy_fixture_tree(root: Path, name: str) -> tuple[Path, Path]:
    repo = root / name
    fixtures = repo / "tests/fixtures/runtime_size"
    shutil.copytree(FIXTURES, fixtures)
    plans = repo / "docs" / "plans"
    plans.mkdir(parents=True)
    shutil.copy2(PLAN, plans / PLAN.name)
    return repo, fixtures


def main() -> int:
    checks = 0
    with tempfile.TemporaryDirectory(prefix="adversarial-runtime-size-",
                                     dir=TMP_ROOT) as temporary:
        root = Path(temporary)

        for is64 in (False, True):
            image = make_elf(is64)
            info = baseline.elf_info(image)
            checks += 1
            assert info["elf_class"] == (2 if is64 else 1)
            assert info["machine"] == (183 if is64 else 40)
            assert info["type"] == 2 and info["entry"] != 0
            assert set(info["sections"]) == {".shstrtab", ".text"}
            assert info["sections"][".text"]["size"] == 4
            assert info["load_segments"] == [
                {"offset": 0x200, "file_size": 4, "align": 0x1000}]
            assert info["sections"][".text"]["address"] == info["entry"]
            assert info["sections"][".text"]["align"] == 4
            checks += 1
            baseline.validate_b1_elf(info, "valid-b1")
            checks += 1
            expect_failure("B1 without PT_LOAD",
                           lambda: baseline.validate_b1_elf(
                               {**info, "load_segments": []}, "no-load"))
            checks += 1
            expect_failure("B1 with non-4 KiB PT_LOAD",
                           lambda: baseline.validate_b1_elf(
                               {**info, "load_segments": [
                                   {"offset": 0x200, "file_size": 4, "align": 0x2000}]},
                               "bad-align"))

            bad_magic = bytearray(image)
            bad_magic[:4] = b"NOPE"
            checks += 1
            expect_failure("bad ELF magic", lambda: baseline.elf_info(bytes(bad_magic)))
            bad_endian = bytearray(image)
            bad_endian[5] = 2
            checks += 1
            expect_failure("bad ELF endian", lambda: baseline.elf_info(bytes(bad_endian)))
            checks += 1
            expect_failure("truncated ELF header",
                           lambda: baseline.elf_info(image[:-1]))

            bad_sections = bytearray(image)
            section_table_offset = 40 if is64 else 32
            if is64:
                patch_u64(bad_sections, section_table_offset, len(image) + 0x100)
            else:
                patch_u32(bad_sections, section_table_offset, len(image) + 0x100)
            checks += 1
            expect_failure("truncated ELF section table",
                           lambda: baseline.elf_info(bytes(bad_sections)))

            bad_program = bytearray(image)
            program_table_offset = 32 if is64 else 28
            if is64:
                patch_u64(bad_program, program_table_offset, len(image) + 0x100)
            else:
                patch_u32(bad_program, program_table_offset, len(image) + 0x100)
            checks += 1
            expect_failure("truncated ELF program table",
                           lambda: baseline.elf_info(bytes(bad_program)))

            shoff = 120 if is64 else 84
            shentsize = 64 if is64 else 40
            bad_section_data = bytearray(image)
            text_header = shoff + 2 * shentsize
            data_field = text_header + (24 if is64 else 16)
            if is64:
                patch_u64(bad_section_data, data_field, len(image) + 0x100)
            else:
                patch_u32(bad_section_data, data_field, len(image) + 0x100)
            checks += 1
            expect_failure("ELF section data outside file",
                           lambda: baseline.elf_info(bytes(bad_section_data)))

            bad_shstr_type = bytearray(image)
            patch_u32(bad_shstr_type, shoff + shentsize + 4, 1)
            checks += 1
            expect_failure("wrong section-name table type",
                           lambda: baseline.elf_info(bytes(bad_shstr_type)))

            duplicate_name = bytearray(image)
            patch_u32(duplicate_name, text_header, 1)
            checks += 1
            expect_failure("duplicate ELF section name",
                           lambda: baseline.elf_info(bytes(duplicate_name)))

            bad_load = bytearray(image)
            load_offset_field = (64 if is64 else 52) + (8 if is64 else 4)
            if is64:
                patch_u64(bad_load, load_offset_field, len(image) + 0x100)
            else:
                patch_u32(bad_load, load_offset_field, len(image) + 0x100)
            checks += 1
            expect_failure("PT_LOAD file range outside artifact",
                           lambda: baseline.elf_info(bytes(bad_load)))

        bad_b1 = bytearray(make_elf(False))
        struct.pack_into("<I", bad_b1, 52, 0)  # no PT_LOAD program header
        bad_b1_path = root / "no-load.elf"
        bad_b1_path.write_bytes(bad_b1)
        fake_dir = root / "fake-aot"
        fake_dir.mkdir()
        fake_aot = fake_dir / "tc-aot"
        fake_aot.write_text(
            f"#!{sys.executable}\n"
            "import pathlib, shutil, sys\n"
            "for argument in sys.argv[1:]:\n"
            "    if argument.startswith('--output='):\n"
            "        shutil.copy2(pathlib.Path(__file__).with_name('no-load.elf'), "
            "pathlib.Path(argument[9:]))\n",
            encoding="ascii",
        )
        fake_aot.chmod(0o755)
        shutil.copy2(bad_b1_path, fake_dir / "no-load.elf")
        case_dir = root / "baseline-case"
        case_dir.mkdir()
        (case_dir / "root.tc").write_text("#program\n", encoding="ascii")
        baseline_case = {"id": "TC-SIZE-S11-BAD", "path": case_dir,
                         "checked": False}
        emit_work = root / "baseline-emit"
        emit_work.mkdir()
        checks += 1
        expect_failure(
            "B1 baseline rejects ELF without PT_LOAD",
            lambda: baseline.emit_case(
                baseline_case, "arm32-baremetal", fake_aot, emit_work,
                1, None, 10, "B1"),
        )

        nm_text = """
root.o:
                 U entry
                 U unresolved
entry.o:
0000000000000000 T entry
                 U leaf
leaf.o:
0000000000000000 T leaf
                 U entry
"""
        members = baseline.parse_archive_nm(nm_text)
        checks += 1
        assert members["entry.o"]["defined"] == {"entry"}
        assert members["entry.o"]["undefined"] == {"leaf"}
        closure = baseline.archive_closure_from_symbols(
            {"entry", "unresolved"}, members)
        checks += 1
        assert closure == ["entry.o", "leaf.o"]
        checks += 1
        assert baseline.parse_undefined_nm("root.o:\n U entry\n U leaf\n") == {
            "entry", "leaf"}
        duplicate_providers = baseline.parse_archive_nm(
            "a.o:\n0000000000000000 T x\nb.o:\n0000000000000000 T x\n")
        checks += 1
        assert baseline.archive_closure_from_symbols({"x"}, duplicate_providers) == [
            "a.o", "b.o"]
        checks += 1
        assert baseline.archive_closure_from_symbols(set(), members) == []

        _, fixtures = copy_fixture_tree(root, "valid-fixtures")
        checks += 1
        assert len(baseline.load_cases(fixtures)) == 15
        checks += 1
        assert baseline.check_fixtures(fixtures) == 0

        _, fixtures = copy_fixture_tree(root, "missing-case")
        manifest_path = fixtures / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["cases"].pop()
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        checks += 1
        expect_failure("missing fixture case",
                       lambda: baseline.load_cases(fixtures))

        _, fixtures = copy_fixture_tree(root, "duplicate-directory")
        manifest_path = fixtures / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["cases"][1]["directory"] = manifest["cases"][0]["directory"]
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        checks += 1
        expect_failure("duplicate fixture directory",
                       lambda: baseline.load_cases(fixtures))

        _, fixtures = copy_fixture_tree(root, "bad-trap")
        (fixtures / "min_trap/trap").write_text("not-a-trap\n", encoding="ascii")
        checks += 1
        expect_failure("invalid trap sidecar",
                       lambda: baseline.load_cases(fixtures))

        _, fixtures = copy_fixture_tree(root, "bad-exit")
        (fixtures / "min_int/exit").write_text("2\n", encoding="ascii")
        checks += 1
        expect_failure("invalid exit sidecar",
                       lambda: baseline.load_cases(fixtures))

        _, fixtures = copy_fixture_tree(root, "missing-sidecar")
        (fixtures / "min_int/stdout.bin").unlink()
        checks += 1
        expect_failure("missing fixture sidecar",
                       lambda: baseline.load_cases(fixtures))

        _, fixtures = copy_fixture_tree(root, "symlink-sidecar")
        sidecar = fixtures / "call_heavy/stdout.bin"
        sidecar.unlink()
        sidecar.symlink_to("root.tc")
        checks += 1
        expect_failure("symlink fixture sidecar",
                       lambda: baseline.check_fixtures(fixtures))

        _, fixtures = copy_fixture_tree(root, "extra-directory")
        (fixtures / "extra").mkdir()
        checks += 1
        expect_failure("extra fixture directory",
                       lambda: baseline.check_fixtures(fixtures))

        repo, fixtures = copy_fixture_tree(root, "missing-traceability")
        plan_path = repo / "docs" / "plans" / PLAN.name
        plan_path.write_text(plan_path.read_text(encoding="utf-8").replace(
            "TC-SIZE-S11-0001", "TC-SIZE-S11-9999"), encoding="utf-8")
        checks += 1
        expect_failure("missing fixture traceability",
                       lambda: baseline.check_fixtures(fixtures))

        num_source = (ROOT / "src/frontend/num.c").read_text(encoding="utf-8")
        current = root / "num_current.c"
        geometric = root / "num_geometric.c"
        arena.generate_num(num_source, current, False)
        arena.generate_num(num_source, geometric, True)
        checks += 1
        assert "probe_allocator_float()" in current.read_text(encoding="utf-8")
        assert "while (grown < cap)" not in current.read_text(encoding="utf-8")
        checks += 1
        geometric_text = geometric.read_text(encoding="utf-8")
        assert "while (grown < cap)" in geometric_text
        assert "cap = grown" in geometric_text
        broken = num_source.replace("tc_arena_init_with_allocator(&arena, alloc)",
                                     "tc_arena_init_with_allocator(&arena, 0)")
        checks += 1
        expect_failure("arena mutation anchor changed",
                       lambda: arena.generate_num(broken, root / "broken.c", True))

        for label, arguments in (
                ("missing CLI arguments", ()),
                ("fixture check without path", ("--check-fixtures",)),
                ("zero repeat", ("--tc-vm", "vm", "--tc-aot", "aot",
                                 "--fixtures", "fixtures", "--output", "out",
                                 "--repeat", "0")),
                ("QEMU with multiple profiles",
                 ("--tc-vm", "vm", "--tc-aot", "aot", "--fixtures", "fixtures",
                  "--output", "out", "--profiles", "aarch64-baremetal",
                  "arm32-baremetal", "--qemu", "qemu"))):
            result = cli(*arguments)
            checks += 1
            assert result.returncode == 2, (label, result.returncode, result.stderr)

    print(f"adversarial runtime-size tools: {checks} fail-closed checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
