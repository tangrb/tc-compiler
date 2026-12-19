#!/usr/bin/env python3
"""CLI contract test for tc / tc-vm / tc-aot.

The static front end is implemented.  `--syntax-only` (LEX/SYN), `--sem-only`
(through SEM) and `--static-only` (through CT and IR finalization) are partial
checks with exit 0, no output.  `tc-vm` executes a normal invocation on the
reference VM and reports the first `TC_RE_*` trap on stderr with
`error[RT]`; `tc-aot` emits target assembly on a normal invocation.
Capabilities outside this hosted platform instance (a different word size or
the bare-metal device policy) still fail explicitly with the
implementation-level "unavailable" status (70). Diagnostics exit 1 with the
stable diagnostic line. File/resource failures and unavailable capabilities
exit 70; internal contract violations and documented limits exit 71.
Implementation errors are never language diagnostics.
"""

from __future__ import annotations

import errno
import os
import pty
import select
import shlex
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FAILS = 0
DIAG_PREFIX = ": error["
TMP_ROOT = Path(__file__).resolve().parents[2] / ".tmp"


def test_environment() -> dict[str, str]:
    return {"LC_ALL": "C", "LANG": "C", "TZ": "UTC",
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "TMPDIR": str(TMP_ROOT)}


def check(cond: bool, msg: str) -> None:
    global FAILS
    if not cond:
        print(f"FAIL: {msg}")
        FAILS += 1


def run(tool: str, args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [tool, *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=20,
        env=test_environment(),
    )


def run_closed(tool: str, args: list[str], cwd: Path,
               descriptor: int) -> subprocess.CompletedProcess:
    command = "exec " + shlex.join([tool, *args]) + f" {descriptor}>&-"
    return subprocess.run(
        ["bash", "-c", command],
        cwd=cwd,
        capture_output=True,
        timeout=20,
        env=test_environment(),
    )



def run_on_pty(tool: str, args: list[str], cwd: Path) -> tuple[int, bytes]:
    master, slave = pty.openpty()
    process = subprocess.Popen(
        [tool, *args], cwd=cwd, stdin=slave, stdout=slave, stderr=slave,
        close_fds=True, env=test_environment())
    chunks: list[bytes] = []
    deadline = time.monotonic() + 20
    quiet_reads = 0
    try:
        # Keep the parent's slave descriptor open. On macOS the last close can
        # report EOF before all pending terminal output has been drained.
        while True:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"PTY command timed out: {tool} {args}")
            readable, _, _ = select.select([master], [], [], 0.05)
            if readable:
                try:
                    chunk = os.read(master, 4096)
                except OSError as error:
                    if error.errno == errno.EINTR:
                        continue
                    raise
                if chunk:
                    chunks.append(chunk)
                    quiet_reads = 0
                    continue
            if process.poll() is not None:
                quiet_reads += 1
                if quiet_reads >= 3:
                    break
            else:
                quiet_reads = 0
        process.wait(timeout=20)
    finally:
        os.close(slave)
        os.close(master)
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
    return process.returncode, b"".join(chunks)

def tree_snapshot(cwd: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(cwd)): path.read_bytes()
        for path in cwd.rglob("*") if path.is_file()
    }


