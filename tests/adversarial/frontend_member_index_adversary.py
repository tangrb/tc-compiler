#!/usr/bin/env python3
"""Product-level adversarial checks for G16c M2 member and function maps."""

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


def colliding_names(prefix: str, count: int) -> list[str]:
    names = []
    index = 0
    while len(names) < count:
        name = f"{prefix}{index}"
        if name_hash(name) & 63 == 0:
            names.append(name)
        index += 1
    return names


def check_source(vm: Path, work: Path, name: str, files: dict[str, str],
                 diagnostic: str | None = None,
                 profile: str | None = None) -> str:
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


def check_run(vm: Path, work: Path, name: str, files: dict[str, str],
              expected_stdout: str, profile: str | None = None) -> str:
    directory = work / name
    write_files(directory, files)
    arguments = []
    if profile is not None:
        arguments.append(f"--profile={profile}")
    arguments.append(str(directory / "root.tc"))
    result = run(vm, arguments, directory)
    require(result.returncode == 0,
            f"{name}: expected successful execution, got {result.returncode}: "
            f"{result.stderr.strip()}")
    require(result.stdout == expected_stdout,
            f"{name}: stdout mismatch: expected {expected_stdout!r}, "
            f"got {result.stdout!r}")
    return name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tc-vm", required=True, type=Path)
    parser.add_argument("--work-dir", type=Path,
                        default=ROOT / ".tmp/frontend-member-index-adversary")
    args = parser.parse_args(argv)
    args.tc_vm = args.tc_vm.resolve()
    args.work_dir = args.work_dir.resolve()
    require(args.tc_vm.is_file(), "tc-vm is missing")
    args.work_dir.mkdir(parents=True, exist_ok=True)
    try:
        cases = [
            check_source(args.tc_vm, args.work_dir, "duplicate-member",
                         {"root.tc": "#program\nimport lib\n",
                          "lib.tc": "#lib\npublic const x: int32 = 1\n"
                                    "public const x: int32 = 2\n"},
                         "TC_CE_DUPLICATE_MEMBER"),
            check_source(args.tc_vm, args.work_dir, "duplicate-field",
                         {"root.tc": "#program\nstruct S then\n"
                                    "var x: int32\nvar x: int32\nend\n"},
                         "TC_CE_DUPLICATE_FIELD"),
            check_source(args.tc_vm, args.work_dir, "unknown-field",
                         {"root.tc": "#program\nstruct S then\nvar x: int32\nend\n"
                                    "var s: S = make S, y: 1\n"},
                         "TC_CE_UNKNOWN_FIELD"),
            check_source(args.tc_vm, args.work_dir, "import-local-conflict",
                         {"root.tc": "#program\nimport alpha\n"
                                    "var alpha: int32 = copy int32, 1\n",
                          "alpha.tc": "#lib\n"},
                         "TC_CE_IMPORT_NAME_CONFLICT"),
            check_source(args.tc_vm, args.work_dir, "import-duplicate-local",
                         {"root.tc": "#program\nimport alpha\n"
                                    "var alpha: int32 = copy int32, 1\n"
                                    "var alpha: int32 = copy int32, 2\n",
                          "alpha.tc": "#lib\n"},
                         "TC_CE_IMPORT_NAME_CONFLICT"),
            check_source(args.tc_vm, args.work_dir, "missing-label",
                         {"root.tc": "#program\n_ = br Missing\n"},
                         "TC_CE_LABEL_NOT_FOUND"),
            check_source(args.tc_vm, args.work_dir, "duplicate-label",
                         {"root.tc": "#program\nlabel L:\nlabel L:\n"},
                         "TC_CE_DUPLICATE_LABEL"),
            check_source(args.tc_vm, args.work_dir, "readonly-field",
                         {"root.tc": "#program\nstruct S then\nreadonly x: int32\n"
                                    "var y: int32\nend\nvar s: S = make S, 1, 2\n"
                                    "s.x = copy int32, 3\n"},
                         "TC_CE_IMMUTABLE_FIELD"),
            check_source(args.tc_vm, args.work_dir, "field-order",
                         {"root.tc": "#program\nstruct S then\nvar x: int32\n"
                                    "var y: int32\nend\nvar s: S = make S, y: 2, x: 1\n"},
                         "TC_CE_FIELD_ORDER"),
            check_source(args.tc_vm, args.work_dir, "private-cross-module",
                         {"root.tc": "#program\nimport lib\nvar x: int32 = call lib.hidden\n",
                          "lib.tc": "#lib\nprivate func hidden() int32 then\n"
                                    "_ = return 1\nend\n"},
                         "TC_CE_PRIVATE_ACCESS"),
        ]

        multi = {
            "root.tc": "#program\nimport a\nimport b\n"
                       "var x: int32 = call a.f\nvar y: int32 = call b.f\n"
                       "_ = writeln int32, x\n_ = writeln int32, y\n",
            "a.tc": "#lib\npublic const V: int32 = 11\n"
                    "public func f() int32 then\n_ = return Self.V\nend\n",
            "b.tc": "#lib\npublic const V: int32 = 22\n"
                    "public func f() int32 then\n_ = return Self.V\nend\n",
        }
        ct_shadow = {
            "root.tc": "#program\nimport lib\nvar x: int32 = call lib.f\n"
                       "var y: int32 = call lib.g\n"
                       "_ = writeln int32, x\n_ = writeln int32, y\n",
            "lib.tc": "#lib\npublic func f() int32 then\n"
                      "const local: int32 = 7\n_ = return local\nend\n"
                      "public func g() int32 then\n"
                      "const local: int32 = 9\n_ = return local\nend\n",
        }
        field_valid = {
            "root.tc": "#program\nstruct Pair then\nreadonly first: int32\n"
                       "var second: int32\nend\n"
                       "var p: Pair = make Pair, first: 1, second: 2\n"
                       "var x: int32 = copy int32, p.first\n"
                       "var y: int32 = add int32, x, p.second\n"
                       "_ = writeln int32, y\n",
        }
        static_map = {
            "root.tc": "#program\nimport a\nimport b\n"
                       "var x: int32 = call a.get\nvar y: int32 = call b.get\n"
                       "_ = writeln int32, x\n_ = writeln int32, y\n",
            "a.tc": "#lib\npublic static var V: int32 = 5\n"
                    "public func get() int32 then\n_ = return Self.V\nend\n",
            "b.tc": "#lib\npublic static var V: int32 = 7\n"
                    "public func get() int32 then\n_ = return Self.V\nend\n",
        }
        static_adjacent = {
            "root.tc": "#program\nimport lib\nvar x: int32 = call lib.get\n"
                       "_ = writeln int32, x\n",
            "lib.tc": "#lib\npublic static var A: int32 = 5\n"
                      "public static var B: int32 = 7\n"
                      "public func get() int32 then\n"
                      "var sum: int32 = add int32, Self.A, Self.B\n"
                      "_ = return sum\nend\n",
        }
        function_order = {
            "root.tc": "#program\nimport lib\nvar x: int32 = call lib.g\n"
                       "var y: int32 = call lib.f\n"
                       "_ = writeln int32, x\n_ = writeln int32, y\n",
            "lib.tc": "#lib\npublic func f() int32 then\n_ = return 1\nend\n"
                      "public func g() int32 then\n_ = return 2\nend\n",
        }
        label_identity = {
            "root.tc": "#program\nvar selector: int32 = copy int32, 1\n"
                       "_ = switch selector, L0, L1, Ld\n"
                       "label L0:\n_ = writeln int32, 10\n_ = br done\n"
                       "label L1:\n_ = writeln int32, 20\n_ = br done\n"
                       "label Ld:\n_ = writeln int32, 30\nlabel done:\n",
        }
        empty_module = {
            "root.tc": "#program\nimport empty\nconst x: int32 = 1\n"
                       "_ = writeln int32, x\n",
            "empty.tc": "#lib\n",
        }
        for profile in ("w32", "aarch64-linux-user"):
            cases.append(check_run(args.tc_vm, args.work_dir,
                                   f"multi-module-{profile}", multi, "11\n22\n",
                                   profile=profile))
            cases.append(check_run(args.tc_vm, args.work_dir,
                                   f"ct-local-shadow-{profile}", ct_shadow,
                                   "7\n9\n", profile=profile))
            cases.append(check_run(args.tc_vm, args.work_dir,
                                   f"field-valid-{profile}", field_valid, "3\n",
                                   profile=profile))
            cases.append(check_run(args.tc_vm, args.work_dir,
                                   f"static-map-{profile}", static_map, "5\n7\n",
                                   profile=profile))
            cases.append(check_run(args.tc_vm, args.work_dir,
                                   f"static-adjacent-{profile}", static_adjacent,
                                   "12\n", profile=profile))
            cases.append(check_run(args.tc_vm, args.work_dir,
                                   f"function-order-{profile}", function_order,
                                   "2\n1\n", profile=profile))
            cases.append(check_run(args.tc_vm, args.work_dir,
                                   f"label-identity-{profile}", label_identity,
                                   "20\n", profile=profile))
            cases.append(check_run(args.tc_vm, args.work_dir,
                                   f"empty-module-{profile}", empty_module, "1\n",
                                   profile=profile))
            cases.append(check_source(
                args.tc_vm, args.work_dir, f"label-forward-{profile}",
                {"root.tc": "#program\n_ = br_if true, done\nlabel done:\n"},
                profile=profile))

        names = colliding_names("c", 48)
        library = "#lib\n" + "".join(
            f"public const {name}: int32 = {index}\n"
            for index, name in enumerate(names))
        root = ("#program\nimport lib\nvar r0: int32 = copy int32, lib." +
                names[0] + "\n")
        root += "".join(
            f"var r{index}: int32 = add int32, r{index - 1}, lib.{name}\n"
            for index, name in enumerate(names[1:], 1))
        root += f"_ = writeln int32, r{len(names) - 1}\n"
        for profile in ("w32", "aarch64-linux-user"):
            cases.append(check_run(
                args.tc_vm, args.work_dir, f"member-collision-{profile}",
                {"root.tc": root, "lib.tc": library}, "1128\n",
                profile=profile))

        field_names = colliding_names("f", 48)
        field_source = "#program\nstruct S then\n" + "".join(
            f"var {name}: int32\n" for name in field_names) + "end\n"
        field_source += "var s: S = make S, " + ", ".join(
            str(index) for index in range(len(field_names))) + "\n"
        field_source += (f"var x: int32 = copy int32, s.{field_names[-1]}\n"
                         "_ = writeln int32, x\n")

        local_names = colliding_names("c", 48)
        local_library = "#lib\npublic func f() int32 then\n"
        for index, name in enumerate(local_names):
            if index == 0:
                local_library += f"const {name}: int32 = 0\n"
            else:
                local_library += (
                    f"const {name}: int32 = add int32, {local_names[index - 1]}, 1\n")
        local_library += f"_ = return {local_names[-1]}\nend\n"
        local_root = ("#program\nimport lib\nvar x: int32 = call lib.f\n"
                      "_ = writeln int32, x\n")

        label_names = colliding_names("L", 48)
        label_source = ("#program\nvar selector: int32 = copy int32, 37\n"
                        "_ = switch selector, " + ", ".join(label_names) + ", Ld\n")
        label_source += "".join(
            f"label {name}:\n_ = writeln int32, {index}\n_ = br done\n"
            for index, name in enumerate(label_names))
        label_source += "label Ld:\n_ = writeln int32, 99\nlabel done:\n"

        for profile in ("w32", "aarch64-linux-user"):
            cases.append(check_run(
                args.tc_vm, args.work_dir, f"field-collision-{profile}",
                {"root.tc": field_source}, "47\n", profile=profile))
            cases.append(check_run(
                args.tc_vm, args.work_dir, f"ct-local-collision-{profile}",
                {"root.tc": local_root, "lib.tc": local_library}, "47\n",
                profile=profile))
            cases.append(check_run(
                args.tc_vm, args.work_dir, f"label-collision-{profile}",
                {"root.tc": label_source}, "37\n", profile=profile))

        print(json.dumps({"cases": cases, "passed": len(cases)}, sort_keys=True))
        return 0
    except (AdversaryError, OSError, subprocess.SubprocessError) as exc:
        print(f"frontend member-index adversary: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
