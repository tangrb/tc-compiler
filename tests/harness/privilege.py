#!/usr/bin/env python3
"""Run permission-negative test children without root's DAC bypass."""

from __future__ import annotations

import os
import pwd
import subprocess
import sys
from pathlib import Path
from typing import Callable


def unprivileged_identity() -> tuple[int, int] | None:
    if os.geteuid() != 0:
        return None
    try:
        account = pwd.getpwnam("nobody")
    except KeyError as error:
        raise RuntimeError("root permission test requires a nobody account") from error
    return account.pw_uid, account.pw_gid


def _demote(identity: tuple[int, int]) -> Callable[[], None]:
    uid, gid = identity

    def apply() -> None:
        os.setgroups([])
        os.setgid(gid)
        os.setuid(uid)

    return apply


def run(command: list[str], *, cwd: Path, env: dict[str, str], timeout: int,
        stdout: int | None = subprocess.PIPE,
        stderr: int | None = subprocess.PIPE) -> subprocess.CompletedProcess:
    identity = unprivileged_identity()
    options = {}
    if identity is not None:
        options["preexec_fn"] = _demote(identity)
    return subprocess.run(command, cwd=cwd, env=env, stdout=stdout,
                          stderr=stderr, timeout=timeout, check=False, **options)


def chown_tree(path: Path, identity: tuple[int, int]) -> None:
    uid, gid = identity
    os.chown(path, uid, gid)
    for child in path.rglob("*"):
        os.chown(child, uid, gid, follow_symlinks=False)


def selftest() -> int:
    identity = unprivileged_identity()
    result = run([sys.executable, "-c", "import os; print(os.getuid())"],
                 cwd=Path(__file__).resolve().parents[2],
                 env=dict(os.environ), timeout=30)
    expected = identity[0] if identity is not None else os.getuid()
    if result.returncode != 0 or result.stdout.strip() != str(expected).encode():
        print(f"privilege selftest failed: rc={result.returncode} "
              f"stdout={result.stdout!r} stderr={result.stderr!r}", file=sys.stderr)
        return 1
    print("privilege selftest: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(selftest())
