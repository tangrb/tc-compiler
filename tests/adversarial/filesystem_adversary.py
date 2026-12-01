#!/usr/bin/env python3
"""Adversarial filesystem identity and output-publication checks."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TMP_ROOT = ROOT / ".tmp"
PROGRAM = "#program\n_ = writeln int32, 1\n"
BAD_PROGRAM = "#program\nvar x: int32 = copy int32, missing\n"


def run(command: list[str], cwd: Path, timeout: int = 10) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "TMPDIR": str(TMP_ROOT)})
    return subprocess.run(command, cwd=cwd, capture_output=True, timeout=timeout, env=env)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tc_vm")
    parser.add_argument("tc_aot")
    args = parser.parse_args()
    vm = str(Path(args.tc_vm).resolve())
    aot = str(Path(args.tc_aot).resolve())
    failures: list[str] = []
    checks = 0

    def check(condition: bool, message: str) -> None:
        nonlocal checks
        checks += 1
        if not condition:
            failures.append(message)

    with tempfile.TemporaryDirectory(prefix="adversarial-filesystem-", dir=TMP_ROOT) as temporary:
        root = Path(temporary)
        source = root / "root.tc"
        source.write_text(PROGRAM, encoding="utf-8")
        original = source.read_bytes()
        hard = root / "hard.tc"
        hard.hardlink_to(source)
        symlink = root / "sym.tc"
        symlink.symlink_to(source.name)
        directory = root / "directory"
        directory.mkdir()
        fifo = root / "fifo"
        os.mkfifo(fifo)

        for label, output in (("hardlink", hard), ("symlink", symlink),
                              ("directory", directory), ("fifo", fifo)):
            result = run([vm, f"--dump-ir={output}", str(source)], root)
            check(result.returncode == 2 and result.stdout == b"",
                  f"VM rejects {label} output: rc={result.returncode} stderr={result.stderr!r}")
            check(source.read_bytes() == original, f"VM {label} output changed source")

        first = root / "first.ir"
        second = root / "second.stats"
        first.write_bytes(b"first")
        second.hardlink_to(first)
        result = run([vm, f"--dump-ir={first}", f"--stats-out={second}", "--stats",
                      str(source)], root)
        check(result.returncode == 2 and first.read_bytes() == b"first",
              f"VM rejects aliasing explicit outputs: rc={result.returncode}")

        merged = subprocess.run(
            ["/bin/sh", "-c", 'exec "$@" 2>&1', "sh", vm, "--stats", str(source)],
            cwd=root, capture_output=True, timeout=10,
            env={**os.environ, "LC_ALL": "C", "LANG": "C", "TZ": "UTC",
                 "TMPDIR": str(TMP_ROOT)},
        )
        check(merged.returncode == 2 and merged.stdout == b"",
              f"VM rejects fd1/fd2 mixing: rc={merged.returncode}")

        for label, output in (("hardlink", hard), ("symlink", symlink),
                              ("directory", directory), ("fifo", fifo)):
            result = run([aot, "--emit=asm", f"--output={output}", str(source)], root)
            check(result.returncode == 2 and result.stdout == b"",
                  f"AOT rejects {label} output: rc={result.returncode} stderr={result.stderr!r}")
            check(source.read_bytes() == original, f"AOT {label} output changed source")

        cycle = root / "cycle"
        cycle.symlink_to(cycle.name)
        result = run([aot, "--emit=asm", f"--output={cycle / 'out.s'}", str(source)], root)
        check(result.returncode == 2,
              f"AOT rejects intermediate symlink cycle: rc={result.returncode}")

        bad = root / "bad.tc"
        bad.write_text(BAD_PROGRAM, encoding="utf-8")
        existing = root / "existing.ir"
        existing.write_bytes(b"preserve-me")
        result = run([vm, f"--dump-ir={existing}", str(bad)], root)
        check(result.returncode == 1 and existing.read_bytes() == b"preserve-me",
              f"diagnostic preserves existing output: rc={result.returncode}")

        reserved = root / "reserved.ir"
        result = run([vm, f"--dump-ir={reserved}", str(bad)], root)
        check(result.returncode == 1 and not reserved.exists(),
              "diagnostic removes newly reserved output")

    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        print(f"adversarial filesystem: {len(failures)} failure(s), {checks} checks")
        return 1
    print(f"adversarial filesystem: {checks} identity/publication checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
