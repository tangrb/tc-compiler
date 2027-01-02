#!/usr/bin/env python3
"""Track source-file growth and enforce the agent-context size budget."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SOFT_LINES = 1500
SOFT_BYTES = 80 * 1024
HARD_LINES = 2500
HARD_BYTES = 120 * 1024

# Existing files may not grow beyond these recorded budgets. Remove an entry
# when the file is split; new files never receive an implicit allowance.
ALLOWLIST = {
}


def classify(relative: str, lines: int, size: int,
             allowlist: dict[str, tuple[int, int]]) -> tuple[str, str]:
    limit = allowlist.get(relative)
    if limit is not None:
        max_lines, max_bytes = limit
        if lines > max_lines or size > max_bytes:
            return "violation", (
                f"allowlisted file grew beyond {max_lines} lines/{max_bytes} bytes"
            )
        return "allowlisted", ""
    if lines > HARD_LINES or size > HARD_BYTES:
        return "violation", (
            f"exceeds hard limit {HARD_LINES} lines/{HARD_BYTES} bytes"
        )
    if lines > SOFT_LINES or size > SOFT_BYTES:
        return "soft", (
            f"exceeds soft limit {SOFT_LINES} lines/{SOFT_BYTES} bytes"
        )
    return "ok", ""


def measure(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    lines = data.count(b"\n")
    if data and not data.endswith(b"\n"):
        lines += 1
    return lines, len(data)


def source_files(repo: Path) -> list[str]:
    return sorted(
        path.relative_to(repo).as_posix()
        for path in (repo / "src").rglob("*")
        if path.is_file() and path.suffix in {".c", ".h"}
    )


def check(repo: Path) -> tuple[list[str], list[str], int, int]:
    violations: list[str] = []
    soft: list[str] = []
    allowlisted = 0
    files = source_files(repo)
    for relative in files:
        path = repo / relative
        if not path.is_file():
            violations.append(f"{relative}: source is missing")
            continue
        lines, size = measure(path)
        status, reason = classify(relative, lines, size, ALLOWLIST)
        if status == "violation":
            violations.append(f"{relative}: {lines} lines/{size} bytes: {reason}")
        elif status == "soft":
            soft.append(f"{relative}: {lines} lines/{size} bytes: {reason}")
        elif status == "allowlisted":
            allowlisted += 1
    return violations, soft, allowlisted, len(files)


def selftest(repo: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="source-size-", dir=repo / ".tmp") as tmp:
        root = Path(tmp)
        samples = {
            "soft.c": (SOFT_LINES + 1, SOFT_BYTES + 1),
            "hard.c": (HARD_LINES + 1, HARD_BYTES + 1),
            "allowed.c": (10, 10),
            "grown.c": (11, 10),
        }
        allowlist = {"allowed.c": (10, 10), "grown.c": (10, 10)}
        expected = {
            "soft.c": "soft",
            "hard.c": "violation",
            "allowed.c": "allowlisted",
            "grown.c": "violation",
        }
        for name, (lines, size) in samples.items():
            status, _ = classify(name, lines, size, allowlist)
            if status != expected[name]:
                raise AssertionError(f"{name}: expected {expected[name]}, got {status}")
        (root / "src").mkdir()
        (root / "src/new.c").write_text("int x;\n")
        if source_files(root) != ["src/new.c"]:
            raise AssertionError("working-tree source discovery missed a new file")
        if not (repo / ".tmp").is_dir():
            raise AssertionError("missing .tmp directory for selftest")


def main(argv: list[str]) -> int:
    if any(arg not in ("--selftest",) for arg in argv[1:]):
        print(f"usage: {Path(argv[0]).name} [--selftest]", file=sys.stderr)
        return 2
    try:
        if "--selftest" in argv[1:]:
            selftest(REPO)
        violations, soft, allowlisted, count = check(REPO)
    except (OSError, RuntimeError, AssertionError) as error:
        print(f"source size: FAIL: {error}", file=sys.stderr)
        return 1

    for item in violations:
        print(f"FAIL {item}")
    for item in soft[:20]:
        print(f"WARN {item}")
    if len(soft) > 20:
        print(f"WARN {len(soft) - 20} additional soft-limit files omitted")
    if violations:
        print(f"source size: {len(violations)} violation(s)", file=sys.stderr)
        return 1
    print(
        f"source size: OK ({count} files, {allowlisted} allowlisted, "
        f"{len(soft)} soft warnings)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
