#!/usr/bin/env python3
"""Validate G16c boundary fixtures against the real compiler tools."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

import frontend_performance_boundary_fixtures as boundaries
import frontend_performance_fixtures as fixtures

ROOT = Path(__file__).resolve().parents[2]


class BoundaryCheckError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise BoundaryCheckError(message)


def run(command: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=ROOT, text=True, capture_output=True,
                          timeout=timeout, check=False)


def check_source_case(fixture: dict, output_dir: Path, tc_vm: Path,
                      tc_aot: Path, sourcefiles_257: str) -> str:
    fixture_id = fixture["id"]
    root = next(item for item in fixture["files"] if item["role"] == "root")
    source = output_dir / root["path"]
    expected = fixture["expected"]
    if fixture_id == "FP-BOUNDARY-SOURCEFILES-257":
        artifact = output_dir / fixture_id / "out.s"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        result = run([str(tc_aot), "--emit=asm", f"--output={artifact}",
                      str(source)])
        if sourcefiles_257 == "accept":
            require(result.returncode == 0,
                    f"{fixture_id}: expected target success, got {result.returncode}")
        else:
            require(result.returncode != 0 and
                    "too many source files" in result.stderr,
                    f"{fixture_id}: B0 capability limit was not observed")
        return "b0_limit" if sourcefiles_257 == "limit" else "target_accept"
    if fixture_id.startswith("FP-BOUNDARY-SOURCEFILES-"):
        artifact = output_dir / fixture_id / "out.s"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        result = run([str(tc_aot), "--emit=asm", f"--output={artifact}",
                      str(source)])
        require(result.returncode == 0,
                f"{fixture_id}: tc-aot failed: {result.stderr.strip()}")
        return "aot_accept"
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
    parser.add_argument("--sourcefiles-257", choices=("limit", "accept"),
                        default="limit")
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
                    fixture, args.output_dir, args.tc_vm, args.tc_aot,
                    args.sourcefiles_257)
        print(json.dumps({"fixtures": len(outcomes), "outcomes": outcomes},
                         sort_keys=True))
        return 0
    except (BoundaryCheckError, OSError, ValueError,
            subprocess.SubprocessError) as exc:
        print(f"frontend-performance boundary check: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
