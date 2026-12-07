#!/usr/bin/env python3
"""Verify the relocatable release layout with tc-aot's default resources."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
import toolchain  # noqa: E402
from harness import privilege  # noqa: E402

toolchain.install()

RUNTIMES = (
    "libtc_aarch64_runtime.a",
    "libtc_aarch64_baremetal_runtime.a",
    "libtc_arm32_runtime.a",
    "libtc_riscv32_runtime.a",
)
LINKER_SCRIPTS = ("aarch64.ld", "arm32.ld", "riscv32.ld")
RESOURCE_PATHS = tuple(f"resources/runtimes/{name}" for name in RUNTIMES) + tuple(
    f"resources/linker-scripts/{name}" for name in LINKER_SCRIPTS)
PROFILES = {
    "aarch64-linux-user": (2, 183),
    "aarch64-baremetal": (2, 183),
    "arm32-baremetal": (1, 40),
    "riscv32-baremetal": (1, 243),
}
SOURCE = """#program
var value: int32 = add int32, 20, 22
_ = writeln int32, value
"""


def invoke(
    command: list[str],
    cwd: Path,
    timeout: int = 120,
    env_overrides: dict[str, str] | None = None,
    tmpdir: Path | None = None,
    unprivileged: bool = False,
) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.update(LC_ALL="C", LANG="C", TZ="UTC", TMPDIR=str(tmpdir or cwd))
    if env_overrides is not None:
        env.update(env_overrides)
    if unprivileged:
        return privilege.run(command, cwd=cwd, env=env, timeout=timeout)
    return subprocess.run(command, cwd=cwd, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=timeout, check=False)


def default_resource_absolute_paths(build_dir: Path | None) -> list[Path]:
    # Check only exact source/build forms of the seven default resources.
    # Debug metadata may legitimately mention other paths beneath these roots.
    paths = [
        ROOT / "src" / "backend" / architecture / "link.ld"
        for architecture in ("aarch64", "arm32", "riscv32")
    ]
    if build_dir is None:
        return paths
    runtime_directories = (
        "aarch64-runtime", "aarch64-runtime", "arm32-runtime",
        "riscv32-runtime")
    for name, directory in zip(RUNTIMES, runtime_directories):
        paths.append(build_dir / "src" / directory / name)
    paths.extend(build_dir / "src" / "driver" / relative
                 for relative in RESOURCE_PATHS)
    return paths


def receiver_clang() -> str | None:
    try:
        return toolchain.which("clang")
    except toolchain.ToolchainError:
        return None


def receiver_tool_environment(
    work: Path, clang: str, lld: Path
) -> tuple[dict[str, str], Path]:
    directory = work / "receiver-bin"
    directory.mkdir()
    log = work / "receiver-tools.log"
    for name, executable in (("clang", clang), ("ld.lld", str(lld))):
        wrapper = directory / name
        wrapper.write_text(
            "#!/bin/sh\n"
            f"printf '%s\\n' {shlex.quote(name)} >> {shlex.quote(str(log))}\n"
            f"exec {shlex.quote(executable)} \"$@\"\n",
            encoding="utf-8")
        wrapper.chmod(0o755)
    return {"PATH": str(directory)}, log


def check_elf(path: Path, profile: str, failures: list[str]) -> None:
    if not path.is_file():
        failures.append(f"{profile}: missing default-resource ELF")
        return
    data = path.read_bytes()
    elf_class, machine = PROFILES[profile]
    if (len(data) < 20 or data[:4] != b"\x7fELF" or data[4] != elf_class or
            data[5] != 1 or struct.unpack_from("<H", data, 18)[0] != machine):
        failures.append(f"{profile}: invalid ELF class or machine: "
                        f"size={len(data)} header={data[:20]!r}")


def verify_publication_security(dist: Path, work: Path, lld: Path,
                                clang: str, failures: list[str]) -> None:
    project = work / "security-project"
    project.mkdir()
    source = project / "main.tc"
    source.write_text(SOURCE, encoding="utf-8")
    resources = dist / "resources"
    runtime = resources / "runtimes" / RUNTIMES[1]
    script = resources / "linker-scripts" / LINKER_SCRIPTS[0]
    common = [str(dist / "tc-aot"), "--profile=aarch64-baremetal",
              "--emit=elf", f"--ld={lld}", f"--include={project}", str(source)]
    without_default_ld = [*common[:3], *common[4:]]

    for resource in (runtime, script):
        original = resource.read_bytes()
        result = invoke([*common, f"--output={resource}"], project)
        if result.returncode == 0 or resource.read_bytes() != original:
            failures.append(f"output alias replaced resource {resource.name}")

    for option, resource in (("--runtime", runtime),
                             ("--linker-script", script)):
        missing = project / f"missing-{resource.name}"
        result = invoke([*common, f"--output={missing}",
                         f"{option}={project / 'absent'}"], project)
        if result.returncode != 70 or missing.exists():
            failures.append(f"missing explicit {option} did not fail closed")
        fifo = project / f"fifo-{resource.name}"
        os.mkfifo(fifo)
        try:
            result = invoke([*common, f"--output={project / f'fifo-{option}.elf'}",
                             f"{option}={fifo}"], project, timeout=3)
        except subprocess.TimeoutExpired:
            failures.append(f"FIFO {option} blocked the driver")
        else:
            if result.returncode != 70:
                failures.append(f"FIFO {option} returned {result.returncode}, expected 70")
        finally:
            fifo.unlink(missing_ok=True)

    unused_runtime = resources / "runtimes" / RUNTIMES[2]
    unused_mode = unused_runtime.stat().st_mode
    unused_runtime.chmod(0)
    unused_output = project / "unused-resource.elf"
    try:
        result = invoke([*common, f"--output={unused_output}"], project)
        if result.returncode != 0:
            failures.append("unreadable unused default resource blocked the build: "
                            f"{result.returncode} {result.stderr!r}")
    finally:
        unused_runtime.chmod(unused_mode)

    option_runtime = project / "--unresolved-symbols=ignore-all"
    shutil.copy2(runtime, option_runtime)
    option_output = project / "option-runtime.elf"
    result = invoke([*common, f"--output={option_output}",
                     f"--runtime={option_runtime.name}"], project)
    if result.returncode != 0:
        failures.append(f"option-style runtime was not passed as data: {result.stderr!r}")
    else:
        check_elf(option_output, "aarch64-baremetal", failures)
        if b"cannot find entry symbol _start" in result.stderr:
            failures.append("option-style runtime injected a linker option")

    fd_probe = project / "fd-probe.py"
    fd_probe.write_text(
        "#!/usr/bin/env python3\n"
        "import os, sys\n"
        "args = sys.argv[1:]\n"
        "output = args[args.index('-o') + 1]\n"
        "paths = [arg for arg in args if arg.startswith('/dev/fd/')]\n"
        "if len(paths) != 3:\n"
        "    raise SystemExit('expected script, object and runtime descriptors')\n"
        "signatures = set()\n"
        "for path in paths:\n"
        "    fd = int(path.rsplit('/', 1)[1])\n"
        "    os.lseek(fd, 0, os.SEEK_SET)\n"
        "    signatures.add(os.read(fd, 8))\n"
        "if signatures != {b'/* TC 0.', b'\\x7fELF\\x02\\x01\\x01\\x00', b'!<arch>\\n'}:\n"
        "    raise SystemExit(f'invalid linker inputs: {signatures!r}')\n"
        "if output == '-':\n"
        "    sys.stdout.buffer.write(b'FD-PROBE\\n')\n"
        "else:\n"
        "    with open(output, 'wb') as stream:\n"
        "        stream.write(b'FD-PROBE\\n')\n",
        encoding="utf-8")
    fd_probe.chmod(0o755)
    fd_output = project / "fd-probe.elf"
    result = invoke([*without_default_ld, f"--ld={fd_probe}",
                     f"--output={fd_output}"], project)
    if (result.returncode != 0 or not fd_output.is_file() or
            fd_output.read_bytes() != b"FD-PROBE\n"):
        failures.append(f"linker did not inherit readable anchored inputs: "
                        f"{result.returncode} {result.stderr!r}")

    victim = project / "temp-victim.bin"
    victim.write_bytes(b"ORIGINAL-TEMP-VICTIM\n")
    swap_clang = project / "swap-clang.py"
    swap_clang.write_text(
        "#!/usr/bin/env python3\n"
        "import glob, os, sys, time\n"
        "time.sleep(0.25)\n"
        f"for path in glob.glob({str(project / 'tc-aot-*' / 'object.o')!r}):\n"
        "    os.unlink(path)\n"
        f"    os.symlink({str(victim)!r}, path)\n"
        f"os.execv({clang!r}, [{clang!r}, *sys.argv[1:]])\n",
        encoding="utf-8")
    swap_clang.chmod(0o755)
    temp_output = project / "temp-race.o"
    result = invoke([str(dist / "tc-aot"), f"--cc={swap_clang}", "--emit=obj",
                     f"--output={temp_output}", str(source)], project)
    if result.returncode != 0 or victim.read_bytes() != b"ORIGINAL-TEMP-VICTIM\n":
        failures.append("temporary object pathname replacement overwrote its victim")
    if not temp_output.is_file() or temp_output.read_bytes()[:4] != b"\x7fELF":
        failures.append("fd-anchored temporary object did not publish")
    for path in project.glob("tc-aot-*/object.o"):
        path.unlink()

    blocked_tmp = project / "blocked-tmp"
    blocked_tmp.mkdir()
    blocked_paths = [blocked_tmp / "tc-aot-XXXXXX.s",
                     blocked_tmp / "tc-aot-XXXXXX.o"]
    for path in blocked_paths:
        path.write_bytes(b"FIXED-PATH-BLOCKER\n")
    blocked_output = project / "blocked-temp.o"
    result = invoke([str(dist / "tc-aot"), "--emit=obj",
                     f"--output={blocked_output}", str(source)], project,
                    tmpdir=blocked_tmp)
    if result.returncode != 0 or not blocked_output.is_file():
        failures.append("fixed temporary pathname blocked AOT compilation: "
                        f"{result.returncode} {result.stderr!r}")
    if any(path.read_bytes() != b"FIXED-PATH-BLOCKER\n"
           for path in blocked_paths):
        failures.append("fixed temporary pathname blocker was overwritten")
    if any(path.is_dir() for path in blocked_tmp.glob("tc-aot-*")):
        failures.append("successful AOT compilation left a private workspace")

    kept_tmp = project / "kept-tmp"
    kept_tmp.mkdir()
    kept_output = project / "kept-temp.o"
    result = invoke([str(dist / "tc-aot"), "--emit=obj", "--keep-temps",
                     f"--output={kept_output}", str(source)], project,
                    tmpdir=kept_tmp)
    workspaces = [path for path in kept_tmp.glob("tc-aot-*") if path.is_dir()]
    if result.returncode != 0 or len(workspaces) != 1:
        failures.append("--keep-temps did not retain one private workspace: "
                        f"{result.returncode} {result.stderr!r}")
    else:
        workspace = workspaces[0]
        if (workspace.stat().st_mode & 0o777) != 0o700:
            failures.append("private AOT workspace is not mode 0700")
        if not (workspace / "assembly.s").is_file() or \
                not (workspace / "object.o").is_file():
            failures.append("--keep-temps omitted assembly or object entries")
        shutil.rmtree(workspace)

    delayed_clang = project / "delayed-clang.py"
    delayed_clang.write_text(
        "#!/usr/bin/env python3\nimport os, sys, time\ntime.sleep(0.4)\n"
        f"os.execv({clang!r}, [{clang!r}, *sys.argv[1:]])\n",
        encoding="utf-8")
    delayed_clang.chmod(0o755)
    swapped_output = project / "swapped-output.elf"
    command = [str(dist / "tc-aot"), f"--cc={delayed_clang}", *common[1:],
               f"--output={swapped_output}"]
    env = dict(os.environ, LC_ALL="C", LANG="C", TZ="UTC", TMPDIR=str(project))
    process = subprocess.Popen(command, cwd=project, env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    deadline = time.monotonic() + 5
    while not swapped_output.exists() and process.poll() is None and \
            time.monotonic() < deadline:
        time.sleep(0.005)
    if not swapped_output.exists():
        failures.append("output reservation was not observable for replacement race")
    else:
        swapped_output.unlink()
        swapped_output.write_bytes(b"ATTACKER-CONTROLLED\n")
    stdout, stderr = process.communicate(timeout=30)
    if process.returncode == 0 or swapped_output.read_bytes() != b"ATTACKER-CONTROLLED\n":
        failures.append("replaced output pathname was not rejected atomically")

    old_output = project / "limited.elf"
    old_bytes = b"PREVIOUS-COMPLETE-ARTIFACT\n"
    old_output.write_bytes(old_bytes)
    old_output.chmod(0o640)
    unlimited_ld = project / "unlimited-ld.py"
    unlimited_ld.write_text(
        "#!/usr/bin/env python3\nimport os, resource, sys\n"
        "resource.setrlimit(resource.RLIMIT_FSIZE, (resource.RLIM_INFINITY, "
        "resource.RLIM_INFINITY))\n"
        f"os.execv({str(lld)!r}, [{str(lld)!r}, *sys.argv[1:]])\n",
        encoding="utf-8")
    unlimited_ld.chmod(0o755)

    limited_driver = project / "limited-driver.py"
    limited_driver.write_text(
        "#!/usr/bin/env python3\nimport os, resource, signal, sys\n"
        "signal.signal(signal.SIGXFSZ, signal.SIG_IGN)\n"
        "resource.setrlimit(resource.RLIMIT_FSIZE, (4096, "
        "resource.getrlimit(resource.RLIMIT_FSIZE)[1]))\n"
        f"os.execv({str(dist / 'tc-aot')!r}, "
        f"[{str(dist / 'tc-aot')!r}, *sys.argv[1:]])\n",
        encoding="utf-8")
    limited_driver.chmod(0o755)

    result = invoke([str(limited_driver), *without_default_ld[1:],
                     f"--ld={unlimited_ld}", f"--output={old_output}"], project)
    if result.returncode != 70 or old_output.read_bytes() != old_bytes:
        failures.append("artifact I/O failure did not preserve the previous file")
    if str(old_output) in result.stderr.decode("utf-8", "replace"):
        failures.append("artifact I/O diagnostic leaked the absolute output path")
    new_limited = project / "new-limited.elf"
    result = invoke([str(limited_driver), *without_default_ld[1:],
                     f"--ld={unlimited_ld}", f"--output={new_limited}"], project)
    if result.returncode != 70 or new_limited.exists():
        failures.append("failed new artifact left a partial reservation")
    if list(project.glob(".tc-tmp-*")) or list(project.glob("*.tc-tmp-*")):
        failures.append("failed artifact publication left staging files")

    bad_ld = project / "bad-ld.py"
    bad_ld.write_text(
        "#!/usr/bin/env python3\nimport glob, os, sys\n"
        "print('REAL-LINK-DIAGNOSTIC', *sys.argv[1:],\n"
        "      *glob.glob(os.environ['TMPDIR'] + '/tc-aot-*/*'),\n"
        "      file=sys.stderr)\n"
        "raise SystemExit(9)\n", encoding="utf-8")
    bad_ld.chmod(0o755)
    bad_output = project / "bad-linker.elf"
    result = invoke([*without_default_ld, f"--ld={bad_ld}", f"--output={bad_output}"],
                    project)
    diagnostic = result.stderr.decode("utf-8", "replace")
    if result.returncode != 70 or "REAL-LINK-DIAGNOSTIC" not in diagnostic:
        failures.append("child stderr lost the real linker diagnostic or exit mapping")
    if str(project) in diagnostic or "tc-aot-" in diagnostic:
        failures.append("child stderr leaked a random temporary path")
    if "<temporary>" not in diagnostic:
        failures.append("child stderr did not redact the private workspace")
    if bad_output.exists():
        failures.append("failed linker published an output")

    symlink_tmp_target = project / "symlink-tmp-real"
    symlink_tmp_target.mkdir()
    symlink_tmp = project / "symlink-tmp"
    symlink_tmp.symlink_to(symlink_tmp_target, target_is_directory=True)
    symlink_ld = project / "symlink-ld.py"
    symlink_ld.write_text(
        "#!/usr/bin/env python3\nimport glob, os, sys\n"
        "print('SYMLINK-LINK-DIAGNOSTIC',\n"
        "      *glob.glob(os.environ['TMPDIR'] + '/tc-aot-*/*'),\n"
        "      file=sys.stderr)\n"
        "raise SystemExit(9)\n", encoding="utf-8")
    symlink_ld.chmod(0o755)
    symlink_output = project / "symlink-linker.elf"
    result = invoke([*without_default_ld, f"--ld={symlink_ld}",
                     f"--output={symlink_output}"], project, tmpdir=symlink_tmp)
    diagnostic = result.stderr.decode("utf-8", "replace")
    if result.returncode != 70 or "SYMLINK-LINK-DIAGNOSTIC" not in diagnostic:
        failures.append("symlinked TMPDIR linker failure was not reported")
    if "tc-aot-" in diagnostic or str(symlink_tmp) in diagnostic:
        failures.append("symlinked TMPDIR leaked the private workspace")
    if "<temporary>" not in diagnostic:
        failures.append("symlinked TMPDIR workspace path was not redacted")
    if symlink_output.exists():
        failures.append("symlinked TMPDIR failure published an output")

    bad_cc = project / "bad-cc.py"
    bad_cc.write_text(
        "#!/usr/bin/env python3\nimport glob, os, sys\n"
        "print('REAL-ASSEMBLER-DIAGNOSTIC', *sys.argv[1:],\n"
        "      *glob.glob(os.environ['TMPDIR'] + '/tc-aot-*'),\n"
        "      file=sys.stderr)\n"
        "raise SystemExit(9)\n", encoding="utf-8")
    bad_cc.chmod(0o755)
    bad_object = project / "bad-assembler.o"
    result = invoke([*common, f"--cc={bad_cc}", f"--output={bad_object}"], project)
    diagnostic = result.stderr.decode("utf-8", "replace")
    if result.returncode != 70 or "REAL-ASSEMBLER-DIAGNOSTIC" not in diagnostic:
        failures.append("child stderr lost the real assembler diagnostic or exit mapping")
    if str(project) in diagnostic or "tc-aot-" in diagnostic:
        failures.append("child stderr leaked assembler temporary paths")
    if "<temporary>" not in diagnostic:
        failures.append("child stderr did not redact discovered temporary paths")
    if bad_object.exists():
        failures.append("failed assembler published an output")

    long_name = "a" * 240 + ".s"
    long_target = project / long_name
    result = invoke([str(dist / "tc-aot"), "--emit=asm",
                     f"--output={long_target}", str(source)], project)
    if result.returncode != 0 or not long_target.is_file():
        failures.append("long basename output failed: "
                        f"{result.returncode} {result.stderr!r}")

    stdout_path = project / "regular-stdout.o"
    with stdout_path.open("wb") as stream:
        result = subprocess.run(
            [str(dist / "tc-aot"), "--emit=obj", "--output=/dev/stdout", str(source)],
            cwd=project, stdout=stream, stderr=subprocess.PIPE, timeout=30,
            check=False, env=env)
    if result.returncode != 0 or stdout_path.read_bytes()[:4] != b"\x7fELF":
        failures.append("regular redirected /dev/stdout did not stream the artifact: "
                        f"{result.returncode} {result.stderr!r} "
                        f"size={stdout_path.stat().st_size}")
    result = invoke([str(dist / "tc-aot"), "--emit=obj", "--output=/dev/stdout",
                     str(source)], project)
    if result.returncode != 0 or result.stdout[:4] != b"\x7fELF":
        failures.append("piped /dev/stdout did not stream the artifact")

    actual_tmp = project / "long-actual"
    current = actual_tmp
    for index in range(16):
        current = current / (f"segment-{index:02d}-" + "x" * 24)
        current.mkdir(parents=True)
    long_tmp = project / "long-tmp"
    long_tmp.symlink_to(current, target_is_directory=True)
    if len(str(current.resolve())) <= 512:
        failures.append("long TMPDIR fixture is not actually longer than 512 bytes")
    long_output = project / "long-tmp.elf"
    result = invoke([str(dist / "tc-aot"), "--emit=elf", f"--output={long_output}",
                     str(source)], project, tmpdir=long_tmp)
    if result.returncode != 0:
        failures.append("long canonical TMPDIR failed instead of emitting safely: "
                        f"{result.returncode} {result.stderr!r}")
    else:
        check_elf(long_output, "aarch64-linux-user", failures)

    fd_clang = project / "fd-clang.py"
    fd_clang.write_text(
        "#!/usr/bin/env python3\n"
        "import os, sys\n"
        "leaks = []\n"
        "for fd in range(3, 256):\n"
        "    try:\n"
        "        os.fstat(fd)\n"
        "    except OSError:\n"
        "        continue\n"
        "    leaks.append(fd)\n"
        "if leaks:\n"
        "    raise SystemExit(f'compiler descriptors leaked to clang: {leaks}')\n"
        f"os.execv({clang!r}, [{clang!r}, *sys.argv[1:]])\n",
        encoding="utf-8")
    fd_clang.chmod(0o755)
    fd_output = project / "fd-whitelist.o"
    result = invoke([str(dist / "tc-aot"), f"--cc={fd_clang}", "--emit=obj",
                     f"--output={fd_output}", str(source)], project)
    if result.returncode != 0:
        failures.append("assembler inherited non-whitelisted compiler descriptors: "
                        f"{result.returncode} {result.stderr!r}")
    else:
        check_elf(fd_output, "aarch64-linux-user", failures)

    cleanup_tmp = project / "cleanup-tmp"
    cleanup_tmp.mkdir()
    cleanup_clang = project / "cleanup-clang.py"
    cleanup_clang.write_text(
        "#!/usr/bin/env python3\n"
        "import os, sys\n"
        "os.chmod(os.environ['TMPDIR'], 0o500)\n"
        f"os.execv({clang!r}, [{clang!r}, *sys.argv[1:]])\n",
        encoding="utf-8")
    cleanup_clang.chmod(0o755)
    cleanup_output = project / "cleanup-failure.o"
    identity = privilege.unprivileged_identity()
    if identity is not None:
        work.chmod(0o755)
        privilege.chown_tree(project, identity)
        privilege.chown_tree(cleanup_tmp, identity)
    try:
        result = invoke([str(dist / "tc-aot"), f"--cc={cleanup_clang}",
                         "--emit=obj", f"--output={cleanup_output}", str(source)],
                        project, tmpdir=cleanup_tmp, unprivileged=True)
    finally:
        cleanup_tmp.chmod(0o700)
    if result.returncode != 70 or cleanup_output.exists():
        failures.append("temporary cleanup failure was ignored or published output: "
                        f"{result.returncode} {result.stderr!r}")
    for path in cleanup_tmp.glob("tc-aot-*"):
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()

    closed_stderr = project / "closed-stderr-driver.py"
    closed_stderr.write_text(
        "#!/usr/bin/env python3\n"
        "import os, sys\n"
        "os.close(2)\n"
        f"os.execv({str(dist / 'tc-aot')!r}, "
        f"[{str(dist / 'tc-aot')!r}, *sys.argv[1:]])\n",
        encoding="utf-8")
    closed_stderr.chmod(0o755)
    noisy_clang = project / "noisy-clang.py"
    noisy_clang.write_text(
        "#!/usr/bin/env python3\n"
        "import os, sys\n"
        "os.write(2, b'ASSEMBLER-WARNING\\n')\n"
        f"os.execv({clang!r}, [{clang!r}, *sys.argv[1:]])\n",
        encoding="utf-8")
    noisy_clang.chmod(0o755)
    noisy_output = project / "closed-stderr.o"
    env = dict(os.environ, LC_ALL="C", LANG="C", TZ="UTC", TMPDIR=str(project))
    result = subprocess.run([str(closed_stderr), f"--cc={noisy_clang}",
                             "--emit=obj", f"--output={noisy_output}", str(source)],
                            cwd=project, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=60, check=False)
    if result.returncode != 70 or noisy_output.exists():
        failures.append("child stderr forwarding failure was ignored: "
                        f"{result.returncode} {result.stdout!r} {result.stderr!r}")

    leftovers = (list(project.glob("tc-aot-*")) +
                 list(project.glob("*.tc-tmp-*")) +
                 list(project.glob(".tc-tmp-*")))
    if leftovers:
        failures.append(f"successful publication left temporary files: "
                        f"{[str(path.relative_to(project)) for path in leftovers]}")


def verify_dist(dist: Path, work: Path, resource_paths: list[Path], lld: Path,
                clang: str, receiver_env: dict[str, str], tool_log: Path,
                failures: list[str]) -> None:
    resources = dist / "resources"
    for relative in RESOURCE_PATHS:
        if not (dist / relative).is_file():
            failures.append(f"release layout misses {relative}")
    binary = (dist / "tc-aot").read_bytes()
    for absolute in resource_paths:
        if str(absolute).encode() in binary:
            failures.append(f"tc-aot embeds absolute resource path {absolute}")
    project = work / "project"
    project.mkdir()
    source = project / "main.tc"
    source.write_text(SOURCE, encoding="utf-8")
    for tool in ("tc", "tc-vm"):
        result = invoke([str(dist / tool), "--version"], work)
        if result.returncode != 0 or result.stderr:
            failures.append(f"relocated {tool} --version failed")
    for profile in PROFILES:
        output = project / f"{profile}.elf"
        result = invoke([str(dist / "tc-aot"), f"--profile={profile}",
                         "--emit=elf", f"--output={output}",
                         f"--include={project}", str(source)], work,
                        env_overrides=receiver_env)
        if result.returncode != 0:
            failures.append(f"{profile}: default ELF generation failed: "
                            f"{result.stderr.decode('utf-8', 'replace').strip()}")
        else:
            check_elf(output, profile, failures)
    private = project / "private.elf"
    real_clang = shutil.which(clang) or clang
    private_env = dict(os.environ, LC_ALL="C", LANG="C", TZ="UTC",
                       TMPDIR=str(project),
                       PATH=f"{Path(real_clang).parent}:{lld.parent}:"
                            f"{os.environ.get('PATH', '')}")
    result = subprocess.run(
        [str(dist / "tc-aot"), "--profile=aarch64-baremetal", "--emit=elf",
         f"--output={private}", f"--include={project}", str(source)],
        cwd=project, env=private_env, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, timeout=60, check=False,
        preexec_fn=lambda: os.umask(0o077))
    if result.returncode != 0 or not private.is_file():
        failures.append("umask-private ELF generation failed: "
                        f"{result.returncode} {result.stderr!r}")
    elif (private.stat().st_mode & 0o777) != 0o700:
        failures.append("umask-private ELF mode is "
                        f"{private.stat().st_mode & 0o777:#o}, expected 0o700")
    try:
        calls = tool_log.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        failures.append(f"receiver tool log is unavailable: {error}")
        calls = []
    for name in ("clang", "ld.lld"):
        if calls.count(name) != len(PROFILES):
            failures.append(
                f"receiver PATH tool {name} ran {calls.count(name)} times; "
                f"expected {len(PROFILES)}")

    verify_publication_security(dist, work, lld, clang, failures)

    # Removing packaged resources must fail closed without exposing a host
    # path. Explicit resource options remain independent of them.
    runtimes = resources / "runtimes"
    saved_runtimes = resources / "saved-runtimes"
    runtimes.rename(saved_runtimes)
    missing_output = project / "missing.elf"
    result = invoke([str(dist / "tc-aot"), "--profile=aarch64-baremetal",
                     "--emit=elf", f"--output={missing_output}",
                     f"--include={project}", f"--ld={lld}", str(source)], work)
    if result.returncode != 70 or missing_output.exists():
        failures.append("missing default runtime did not fail closed with exit 70")
    diagnostic = result.stderr.decode("utf-8", "replace")
    for absolute in resource_paths:
        if str(absolute) in diagnostic:
            failures.append(f"resource diagnostic leaks absolute path {absolute}")

    explicit_output = project / "explicit.elf"
    result = invoke([str(dist / "tc-aot"), "--profile=aarch64-baremetal",
                     "--emit=elf", f"--output={explicit_output}",
                     f"--include={project}", f"--ld={lld}",
                     f"--runtime={saved_runtimes / RUNTIMES[1]}", str(source)], work)
    if result.returncode != 0:
        failures.append("explicit --runtime failed with default runtime absent")
    else:
        check_elf(explicit_output, "aarch64-baremetal", failures)

    scripts = resources / "linker-scripts"
    saved_scripts = resources / "saved-linker-scripts"
    scripts.rename(saved_scripts)
    explicit_output = project / "explicit-both.elf"
    result = invoke([str(dist / "tc-aot"), "--profile=aarch64-baremetal",
                     "--emit=elf", f"--output={explicit_output}",
                     f"--include={project}", f"--ld={lld}",
                     f"--runtime={saved_runtimes / RUNTIMES[1]}",
                     f"--linker-script={saved_scripts / LINKER_SCRIPTS[0]}",
                     str(source)], work)
    if result.returncode != 0:
        failures.append("explicit --runtime/--linker-script failed with defaults absent")
    else:
        check_elf(explicit_output, "aarch64-baremetal", failures)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("aot")
    parser.add_argument("tc")
    parser.add_argument("vm")
    parser.add_argument("lld")
    args = parser.parse_args()
    aot = Path(args.aot).resolve()
    driver_dir = aot.parent
    build_dir = next((parent for parent in aot.parents
                      if (parent / "CMakeCache.txt").is_file()), None)
    resource_paths = default_resource_absolute_paths(build_dir)
    clang = receiver_clang()
    lld_value = shutil.which(args.lld)
    if clang is None or lld_value is None:
        print("FAIL: release layout requires clang and ld.lld")
        return 1
    lld = Path(lld_value).absolute()
    failures: list[str] = []
    temp_parent = Path(os.environ.get("TMPDIR", ROOT / ".tmp"))
    temp_parent.mkdir(parents=True, exist_ok=True)
    if privilege.unprivileged_identity() is not None:
        temp_parent.chmod(temp_parent.stat().st_mode | 0o555)
        if (temp_parent.stat().st_mode & 0o555) != 0o555:
            failures.append("temporary parent is not traversable by nobody")
    try:
        with tempfile.TemporaryDirectory(prefix="tc-release-layout-",
                                         dir=temp_parent) as temporary:
            work = Path(temporary)
            dist = work / "dist"
            dist.mkdir()
            for name, source in (("tc-aot", aot), ("tc", Path(args.tc).resolve()),
                                 ("tc-vm", Path(args.vm).resolve())):
                shutil.copy2(source, dist / name)
            shutil.copytree(driver_dir / "resources", dist / "resources")
            # Keep every fixture beneath the project's temporary tree, while
            # moving the executable dist outside the original tools/resources
            # directory and active build tree.
            with tempfile.TemporaryDirectory(prefix="tc-detached-dist-",
                                             dir=temp_parent) as detached:
                relocated = Path(detached) / "outside-original-layout" / "tools"
                relocated.parent.mkdir()
                shutil.move(str(dist), relocated)
                dist = relocated
                if privilege.unprivileged_identity() is not None:
                    # The cleanup-failure case drops privileges and must traverse
                    # both the detached root and the relocated dist parents.
                    Path(detached).chmod(0o755)
                    relocated.parent.chmod(0o755)
                    if (Path(detached).stat().st_mode & 0o555) != 0o555:
                        failures.append("detached release root is not traversable by nobody")
                detached_root = dist.resolve()
                if detached_root.is_relative_to(driver_dir) or (
                        build_dir is not None and
                        detached_root.is_relative_to(build_dir)):
                    failures.append("release dist was not detached from original layout")
                receiver_env, tool_log = receiver_tool_environment(
                    work, clang, lld)
                verify_dist(dist, work, resource_paths, lld, clang, receiver_env,
                            tool_log, failures)
    except (OSError, subprocess.SubprocessError) as error:
        failures.append(f"{type(error).__name__}: {error}")
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        return 1
    print("release.layout: relocated defaults build all four ELF profiles via "
          "receiver PATH tools; explicit resources and path-safe failures verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
