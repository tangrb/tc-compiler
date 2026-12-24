#!/usr/bin/env python3
"""Adversarial filesystem identity and output-publication checks."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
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
        lib = root / "lib.tc"
        lib.write_text("#lib\npublic func f() int32 then\n_ = return 1\nend\n",
                       encoding="utf-8")
        lib_original = lib.read_bytes()
        import_source = root / "import_root.tc"
        import_source.write_text(
            "#program\nimport lib\nvar x: int32 = call lib.f\n_ = writeln int32, x\n",
            encoding="utf-8")
        lib_hard = root / "lib_hard.tc"
        lib_hard.hardlink_to(lib)
        lib_sym = root / "lib_sym.tc"
        lib_sym.symlink_to(lib.name)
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

        for label, output in (("hardlink", lib_hard), ("symlink", lib_sym)):
            result = run([vm, f"--dump-ir={output}", str(import_source)], root)
            check(result.returncode == 2 and result.stdout == b"",
                  f"VM rejects {label} import output: rc={result.returncode} "
                  f"stderr={result.stderr!r}")
            check(lib.read_bytes() == lib_original,
                  f"VM {label} import output changed imported source")
            result = run([aot, "--emit=asm", f"--output={output}",
                          str(import_source)], root)
            check(result.returncode == 2 and result.stdout == b"",
                  f"AOT rejects {label} import output: rc={result.returncode} "
                  f"stderr={result.stderr!r}")
            check(lib.read_bytes() == lib_original,
                  f"AOT {label} import output changed imported source")

        for label, output in (("hardlink", hard), ("symlink", symlink),
                              ("directory", directory), ("fifo", fifo)):
            result = run([vm, f"--dump-linemap={output}", str(source)], root)
            check(result.returncode == 2 and result.stdout == b"",
                  f"VM rejects {label} linemap output: rc={result.returncode} "
                  f"stderr={result.stderr!r}")
            check(source.read_bytes() == original,
                  f"VM {label} linemap output changed source")
            result = run([vm, "--stats", f"--stats-out={output}", str(source)], root)
            check(result.returncode == 2 and result.stdout == b"",
                  f"VM rejects {label} stats output: rc={result.returncode} "
                  f"stderr={result.stderr!r}")
            check(source.read_bytes() == original,
                  f"VM {label} stats output changed source")

        result = run([vm, f"--dump-ir={cycle / 'out.ir'}", str(source)], root)
        check(result.returncode == 2,
              f"VM rejects intermediate symlink cycle: rc={result.returncode}")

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

        existing_asm = root / "existing.s"
        existing_asm.write_bytes(b"preserve-asm")
        result = run([aot, "--emit=asm", f"--output={existing_asm}", str(bad)], root)
        check(result.returncode == 1 and existing_asm.read_bytes() == b"preserve-asm",
              f"AOT diagnostic preserves existing output: rc={result.returncode}")
        reserved_asm = root / "reserved.s"
        result = run([aot, "--emit=asm", f"--output={reserved_asm}", str(bad)], root)
        check(result.returncode == 1 and not reserved_asm.exists(),
              "AOT diagnostic removes newly reserved output")

        clang = shutil.which("clang")
        check(clang is not None, "clang is required for the workspace replacement probe")
        if clang is not None:
            race_tmp = root / "workspace-race-tmp"
            race_tmp.mkdir()
            wrapper = root / "workspace-race-cc"
            wrapper.write_text(
                "#!/bin/sh\n"
                "d=$(find \"$TMPDIR\" -maxdepth 1 -type d -name 'tc-aot-*' | head -n 1)\n"
                "if [ -n \"$d\" ]; then\n"
                "  mv \"$d\" \"$d.old\"\n"
                "  mkdir \"$d\"\n"
                "fi\n"
                f"exec \"{clang}\" \"$@\"\n",
                encoding="utf-8")
            wrapper.chmod(0o700)
            race_env = os.environ.copy()
            race_env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC",
                             "TMPDIR": str(race_tmp)})
            raced = subprocess.run(
                [aot, "--emit=obj", f"--cc={wrapper}",
                 f"--output={root / 'workspace-race.o'}", str(source)],
                cwd=root, capture_output=True, timeout=30, env=race_env)
            entries = list(race_tmp.iterdir())
            replacements = [entry for entry in entries
                            if entry.name.startswith("tc-aot-") and
                            not entry.name.endswith(".old")]
            renamed = [entry for entry in entries if entry.name.endswith(".old")]
            check(raced.returncode == 70 and bool(replacements),
                  f"AOT workspace replacement was not failed closed: rc={raced.returncode} "
                  f"entries={[entry.name for entry in entries]!r}")
            for entry in replacements + renamed:
                entry.rmdir()
            race_tmp.rmdir()

    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        print(f"adversarial filesystem: {len(failures)} failure(s), {checks} checks")
        return 1
    print(f"adversarial filesystem: {checks} identity/publication checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
