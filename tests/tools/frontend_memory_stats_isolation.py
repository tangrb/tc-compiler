#!/usr/bin/env python3
"""Validate private frontend-memory statistics isolation and stage restoration."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "tests/fixtures/frontend_memory/manifest.json"


class IsolationError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise IsolationError(message)


def run(command: list[str], env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=ROOT, env=env, text=True,
                          capture_output=True, timeout=120, check=False)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--fixture", default="FM-00",
                        choices=("FM-00", "FM-14", "FM-15", "FM-SMALL"))
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--work-dir", type=Path, default=ROOT / ".tmp/frontend_memory/isolation")
    args = parser.parse_args(argv)
    probe = args.build_dir / "tests/tc_frontend_memory_probe"
    tc_vm = args.build_dir / "src/driver/tc-vm"
    require(probe.is_file() and tc_vm.is_file(), "statistics build products are missing")
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    fixture = next((item for item in manifest["fixtures"] if item["id"] == args.fixture), None)
    require(fixture is not None, "unknown fixture")
    source = ROOT / ".tmp/frontend_memory" / fixture["path"]
    require(source.is_file(), "fixture is not materialized")
    args.work_dir.mkdir(parents=True, exist_ok=True)

    env = dict(os.environ)
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC"})
    env.pop("TC_FRONTEND_MEMORY_STATS_OUT", None)
    restored = run([str(probe), "stage-restore", str(source)], env)
    require(restored.returncode == 0, f"stage-restore probe failed: {restored.stderr}")
    payload = json.loads(restored.stdout)
    require(payload["status"] == 0 and payload["impl"] == 0 and
            payload["has_diag"] is False, "stage-restore probe did not accept fixture")
    require(payload["driver_requested"] > 0 and payload["lex_requested"] > 0,
            "preflight stage was not restored")

    disabled_path = args.work_dir / "disabled.json"
    disabled_path.unlink(missing_ok=True)
    before_disabled = set(args.work_dir.iterdir())
    env["TC_FRONTEND_MEMORY_STATS_OUT"] = ""
    disabled = run([str(tc_vm), "--static-only", str(source)], env)
    require(disabled.returncode == 0, "statistics-disabled invocation failed")
    require(set(args.work_dir.iterdir()) == before_disabled,
            "empty statistics path created output")

    enabled_path = args.work_dir / "enabled.json"
    enabled_path.unlink(missing_ok=True)
    env["TC_FRONTEND_MEMORY_STATS_OUT"] = str(enabled_path)
    enabled = run([str(tc_vm), "--static-only", str(source)], env)
    require(enabled.returncode == 0, "statistics-enabled invocation failed")
    require(enabled_path.is_file(), "statistics snapshot was not written")
    snapshot = json.loads(enabled_path.read_text(encoding="utf-8"))
    require(set(snapshot) == {"stages", "driver_preflight", "vectors", "sem_di",
                              "cli_arena_peak_bytes"}, "statistics snapshot fields differ")
    require(snapshot["cli_arena_peak_bytes"] > 0, "statistics snapshot has zero arena peak")
    require(snapshot["stages"]["lex"]["peak"] > 0 and
            snapshot["stages"]["parse"]["peak"] > 0, "frontend stages were not recorded")
    print(json.dumps({"stage_restore": True, "disabled_output": False,
                      "enabled_snapshot": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (IsolationError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"frontend-memory statistics isolation: {exc}", file=sys.stderr)
        raise SystemExit(1)