def check_project_cli(tool: str, cwd: Path,
                      before: dict[str, bytes]) -> None:
    valid_projectless = [
        ["--test"],
        ["--test", "--test-timeout=0"],
        ["--test", "alpha", "--test-timeout=18446744073709551615", "beta"],
        ["--test", "--", "-alpha", "--", "--test"],
        ["--test", "-"],
        ["--test", "--test-timeout=000", "--", "--test-timeout=-1"],
    ]
    valid_init = [
        ["--init-project", "demo"],
        ["--init-project", "demo.name"],
        ["--init-project", " demo "],
        ["--init-project", "项目"],
        ["--init-project", "--", "-demo"],
        ["--init-project", "--", "--help"],
    ]
    invalid_usage = [
        [],
        ["--"],
        ["--", "--test"],
        ["--help", "extra"],
        ["--version", "extra"],
        ["--init-project"],
        ["--init-project", ""],
        ["--init-project", "."],
        ["--init-project", ".."],
        ["--init-project", "a/b"],
        ["--init-project", "a\\b"],
        ["--init-project", 'a"b'],
        ["--init-project", "\x01"],
        ["--init-project", "\x7f"],
        ["--init-project", "\u0085"],
        ["--init-project", "\u00ad"],
        ["--init-project", "\u200b"],
        ["--init-project", "\u2028"],
        ["--init-project", "\u2029"],
        ["--init-project", "\u2066"],
        ["--init-project", "\ufeff"],
        ["--init-project", "\U000e0001"],
        ["--init-project", "\U000e0020"],
        ["--init-project", "one", "two"],
        ["--init-project", "demo", "--test"],
        ["--test", "--init-project"],
        ["--test", "--help"],
        ["--test", "--version"],
        ["--test", "--bogus"],
        ["--test", "--test-timeout"],
        ["--test", "--test-timeout="],
        ["--test", "--test-timeout=-1"],
        ["--test", "--test-timeout=+1"],
        ["--test", "--test-timeout=1.0"],
        ["--test", "--test-timeout= 1"],
        ["--test", "--test-timeout=١"],
        ["--test", "--test-timeout=18446744073709551616"],
        ["--test", "--test-timeout=1", "--test-timeout=2"],
        ["--init-project", "demo", "--test-timeout=1"],
    ]
    for args in valid_projectless:
        result = run(tool, args, cwd)
        check(result.returncode == 2, f"tc {args!r} projectless exit {result.returncode}")
        check(result.stdout == "", f"tc {args!r} projectless stdout")
        check(result.stderr == "", f"tc {args!r} projectless stderr")
        check(tree_snapshot(cwd) == before,
              f"tc {args!r} must not change project files")
    for args in valid_init:
        with tempfile.TemporaryDirectory(prefix="tc-init-cli-", dir=TMP_ROOT) as init_tmp:
            init_cwd = Path(init_tmp)
            result = run(tool, args, init_cwd)
            check(result.returncode == 0,
                  f"tc {args!r} init exit {result.returncode}")
            check(result.stderr == "", f"tc {args!r} init stderr")
            check(result.stdout.startswith('initialized project "') and
                  result.stdout.endswith("next: tc --test\n"),
                  f"tc {args!r} init report")
            check((init_cwd / "tc.project").is_file() and
                  (init_cwd / "src/main.tc").is_file() and
                  (init_cwd / "tests/smoke/stdout.bin").read_bytes() == b"1\n",
                  f"tc {args!r} init files")
    for args in invalid_usage:
        result = run(tool, args, cwd)
        check(result.returncode == 2, f"tc {args!r} usage exit {result.returncode}")
        check(result.stdout == "", f"tc {args!r} usage stdout")
        expected_error = ("tc: invalid project name"
                          if len(args) == 2 and args[0] == "--init-project"
                          else "usage:")
        check(expected_error in result.stderr,
              f"tc {args!r} usage stderr")
        check(tree_snapshot(cwd) == before,
              f"tc {args!r} must not change project files")
    invalid_utf8 = [
        b"\x80",
        b"\xc0\x80",
        b"\xe0\x80\x80",
        b"\xed\xa0\x80",
        b"\xf0\x80\x80\x80",
        b"\xf4\x90\x80\x80",
        b"\xf5\x80\x80\x80",
        b"ok\xc3",
    ]
    for name in invalid_utf8:
        result = subprocess.run(
            [tool.encode(), b"--init-project", name],
            cwd=cwd,
            capture_output=True,
            timeout=20,
        )
        check(result.returncode == 2,
              f"tc invalid UTF-8 name {name!r} usage exit {result.returncode}")
        check(result.stdout == b"",
              f"tc invalid UTF-8 name {name!r} usage stdout")
        check(b"tc: invalid project name" in result.stderr,
              f"tc invalid UTF-8 name {name!r} usage stderr")
        check(tree_snapshot(cwd) == before,
              f"tc invalid UTF-8 name {name!r} must not change project files")


