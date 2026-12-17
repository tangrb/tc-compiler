#!/usr/bin/env python3
"""Security regressions for layout, resource budgets and debugger access."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import pwd
import selectors
import socket
import stat
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
TMP_ROOT = ROOT / ".tmp"
sys.path.insert(0, str(ROOT / "tests" / "tools"))
from vm_gdb_client import GdbClient  # noqa: E402

HUGE_LIB = """#lib
public struct S then
var a: uint8 @padding(18446744073709551613)
var b: uint8
end
public func victim(s: S) void then
_ = return
end
public func run() void then
var s: S = make S, 0, 0
_ = call Self.victim, s
end
"""
HUGE_ROOT = "#program\nimport lib\n_ = call lib.run\n"
SIMPLE = "#program\n_ = writeln int32, 1\n"


def environment(tmp: Path) -> dict[str, str]:
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "TMPDIR": str(tmp)})
    return env


def run(command: list[str], cwd: Path, timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, capture_output=True,
                          timeout=timeout, env=environment(cwd))


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="ascii")


def check_huge_layout(base: Path, vm: str, aot: str, check) -> None:
    root = base / "huge-layout"
    write(root / "lib.tc", HUGE_LIB)
    write(root / "root.tc", HUGE_ROOT)
    static_result = run([vm, "--static-only", "root.tc"], root)
    check(static_result.returncode == 0,
          f"huge layout remains representable during static-only: rc={static_result.returncode}")
    result = run([vm, "root.tc"], root)
    check(result.returncode == 71 and result.stdout == b"",
          f"huge layout VM fails closed: rc={result.returncode} "
          f"stderr={result.stderr!r}")
    for emit in ("asm", "obj", "elf"):
        output = root / f"out.{emit}"
        result = run([aot, f"--emit={emit}", f"--output={output}", "root.tc"], root)
        check(result.returncode == 71 and not output.exists(),
              f"huge layout AOT {emit} fails closed: rc={result.returncode} "
              f"stderr={result.stderr!r}")
    for profile in ("arm32-baremetal", "riscv32-baremetal"):
        result = run([aot, f"--profile={profile}", "--emit=asm",
                      f"--output={root / (profile + '.s')}", "root.tc"], root)
        check(result.returncode == 1 and b"TC_CE_LAYOUT_OVERFLOW" in result.stderr,
              f"huge layout {profile} fails closed: rc={result.returncode} "
              f"stderr={result.stderr!r}")


def check_import_budget(base: Path, vm: str, check) -> None:
    root = base / "import-depth"
    depth = 300
    write(root / "root.tc", "#program\nimport m0\n")
    for index in range(depth):
        text = "#lib\n"
        if index + 1 < depth:
            text += f"import m{index + 1}\n"
        else:
            text += "public const K: int32 = 1\n"
        write(root / f"m{index}.tc", text)
    result = run([vm, "--sem-only", "root.tc"], root)
    check(result.returncode == 71,
          f"import depth budget fails closed: rc={result.returncode} "
          f"stderr={result.stderr!r}")


def check_diagnostic_budget(base: Path, vm: str, check) -> None:
    root = base / "diagnostic-budget"
    write(root / "root.tc", "#program\n" + "const x: int32 = 1\n" * 4200)
    result = run([vm, "--sem-only", "root.tc"], root)
    check(result.returncode == 71,
          f"diagnostic budget fails closed: rc={result.returncode} "
          f"stderr={result.stderr!r}")


def check_linear_names(base: Path, vm: str, check) -> None:
    root = base / "linear-names"
    write(root / "members.tc", "#program\n" + "".join(
        f"const c{index}: int32 = 1\n" for index in range(100000)))
    result = run([vm, "--sem-only", "members.tc"], root, timeout=180)
    check(result.returncode == 0,
          f"100k unique members remain accepted: rc={result.returncode} "
          f"stderr={result.stderr!r}")
    write(root / "labels.tc", "#program\n" + "".join(
        f"label L{index}:\n" for index in range(20000)) +
        "_ = writeln int32, 0\n")
    result = run([vm, "--sem-only", "labels.tc"], root, timeout=60)
    check(result.returncode == 0,
          f"20k unique labels remain accepted: rc={result.returncode} "
          f"stderr={result.stderr!r}")


def check_sidecar_limit(base: Path, tc: str, check) -> None:
    root = base / "sidecar-limit"
    write(root / "tc.project", 'tc-project 1\nname = "security"\n')
    write(root / "tests" / "case" / "main.tc", SIMPLE)
    sidecar = root / "tests" / "case" / "stdout.bin"
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    with sidecar.open("wb") as stream:
        stream.truncate(64 * 1024 * 1024 + 1)
    result = run([tc, "--test"], root)
    check(result.returncode == 2 and b"sidecar exceeds 64 MiB" in result.stderr,
          f"binary sidecar limit fails closed: rc={result.returncode} "
          f"stderr={result.stderr!r}")


def start_stub(root: Path, vm: str) -> tuple[subprocess.Popen, int | None, str | None]:
    write(root / "tc.project", 'tc-project 1\nname = "security-gdb"\n')
    write(root / "main.tc", SIMPLE)
    journal = root / "journal"
    journal.mkdir()
    process = subprocess.Popen(
        [vm, "--gdb", f"--gdb-stdout-journal={journal}", "main.tc"],
        cwd=root, env=environment(root), stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    selector = selectors.DefaultSelector()
    assert process.stderr is not None
    selector.register(process.stderr, selectors.EVENT_READ)
    banner = bytearray()
    deadline = time.monotonic() + 10
    try:
        while b"\n" not in banner:
            if process.poll() is not None:
                raise AssertionError(f"gdb stub exited early: {process.communicate()!r}")
            if time.monotonic() >= deadline:
                raise AssertionError(f"gdb stub did not report a listener: {banner!r}")
            for key, _ in selector.select(0.2):
                banner.extend(os.read(key.fd, 4096))
    finally:
        selector.close()
    import re
    tcp = re.search(rb"gdbstub on 127\.0\.0\.1:([0-9]+)\n", banner)
    unix = re.search(rb"gdbstub on unix:([^\n]+)\n", banner)
    if unix is not None:
        return process, None, os.fsdecode(unix.group(1))
    if tcp is not None:
        return process, int(tcp.group(1)), None
    raise AssertionError(f"invalid gdb stub banner: {banner!r}")


def check_gdb_access(base: Path, vm: str, check) -> None:
    root = base / "gdb-access"
    process, port, socket_path = start_stub(root, vm)
    try:
        if socket_path is not None:
            parent_mode = stat.S_IMODE(Path(socket_path).parent.stat().st_mode)
            check(parent_mode == 0o700,
                  f"macOS gdb socket directory is private: mode={parent_mode:o}")
        client = GdbClient(port, path=socket_path)
        client.connect()
        check(client.send_packet(b"qSupported").startswith(b"PacketSize="),
              "same-user gdb client is accepted")
        client.close()

        if os.geteuid() == 0:
            account = pwd.getpwnam("nobody")
            endpoint = socket_path if socket_path is not None else f"127.0.0.1:{port}"
            family = socket.AF_UNIX if socket_path is not None else socket.AF_INET
            payload = b"qSupported"
            frame = b"$" + payload + b"#" + f"{sum(payload) & 0xff:02x}".encode()
            code = (
                "import socket,sys;"
                "s=socket.socket(int(sys.argv[1]),socket.SOCK_STREAM);"
                "s.settimeout(2);s.connect(sys.argv[2]);"
                "s.sendall(bytes.fromhex(sys.argv[3]));"
                "data=s.recv(1);sys.stdout.write(data.hex())"
            )
            def drop_privileges() -> None:
                os.setgroups([])
                os.setgid(account.pw_gid)
                os.setuid(account.pw_uid)
            result = subprocess.run(
                [sys.executable, "-c", code, str(int(family)), endpoint,
                 frame.hex()], cwd="/tmp", capture_output=True, timeout=10,
                preexec_fn=drop_privileges)
            check(result.returncode != 0 or result.stdout != b"2b",
                  f"cross-user gdb client is rejected: rc={result.returncode} "
                  f"stdout={result.stdout!r} stderr={result.stderr!r}")

        if sys.platform == "darwin":
            journal = root / "journal"
            result = run([vm, "--gdb=1234",
                          f"--gdb-stdout-journal={journal}", "main.tc"], root)
            check(result.returncode == 2,
                  f"macOS rejects explicit gdb TCP port: rc={result.returncode}")

        client = GdbClient(port, path=socket_path)
        client.connect()
        check(client.send_packet(b"D") == b"OK", "same-user gdb client detaches")
        client.close()
        process.wait(timeout=10)
        check(process.returncode == 0,
              f"gdb stub exits cleanly: rc={process.returncode}")
        if socket_path is not None:
            check(not Path(socket_path).exists(),
                  "gdb Unix socket is removed on exit")
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tc_vm")
    parser.add_argument("tc_aot")
    parser.add_argument("tc")
    args = parser.parse_args()
    vm = str(Path(args.tc_vm).resolve())
    aot = str(Path(args.tc_aot).resolve())
    tc = str(Path(args.tc).resolve())
    TMP_ROOT.mkdir(exist_ok=True)
    failures: list[str] = []
    checks = 0

    def check(condition: bool, message: str) -> None:
        nonlocal checks
        checks += 1
        if not condition:
            failures.append(message)

    with tempfile.TemporaryDirectory(prefix="adversarial-security-", dir=TMP_ROOT) as temporary:
        base = Path(temporary)
        check_huge_layout(base, vm, aot, check)
        check_import_budget(base, vm, check)
        check_diagnostic_budget(base, vm, check)
        check_linear_names(base, vm, check)
        check_sidecar_limit(base, tc, check)
        check_gdb_access(base, vm, check)

    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        print(f"security hardening: {checks - len(failures)}/{checks}")
        return 1
    print(f"security hardening: {checks}/{checks}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
