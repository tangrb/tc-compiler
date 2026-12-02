#!/usr/bin/env python3
"""Build and run the host-only arena capacity prototype under .tmp."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import toolchain  # noqa: E402

PROFILES = ("aarch64-linux-user", "aarch64-baremetal", "arm32-baremetal",
            "riscv32-baremetal")
SCENARIOS = ("integer_token_16384", "float_token_16384",
             "mixed_read_restart", "float_restart_replay")


def run(command: list[str]) -> subprocess.CompletedProcess:
    result = toolchain.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(command)}\n"
                           f"{result.stdout}{result.stderr}")
    return result


def generate_num(source: str, destination: Path, geometric: bool) -> None:
    anchor = "tc_arena_init(&arena, NULL);"
    if anchor not in source:
        raise RuntimeError("num.c arena initializer shape changed")
    text = source.replace(anchor,
                          "tc_arena_init(&arena, probe_allocator_float());", 1)
    if geometric:
        old = """    fresh = (uint32_t *)tc_arena_alloc(a->arena, cap * sizeof(uint32_t));
    if (fresh == NULL) {
        return -1;
    }
"""
        new = """    {
        size_t grown = a->cap != 0 ? a->cap : 4u;
        while (grown < cap) {
            if (grown > SIZE_MAX / 2u) {
                grown = cap;
                break;
            }
            grown *= 2u;
        }
        fresh = (uint32_t *)tc_arena_alloc(a->arena, grown * sizeof(uint32_t));
        if (fresh == NULL) {
            return -1;
        }
        a->cap = grown;
    }
"""
        if old not in text:
            raise RuntimeError("num.c big_reserve shape changed")
        text = text.replace(old, new, 1)
        text = text.replace("    a->cap = cap;\n    return 0;\n}",
                            "    return 0;\n}", 1)
    declaration = ('#include "runtime/alloc.h"\n'
                   'const TcAllocator *probe_allocator_float(void);\n')
    destination.write_text(declaration + text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc")
    parser.add_argument("--core", required=True, type=Path)
    parser.add_argument("--source-root", required=True, type=Path)
    parser.add_argument("--probe", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    cc = args.cc or toolchain.which("clang")
    args.work_dir.mkdir(parents=True, exist_ok=True)
    num_source = (args.source_root / "src/frontend/num.c").read_text(encoding="utf-8")
    input_source = args.source_root / "src/runtime/input.c"
    report = {"schema": 1, "kind": "arena-prototype", "profiles": list(PROFILES),
              "integer_capacity": 65536, "float_capacity": 393216,
              "variants": {}}
    for variant, geometric in (("current", False), ("geometric", True)):
        num = args.work_dir / f"num_{variant}.c"
        binary = args.work_dir / f"arena_probe_{variant}"
        generate_num(num_source, num, geometric)
        run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wpedantic",
             "-ffp-contract=off", f"-I{args.source_root / 'src'}",
             str(args.probe), str(input_source), str(num), str(args.core),
             "-lm", "-o", str(binary)])
        profile_reports = {}
        for profile in PROFILES:
            result = run([str(binary), profile])
            rows = [json.loads(line) for line in result.stdout.splitlines() if line]
            if [row["scenario"] for row in rows] != list(SCENARIOS):
                raise RuntimeError(f"{variant}/{profile}: unexpected probe scenarios: {rows}")
            if any(row["profile"] != profile or row["status"] != 0 for row in rows):
                raise RuntimeError(f"{variant}/{profile}: probe scenario failed: {rows}")
            if geometric:
                for row in rows:
                    if row["integer_peak_bytes"] > report["integer_capacity"]:
                        raise RuntimeError(f"{variant}/{profile}: integer arena capacity exceeded: {row}")
                    if row["float_peak_bytes"] > report["float_capacity"]:
                        raise RuntimeError(f"{variant}/{profile}: float arena capacity exceeded: {row}")
            profile_reports[profile] = rows
        report["variants"][variant] = {
            "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
            "profiles": profile_reports,
        }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    print(f"arena prototype: geometric peaks fit frozen capacities on all profiles -> {args.output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, ValueError) as error:
        print(f"arena prototype: {error}", file=sys.stderr)
        raise SystemExit(1)
