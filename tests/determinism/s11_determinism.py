#!/usr/bin/env python3
"""S11 determinism: four-profile asm/ELF/flat, cross-root and checked separation."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
import toolchain  # noqa: E402

toolchain.install()
CASE_ID = "TC-DET-S11-0001"


def load_s9():
    path = ROOT / "tests/determinism/s9_determinism.py"
    spec = importlib.util.spec_from_file_location("s11_determinism_model", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def normalize(data: bytes, roots: list[Path]) -> bytes:
    for root in roots:
        data = data.replace(str(root).encode(), b"<SOURCE_ROOT>")
    return data


def emit(tc_aot: Path, root: Path, output: Path, profile: str,
         kind: str, *extra: str) -> bytes:
    command = [str(tc_aot), f"--profile={profile}", f"--emit={kind}",
               f"--output={output}", f"--include={root.parent}",
               f"--ld={toolchain.which('ld.lld')}", *extra, str(root)]
    result = subprocess.run(command, capture_output=True, timeout=180, check=False,
                            env=toolchain.toolchain_env())
    if result.returncode != 0:
        raise RuntimeError(f"{profile} {kind} failed: "
                           f"{result.stderr.decode(errors='replace')[-2000:]}")
    return output.read_bytes()


def check_profile(profile: str, tc_aot: Path, work: Path) -> dict:
    model = load_s9()
    roots = []
    for name in ("root-a", "root-b"):
        directory = work / profile / name
        directory.mkdir(parents=True)
        roots.append(model.write(directory))
    first = {}
    for kind in ("asm", "elf", "flat"):
        first[kind] = emit(tc_aot, roots[0], work / profile / f"first.{kind}",
                           profile, kind)
        repeated = emit(tc_aot, roots[0], work / profile / f"repeat.{kind}",
                        profile, kind)
        if repeated != first[kind]:
            raise RuntimeError(f"{profile}: repeated {kind} differs")
        other = emit(tc_aot, roots[1], work / profile / f"other.{kind}",
                     profile, kind)
        if normalize(other, [path.parent for path in roots]) != \
                normalize(first[kind], [path.parent for path in roots]):
            raise RuntimeError(f"{profile}: cross-root normalized {kind} differs")
        optimized = emit(tc_aot, roots[0], work / profile / f"O2.{kind}",
                         profile, kind, "--opt=O2")
        if optimized != first[kind]:
            raise RuntimeError(f"{profile}: O2 {kind} differs from zero-pass")
    checked = {}
    for kind in ("asm", "elf", "flat"):
        checked[kind] = emit(tc_aot, roots[0], work / profile / f"checked.{kind}",
                             profile, kind, "--checked")
        repeated = emit(tc_aot, roots[0], work / profile / f"checked-repeat.{kind}",
                        profile, kind, "--checked")
        if repeated != checked[kind]:
            raise RuntimeError(f"{profile}: repeated checked {kind} differs")
        other = emit(tc_aot, roots[1], work / profile / f"checked-other.{kind}",
                     profile, kind, "--checked")
        if normalize(other, [path.parent for path in roots]) != \
                normalize(checked[kind], [path.parent for path in roots]):
            raise RuntimeError(f"{profile}: cross-root normalized checked {kind} differs")
        if checked[kind] == first[kind]:
            raise RuntimeError(f"{profile}: checked {kind} equals release")
    return {"profile": profile,
            "release_sha256": {kind: hashlib.sha256(value).hexdigest()
                               for kind, value in first.items()},
            "checked_sha256": {kind: hashlib.sha256(value).hexdigest()
                               for kind, value in checked.items()}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--tc-aot", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--work-dir", type=Path)
    args = parser.parse_args(argv)
    if not args.check:
        parser.error("use --check")
    if args.tc_aot is None:
        try:
            args.tc_aot = Path(toolchain.which("tc-aot"))
        except RuntimeError:
            parser.error("--tc-aot is required outside a configured CTest run")
    if args.work_dir is None:
        args.work_dir = ROOT / ".tmp" / "determinism-s11"
    args.work_dir.mkdir(parents=True, exist_ok=True)
    profiles = ("aarch64-linux-user", "aarch64-baremetal",
                "arm32-baremetal", "riscv32-baremetal")
    with tempfile.TemporaryDirectory(prefix="tc-s11-det-", dir=args.work_dir) as tmp:
        records = [check_profile(profile, args.tc_aot, Path(tmp))
                   for profile in profiles]
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps({"schema": 1, "kind": "S11-determinism",
                                           "checks": records}, indent=2,
                                          sort_keys=True) + "\n", encoding="utf-8")
    print(f"{CASE_ID}: four-profile asm/ELF/flat repeat, cross-root, O0/O2 "
          f"and checked/release separation passed")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
        print(f"S11 determinism: {error}", file=sys.stderr)
        raise SystemExit(1)
