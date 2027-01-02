#!/usr/bin/env python3
"""Verify that two Release stats builds reproduce the probe and core report."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "tests/tools/frontend_memory_baseline.py"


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


def cmake_value(build_dir: Path, key: str) -> str:
    cache = build_dir / "CMakeCache.txt"
    require(cache.is_file(), f"candidate CMakeCache is missing: {cache}")
    match = re.search(rf"^{re.escape(key)}:[^=]*=(.*)$", cache.read_text(
        encoding="utf-8"), re.MULTILINE)
    return match.group(1) if match else ""


def cmake_c_compiler(build_dir: Path) -> str:
    version = ".".join(cmake_value(build_dir, f"CMAKE_CACHE_{part}_VERSION")
                       for part in ("MAJOR", "MINOR", "PATCH"))
    require(all(part for part in version.split(".")),
            "candidate CMake cache has no compiler ABI version")
    compiler_file = build_dir / "CMakeFiles" / version / "CMakeCCompiler.cmake"
    require(compiler_file.is_file(), f"candidate compiler file is missing: {compiler_file}")
    match = re.search(r'set\(CMAKE_C_COMPILER "([^"]+)"\)',
                      compiler_file.read_text(encoding="utf-8"))
    require(match is not None, f"candidate compiler path is missing: {compiler_file}")
    return match.group(1)


def cmake_generator(build_dir: Path) -> str:
    return cmake_value(build_dir, "CMAKE_GENERATOR")


def candidate_build_config(build_dir: Path) -> dict[str, str]:
    manifest_path = build_dir / "tc-toolchain.json"
    require(manifest_path.is_file(), f"candidate toolchain manifest is missing: {manifest_path}")
    compiler = cmake_c_compiler(build_dir)
    require(Path(compiler).is_file(), f"candidate C compiler is missing: {compiler}")
    require(cmake_value(build_dir, "CMAKE_BUILD_TYPE") == "Release",
            "candidate reproducible build must be Release")
    require(cmake_value(build_dir, "TC_FRONTEND_MEMORY_STATS") == "ON",
            "candidate reproducible build must enable frontend memory statistics")
    config = {
        "CMAKE_BUILD_TYPE": "Release",
        "CMAKE_C_COMPILER": compiler,
        "CMAKE_C_COMPILER_LAUNCHER": cmake_value(
            build_dir, "CMAKE_C_COMPILER_LAUNCHER"),
        "CMAKE_C_FLAGS": cmake_value(build_dir, "CMAKE_C_FLAGS"),
        "CMAKE_C_FLAGS_RELEASE": cmake_value(build_dir, "CMAKE_C_FLAGS_RELEASE"),
        "CMAKE_EXE_LINKER_FLAGS": cmake_value(build_dir, "CMAKE_EXE_LINKER_FLAGS"),
        "CMAKE_EXE_LINKER_FLAGS_RELEASE": cmake_value(
            build_dir, "CMAKE_EXE_LINKER_FLAGS_RELEASE"),
        "TC_ENABLE_AOT_TESTS": cmake_value(build_dir, "TC_ENABLE_AOT_TESTS") or "ON",
        "TC_FRONTEND_MEMORY_STATS": "ON",
        "TC_COMPILER_CACHE": cmake_value(build_dir, "TC_COMPILER_CACHE") or "OFF",
    }
    for key in ("CMAKE_C_FLAGS", "CMAKE_C_FLAGS_RELEASE",
                "CMAKE_EXE_LINKER_FLAGS", "CMAKE_EXE_LINKER_FLAGS_RELEASE"):
        require("-fsanitize=" not in config[key],
                "candidate reproducible build must not use sanitizers")
    return config


def require_candidate_match(candidate_binary: Path, candidate_report: dict,
                            binary_sha256: str, report: dict) -> None:
    require(digest(candidate_binary) == binary_sha256,
            "reproducible probe differs from the candidate")
    require(candidate_report == report,
            "reproducible deterministic report differs from the candidate")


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
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--phase", choices=("Bfa", "Bfb"), default="Bfa")
    parser.add_argument("--fixture", choices=("FM-00", "FM-14", "FM-15"), default="FM-00")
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
        build_dir = args.build_dir.resolve()
        config = candidate_build_config(build_dir)
        generator = cmake_generator(build_dir)
        candidate_binary = build_dir / "tests/tc_frontend_memory_probe"
        require(candidate_binary.is_file(), f"candidate probe is missing: {candidate_binary}")
        with tempfile.TemporaryDirectory(prefix="run-", dir=output) as temporary:
            work = Path(temporary)
            candidate_report_path = work / "candidate-core.json"
            run([sys.executable, str(BASELINE), "--build-dir", str(build_dir),
                 "--phase", args.phase, "--fixture", args.fixture, "--output",
                 str(candidate_report_path), "--report-kind", "deterministic_core",
                 "--repeat", "1", "--verify-repeat"], ROOT, 600)
            candidate_report = json.loads(candidate_report_path.read_text(encoding="utf-8"))
            binaries = []
            reports = []
            report_files = []
            for name in ("a", "b"):
                build = work / f"build-{name}"
                command = ["cmake", "-S", str(ROOT), "-B", str(build)]
                if generator:
                    command[1:1] = ["-G", generator]
                command.extend(f"-D{key}={value}" for key, value in config.items())
                run(command, ROOT, 600)
                run(["cmake", "--build", str(build), "--target",
                     "tc_frontend_memory_probe", "-j", str(args.jobs)], ROOT, 900)
                binary = build / "tests/tc_frontend_memory_probe"
                binaries.append(digest(binary))
                report = work / f"core-{name}.json"
                run([sys.executable, str(BASELINE), "--build-dir", str(build),
                     "--phase", args.phase, "--fixture", args.fixture, "--output", str(report),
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
            require_candidate_match(candidate_binary, candidate_report,
                                    binaries[0], reports[0])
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
