#!/usr/bin/env python3
"""Rebuild G16a B1/B2/B3 reports and binaries from their immutable stage tags."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

from frontend_memory_contract import ROOT

ROOT = Path(__file__).resolve().parents[2]
STAGES = (
    ("B1", "m1-v0.0.52"),
    ("B2", "m2-v0.0.52"),
    ("B3", "m3-v0.0.52"),
)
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--repeat", type=int, default=2)
    args = parser.parse_args(argv)
    if args.jobs < 1 or args.repeat < 1:
        parser.error("--jobs and --repeat must be positive")
    output = args.output_dir.resolve()
    try:
        output.relative_to((ROOT / ".tmp").resolve())
    except ValueError:
        parser.error("--output-dir must remain beneath .tmp/")
    require(not output.exists() or not any(output.iterdir()),
            "stage output directory must be new or empty")
    output.mkdir(parents=True, exist_ok=True)

    try:
        for phase, tag in STAGES:
            commit = run(["git", "rev-parse", f"{tag}^{{commit}}"], ROOT).stdout.strip()
            source = output / "sources" / tag
            build = output / "builds" / tag
            source.parent.mkdir(parents=True, exist_ok=True)
            run(["git", "clone", "--shared", "--no-checkout", str(ROOT), str(source)],
                ROOT, 300)
            run(["git", "-C", str(source), "checkout", "--detach", commit], source, 300)
            run(["cmake", "-S", str(source), "-B", str(build),
                 "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_C_COMPILER={COMPILER}",
                 "-DTC_ENABLE_AOT_TESTS=OFF", "-DTC_FRONTEND_MEMORY_STATS=ON"],
                source, 600)
            run(["cmake", "--build", str(build), "--target",
                 "tc_frontend_memory_probe", "-j", str(args.jobs)], source, 900)
            report = output / f"{phase}-FM-00.json"
            run([sys.executable, str(source / "tests/tools/frontend_memory_baseline.py"),
                 "--build-dir", str(build), "--phase", phase, "--fixture", "FM-00",
                 "--output", str(report), "--repeat", str(args.repeat),
                 "--verify-repeat", "--check-thresholds",
                 "--manifest", str(ROOT / "tests/fixtures/frontend_memory/manifest.json"),
                 "--fixtures-dir", str(ROOT / ".tmp/frontend_memory"),
                 "--phase-spec", str(ROOT / "docs/plans/TC-PhaseSpec-0.0.52.json")],
                source, 600)
            shutil.copyfile(build / "tests/tc_frontend_memory_probe",
                            output / f"{phase}-FM-00.bin")
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as exc:
        print(f"frontend-memory stage reports: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"output": str(output), "reports": len(STAGES)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
