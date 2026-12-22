#!/usr/bin/env python3
"""Verify driver import preflight uses a bounded number of descriptors."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def run(tc_aot: Path, source: Path, output: Path | None, limit: int) -> subprocess.CompletedProcess:
    command = [str(tc_aot), "--static-only", str(source)] if output is None else [
        str(tc_aot), "--emit=asm", f"--output={output}", str(source)
    ]

    def child_setup() -> None:
        resource.setrlimit(resource.RLIMIT_NOFILE, (limit, limit))

    return subprocess.run(command, cwd=source.parent, stdin=subprocess.DEVNULL,
                          capture_output=True, preexec_fn=child_setup,
                          timeout=120, check=False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tc-aot", required=True, type=Path)
    args = parser.parse_args()
    tc_aot = args.tc_aot.resolve()
    require(tc_aot.is_file(), "tc-aot is missing")
    _, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    require(hard == resource.RLIM_INFINITY or hard >= 128,
            "RLIMIT_NOFILE hard limit is too low for the regression fixture")
    high_limit = 256 if hard == resource.RLIM_INFINITY else min(256, hard)
    low_limit = 64 if hard == resource.RLIM_INFINITY else min(64, hard)

    with tempfile.TemporaryDirectory(prefix="frontend-preflight-fd-", dir=ROOT / ".tmp") as tmp:
        root = Path(tmp)
        count = 96
        for index in range(count):
            (root / f"lib{index}.tc").write_text("#lib\n", encoding="utf-8")
        imports = "".join(f"import lib{index}\n" for index in range(count))
        diagnostic = root / "diagnostic.tc"
        diagnostic.write_text("#program\n" + imports +
                              "_ = writeln int32, missing\n", encoding="utf-8")
        valid = root / "valid.tc"
        valid.write_text("#program\n" + imports +
                         "_ = writeln int32, 1\n", encoding="utf-8")

        high_diag = run(tc_aot, diagnostic, None, high_limit)
        low_diag = run(tc_aot, diagnostic, None, low_limit)
        require((low_diag.returncode, low_diag.stdout, low_diag.stderr) ==
                (high_diag.returncode, high_diag.stdout, high_diag.stderr),
                "diagnostic preflight depends on RLIMIT_NOFILE")

        high_output = root / "high.s"
        low_output = root / "low.s"
        high_valid = run(tc_aot, valid, high_output, high_limit)
        low_valid = run(tc_aot, valid, low_output, low_limit)
        require(high_valid.returncode == 0 and low_valid.returncode == 0,
                "valid AOT preflight depends on RLIMIT_NOFILE")
        require(high_output.is_file() and low_output.is_file(),
                "valid AOT preflight did not publish output")
        require(high_output.read_bytes() == low_output.read_bytes(),
                "AOT output depends on RLIMIT_NOFILE")

        raw = root / "raw.tc"
        raw.write_text("#program\nunsafe then\n"
                       "    _ = asm.aarch64 then\n"
                       "    import victim\n"
                       "    end\nend\n", encoding="utf-8")
        raw_output = root / "victim.tc"
        raw_result = run(tc_aot, raw, raw_output, low_limit)
        require(raw_result.returncode == 0,
                f"raw asm import text was treated as a module import: "
                f"{raw_result.stderr.decode(errors='replace')}")
        require(raw_output.is_file(), "raw asm AOT output was not published")
        real_import_output = root / "lib0.tc"
        real_import = root / "real-import.tc"
        real_import.write_text("#program\r\nunsafe then\r\n"
                               "    _ = asm.aarch64 then\r\n"
                               "    import victim\r\n"
                               "    end /// raw end\r\n"
                               "end\r\nimport lib0\r\n", encoding="utf-8")
        real_import_result = run(tc_aot, real_import, real_import_output, low_limit)
        require(real_import_result.returncode == 2,
                "real import after a raw asm block was not protected")

        alias_source = root / "alias-main.tc"
        alias_source.write_text("#program\nimport lib0\n_ = writeln int32, 1\n",
                                encoding="utf-8")
        alias_fd = os.open(root / "lib0.tc", os.O_WRONLY | os.O_APPEND)
        try:
            alias_result = subprocess.run(
                [str(tc_aot), "--static-only", str(alias_source)], cwd=root,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=alias_fd,
                timeout=120, check=False)
        finally:
            os.close(alias_fd)
        require(alias_result.returncode == 2,
                "preflight accepted a stderr/import identity alias")
        require((root / "lib0.tc").read_text(encoding="utf-8") == "#lib\n",
                "preflight wrote diagnostics through an import alias")

    print("frontend-memory preflight fd: bounded descriptor probe passed")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"frontend-memory preflight fd: {error}", file=sys.stderr)
        raise SystemExit(1)
