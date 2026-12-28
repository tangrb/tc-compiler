#!/usr/bin/env python3
"""Validate private frontend-memory statistics isolation and stage restoration."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import resource
import signal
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
                              "cli_arena_peak_bytes", "frontend_performance"},
            "statistics snapshot fields differ")
    require(snapshot["cli_arena_peak_bytes"] > 0, "statistics snapshot has zero arena peak")
    require(snapshot["stages"]["lex"]["peak"] > 0 and
            snapshot["stages"]["parse"]["peak"] > 0, "frontend stages were not recorded")
    victim = args.work_dir / "snapshot-victim.bin"
    victim.write_bytes(b"do-not-truncate")
    linked_output = args.work_dir / "snapshot-link.json"
    linked_output.unlink(missing_ok=True)
    linked_output.symlink_to(victim)
    env["TC_FRONTEND_MEMORY_STATS_OUT"] = str(linked_output)
    linked = run([str(tc_vm), "--static-only", str(source)], env)
    require(linked.returncode == 0, "statistics symlink-output invocation failed")
    require(victim.read_bytes() == b"do-not-truncate",
            "statistics snapshot followed a symlink and truncated its target")
    require(linked_output.is_file() and not linked_output.is_symlink(),
            "statistics snapshot did not atomically replace the symlink")
    json.loads(linked_output.read_text(encoding="utf-8"))
    alias_source = args.work_dir / "alias-source.tc"
    alias_source.write_bytes(source.read_bytes())
    env["TC_FRONTEND_MEMORY_STATS_OUT"] = str(alias_source)
    aliased = run([str(tc_vm), "--static-only", str(alias_source)], env)
    require(aliased.returncode == 2,
            f"statistics input alias was not rejected as usage: {aliased.returncode}")
    require(alias_source.read_bytes() == source.read_bytes(),
            "statistics snapshot replaced its source input")
    hardlink_output = args.work_dir / "alias-hardlink.tc"
    hardlink_output.unlink(missing_ok=True)
    os.link(alias_source, hardlink_output)
    env["TC_FRONTEND_MEMORY_STATS_OUT"] = str(hardlink_output)
    hardlinked = run([str(tc_vm), "--static-only", str(alias_source)], env)
    require(hardlinked.returncode == 2 and
            alias_source.read_bytes() == source.read_bytes(),
            "statistics snapshot input hardlink alias was not rejected")
    imported_lib = args.work_dir / "imported_lib.tc"
    imported_lib.write_text("#lib\n", encoding="utf-8")
    import_main = args.work_dir / "import_main.tc"
    import_main.write_text("#program\nimport imported_lib\n", encoding="utf-8")
    env["TC_FRONTEND_MEMORY_STATS_OUT"] = str(imported_lib)
    imported = run([str(tc_vm), "--static-only", str(import_main)], env)
    require(imported.returncode == 2 and
            imported_lib.read_text(encoding="utf-8") == "#lib\n",
            "statistics snapshot replaced an imported module")
    limited_output = args.work_dir / "limited.json"
    limited_output.write_bytes(b"previous-snapshot")

    def limit_file_size() -> None:
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (64, 64))

    env["TC_FRONTEND_MEMORY_STATS_OUT"] = str(limited_output)
    limited = subprocess.run(
        [str(tc_vm), "--static-only", str(source)], cwd=ROOT, env=env,
        stdin=subprocess.DEVNULL, capture_output=True, timeout=120, check=False,
        preexec_fn=limit_file_size)
    require(limited.returncode == 0, "file-size-limited statistics run failed")
    require(limited_output.read_bytes() == b"previous-snapshot",
            "failed statistics write truncated the previous snapshot")
    require(not list(args.work_dir.glob("limited.json.tmp.*")),
            "failed statistics write left a temporary snapshot")
    print(json.dumps({"stage_restore": True, "disabled_output": False,
                      "enabled_snapshot": True, "symlink_safe": True,
                      "input_alias_safe": True, "hardlink_alias_safe": True,
                      "import_alias_safe": True, "write_failure_atomic": True},
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (IsolationError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"frontend-memory statistics isolation: {exc}", file=sys.stderr)
        raise SystemExit(1)
