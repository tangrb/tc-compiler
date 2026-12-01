#!/usr/bin/env python3
"""Focused checks for the S1 determinism runner's shard/phase interface."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: s1_determinism_unit.py <tc-vm> <adapter>", file=sys.stderr)
        return 2
    script = Path(__file__).with_name("s1_determinism.py")
    adapter = Path(sys.argv[2]).resolve()
    with tempfile.TemporaryDirectory(prefix="s1-determinism-") as temporary:
        root = Path(temporary)
        suite = root / "suite"
        suite.mkdir()
        for index in range(5):
            (suite / f"case-{index}.tc").write_text("#program\n")
        fixtures = Path(__file__).resolve().parents[1] / "conformance" / "static" / "syn"
        for name in ("var_missing_rhs", "var_missing_eq"):
            for suffix in (".tc", ".yaml"):
                shutil.copyfile(fixtures / f"{name}{suffix}",
                                suite / f"{name}{suffix}")
        for index in range(2):
            result = subprocess.run(
                [sys.executable, str(script), str(Path(sys.argv[1]).resolve()),
                 str(adapter), str(suite), str(root / f"work-{index}"),
                 "--phase", "repeated", "--shard-index", str(index),
                 "--shard-count", "2"],
                capture_output=True, text=True, timeout=60,
            )
            if result.returncode != 0:
                print(result.stdout, end="")
                print(result.stderr, end="", file=sys.stderr)
                return 1
        ordered = subprocess.run(
            [sys.executable, str(script), str(Path(sys.argv[1]).resolve()),
             str(adapter), str(suite), str(root / "ordered"),
             "--phase", "order", "--shard-index", "0", "--shard-count", "2"],
            capture_output=True, text=True, timeout=60,
        )
        if ordered.returncode != 0:
            print(ordered.stdout, end="")
            print(ordered.stderr, end="", file=sys.stderr)
            return 1
        full = subprocess.run(
            [sys.executable, str(script), str(Path(sys.argv[1]).resolve()),
             str(adapter), str(suite), str(root / "full"),
             "--phase", "harness"],
            capture_output=True, text=True, timeout=60,
        )
        if full.returncode != 0:
            print(full.stdout, end="")
            print(full.stderr, end="", file=sys.stderr)
            return 1
        invalid = subprocess.run(
            [sys.executable, str(script), str(Path(sys.argv[1]).resolve()),
             str(adapter), str(suite), str(root / "invalid"),
             "--shard-index", "2", "--shard-count", "2"],
            capture_output=True, text=True, timeout=20,
        )
        if invalid.returncode != 2:
            print("invalid shard was not rejected with exit 2", file=sys.stderr)
            return 1
    print("determinism runner: shard and argument checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
