#!/usr/bin/env python3
"""Shared fail-closed assertions for S11 artifact and determinism gates."""

from __future__ import annotations


def fail(message: str) -> None:
    raise RuntimeError(message)


def require_repeat(label: str, expected: bytes, actual: bytes) -> None:
    if expected != actual:
        fail(f"{label}: repeated artifact is not byte-identical")


def require_cross_root(label: str, expected: bytes, actual: bytes) -> None:
    if expected != actual:
        fail(f"{label}: cross-root artifact differs")


def require_distinct(label: str, release: bytes, checked: bytes) -> None:
    if release == checked:
        fail(f"{label}: checked artifact equals release")


def require_no_debug_sections(label: str, sections: dict) -> None:
    leaked = sorted(name for name in sections if name.startswith(".debug_"))
    if leaked:
        fail(f"{label}: debug sections leaked into a release artifact: {leaked}")
