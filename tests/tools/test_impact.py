#!/usr/bin/env python3
"""Select a conservative CTest subset for pull-request feedback."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = 1
FULL_PREFIXES = (
    "CMakeLists.txt", "cmake/", "tests/", ".github/", ".stepcode/",
    "AGENTS.md", "src/CONTRACTS.md", "src/base/", "src/contract/",
    "docs/standards/", "docs/designs/", "docs/plans/",
    "docs/process/", "docs/gates/schemas/",
)
DOCS_ONLY = re.compile(
    r"^(?:README(?:\.[^/]+)?|CHANGELOG(?:\.[^/]+)?|CONTRIBUTING(?:\.[^/]+)?|"
    r"SECURITY(?:\.[^/]+)?|docs/(?!standards/|designs/|plans/|process/|gates/schemas/).*)$")
CATEGORY_PATTERNS = {
    "frontend-lexer": (
        r"^(?:frontend|sem|ct|ir)\.unit$"
        r"|^conformance\.s(?:1|2s3|4|5|6|7|8|9|10|11|12)_"
        r"|^determinism\.s(?:1|2s3|4|5|6|7|8|9|10|11|12)$"
        r"|^adversarial\.(?:semantics_oracle|diagnostics)$"),
    "frontend-parser": (
        r"^(?:frontend|sem|ct|ir)\.unit$"
        r"|^conformance\.s(?:1|2s3|4|5|6|7|8|9|10|11|12)_"
        r"|^determinism\.s(?:1|2s3|4|5|6|7|8|9|10|11|12)$"
        r"|^adversarial\.(?:semantics_oracle|diagnostics)$"),
    "frontend-sem": (
        r"^(?:contract|frontend|sem|ct|ir|linemap)\.unit$"
        r"|^conformance\.s(?:1|2s3|4|5|6|7|8|9|10|11|12)_"
        r"|^determinism\.s(?:1|2s3|4|5|6|7|8|9|10|11|12)$"
        r"|^adversarial\.(?:semantics_oracle|diagnostics|pointer_state)$"),
    "frontend-irgen": (
        r"^(?:ir|aot|backend)\.(?:unit|opt_facts|frame_analysis|report)$"
        r"|^conformance\.s(?:7|8|9|10|11|12)_"
        r"|^determinism\.s(?:7|8|9|10|11|12)$"
        r"|^backend\.|^toolchain\.backend_efficiency_"
        r"|^adversarial\.(?:semantics_oracle|pointer_state|inline_asm)$"),
    "frontend-core": (
        r"^(?:contract|frontend|sem|ct|ir|linemap|vm|aot|oom|runtime)\."
        r"|^conformance\.s(?:1|2s3|3|4|5|6|7|8|9|10|11|12)_"
        r"|^determinism\.s(?:1|2s3|3|4|5|6|7|8|9|10|11|12)$"
        r"|^harness\.|^trace\.|^golden\.|^adapter\."
        r"|^adversarial\.(?:semantics_oracle|diagnostics|pointer_state|acceptance)$"),
    "runtime": (
        r"^(?:runtime|vm|aot|oom)\.(?:unit|allocator)$"
        r"|^conformance\.s(?:6|7|8|9|10|11|12)_"
        r"|^determinism\.s(?:6|7|8|9|10|11|12)$"
        r"|^adversarial\.(?:semantics_oracle|pointer_state|runtime_size)$"),
    "vm": (
        r"^(?:runtime|vm|gdb_journal|gdb_rsp)\.unit$"
        r"|^vm\.gdb\.|^conformance\.s(?:6|7|8)_"
        r"|^determinism\.s(?:6|7|8)$|^t2\.debug$"
        r"|^adversarial\.(?:semantics_oracle|pointer_state)$"),
    "ir": (
        r"^(?:ir|linemap|aot)\.unit$"
        r"|^conformance\.s(?:7|8|9|10|11|12)_"
        r"|^determinism\.s(?:7|8|9|10|11|12)$"
        r"|^backend\.|^toolchain\.(?:debug_elf|backend_efficiency_)"
        r"|^p4a\.debug$|^t2\."),
    "diagnostic": (
        r"^(?:frontend|sem)\.unit$"
        r"|^conformance\.s(?:1|2s3|4|5|6|7|8|9|10|11|12)_"
        r"|^determinism\.s(?:1|2s3|4|5|6|7|8|9|10|11|12)$"
        r"|^t4\.diag$|^toolchain\.diag_json$"
        r"|^adversarial\.(?:semantics_oracle|diagnostics)$"),
    "aarch64": (
        r"^conformance\.s(?:7|8)_|^conformance\.s9_baremetal$"
        r"|^conformance\.s11_|^conformance\.s12_"
        r"|^determinism\.s(?:7|8|11|12)$|^backend\."
        r"|^toolchain\.backend_efficiency_|^p4a\.debug$|^t2\.gdb$"),
    "arm32": (
        r"^conformance\.s(?:8|11|12)_|^conformance\.s9_arm32"
        r"|^conformance\.abi_reverse$"
        r"|^determinism\.s(?:8|9|11|12)$|^backend\."
        r"|^toolchain\.backend_efficiency_|^t2\.gdb\.arm32$"),
    "riscv32": (
        r"^conformance\.s(?:8|10|11|12)_|^determinism\.s(?:8|10|11|12)$"
        r"|^backend\.|^toolchain\.backend_efficiency_|^t2\.gdb\.riscv32$"),
    "driver-project": (
        r"^(?:project\.|cli\.contract$|t1\.observe$|t4\.diag$|toolchain\.|release\.)"
        r"|^adversarial\.(?:filesystem|release_workflow|runtime_size|harness_timeout)$"
        r"|^conformance\.s7_tools$|^conformance\.s8_artifact$"),
}


class ImpactError(RuntimeError):
    pass


def git_paths(arguments: list[str], repo_root: Path = ROOT) -> list[str]:
    try:
        proc = subprocess.run(
            ["git", *arguments], cwd=repo_root, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, check=False, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ImpactError(f"cannot run git {' '.join(arguments)}: {exc}") from exc
    if proc.returncode != 0:
        raise ImpactError(proc.stderr.decode("utf-8", "replace").strip())
    return [item for item in proc.stdout.decode("utf-8", "surrogateescape").split("\0")
            if item]


def merge_paths(*groups: list[str]) -> list[str]:
    observed: set[str] = set()
    merged = []
    for group in groups:
        for path in group:
            if path not in observed:
                observed.add(path)
                merged.append(path)
    return merged


def changed_files(base: str | None, head: str, include_worktree: bool = False,
                  repo_root: Path = ROOT) -> list[str]:
    groups = []
    if base is not None:
        groups.append(git_paths(["diff", "--name-only", "-z", f"{base}...{head}"],
                                repo_root))
    elif not include_worktree:
        raise ImpactError("--base is required unless --worktree is used")
    if include_worktree:
        groups.append(git_paths(["diff", "--name-only", "-z", "HEAD"], repo_root))
        groups.append(git_paths(["ls-files", "--others", "--exclude-standard", "-z"],
                                repo_root))
    return merge_paths(*groups)


def categories_for(path: str) -> set[str]:
    if path.startswith("src/frontend/"):
        name = Path(path).name
        if name in {"input.c", "input.h", "lex.c", "lex.h", "num.c", "num.h"}:
            return {"frontend-lexer"}
        if name == "diag.h":
            return {"diagnostic"}
        if name in {"parse.c", "parse.h"}:
            return {"frontend-parser"}
        if name.startswith("sem") or name in {"module.c", "module.h", "conditional.c",
                                               "conditional.h", "ct.c", "ct.h"}:
            return {"frontend-sem"}
        if name.startswith("irgen"):
            return {"frontend-irgen"}
        if name in {"arena.c", "vec.c", "vec.h", "string_pool.c", "string_pool.h",
                    "mem_stats.c", "mem_stats.h", "perf_stats.c", "perf_stats.h"}:
            return {"frontend-core"}
        return set()
    if path.startswith("src/ir/"):
        return {"ir"}
    if path.startswith("src/runtime/"):
        return {"runtime"}
    if path.startswith("src/vm/"):
        return {"vm"}
    if path.startswith("src/diagnostic/"):
        return {"diagnostic"}
    if path.startswith("src/backend/common/"):
        return {"frontend-core", "aarch64", "arm32", "riscv32"}
    if path.startswith("src/backend/aarch64/"):
        return {"aarch64"}
    if path.startswith("src/backend/arm32/"):
        return {"arm32"}
    if path.startswith("src/backend/riscv32/"):
        return {"riscv32"}
    if path.startswith("src/driver/"):
        return {"driver-project"}
    if path.startswith("src/project/"):
        return {"driver-project"}
    return set()


def classify(paths: list[str]) -> dict:
    reasons = []
    categories: set[str] = set()
    full = not paths
    if full:
        reasons.append("empty change set")
    docs_only = bool(paths)
    for path in paths:
        if path.startswith(FULL_PREFIXES):
            full = True
            reasons.append(f"shared/infrastructure path: {path}")
        if DOCS_ONLY.fullmatch(path):
            continue
        docs_only = False
        selected = categories_for(path)
        if not selected:
            full = True
            reasons.append(f"unmapped path: {path}")
        categories.update(selected)
    if docs_only:
        return {"schema": SCHEMA, "full": False, "categories": ["docs"],
                "include": r"^(?:docs\.cleanup|release\.s10_audit|toolchain\.presets)$",
                "reasons": ["documentation-only change"]}
    if full:
        return {"schema": SCHEMA, "full": True,
                "categories": sorted(categories), "include": ".*",
                "reasons": reasons or ["full verification required"]}
    patterns = [CATEGORY_PATTERNS[name] for name in sorted(categories)]
    patterns.extend([r"^toolchain\.presets$", r"^docs\.cleanup$",
                     r"^adversarial\.acceptance$", r"^adversarial\.release_workflow$",
                     r"^release\.s10_audit$"])
    return {"schema": SCHEMA, "full": False,
            "categories": sorted(categories),
            "include": "^(?:" + "|".join(patterns) + ")",
            "reasons": ["mapped source change"]}


def ctest_names(build_dir: Path) -> list[str]:
    try:
        proc = subprocess.run(
            ["ctest", "--test-dir", str(build_dir), "--show-only=json-v1"],
            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            check=False, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ImpactError(f"cannot inspect CTest metadata: {exc}") from exc
    if proc.returncode != 0:
        raise ImpactError(proc.stderr.decode("utf-8", "replace").strip())
    try:
        tests = json.loads(proc.stdout.decode("utf-8"))["tests"]
    except (KeyError, TypeError, ValueError, UnicodeError) as exc:
        raise ImpactError(f"invalid CTest metadata: {exc}") from exc
    names = [test.get("name") for test in tests if isinstance(test, dict)]
    if not names or not all(isinstance(name, str) and name for name in names):
        raise ImpactError("CTest metadata has no valid test names")
    return sorted(names)


def select(names: list[str], plan: dict) -> dict:
    result = dict(plan)
    if result["full"]:
        selected = names
    else:
        pattern = re.compile(result["include"])
        selected = [name for name in names if pattern.search(name)]
        if not selected:
            result["full"] = True
            result["include"] = ".*"
            result["reasons"] = [*result["reasons"],
                                 "no tests matched; failing closed to full"]
            selected = names
    result["selected_count"] = len(selected)
    result["selected"] = selected
    return result


def selftest() -> int:
    frontend = classify(["src/frontend/lex.c"])
    arm32 = classify(["src/backend/arm32/emit.c"])
    docs = classify(["README.md"])
    infrastructure = classify(["tests/acceptance.py"])
    unknown = classify(["src/unknown/new.c"])
    empty = classify([])
    if frontend["full"] or frontend["categories"] != ["frontend-lexer"]:
        raise AssertionError("frontend impact mapping is invalid")
    if arm32["full"] or arm32["categories"] != ["arm32"]:
        raise AssertionError("ARM32 impact mapping is invalid")
    if docs["full"] or docs["categories"] != ["docs"]:
        raise AssertionError("documentation-only impact mapping is invalid")
    if not infrastructure["full"] or not unknown["full"] or not empty["full"]:
        raise AssertionError("impact analysis must fail closed to full")
    names = [
        "frontend.unit", "sem.unit", "conformance.s9_arm32",
        "conformance.s10_riscv32", "docs.cleanup", "release.s10_audit",
        "toolchain.presets", "adversarial.acceptance",
        "adversarial.release_workflow",
    ]
    selected = select(names, frontend)
    if selected["full"] or selected["selected_count"] == 0 or \
            "frontend.unit" not in selected["selected"]:
        raise AssertionError("frontend selection did not include frontend.unit")
    if "conformance.s11_artifact" in selected["selected"] or \
            "backend.perf" in selected["selected"]:
        raise AssertionError("lexer impact selection leaked into backend suites")
    if "conformance.s9_arm32" not in select(names, arm32)["selected"]:
        raise AssertionError("ARM32 selection did not include conformance.s9_arm32")
    if merge_paths(["a", "b"], ["b", "c"]) != ["a", "b", "c"]:
        raise AssertionError("changed-path merge is not stable")
    print("test impact: positive and fail-closed checks passed")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--build-dir", type=Path, default=ROOT / ".tmp/build")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--print-include", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--worktree", action="store_true",
                        help="also include staged, unstaged and untracked worktree files")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            return selftest()
        if not args.base and not args.worktree:
            parser.error("--base is required unless --worktree is used")
        paths = changed_files(args.base, args.head, args.worktree)
        plan = classify(paths)
        plan["base"] = args.base
        plan["head"] = args.head
        plan["worktree"] = args.worktree
        plan["changed"] = paths
        plan = select(ctest_names(args.build_dir.resolve()), plan)
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n",
                                   encoding="utf-8")
        if args.print_include:
            print(plan["include"])
        else:
            print(json.dumps(plan, sort_keys=True))
        return 0
    except (ImpactError, OSError, ValueError, re.error) as exc:
        print(f"test impact: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
