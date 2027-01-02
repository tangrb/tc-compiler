#!/usr/bin/env python3
"""Shard, resume, and aggregate TC acceptance runs without weakening gates."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
import functools
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import signal
import stat
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET

import closeout
import toolchain

ROOT = Path(__file__).resolve().parents[1]
TMP = ROOT / ".tmp"
SCHEMA = 1
PASSED = "passed"
FAILED = "failed"
TIMEOUT = "timeout"
INCOMPLETE = "incomplete"
NOT_RUN = "not_run"
STATUSES = {PASSED, FAILED, TIMEOUT, INCOMPLETE, NOT_RUN}
PHASES = ("ctest", "gates", "closeout")
_ACTIVE_PROCESSES: set[subprocess.Popen] = set()
_ACTIVE_PROCESSES_LOCK = threading.Lock()


class AcceptanceError(RuntimeError):
    pass


class AcceptanceInterrupted(AcceptanceError):
    pass


class AcceptanceBudgetExceeded(AcceptanceInterrupted):
    pass


@dataclass
class Item:
    id: str
    kind: str
    weight: int = 1
    command: list[str] | None = None
    timeout_s: float | None = None
    estimated_duration_s: float | None = None
    metadata: dict = field(default_factory=dict)


@dataclass
class Shard:
    index: int
    items: list[Item]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_fd(descriptor: int) -> str:
    digest = hashlib.sha256()
    while True:
        chunk = os.read(descriptor, 1024 * 1024)
        if not chunk:
            break
        digest.update(chunk)
    return digest.hexdigest()


def _directory_flags() -> int:
    return os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | \
        getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)


def _open_directory(path: Path, *, create: bool = False) -> int:
    absolute = Path(os.path.abspath(path))
    descriptor = os.open(absolute.anchor, _directory_flags())
    try:
        for component in absolute.parts[1:]:
            try:
                child = os.open(component, _directory_flags(), dir_fd=descriptor)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(component, 0o700, dir_fd=descriptor)
                except FileExistsError:
                    pass
                child = os.open(component, _directory_flags(), dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def _open_regular_at(parent_fd: int, name: str, flags: int) -> int:
    descriptor = os.open(name, flags | getattr(os, "O_NOFOLLOW", 0) | \
                         getattr(os, "O_CLOEXEC", 0) | \
                         getattr(os, "O_NONBLOCK", 0), dir_fd=parent_fd)
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise AcceptanceError(f"expected a private regular file: {name}")
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def _open_regular_file(path: Path) -> int:
    parent_fd = _open_directory(path.parent)
    try:
        return _open_regular_at(parent_fd, path.name, os.O_RDONLY)
    finally:
        os.close(parent_fd)


def relative_path_parts(relative: str) -> tuple[str, ...]:
    if not isinstance(relative, str) or not relative or "\0" in relative or \
            "\\" in relative or Path(relative).is_absolute() or \
            re.match(r"^[A-Za-z]:", relative):
        raise AcceptanceError(f"invalid evidence path {relative!r}")
    parts = tuple(relative.split("/"))
    if any(part in ("", ".", "..") for part in parts):
        raise AcceptanceError(f"non-canonical evidence path {relative!r}")
    return parts


def open_evidence_file(report_dir: Path, relative: str) -> int:
    parts = relative_path_parts(relative)
    try:
        directory_fd = _open_directory(report_dir)
        try:
            for component in parts[:-1]:
                child = os.open(component, _directory_flags(), dir_fd=directory_fd)
                os.close(directory_fd)
                directory_fd = child
            return _open_regular_at(directory_fd, parts[-1], os.O_RDONLY)
        finally:
            os.close(directory_fd)
    except OSError as exc:
        raise AcceptanceError(f"cannot open evidence {relative}: {exc}") from exc


def _unlink_file(path: Path) -> None:
    try:
        parent_fd = _open_directory(path.parent)
    except FileNotFoundError:
        return
    try:
        try:
            os.unlink(path.name, dir_fd=parent_fd)
        except FileNotFoundError:
            pass
    finally:
        os.close(parent_fd)


def item_evidence_stem(stem: str, item_id: str) -> str:
    return f"{stem}-item-{sha256_bytes(item_id.encode('utf-8'))}"


def batch_evidence_stem(stem: str, items: list[Item]) -> str:
    item_ids = sorted(item.id for item in items)
    digest = sha256_bytes(canonical_json(item_ids))
    return f"{stem}-batch-{digest}"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_digest(path: Path) -> tuple[str, int]:
    try:
        descriptor = _open_regular_file(path)
    except OSError as exc:
        raise AcceptanceError(f"cannot open file {path}: {exc}") from exc
    try:
        info = os.fstat(descriptor)
        os.lseek(descriptor, 0, os.SEEK_SET)
        return sha256_fd(descriptor), info.st_size
    finally:
        os.close(descriptor)


def load_json_file(path: Path) -> object:
    try:
        descriptor = _open_regular_file(path)
        with os.fdopen(descriptor, "r", encoding="utf-8") as stream:
            return json.load(stream, object_pairs_hook=reject_duplicate_keys,
                             parse_constant=reject_json_constant)
    except (OSError, ValueError) as exc:
        raise AcceptanceError(f"cannot read JSON {path}: {exc}") from exc


def copy_evidence_file(report_dir: Path, relative: str, expected_hash: str,
                       target: Path) -> tuple[str, int]:
    if re.fullmatch(r"[0-9a-f]{64}", expected_hash) is None:
        raise AcceptanceError(f"invalid evidence hash for {relative!r}")
    source_fd = -1
    parent_fd = -1
    target_fd = -1
    digest = hashlib.sha256()
    size = 0
    created = False
    try:
        source_fd = open_evidence_file(report_dir, relative)
        parent_fd = _open_directory(target.parent, create=True)
        target_fd = os.open(target.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | \
                            getattr(os, "O_NOFOLLOW", 0) | \
                            getattr(os, "O_CLOEXEC", 0), 0o600, dir_fd=parent_fd)
        created = True
        with os.fdopen(source_fd, "rb") as source_stream:
            source_fd = -1
            with os.fdopen(target_fd, "wb") as target_stream:
                target_fd = -1
                while True:
                    chunk = source_stream.read(1024 * 1024)
                    if not chunk:
                        break
                    digest.update(chunk)
                    size += len(chunk)
                    target_stream.write(chunk)
                target_stream.flush()
                os.fsync(target_stream.fileno())
        observed_hash = digest.hexdigest()
        if observed_hash != expected_hash:
            raise AcceptanceError(f"evidence changed while copying: {relative}")
        return observed_hash, size
    except BaseException as exc:
        if created and parent_fd >= 0:
            try:
                os.unlink(target.name, dir_fd=parent_fd)
            except FileNotFoundError:
                pass
        if isinstance(exc, OSError):
            raise AcceptanceError(f"cannot copy evidence {relative}: {exc}") from exc
        raise
    finally:
        if source_fd >= 0:
            os.close(source_fd)
        if target_fd >= 0:
            os.close(target_fd)
        if parent_fd >= 0:
            os.close(parent_fd)


def canonical_json(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def run_capture(command: list[str], *, env: dict[str, str] | None = None,
                timeout: int = 30) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, cwd=ROOT, env=env, check=False,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AcceptanceError(f"cannot run {command[0]}: {exc}") from exc


def git_output(arguments: list[str]) -> bytes:
    result = run_capture(["git", *arguments])
    if result.returncode != 0:
        raise AcceptanceError(result.stderr.decode("utf-8", "replace").strip())
    return result.stdout


def worktree_fingerprint() -> str:
    digest = hashlib.sha256()
    digest.update(git_output(["diff", "--binary", "HEAD"]))
    untracked = git_output(["ls-files", "--others", "--exclude-standard", "-z"])
    for raw in untracked.split(b"\0"):
        if not raw:
            continue
        relative = os.fsdecode(raw)
        path = ROOT / relative
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        if path.is_symlink():
            digest.update(b"symlink:")
            digest.update(os.fsencode(os.readlink(path)))
        elif path.is_file():
            digest.update(sha256_file(path).encode("ascii"))
        else:
            digest.update(b"missing")
        digest.update(b"\0")
    return digest.hexdigest()


def build_fingerprint(build_dir: Path) -> str:
    digest = hashlib.sha256()
    paths = [build_dir / "src" / "driver" / name
             for name in ("tc", "tc-vm", "tc-aot", "tc-reduce")]
    tests_dir = build_dir / "tests"
    if tests_dir.is_dir():
        paths.extend(path for path in sorted(tests_dir.iterdir())
                     if path.is_file() and os.access(path, os.X_OK))
    resources = build_dir / "src" / "driver" / "resources"
    if resources.is_dir():
        paths.extend(path for path in sorted(resources.rglob("*")) if path.is_file())
    for path in sorted(set(paths)):
        digest.update(str(path.relative_to(build_dir)).encode("utf-8"))
        digest.update(b"\0")
        if path.is_file():
            digest.update(sha256_file(path).encode("ascii"))
        else:
            digest.update(b"missing")
        digest.update(b"\0")
    return digest.hexdigest()


def cache_value(build_dir: Path, name: str) -> str | None:
    path = build_dir / "CMakeCache.txt"
    if not path.is_file():
        return None
    match = re.search(rf"(?m)^{re.escape(name)}:[^=]+=(.*)$",
                      path.read_text(encoding="utf-8", errors="replace"))
    return match.group(1) if match else None


def build_identity(build_dir: Path, phase: str, shard_count: int,
                   test_jobs: int, selection: dict, base: str | None,
                   evidence_shards: int = 0,
                   duration_model_sha256: str | None = None) -> tuple[dict, str]:
    manifest = build_dir / "tc-toolchain.json"
    cache = build_dir / "CMakeCache.txt"
    identity = {
        "schema": SCHEMA,
        "head": git_output(["rev-parse", "HEAD"]).decode("ascii").strip(),
        "worktree": worktree_fingerprint(),
        "build_dir": str(build_dir),
        "toolchain_sha256": sha256_file(manifest) if manifest.is_file() else None,
        "cmake_cache_sha256": sha256_file(cache) if cache.is_file() else None,
        "build_artifacts_sha256": build_fingerprint(build_dir),
        "phase": phase,
        "shard_count": shard_count,
        "evidence_shards": evidence_shards,
        "test_jobs": test_jobs,
        "selection": selection,
        "base": base,
        "duration_model_sha256": duration_model_sha256,
    }
    return identity, sha256_bytes(canonical_json(identity))


def ctest_metadata(build_dir: Path) -> list[dict]:
    result = run_capture(["ctest", "--test-dir", str(build_dir),
                          "--show-only=json-v1"],
                         env=acceptance_environment(build_dir))
    if result.returncode != 0:
        raise AcceptanceError(result.stderr.decode("utf-8", "replace").strip())
    try:
        tests = json.loads(result.stdout.decode("utf-8"))["tests"]
    except (KeyError, TypeError, ValueError, UnicodeError) as exc:
        raise AcceptanceError(f"invalid CTest metadata: {exc}") from exc
    if not isinstance(tests, list) or not tests:
        raise AcceptanceError("CTest metadata is empty")
    return tests


def test_properties(test: dict) -> dict:
    return {prop.get("name"): prop.get("value")
            for prop in test.get("properties", [])}


def compile_filters(patterns: list[str]) -> list[re.Pattern]:
    compiled = []
    for pattern in patterns:
        try:
            compiled.append(re.compile(pattern))
        except re.error as exc:
            raise AcceptanceError(f"invalid filter {pattern!r}: {exc}") from exc
    return compiled


def history_duration_model(report_dir: Path, phase: str) -> dict[str, float]:
    durations: dict[str, float] = {}
    for path in sorted(report_dir.glob(f"*/{phase}/shard-*-of-*.json")):
        try:
            state = load_state_any(path)
        except AcceptanceError:
            continue
        if state is None or state.get("phase") != phase:
            continue
        for record in state.get("items", []):
            if not isinstance(record, dict) or record.get("status") != PASSED:
                continue
            value = record.get("duration_s")
            if isinstance(value, bool) or not isinstance(value, (int, float)) or \
                    not math.isfinite(value) or value < 0:
                continue
            fixture_duration = record.get("fixture_duration_s", 0.0)
            if isinstance(fixture_duration, bool) or \
                    not isinstance(fixture_duration, (int, float)) or \
                    not math.isfinite(fixture_duration) or fixture_duration < 0:
                continue
            value = float(value) + float(fixture_duration)
            item_id = record.get("id")
            if isinstance(item_id, str) and item_id:
                durations[item_id] = max(durations.get(item_id, 0.0), float(value))
    return durations


def load_duration_model(path: Path) -> dict[str, float]:
    def reject_constant(value: str):
        raise ValueError(f"invalid JSON constant {value}")

    try:
        data = json.loads(path.read_text(encoding="utf-8"),
                          object_pairs_hook=reject_duplicate_keys,
                          parse_constant=reject_constant)
    except (OSError, ValueError) as exc:
        raise AcceptanceError(f"cannot read duration model {path}: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema") != 1 or \
            not isinstance(data.get("durations"), dict):
        raise AcceptanceError(f"invalid duration model {path}")
    durations = {}
    for item_id, value in data["durations"].items():
        if not isinstance(item_id, str) or not item_id or \
                isinstance(value, bool) or not isinstance(value, (int, float)) or \
                not math.isfinite(value) or value < 0:
            raise AcceptanceError(f"invalid duration model entry {item_id!r}")
        durations[item_id] = float(value)
    return durations


def resolve_duration_model(report_dir: Path, phase: str, mode: str,
                           path: Path | None) -> dict[str, float]:
    if mode == "timeout":
        return {}
    if path is not None:
        return load_duration_model(path)
    recorded = ROOT / "tests/acceptance_durations.json"
    if mode == "auto" and recorded.is_file():
        return load_duration_model(recorded)
    return history_duration_model(report_dir, phase)


def duration_model_hash(model: dict[str, float]) -> str | None:
    if not model:
        return None
    return sha256_bytes(canonical_json(model))


def ctest_weight(properties: dict, item_id: str = "",
                duration_model: dict[str, float] | None = None) -> int:
    if duration_model is not None and item_id in duration_model:
        return max(1, int(round(duration_model[item_id])))
    timeout = properties.get("TIMEOUT")
    if isinstance(timeout, (int, float)) and timeout > 0:
        return max(1, int(timeout))
    labels = properties.get("LABELS", [])
    if isinstance(labels, str):
        labels = labels.split(";")
    if "slow" in labels:
        return 60
    if "aot" in labels:
        return 10
    return 1


def select_ctest_items(build_dir: Path, include: list[str],
                       exclude: list[str], labels: list[str],
                       adversarial_only: bool = False,
                       duration_model: dict[str, float] | None = None) -> list[Item]:
    include_re = compile_filters(include)
    exclude_re = compile_filters(exclude)
    tests = ctest_metadata(build_dir)
    fixture_setups: dict[str, set[str]] = {}
    required: dict[str, set[str]] = {}
    for test in tests:
        name = test.get("name", "")
        properties = test_properties(test)
        for fixture in properties.get("FIXTURES_SETUP", []):
            fixture_setups.setdefault(fixture, set()).add(name)
        required[name] = set(properties.get("FIXTURES_REQUIRED", []))
    selected = []
    for test in tests:
        name = test.get("name", "")
        properties = test_properties(test)
        test_labels = properties.get("LABELS", []) or []
        if isinstance(test_labels, str):
            test_labels = test_labels.split(";")
        if adversarial_only and not name.startswith("adversarial."):
            continue
        if include_re and not any(pattern.search(name) for pattern in include_re):
            continue
        if any(pattern.search(name) for pattern in exclude_re):
            continue
        if labels and not set(labels).intersection(test_labels):
            continue
        selected.append(Item(id=name, kind="ctest",
                              weight=ctest_weight(properties, name, duration_model),
                             timeout_s=properties.get("TIMEOUT"),
                              estimated_duration_s=duration_model.get(name)
                                  if duration_model else None,
                             metadata={"labels": test_labels,
                                       "run_serial": properties.get("RUN_SERIAL")}))
    selected_names = {item.id for item in selected}
    nested_setups = set().union(*(
        fixture_setups[fixture]
        for name in selected_names
        for fixture in required.get(name, set())
    )) if selected_names else set()
    selected = [item for item in selected if item.id not in nested_setups]
    if not selected:
        raise AcceptanceError("no CTest tests selected")
    return sorted(selected, key=lambda item: item.id)


def closeout_weight(command: list[str], item_id: str = "",
                   duration_model: dict[str, float] | None = None) -> int:
    if duration_model is not None and item_id in duration_model:
        return max(1, int(round(duration_model[item_id])))
    script = Path(command[1]).name if len(command) > 1 else ""
    if script == "abi_mutation_audit.py":
        return 300
    if script == "s10_long_branch.py":
        return 600
    if script in {"s9_capacity_report.py", "s9_softfloat_audit.py"}:
        return 60
    if "fuzz" in script or "longterm" in script:
        return 120
    if script in {"s9_arm32_cases.py", "s10_riscv32_cases.py",
                  "s10_abi_fuzz.py", "reverse_interop_cases.py",
                  "s9_arm32_interop.py", "s10_riscv32_interop.py",
                  "s10_reverse_interop.py"}:
        return 120
    return 1


def python_command_key(command: list[str]) -> tuple[str, tuple[str, ...]] | None:
    for index, argument in enumerate(command):
        if argument.startswith("-") or Path(argument).suffix != ".py":
            continue
        script = str(Path(argument).resolve())
        arguments = command[index + 1:]
        normalized: list[str] = []
        position = 0
        while position < len(arguments):
            argument = arguments[position]
            if argument == "--jobs":
                position += 2
                continue
            if argument.startswith("--jobs="):
                position += 1
                continue
            normalized.append(argument)
            position += 1
        return script, tuple(normalized)
    return None


def ctest_command_map(build_dir: Path) -> dict[tuple[str, tuple[str, ...]], list[str]]:
    mapping: dict[tuple[str, tuple[str, ...]], list[str]] = {}
    for test in ctest_metadata(build_dir):
        key = python_command_key(test.get("command", []))
        if key is not None:
            mapping.setdefault(key, []).append(test.get("name", ""))
    return mapping


def select_closeout_items(build_dir: Path,
                          duration_model: dict[str, float] | None = None) -> list[Item]:
    command_map = ctest_command_map(build_dir)
    items = []
    for command in closeout.commands(build_dir):
        script = Path(command[1]) if len(command) > 1 else Path("")
        try:
            display = script.relative_to(ROOT)
        except ValueError:
            display = script
        suffix = sha256_bytes(canonical_json(command[2:]))[:12]
        item_id = f"closeout:{display}:{suffix}"
        metadata = {}
        matches = command_map.get(python_command_key(command), [])
        if len(matches) == 1:
            metadata["satisfied_by_ctest"] = matches[0]
        items.append(Item(id=item_id, kind="command",
                          weight=closeout_weight(command, item_id, duration_model),
                          command=command, metadata=metadata))
    return sorted(items, key=lambda item: item.id)


def select_gate_items(build_dir: Path, base: str | None,
                      duration_model: dict[str, float] | None = None) -> list[Item]:
    items = [Item(id="gate:diff-head", kind="command", weight=1,
                  command=["git", "diff", "--check", "HEAD"])]
    if base is not None:
        items.append(Item(id="gate:diff-base", kind="command", weight=1,
                          command=["git", "diff", "--check", f"{base}..HEAD"]))
    items.extend(select_ctest_items(build_dir, [], [], [], adversarial_only=True,
                                    duration_model=duration_model))
    return sorted(items, key=lambda item: item.id)


def _weighted_shards(items: list[Item], count: int) -> list[Shard]:
    if count < 1:
        raise AcceptanceError("shard count must be positive")
    if len({item.id for item in items}) != len(items):
        raise AcceptanceError("duplicate acceptance item id")
    ordered = sorted(items, key=lambda item: (-item.weight,
                                              sha256_bytes(item.id.encode("utf-8")),
                                              item.id))
    buckets: list[list[Item]] = [[] for _ in range(count)]
    loads = [0] * count
    for item in ordered:
        index = min(range(count), key=lambda value: (loads[value], value))
        buckets[index].append(item)
        loads[index] += item.weight
    def execution_weight(item: Item) -> float:
        return item.estimated_duration_s \
            if item.estimated_duration_s is not None else float(item.weight)

    return [Shard(index=index, items=sorted(bucket, key=lambda item: (-execution_weight(item),
                                                                       item.id)))
            for index, bucket in enumerate(buckets)]


def evidence_lane(item: Item) -> int | None:
    labels = item.metadata.get("labels", [])
    if isinstance(labels, str):
        labels = labels.split(";")
    lanes = []
    for label in labels:
        if not label.startswith("evidence-lane-"):
            continue
        suffix = label[len("evidence-lane-"):]
        if not suffix.isdigit():
            raise AcceptanceError(f"invalid evidence lane label on {item.id}: {label!r}")
        lanes.append(int(suffix))
    if len(lanes) > 1:
        raise AcceptanceError(f"duplicate evidence lane labels on {item.id}")
    return lanes[0] if lanes else None


def weighted_shards(items: list[Item], count: int,
                    evidence_shards: int = 0) -> list[Shard]:
    if count < 1:
        raise AcceptanceError("shard count must be positive")
    if evidence_shards < 0 or evidence_shards > count:
        raise AcceptanceError("evidence shard count must be within the total shard count")
    if len({item.id for item in items}) != len(items):
        raise AcceptanceError("duplicate acceptance item id")
    if evidence_shards == 0:
        return _weighted_shards(items, count)
    for item in items:
        lane = evidence_lane(item)
        if lane is not None and "evidence" not in item.metadata.get("labels", []):
            raise AcceptanceError(f"evidence lane label on non-evidence item: {item.id}")
    core = [item for item in items
            if "evidence" not in item.metadata.get("labels", [])]
    evidence = [item for item in items
                if "evidence" in item.metadata.get("labels", [])]
    core_count = count - evidence_shards
    if core and core_count == 0:
        raise AcceptanceError("core items require at least one core shard")
    core_shards = _weighted_shards(core, core_count) if core_count else []
    evidence_buckets: list[list[Item]] = [[] for _ in range(evidence_shards)]
    loads = [0] * evidence_shards
    unassigned = []
    for item in evidence:
        lane = evidence_lane(item)
        if lane is None:
            unassigned.append(item)
            continue
        if lane >= evidence_shards:
            raise AcceptanceError(
                f"evidence lane {lane} on {item.id} exceeds {evidence_shards} shards")
        evidence_buckets[lane].append(item)
        loads[lane] += item.weight
    for item in sorted(unassigned, key=lambda value: (
            -value.weight, sha256_bytes(value.id.encode("utf-8")), value.id)):
        index = min(range(evidence_shards), key=lambda value: (loads[value], value))
        evidence_buckets[index].append(item)
        loads[index] += item.weight

    def execution_weight(item: Item) -> float:
        return item.estimated_duration_s \
            if item.estimated_duration_s is not None else float(item.weight)

    evidence_shards_list = [
        Shard(index=core_count + index,
              items=sorted(bucket, key=lambda item: (-execution_weight(item), item.id)))
        for index, bucket in enumerate(evidence_buckets)
    ]
    return [*core_shards, *evidence_shards_list]


def state_path(report_dir: Path, identity_hash: str, phase: str,
               index: int, count: int) -> Path:
    return report_dir / identity_hash / phase / f"shard-{index}-of-{count}.json"


def atomic_write_json(path: Path, value: dict) -> None:
    try:
        parent_fd = _open_directory(path.parent, create=True)
    except OSError as exc:
        raise AcceptanceError(f"cannot open state directory {path.parent}: {exc}") from exc
    temporary = f".{path.name}.{secrets.token_hex(12)}.tmp"
    descriptor = -1
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | \
                             getattr(os, "O_NOFOLLOW", 0) | \
                             getattr(os, "O_CLOEXEC", 0), 0o600,
                             dir_fd=parent_fd)
        with os.fdopen(descriptor, "wb") as stream:
            descriptor = -1
            stream.write(canonical_json(value))
            stream.write(b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path.name, src_dir_fd=parent_fd,
                   dst_dir_fd=parent_fd)
        os.fsync(parent_fd)
    except BaseException:
        if descriptor >= 0:
            os.close(descriptor)
        try:
            os.unlink(temporary, dir_fd=parent_fd)
        except FileNotFoundError:
            pass
        raise
    finally:
        os.close(parent_fd)


def reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f"duplicate JSON key {key!r}")
        value[key] = item
    return value


def reject_json_constant(value: str) -> None:
    raise ValueError(f"non-standard JSON constant {value!r}")


def load_state_any(path: Path) -> dict | None:
    try:
        descriptor = _open_regular_file(path)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise AcceptanceError(f"cannot open state {path}: {exc}") from exc
    try:
        with os.fdopen(descriptor, "r", encoding="utf-8") as stream:
            state = json.load(stream, object_pairs_hook=reject_duplicate_keys,
                              parse_constant=reject_json_constant)
    except (OSError, ValueError) as exc:
        raise AcceptanceError(f"cannot read state {path}: {exc}") from exc
    if not isinstance(state, dict):
        raise AcceptanceError(f"state root must be an object: {path}")
    identity = state.get("identity")
    if state.get("schema") != SCHEMA or not isinstance(identity, dict):
        raise AcceptanceError(f"invalid state schema or identity: {path}")
    identity_hash = sha256_bytes(canonical_json(identity))
    if state.get("identity_sha256") != identity_hash:
        raise AcceptanceError(f"state identity mismatch: {path}")
    return state


def load_state(path: Path, identity_hash: str) -> dict | None:
    state = load_state_any(path)
    if state is not None and state.get("identity_sha256") != identity_hash:
        raise AcceptanceError(f"state identity mismatch: {path}")
    return state


def item_record(item: Item, status: str = NOT_RUN, **extra) -> dict:
    record = {"id": item.id, "kind": item.kind, "status": status,
              "weight": item.weight, "timeout_s": item.timeout_s}
    record.update(extra)
    return record


def record_matches_item(record: object, item: Item) -> bool:
    return isinstance(record, dict) and \
        record.get("id") == item.id and \
        record.get("kind") == item.kind and \
        record.get("timeout_s") == item.timeout_s


def validate_record_shape(record: object) -> None:
    if not isinstance(record, dict):
        raise AcceptanceError("state item must be an object")
    if not isinstance(record.get("id"), str) or not record["id"]:
        raise AcceptanceError("state item id must be a nonempty string")
    if record.get("kind") not in ("ctest", "command"):
        raise AcceptanceError(f"invalid state item kind {record.get('kind')!r}")
    if record.get("status") not in STATUSES:
        raise AcceptanceError(f"invalid item status {record.get('status')!r}")
    weight = record.get("weight")
    if isinstance(weight, bool) or not isinstance(weight, int) or weight < 1:
        raise AcceptanceError(f"invalid state item weight {weight!r}")
    timeout = record.get("timeout_s")
    if timeout is not None and (isinstance(timeout, bool) or
                                not isinstance(timeout, (int, float)) or
                                not math.isfinite(timeout) or timeout < 0):
        raise AcceptanceError(f"invalid state item timeout {timeout!r}")
    duration = record.get("duration_s")
    if duration is not None and (isinstance(duration, bool) or
                                 not isinstance(duration, (int, float)) or
                                 not math.isfinite(duration) or duration < 0):
        raise AcceptanceError(f"invalid state item duration {duration!r}")
    fixture_duration = record.get("fixture_duration_s")
    if fixture_duration is not None and (
            isinstance(fixture_duration, bool) or
            not isinstance(fixture_duration, (int, float)) or
            not math.isfinite(fixture_duration) or fixture_duration < 0):
        raise AcceptanceError(f"invalid fixture duration {fixture_duration!r}")
    returncode = record.get("returncode")
    if returncode is not None and (isinstance(returncode, bool) or
                                   not isinstance(returncode, int)):
        raise AcceptanceError(f"invalid state item returncode {returncode!r}")
    if record.get("reason") is not None and not isinstance(record["reason"], str):
        raise AcceptanceError(f"invalid state item reason {record['reason']!r}")
    if record.get("evidence") is not None and not isinstance(record["evidence"], dict):
        raise AcceptanceError(f"invalid state item evidence {record['evidence']!r}")
    if record.get("reused_from") is not None and not isinstance(record["reused_from"], dict):
        raise AcceptanceError(f"invalid state reuse record {record['reused_from']!r}")


def validate_state_records(state: dict) -> list[dict]:
    records = state.get("items")
    if not isinstance(records, list):
        raise AcceptanceError("state items must be a list")
    observed = set()
    for record in records:
        validate_record_shape(record)
        item_id = record["id"]
        if item_id in observed:
            raise AcceptanceError(f"duplicate state item {item_id!r}")
        observed.add(item_id)
    try:
        summary = state_summary(records)
    except AcceptanceError as exc:
        raise AcceptanceError(f"invalid state summary: {exc}") from exc
    if state.get("summary") != summary:
        raise AcceptanceError("state summary does not match item records")
    return records


def validate_state_items(state: dict, expected: list[Item]) -> list[dict]:
    records = validate_state_records(state)
    expected_by_id = {item.id: item for item in expected}
    if len(expected_by_id) != len(expected):
        raise AcceptanceError("duplicate expected acceptance item id")
    observed = set()
    for record in records:
        item_id = record.get("id")
        if item_id not in expected_by_id:
            raise AcceptanceError(f"unexpected state item {item_id!r}")
        if item_id in observed:
            raise AcceptanceError(f"duplicate state item {item_id!r}")
        if not record_matches_item(record, expected_by_id[item_id]):
            raise AcceptanceError(f"state item metadata mismatch: {item_id}")
        observed.add(item_id)
    if observed != set(expected_by_id):
        missing = sorted(set(expected_by_id) - observed)
        raise AcceptanceError("state is missing items: " + ", ".join(missing))
    return records


def state_summary(records: list[dict]) -> dict:
    summary = {status: 0 for status in sorted(STATUSES)}
    for record in records:
        status = record.get("status")
        if status not in STATUSES:
            raise AcceptanceError(f"invalid item status {status!r}")
        summary[status] += 1
    return summary


def acceptance_environment(build_dir: Path) -> dict[str, str]:
    environment = toolchain.toolchain_env(build_dir)
    environment["TMPDIR"] = str(TMP)
    environment["LC_ALL"] = "C"
    environment["LANG"] = "C"
    environment["TZ"] = "UTC"
    return environment


def terminate_active_processes() -> None:
    with _ACTIVE_PROCESSES_LOCK:
        processes = list(_ACTIVE_PROCESSES)
    for process in processes:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def run_logged(command: list[str], environment: dict[str, str],
               log_path: Path, timeout_s: float | None = None) -> tuple[int, float]:
    started = time.monotonic()
    log_descriptor = -1
    try:
        parent_fd = _open_directory(log_path.parent, create=True)
        try:
            try:
                existing = os.stat(log_path.name, dir_fd=parent_fd,
                                   follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                if not stat.S_ISREG(existing.st_mode) or existing.st_nlink != 1:
                    raise AcceptanceError(
                        f"log path is not a private regular file: {log_path}")
                os.unlink(log_path.name, dir_fd=parent_fd)
            log_descriptor = os.open(
                log_path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | \
                getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0) | \
                getattr(os, "O_NONBLOCK", 0), 0o600, dir_fd=parent_fd)
        finally:
            os.close(parent_fd)
        info = os.fstat(log_descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise AcceptanceError(f"log path is not a private regular file: {log_path}")
        os.ftruncate(log_descriptor, 0)
        log = os.fdopen(log_descriptor, "wb")
        log_descriptor = -1
    except OSError as exc:
        raise AcceptanceError(f"cannot open log {log_path}: {exc}") from exc
    except BaseException:
        if log_descriptor >= 0:
            os.close(log_descriptor)
        raise
    with log:
        try:
            process = subprocess.Popen(command, cwd=ROOT, env=environment,
                                       stdout=log, stderr=subprocess.STDOUT,
                                       start_new_session=True)
        except OSError as exc:
            raise AcceptanceError(f"cannot execute {command[0]}: {exc}") from exc
        with _ACTIVE_PROCESSES_LOCK:
            _ACTIVE_PROCESSES.add(process)
        try:
            if timeout_s is None:
                returncode = process.wait()
            else:
                returncode = process.wait(timeout=max(0.001, timeout_s))
        except subprocess.TimeoutExpired as exc:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise AcceptanceBudgetExceeded(
                "acceptance item exceeded the remaining time budget") from exc
        except (AcceptanceInterrupted, KeyboardInterrupt):
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise
        finally:
            with _ACTIVE_PROCESSES_LOCK:
                _ACTIVE_PROCESSES.discard(process)
    return returncode, time.monotonic() - started


def check_deadline(deadline: float | None) -> None:
    if deadline is not None and time.monotonic() >= deadline:
        raise AcceptanceBudgetExceeded("acceptance time budget exhausted")


def remaining_time(deadline: float | None) -> float | None:
    if deadline is None:
        return None
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise AcceptanceBudgetExceeded("acceptance time budget exhausted")
    return remaining


def check_item_budget(item: Item, deadline: float | None) -> None:
    remaining = remaining_time(deadline)
    if remaining is not None and item.estimated_duration_s is not None and \
            item.estimated_duration_s > remaining:
        raise AcceptanceBudgetExceeded(
            f"deferred {item.id}: estimated {item.estimated_duration_s:.3f}s exceeds "
            f"remaining {remaining:.3f}s")


def evidence_record(log_path: Path, report_dir: Path,
                    junit_path: Path | None = None) -> dict:
    log_relative = _evidence_relative_path(log_path, report_dir)
    log_descriptor = open_evidence_file(report_dir, log_relative)
    try:
        log_hash = sha256_fd(log_descriptor)
    finally:
        os.close(log_descriptor)
    evidence = {
        "log": log_relative,
        "log_sha256": log_hash,
    }
    if junit_path is not None:
        junit_relative = _evidence_relative_path(junit_path, report_dir)
        junit_descriptor = open_evidence_file(report_dir, junit_relative)
        try:
            evidence["junit"] = junit_relative
            evidence["junit_sha256"] = sha256_fd(junit_descriptor)
        finally:
            os.close(junit_descriptor)
    return evidence


def _evidence_relative_path(path: Path, report_dir: Path) -> str:
    absolute_path = Path(os.path.abspath(path))
    absolute_root = Path(os.path.abspath(report_dir))
    try:
        relative = absolute_path.relative_to(absolute_root)
    except ValueError as exc:
        raise AcceptanceError(f"evidence path escapes report root: {path}") from exc
    value = relative.as_posix()
    relative_path_parts(value)
    return value


def evidence_valid(record: dict, report_dir: Path) -> bool:
    if not isinstance(record, dict):
        return False
    evidence = record.get("evidence")
    if not isinstance(evidence, dict):
        return False
    if "log" not in evidence:
        return False
    for key, hash_key in (("log", "log_sha256"), ("junit", "junit_sha256")):
        if key not in evidence and hash_key not in evidence:
            continue
        relative = evidence.get(key)
        expected = evidence.get(hash_key)
        if not isinstance(relative, str) or not isinstance(expected, str):
            return False
        try:
            relative_path_parts(relative)
            descriptor = open_evidence_file(report_dir, relative)
        except (AcceptanceError, OSError):
            return False
        try:
            if re.fullmatch(r"[0-9a-f]{64}", expected) is None or \
                    sha256_fd(descriptor) != expected:
                return False
        except OSError:
            return False
        finally:
            os.close(descriptor)
    return True


def content_identities_match(left: dict, right: dict) -> bool:
    fields = ("head", "worktree", "build_dir", "toolchain_sha256",
              "cmake_cache_sha256", "build_artifacts_sha256")
    return all(left.get(field) == right.get(field) for field in fields)


def reusable_ctest_index(identity: dict,
                         report_dir: Path) -> dict[str, tuple[dict, str]]:
    index: dict[str, tuple[dict, str]] = {}
    for path in sorted(report_dir.glob("*/ctest/shard-*-of-*.json")):
        try:
            state = load_state_any(path)
            if state is None or state.get("phase") != "ctest":
                continue
            if not content_identities_match(identity, state.get("identity", {})):
                continue
            shard_index = state.get("shard_index")
            shard_count = state.get("shard_count")
            if isinstance(shard_index, bool) or not isinstance(shard_index, int) or \
                    shard_index < 0 or isinstance(shard_count, bool) or \
                    not isinstance(shard_count, int) or shard_count < 1 or \
                    state.get("status") not in STATUSES:
                continue
            try:
                state_items = validate_state_records(state)
            except AcceptanceError:
                continue
        except AcceptanceError:
            continue
        for record in state_items:
            if not isinstance(record, dict) or record.get("kind") != "ctest" or \
                    record.get("status") != PASSED or \
                    not evidence_valid(record, report_dir):
                continue
            ctest_id = record.get("id")
            if isinstance(ctest_id, str) and ctest_id:
                index.setdefault(ctest_id, (record, str(path.relative_to(report_dir))))
    return index


def reusable_ctest_record(ctest_id: str, identity: dict,
                          report_dir: Path) -> tuple[dict | None, str | None]:
    return reusable_ctest_index(identity, report_dir).get(ctest_id, (None, None))


def reuse_closeout_records(items: list[Item], identity: dict,
                           report_dir: Path) -> dict[str, dict]:
    records: dict[str, dict] = {}
    index = reusable_ctest_index(identity, report_dir)
    for item in items:
        ctest_id = item.metadata.get("satisfied_by_ctest")
        if not isinstance(ctest_id, str) or not ctest_id:
            continue
        source_record = index.get(ctest_id)
        if source_record is None:
            continue
        source, state_path = source_record
        records[item.id] = item_record(
            item, PASSED, duration_s=source.get("duration_s", 0.0),
            returncode=source.get("returncode", 0), reason=None,
            evidence=source["evidence"],
            reused_from={"phase": "ctest", "id": ctest_id,
                         "state": state_path})
    return records


@functools.lru_cache(maxsize=None)
def ctest_fixture_setups(build_dir: Path) -> dict[str, frozenset[str]]:
    result = subprocess.run(
        ["ctest", "--test-dir", str(build_dir), "--show-only=json-v1"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if result.returncode != 0:
        raise AcceptanceError(
            "cannot inspect CTest fixtures: " +
            result.stderr.decode("utf-8", "replace").strip())
    try:
        tests = json.loads(result.stdout.decode("utf-8"))["tests"]
    except (KeyError, TypeError, ValueError) as exc:
        raise AcceptanceError("CTest returned invalid fixture metadata") from exc
    fixture_setups: dict[str, set[str]] = {}
    required: dict[str, set[str]] = {}
    for test in tests:
        name = test.get("name")
        if not isinstance(name, str) or not name:
            raise AcceptanceError("CTest fixture metadata has an unnamed test")
        properties = {item["name"]: item.get("value")
                      for item in test.get("properties", [])}
        for fixture in properties.get("FIXTURES_SETUP", []):
            fixture_setups.setdefault(fixture, set()).add(name)
        required[name] = set(properties.get("FIXTURES_REQUIRED", []))

    def collect(name: str, seen: set[str]) -> set[str]:
        if name in seen:
            return set()
        seen.add(name)
        setups: set[str] = set()
        for fixture in required.get(name, set()):
            for setup in fixture_setups[fixture]:
                setups.add(setup)
                setups.update(collect(setup, seen))
        return setups

    return {name: frozenset(collect(name, set())) for name in required}


def parse_junit(path: Path, expected: list[Item],
                allowed_extra: set[str] | frozenset[str] = frozenset()
                ) -> tuple[dict[str, dict], dict[str, dict]]:
    try:
        descriptor = _open_regular_file(path)
        with os.fdopen(descriptor, "rb") as stream:
            root = ET.parse(stream).getroot()
    except (OSError, ET.ParseError) as exc:
        raise AcceptanceError(f"cannot parse JUnit {path}: {exc}") from exc
    if root.tag not in ("testsuite", "testsuites"):
        raise AcceptanceError(f"unsupported JUnit root {root.tag!r}")
    cases = {}
    for case in root.findall(".//testcase"):
        name = case.get("name")
        if not name:
            raise AcceptanceError("JUnit testcase is missing its name")
        if name in cases:
            raise AcceptanceError(f"duplicate JUnit testcase {name!r}")
        failures = case.findall("failure") + case.findall("error")
        skipped = case.findall("skipped")
        disabled = case.findall("disabled")
        if len(failures) + len(skipped) + len(disabled) > 1:
            raise AcceptanceError(f"JUnit testcase {name!r} has multiple outcomes")
        status = PASSED
        reason = None
        if failures:
            outcome = failures[0]
            text = " ".join(filter(None, [outcome.get("message"), outcome.text]))
            if "timeout" in text.lower():
                status = TIMEOUT
            else:
                status = FAILED
            reason = text.strip() or "JUnit failure"
        elif skipped or disabled:
            status = FAILED
            reason = "SKIP/disabled is not accepted"
        try:
            duration = float(case.get("time", "0"))
        except ValueError:
            duration = 0.0
        if not math.isfinite(duration) or duration < 0:
            raise AcceptanceError(f"JUnit testcase {name!r} has invalid duration")
        cases[name] = {"status": status, "duration_s": duration,
                       "returncode": 0 if status == PASSED else 1,
                       "reason": reason}
    expected_ids = {item.id for item in expected}
    allowed_extra_ids = set(allowed_extra) - expected_ids
    missing = sorted(expected_ids - set(cases))
    unexpected = sorted(set(cases) - expected_ids - allowed_extra_ids)
    if missing:
        raise AcceptanceError("JUnit is missing testcases: " + ", ".join(missing))
    missing_setups = sorted(allowed_extra_ids - set(cases))
    if missing_setups:
        raise AcceptanceError(
            "JUnit is missing fixture setup testcases: " + ", ".join(missing_setups))
    if unexpected:
        raise AcceptanceError("JUnit has unexpected testcases: " + ", ".join(unexpected))
    failed_setups = sorted(name for name in allowed_extra_ids
                           if cases[name]["status"] != PASSED)
    if failed_setups:
        raise AcceptanceError(
            "CTest fixture setup failed: " + ", ".join(failed_setups))
    raw_count = root.get("tests")
    if raw_count is not None:
        try:
            count = int(raw_count)
        except ValueError as exc:
            raise AcceptanceError(f"invalid JUnit test count {raw_count!r}") from exc
        if count != len(cases):
            raise AcceptanceError("JUnit test count does not match testcases")
    return {name: cases[name] for name in expected_ids}, cases


def fixture_duration(cases: dict[str, dict], setups: set[str] | frozenset[str]) -> float:
    return sum(cases[name]["duration_s"] for name in setups)


def execute_ctest_batch(items: list[Item], build_dir: Path,
                        environment: dict[str, str], test_jobs: int,
                        report_dir: Path, stem: str,
                        deadline: float | None = None) -> dict[str, dict]:
    remaining = remaining_time(deadline)
    pattern = "^(" + "|".join(re.escape(item.id) for item in items) + ")$"
    junit_path = report_dir / f"{stem}.xml"
    junit_temporary = report_dir / f".{stem}.{secrets.token_hex(12)}.xml"
    log_path = report_dir / f"{stem}.log"
    command = ["ctest", "--test-dir", str(build_dir), "--output-on-failure",
               "-j", str(test_jobs), "-R", pattern,
               "--output-junit", str(junit_temporary)]
    fixture_setups = ctest_fixture_setups(build_dir)
    allowed_extra = set().union(*(fixture_setups.get(item.id, frozenset())
                                  for item in items))
    print(f"[acceptance] ctest {len(items)} item(s), jobs={test_jobs}", flush=True)
    try:
        returncode, duration = run_logged(command, environment, log_path, remaining)
        observed, cases = parse_junit(junit_temporary, items, allowed_extra)
        parent_fd = _open_directory(report_dir)
        try:
            os.replace(junit_temporary.name, junit_path.name,
                       src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
            os.fsync(parent_fd)
        finally:
            os.close(parent_fd)
    finally:
        try:
            _unlink_file(junit_temporary)
        except OSError:
            pass
    evidence = evidence_record(log_path, report_dir, junit_path)
    records = {}
    for item in items:
        record = item_record(item)
        record.update(observed[item.id])
        record["evidence"] = evidence
        record["shard_returncode"] = returncode
        record["shard_duration_s"] = duration
        record["fixture_duration_s"] = fixture_duration(
            cases, fixture_setups.get(item.id, frozenset()))
        records[item.id] = record
    if returncode != 0 and all(record["status"] == PASSED
                               for record in records.values()):
        raise AcceptanceError(f"CTest exited {returncode} without a JUnit failure")
    return records


def execute_ctest_items(items: list[Item], build_dir: Path,
                        environment: dict[str, str], test_jobs: int,
                        report_dir: Path, stem: str, *,
                        itemized: bool = False, checkpoint=None,
                        deadline: float | None = None) -> dict[str, dict]:
    if not itemized:
        check_deadline(deadline)
        return execute_ctest_batch(items, build_dir, environment, test_jobs,
                                   report_dir, batch_evidence_stem(stem, items),
                                   deadline)
    records: dict[str, dict] = {}
    for item in items:
        check_deadline(deadline)
        check_item_budget(item, deadline)
        item_stem = item_evidence_stem(stem, item.id)
        observed = execute_ctest_batch([item], build_dir, environment, test_jobs,
                                       report_dir, item_stem, deadline)
        records.update(observed)
        if checkpoint is not None:
            checkpoint(records)
    return records


def execute_command_item(item: Item, environment: dict[str, str],
                          report_dir: Path, stem: str,
                          deadline: float | None = None) -> dict:
    suffix = sha256_bytes(item.id.encode("utf-8"))
    log_path = report_dir / f"{stem}-{suffix}.log"
    print(f"[acceptance] command {item.id}", flush=True)
    returncode, duration = run_logged(item.command or [], environment, log_path,
                                      remaining_time(deadline))
    record = item_record(item)
    record.update({
        "status": PASSED if returncode == 0 else FAILED,
        "returncode": returncode,
        "duration_s": duration,
        "reason": None if returncode == 0 else f"exit {returncode}",
        "evidence": evidence_record(log_path, report_dir),
    })
    return record


def execute_command_items(items: list[Item], environment: dict[str, str],
                          report_dir: Path, stem: str,
                           jobs: int = 1, *, itemized: bool = False,
                           checkpoint=None,
                           deadline: float | None = None) -> dict[str, dict]:
    if not items:
        return {}
    if itemized:
        records: dict[str, dict] = {}
        for item in items:
            check_deadline(deadline)
            check_item_budget(item, deadline)
            observed = execute_command_item(item, environment, report_dir,
                                            stem, deadline)
            records[item.id] = observed
            if checkpoint is not None:
                checkpoint(records)
        return records
    check_deadline(deadline)
    if jobs <= 1 or len(items) < 2:
        return {item.id: execute_command_item(item, environment, report_dir, stem,
                                               deadline)
                for item in items}
    records: dict[str, dict] = {}
    executor = ThreadPoolExecutor(max_workers=min(jobs, len(items)))
    futures = {
        executor.submit(execute_command_item, item, environment, report_dir, stem,
                        deadline): item
        for item in items
    }
    try:
        for future in as_completed(futures):
            item = futures[future]
            records[item.id] = future.result()
    except BaseException:
        terminate_active_processes()
        executor.shutdown(wait=True, cancel_futures=True)
        raise
    else:
        executor.shutdown(wait=True)
    return records


def write_state(path: Path, identity: dict, identity_hash: str, phase: str,
                index: int, count: int, status: str, records: list[dict]) -> dict:
    state = {
        "schema": SCHEMA,
        "identity_sha256": identity_hash,
        "identity": identity,
        "phase": phase,
        "shard_index": index,
        "shard_count": count,
        "status": status,
        "items": sorted(records, key=lambda record: record["id"]),
        "summary": state_summary(records),
    }
    atomic_write_json(path, state)
    return state


def reusable_records(previous: dict | None, items: list[Item],
                     report_dir: Path) -> dict[str, dict]:
    if previous is None:
        return {}
    try:
        validated = validate_state_items(previous, items)
    except AcceptanceError:
        return {}
    existing = {record["id"]: record for record in validated}
    reusable = {}
    for item in items:
        record = existing.get(item.id)
        if record["status"] == PASSED and evidence_valid(record, report_dir):
            reusable[item.id] = record
    return reusable


def run_shard(shard: Shard, *, phase: str, build_dir: Path,
              identity: dict, identity_hash: str, shard_count: int,
              test_jobs: int, report_dir: Path, resume: bool,
              itemized: bool = False, deadline: float | None = None) -> int:
    path = state_path(report_dir, identity_hash, phase, shard.index, shard_count)
    previous = load_state(path, identity_hash) if resume else None
    records = reusable_records(previous, shard.items, report_dir)
    for item in shard.items:
        records.setdefault(item.id, item_record(item))
    if phase == "closeout":
        records.update(reuse_closeout_records(shard.items, identity, report_dir))
    if len(records) == len(shard.items) and all(
            record["status"] == PASSED for record in records.values()):
        write_state(path, identity, identity_hash, phase, shard.index, shard_count,
                    PASSED, list(records.values()))
        print(f"[acceptance] reuse {phase} shard {shard.index + 1}/{shard_count}",
              flush=True)
        return 0

    write_state(path, identity, identity_hash, phase, shard.index, shard_count,
                INCOMPLETE, list(records.values()))
    environment = acceptance_environment(build_dir)
    stem = f"{phase}-shard-{shard.index}-of-{shard_count}"

    def checkpoint(observed: dict[str, dict]) -> None:
        records.update(observed)
        write_state(path, identity, identity_hash, phase, shard.index,
                    shard_count, INCOMPLETE, list(records.values()))

    try:
        pending_commands = [item for item in shard.items
                            if item.kind == "command" and
                            records[item.id]["status"] != PASSED]
        if pending_commands:
            observed = execute_command_items(pending_commands, environment,
                                              report_dir, stem, test_jobs,
                                              itemized=itemized,
                                              checkpoint=checkpoint if itemized else None,
                                              deadline=deadline)
            records.update(observed)
            write_state(path, identity, identity_hash, phase, shard.index,
                        shard_count, INCOMPLETE, list(records.values()))
        pending = [item for item in shard.items
                   if item.kind == "ctest" and records[item.id]["status"] != PASSED]
        if pending:
            observed = execute_ctest_items(pending, build_dir, environment,
                                            test_jobs, report_dir, stem,
                                            itemized=itemized,
                                            checkpoint=checkpoint if itemized else None,
                                            deadline=deadline)
            records.update(observed)
    except (AcceptanceInterrupted, KeyboardInterrupt):
        for record in records.values():
            if record["status"] != PASSED:
                record["status"] = INCOMPLETE
                record["reason"] = "interrupted before completion"
        write_state(path, identity, identity_hash, phase, shard.index, shard_count,
                    INCOMPLETE, list(records.values()))
        raise
    except AcceptanceError as exc:
        for record in records.values():
            if record["status"] != PASSED:
                record["status"] = FAILED
                record["reason"] = str(exc)
        write_state(path, identity, identity_hash, phase, shard.index, shard_count,
                    FAILED, list(records.values()))
        print(f"[acceptance] {exc}", file=sys.stderr, flush=True)
        return 1

    status = PASSED if all(record["status"] == PASSED
                           for record in records.values()) else FAILED
    write_state(path, identity, identity_hash, phase, shard.index, shard_count,
                status, list(records.values()))
    print(f"[acceptance] {phase} shard {shard.index + 1}/{shard_count}: {status}",
          flush=True)
    return 0 if status == PASSED else 1


def aggregate(report_dir: Path, identity: dict, identity_hash: str, phase: str,
              shards: list[Shard], shard_count: int) -> int:
    expected = {item.id for shard in shards for item in shard.items}
    observed: dict[str, dict] = {}
    failures = []
    for index in range(shard_count):
        path = state_path(report_dir, identity_hash, phase, index, shard_count)
        state = load_state(path, identity_hash)
        if state is None:
            failures.append(f"missing shard {index + 1}/{shard_count}")
            continue
        if state.get("phase") != phase or state.get("shard_index") != index or \
                state.get("shard_count") != shard_count:
            failures.append(f"invalid shard metadata: {path}")
            continue
        try:
            validated = validate_state_items(state, shards[index].items)
        except AcceptanceError as exc:
            failures.append(f"invalid shard {index + 1}/{shard_count}: {exc}")
            continue
        if state.get("status") != PASSED:
            failures.append(f"shard {index + 1}/{shard_count} is not passed")
        for record in validated:
            item_id = record["id"]
            if item_id in observed:
                failures.append(f"duplicate item {item_id}")
            observed[item_id] = record
    if set(observed) != expected:
        missing = sorted(expected - set(observed))
        extra = sorted(set(observed) - expected)
        if missing:
            failures.append("missing items: " + ", ".join(missing))
        if extra:
            failures.append("unexpected items: " + ", ".join(extra))
    for item_id, record in sorted(observed.items()):
        if record.get("status") != PASSED:
            failures.append(f"{item_id}: {record.get('status')}")
        elif not evidence_valid(record, report_dir):
            failures.append(f"{item_id}: invalid evidence")
    summary = state_summary(list(observed.values()))
    reused = sum(bool(record.get("reused_from")) for record in observed.values())
    result = {"schema": SCHEMA, "identity_sha256": identity_hash,
              "phase": phase, "shard_count": shard_count,
              "summary": summary, "reused": reused,
              "executed": len(observed) - reused, "failures": failures,
              "status": PASSED if not failures else FAILED}
    print(canonical_json(result).decode("utf-8"))
    return 0 if not failures else 1


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", default=".tmp/build")
    parser.add_argument("--phase", choices=(*PHASES, "aggregate"), required=True)
    parser.add_argument("--target-phase", choices=PHASES,
                        help="phase to aggregate (required with --phase aggregate)")
    parser.add_argument("--shard-index", type=int, default=0)
    parser.add_argument("--shard-count", type=int, default=1)
    parser.add_argument("--evidence-shards", type=int, default=0,
                        help="reserve the final N shards for evidence-labeled CTests")
    parser.add_argument("--test-jobs", type=int,
                        help="CTest parallel jobs (default: TC_TEST_JOBS cache value)")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--all-shards", action="store_true",
                        help="run the complete selection and aggregate")
    parser.add_argument("--mode", choices=("auto", "single", "sharded", "itemized"),
                        default="auto",
                         help="execution mode (default: itemized for all-shard runs)")
    parser.add_argument("--report-dir", default=".tmp/acceptance")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--include", action="append", default=[],
                        help="CTest name regex to include")
    parser.add_argument("--exclude", action="append", default=[],
                        help="CTest name regex to exclude")
    parser.add_argument("--label", action="append", default=[],
                        help="CTest label to include")
    parser.add_argument("--base", help="base revision for gates branch-diff check")
    parser.add_argument("--weight-mode", choices=("auto", "history", "timeout"),
                        default="auto",
                        help="duration estimate source for sharding/ordering/budget "
                             "(default: tests/acceptance_durations.json)")
    parser.add_argument("--duration-model", type=Path,
                        help="explicit duration model JSON")
    parser.add_argument("--max-seconds", type=float,
                        help="soft wall-clock budget checked between acceptance items")
    args = parser.parse_args(argv)
    if args.shard_count < 1:
        parser.error("--shard-count must be positive")
    if args.evidence_shards < 0 or args.evidence_shards > args.shard_count:
        parser.error("--evidence-shards must be within --shard-count")
    if not 0 <= args.shard_index < args.shard_count:
        parser.error("--shard-index must be in [0, --shard-count)")
    if args.test_jobs is not None and args.test_jobs < 1:
        parser.error("--test-jobs must be positive")
    if args.max_seconds is not None and \
            (not math.isfinite(args.max_seconds) or args.max_seconds <= 0):
        parser.error("--max-seconds must be a positive finite number")
    if args.phase == "aggregate":
        if args.target_phase is None:
            parser.error("--phase aggregate requires --target-phase")
        if args.list:
            parser.error("--list cannot be combined with --phase aggregate")
        if args.all_shards:
            parser.error("--all-shards cannot be combined with --phase aggregate")
    elif args.target_phase is not None:
        parser.error("--target-phase requires --phase aggregate")
    if args.all_shards and args.list:
        parser.error("--all-shards cannot be combined with --list")
    if args.all_shards and args.shard_index != 0:
        parser.error("--all-shards requires --shard-index 0")
    if args.mode == "single" and args.phase != "aggregate" and \
            not args.all_shards and not args.list:
        parser.error("--mode single requires --all-shards")
    return args


def select_items(args: argparse.Namespace, build_dir: Path,
                 phase: str, duration_model: dict[str, float]) -> tuple[list[Item], dict]:
    if phase == "ctest":
        selection = {"include": args.include, "exclude": args.exclude,
                     "labels": args.label}
        return select_ctest_items(build_dir, args.include, args.exclude,
                                  args.label, duration_model=duration_model), selection
    if phase == "gates":
        return select_gate_items(build_dir, args.base,
                                 duration_model=duration_model), {
            "adversarial_only": True}
    return select_closeout_items(build_dir, duration_model), {}


def resolve_base(base: str | None) -> str | None:
    if base is None:
        return None
    result = run_capture(["git", "rev-parse", "--verify", "--end-of-options",
                          f"{base}^{{commit}}"])
    if result.returncode != 0:
        raise AcceptanceError(f"invalid base revision {base!r}")
    return result.stdout.decode("ascii").strip()


def interrupt_handler(signum, frame) -> None:
    raise AcceptanceInterrupted(f"received signal {signum}")


def run_all_shards(shards: list[Shard], *, phase: str, build_dir: Path,
                   identity: dict, identity_hash: str, shard_count: int,
                    test_jobs: int, report_dir: Path, resume: bool,
                    itemized: bool = False, deadline: float | None = None) -> int:
    statuses = []
    for shard in shards:
        statuses.append(run_shard(shard, phase=phase, build_dir=build_dir,
                                  identity=identity,
                                  identity_hash=identity_hash,
                                  shard_count=shard_count, test_jobs=test_jobs,
                                  report_dir=report_dir, resume=resume,
                                  itemized=itemized, deadline=deadline))
    return aggregate(report_dir, identity, identity_hash, phase, shards,
                     shard_count)


def run_single(shards: list[Shard], *, phase: str, build_dir: Path,
               identity: dict, identity_hash: str, shard_count: int,
               test_jobs: int, report_dir: Path, resume: bool,
               deadline: float | None = None) -> int:
    items = [item for shard in shards for item in shard.items]
    records: dict[str, dict] = {}
    if resume:
        for shard in shards:
            path = state_path(report_dir, identity_hash, phase,
                              shard.index, shard_count)
            previous = load_state(path, identity_hash)
            records.update(reusable_records(previous, shard.items, report_dir))
    for item in items:
        records.setdefault(item.id, item_record(item))
    if phase == "closeout":
        records.update(reuse_closeout_records(items, identity, report_dir))
    if all(records[item.id]["status"] == PASSED for item in items):
        for shard in shards:
            write_state(state_path(report_dir, identity_hash, phase,
                                   shard.index, shard_count),
                        identity, identity_hash, phase, shard.index, shard_count,
                        PASSED, [records[item.id] for item in shard.items])
        print(f"[acceptance] reuse {phase} single-run evidence", flush=True)
        return aggregate(report_dir, identity, identity_hash, phase, shards,
                         shard_count)

    for shard in shards:
        write_state(state_path(report_dir, identity_hash, phase,
                               shard.index, shard_count),
                    identity, identity_hash, phase, shard.index, shard_count,
                    INCOMPLETE, [records[item.id] for item in shard.items])
    environment = acceptance_environment(build_dir)
    stem = f"{phase}-single"
    try:
        pending_commands = [item for item in items
                            if item.kind == "command" and
                            records[item.id]["status"] != PASSED]
        if pending_commands:
            records.update(execute_command_items(pending_commands, environment,
                                                  report_dir, stem, test_jobs,
                                                  deadline=deadline))
        pending = [item for item in items
                   if item.kind == "ctest" and
                   records[item.id]["status"] != PASSED]
        if pending:
            records.update(execute_ctest_items(pending, build_dir, environment,
                                                test_jobs, report_dir, stem,
                                                deadline=deadline))
    except (AcceptanceInterrupted, KeyboardInterrupt):
        for record in records.values():
            if record["status"] != PASSED:
                record["status"] = INCOMPLETE
                record["reason"] = "interrupted before completion"
        for shard in shards:
            write_state(state_path(report_dir, identity_hash, phase,
                                   shard.index, shard_count),
                        identity, identity_hash, phase, shard.index, shard_count,
                        INCOMPLETE, [records[item.id] for item in shard.items])
        raise
    except AcceptanceError as exc:
        for record in records.values():
            if record["status"] != PASSED:
                record["status"] = FAILED
                record["reason"] = str(exc)
        for shard in shards:
            write_state(state_path(report_dir, identity_hash, phase,
                                   shard.index, shard_count),
                        identity, identity_hash, phase, shard.index, shard_count,
                        FAILED, [records[item.id] for item in shard.items])
        print(f"[acceptance] {exc}", file=sys.stderr, flush=True)
        return 1

    for shard in shards:
        shard_records = [records[item.id] for item in shard.items]
        status = PASSED if all(record["status"] == PASSED
                               for record in shard_records) else FAILED
        write_state(state_path(report_dir, identity_hash, phase,
                               shard.index, shard_count),
                    identity, identity_hash, phase, shard.index, shard_count,
                    status, shard_records)
    print(f"[acceptance] {phase} single-run evidence aggregated", flush=True)
    return aggregate(report_dir, identity, identity_hash, phase, shards,
                     shard_count)


def resolve_execution_mode(args: argparse.Namespace) -> str:
    if args.mode != "auto":
        return args.mode
    if args.phase != "aggregate" and args.all_shards:
        return "itemized"
    return "sharded"


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    build_dir = (ROOT / args.build_dir).resolve()
    report_dir = (ROOT / args.report_dir).resolve()
    phase = args.target_phase if args.phase == "aggregate" else args.phase
    base = resolve_base(args.base)
    cached_jobs = cache_value(build_dir, "TC_TEST_JOBS")
    test_jobs = args.test_jobs or int(cached_jobs or "1")
    model_path = (ROOT / args.duration_model).resolve() \
        if args.duration_model is not None else None
    duration_model = resolve_duration_model(report_dir, phase,
                                            args.weight_mode, model_path)
    deadline = time.monotonic() + args.max_seconds \
        if args.max_seconds is not None else None
    items, selection = select_items(args, build_dir, phase, duration_model)
    shards = weighted_shards(items, args.shard_count, args.evidence_shards)
    identity, identity_hash = build_identity(
        build_dir, phase, args.shard_count, test_jobs, selection, base,
        args.evidence_shards, duration_model_hash(duration_model))
    if args.list:
        listing = {"identity_sha256": identity_hash, "phase": phase,
                   "shard_count": args.shard_count,
                   "duration_model_sha256": duration_model_hash(duration_model),
                   "shards": [{"index": shard.index,
                               "items": [item.id for item in shard.items]}
                              for shard in shards]}
        print(canonical_json(listing).decode("utf-8"))
        return 0
    if args.phase == "aggregate":
        return aggregate(report_dir, identity, identity_hash, phase, shards,
                         args.shard_count)
    previous = signal.signal(signal.SIGTERM, interrupt_handler)
    try:
        if args.all_shards:
            mode = resolve_execution_mode(args)
            runner = run_single if mode == "single" else run_all_shards
            return runner(shards, phase=phase, build_dir=build_dir,
                          identity=identity,
                          identity_hash=identity_hash,
                          shard_count=args.shard_count,
                          test_jobs=test_jobs, report_dir=report_dir,
                          resume=args.resume,
                          deadline=deadline,
                          **({"itemized": True} if mode == "itemized" else {}))
        return run_shard(shards[args.shard_index], phase=phase,
                         build_dir=build_dir, identity=identity,
                         identity_hash=identity_hash,
                         shard_count=args.shard_count, test_jobs=test_jobs,
                         report_dir=report_dir, resume=args.resume,
                         itemized=args.mode in ("auto", "itemized"),
                         deadline=deadline)
    except AcceptanceBudgetExceeded as exc:
        print(f"[acceptance] budget exhausted: {exc}", file=sys.stderr, flush=True)
        return 124
    except (AcceptanceInterrupted, KeyboardInterrupt) as exc:
        print(f"[acceptance] interrupted: {exc}", file=sys.stderr, flush=True)
        return 130
    except AcceptanceError as exc:
        print(f"[acceptance] {exc}", file=sys.stderr, flush=True)
        return 70
    finally:
        signal.signal(signal.SIGTERM, previous)


if __name__ == "__main__":
    raise SystemExit(main())
