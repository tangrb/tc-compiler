#!/usr/bin/env python3
"""Validate G16c boundary fixtures against the real compiler tools."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

import frontend_performance_boundary_fixtures as boundaries
import frontend_performance_fixtures as fixtures

ROOT = Path(__file__).resolve().parents[2]
SOURCE_FILE_PROFILES = (
    "aarch64-linux-user",
    "aarch64-baremetal",
    "arm32-baremetal",
    "riscv32-baremetal",
)


class BoundaryCheckError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise BoundaryCheckError(message)


def run(command: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=ROOT, text=True, capture_output=True,
                          timeout=timeout, check=False)


def check_source_file_artifact(artifact: Path, count: int) -> None:
    text = artifact.read_text(encoding="utf-8")
    entries = re.findall(
        r'(?m)^\.Lsource_file_(\d+):\n\s*\.asciz "([^"]*)"$', text)
    expected = ["root.tc"] + [f"lib{index:03d}.tc"
                              for index in range(count - 1)]
    require([int(index) for index, _ in entries] == list(range(count)),
            f"{artifact}: source-file labels are not contiguous and ordered")
    require([name for _, name in entries] == expected,
            f"{artifact}: source-file first-observation order drifted")
    references = re.findall(r"\.Lsource_file_(\d+)(?!\d)", text)
    for index in range(count):
        require(references.count(str(index)) >= 2,
                f"{artifact}: source-file {index} has no trap/location reference")


def check_source_case(fixture: dict, output_dir: Path, tc_vm: Path,
                      tc_aot: Path) -> str:
    fixture_id = fixture["id"]
    root = next(item for item in fixture["files"] if item["role"] == "root")
    source = output_dir / root["path"]
    expected = fixture["expected"]
    if fixture_id.startswith("FP-BOUNDARY-SOURCEFILES-"):
        require(expected.get("target_status") == "accept",
                f"{fixture_id}: frozen target expectation is not acceptance")
        count = int(fixture["metadata"]["source_files"])
        for profile in SOURCE_FILE_PROFILES:
            artifact = output_dir / fixture_id / f"{profile}.s"
            artifact.parent.mkdir(parents=True, exist_ok=True)
            command = [str(tc_aot), "--emit=asm", f"--profile={profile}",
                       f"--output={artifact}", str(source)]
            result = run(command)
            require(result.returncode == 0,
                    f"{fixture_id}/{profile}: tc-aot failed: "
                    f"{result.stderr.strip()}")
            check_source_file_artifact(artifact, count)
            first = artifact.read_bytes()
            result = run(command)
            require(result.returncode == 0,
                    f"{fixture_id}/{profile}: repeat tc-aot failed: "
                    f"{result.stderr.strip()}")
            require(artifact.read_bytes() == first,
                    f"{fixture_id}/{profile}: assembly is not deterministic")
        return "four_profile_accept"
    if expected["status"] == "accept":
        result = run([str(tc_vm), "--static-only", str(source)])
        require(result.returncode == 0,
                f"{fixture_id}: expected acceptance, got {result.returncode}: "
                f"{result.stderr.strip()}")
        return "accept"
    require(expected["status"] == "diagnostic",
            f"{fixture_id}: unsupported expected status")
    result = run([str(tc_vm), "--sem-only", str(source)])
    require(result.returncode != 0 and expected["code"] in result.stderr,
            f"{fixture_id}: expected {expected['code']}, got {result.returncode}: "
            f"{result.stderr.strip()}")
    return "diagnostic"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tc-vm", required=True, type=Path)
    parser.add_argument("--tc-aot", required=True, type=Path)
    parser.add_argument("--unit", required=True, type=Path)
    parser.add_argument("--output-dir", type=Path,
                        default=boundaries.DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        require(args.tc_vm.is_file() and args.tc_aot.is_file() and args.unit.is_file(),
                "boundary checker products are missing")
        for tool, default_manifest, default_output in (
            (fixtures, fixtures.DEFAULT_MANIFEST, fixtures.DEFAULT_OUTPUT),
            (boundaries, boundaries.DEFAULT_MANIFEST, args.output_dir),
        ):
            manifest = json.loads(default_manifest.read_text(encoding="utf-8"))
            tool.validate_manifest(manifest)
            tool.materialize(default_output, manifest)
            tool.check_output(default_output, manifest)
        manifest = json.loads(boundaries.DEFAULT_MANIFEST.read_text(encoding="utf-8"))
        outcomes = {}
        for fixture in manifest["fixtures"]:
            if fixture["kind"] == "probe":
                result = run([str(args.unit)])
                require(result.returncode == 0,
                        f"{fixture['id']}: private probe failed: {result.stderr.strip()}")
                outcomes[fixture["id"]] = "probe_pass"
            else:
                outcomes[fixture["id"]] = check_source_case(
                    fixture, args.output_dir, args.tc_vm, args.tc_aot)
        print(json.dumps({"fixtures": len(outcomes), "outcomes": outcomes},
                         sort_keys=True))
        return 0
    except (BoundaryCheckError, OSError, ValueError,
            subprocess.SubprocessError) as exc:
        print(f"frontend-performance boundary check: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
