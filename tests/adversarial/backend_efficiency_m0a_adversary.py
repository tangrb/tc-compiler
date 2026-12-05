#!/usr/bin/env python3
"""Negative checks for the 0.0.49 M0a evidence toolchain."""

from __future__ import annotations

import importlib.util
import json
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures/backend_efficiency"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


manifest = load("be_manifest", ROOT / "tests/tools/backend_efficiency_manifest.py")
perf = load("be_perf", ROOT / "tests/tools/backend_efficiency_perf.py")
report = load("be_report", ROOT / "tests/tools/backend_efficiency_report.py")

CHECKS = 0
FAILS: list[str] = []


def check(condition: bool, message: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        FAILS.append(message)


def rejects(label: str, callback) -> None:
    try:
        callback()
    except (manifest.ManifestError, perf.PerfError, report.ReportError):
        check(True, label)
    except Exception as exc:  # noqa: BLE001 - adversary reports unexpected failures
        check(False, f"{label}: unexpected {type(exc).__name__}: {exc}")
    else:
        check(False, f"{label}: mutation was accepted")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="tc-be-m0a-adv-") as temporary:
        root = Path(temporary)
        missing = root / "missing-source"
        shutil.copytree(FIXTURES, missing)
        (missing / "struct_fields/root.tc").unlink()
        rejects("manifest missing source", lambda: manifest.validate(missing / "manifest.json"))

        sidecar = root / "bad-sidecar"
        shutil.copytree(FIXTURES, sidecar)
        path = sidecar / "struct_fields/sidecar.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["case_id"] = "TC-BE-9999"
        path.write_text(json.dumps(payload), encoding="utf-8")
        rejects("manifest sidecar identity", lambda: manifest.validate(sidecar / "manifest.json"))

        traversal = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
        traversal["cases"][0]["subcases"][0]["source"] = "../outside.tc"
        rejects("manifest path traversal", lambda: manifest.validate_data(traversal))

        trace = root / "trace.log"
        trace.write_bytes(b"Trace 0: 0x80000000 [00000000/00000000/00000013/00000000]\n"
                          b"Trace 0: dropped-record\n")
        rejects("trace malformed record", lambda: perf.parse_trace(trace))

        truncated = root / "truncated.elf"
        truncated.write_bytes(b"\x7fELF")
        rejects("ELF truncated header", lambda: perf.elf_metrics(truncated))

        extended = root / "extended.elf"
        data = bytearray(perf.synthetic_elf(32))
        data[48:50] = b"\0\0"
        extended.write_bytes(data)
        rejects("ELF extended numbering", lambda: perf.elf_metrics(extended))

        base = json.loads((FIXTURES / "opt_report/report.json").read_text(encoding="utf-8"))
        unknown = dict(base)
        unknown["extra"] = 1
        rejects("report unknown field", lambda: report.validate_report(unknown))
        bad_mask = json.loads(json.dumps(base))
        bad_mask["functions"][0]["saved_mask"] = "0x1"
        rejects("report saved mask", lambda: report.validate_report(bad_mask))

    if FAILS:
        for failure in FAILS:
            print(f"FAIL: {failure}")
        return 1
    print(f"backend-efficiency M0a adversary: {CHECKS} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
