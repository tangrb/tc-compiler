#!/usr/bin/env python3
"""Documentation cleanup gate.

Wrap-up must leave no process/historical narrative in the user-facing docs:
round-by-round audits, errata logs, commit/environment pins, iterative changelog
entries and similar material belong to git history, not to the branch.  This
check is deliberately small and deterministic; normative documents (the
standard, design and test plan) are not scanned.  AGENTS.md defines the policy
and therefore names the forbidden categories, so it is not scanned itself.
Project-level StepCode resources are checked for valid skill metadata and links.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
STATS_ONLY_TESTS = {
    "frontend.memory_baseline", "frontend.memory_preflight",
    "frontend.memory_stats_isolation", "frontend.memory_di",
    "frontend.memory_di_w32", "frontend.memory_lifecycle",
    "frontend.memory_stress", "frontend.memory_time",
    "frontend.memory_reproducible", "frontend.performance_unit",
    "frontend.performance_scale", "frontend.performance_time",
    "frontend.performance_reproducible", "adversarial.frontend_performance",
}

SCANNED = [
    "README.md",
    "README.en.md",
    "CHANGELOG.md",
    "CHANGELOG.en.md",
    "CONTRIBUTING.md",
    "CONTRIBUTING.en.md",
    "docs/README.md",
    "docs/README.en.md",
    "docs/gates/README.md",
    "docs/gates/README.en.md",
    "src/README.md",
    "src/CONTRACTS.md",
]

SCANNED += [
    str(path.relative_to(REPO))
    for path in sorted((REPO / "tests").rglob("README*.md"))
]

SCANNED += [
    str(path.relative_to(REPO))
    for path in sorted((REPO / "docs" / "gates").glob("TC-G*门禁报告-*.md"))
]

SCANNED += [
    str(path.relative_to(REPO))
    for path in sorted((REPO / ".stepcode").rglob("*.md"))
]

FORBIDDEN = [
    (r"首轮", "round-history wording"),
    (r"复核通过", "review-history wording"),
    (r"[Rr]eviewed commit", "commit pin"),
    (r"[Ee]vidence version", "evidence-version pin"),
    (r"\bB[1-9]-\d+", "audit finding id"),
    (r"A1[–-]A9", "audit finding list"),
    (r"本轮实测", "per-round measurement log"),
    (r"审计发现", "audit-finding log"),
    (r"修复后", "fix-history narrative"),
    (r"过程性文档", "process-document wording"),
]

# Normative documents and gate records must be verifiable from the repository.
# Release/CI/Issue URLs remain allowed in README/CHANGELOG and in the release
# process, where they are publication provenance rather than semantic evidence.
EVIDENCE_DOC_DIRS = [
    REPO / "docs" / "standards",
    REPO / "docs" / "designs",
    REPO / "docs" / "plans",
    REPO / "docs" / "gates",
]
EXTERNAL_EVIDENCE_PATTERNS = [
    (r"https://github\.com/tangrb/tc-compiler/(?:releases|actions|commit|issues)/",
     "external repository evidence link"),
    (r"\bRelease run\b", "external CI evidence wording"),
    (r"最终候选提交均为|tag、master 与最终候选提交", "external release commit pin"),
    (r"签名证据 CI|发布流水线校验", "external CI evidence wording"),
]

MAX_GATE_LINES = 120
CLOSING_CHECKS = 51
FAST_CTESTS = 90


def strip_cmake_comments(text: str) -> str:
    def blank(match: re.Match[str]) -> str:
        return "".join("\n" if char == "\n" else " "
                       for char in match.group(0))

    text = re.sub(r"#\[(?P<equals>=*)\[.*?\](?P=equals)\]", blank, text,
                  flags=re.S)
    lines = []
    for line in text.splitlines(keepends=True):
        chars = list(line)
        quoted = False
        escaped = False
        for index, char in enumerate(chars):
            if quoted:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    quoted = False
            elif char == '"':
                quoted = True
            elif char == "#":
                for comment in range(index, len(chars)):
                    if chars[comment] == "\n":
                        break
                    chars[comment] = " "
                break
        lines.append("".join(chars))
    return "".join(lines)


def registered_ctest_count() -> int:
    cmake = strip_cmake_comments(
        (REPO / "tests" / "CMakeLists.txt").read_text(encoding="utf-8"))
    names = re.findall(r"\badd_test\s*\(\s*NAME\s+([^\s)]+)", cmake)
    if not names or len(names) != len(set(names)):
        raise ValueError("CTest registration names are missing or duplicated")
    return len(names) - sum(name in names for name in STATS_ONLY_TESTS)


def configured_ctest_counts(build_dir: Path) -> tuple[int, int]:
    result = subprocess.run(
        ["ctest", "--test-dir", str(build_dir), "--show-only=json-v1"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if result.returncode != 0:
        raise ValueError(result.stderr.decode("utf-8", "replace").strip())
    tests = json.loads(result.stdout.decode("utf-8")).get("tests", [])
    tests = [test for test in tests if test.get("name") not in STATS_ONLY_TESTS]
    fast = 0
    for test in tests:
        properties = {item["name"]: item["value"]
                      for item in test.get("properties", [])}
        labels = properties.get("LABELS", [])
        if isinstance(labels, str):
            labels = labels.split(";")
        if "fast" in labels:
            fast += 1
    return len(tests), fast


def registered_ctest_counts(build_dir: Path) -> tuple[int, int]:
    cache_path = build_dir / "CMakeCache.txt"
    if (cache_path.is_file() and
            "TC_ENABLE_AOT_TESTS:BOOL=OFF" in
            cache_path.read_text(encoding="utf-8", errors="replace")):
        # The documented counts describe the full (AOT-enabled) suite; a
        # deliberately reduced developer build must not make them stale.
        return registered_ctest_count(), FAST_CTESTS
    if (build_dir / "CTestTestfile.cmake").is_file():
        return configured_ctest_counts(build_dir)
    return registered_ctest_count(), FAST_CTESTS


def check_current_counts(text: str, relative: str, ctest_count: int,
                         fast_ctests: int, failures: list[str]) -> None:
    patterns = (
        (r"CTest 注册总数(?:为)?\s*(\d+)", "CTest"),
        (r"当前注册\s*(\d+)\s*项(?:\s*CTest)?", "CTest"),
        (r"(\d+)\s+registered\s+(?:0\.0\.47\s+)?(?:CTests?|tests)\b",
         "CTest"),
        (r"(\d+)\s+CTests?\s+and\s+\d+\s+closing checks are registered",
         "CTest"),
        (r"\b(\d+)\s+fast\b", "fast CTests"),
        (r"收尾检查\s*(\d+)\s*项", "closing checks"),
        (r"(\d+)\s+closing checks", "closing checks"),
    )
    for pattern, kind in patterns:
        for match in re.finditer(pattern, text):
            actual = int(match.group(1))
            expected = {
                "CTest": ctest_count,
                "fast CTests": fast_ctests,
                "closing checks": CLOSING_CHECKS,
            }[kind]
            line = text.count("\n", 0, match.start()) + 1
            if actual != expected:
                failures.append(
                    f"{relative}:{line}: stale {kind} count {actual}; "
                    f"expected {expected}"
                )


def frontmatter_field(header: str, field: str):
    match = re.search(
        rf"^{re.escape(field)}:\s*(.*?)(?=^[A-Za-z][A-Za-z0-9_-]*:|\Z)",
        header,
        re.MULTILINE | re.DOTALL,
    )
    if not match:
        return None
    value = match.group(1).strip()
    value = re.sub(r"^[>|][+-]?\s*", "", value)
    return " ".join(line.strip() for line in value.splitlines()).strip()


def check_stepcode_resources(failures: list[str], repo: Path = REPO) -> None:
    repo = repo.resolve()
    root = repo / ".stepcode"
    if not root.is_dir():
        failures.append("missing StepCode resource directory: .stepcode")
        return

    markdown_files = sorted(root.rglob("*.md"))
    if not markdown_files:
        failures.append("no Markdown files found under .stepcode")
        return

    for path in markdown_files:
        relative = path.relative_to(repo)
        text = path.read_text(encoding="utf-8")

        if path.name == "SKILL.md":
            lines = text.splitlines()
            if not lines or lines[0].strip() != "---":
                failures.append(f"{relative}: missing skill frontmatter")
            else:
                end = next((index for index in range(1, len(lines))
                            if lines[index].strip() == "---"), None)
                if end is None:
                    failures.append(f"{relative}: unterminated skill frontmatter")
                else:
                    header = "\n".join(lines[1:end])
                    name = frontmatter_field(header, "name")
                    description = frontmatter_field(header, "description")
                    if not name:
                        failures.append(f"{relative}: missing skill name")
                    elif (len(name) > 64 or
                          not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name)):
                        failures.append(f"{relative}: invalid skill name {name!r}")
                    elif name != path.parent.name:
                        failures.append(
                            f"{relative}: skill name {name!r} does not match "
                            f"directory {path.parent.name!r}"
                        )
                    if not description:
                        failures.append(f"{relative}: missing skill description")
                    elif len(description) > 1024:
                        failures.append(
                            f"{relative}: skill description exceeds 1024 characters"
                        )

        for target in re.findall(r"\[[^\]]*\]\(([^)]+)\)", text):
            target = target.strip()
            if target.startswith("<") and ">" in target:
                target = target[1:target.index(">")]
            else:
                target = target.split(None, 1)[0]
            target = target.split("#", 1)[0]
            if (not target or target.startswith("//") or
                    re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", target)):
                continue
            resolved = (path.parent / target).resolve()
            try:
                resolved.relative_to(repo)
            except ValueError:
                failures.append(
                    f"{relative}: link escapes repository: {target}"
                )
                continue
            if not resolved.exists():
                failures.append(f"{relative}: broken link: {target}")


def check_external_evidence(failures: list[str], repo: Path = REPO,
                           directories: list[Path] | None = None) -> None:
    dirs = EVIDENCE_DOC_DIRS if directories is None else directories
    for directory in dirs:
        if not directory.is_dir():
            failures.append(f"missing evidence document directory: {directory.relative_to(repo)}")
            continue
        for path in sorted(directory.rglob("*.md")):
            relative = path.relative_to(repo).as_posix()
            text = path.read_text(encoding="utf-8")
            for pattern, label in EXTERNAL_EVIDENCE_PATTERNS:
                for match in re.finditer(pattern, text):
                    line = text.count("\n", 0, match.start()) + 1
                    failures.append(f"{relative}:{line}: {label}: {match.group(0)!r}")


def check_gate_document_counts(failures: list[str], repo: Path = REPO) -> None:
    gate_dir = repo / "docs" / "gates"
    if not gate_dir.is_dir():
        failures.append("missing gate document directory: docs/gates")
        return
    by_version: dict[str, list[Path]] = {}
    for gate in sorted(gate_dir.glob("TC-G*门禁报告-*.md")):
        match = re.search(r"-(\d+\.\d+\.\d+)\.md$", gate.name)
        if match:
            by_version.setdefault(match.group(1), []).append(gate)
    for version, gates in sorted(by_version.items()):
        if len(gates) > 1:
            names = ", ".join(gate.name for gate in gates)
            failures.append(
                f"docs/gates: version {version} has {len(gates)} gate documents; "
                f"keep exactly one: {names}")


def selftest() -> int:
    with tempfile.TemporaryDirectory() as temporary:
        repo = Path(temporary).resolve()
        directories = [repo / "docs" / name for name in ("standards", "designs", "plans", "gates")]
        for directory in directories:
            directory.mkdir(parents=True)
        (repo / "docs" / "process").mkdir()
        (directories[3] / "TC-G1门禁报告-1.2.3.md").write_text("G1\n", encoding="utf-8")
        (directories[3] / "TC-G2门禁报告-1.2.3.md").write_text("G2\n", encoding="utf-8")
        (directories[0] / "standard.md").write_text(
            "IEEE 754: https://www.ieee.org/\n", encoding="utf-8")
        (repo / "docs" / "process" / "release.md").write_text(
            "https://github.com/tangrb/tc-compiler/releases/tag/v0.0.49\n",
            encoding="utf-8")
        failures: list[str] = []
        check_external_evidence(failures, repo, directories)
        if failures:
            print("FAIL: documentation independence selftest false positive", file=sys.stderr)
            return 1
        (directories[0] / "standard.md").write_text(
            "https://github.com/tangrb/tc-compiler/releases/tag/v0.0.49\n",
            encoding="utf-8")
        check_external_evidence(failures, repo, directories)
        if not any("external repository evidence link" in item for item in failures):
            print("FAIL: documentation independence selftest missed external evidence",
                  file=sys.stderr)
            return 1
        failures.clear()
        check_gate_document_counts(failures, repo)
        if not any("has 2 gate documents" in item for item in failures):
            print("FAIL: gate-document count selftest missed duplicate version",
                  file=sys.stderr)
            return 1
    print("documentation independence selftest: OK")
    return 0


def main() -> int:
    if len(sys.argv) == 2 and sys.argv[1] == "--selftest":
        return selftest()
    if len(sys.argv) > 2:
        print(f"usage: {sys.argv[0]} [BUILD_DIR | --selftest]", file=sys.stderr)
        return 2
    build_dir = Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else \
        REPO / ".tmp" / "build"
    failures = []
    try:
        ctest_count, fast_ctests = registered_ctest_counts(build_dir)
    except (OSError, ValueError) as error:
        print(f"FAIL cannot derive CTest registration count: {error}")
        return 1
    for rel in SCANNED:
        path = REPO / rel
        if not path.is_file():
            failures.append(f"missing scanned document: {rel}")
            continue
        text = path.read_text(encoding="utf-8")
        for pattern, label in FORBIDDEN:
            for match in re.finditer(pattern, text):
                line = text.count("\n", 0, match.start()) + 1
                failures.append(f"{rel}:{line}: {label}: {match.group(0)!r}")
        check_current_counts(text, rel, ctest_count, fast_ctests, failures)
    check_stepcode_resources(failures)
    check_external_evidence(failures)
    check_gate_document_counts(failures)
    for gate in sorted((REPO / "docs" / "gates").glob("TC-G*门禁报告-*.md")):
        lines = len(gate.read_text(encoding="utf-8").splitlines())
        if lines > MAX_GATE_LINES:
            failures.append(
                f"{gate.relative_to(REPO)}: {lines} lines exceeds "
                f"{MAX_GATE_LINES}; keep gate records current and concise"
            )
    for changelog in ("CHANGELOG.md", "CHANGELOG.en.md"):
        path = REPO / changelog
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        if re.search(r"当前验证|Current verification", text):
            failures.append(
                f"{changelog}: historical release entry uses current-verification wording"
            )
        versions = re.findall(r"^## \[([^\]]+)\]", text,
                              re.MULTILINE)
        if len(versions) != len(set(versions)):
            failures.append(f"{changelog}: duplicate release headings {versions}")
    if failures:
        for failure in failures:
            print(f"FAIL {failure}")
        print(f"docs cleanup: {len(failures)} failure(s)")
        return 1
    print("docs cleanup: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
