#!/usr/bin/env python3
"""Run the frozen 0.0.50 raw-asm frontend matrix through SEM."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/tools"))
import inline_asm_fixtures as fixtures  # noqa: E402

FIXTURES = ROOT / "tests/fixtures/inline_asm"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run(command: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"command timed out: {command}") from exc


def wrapper_for(source: Path, work: Path) -> Path:
    wrapper = work / f"{source.stem}_root.tc"
    wrapper.write_text(
        f"#program\nimport {source.stem}\n"
        f"var y: int32 = call {source.stem}.probe, 7\n"
        f"_ = writeln int32, y\n",
        encoding="utf-8")
    return wrapper


def check_position(sample: dict, source: Path, stderr: str) -> None:
    match = re.search(r":(\d+):(\d+): error\[[A-Z]+\]:", stderr)
    require(match is not None, f"{sample['source']}: missing diagnostic position")
    require((int(match.group(1)), int(match.group(2))) ==
            (sample["line"], sample["column"]),
            f"{sample['source']}: diagnostic position mismatch: {match.group(0)}")
    lines = source.read_text(encoding="utf-8").splitlines()
    token = sample["token"]
    require(lines[sample["line"] - 1][sample["column"] - 1:
                                      sample["column"] - 1 + len(token)] == token,
            f"{sample['source']}: diagnostic token mismatch")


def asm_program(body: str, clauses: str = "in(x: reg)",
                selector: str = "aarch64") -> str:
    return ("#program\nvar x: int32 = copy int32, 7\nunsafe then\n"
            f"    var y: int32 = asm.{selector} {clauses} then\n"
            f"        {body}\n    end\n    _ = writeln int32, y\nend\n")


def adversarial_cases(work: Path, tc_aot: Path, tc_vm: Path) -> int:
    cases = [
        ("reserved-managed-def", asm_program("@@tc_foo:\nnop"), "aarch64-linux-user", "TC_CE_ASM_SYMBOL"),
        ("leading-zero-clobber", asm_program("nop", "clobber(x01)"), "aarch64-linux-user", "TC_CE_ASM_CLOBBER"),
        ("placeholder-overflow", asm_program("mov %0, %999999999999999999999999"), "aarch64-linux-user", "TC_CE_ASM_OPERAND"),
        ("managed-colon-midline", asm_program("nop @@foo:"), "aarch64-linux-user", "TC_CE_ASM_LABEL"),
        ("dot-local-def", asm_program(".Lfoo:\nnop"), "aarch64-linux-user", "TC_CE_SYNTAX"),
        ("dot-local-ref", asm_program(".Lfoo"), "aarch64-linux-user", "TC_CE_ASM_SYMBOL"),
        ("dot-float-invalid", asm_program(".5"), "aarch64-linux-user", "TC_CE_SYNTAX"),
        ("dot-float-valid", asm_program("0.5"), "aarch64-linux-user", None),
        ("numeric-ref", asm_program("1f"), "aarch64-linux-user", "TC_CE_ASM_LABEL"),
        ("hex-nonref", asm_program("0x1b"), "aarch64-linux-user", None),
        ("symbol-assignment", asm_program("foo=1"), "aarch64-linux-user", "TC_CE_ASM_SYMBOL"),
        ("unmanaged-before-symbol", asm_program('foo: .incbin "x"'), "aarch64-linux-user", "TC_CE_ASM_LABEL"),
        ("managed-space", asm_program("@@foo :\nnop"), "aarch64-linux-user", "TC_CE_ASM_LABEL"),
        ("placeholder-valid", asm_program("%%%0"), "aarch64-linux-user", None),
        ("placeholder-leading-zero", asm_program("%01"), "aarch64-linux-user", "TC_CE_ASM_OPERAND"),
        ("clobber-w", asm_program("nop", "clobber(w9)"), "aarch64-linux-user", "TC_CE_ASM_CLOBBER"),
        ("duplicate-managed-label", asm_program("@@L:\n        nop\n        @@L:\n        nop"), "aarch64-linux-user", "TC_CE_ASM_LABEL"),
        ("duplicate-managed-label-ref", asm_program("@@L:\n        nop\n        @@L:\n        b @@L"), "aarch64-linux-user", "TC_CE_ASM_LABEL"),
        ("managed-forward-ref", asm_program("b @@L\n        @@L:\n        nop"), "aarch64-linux-user", None),
        ("riscv-cc", asm_program("nop", "clobber(cc)", "riscv32"), "riscv32-baremetal", "TC_CE_ASM_CLOBBER"),
        ("repeated-empty-clauses", asm_program("nop", " ".join(["out()"] * 4096)),
         "aarch64-linux-user", "TC_CE_ASM_OPERAND"),
        ("repeated-effects", asm_program("nop", selector="aarch64" + ".memory" * 4096),
         "aarch64-linux-user", "TC_CE_ASM_EFFECT"),
    ]
    context = work / "context-keywords.tc"
    context.write_text(
        "#program\nvar asm: int32 = copy int32, 1\n"
        "var reg: int32 = copy int32, 2\nvar imm: int32 = copy int32, 3\n"
        "var out: int32 = copy int32, 4\nvar inout: int32 = copy int32, 5\n"
        "var in: int32 = copy int32, 6\nvar clobber: int32 = copy int32, 7\n"
        "_ = writeln int32, asm\n_ = writeln int32, reg\n"
        "_ = writeln int32, imm\n_ = writeln int32, out\n"
        "_ = writeln int32, inout\n_ = writeln int32, in\n"
        "_ = writeln int32, clobber\n",
        encoding="utf-8")
    cases.append(("context-keywords", None, "aarch64-linux-user", None))
    continuation = work / "asm-header-continuation.tc"
    continuation.write_text(
        "#program\nunsafe then\n"
        "    var y: int32 = \\\n        asm.aarch64 then\n"
        "        mov %0, #1\n    end\n"
        "    _ = writeln int32, y\nend\n", encoding="utf-8")
    cases.append(("asm-header-continuation", continuation.read_text(encoding="utf-8"),
                  "aarch64-linux-user", None))
    diag = ("#program\nvar flag: bool = read bool\n"
            "_ = br_if flag, Ldecl\nvar y: int32 = copy int32, 5\n"
            "label Ldecl:\nunsafe then\n"
            "    _ = asm.aarch64 inout(y: reg) then\n        nop\n    end\n"
            "    _ = writeln int32, y\nend\n")
    cases.append(("uninitialized-inout", diag, "aarch64-linux-user", "TC_CE_UNINITIALIZED"))
    for label, text, profile, expected in cases:
        source = context if text is None else work / f"{label}.tc"
        if text is not None:
            source.write_text(text, encoding="utf-8")
        result = run([str(tc_aot.resolve()), f"--profile={profile}", "--sem-only", str(source)])
        stderr = result.stderr.decode("utf-8", "replace")
        if expected is None:
            require(result.returncode == 0, f"{label}: unexpected failure: {stderr.strip()}")
        else:
            require(result.returncode == 1 and expected in stderr,
                    f"{label}: expected {expected}: {stderr.strip()}")
    vm_continuation = run([str(tc_vm.resolve()), "--sem-only", str(continuation)])
    vm_stderr = vm_continuation.stderr.decode("utf-8", "replace")
    require(vm_continuation.returncode == 1 and "TC_CE_ASM_VM" in vm_stderr,
            f"asm-header-continuation/vm: expected TC_CE_ASM_VM: {vm_stderr.strip()}")
    position_cases = [
        ("dot-float-prefix-position", asm_program(".5"), 5, 9, "."),
        ("dot-isolated-prefix-position", asm_program("."), 5, 9, "."),
        ("managed-dot-float-position", asm_program("@@L: .5"), 5, 14, "."),
        ("numeric-dot-float-position", asm_program("1: .5"), 5, 12, "."),
        ("end-semicolon-position", asm_program("nop").replace("    end\n", "    end;\n"), 6, 8, ";"),
        ("end-nul-position", asm_program("nop").replace("    end\n", "    end\x00\n"), 6, 8, "\x00"),
        ("end-block-comment-position", asm_program("nop").replace("    end\n", "    end/*x*/\n"), 6, 8, "/"),
        ("end-extra-token-position", asm_program("nop").replace("    end\n", "    end extra\n"), 6, 9, "extra"),
        ("end-extra-semicolon-position", asm_program("nop").replace("    end\n", "    end extra;\n"), 6, 9, "extra"),
    ]
    for label, text, line, column, token in position_cases:
        source = work / f"{label}.tc"
        source.write_text(text, encoding="utf-8")
        result = run([str(tc_aot.resolve()), "--profile=aarch64-linux-user",
                      "--sem-only", str(source)])
        stderr = result.stderr.decode("utf-8", "replace")
        require(result.returncode == 1 and "TC_CE_SYNTAX" in stderr,
                f"{label}: expected TC_CE_SYNTAX: {stderr.strip()}")
        match = re.search(r":(\d+):(\d+): error\[SYN\]:", stderr)
        require(match is not None and (int(match.group(1)), int(match.group(2))) ==
                (line, column),
                f"{label}: diagnostic position mismatch: {stderr.strip()}")
        lines = source.read_text(encoding="utf-8").splitlines()
        require(lines[line - 1][column - 1:column - 1 + len(token)] == token,
                f"{label}: diagnostic token mismatch")
    line_start = work / "raw-line-start-position.tc"
    line_start.write_text(asm_program("nop\n        %x"), encoding="utf-8")
    result = run([str(tc_aot.resolve()), "--profile=aarch64-linux-user",
                  "--sem-only", str(line_start)])
    stderr = result.stderr.decode("utf-8", "replace")
    match = re.search(r":(\d+):(\d+): error\[SEM\]:", stderr)
    require(result.returncode == 1 and "TC_CE_ASM_OPERAND" in stderr and
            match is not None and (int(match.group(1)), int(match.group(2))) == (6, 9),
            f"raw-line-start diagnostic position changed: {stderr.strip()}")
    duplicate = work / "duplicate-managed-position.tc"
    duplicate.write_text(
        asm_program("@@L:\n        nop\n        @@L:\n        nop"), encoding="utf-8")
    result = run([str(tc_aot.resolve()), "--profile=aarch64-linux-user",
                  "--sem-only", str(duplicate)])
    stderr = result.stderr.decode("utf-8", "replace")
    match = re.search(r":(\d+):(\d+): error\[SEM\]:", stderr)
    require(result.returncode == 1 and "TC_CE_ASM_LABEL" in stderr and
            match is not None and (int(match.group(1)), int(match.group(2))) == (7, 9),
            f"duplicate managed-label diagnostic order changed: {stderr.strip()}")
    module = work / "asm.tc"
    module.write_text("#lib\npublic struct foo then\n    var x: int32\nend\n",
                      encoding="utf-8")
    typed = work / "asm-type.tc"
    typed.write_text(
        "#program\nimport asm\nvar y: asm.foo = make asm.foo, 1\n"
        "_ = writeln int32, y.x\n", encoding="utf-8")
    result = run([str(tc_aot.resolve()), "--profile=aarch64-linux-user", "--sem-only",
                  f"--include={work}", str(typed)])
    require(result.returncode == 0,
            f"asm-prefixed type compatibility failed: {result.stderr.decode('utf-8', 'replace').strip()}")
    return len(cases) + len(position_cases) + 3


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tc-aot", type=Path, required=True)
    parser.add_argument("--tc-vm", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    positions = json.loads((FIXTURES / "diagnostic_positions.json").read_text(encoding="utf-8"))
    checked = 0
    diagnostics = 0
    adversarial = 0
    try:
        args.work_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="inline-asm-frontend-",
                                         dir=args.work_dir) as raw:
            work = Path(raw)
            for case in manifest["cases"]:
                case_dir = FIXTURES / case["directory"]
                sidecar = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
                for sub in sidecar["subcases"]:
                    if sub["fixture_kind"] != "asm-source":
                        continue
                    source = fixtures.materialize_source(case_dir, sub, work)
                    tool = args.tc_vm if sub["execution_mode"] == "vm" else args.tc_aot
                    profile = sub["profiles"][0]
                    root = wrapper_for(source, work) if source.read_text(encoding="utf-8").lstrip().startswith("#lib") else source
                    result = run([str(tool.resolve()), f"--profile={profile}",
                                  "--sem-only", f"--include={case_dir}", str(root)])
                    stderr = result.stderr.decode("utf-8", "replace")
                    expected = sub["diagnostic"]
                    if expected is None:
                        require(result.returncode == 0,
                                f"{sub['id']}: unexpected frontend failure: {stderr.strip()}")
                    else:
                        diagnostics += 1
                        require(result.returncode == 1 and expected in stderr,
                                f"{sub['id']}: expected {expected}: {stderr.strip()}")
                        sample = positions.get(expected)
                        if sample is not None and sample["source"] == f"{case['directory']}{sub['source']}":
                            check_position(sample, source, stderr)
                    checked += 1
            adversarial = adversarial_cases(work, args.tc_aot, args.tc_vm)
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        print(f"inline-asm frontend: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"result": "PASS", "cases": checked,
                      "diagnostics": diagnostics,
                      "adversarial_cases": adversarial}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
