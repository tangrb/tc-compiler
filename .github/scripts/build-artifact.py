#!/usr/bin/env python3
"""Pack and verify CI build artifacts while preserving executable modes."""

from __future__ import annotations

import argparse
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import shutil
import sys
import tarfile
import tempfile


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def pack(source: Path, output: Path, checksum: Path) -> None:
    source = source.resolve()
    output = output.resolve()
    checksum = checksum.resolve()
    if not source.is_dir():
        raise ValueError(f"build source is not a directory: {source}")
    output.parent.mkdir(parents=True, exist_ok=True)
    checksum.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(output, "w:gz") as archive:
        archive.add(source, arcname=source.name)
    checksum.write_text(f"{digest(output)}  {output.name}\n", encoding="ascii")


def unpack(archive_path: Path, checksum_path: Path, destination: Path) -> None:
    archive_path = archive_path.resolve()
    checksum_path = checksum_path.resolve()
    destination = destination.resolve()
    fields = checksum_path.read_text(encoding="ascii").split()
    if not fields or len(fields) != 2 or len(fields[0]) != 64:
        raise ValueError("invalid build artifact checksum file")
    if digest(archive_path) != fields[0]:
        raise ValueError("build artifact checksum mismatch")
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive_path, "r:gz") as archive:
        members = archive.getmembers()
        seen: set[str] = set()
        for member in members:
            relative = PurePosixPath(member.name)
            if relative.is_absolute() or ".." in relative.parts or not relative.parts:
                raise ValueError(f"unsafe build artifact path: {member.name!r}")
            normalized = relative.as_posix()
            if normalized in seen:
                raise ValueError(f"duplicate build artifact path: {member.name!r}")
            seen.add(normalized)
            if not (member.isfile() or member.isdir()):
                raise ValueError(f"unsupported build artifact member: {member.name!r}")
            target = destination.joinpath(*relative.parts).resolve()
            if target != destination and destination not in target.parents:
                raise ValueError(f"build artifact path escapes destination: {member.name!r}")
        for member in members:
            relative = PurePosixPath(member.name)
            target = destination.joinpath(*relative.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            source = archive.extractfile(member)
            if source is None:
                raise ValueError(f"cannot read build artifact member: {member.name!r}")
            with source, target.open("wb") as output:
                shutil.copyfileobj(source, output)
            os.chmod(target, member.mode & 0o777)


def selftest() -> None:
    root = Path.cwd() / ".tmp"
    root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="build-artifact-", dir=root) as temporary:
        work = Path(temporary)
        source = work / "build"
        source.mkdir()
        executable = source / "tool"
        executable.write_bytes(b"#!/bin/sh\nexit 0\n")
        executable.chmod(0o755)
        archive = work / "build.tar.gz"
        checksum = work / "build.tar.gz.sha256"
        pack(source, archive, checksum)
        destination = work / "destination"
        unpack(archive, checksum, destination)
        restored = destination / "build" / "tool"
        if restored.read_bytes() != executable.read_bytes() or \
                restored.stat().st_mode & 0o111 == 0:
            raise AssertionError("build artifact did not preserve content and executable mode")
        checksum.write_text("0" * 64 + "  build.tar.gz\n", encoding="ascii")
        try:
            unpack(archive, checksum, destination)
        except ValueError:
            pass
        else:
            raise AssertionError("build artifact accepted a checksum mismatch")
        malicious = work / "malicious.tar.gz"
        with tarfile.open(malicious, "w:gz") as output:
            member = tarfile.TarInfo("../escape")
            member.size = 1
            output.addfile(member, io.BytesIO(b"x"))
        malicious_checksum = work / "malicious.tar.gz.sha256"
        malicious_checksum.write_text(
            f"{digest(malicious)}  malicious.tar.gz\n", encoding="ascii")
        try:
            unpack(malicious, malicious_checksum, destination)
        except ValueError:
            pass
        else:
            raise AssertionError("build artifact accepted a path traversal member")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    pack_parser = subparsers.add_parser("pack")
    pack_parser.add_argument("--source", type=Path, required=True)
    pack_parser.add_argument("--output", type=Path, required=True)
    pack_parser.add_argument("--checksum", type=Path, required=True)
    unpack_parser = subparsers.add_parser("unpack")
    unpack_parser.add_argument("--archive", type=Path, required=True)
    unpack_parser.add_argument("--checksum", type=Path, required=True)
    unpack_parser.add_argument("--destination", type=Path, required=True)
    subparsers.add_parser("selftest")
    args = parser.parse_args(argv)
    try:
        if args.command == "pack":
            pack(args.source, args.output, args.checksum)
        elif args.command == "unpack":
            unpack(args.archive, args.checksum, args.destination)
        else:
            selftest()
    except (OSError, ValueError, tarfile.TarError) as exc:
        print(f"build-artifact: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