def main() -> int:
    if len(sys.argv) != 4:
        print("usage: cli_contract_test.py <tc-vm> <tc-aot> <tc>", file=sys.stderr)
        return 2
    tools = sys.argv[1:3]
    project_tool = sys.argv[3]
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="tc-cli-", dir=TMP_ROOT) as tmp:
        cwd = Path(tmp)
        source = cwd / "main.tc"
        source.write_text("#program\nvar x: int32 = copy int32, 1\n", encoding="utf-8")
        bad = cwd / "bad.tc"
        bad.write_text("#program\nvar x: int32 = 1 ;\n", encoding="utf-8")
        library = cwd / "library.tc"
        library.write_text("#lib\npublic const K: int32 = 9\n", encoding="utf-8")
        bad_library = cwd / "bad_library.tc"
        bad_library.write_text(
            "#lib\npublic const K: int32 = 1 ;\n", encoding="utf-8"
        )
        library_import = cwd / "library_import.tc"
        library_import.write_text(
            "#program\nimport library\n_ = writeln int32, library.K\n",
            encoding="utf-8",
        )
        run_source = cwd / "run_main.tc"
        run_source.write_text(
            "#program\n_ = writeln int32, 42\n", encoding="utf-8"
        )
        trap_source = cwd / "trap_main.tc"
        trap_source.write_text(
            "#program\n"
            "var z: int32 = copy int32, 0\n"
            "var x: int32 = div int32, 1, z\n",
            encoding="utf-8",
        )
        ct_source = cwd / "ct_main.tc"
        ct_source.write_text(
            "#lib\n"
            "public const BAD: int32 = div int32, 1, 0\n",
            encoding="utf-8",
        )
        ct_root = cwd / "ct_root.tc"
        ct_root.write_text("#program\nimport ct_main\n", encoding="utf-8")
        missing = cwd / "missing.tc"
        invalid_utf8 = cwd / "invalid_utf8.tc"
        invalid_utf8.write_bytes(b"#program\n/// ab \xc3\xa9 \xff\n")
        malformed_utf8 = [
            (b"#program\n/// ab \x80\n", 16),
            (b"#program\n/// ab \xe0\x80\x80\n", 17),
            (b"#program\n/// ab \xc3\x28\n", 17),
            (b"#program\n/// ab \xe2\x82", 18),
        ]
        imported_utf8 = cwd / "imported_utf8"
        imported_utf8.mkdir()
        (imported_utf8 / "root.tc").write_text(
            "#program\nimport lib\n", encoding="utf-8"
        )
        (imported_utf8 / "lib.tc").write_bytes(b"#lib\n/// ab \xff\n")
        pipe_source = cwd / "pipe_main.tc"
        pipe_source.write_text(
            "#program\n"
            + "_ = writeln int64, 123456789012345\n" * 5000,
            encoding="utf-8",
        )

        project_cwd = cwd / "project"
        project_cwd.mkdir()
        (project_cwd / "keep.bin").write_bytes(b"unchanged\x00payload")
        project_before = tree_snapshot(project_cwd)
        check_project_cli(project_tool, project_cwd, project_before)
        result = run(project_tool, ["--help"], project_cwd)
        check(result.returncode == 0, "tc --help exit 0")
        check("--init-project" in result.stdout and "--test" in result.stdout,
              "tc --help documents project operations")
        check(result.stderr == "", "tc --help stderr empty")
        result = run(project_tool, ["--version"], project_cwd)
        check(result.returncode == 0, "tc --version exit 0")
        check(result.stdout == "tc 0.0.51 (language 0.0.50; project tool)\n",
              "tc exact dual-version output")
        check(result.stderr == "", "tc --version stderr empty")
        code, terminal = run_on_pty(project_tool, ["--help"], project_cwd)
        check(code == 0 and b"usage:" in terminal,
              f"tc --help works on a pty: exit={code}; output={terminal!r}")
        with ThreadPoolExecutor(max_workers=8) as pool:
            pty_results = list(pool.map(
                lambda _: run_on_pty(project_tool, ["--help"], project_cwd),
                range(64)))
        pty_failures = [
            (index, code, len(output))
            for index, (code, output) in enumerate(pty_results)
            if code != 0 or b"usage:" not in output
        ]
        check(not pty_failures,
              f"concurrent tc --help on a pty: failures={pty_failures[:3]}")
        unreadable = cwd / "unreadable-project"
        (unreadable / "tests").mkdir(parents=True)
        (unreadable / "tests").chmod(0)
        try:
            code, terminal = run_on_pty(project_tool, ["--help"], unreadable)
        finally:
            (unreadable / "tests").chmod(0o755)
        check(code == 0 and b"usage:" in terminal,
              "tc --help survives an unreadable test tree on a pty: "
              f"exit={code}; output={terminal!r}")
        code, terminal = run_on_pty(
            tools[0], [str(run_source)], project_cwd)
        check(code == 0 and b"42" in terminal,
              f"tc-vm runs on a pty: exit={code}; output={terminal!r}")
        for args in (["--help"], ["--version"]):
            result = run_closed(project_tool, args, project_cwd, 1)
            check(result.returncode == 70,
                  f"tc {args!r} closed stdout exit {result.returncode}")
            check(result.stderr == b"",
                  f"tc {args!r} closed stdout must not write stderr")
        for args in ([], ["--test"]):
            result = run_closed(project_tool, args, project_cwd, 2)
            check(result.returncode == 70,
                  f"tc {args!r} closed stderr exit {result.returncode}")
            check(result.stdout == b"",
                  f"tc {args!r} closed stderr must not write stdout")
        with tempfile.TemporaryDirectory(
                prefix="tc-init-closed-stderr-", dir=TMP_ROOT) as init_tmp:
            init_cwd = Path(init_tmp)
            result = run_closed(project_tool, ["--init-project", "demo"],
                                init_cwd, 2)
            check(result.returncode == 0 and
                  result.stdout.startswith(b'initialized project "demo"'),
                  "tc init with closed stderr succeeds")
            check((init_cwd / "tc.project").is_file(),
                  "tc init with closed stderr commits files")
        with tempfile.TemporaryDirectory(
                prefix="tc-init-closed-stdout-", dir=TMP_ROOT) as init_tmp:
            init_cwd = Path(init_tmp)
            result = run_closed(project_tool, ["--init-project", "demo"],
                                init_cwd, 1)
            check(result.returncode == 70,
                  "tc init with closed stdout exits 70")
            check((init_cwd / "tc.project").is_file(),
                  "tc init report failure keeps committed files")
        check(tree_snapshot(project_cwd) == project_before,
              "closed-descriptor non-init project commands must not change files")

        with tempfile.TemporaryDirectory(
                prefix="tc-cli-usage-alias-", dir=TMP_ROOT) as alias_tmp:
            project = Path(alias_tmp)
            (project / "src").mkdir()
            (project / "tests/smoke").mkdir(parents=True)
            (project / "inc").mkdir()
            alias_manifest = project / "tc.project"
            alias_manifest.write_text('tc-project 1\nname = "demo"\n'
                                      'entry = "src/main.tc"\ninclude = "inc"\n')
            alias_source = project / "src/main.tc"
            alias_source.write_text("#program\n_ = writeln int32, 1\n")
            alias_test_source = project / "tests/smoke/main.tc"
            alias_test_source.write_text("#program\nimport lib\n"
                                         "_ = writeln int32, 1\n")
            alias_imported = project / "inc/lib.tc"
            alias_imported.write_text("#lib\npublic func f() int32 then\n"
                                      "    _ = return 1\nend\n")
            alias_link = project / "tests/a/sub"
            alias_link.mkdir(parents=True)
            alias_link_source = alias_link / "main.tc"
            alias_link_source.write_text("#program\nimport helper\n"
                                         "_ = writeln int32, helper.K\n")
            alias_link_sidecar = alias_link / "stdout.bin"
            alias_link_sidecar.write_bytes(b"1\n")
            alias_link_imported = alias_link / "helper.tc"
            alias_link_imported.write_text("#lib\npublic const K: int32 = 1\n")
            (project / "tests/link").symlink_to("a/sub", target_is_directory=True)
            linked = run(project_tool, ["--test", "link"], project)
            check(linked.returncode == 0 and
                  linked.stdout.endswith("ok   tests/link\n1 passed, 0 failed\n"),
                  f"tc --test accepts beneath test symlink: {linked!r}")
            init_target = project / ".gitignore"
            init_target.write_bytes(b"keep\n")
            init_source = project / "demo/src/main.tc"
            init_source.parent.mkdir(parents=True)
            init_source.write_bytes(b"#program\n_ = writeln int32, 1\n")
            for target, args in (
                    (alias_manifest, ["--test", "--bogus"]),
                    (alias_source, ["--test", "--bogus"]),
                    (alias_test_source, ["--test", "--bogus"]),
                    (alias_imported, ["--test", "--bogus"]),
                    (alias_link_source, ["--test", "--bogus"]),
                    (alias_link_sidecar, ["--test", "--bogus"]),
                    (alias_link_imported, ["--test", "--bogus"]),
                    (alias_manifest, ["--init-project", "demo", "extra"]),
                    (init_target, ["--init-project", "demo", "extra"]),
                    (init_source, ["--init-project", "demo", "extra"])):
                original = target.read_bytes()
                with target.open("r+b") as shared:
                    result = subprocess.run(
                        [project_tool, *args], cwd=project,
                        stdout=subprocess.PIPE, stderr=shared,
                        timeout=20, check=False, env=test_environment())
                check(result.returncode == 2,
                      f"tc {args!r} stderr alias {target.name} exits 2")
                check(result.stdout == b"" and result.stderr is None,
                      f"tc {args!r} stderr alias {target.name} is silent")
                check(target.read_bytes() == original,
                      f"tc {args!r} stderr alias {target.name} preserves input")

            for target in (alias_manifest, alias_source, alias_test_source,
                           alias_imported, alias_link_source, alias_link_sidecar,
                           alias_link_imported):
                for args in (["--help"], ["--version"]):
                    original = target.read_bytes()
                    with target.open("r+b") as shared:
                        result = subprocess.run(
                            [project_tool, *args], cwd=project,
                            stdout=shared, stderr=subprocess.PIPE,
                            timeout=20, check=False, env=test_environment())
                    check(result.returncode == 2,
                          f"tc {args!r} stdout alias {target.name} exits 2")
                    check(result.stderr == b"",
                          f"tc {args!r} stdout alias {target.name} is silent")
                    check(target.read_bytes() == original,
                          f"tc {args!r} stdout alias {target.name} preserves input")

            hardlink_project = Path(alias_tmp) / "hardlink"
            (hardlink_project / "d1").mkdir(parents=True)
            (hardlink_project / "d2").mkdir()
            (hardlink_project / "tests/case").mkdir(parents=True)
            (hardlink_project / "tc.project").write_text(
                'tc-project 1\nname = "hardlink"\nentry = "main.tc"\n'
                'include = "d1"\ninclude = "d2"\n')
            hardlink_source = ("#program\nimport a\nimport b\n"
                               "_ = writeln int32, a.K + b.K\n")
            (hardlink_project / "main.tc").write_text(hardlink_source)
            (hardlink_project / "tests/case/main.tc").write_text(hardlink_source)
            module = ("#lib\nimport helper\n"
                      "public const K: int32 = helper.K\n")
            (hardlink_project / "d1/a.tc").write_text(module)
            os.link(hardlink_project / "d1/a.tc",
                    hardlink_project / "d2/b.tc")
            (hardlink_project / "d1/helper.tc").write_text(
                "#lib\npublic const K: int32 = 1\n")
            second_helper = hardlink_project / "d2/helper.tc"
            second_helper.write_text("#lib\npublic const K: int32 = 2\n")
            for target in (hardlink_project / "d1/helper.tc", second_helper):
                original = target.read_bytes()
                with target.open("r+b") as shared:
                    result = subprocess.run(
                        [project_tool, "--help"], cwd=hardlink_project,
                        stdout=shared, stderr=subprocess.PIPE,
                        timeout=20, check=False, env=test_environment())
                check(result.returncode == 2 and result.stderr == b"" and
                      target.read_bytes() == original,
                      f"tc help hardlink import alias {target.parent.name} "
                      "is rejected")
                with target.open("r+b") as shared:
                    result = subprocess.run(
                        [project_tool, "--test", "--bogus"],
                        cwd=hardlink_project, stdout=subprocess.PIPE,
                        stderr=shared, timeout=20, check=False,
                        env=test_environment())
                check(result.returncode == 2 and result.stdout == b"" and
                      target.read_bytes() == original,
                      f"tc usage hardlink import alias {target.parent.name} "
                      "is rejected")

        versions = {
            "tc-vm": "tc-vm 0.0.51 (language 0.0.50; reference VM)\n",
            "tc-aot": "tc-aot 0.0.51 (language 0.0.50; native AOT)\n",
        }
        for tool in tools:
            name = Path(tool).name
            r = run(tool, ["--help"], cwd)
            check(r.returncode == 0, f"{name} --help exit {r.returncode}")
            check("usage:" in r.stdout, f"{name} --help stdout")
            check("--syntax-only" in r.stdout, f"{name} --help documents --syntax-only")
            check(r.stderr == "", f"{name} --help stderr must be empty")

            r = run(tool, ["--version"], cwd)
            check(r.returncode == 0, f"{name} --version exit {r.returncode}")
            check(r.stdout == versions[name], f"{name} exact dual-version output")
            check(r.stderr == "", f"{name} --version stderr empty")

            for args in (["--help"], ["--version"]):
                closed = run_closed(tool, args, cwd, 1)
                check(closed.returncode == 70,
                      f"{name} {args!r} closed stdout exit "
                      f"{closed.returncode}")
                check(closed.stderr == b"",
                      f"{name} {args!r} closed stdout stderr empty")
            for args in ([], ["--bogus", str(source)], [str(bad)],
                         [str(missing)]):
                closed = run_closed(tool, args, cwd, 2)
                check(closed.returncode == 70,
                      f"{name} {args!r} closed stderr exit "
                      f"{closed.returncode}")
                check(closed.stdout == b"",
                      f"{name} {args!r} closed stderr stdout empty")
            if name == "tc-aot":
                closed = run_closed(tool, [str(source)], cwd, 1)
                check(closed.returncode == 70,
                      f"{name} closed assembly stdout exit "
                      f"{closed.returncode}")
                for emit in ("asm", "obj"):
                    for alias in ("/dev/stdout", "/dev/fd/1"):
                        closed = run_closed(
                            tool,
                            [f"--emit={emit}", f"--output={alias}", str(source)],
                            cwd,
                            1,
                        )
                        check(
                            closed.returncode == 70,
                            f"{name} closed fd1 {emit} output {alias} exit "
                            f"{closed.returncode}",
                        )
                        check(
                            closed.stdout == b"",
                            f"{name} closed fd1 {emit} output {alias} stdout empty",
                        )

            r = run(tool, [], cwd)
            check(r.returncode == 2, f"{name} missing source exit {r.returncode}")
            check("usage:" in r.stderr, f"{name} missing source usage")

            r = run(tool, ["--bogus", str(source)], cwd)
            check(r.returncode == 2, f"{name} unknown option exit {r.returncode}")

            r = run(tool, ["--profile=bogus", str(source)], cwd)
            check(r.returncode == 2, f"{name} unknown profile exit {r.returncode}")

            r = run(tool, ["--opt=O1", str(source)], cwd)
            check(r.returncode == 2, f"{name} invalid opt exit {r.returncode}")

            for extra in ([], ["--checked"], ["--opt=O2"], ["--profile=aarch64-baremetal"]):
                r = run(tool, [*extra, str(source)], cwd)
                if name == "tc-vm":
                    check(
                        r.returncode == 0,
                        f"{name} {' '.join(extra) or 'default'} run exit {r.returncode}",
                    )
                    check(
                        r.stdout == "" and r.stderr == "",
                        f"{name} {' '.join(extra) or 'default'} silent success",
                    )
                elif extra == ["--profile=aarch64-baremetal"]:
                    check(
                        r.returncode == 0,
                        f"{name} {' '.join(extra)} emit exit {r.returncode}",
                    )
                    check(
                        "tc_main:" in r.stdout,
                        f"{name} {' '.join(extra)} bare-metal assembly",
                    )
                else:
                    check(
                        r.returncode == 0,
                        f"{name} {' '.join(extra) or 'default'} emit exit {r.returncode}",
                    )
                    check(
                        "tc_main:" in r.stdout,
                        f"{name} {' '.join(extra) or 'default'} assembly on stdout",
                    )
                    check(r.stderr == "", f"{name} {' '.join(extra) or 'default'} stderr empty")

            r = run(tool, [str(run_source)], cwd)
            if name == "tc-vm":
                check(r.returncode == 0, f"{name} run stdout exit {r.returncode}")
                check(r.stdout == "42\n", f"{name} run stdout bytes {r.stdout!r}")
                check(r.stderr == "", f"{name} run stderr empty")
            else:
                check(r.returncode == 0, f"{name} run emit exit {r.returncode}")
                check("tc_main:" in r.stdout, f"{name} run assembly stdout")
                check(r.stderr == "", f"{name} run stderr empty")

            for extra in ([], ["--sem-only"], ["--static-only"],
                          ["--syntax-only"]):
                r = run(tool, [*extra, str(invalid_utf8)], cwd)
                label = " ".join(extra) or "default"
                check(
                    r.returncode == 1,
                    f"{name} invalid UTF-8 {label} exit {r.returncode}",
                )
                check(
                    "TC_CE_SYNTAX" in r.stderr
                    and "error[LEX]" in r.stderr
                    and r.stderr.count("invalid byte offset 19") == 1,
                    f"{name} invalid UTF-8 {label} byte-offset note",
                )

            for index, (malformed, offset) in enumerate(malformed_utf8):
                malformed_path = cwd / f"malformed_utf8_{index}.tc"
                malformed_path.write_bytes(malformed)
                for extra in ([], ["--sem-only"], ["--static-only"],
                              ["--syntax-only"]):
                    r = run(tool, [*extra, str(malformed_path)], cwd)
                    label = " ".join(extra) or "default"
                    check(
                        r.returncode == 1
                        and "TC_CE_SYNTAX" in r.stderr
                        and r.stderr.count(
                            f"invalid byte offset {offset}"
                        ) == 1,
                        f"{name} malformed UTF-8 {index} {label} offset "
                        f"{offset}",
                    )

            for extra in ([], ["--sem-only"], ["--static-only"]):
                r = run(
                    tool,
                    [
                        *extra,
                        f"--include={imported_utf8}",
                        str(imported_utf8 / "root.tc"),
                    ],
                    cwd,
                )
                label = " ".join(extra) or "default"
                check(
                    r.returncode == 1
                    and "TC_CE_SYNTAX" in r.stderr
                    and r.stderr.count("invalid byte offset 12") == 1
                    and "lib.tc" in r.stderr,
                    f"{name} imported UTF-8 {label} offset note",
                )

            if name == "tc-vm":
                broken_pipe = subprocess.run(
                    [
                        "bash",
                        "-o",
                        "pipefail",
                        "-c",
                        f"{shlex.quote(str(Path(tool).resolve()))} "
                        f"{shlex.quote(str(pipe_source))} | head -c 1 "
                        ">/dev/null",
                    ],
                    cwd=cwd,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    env=test_environment(),
                )
                check(
                    broken_pipe.returncode == 1
                    and "TC_RE_IO" in broken_pipe.stderr,
                    f"{name} broken pipe reports TC_RE_IO",
                )
                closed = subprocess.run(
                    [
                        "bash",
                        "-c",
                        f"{shlex.quote(str(Path(tool).resolve()))} "
                        f"{shlex.quote(str(run_source))} >&-",
                    ],
                    cwd=cwd,
                    capture_output=True,
                    text=True,
                    timeout=20,
                    env=test_environment(),
                )
                check(
                    closed.returncode == 1
                    and closed.stdout == ""
                    and "TC_RE_IO" in closed.stderr,
                    f"{name} closed stdout reports TC_RE_IO",
                )

            r = run(tool, [str(trap_source)], cwd)
            if name == "tc-vm":
                check(r.returncode == 1, f"{name} trap exit {r.returncode}")
                check(r.stdout == "", f"{name} trap stdout empty")
                check(
                    r.stderr.count("error[RT]") == 1
                    and "TC_RE_DIV_ZERO" in r.stderr,
                    f"{name} trap stderr contract",
                )
            else:
                check(r.returncode == 0, f"{name} trap emit exit {r.returncode}")
                check("tc_main:" in r.stdout, f"{name} trap assembly stdout")
                check(r.stderr == "", f"{name} trap stderr empty")

            r = run(tool, ["--syntax-only", str(source)], cwd)
            check(r.returncode == 0, f"{name} --syntax-only exit {r.returncode}")
            check(r.stdout == "", f"{name} --syntax-only stdout empty")
            check(r.stderr == "", f"{name} --syntax-only stderr empty")

            r = run(tool, ["--sem-only", str(source)], cwd)
            check(r.returncode == 0, f"{name} --sem-only exit {r.returncode}")
            check(r.stdout == "", f"{name} --sem-only stdout empty")
            check(r.stderr == "", f"{name} --sem-only stderr empty")

            r = run(tool, ["--static-only", str(source)], cwd)
            check(r.returncode == 0, f"{name} --static-only exit {r.returncode}")
            check(r.stdout == "", f"{name} --static-only stdout empty")
            check(r.stderr == "", f"{name} --static-only stderr empty")

            # --static-only includes CT and IR finalization; a CT failure is a
            # stable CT diagnostic, while --sem-only stops before CT.
            r = run(tool, ["--static-only", str(ct_root)], cwd)
            check(
                r.returncode == 1,
                f"{name} --static-only CT failure exit {r.returncode}",
            )
            check(
                "TC_CE_CONST_DIV_ZERO" in r.stderr and "error[CT]" in r.stderr,
                f"{name} --static-only CT failure diagnostic",
            )
            r = run(tool, ["--sem-only", str(ct_root)], cwd)
            check(
                r.returncode == 0,
                f"{name} --sem-only partial pass exit {r.returncode}",
            )

            r = run(tool, ["--syntax-only", str(bad)], cwd)
            check(r.returncode == 1, f"{name} --syntax-only bad exit {r.returncode}")
            check(r.stdout == "", f"{name} --syntax-only bad stdout empty")
            check(
                r.stderr.count(DIAG_PREFIX) == 1,
                f"{name} --syntax-only bad exactly-one diagnostic",
            )
            check("TC_CE_SYNTAX" in r.stderr, f"{name} --syntax-only bad code")
            check("error[LEX]" in r.stderr, f"{name} --syntax-only bad stage")

            for extra in ([], ["--sem-only"], ["--static-only"]):
                r = run(tool, [*extra, str(library)], cwd)
                mode = " ".join(extra) or "default"
                check(
                    r.returncode == 2 and r.stdout == "" and
                    "root module must be #program" in r.stderr and
                    DIAG_PREFIX not in r.stderr,
                    f"{name} valid root #lib {mode} is usage without "
                    f"language diagnostics: {r.returncode} {r.stderr!r}",
                )
            r = run(tool, ["--syntax-only", str(library)], cwd)
            check(
                r.returncode == 0 and r.stdout == "" and r.stderr == "",
                f"{name} --syntax-only accepts library grammar without "
                f"claiming a valid program: {r.returncode} {r.stderr!r}",
            )

            for extra in ([], ["--sem-only"], ["--static-only"]):
                r = run(tool, [*extra, str(bad_library)], cwd)
                mode = " ".join(extra) or "default"
                check(
                    r.returncode == 2 and r.stdout == "" and
                    "root module must be #program" in r.stderr and
                    DIAG_PREFIX not in r.stderr,
                    f"{name} invalid root #lib {mode} applies root usage "
                    f"priority: {r.returncode} {r.stderr!r}",
                )
            r = run(tool, ["--syntax-only", str(bad_library)], cwd)
            check(
                r.returncode == 1 and r.stdout == "" and
                "error[LEX]: TC_CE_SYNTAX" in r.stderr and
                "root module must be #program" not in r.stderr,
                f"{name} --syntax-only invalid root #lib preserves LEX/SYN "
                f"priority: {r.returncode} {r.stderr!r}",
            )

            for label, raw in (
                    ("library-eof", b"#lib"),
                    ("library-comment-eof", b"#lib///x"),
                    ("library-continuation-eof", b"#lib\\\n"),
                    ("library-continuation-crlf-eof", b"#lib\\\r\n")):
                incomplete_mode = cwd / f"{label}.tc"
                incomplete_mode.write_bytes(raw)
                for extra in ([], ["--sem-only"], ["--static-only"],
                              ["--syntax-only"]):
                    r = run(tool, [*extra, str(incomplete_mode)], cwd)
                    mode = " ".join(extra) or "default"
                    check(
                        r.returncode == 1 and r.stdout == "" and
                        "error[SYN]: TC_CE_SYNTAX" in r.stderr and
                        "root module must be #program" not in r.stderr,
                        f"{name} unterminated {label} {mode} preserves SYN "
                        f"priority: {r.returncode} {r.stderr!r}")

            for label, raw in (
                    ("comment-nul", b"///\x00\n#lib\n"),
                    ("comment-invalid-utf8", b"///\xff\n#lib\n")):
                invalid_comment = cwd / f"{label}.tc"
                invalid_comment.write_bytes(raw)
                for extra in ([], ["--sem-only"], ["--static-only"],
                              ["--syntax-only"]):
                    r = run(tool, [*extra, str(invalid_comment)], cwd)
                    mode = " ".join(extra) or "default"
                    check(
                        r.returncode == 1 and r.stdout == "" and
                        "error[LEX]: TC_CE_SYNTAX" in r.stderr and
                        "root module must be #program" not in r.stderr,
                        f"{name} pre-mode {label} {mode} preserves lexical "
                        f"priority: {r.returncode} {r.stderr!r}")

            r = run(tool, ["--static-only", str(library_import)], cwd)
            check(r.returncode == 0 and r.stdout == "" and r.stderr == "",
                  f"{name} imported #lib remains valid: {r.returncode} {r.stderr!r}")
            r = run(tool, [str(library_import)], cwd)
            if name == "tc-vm":
                check(r.returncode == 0 and r.stdout == "9\n" and r.stderr == "",
                      f"{name} executes a valid imported library: "
                      f"{r.returncode} {r.stdout!r} {r.stderr!r}")
            else:
                check(r.returncode == 0 and "tc_main:" in r.stdout and
                      r.stderr == "",
                      f"{name} emits a valid imported library: "
                      f"{r.returncode} {r.stderr!r}")

            r = run(tool, [str(bad)], cwd)
            check(r.returncode == 1, f"{name} default bad exit {r.returncode}")
            check(r.stdout == "", f"{name} default bad stdout empty")
            check(
                r.stderr.count(DIAG_PREFIX) == 1,
                f"{name} default bad exactly-one diagnostic",
            )

            r = run(tool, [str(missing)], cwd)
            check(r.returncode == 70, f"{name} missing file exit {r.returncode}")
            check("tc_error_io" in r.stderr, f"{name} missing file impl error")
            check("error[" not in r.stderr, f"{name} missing file is not a language diagnostic")

            if name == "tc-aot":
                result = run(
                    tool,
                    ["--emit=asm", f"--output={cwd / 'missing-parent' / 'out.s'}", str(source)],
                    cwd,
                )
                check(result.returncode == 70, f"{name} output IO exit {result.returncode}")
                check("tc_error_io" in result.stderr, f"{name} output IO error channel")
                check("error[" not in result.stderr, f"{name} output IO is not a diagnostic")

            first = run(tool, ["--syntax-only", str(source)], cwd)
            second = run(tool, ["--syntax-only", str(source)], cwd)
            check(
                (first.returncode, first.stdout, first.stderr)
                == (second.returncode, second.stdout, second.stderr),
                f"{name} repeated run deterministic",
            )
    if FAILS:
        print(f"cli contract: {FAILS} failure(s)")
        return 1
    print("cli contract: all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
