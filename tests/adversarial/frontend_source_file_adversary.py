#!/usr/bin/env python3
"""Product-level adversarial checks for G16c M3 AOT source-file tables."""

from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
PROFILES = (
    "aarch64-linux-user",
    "aarch64-baremetal",
    "arm32-baremetal",
    "riscv32-baremetal",
)
COLLIDING_4 = (
    "lib009", "lib027", "lib034", "lib052",
    "lib078", "lib081", "lib096", "lib100",
    "lib113", "lib135", "lib166", "lib171",
)
COLLIDING_5 = (
    "lib009", "lib027", "lib078", "lib096",
    "lib113", "lib135", "lib166", "lib188",
    "lib218", "lib247", "lib269", "lib283",
    "lib302", "lib364", "lib412", "lib474",
    "lib517", "lib539", "lib548", "lib621",
)


def name_hash(text: str) -> int:
    value = 1469598103934665603
    for byte in text.encode("ascii"):
        value ^= byte
        value = (value * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return value


class AdversaryError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AdversaryError(message)


def run_aot(tc_aot: Path, arguments: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run([str(tc_aot), *arguments], cwd=cwd, text=True,
                          capture_output=True, timeout=120, check=False)


def write_files(directory: Path, files: dict[str, str]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (directory / name).write_text(text, encoding="utf-8")


def source_files_fixture(count: int, duplicate_traps: bool = False,
                         module_names: tuple[str, ...] | None = None,
                         root_name: str = "root.tc") -> dict[str, str]:
    root = "#program\n"
    files: dict[str, str] = {}
    names = module_names or tuple(f"lib{index:03d}" for index in range(count - 1))
    for index, module in enumerate(names):
        root += f"import {module}\n"
        trap = "_ = trap\n" * (2 if duplicate_traps else 1)
        files[f"{module}.tc"] = (
            f"#lib\npublic func f{index:03d}() int32 then\n"
            f"{trap}_ = return {index}\nend\n")
    root += "_ = trap\n" * (2 if duplicate_traps else 1)
    files[root_name] = root
    return files


def source_file_entries(text: str) -> list[tuple[int, str]]:
    raw = re.findall(
        r'(?m)^\.Lsource_file_(\d+):\n\s*\.asciz "((?:\\.|[^"\\])*)"$',
        text)
    return [(int(index), ast.literal_eval(f'"{value}"'))
            for index, value in raw]


def decode_source_files(text: str, expected: list[str]) -> None:
    entries = source_file_entries(text)
    require([int(index) for index, _ in entries] == list(range(len(expected))),
            "source-file labels are not contiguous and ordered")
    require([name for _, name in entries] == expected,
            "source-file first-observation order drifted")
    references = re.findall(r"\.Lsource_file_(\d+)(?!\d)", text)
    for index in range(len(expected)):
        require(references.count(str(index)) >= 2,
                f"source-file {index} has no trap/location reference")


def run_emit(tc_aot: Path, directory: Path, root_name: str, profile: str,
             artifact: Path, kind: str = "asm") -> bytes:
    arguments = [f"--emit={kind}", f"--profile={profile}",
                 f"--output={artifact}", str(directory / root_name)]
    result = run_aot(tc_aot, arguments, directory)
    require(result.returncode == 0,
            f"{directory.name}/{profile}/{kind}: tc-aot failed: "
            f"{result.stderr.strip()}")
    return artifact.read_bytes()


def check_case(tc_aot: Path, work: Path, name: str, count: int,
               duplicate_traps: bool = False,
               module_names: tuple[str, ...] | None = None,
               root_name: str = "root.tc") -> str:
    directory = work / name
    files = source_files_fixture(count, duplicate_traps, module_names, root_name)
    write_files(directory, files)
    names = module_names or tuple(f"lib{index:03d}" for index in range(count - 1))
    expected = [root_name] + [f"{module}.tc" for module in names]
    for profile in PROFILES:
        artifact = directory / f"{profile}.s"
        first = run_emit(tc_aot, directory, root_name, profile, artifact)
        text = first.decode("utf-8")
        decode_source_files(text, expected)
        second = run_emit(tc_aot, directory, root_name, profile, artifact)
        require(second == first,
                f"{name}/{profile}: assembly is not deterministic")
        raw_entries = re.findall(
            r'(?m)^\.Lsource_file_(\d+):\n\s*\.asciz "((?:\\.|[^"\\])*)"$',
            text)
        if len(raw_entries) > 1:
            mutant = text.replace(f'.asciz "{raw_entries[1][1]}"',
                                  f'.asciz "{raw_entries[0][1]}"', 1)
            try:
                decode_source_files(mutant, expected)
            except AdversaryError:
                pass
            else:
                raise AdversaryError("source-file order mutation was accepted")
    return name


def check_cross_root(tc_aot: Path, work: Path, name: str, count: int) -> str:
    directories = [work / f"{name}-a", work / f"{name}-b"]
    for directory in directories:
        write_files(directory, source_files_fixture(count))
    expected = ["root.tc"] + [f"lib{index:03d}.tc"
                              for index in range(count - 1)]
    for profile in PROFILES:
        outputs = []
        for directory in directories:
            artifact = directory / f"{profile}.s"
            data = run_emit(tc_aot, directory, "root.tc", profile, artifact)
            decode_source_files(data.decode("utf-8"), expected)
            outputs.append(data)
        require(outputs[0] == outputs[1],
                f"{name}/{profile}: cross-root assembly differs")
    return name


def check_object_case(tc_aot: Path, work: Path, name: str, count: int) -> str:
    directory = work / name
    write_files(directory, source_files_fixture(count))
    for profile in PROFILES:
        artifact = directory / f"{profile}.o"
        first = run_emit(tc_aot, directory, "root.tc", profile, artifact, "obj")
        second = run_emit(tc_aot, directory, "root.tc", profile, artifact, "obj")
        require(first == second,
                f"{name}/{profile}: object output is not deterministic")
        require(first.startswith(b"\x7fELF"),
                f"{name}/{profile}: object output is not an ELF artifact")
    return name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tc-aot", required=True, type=Path)
    parser.add_argument("--work-dir", type=Path,
                        default=ROOT / ".tmp/frontend-source-file-adversary")
    args = parser.parse_args(argv)
    args.tc_aot = args.tc_aot.resolve()
    args.work_dir = args.work_dir.resolve()
    require(args.tc_aot.is_file(), "tc-aot is missing")
    args.work_dir.mkdir(parents=True, exist_ok=True)
    try:
        require(all(name_hash(f"{name}.tc") & 0x0F == 0
                    for name in COLLIDING_4),
                "COLLIDING_4 no longer forces a shared low-4-bit hash slot")
        require(all(name_hash(f"{name}.tc") & 0x1F == 0
                    for name in COLLIDING_5),
                "COLLIDING_5 no longer forces a shared low-5-bit hash slot")
        cases = [
            check_case(args.tc_aot, args.work_dir, "duplicate-references", 2, True),
            check_case(args.tc_aot, args.work_dir, "collision-chain-4", 13,
                       module_names=COLLIDING_4),
            check_case(args.tc_aot, args.work_dir, "collision-growth-5", 21,
                       module_names=COLLIDING_5),
            check_case(args.tc_aot, args.work_dir, "boundary-257", 257),
            check_cross_root(args.tc_aot, args.work_dir, "cross-root-257", 257),
            check_object_case(args.tc_aot, args.work_dir, "object-257", 257),
            check_case(args.tc_aot, args.work_dir, "special-display-name", 2,
                       root_name='root "quoted" \\ name.tc'),
        ]
        print(json.dumps({"cases": cases, "passed": len(cases)}, sort_keys=True))
        return 0
    except (AdversaryError, OSError, subprocess.SubprocessError) as exc:
        print(f"frontend source-file adversary: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
