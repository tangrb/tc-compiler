#!/usr/bin/env python3
"""Documentation cleanup gate.

Wrap-up must leave no process/historical narrative in the user-facing docs:
round-by-round audits, errata logs, commit/environment pins, iterative changelog
entries and similar material belong to git history, not to the branch.  This
check is deliberately small and deterministic; normative documents (the
standard, design and test plan) are not scanned for process/historical wording.
AGENTS.md defines the policy and therefore names the forbidden categories, so it
is not scanned itself. Project-level StepCode resources are checked for valid
skill metadata, policy configuration, constraint wiring, split layout and links.
AGENTS.md has a fixed always-loaded size budget. All Markdown links, JSON
documents/schema references and release-catalog bindings are checked for
repository-wide consistency.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

REPO = Path(__file__).resolve().parents[2]
AGENTS_MAX_BYTES = 12288
STATS_ONLY_TESTS = {
    "frontend.memory_baseline", "frontend.memory_preflight",
    "frontend.memory_stats_isolation", "frontend.memory_di",
    "frontend.memory_di_w32", "frontend.memory_lifecycle",
    "frontend.memory_stress", "frontend.memory_time",
    "frontend.memory_reproducible", "frontend.performance_unit",
    "frontend.performance_scale", "frontend.performance_time",
    "frontend.performance_reproducible", "frontend.performance_source_files",
    "frontend.performance_final", "adversarial.frontend_performance",
    "toolchain.frontend_memory_gate_reports",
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
FAST_CTESTS = 108


def is_stats_only(name: str) -> bool:
    return name in STATS_ONLY_TESTS or name.startswith("frontend.memory_baseline.")


def expanded_ctest_names(cmake: str) -> list[str]:
    names = re.findall(r"\badd_test\s*\(\s*NAME\s+([^\s)]+)", cmake)
    expanded = []
    for name in names:
        if name == "adversarial.mutation.${tc_mutation_index}":
            match = re.search(r"set\(TC_MUTATION_SHARDS\s+(\d+)\)", cmake)
            if match is None:
                raise ValueError("mutation shard count is missing")
            expanded.extend(f"adversarial.mutation.{index}"
                            for index in range(int(match.group(1))))
        elif name == "backend.perf.${tc_perf_profile}":
            match = re.search(r"set\(TC_BACKEND_PERF_PROFILES\s+(.*?)\)", cmake, re.S)
            if match is None:
                raise ValueError("backend perf profile list is missing")
            expanded.extend(f"backend.perf.{profile}"
                            for profile in match.group(1).split())
        elif name == "frontend.memory_baseline.${tc_memory_report_name}":
            match = re.search(r"set\(TC_FRONTEND_MEMORY_REPORTS\s+(.*?)\)", cmake, re.S)
            if match is None:
                raise ValueError("frontend memory report list is missing")
            reports = re.findall(r'"([^"]+)"', match.group(1))
            expanded.extend(f"frontend.memory_baseline.{report.replace(':', '.')}"
                            for report in reports)
        else:
            expanded.append(name)
    if not expanded or len(expanded) != len(set(expanded)):
        raise ValueError("CTest registration names are missing or duplicated")
    return expanded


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
    names = expanded_ctest_names(cmake)
    return sum(not is_stats_only(name) for name in names)


def configured_ctest_counts(build_dir: Path) -> tuple[int, int]:
    result = subprocess.run(
        ["ctest", "--test-dir", str(build_dir), "--show-only=json-v1"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if result.returncode != 0:
        raise ValueError(result.stderr.decode("utf-8", "replace").strip())
    tests = json.loads(result.stdout.decode("utf-8")).get("tests", [])
    tests = [test for test in tests if not is_stats_only(test.get("name"))]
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
        (r"默认构建注册\s*(\d+)\s*项", "CTest"),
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

    check_stepcode_policy(failures, repo)
    check_stepcode_layout(failures, repo)


def check_stepcode_policy(failures: list[str], repo: Path) -> None:
    root = repo / ".stepcode"
    config_path = root / "config.toml"
    if not config_path.is_file():
        failures.append("missing StepCode policy configuration: .stepcode/config.toml")
    else:
        try:
            config_text = config_path.read_text(encoding="utf-8")
        except OSError as error:
            failures.append(f".stepcode/config.toml: cannot parse configuration: {error}")
        else:
            expected_top = {
                "repeatToolCallGuard": "true",
                "repeatSingleTurnGuard": "true",
                "showCacheMissNotices": "true",
            }
            for key, expected in expected_top.items():
                pattern = rf"(?m)^{re.escape(key)}\s*=\s*{re.escape(expected)}\s*(?:#.*)?$"
                if not re.search(pattern, config_text):
                    failures.append(
                        f".stepcode/config.toml: {key} must be {expected!r}"
                    )
            compaction_match = re.search(
                r"(?ms)^\[compaction\][ \t]*\n(.*?)(?=^\[|\Z)", config_text
            )
            if compaction_match is None:
                failures.append(".stepcode/config.toml: missing [compaction] table")
            else:
                compaction_text = compaction_match.group(1)
                expected_compaction = {
                    "enabled": "true",
                    "triggerPolicy": '"v2"',
                    "tokenLimit": "1024000",
                    "triggerRatio": "0.90",
                    "reserveTokens": "32768",
                    "contextProjection": '"off"',
                    "thinkingLevel": '"low"',
                    "summaryTargetTokens": "16000",
                }
                for key, expected in expected_compaction.items():
                    pattern = rf"(?m)^{re.escape(key)}\s*=\s*{re.escape(expected)}\s*(?:#.*)?$"
                    if not re.search(pattern, compaction_text):
                        failures.append(
                            f".stepcode/config.toml: compaction.{key} must be {expected!r}"
                        )

    constraint_path = root / "constraints/token-efficiency.md"
    if not constraint_path.is_file():
        failures.append("missing StepCode constraint: .stepcode/constraints/token-efficiency.md")
    else:
        constraint = constraint_path.read_text(encoding="utf-8")
        for marker in ("禁止轮询后台任务", "合并细碎工具调用", "限制工具输出", "主动检查点"):
            if marker not in constraint:
                failures.append(
                    f".stepcode/constraints/token-efficiency.md: missing rule {marker!r}"
                )

    checkpoint_path = root / "prompts/checkpoint.md"
    if not checkpoint_path.is_file():
        failures.append("missing StepCode checkpoint prompt: .stepcode/prompts/checkpoint.md")
    else:
        checkpoint = checkpoint_path.read_text(encoding="utf-8")
        for marker in ("目标：", "验证结果：", "下一条命令：", "/compact"):
            if marker not in checkpoint:
                failures.append(
                    f".stepcode/prompts/checkpoint.md: missing marker {marker!r}"
                )

    for path in (root / "README.md", constraint_path):
        relative = path.relative_to(repo)
        if path.is_file() and "checkpoint.md" not in path.read_text(encoding="utf-8"):
            failures.append(f"{relative}: missing checkpoint prompt reference")

    references = (
        repo / "AGENTS.md",
        root / "README.md",
        root / "skills/add-compiler-feature/SKILL.md",
        root / "skills/review-tc-code/SKILL.md",
        root / "skills/run-tests/SKILL.md",
        root / "prompts/closeout.md",
    )
    for path in references:
        relative = path.relative_to(repo)
        if not path.is_file():
            failures.append(f"missing StepCode policy reference: {relative}")
        elif "token-efficiency.md" not in path.read_text(encoding="utf-8"):
            failures.append(f"{relative}: missing token-efficiency constraint reference")


def check_stepcode_layout(failures: list[str], repo: Path) -> None:
    agents_path = repo / "AGENTS.md"
    agents_text = ""
    if not agents_path.is_file():
        failures.append("missing AGENTS.md")
    else:
        agents_size = agents_path.stat().st_size
        if agents_size > AGENTS_MAX_BYTES:
            failures.append(
                f"AGENTS.md: always-loaded size {agents_size} exceeds {AGENTS_MAX_BYTES} bytes"
            )
        agents_text = agents_path.read_text(encoding="utf-8")
        for marker in (
                "始终加载上下文预算",
                "实现证据优先硬约束",
                ".stepcode/reference/project-state.md",
                ".stepcode/reference/navigation.md",
                ".stepcode/constraints/closeout.md"):
            if marker not in agents_text:
                failures.append(f"AGENTS.md: missing split-layout marker {marker!r}")
        if "tests/conformance/static/*_cases.py --check" in agents_text:
            failures.append("AGENTS.md: detailed closeout commands must stay in the split checklist")

    split_files = {
        ".stepcode/reference/project-state.md": (
            "当前开发分支", "G17c", "默认构建注册 CTest", "实现边界",
        ),
        ".stepcode/reference/navigation.md": (
            "语言语义", "AArch64", "RISC-V", "release.s10_audit",
        ),
        ".stepcode/constraints/closeout.md": (
            "全量验证", "tests/conformance/static/*_cases.py --check",
            "tests/tools/docs_cleanup_check.py", "提交与洁净",
        ),
    }
    for relative, markers in split_files.items():
        path = repo / relative
        if not path.is_file():
            failures.append(f"missing split StepCode resource: {relative}")
            continue
        text = path.read_text(encoding="utf-8")
        for marker in markers:
            if marker not in text:
                failures.append(f"{relative}: missing marker {marker!r}")

    references = {
        agents_path: (
            ".stepcode/reference/project-state.md",
            ".stepcode/reference/navigation.md",
            ".stepcode/constraints/closeout.md",
        ),
        repo / ".stepcode/README.md": (
            "reference/project-state.md",
            "reference/navigation.md",
            "constraints/closeout.md",
        ),
        repo / ".stepcode/prompts/closeout.md": ("constraints/closeout.md",),
    }
    for path, needles in references.items():
        relative = path.relative_to(repo)
        if not path.is_file():
            failures.append(f"missing StepCode layout reference: {relative}")
            continue
        text = path.read_text(encoding="utf-8")
        for needle in needles:
            if needle not in text:
                failures.append(f"{relative}: missing split resource reference {needle!r}")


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


def reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def load_json_document(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"),
                          object_pairs_hook=reject_duplicate_keys)
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read JSON {path}: {exc}") from exc


def iter_markdown_files(repo: Path):
    ignored = {".git", ".tmp", "build", "node_modules", ".venv", "venv"}
    for root, directories, files in os.walk(repo):
        directories[:] = sorted(name for name in directories if name not in ignored)
        for name in sorted(files):
            if name.endswith(".md"):
                yield Path(root) / name


def check_all_document_links(failures: list[str], repo: Path = REPO) -> None:
    for path in iter_markdown_files(repo):
        relative = path.relative_to(repo).as_posix()
        text = path.read_text(encoding="utf-8")
        targets: list[tuple[str, int]] = []
        for match in re.finditer(r"\[[^\]]*\]\(([^)]+)\)", text):
            targets.append((match.group(1).strip(),
                            text.count("\n", 0, match.start()) + 1))
        for match in re.finditer(r"(?m)^\s*\[[^\]]+\]:\s*(\S+)", text):
            targets.append((match.group(1).strip(),
                            text.count("\n", 0, match.start()) + 1))
        for raw, line in targets:
            target = raw
            if target.startswith("<") and ">" in target:
                target = target[1:target.index(">")]
            else:
                target = target.split()[0] if target.split() else ""
            target = unquote(target)
            if not target or target.startswith("#"):
                continue
            if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", target):
                continue
            target = target.split("#", 1)[0]
            if target.startswith("/"):
                failures.append(f"{relative}:{line}: absolute documentation link: {raw}")
                continue
            resolved = (path.parent / target).resolve()
            try:
                resolved.relative_to(repo.resolve())
            except ValueError:
                failures.append(f"{relative}:{line}: link escapes repository: {raw}")
                continue
            if not resolved.exists():
                failures.append(f"{relative}:{line}: broken link: {raw}")


def iter_json_refs(value: object):
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "$ref" and isinstance(item, str):
                yield item
            else:
                yield from iter_json_refs(item)
    elif isinstance(value, list):
        for item in value:
            yield from iter_json_refs(item)


def resolve_json_pointer(document: object, pointer: str) -> object:
    if pointer == "#":
        return document
    if not pointer.startswith("#/"):
        raise ValueError(f"unsupported non-local JSON reference {pointer!r}")
    current = document
    for raw in pointer[2:].split("/"):
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict) and token in current:
            current = current[token]
        elif isinstance(current, list) and token.isdigit() and int(token) < len(current):
            current = current[int(token)]
        else:
            raise ValueError(f"unresolved JSON reference {pointer!r}")
    return current


def check_json_documents(failures: list[str], repo: Path = REPO) -> None:
    for path in sorted((repo / "docs").rglob("*.json")):
        relative = path.relative_to(repo).as_posix()
        try:
            payload = load_json_document(path)
        except ValueError as exc:
            failures.append(f"{relative}: {exc}")
            continue
        if not path.name.endswith(".schema.json"):
            continue
        if not isinstance(payload, dict):
            failures.append(f"{relative}: schema root must be an object")
            continue
        if payload.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
            failures.append(f"{relative}: missing or unsupported $schema")
        if not isinstance(payload.get("$id"), str) or not payload.get("$id"):
            failures.append(f"{relative}: missing $id")
        for reference in iter_json_refs(payload):
            try:
                resolve_json_pointer(payload, reference)
            except ValueError as exc:
                failures.append(f"{relative}: {exc}")


def check_release_catalog_consistency(failures: list[str], repo: Path = REPO) -> None:
    catalog_path = repo / "docs" / "releases" / "trains.json"
    try:
        catalog = load_json_document(catalog_path)
    except ValueError as exc:
        failures.append(str(exc))
        return
    if not isinstance(catalog, dict) or not isinstance(catalog.get("trains"), list):
        failures.append("docs/releases/trains.json: trains must be an array")
        return
    for train in catalog["trains"]:
        if not isinstance(train, dict):
            failures.append("docs/releases/trains.json: train must be an object")
            continue
        release = train.get("release", {})
        if release.get("tag") != f"v{release.get('version')}":
            failures.append(f"docs/releases/trains.json: {train.get('id')} release tag/version mismatch")
        for phase in train.get("phases", []):
            relative = phase.get("phase_spec")
            if relative is None:
                continue
            path = repo / relative
            if not path.is_file():
                failures.append(f"docs/releases/trains.json: missing PhaseSpec {relative}")
                continue
            try:
                spec = load_json_document(path)
            except ValueError as exc:
                failures.append(f"{relative}: {exc}")
                continue
            if not isinstance(spec, dict) or spec.get("version") != phase.get("version"):
                failures.append(f"{relative}: PhaseSpec version does not match release catalog")
                continue
            if train.get("status") != "released":
                catalog_gates = {gate.get("id"): gate
                                 for gate in phase.get("gates", [])}
                spec_gates = {gate.get("id"): gate
                              for gate in spec.get("gates", [])}
                if set(catalog_gates) != set(spec_gates):
                    failures.append(f"{relative}: gate identity does not match release catalog")
                    continue
                for gate_id, catalog_gate in catalog_gates.items():
                    expected_tag = catalog_gate.get("tag")
                    actual_tag = spec_gates[gate_id].get("tag")
                    if catalog_gate.get("status") == "passed":
                        matches = actual_tag == expected_tag
                    elif isinstance(expected_tag, str) and isinstance(actual_tag, str):
                        matches = actual_tag == expected_tag or re.fullmatch(
                            re.escape(expected_tag) + r"-r[1-9][0-9]*", actual_tag) is not None
                    else:
                        matches = False
                    if not matches:
                        failures.append(
                            f"{relative}: gate identity does not match release catalog")
                        break


def check_current_document_state(failures: list[str], repo: Path = REPO) -> None:
    required = {
        "AGENTS.md": ["当前开发分支为 `tc-0.0.54`", "0.0.54/G17 M0 已冻结"],
        "CONTRIBUTING.md": ["当前开发分支为 **`tc-0.0.54`**", "G17 M0 v2 已冻结"],
        "CONTRIBUTING.en.md": ["development branch is **`tc-0.0.54`**", "G17 M0 v2 contract is frozen"],
        "README.md": ["G17 M0 v2 已冻结"],
        "README.en.md": ["G17 M0 v2 contract is frozen"],
        "src/CONTRACTS.md": ["0.0.54 language/G17 M0 v2"],
        "docs/plans/TC开发计划-0.0.54.md": ["gate-v0.0.54-g17c"],
    }
    for relative, needles in required.items():
        path = repo / relative
        if not path.is_file():
            failures.append(f"missing current-state document: {relative}")
            continue
        text = path.read_text(encoding="utf-8")
        for needle in needles:
            if needle not in text:
                failures.append(f"{relative}: missing current-state text {needle!r}")
    forbidden = {
        "CONTRIBUTING.md": ["当前开发分支为 **`tc-0.0.53`**"],
        "CONTRIBUTING.en.md": ["development branch is **`tc-0.0.53`**"],
        "docs/gates/README.md": ["push/tag/"],
        "docs/gates/README.en.md": ["Pushes/tags/"],
        "docs/plans/TC开发计划-0.0.54.md": ["`gate-v0.0.54`"],
        "AGENTS.md": ["0.0.54/G17 M0 v2 规划草案已同步"],
        "README.md": ["G17 M0 v2 规划草案已同步"],
        "README.en.md": ["G17 M0 v2 planning draft is synchronized"],
    }
    for relative, needles in forbidden.items():
        path = repo / relative
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for needle in needles:
            if needle in text:
                failures.append(f"{relative}: stale current-state text {needle!r}")


def selftest() -> int:
    (REPO / ".tmp").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=REPO / ".tmp") as temporary:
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
        failures.clear()
        (repo / "README.md").write_text(
            "[ok](docs/standards/standard.md)\n[bad](missing.md)\n",
            encoding="utf-8")
        check_all_document_links(failures, repo)
        if not any("broken link: missing.md" in item for item in failures):
            print("FAIL: documentation link selftest missed broken link", file=sys.stderr)
            return 1
        failures.clear()
        (repo / "docs" / "bad.json").write_text('{"a":1,"a":2}', encoding="utf-8")
        check_json_documents(failures, repo)
        if not any("duplicate JSON key" in item for item in failures):
            print("FAIL: JSON selftest missed duplicate key", file=sys.stderr)
            return 1
        failures.clear()
        (repo / "docs" / "sample.schema.json").write_text(
            '{"$schema":"https://json-schema.org/draft/2020-12/schema",'
            '"$id":"urn:test","$ref":"#/$defs/missing"}', encoding="utf-8")
        check_json_documents(failures, repo)
        if not any("unresolved JSON reference" in item for item in failures):
            print("FAIL: schema selftest missed unresolved reference", file=sys.stderr)
            return 1
        failures.clear()
        (repo / "docs" / "releases").mkdir()
        (repo / "docs" / "releases" / "trains.json").write_text(json.dumps({
            "trains": [{
                "id": "R1", "release": {"version": "1.2.3", "tag": "v1.2.3"},
                "phases": [{"version": "1.2.3", "phase_spec":
                            "docs/plans/TC-PhaseSpec-1.2.3.json",
                            "gates": [{"id": "G1", "tag": "gate-v1.2.3-g1"}]}],
            }],
        }), encoding="utf-8")
        (repo / "docs" / "plans" / "TC-PhaseSpec-1.2.3.json").write_text(json.dumps({
            "version": "1.2.3",
            "gates": [{"id": "G1", "tag": "gate-v1.2.3"}],
        }), encoding="utf-8")
        check_release_catalog_consistency(failures, repo)
        if not any("gate identity does not match release catalog" in item
                   for item in failures):
            print("FAIL: release catalog selftest missed PhaseSpec drift", file=sys.stderr)
            return 1
        failures.clear()
        revision = json.loads((repo / "docs" / "plans" /
                               "TC-PhaseSpec-1.2.3.json").read_text(encoding="utf-8"))
        revision["gates"][0]["tag"] = "gate-v1.2.3-g1-r1"
        (repo / "docs" / "plans" / "TC-PhaseSpec-1.2.3.json").write_text(
            json.dumps(revision), encoding="utf-8")
        check_release_catalog_consistency(failures, repo)
        if failures:
            print("FAIL: release catalog selftest rejected pending revision tag",
                  file=sys.stderr)
            return 1
        revision["gates"][0]["tag"] = "gate-v1.2.3-g1-r0"
        (repo / "docs" / "plans" / "TC-PhaseSpec-1.2.3.json").write_text(
            json.dumps(revision), encoding="utf-8")
        check_release_catalog_consistency(failures, repo)
        if not any("gate identity does not match release catalog" in item
                   for item in failures):
            print("FAIL: release catalog selftest accepted invalid revision tag",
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
    check_all_document_links(failures)
    check_json_documents(failures)
    check_release_catalog_consistency(failures)
    check_current_document_state(failures)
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
