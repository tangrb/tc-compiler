#!/usr/bin/env python3
"""M0b product-suite skeletons for the frozen 0.0.50 inline-asm corpus.

Each mode asserts the eventual product behavior.  The CTest registrations use
WILL_FAIL until the corresponding M1-M4 implementation lands.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/tools"))
import inline_asm_fixtures as fixtures  # noqa: E402

MODES = (
    "frontend", "ir", "shape", "execution", "runtime",
    "conformance", "determinism", "adversarial",
)
OLD_FAILURE_MESSAGES = {
    "frontend": "frontend skeleton still rejects valid raw asm",
    "ir": "IR skeleton static check failed",
    "shape": "asm shape skeleton failed",
    "execution": "ELF skeleton failed",
    "runtime": "runtime intrinsic lowering is not visible",
    "conformance": "ELF skeleton failed",
    "determinism": "asm shape skeleton failed",
    "adversarial": "unsafe raw asm did not produce the frozen diagnostic",
}


def is_expected_old_failure(mode: str, stderr: str) -> bool:
    return mode in OLD_FAILURE_MESSAGES and OLD_FAILURE_MESSAGES[mode] in stderr


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run(command: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"command timed out: {command}") from exc


def select(manifest: dict, subcase_id: str) -> tuple[Path, dict]:
    for case in manifest["cases"]:
        if not any(sub["id"] == subcase_id for sub in case["subcases"]):
            continue
        case_dir = ROOT / "tests/fixtures/inline_asm" / case["directory"]
        sidecar = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
        require(sidecar.get("case_id") == case["id"] and
                sidecar.get("directory") == case["directory"],
                f"sidecar identity mismatch for {subcase_id}")
        for sub in sidecar["subcases"]:
            if sub["id"] == subcase_id:
                return case_dir, sub
    raise RuntimeError(f"missing frozen subcase {subcase_id}")


def materialize(case_dir: Path, sub: dict, work: Path) -> Path:
    return fixtures.materialize_source(case_dir, sub, work)


def check(mode: str, args: argparse.Namespace) -> dict:
    require(mode in MODES, f"unknown skeleton mode {mode}")
    manifest = json.loads((ROOT / "tests/fixtures/inline_asm/manifest.json").read_text(encoding="utf-8"))
    work = args.work_dir / mode
    work.mkdir(parents=True, exist_ok=True)
    tc_aot = str(args.tc_aot.resolve())

    if mode == "runtime":
        source = work / "runtime.tc"
        source.write_text("#program\n_ = writeln int32, 0\n", encoding="utf-8")
        dump = work / "runtime.ir"
        result = run([tc_aot, "--profile=aarch64-linux-user", "--static-only",
                      f"--dump-ir={dump}", str(source)])
        require(result.returncode == 0, "runtime skeleton static check failed")
        require(dump.is_file() and "intrinsic.TC_INTR_RT_IO_WRITE_INT" in dump.read_text(encoding="utf-8"),
                "runtime intrinsic lowering is not visible")
        return {"mode": mode, "result": "PASS"}

    subcase_id = "TC-ASM-0013.01" if mode == "adversarial" else "TC-ASM-0001.01"
    case_dir, sub = select(manifest, subcase_id)
    source = materialize(case_dir, sub, work)
    include = f"--include={case_dir}"

    if mode == "frontend":
        result = run([tc_aot, "--profile=aarch64-linux-user", "--static-only", include, str(source)])
        require(result.returncode == 0, "frontend skeleton still rejects valid raw asm")
    elif mode == "ir":
        dump = work / "asm.ir"
        result = run([tc_aot, "--profile=aarch64-linux-user", "--static-only",
                      f"--dump-ir={dump}", include, str(source)])
        require(result.returncode == 0, "IR skeleton static check failed")
        require(dump.is_file() and "asm.aarch64" in dump.read_text(encoding="utf-8"),
                "TC_ASM is not visible in IR dump")
    elif mode in {"shape", "determinism"}:
        output = work / "program.s"
        result = run([tc_aot, "--profile=aarch64-linux-user", "--emit=asm",
                      f"--output={output}", include, str(source)])
        require(result.returncode == 0 and output.is_file(), "asm shape skeleton failed")
        text = output.read_text(encoding="utf-8")
        require("add" in text, "raw asm instruction was not emitted")
        if mode == "determinism":
            second = work / "program-second.s"
            again = run([tc_aot, "--profile=aarch64-linux-user", "--emit=asm",
                         f"--output={second}", include, str(source)])
            require(again.returncode == 0 and output.read_bytes() == second.read_bytes(),
                    "asm output is not deterministic")
    elif mode in {"execution", "conformance"}:
        output = work / "program.elf"
        result = run([tc_aot, "--profile=aarch64-linux-user", "--emit=elf",
                      f"--output={output}", include, str(source)])
        require(result.returncode == 0 and output.is_file(), "ELF skeleton failed")
    else:
        result = run([tc_aot, "--profile=aarch64-linux-user", "--static-only", include, str(source)])
        require(result.returncode != 0 and b"TC_CE_UNSAFE_OPERATION" in result.stderr,
                "unsafe raw asm did not produce the frozen diagnostic")
    return {"mode": mode, "result": "PASS"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=MODES, required=True)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = check(args.mode, args)
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        print(f"inline-asm {args.mode} skeleton: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
