#!/usr/bin/env python3
"""Contract checks for the deterministic tc-reduce front end."""

from __future__ import annotations

import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

CHECKS = 0
FAILS = 0


def check(condition: bool, message: str) -> None:
    global CHECKS, FAILS
    CHECKS += 1
    if not condition:
        FAILS += 1
        print(f"FAIL: {message}")


def run(reducer: str, args: list[str], cwd: Path, **kwargs: object) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC"})
    return subprocess.run([reducer, *args], cwd=cwd, env=env, capture_output=True,
                          timeout=30, check=False, **kwargs)


def write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def main() -> int:
    if len(sys.argv) != 4:
        print(f"usage: {sys.argv[0]} TC_REDUCE TC_VM TC_AOT", file=sys.stderr)
        return 2
    reducer, vm, aot = sys.argv[1:]
    with tempfile.TemporaryDirectory(prefix="tc-reduce-test-") as temporary:
        root = Path(temporary)
        write(root / "unused.tc", b"#lib\n")
        seed = root / "seed.tc"
        original = (b"#program\n"
                    b"import unused\n"
                    b"const BAD: int32 = div int32, 1, 0\n"
                    b"_ = writeln int32, 12345\n")
        write(seed, original)
        result = run(reducer, [str(seed), "--", vm, "--static-only", "{}"], root)
        check(result.returncode == 0, f"basic reduction exits 0, got {result.returncode}")
        check(result.stdout == b"#program\nconst BAD: int32 = div int32, 1, 0\n",
              "basic reduction removes unrelated lines deterministically")
        check(seed.read_bytes() == original, "default reduction leaves source unchanged")
        check(not list(root.glob("tc_reduce_*.tc")), "candidate files are cleaned up")

        oversized = root / "oversized.tc"
        write(oversized, b"#" * (4 * 1024 * 1024 + 1))
        result = run(reducer, [str(oversized), "--", vm, "--static-only", "{}"], root)
        check(result.returncode == 71 and result.stdout == b"",
              "oversized source exits 71 without running the tool")

        second = run(reducer, [str(seed), "--", vm, "--static-only"], root)
        check(second.returncode == 0 and second.stdout ==
              b"#program\nconst BAD: int32 = div int32, 1, 0\n",
              "missing placeholder appends the candidate and is deterministic")

        output = root / "reduced.tc"
        result = run(reducer, [str(seed), f"--output={output}", "--", vm,
                               "--static-only", "{}"], root)
        check(result.returncode == 0, "explicit output reduction exits 0")
        check(result.stdout == b"", "explicit output suppresses default stdout")
        check(output.read_bytes() == b"#program\nconst BAD: int32 = div int32, 1, 0\n",
              "explicit output receives the reduced source")
        check(not list(root.glob(".tc-reduce-result-*.tmp")),
              "result temporary files are cleaned up")

        clean = root / "clean.tc"
        write(clean, b"#program\n_ = writeln int32, 1\n")
        result = run(reducer, [str(clean), "--", vm], root)
        check(result.returncode == 2 and result.stdout == b"",
              "clean seed has no fingerprint and exits 2 without output")

        result = run(reducer, [str(seed), "--", vm, "--static-only",
                               "--diag-format=text", "{}"], root)
        check(result.returncode == 2 and result.stdout == b"",
              "text diagnostics are rejected")

        result = run(reducer, [str(seed), "--", "/bin/true", "{}"], root)
        check(result.returncode == 2 and result.stdout == b"",
              "non-built-in tools are rejected")

        wrapper_dir = root / "wrappers"
        wrapper = wrapper_dir / "tc-vm"
        write(wrapper, b"#!/bin/sh\nexec " + vm.encode() + b" \"$@\"\n")
        wrapper.chmod(0o755)
        old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = str(wrapper_dir) + os.pathsep + old_path
        try:
            result = run(reducer, [str(seed), "--", "tc-vm", "--static-only", "{}"], root)
        finally:
            os.environ["PATH"] = old_path
        check(result.returncode == 2, "same-name PATH wrappers are not authenticated")

        with seed.open("r+b") as shared:
            result = subprocess.run([reducer, str(seed), "--", vm, "--static-only", "{}"],
                                    cwd=root, stdout=shared, stderr=subprocess.PIPE,
                                    timeout=30, check=False)
        check(result.returncode == 2, "stdout aliasing source exits 2")
        check(seed.read_bytes() == original, "stdout alias rejection does not write")

        with seed.open("r+b") as shared:
            result = subprocess.run([reducer, str(seed), "--", vm, "--static-only", "{}"],
                                    cwd=root, stdout=subprocess.PIPE, stderr=shared,
                                    timeout=30, check=False)
        check(result.returncode == 2, "stderr aliasing source exits 2")
        check(result.stderr is None, "stderr alias check is silent")
        check(seed.read_bytes() == original, "stderr alias rejection does not write")

        huge_timeout = "--timeout=" + "9" * 5000
        with seed.open("r+b") as shared:
            result = subprocess.run([reducer, str(seed), huge_timeout, "--", vm,
                                     "--static-only", "{}"], cwd=root,
                                    stdout=subprocess.PIPE, stderr=shared,
                                    timeout=30, check=False)
        check(result.returncode == 2, "oversized decimal timeout exits 2")
        check(seed.read_bytes() == original,
              "oversized timeout cannot write a traceback through stderr alias")

        imported = root / "imported.tc"
        write(imported, b"#lib\npublic func f() int32 then\n    1\nend\n")
        import_seed = root / "import_seed.tc"
        write(import_seed, b"#program\nimport imported\nconst BAD: int32 = div int32, 1, 0\n")
        result = run(reducer, [str(import_seed), f"--output={imported}", "--", vm,
                               "--static-only", "{}"], root)
        check(result.returncode == 2, "result aliasing an import exits 2")
        check(imported.read_bytes().startswith(b"#lib"), "import alias rejection preserves import")

        escaped_project = root / "escaped-project"
        escaped_include = escaped_project / 'inc"x#root\\tail'
        escaped_include.mkdir(parents=True)
        escaped_import = escaped_include / "lib.tc"
        escaped_import_data = b"#lib\npublic func f() int32 then\n    _ = return 1\nend\n"
        write(escaped_import, escaped_import_data)
        write(escaped_project / "tc.project",
              b'tc-project 1\nname = "escaped"\n'
              b'include = "inc\\"x#root\\\\tail" # source root\n')
        escaped_seed = escaped_project / "seed.tc"
        write(escaped_seed, b"#program\nimport lib\n"
                            b"const BAD: int32 = div int32, 1, 0\n")
        with escaped_import.open("ab") as sink:
            result = subprocess.run([reducer, str(escaped_seed), "--", vm, "{}"],
                                    cwd=escaped_project, stdout=sink, stderr=subprocess.PIPE,
                                    timeout=30, check=False)
        check(result.returncode == 2, "escaped/comment manifest include stdout alias exits 2")
        check(result.stderr == b"", "manifest include stdout alias is silent")
        check(escaped_import.read_bytes() == escaped_import_data,
              "manifest include stdout alias preserves the import")
        result = run(reducer, [str(escaped_seed), f"--output={escaped_import}", "--",
                               vm, "{}"], escaped_project)
        check(result.returncode == 2, "escaped/comment manifest include result alias exits 2")
        check(escaped_import.read_bytes() == escaped_import_data,
              "manifest include result alias preserves the import")

        header_comment_project = root / "header-comment-project"
        header_comment_include = header_comment_project / "inc"
        header_comment_include.mkdir(parents=True)
        header_comment_import = header_comment_include / "lib.tc"
        header_comment_import_data = (b"#lib\npublic func f() int32 then\n"
                                      b"    _ = return 1\nend\n")
        write(header_comment_import, header_comment_import_data)
        write(header_comment_project / "tc.project",
              b'tc-project 1 # accepted header comment\nname = "case"\n'
              b'include = "inc"\n')
        header_comment_seed = header_comment_project / "seed.tc"
        write(header_comment_seed, b"#program\nimport lib\n"
                                   b"const BAD: int32 = div int32, 1, 0\n")
        result = run(reducer, [str(header_comment_seed),
                               f"--output={header_comment_import}", "--", vm, "{}"],
                     header_comment_project)
        check(result.returncode == 2,
              "header comment with non-default include result alias exits 2")
        check(header_comment_import.read_bytes() == header_comment_import_data,
              "header comment include result alias preserves import bytes")

        continuation_helper = root / "continuation_helper.tc"
        continuation_data = b"#lib\npublic const K: int32 = 1\n"
        write(continuation_helper, continuation_data)
        continuation_seed = root / "continuation.tc"
        write(continuation_seed, b"#program\nimport \\\ncontinuation_helper\n"
                                  b"const BAD: int32 = div int32, 1, 0\n")
        result = run(reducer, [str(continuation_seed),
                               f"--output={continuation_helper}", "--", vm,
                               "--static-only", "{}"], root)
        check(result.returncode == 2,
              "continued import output alias exits 2")
        check(continuation_helper.read_bytes() == continuation_data,
              "continued import alias rejection preserves helper")

        symlink_root = root / "symlink-project"
        write(symlink_root / "outside/a.tc",
              b"#lib\nimport helper\npublic const K: int32 = helper.K\n")
        symlink_helper = symlink_root / "outside/helper.tc"
        symlink_helper_data = b"#lib\npublic const K: int32 = 7\n"
        write(symlink_helper, symlink_helper_data)
        (symlink_root / "d1").mkdir(parents=True)
        (symlink_root / "d1/link.tc").symlink_to("../outside/a.tc")
        write(symlink_root / "tc.project",
              b'tc-project 1\nname = "symlink"\ninclude = "d1"\n')
        symlink_seed = symlink_root / "seed.tc"
        write(symlink_seed, b"#program\nimport link\n"
                            b"const BAD: int32 = div int32, 1, 0\n")
        result = run(reducer, [str(symlink_seed), f"--output={symlink_helper}",
                               "--", vm, "--static-only", "{}"], symlink_root)
        check(result.returncode == 2,
              "symlink import referent output alias exits 2")
        check(symlink_helper.read_bytes() == symlink_helper_data,
              "symlink import alias rejection preserves referent helper")

        hardlink_root = root / "hardlink-project"
        write(hardlink_root / "tc.project",
              b'tc-project 1\nname = "hardlink"\ninclude = "d1"\ninclude = "d2"\n')
        module_data = b"#lib\nimport helper\npublic const K: int32 = helper.K\n"
        write(hardlink_root / "d1/a.tc", module_data)
        (hardlink_root / "d2").mkdir(parents=True)
        os.link(hardlink_root / "d1/a.tc", hardlink_root / "d2/b.tc")
        hardlink_helper = hardlink_root / "d2/helper.tc"
        hardlink_helper_data = b"#lib\npublic const K: int32 = 2\n"
        write(hardlink_helper, hardlink_helper_data)
        write(hardlink_root / "d1/helper.tc",
              b"#lib\npublic const K: int32 = 1\n")
        hardlink_seed = hardlink_root / "seed.tc"
        write(hardlink_seed, b"#program\nimport a\nimport b\n"
                             b"const BAD: int32 = div int32, 1, 0\n")
        result = run(reducer, [str(hardlink_seed), f"--output={hardlink_helper}",
                               "--", vm, "--static-only", "{}"], hardlink_root)
        check(result.returncode == 2,
              "hardlink second-parent import output alias exits 2")
        check(hardlink_helper.read_bytes() == hardlink_helper_data,
              "hardlink second-parent alias rejection preserves helper")

        for descriptor, option in ((1, "stdout"), (2, "stderr")):
            report = root / f"stream-output-{option}.log"
            sentinel = b"parent-stream-sentinel\n"
            write(report, sentinel)
            with report.open("r+b") as stream:
                result = subprocess.run(
                    [reducer, str(seed), "--", vm, "--static-only",
                     f"--dump-ir={report}", "{}"], cwd=root,
                    stdout=stream if descriptor == 1 else subprocess.PIPE,
                    stderr=subprocess.PIPE if descriptor == 1 else stream,
                    timeout=30, check=False)
            check(result.returncode == 2,
                  f"child output aliasing reducer fd{descriptor} exits 2")
            check(report.read_bytes() == sentinel,
                  f"child output alias preserves reducer fd{descriptor}")

        temporary_name = root / ".tc-reduce-result-1.tmp"
        result = run(reducer, [str(seed), f"--output={temporary_name}", "--",
                               vm, "--static-only", "{}"], root)
        check(result.returncode == 0 and temporary_name.exists(),
              "result name may match the first delivery temporary name")
        check(temporary_name.read_bytes() ==
              b"#program\nconst BAD: int32 = div int32, 1, 0\n",
              "temporary-name collision still publishes reduced content")
        check(not list(root.glob(".tc-reduce-result-*.tmp")) or
              list(root.glob(".tc-reduce-result-*.tmp")) == [temporary_name],
              "delivery leaves no temporary file beside the result")

        inplace = root / "inplace.tc"
        write(inplace, original)
        result = run(reducer, [str(inplace), f"--output={inplace}", "--", vm,
                               "--static-only", "{}"], root)
        check(result.returncode == 0, "explicit in-place output is allowed")
        check(inplace.read_bytes() == b"#program\nconst BAD: int32 = div int32, 1, 0\n",
              "explicit in-place output replaces the source atomically")

        case_source = root / "case.tc"
        write(case_source, original)
        case_output = root / "CASE.tc"
        result = run(reducer, [str(case_source), f"--output={case_output}", "--",
                               vm, "--static-only", "{}"], root)
        check(result.returncode == 0, "case-equivalent in-place output follows filesystem semantics")
        check(case_output.read_bytes() ==
              b"#program\nconst BAD: int32 = div int32, 1, 0\n",
              "case-equivalent output receives the reduced source")
        if os.path.samefile(case_source, case_output):
            check(case_source.read_bytes() == case_output.read_bytes(),
                  "case-insensitive in-place output replaces the source")

        if os.path.normcase("A") == "A":
            exact_source = root / "case-exact.tc"
            exact_output = root / "CASE-EXACT.tc"
            write(exact_source, original)
            try:
                os.link(exact_source, exact_output)
            except FileExistsError:
                pass
            else:
                result = run(reducer, [str(exact_source), f"--output={exact_output}",
                                       "--", vm, "--static-only", "{}"], root)
                check(result.returncode == 2,
                      "case-sensitive hardlink with a different name is not in-place output")
                check(exact_source.read_bytes() == original,
                      "case-sensitive hardlink rejection preserves the source")

        collision = root / "collision"
        write(collision / "tc_reduce_1.tc", b"#lib\n")
        write(collision / "lib.tc", b"#lib\n")
        collision_seed = collision / "seed.tc"
        write(collision_seed, b"#program\nimport tc_reduce_1\nconst BAD: int32 = div int32, 1, 0\n")
        result = run(reducer, [str(collision_seed), "--", vm, "--static-only", "{}"], root)
        check(result.returncode == 0, "candidate names skip existing and imported names")
        check((collision / "tc_reduce_1.tc").read_bytes() == b"#lib\n",
              "pre-existing candidate-name entry is preserved")
        (collision / "tc_reduce_1.tc").unlink()

        journal = root / "journal"
        journal.mkdir()
        result = run(reducer, [str(clean), "--timeout=1", "--", vm, "--gdb",
                               f"--gdb-stdout-journal={journal}", "{}"], root)
        check(result.returncode == 1, "seed timeout exits 1")
        check(result.stdout == clean.read_bytes(), "seed timeout delivers the original input")

        aot_seed = root / "aot.tc"
        write(aot_seed, b"#program\nconst BAD: int32 = div int32, 1, 0\n")
        result = run(reducer, [str(aot_seed), "--", aot, "--static-only", "{}"], root)
        check(result.returncode == 0 and result.stdout == aot_seed.read_bytes(),
              "tc-aot is authenticated and accepted")

        conditional_seed = root / "conditional.tc"
        write(conditional_seed,
              b"#program\n#if defined(FOO) then\n"
              b"const BAD: int32 = div int32, 1, 0\n"
              b"#else\nconst OK: int32 = 1\n#end\n")
        result = run(reducer, [str(conditional_seed), "--", vm, "--static-only",
                               "--condition=FOO", "{}"], root)
        check(result.returncode == 0 and b"const BAD" in result.stdout,
              "tc-reduce forwards caller conditions to every candidate")

        mode = os.stat(output).st_mode & 0o777
        check(mode == 0o600, "result files are created with private permissions")

        for options in (["--timeout=1", "--timeout=1"],
                        ["--timeout=-1"],
                        ["--timeout=18446744073709551616"],
                        ["--stdin="],
                        ["--output="],
                        ["extra"]):
            result = run(reducer, [str(seed), *options, "--", vm, "--static-only", "{}"], root)
            check(result.returncode == 2, f"invalid reducer options {options!r} exit 2")
        result = run(reducer, [str(seed), "{}", "--", vm, "--static-only"], root)
        check(result.returncode == 2, "placeholder before separator exits 2")

        result = run(reducer, [str(seed), f"--output={output}", "--", vm,
                               "--static-only", "--stats-out={}".format(output), "{}"], root)
        check(result.returncode == 2, "seed child stats output aliasing result exits 2")
        check(output.read_bytes() == b"#program\nconst BAD: int32 = div int32, 1, 0\n",
              "seed child stats output rejection preserves result")
        result = run(reducer, [str(seed), f"--output={output}", "--", vm,
                               "--static-only", "--dump-ir={}".format(output), "{}"], root)
        check(result.returncode == 2, "seed child dump output aliasing result exits 2")
        check(output.read_bytes() == b"#program\nconst BAD: int32 = div int32, 1, 0\n",
              "seed child dump output rejection preserves result")
        result = run(reducer, [str(seed), "--", vm, "--static-only",
                               "--dump-ir={}".format(seed), "{}"], root)
        check(result.returncode == 2, "child output aliasing source exits 2")

        result = run(reducer, [str(seed), "--output=/dev/stdout", "--", vm,
                               "--static-only", "{}"], root)
        check(result.returncode == 0 and result.stdout.startswith(b"#program\n"),
              "output resolving to fd1 writes the default result channel")

        result = subprocess.run([reducer, str(seed), "--", vm, "--static-only", "{}"],
                                cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=30, check=False)
        check(result.returncode == 2, "fd1/fd2 identity collision exits 2")

        fifo = root / "result-fifo"
        os.mkfifo(fifo)
        result = run(reducer, [str(seed), f"--output={fifo}", "--", vm,
                               "--static-only", "{}"], root)
        check(result.returncode == 2, "FIFO result is rejected without blocking")

        result_loop = root / "result-loop"
        result_loop.symlink_to(result_loop.name)
        result = run(reducer, [str(seed), f"--output={result_loop}", "--", vm,
                               "--static-only", "{}"], root)
        check(result.returncode == 2, "result symlink loop is a usage error")
        check(result_loop.is_symlink(), "result symlink loop is preserved")

        result = run(reducer, [str(clean), "--", aot, "--profile=w32", "{}"], root)
        check(result.returncode == 70 and result.stdout == b"",
              "seed tool 70 propagates without publishing a result")

        trap = root / "trap.tc"
        write(trap, b"#program\nvar zero: int32 = copy int32, 0\n"
                    b"var result: int32 = div int32, 10, zero\n"
                    b"_ = writeln int32, result\n")
        result = run(reducer, [str(trap), "--", vm, "{}"], root)
        check(result.returncode == 0, "runtime trap seed reduces successfully")
        reduced_trap = root / "reduced-trap.tc"
        write(reduced_trap, result.stdout)
        verified = subprocess.run([vm, "--diag-format=json", str(reduced_trap)],
                                  cwd=root, capture_output=True, timeout=20, check=False)
        check(verified.returncode == 1 and b'"code":"TC_RE_DIV_ZERO"' in verified.stderr,
              "reduced runtime trap preserves the structured fingerprint")

        crlf = root / "crlf.tc"
        write(crlf, b"#program\r\n\r\nconst BAD: int32 = div int32, 1, 0\r\n")
        result = run(reducer, [str(crlf), "--", vm, "--static-only", "{}"], root)
        check(result.returncode == 0 and b"\n" not in result.stdout.replace(b"\r\n", b""),
              "reduction preserves CRLF logical line endings")

        stdin_path = root / "stdin.bin"
        write(stdin_path, b"0\n")
        stdin_seed = root / "stdin.tc"
        write(stdin_seed, b"#program\nvar zero: int32 = read int32\n"
                          b"var result: int32 = div int32, 10, zero\n"
                          b"_ = writeln int32, result\n")
        result = run(reducer, [str(stdin_seed), f"--stdin={stdin_path}", "--", vm, "{}"], root)
        check(result.returncode == 0 and b"read int32" in result.stdout,
              "stdin snapshot is accepted and preserved in the reduced seed")
        stdin_fifo = root / "stdin-fifo"
        os.mkfifo(stdin_fifo)
        result = run(reducer, [str(stdin_seed), f"--stdin={stdin_fifo}", "--", vm, "{}"], root)
        check(result.returncode == 70, "non-regular stdin exits 70 without blocking")

        candidate_probe = root / "candidate-partial.tc"
        candidate_script = r'''
import errno
import importlib.machinery
import importlib.util
import os
import resource
import signal
import sys
loader = importlib.machinery.SourceFileLoader("tc_reduce_probe", sys.argv[1])
spec = importlib.util.spec_from_loader(loader.name, loader)
module = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = module
loader.exec_module(module)
target = sys.argv[2]
mode = sys.argv[3]
reducer = module.Reducer(target, None, None, None, "tc-vm", [])
if mode == "write":
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (10, 10))
else:
    def fail_chmod(fd, permissions):
        if mode == "replace":
            os.unlink(target)
            with open(target, "wb") as stream:
                stream.write(b"replacement-sentinel")
        raise OSError(errno.EIO, "injected candidate failure")
    module.os.fchmod = fail_chmod
try:
    reducer.create_candidate(target, b"x" * 208)
except module.ReduceFailure as exc:
    sys.exit(0 if exc.code == 70 and reducer.cleanup_ok else 1)
sys.exit(1)
'''
        for mode in ("write", "chmod", "replace"):
            candidate_probe.unlink(missing_ok=True)
            result = subprocess.run([sys.executable, "-c", candidate_script,
                                     reducer, str(candidate_probe), mode], cwd=root,
                                    capture_output=True, timeout=30, check=False)
            check(result.returncode == 0,
                  f"candidate {mode} failure is handled cleanly: "
                  f"{result.returncode} {result.stderr!r}")
            if mode == "replace":
                check(candidate_probe.is_file() and
                      candidate_probe.read_bytes() == b"replacement-sentinel",
                      "candidate cleanup does not unlink a replacement inode")
            else:
                check(not candidate_probe.exists(),
                      f"candidate {mode} failure removes the partial file")

        read_fd, write_fd = os.pipe()
        os.close(read_fd)
        try:
            result = subprocess.run([reducer, str(seed), "--", vm, "--static-only", "{}"],
                                    cwd=root, stdout=write_fd, stderr=subprocess.PIPE,
                                    timeout=30, check=False, pass_fds=(write_fd,))
        finally:
            os.close(write_fd)
        check(result.returncode == 70, "stdout EPIPE exits 70 instead of SIGPIPE")
        check(not list(root.rglob("tc_reduce_*.tc")), "all candidate files are cleaned up")
    print(f"toolchain.reduce: {CHECKS} checks, {FAILS} failures")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
