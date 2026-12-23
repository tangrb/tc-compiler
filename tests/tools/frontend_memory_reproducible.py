#!/usr/bin/env python3
"""Verify that two Release stats builds reproduce the probe and core report."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "tests/tools/frontend_memory_baseline.py"
COMPILER = "clang"
for candidate in ("/opt/homebrew/opt/llvm/bin/clang",
                  "/usr/local/opt/llvm/bin/clang"):
    if Path(candidate).is_file():
        COMPILER = candidate
        break


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def run(command: list[str], cwd: Path, timeout: int = 900) -> subprocess.CompletedProcess:
    result = subprocess.run(command, cwd=cwd, text=True, capture_output=True,
                            timeout=timeout, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(command)}\n"
                           f"{result.stderr.strip()}")
    return result


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_report(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    output = args.output_dir.resolve()
    try:
        output.relative_to((ROOT / ".tmp").resolve())
    except ValueError:
        parser.error("--output-dir must remain beneath .tmp/")
    output.mkdir(parents=True, exist_ok=True)

    try:
        with tempfile.TemporaryDirectory(prefix="run-", dir=output) as temporary:
            work = Path(temporary)
            binaries = []
            reports = []
            report_files = []
            for name in ("a", "b"):
                build = work / f"build-{name}"
                run(["cmake", "-S", str(ROOT), "-B", str(build),
                     "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_C_COMPILER={COMPILER}",
                     "-DTC_FRONTEND_MEMORY_STATS=ON"],
                    ROOT, 600)
                run(["cmake", "--build", str(build), "--target",
                     "tc_frontend_memory_probe", "-j", str(args.jobs)], ROOT, 900)
                binary = build / "tests/tc_frontend_memory_probe"
                binaries.append(digest(binary))
                report = work / f"core-{name}.json"
                run([sys.executable, str(BASELINE), "--build-dir", str(build),
                     "--phase", "Bfa", "--fixture", "FM-00", "--output", str(report),
                     "--report-kind", "deterministic_core", "--repeat", "1",
                     "--verify-repeat"], ROOT, 600)
                reports.append(json.loads(report.read_text(encoding="utf-8")))
                retained = output / f"core-{name}.json"
                write_report(retained, reports[-1])
                report_files.append({"path": retained.name, "sha256": digest(retained)})
            require(binaries[0] == binaries[1],
                    f"probe binary differs across builds: {binaries[0]} != {binaries[1]}")
            require(reports[0] == reports[1],
                    "deterministic_core report differs across builds")
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"frontend-memory reproducible: {exc}", file=sys.stderr)
        return 1
    report = {
        "schema": "tc-frontend-memory-reproducible-v1",
        "status": "passed",
        "binary_sha256": binaries[0],
        "report_sha256": [hashlib.sha256(
            json.dumps(item, sort_keys=True).encode("utf-8")).hexdigest()
            for item in reports],
        "builds": 2,
        "reports": report_files,
    }
    write_report(output / "reproducible.json", report)
    print(json.dumps({"output": str(output / "reproducible.json"),
                      "binary_sha256": binaries[0], "reports": 2}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
