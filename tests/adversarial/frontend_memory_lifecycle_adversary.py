#!/usr/bin/env python3
"""Fifty independent M3 lifecycle/adversarial review rounds."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def aggregate(files: dict[str, str]) -> None:
    files["lib.tc"] = (
        "#lib\n"
        "public struct S then\n"
        "    var x: int32\n"
        "end\n"
        "public const S0: S = make S, 7\n"
        "public static var counter: int32 = 5\n")
    files["root.tc"] = (
        "#program\n"
        "import lib\n"
        "var y: int32 = copy int32, lib.S0.x\n"
        "_ = writeln int32, y\n")


def raw_asm(files: dict[str, str]) -> None:
    files["root.tc"] = (
        "#program\n"
        "unsafe then\n"
        "    var y: int32 = asm.aarch64 then\n"
        "        mov %0, #1\n"
        "    end\n"
        "    _ = writeln int32, y\n"
        "end\n")


def field_switch(files: dict[str, str]) -> None:
    files["root.tc"] = (
        "#program\n"
        "struct S then\n"
        "    var x: int32\n"
        "end\n"
        "var s: S = make S, 1\n"
        "var c: int32 = copy int32, 1\n"
        "_ = switch c, L0, L1\n"
        "label L0:\n"
        "    _ = writeln int32, s.x\n"
        "    _ = br END\n"
        "label L1:\n"
        "    _ = writeln int32, 2\n"
        "    _ = br END\n"
        "label END:\n")


def diamond(files: dict[str, str]) -> None:
    files["c.tc"] = (
        "#lib\n"
        "public struct S then\n"
        "    var x: int32\n"
        "end\n"
        "public const K: int32 = 9\n")
    files["a.tc"] = "#lib\nimport c\npublic const K: int32 = 1\n"
    files["b.tc"] = "#lib\nimport c\npublic const K: int32 = 2\n"
    files["root.tc"] = (
        "#program\n"
        "import a\n"
        "import b\n"
        "import c\n"
        "var x: int32 = add int32, a.K, b.K\n"
        "_ = writeln int32, x\n")


def local_ct(files: dict[str, str]) -> None:
    files["lib.tc"] = (
        "#lib\n"
        "public func f() int32 then\n"
        "    const X: int32 = add int32, 4, 5\n"
        "    var r: int32 = copy int32, X\n"
        "    _ = return r\n"
        "end\n")
    files["root.tc"] = (
        "#program\n"
        "import lib\n"
        "var y: int32 = call lib.f\n"
        "_ = writeln int32, y\n")


def many_funcs(files: dict[str, str]) -> None:
    functions = []
    for index in range(64):
        functions.append(
            f"public func f{index}() int32 then\n"
            f"    _ = return {index}\n"
            "end\n")
    files["lib.tc"] = "#lib\n" + "".join(functions)
    files["root.tc"] = (
        "#program\n"
        "import lib\n"
        "var y: int32 = call lib.f63\n"
        "_ = writeln int32, y\n")


def deep_nesting(files: dict[str, str]) -> None:
    depth = 32
    files["root.tc"] = (
        "#program\n"
        + "unsafe then\n" * depth
        + "    _ = writeln int32, 1\n"
        + "end\n" * depth)


def diagnostic(files: dict[str, str]) -> None:
    files["lib.tc"] = (
        "#lib\n"
        "public const K: int32 = 1\n"
        "public const K: int32 = 2\n")
    files["root.tc"] = "#program\nimport lib\n"


def deterministic(files: dict[str, str]) -> None:
    aggregate(files)


def execution(files: dict[str, str]) -> None:
    aggregate(files)
    files["root.tc"] = (
        "#program\n"
        "import lib\n"
        "var y: int32 = copy int32, lib.counter\n"
        "_ = writeln int32, y\n")


TEMPLATES = [
    ("aggregate-image", aggregate, "S0", "7\n", True, False),
    ("raw-asm-aux", raw_asm, "asm.aarch64", "1\n", False, False),
    ("field-switch", field_switch, "switch", "2\n", True, False),
    ("diamond-retained", diamond, "module", "3\n", True, False),
    ("local-ct", local_ct, "func", "9\n", True, False),
    ("many-functions", many_funcs, "f63", "63\n", True, False),
    ("deep-nesting", deep_nesting, "units:", "1\n", True, False),
    ("diagnostic-cleanup", diagnostic, "", "", False, True),
    ("deterministic-freeze", deterministic, "S0", "7\n", True, False),
    ("vm-after-freeze", execution, "objects:", "5\n", True, False),
]

VARIANTS = [
    ("user-static", "aarch64-linux-user", "static", 0),
    ("user-sem", "aarch64-linux-user", "sem", 1),
    ("w32-static", "arm32-baremetal", "static", 2),
    ("user-execute", "aarch64-linux-user", "execute", 3),
    ("rv32-repeat", "riscv32-baremetal", "repeat", 4),
]


def run(command: list[str], cwd: Path, seed: int) -> subprocess.CompletedProcess[bytes]:
    env = dict(os.environ)
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC",
                "PYTHONHASHSEED": str(seed)})
    return subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=120, check=False)


def one_round(vm: Path, aot: Path, work: Path, template, variant,
              round_index: int) -> None:
    name, builder, needle, stdout, can_execute, expect_diag = template
    variant_name, profile, mode, seed = variant
    if name == "raw-asm-aux" and profile != "aarch64-linux-user":
        profile = "aarch64-baremetal"
    tool = aot if name == "raw-asm-aux" else vm
    root = work / f"round-{round_index:02d}-{name}-{variant_name}"
    root.mkdir()
    files: dict[str, str] = {}
    builder(files)
    for relative, text in files.items():
        write(root / relative, text)
    source = root / "root.tc"
    dump = root / "program.ir"
    base = [str(tool), f"--profile={profile}"]
    if expect_diag:
        result = run(base + [str(source)], root, seed)
        require(result.returncode == 1,
                f"{name}/{variant_name}: expected diagnostic exit 1, got {result.returncode}")
        require(b"TC_CE_DUPLICATE_MEMBER" in result.stderr,
                f"{name}/{variant_name}: duplicate-member diagnostic missing")
        require(not dump.exists(), f"{name}/{variant_name}: diagnostic published IR")
        return
    if mode == "sem":
        result = run(base + ["--sem-only", str(source)], root, seed)
        require(result.returncode == 0,
                f"{name}/{variant_name}: sem-only failed: {result.stderr!r}")
        return
    if mode == "execute" and can_execute:
        result = run(base + [str(source)], root, seed)
        require(result.returncode == 0,
                f"{name}/{variant_name}: execution failed: {result.stderr!r}")
        require(result.stdout == stdout.encode(),
                f"{name}/{variant_name}: stdout {result.stdout!r} != {stdout!r}")
        return
    command = base + ["--static-only", f"--dump-ir={dump}", str(source)]
    result = run(command, root, seed)
    require(result.returncode == 0,
            f"{name}/{variant_name}: static dump failed: {result.stderr!r}")
    require(dump.is_file() and dump.stat().st_size > 0,
            f"{name}/{variant_name}: empty IR dump")
    text = dump.read_text(encoding="utf-8")
    require(needle in text, f"{name}/{variant_name}: IR needle {needle!r} missing")
    if mode == "repeat":
        second = root / "program-second.ir"
        again = run(base + ["--static-only", f"--dump-ir={second}", str(source)],
                    root, seed + 1)
        require(again.returncode == 0 and second.read_bytes() == dump.read_bytes(),
                f"{name}/{variant_name}: repeated IR dump differs")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vm", required=True, type=Path)
    parser.add_argument("--aot", required=True, type=Path)
    parser.add_argument("--work-dir", type=Path,
                        default=ROOT / ".tmp/frontend_memory/lifecycle-adversary")
    args = parser.parse_args()
    vm = args.vm.resolve()
    aot = args.aot.resolve()
    require(vm.is_file(), f"tc-vm missing: {vm}")
    require(aot.is_file(), f"tc-aot missing: {aot}")
    args.work_dir.mkdir(parents=True, exist_ok=True)
    failures = []
    with tempfile.TemporaryDirectory(prefix="m3-rounds-", dir=args.work_dir) as temporary:
        work = Path(temporary)
        round_index = 0
        for template in TEMPLATES:
            for variant in VARIANTS:
                round_index += 1
                try:
                    one_round(vm, aot, work, template, variant, round_index)
                except (AssertionError, OSError, subprocess.SubprocessError) as exc:
                    failures.append({"round": round_index,
                                     "template": template[0],
                                     "variant": variant[0],
                                     "error": str(exc)})
    if failures:
        print(json.dumps({"status": "failed", "rounds": round_index,
                          "failures": failures}, sort_keys=True), file=sys.stderr)
        return 1
    print(json.dumps({"schema": "tc-frontend-memory-lifecycle-adversary-v1",
                      "status": "passed", "rounds": round_index,
                      "templates": len(TEMPLATES), "variants": len(VARIANTS)},
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
