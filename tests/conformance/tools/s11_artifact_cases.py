#!/usr/bin/env python3
"""S11 artifact contract: four-profile asm/obj/ELF/flat and static bytes."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests" / "tools"))

from runtime_size_baseline import (  # noqa: E402
    MACHINES, PROFILES, elf_info, fail, load_cases, validate_b1_elf,
)
from s11_checks import require_no_debug_sections, require_repeat  # noqa: E402

CASE_ID = "TC-ARTIFACT-S11-0001"


def run(command: list[str], timeout: int) -> subprocess.CompletedProcess:
    result = subprocess.run(command, capture_output=True, timeout=timeout, check=False)
    if result.returncode != 0:
        fail(f"command failed: {' '.join(command)}\n"
             f"{result.stderr.decode(errors='replace')[-2000:]}")
    return result


def inspect_case(case: dict, profile: str, tc_aot: Path, work: Path,
                 timeout: int) -> dict:
    work.mkdir(parents=True)
    common = [str(tc_aot.resolve()), f"--profile={profile}"]
    if case["checked"]:
        common.append("--checked")
    source = str(case["path"] / "root.tc")
    artifacts = {}
    for kind in ("asm", "obj", "elf", "flat"):
        original = work / f"{case['id']}.{kind}"
        repeated = work / f"{case['id']}.repeat.{kind}"
        run(common + [f"--emit={kind}", f"--output={original}", source], timeout)
        run(common + [f"--emit={kind}", f"--output={repeated}", source], timeout)
        artifacts[kind] = original.read_bytes()
        require_repeat(f"{case['id']} {kind}", artifacts[kind], repeated.read_bytes())
    info = elf_info(artifacts["elf"])
    validate_b1_elf(info, case["id"])
    if info["machine"] != MACHINES[profile] or info["type"] != 2:
        fail(f"{case['id']}: wrong ELF machine/type for {profile}")
    if not info["sections"].get(".text", {}).get("size"):
        fail(f"{case['id']}: empty code section")
    require_no_debug_sections(case["id"], info["sections"])
    return {"id": case["id"], "profile": profile,
            "checked": case["checked"],
            "asm_sha256": hashlib.sha256(artifacts["asm"]).hexdigest(),
            "obj_sha256": hashlib.sha256(artifacts["obj"]).hexdigest(),
            "elf_sha256": info["sha256"],
            "flat_sha256": hashlib.sha256(artifacts["flat"]).hexdigest(),
            "elf_bytes": info["bytes"], "flat_bytes": len(artifacts["flat"]),
            "load_alignments": [load["align"] for load in info["load_segments"]],
            "repeat_identical": True}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tc-aot", required=True, type=Path)
    parser.add_argument("--fixtures", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args(argv)
    if args.jobs < 1 or args.timeout < 1:
        parser.error("--jobs and --timeout must be positive")
    args.work_dir.mkdir(parents=True, exist_ok=True)
    cases = load_cases(args.fixtures)
    with tempfile.TemporaryDirectory(prefix="tc-s11-artifact-", dir=args.work_dir) as tmp:
        root = Path(tmp)

        def inspect(task):
            profile, case = task
            return inspect_case(case, profile, args.tc_aot,
                                root / profile / case["directory"], args.timeout)

        tasks = [(profile, case) for profile in PROFILES for case in cases]
        if args.jobs == 1:
            records = [inspect(task) for task in tasks]
        else:
            with ThreadPoolExecutor(max_workers=min(args.jobs, len(tasks))) as pool:
                records = list(pool.map(inspect, tasks))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"schema": 1, "kind": "S11-artifact",
                                       "checks": records}, indent=2,
                                      sort_keys=True) + "\n", encoding="utf-8")
    print(f"{CASE_ID}: {len(records)} four-profile artifact checks passed -> {args.output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"S11 artifact: {error}", file=sys.stderr)
        raise SystemExit(1)
