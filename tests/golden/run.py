#!/usr/bin/env python3
"""Execute the specification-derived runtime and observation goldens.

Each `kind: run` golden under `w64/` and `w32/` is run with `tc-vm` under the
matching profile and compared byte-for-byte with the reviewed expectation:
stdout bytes, the first `TC_RE_*` trap, and the exit status.  `kind: observe`
uses `tc-aot` from the same build directory and compares static observation
output.  Diagnostic goldens under `common/` are compiled through a program
root, importing library sources when necessary, and compared by stage, code,
primary position and diagnostic count.  The two profile libraries are never
compared with each other.

Usage: python3 tests/golden/run.py <tc-vm>
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TMP_ROOT = HERE.parents[1] / ".tmp"
sys.path.insert(0, str(HERE))

from validate import YamlError, parse_yaml  # noqa: E402

RT_RE = re.compile(
    r"^(?P<file>.*):(?P<line>[0-9]+):(?P<column>[0-9]+): "
    r"error\[RT\]: (?P<code>TC_RE_[A-Z0-9_]+): (?P<name>[^:\n]*?)"
    r"(?: \[[^\n]*\])?$"
)
DIAG_RE = re.compile(
    r"^(?P<file>.*):(?P<line>[0-9]+):(?P<column>[0-9]+): "
    r"error\[(?P<stage>LEX|SYN|LEX/SYN|SEM|CT|IMPORT)\]: "
    r"(?P<code>TC_CE_[A-Z0-9_]+):"
)


def bytes_from_hex(value: str) -> bytes:
    return bytes.fromhex("".join(value.split()))


def run_observe(vm: str, data: dict) -> list[str]:
    with tempfile.TemporaryDirectory(prefix="tc-golden-observe-", dir=TMP_ROOT) as tmp:
        root = Path(tmp)
        source = root / "root.tc"
        stats = root / "stats.txt"
        source.write_text(data["source"], encoding="utf-8")
        argv = [str(Path(vm).with_name("tc-aot")),
                "--profile=aarch64-linux-user", "--static-only", "--stats",
                f"--stats-out={stats}", str(source)]
        proc = subprocess.run(
            argv, capture_output=True, timeout=30,
            env={"LC_ALL": "C", "LANG": "C", "TZ": "UTC",
                 "TMPDIR": str(TMP_ROOT),
                 "PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        )
        expect = data["expect"]
        problems = []
        if proc.stdout != bytes_from_hex(expect["stdout_hex"]):
            problems.append("stdout differs")
        if proc.stderr != bytes_from_hex(expect["stderr_hex"]):
            problems.append(f"stderr {proc.stderr!r}")
        if proc.returncode != expect["exit"]:
            problems.append(f"exit {proc.returncode} != {expect['exit']}")
        if not stats.is_file():
            problems.append("stats output is missing")
        elif stats.read_text(encoding="utf-8") != expect["stats"]:
            problems.append("stats differ")
        return problems


def run_diagnostic(vm: str, data: dict) -> list[str]:
    with tempfile.TemporaryDirectory(prefix="tc-golden-diagnostic-", dir=TMP_ROOT) as tmp:
        root = Path(tmp)
        source_name = data["source_file"]
        source = root / source_name
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(data["source"], encoding="utf-8")
        if data["source"].startswith("#lib\n"):
            entry = root / "root.tc"
            entry.write_text(
                f"#program\nimport {source.stem}\n", encoding="utf-8")
        else:
            entry = source
        argv = [str(Path(vm).with_name("tc-aot")),
                "--profile=aarch64-linux-user", "--static-only",
                f"--include={root}", str(entry)]
        proc = subprocess.run(
            argv, capture_output=True, timeout=30,
            env={"LC_ALL": "C", "LANG": "C", "TZ": "UTC",
                 "TMPDIR": str(TMP_ROOT),
                 "PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        )
        lines = proc.stderr.decode("utf-8", "replace").splitlines()
        diagnostics = [match for line in lines
                       if (match := DIAG_RE.match(line))]
        unexpected = [line for line in lines
                      if line.strip() and not DIAG_RE.match(line)]
        expect = data["expect"]
        problems = [f"unexpected stderr {unexpected!r}"] if unexpected else []
        if proc.returncode != 1:
            problems.append(f"exit {proc.returncode} != 1")
        if proc.stdout:
            problems.append(f"unexpected stdout {proc.stdout!r}")
        if len(diagnostics) != 1:
            problems.append(f"diagnostic count {len(diagnostics)} != 1")
        else:
            diagnostic = diagnostics[0]
            primary = expect["primary"]
            try:
                actual_file = Path(diagnostic.group("file")).resolve().relative_to(
                    root).as_posix()
            except ValueError:
                actual_file = diagnostic.group("file")
            actual = {
                "file": actual_file,
                "line": int(diagnostic.group("line")),
                "column": int(diagnostic.group("column")),
            }
            expected = {"file": primary.get("file", source_name), **primary}
            if actual != expected:
                problems.append(f"primary {actual!r} != {expected!r}")
            if diagnostic.group("stage") != expect["stage"]:
                problems.append(
                    f"stage {diagnostic.group('stage')!r} != {expect['stage']!r}")
            if diagnostic.group("code") != expect["code"]:
                problems.append(
                    f"code {diagnostic.group('code')!r} != {expect['code']!r}")
        return problems


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: run.py <tc-vm>", file=sys.stderr)
        return 2
    tool = sys.argv[1]
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    failures = 0
    checked = 0
    for profile in ("w64", "w32"):
        root = HERE / profile
        for path in sorted(root.glob("*.golden.yaml")):
            try:
                data = parse_yaml(path.read_text(encoding="utf-8"))
            except (OSError, YamlError) as exc:
                print(f"FAIL {path}: cannot parse: {exc}")
                failures += 1
                continue
            if not isinstance(data, dict):
                continue
            if data.get("kind") == "observe":
                checked += 1
                problems = run_observe(tool, data)
                if problems:
                    print(f"FAIL {data.get('id')} ({path.name}): {'; '.join(problems)}")
                    failures += 1
                continue
            if data.get("kind") != "run":
                continue
            checked += 1
            expect = data["expect"]
            run = data.get("run") or {}
            stdin_bytes = bytes_from_hex(run.get("stdin_hex", ""))
            argv = [tool]
            argv.append(
                "--profile=w32"
                if data.get("profile") == "w32"
                else "--profile=aarch64-linux-user"
            )
            with tempfile.TemporaryDirectory(
                    prefix="tc-golden-", dir=TMP_ROOT) as tmp:
                source = Path(tmp) / "root.tc"
                source.write_text(data["source"], encoding="utf-8")
                argv.append(str(source))
                proc = subprocess.run(
                    argv,
                    input=stdin_bytes,
                    capture_output=True,
                    timeout=30,
                    env={
                        "LC_ALL": "C",
                        "LANG": "C",
                        "TZ": "UTC",
                        "TMPDIR": str(TMP_ROOT),
                        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                    },
                )
            stderr = proc.stderr.decode("utf-8", "replace")
            traps = [
                match
                for match in (RT_RE.match(line) for line in stderr.splitlines())
                if match
            ]
            unexpected = [
                line
                for line in stderr.splitlines()
                if line.strip() and not RT_RE.match(line)
            ]
            problems = []
            if unexpected:
                problems.append(f"unexpected stderr {unexpected!r}")
            expected_stdout = bytes_from_hex(expect["stdout_hex"])
            if proc.stdout != expected_stdout:
                problems.append(
                    f"stdout {proc.stdout.hex()} != {expected_stdout.hex()}"
                )
            expected_trap = expect["trap"]
            actual_trap = traps[0].group("code") if len(traps) == 1 else None
            if len(traps) > 1:
                problems.append("more than one runtime trap")
            if actual_trap != expected_trap:
                problems.append(f"trap {actual_trap!r} != {expected_trap!r}")
            if proc.returncode != expect["exit"]:
                problems.append(
                    f"exit {proc.returncode} != {expect['exit']}"
                )
            termination = (
                "trap" if expected_trap is not None else "normal"
            )
            if expect["termination"] != termination:
                problems.append("golden termination field disagrees with trap")
            if problems:
                print(f"FAIL {data.get('id')} ({path.name}): {'; '.join(problems)}")
                failures += 1
    for path in sorted((HERE / "common").glob("*.golden.yaml")):
        try:
            data = parse_yaml(path.read_text(encoding="utf-8"))
        except (OSError, YamlError) as exc:
            print(f"FAIL {path}: cannot parse: {exc}")
            failures += 1
            continue
        if not isinstance(data, dict) or data.get("kind") != "diagnostic":
            continue
        checked += 1
        problems = run_diagnostic(tool, data)
        if problems:
            print(f"FAIL {data.get('id')} ({path.name}): {'; '.join(problems)}")
            failures += 1
    if failures:
        print(f"golden.run: {failures} failure(s) of {checked} golden(s)")
        return 1
    print(f"golden.run: {checked} golden(s) passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
