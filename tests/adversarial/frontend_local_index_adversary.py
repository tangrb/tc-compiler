#!/usr/bin/env python3
"""Product-level adversarial checks for G16c M1 local indexes."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


class AdversaryError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AdversaryError(message)


def run(vm: Path, arguments: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run([str(vm), *arguments], cwd=cwd, text=True,
                          capture_output=True, timeout=120, check=False)


def write_files(directory: Path, files: dict[str, str]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (directory / name).write_text(text, encoding="utf-8")


def name_hash(text: str) -> int:
    value = 1469598103934665603
    for byte in text.encode("ascii"):
        value ^= byte
        value = (value * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return value


def colliding_names(count: int) -> list[str]:
    names = []
    index = 0
    while len(names) < count:
        name = f"v{index}"
        if name_hash(name) & 63 == 0:
            names.append(name)
        index += 1
    return names


def check_source(vm: Path, work: Path, name: str, files: dict[str, str],
                 diagnostic: str | None = None, profile: str | None = None) -> str:
    directory = work / name
    write_files(directory, files)
    arguments = ["--sem-only" if diagnostic else "--static-only"]
    if profile is not None:
        arguments.append(f"--profile={profile}")
    arguments.append(str(directory / "root.tc"))
    result = run(vm, arguments, directory)
    if diagnostic is None:
        require(result.returncode == 0,
                f"{name}: expected acceptance, got {result.returncode}: "
                f"{result.stderr.strip()}")
    else:
        require(result.returncode != 0 and diagnostic in result.stderr,
                f"{name}: expected {diagnostic}, got {result.returncode}: "
                f"{result.stderr.strip()}")
    return name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tc-vm", required=True, type=Path)
    parser.add_argument("--work-dir", type=Path,
                        default=ROOT / ".tmp/frontend-local-index-adversary")
    args = parser.parse_args(argv)
    args.tc_vm = args.tc_vm.resolve()
    args.work_dir = args.work_dir.resolve()
    require(args.tc_vm.is_file(), "tc-vm is missing")
    args.work_dir.mkdir(parents=True, exist_ok=True)
    try:
        cases = [
            check_source(args.tc_vm, args.work_dir, "visibility-before",
                         {"root.tc": "#program\nvar x: int32 = copy int32, y\n"
                                     "var y: int32 = copy int32, 1\n"},
                         "TC_CE_UNDEFINED_NAME"),
            check_source(args.tc_vm, args.work_dir, "visibility-initializer",
                         {"root.tc": "#program\nvar x: int32 = copy int32, x\n"},
                         "TC_CE_UNDEFINED_NAME"),
            check_source(args.tc_vm, args.work_dir, "visibility-after",
                         {"root.tc": "#program\nvar x: int32 = copy int32, 1\n"
                                     "var y: int32 = add int32, x, 2\n"}),
            check_source(args.tc_vm, args.work_dir, "duplicate-local",
                         {"root.tc": "#program\nvar x: int32 = copy int32, 1\n"
                                     "var x: int32 = copy int32, 2\n"},
                         "TC_CE_DUPLICATE_NAME"),
            check_source(args.tc_vm, args.work_dir, "duplicate-parameter",
                         {"root.tc": "#program\nimport lib\n",
                          "lib.tc": "#lib\npublic func f(p: int32, p: int32) void then\nend\n"},
                         "TC_CE_DUPLICATE_PARAMETER"),
            check_source(args.tc_vm, args.work_dir, "parameter-visible",
                         {"root.tc": "#program\nimport lib\n"
                                     "var x: int32 = call lib.f, 1\n",
                          "lib.tc": "#lib\npublic func f(p: int32) int32 then\n"
                                    "    var local: int32 = add int32, p, 1\n"
                                    "    _ = return local\nend\n"}),
        ]

        names = colliding_names(56)
        collision = "#program\n" + "".join(
            f"var {name}: int32 = copy int32, {index}\n"
            for index, name in enumerate(names))
        collision += "".join(f"_ = writeln int32, {name}\n" for name in names)
        for profile in ("w32", "aarch64-linux-user"):
            cases.append(check_source(args.tc_vm, args.work_dir,
                                      f"hash-collision-growth-{profile}",
                                      {"root.tc": collision}, profile=profile))

        chain = "#program\nvar v0: int32 = copy int32, 0\n"
        chain += "".join(
            f"var v{index}: int32 = add int32, v{index - 1}, 1\n"
            for index in range(1, 97))
        chain += "_ = writeln int32, v96\n"
        for profile in ("w32", "aarch64-linux-user"):
            cases.append(check_source(args.tc_vm, args.work_dir,
                                      f"statement-map-chain-{profile}",
                                      {"root.tc": chain}, profile=profile))

        identity = args.work_dir / "irgen-identity"
        write_files(identity, {"root.tc": "#program\n"
                                          "var first: int32 = copy int32, 1\n"
                                          "var second: int32 = add int32, first, 2\n"
                                          "_ = writeln int32, second\n"})
        result = run(args.tc_vm, ["--static-only", "--dump-ir",
                                  str(identity / "root.tc")], identity)
        require(result.returncode == 0, "irgen-identity: compiler rejected source")
        require("%0 = copy int32" in result.stderr and
                "%1 = add int32, %0" in result.stderr,
                "irgen-identity: local vreg order changed")
        cases.append("irgen-identity")

        print(json.dumps({"cases": cases, "passed": len(cases)}, sort_keys=True))
        return 0
    except (AdversaryError, OSError, subprocess.SubprocessError) as exc:
        print(f"frontend local-index adversary: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
