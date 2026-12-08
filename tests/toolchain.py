#!/usr/bin/env python3
"""Shared build-tree toolchain discovery for tests and development scripts."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_NAME = "tc-toolchain.json"
TOOL_ENV = {
    "clang": "TC_TARGET_CLANG",
    "llvm-ar": "TC_LLVM_ARCHIVER",
    "llvm-nm": "TC_LLVM_NM",
    "ld.lld": "TC_AOT_LINKER",
    "llvm-dwarfdump": "TC_LLVM_DWARFDUMP",
    "qemu-system-aarch64": "TC_AOT_QEMU_SYSTEM",
    "qemu-system-arm": "TC_AOT_QEMU_SYSTEM_ARM",
    "qemu-system-riscv32": "TC_AOT_QEMU_SYSTEM_RISCV32",
    "gdb": "TC_GDB",
    "tc": "TC_PROJECT",
    "tc-vm": "TC_VM",
    "tc-aot": "TC_AOT",
    "tc-reduce": "TC_REDUCE",
}


class ToolchainError(RuntimeError):
    pass


def _resolve_path(value: str | os.PathLike[str]) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else ROOT / path


def manifest_path(build_dir: str | os.PathLike[str] | None = None) -> Path:
    if build_dir is not None:
        return _resolve_path(build_dir) / MANIFEST_NAME
    configured = os.environ.get("TC_TOOLCHAIN_JSON")
    if configured:
        return _resolve_path(configured)
    build = os.environ.get("TC_BUILD_DIR")
    if build:
        return _resolve_path(build) / MANIFEST_NAME
    return ROOT / ".tmp" / "build" / MANIFEST_NAME


def _unique_object(pairs):
    value = {}
    for key, child in pairs:
        if key in value:
            raise ToolchainError(f"duplicate toolchain manifest key {key!r}")
        value[key] = child
    return value


def _reject_constant(value: str):
    raise ToolchainError(f"invalid toolchain manifest constant {value!r}")


def load_manifest(build_dir: str | os.PathLike[str] | None = None) -> dict:
    path = manifest_path(build_dir)
    try:
        data = json.loads(path.read_text(encoding="utf-8"),
                          object_pairs_hook=_unique_object,
                          parse_constant=_reject_constant)
    except FileNotFoundError as exc:
        raise ToolchainError(
            f"toolchain manifest not found: {path}; configure the build first") from exc
    except (OSError, ValueError) as exc:
        raise ToolchainError(f"cannot read toolchain manifest {path}: {exc}") from exc
    if not isinstance(data, dict) or type(data.get("schema")) is not int or \
            data["schema"] != 1:
        raise ToolchainError(f"unsupported toolchain manifest schema: {path}")
    tools = data.get("tools")
    if not isinstance(tools, dict):
        raise ToolchainError(f"toolchain manifest has no tools object: {path}")
    normalized = {}
    for name, value in tools.items():
        if not isinstance(name, str) or not name or not isinstance(value, str) or not value:
            raise ToolchainError(f"invalid toolchain entry in {path}: {name!r}")
        normalized[name] = value
    return {"schema": 1, "path": str(path), "tools": normalized}


def _path_prefix(tools: Mapping[str, str], environ: Mapping[str, str]) -> list[str]:
    directories = []
    seen = set()
    values = []
    for name, variable in TOOL_ENV.items():
        value = environ.get(variable)
        if value:
            values.append(value)
    values.extend(tools.values())
    for value in values:
        path = Path(value)
        if path.parent == Path("."):
            continue
        directory = str(path.parent)
        if directory not in seen:
            seen.add(directory)
            directories.append(directory)
    return directories


def toolchain_env(build_dir: str | os.PathLike[str] | None = None) -> dict[str, str]:
    manifest = load_manifest(build_dir)
    environ = dict(os.environ)
    for name, variable in TOOL_ENV.items():
        value = manifest["tools"].get(name)
        if value:
            environ.setdefault(variable, value)
    if "ld.lld" in manifest["tools"]:
        environ.setdefault("TC_LLD", manifest["tools"]["ld.lld"])
    directories = _path_prefix(manifest["tools"], environ)
    current = environ.get("PATH", "")
    environ["PATH"] = os.pathsep.join(directories + ([current] if current else []))
    environ["TC_TOOLCHAIN_JSON"] = manifest["path"]
    environ["TC_BUILD_DIR"] = str(Path(manifest["path"]).parent)
    return environ


def install(build_dir: str | os.PathLike[str] | None = None) -> dict:
    environ = toolchain_env(build_dir)
    os.environ.clear()
    os.environ.update(environ)
    return load_manifest(build_dir)


def _executable(value: str) -> str | None:
    path = Path(value)
    if path.parent != Path("."):
        return str(path) if path.is_file() and os.access(path, os.X_OK) else None
    return shutil.which(value)


def which(name: str, build_dir: str | os.PathLike[str] | None = None) -> str:
    if Path(name).parent != Path("."):
        direct = _executable(name)
        if direct:
            return direct
    variable = TOOL_ENV.get(name)
    if variable:
        override = os.environ.get(variable)
        if override:
            found = _executable(override)
            if found:
                return found
            raise ToolchainError(
                f"environment tool {name!r} is not executable: {override}")
    if name in {"tc", "tc-vm", "tc-aot", "tc-reduce"}:
        build_dirs = []
        configured_build = os.environ.get("TC_BUILD_DIR")
        configured_manifest = os.environ.get("TC_TOOLCHAIN_JSON")
        build_root = _resolve_path(configured_build).resolve() if configured_build else None
        manifest_root = _resolve_path(configured_manifest).parent.resolve() \
            if configured_manifest else None
        if build_root is not None and manifest_root is not None and \
                build_root != manifest_root:
            raise ToolchainError(
                "TC_BUILD_DIR and TC_TOOLCHAIN_JSON refer to different build trees")
        if build_dir is not None:
            build_dirs.append(_resolve_path(build_dir))
        if configured_build:
            build_dirs.append(build_root)
        if configured_manifest:
            build_dirs.append(manifest_root)
        if not build_dirs:
            build_dirs.append(ROOT / ".tmp" / "build")
        seen = set()
        for directory in build_dirs:
            if directory in seen:
                continue
            seen.add(directory)
            found = _executable(str(directory / "src" / "driver" / name))
            if found:
                return found
        raise ToolchainError(
            f"configured product tool {name!r} not found beneath: " +
            ", ".join(str(directory) for directory in build_dirs))
    manifest = load_manifest(build_dir)
    configured = manifest["tools"].get(name)
    if configured:
        found = _executable(configured)
        if found:
            return found
        raise ToolchainError(
            f"configured tool {name!r} is not executable: {configured}")
    found = shutil.which(name)
    if found:
        return found
    raise ToolchainError(f"required tool {name!r} not found")


def run(command: Sequence[str], *, build_dir: str | os.PathLike[str] | None = None,
        env: Mapping[str, str] | None = None, **kwargs):
    child_env = toolchain_env(build_dir)
    if env:
        for name, value in env.items():
            if name == "PATH":
                prefix = child_env.get("PATH", "")
                child_env["PATH"] = prefix + (os.pathsep + value if value else "")
            else:
                child_env[name] = value
    return subprocess.run(list(command), env=child_env, **kwargs)
