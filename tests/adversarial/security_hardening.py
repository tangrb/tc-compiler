#!/usr/bin/env python3
"""Security regressions for layout, resource budgets and debugger access."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import pwd
import selectors
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
TMP_ROOT = ROOT / ".tmp"
sys.path.insert(0, str(ROOT / "tests" / "tools"))
from vm_gdb_client import GdbClient, GdbClientError  # noqa: E402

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


def check_test_runner_types(tc: str, check) -> None:
    with tempfile.TemporaryDirectory(prefix="sec-", dir=TMP_ROOT) as temporary:
        root = Path(temporary)
        write(root / "tc.project", 'tc-project 1\nname = "security-runner"\n')
        (root / "src").mkdir(parents=True)
        for kind in ("file", "fifo", "socket"):
            tests = root / "tests"
            if tests.exists() or tests.is_symlink():
                tests.unlink()
            if kind == "file":
                tests.write_text("not a directory", encoding="ascii")
            elif kind == "fifo":
                os.mkfifo(tests)
            else:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
                    server.bind(str(tests))
            result = run([tc, "--test"], root)
            check(result.returncode == 2 and result.stdout == b"",
                  f"tests root {kind} failed open: rc={result.returncode} "
                  f"stdout={result.stdout!r} stderr={result.stderr!r}")
        tests.unlink()
        (root / "tests").mkdir()
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            server.bind(str(root / "tests" / "case"))
        result = run([tc, "--test"], root)
        check(result.returncode == 2 and result.stdout == b"" and
              b"test entry is not a real directory" in result.stderr,
              f"socket test entry was not a usage error: rc={result.returncode} "
              f"stdout={result.stdout!r} stderr={result.stderr!r}")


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


def stop_stub(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.kill()
        process.wait(timeout=5)


def check_cross_user_result(stdout: bytes, expected_peer: bytes, check,
                            returncode: int = 0, stderr: bytes = b"") -> None:
    lines = stdout.splitlines()
    check(bool(lines) and lines[0] == expected_peer,
          f"cross-user child did not prove dropped identity: rc={returncode} "
          f"stdout={stdout!r} stderr={stderr!r}")
    check(b"CONNECTED" in lines,
          f"cross-user child could not reach the peer check: rc={returncode} "
          f"stdout={stdout!r} stderr={stderr!r}")
    if b"CONNECTED" in lines:
        response = stdout.split(b"CONNECTED", 1)[1].lstrip(b"\r\n")
        check(response == b"",
              f"cross-user gdb client received a protocol response: "
              f"stdout={stdout!r} stderr={stderr!r}")


def check_cross_user_classifier(check) -> None:
    expected = b"PEER 65534 65534"

    def failures(stdout: bytes) -> list[str]:
        found: list[str] = []

        def capture(condition: bool, message: str) -> None:
            if not condition:
                found.append(message)

        check_cross_user_result(stdout, expected, capture)
        return found

    check(not failures(expected + b"\nCONNECTED\n"),
          "cross-user classifier rejected a valid rejection result")
    check(bool(failures(b"CONNECTED\n")),
          "cross-user classifier accepted a missing dropped-identity proof")
    check(bool(failures(b"PEER 0 0\nCONNECTED\n")),
          "cross-user classifier accepted a wrong peer identity")
    check(bool(failures(expected + b"\n")),
          "cross-user classifier accepted a child that never connected")
    check(bool(failures(expected + b"\nCONNECTED\n2b")),
          "cross-user classifier accepted an acknowledgement")
    check(bool(failures(expected + b"\nCONNECTED\n2d")),
          "cross-user classifier accepted a negative acknowledgement")


def check_gdb_same_user(base: Path, vm: str, check) -> None:
    root = base / "gdb-same-user"
    process, port, socket_path = start_stub(root, vm)
    client = GdbClient(port, path=socket_path)
    try:
        if socket_path is not None:
            parent_mode = stat.S_IMODE(Path(socket_path).parent.stat().st_mode)
            check(parent_mode == 0o700,
                  f"macOS gdb socket directory is private: mode={parent_mode:o}")
        client.connect()
        check(client.send_packet(b"qSupported").startswith(b"PacketSize="),
              "same-user gdb client is accepted")
    finally:
        client.close()
        stop_stub(process)


def encode_gdb_endpoint(socket_path: str | None, port: int | None) -> tuple[int, str]:
    if socket_path is not None:
        return socket.AF_UNIX, json.dumps(
            {"path": socket_path}, separators=(",", ":"))
    if port is None:
        raise ValueError("TCP GDB endpoint requires a port")
    return socket.AF_INET, json.dumps(
        {"host": "127.0.0.1", "port": port}, separators=(",", ":"))


def check_gdb_endpoint_encoding(check) -> None:
    family, endpoint = encode_gdb_endpoint("/tmp/gdb.sock", None)
    check(family == socket.AF_UNIX and json.loads(endpoint) == {"path": "/tmp/gdb.sock"},
          "Unix GDB endpoint encoding is invalid")
    family, endpoint = encode_gdb_endpoint(None, 12345)
    check(family == socket.AF_INET and
          json.loads(endpoint) == {"host": "127.0.0.1", "port": 12345},
          "TCP GDB endpoint encoding is invalid")
    try:
        encode_gdb_endpoint(None, None)
    except ValueError:
        pass
    else:
        check(False, "TCP GDB endpoint accepted a missing port")


def check_gdb_cross_user(base: Path, vm: str, check, require: bool) -> None:
    if os.geteuid() != 0:
        print("GDB cross-user: NOT_RUN (requires root; privileged CI must run "
              "--require-cross-user)")
        if require:
            check(False, "cross-user gdb rejection requires root")
        return
    root = base / "gdb-cross-user"
    process, port, socket_path = start_stub(root, vm)
    original_socket_mode = None
    original_directory_modes: dict[Path, int] = {}
    try:
        account = pwd.getpwnam("nobody")
        check(account.pw_uid != 0 and account.pw_gid != 0,
              "nobody account must not retain root identity")
        if socket_path is not None:
            original_socket_mode = stat.S_IMODE(Path(socket_path).stat().st_mode)
            for directory in (base, root, Path(socket_path).parent):
                if directory not in original_directory_modes:
                    original_directory_modes[directory] = stat.S_IMODE(
                        directory.stat().st_mode)
                    os.chmod(directory, 0o711)
            os.chmod(socket_path, 0o777)
        family, endpoint = encode_gdb_endpoint(socket_path, port)
        payload = b"qSupported"
        frame = b"$" + payload + b"#" + f"{sum(payload) & 0xff:02x}".encode()
        code = (
            "import json,os,socket,sys;"
            "os.setgroups([]);os.setgid(int(sys.argv[3]));os.setuid(int(sys.argv[4]));"
            "print('PEER',os.geteuid(),os.getegid(),flush=True);"
            "endpoint=json.loads(sys.argv[2]);"
            "s=socket.socket(int(sys.argv[1]),socket.SOCK_STREAM);"
            "s.settimeout(2);"
            "target=endpoint['path'] if int(sys.argv[1]) == socket.AF_UNIX "
            "else (endpoint['host'],endpoint['port']);"
            "s.connect(target);"
            "print('CONNECTED',flush=True);"
            "s.sendall(bytes.fromhex(sys.argv[5]));"
            "data=s.recv(1);sys.stdout.write(data.hex())"
        )
        result = subprocess.run(
            [sys.executable, "-c", code, str(int(family)), endpoint,
             str(account.pw_gid), str(account.pw_uid), frame.hex()],
            cwd="/tmp", capture_output=True, timeout=10)
        expected_peer = f"PEER {account.pw_uid} {account.pw_gid}".encode()
        check_cross_user_result(result.stdout, expected_peer, check,
                                result.returncode, result.stderr)
        client = GdbClient(port, path=socket_path)
        try:
            client.connect()
            check(client.send_packet(b"qSupported").startswith(b"PacketSize="),
                  "same-user gdb client remains accepted after cross-user rejection")
        finally:
            client.close()
    finally:
        if socket_path is not None:
            if original_socket_mode is not None and Path(socket_path).exists():
                os.chmod(socket_path, original_socket_mode)
            for directory, mode in reversed(list(original_directory_modes.items())):
                if directory.exists():
                    os.chmod(directory, mode)
        stop_stub(process)


def check_gdb_exit(base: Path, vm: str, check) -> None:
    root = base / "gdb-exit"
    process, port, socket_path = start_stub(root, vm)
    client = GdbClient(port, path=socket_path)
    try:
        client.connect()
        check(client.send_packet(b"D") == b"OK", "same-user gdb client detaches")
        client.close()
        process.wait(timeout=10)
        check(process.returncode == 0,
              f"gdb stub exits cleanly: rc={process.returncode}")
        if socket_path is not None:
            check(not Path(socket_path).exists(),
                  "gdb Unix socket is removed on exit")
        if sys.platform == "darwin" or sys.platform.startswith("linux"):
            journal = root / "journal"
            result = run([vm, "--gdb=1234",
                          f"--gdb-stdout-journal={journal}", "main.tc"], root)
            check(result.returncode == 2,
                  f"Unix-socket host rejects explicit gdb port: rc={result.returncode}")
    finally:
        client.close()
        stop_stub(process)


def check_gdb_access(base: Path, vm: str, check, require_cross_user: bool) -> None:
    if sys.platform.startswith("linux"):
        try:
            left, right = socket.socketpair()
            with left, right:
                credential = left.getsockopt(
                    socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
                pid, uid, gid = struct.unpack("3i", credential)
                check(pid > 0 and uid >= 0 and gid >= 0,
                      "GDB infrastructure blocked: SO_PEERCRED returned "
                      f"pid={pid} uid={uid} gid={gid}")
                if pid <= 0 or uid < 0 or gid < 0:
                    return
        except (OSError, AttributeError) as error:
            check(False, f"GDB infrastructure blocked: SO_PEERCRED failed: {error}")
            return
    for name, function in (
            ("same-user", lambda: check_gdb_same_user(base, vm, check)),
            ("cross-user", lambda: check_gdb_cross_user(
                base, vm, check, require_cross_user)),
            ("detach/exit", lambda: check_gdb_exit(base, vm, check))):
        try:
            function()
        except (AssertionError, GdbClientError, OSError, subprocess.SubprocessError,
                KeyError) as error:
            check(False, f"GDB {name} infrastructure/behavior failure: {error}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gdb-peer-only", action="store_true")
    parser.add_argument("--require-cross-user", action="store_true")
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
        check_gdb_endpoint_encoding(check)
        check_cross_user_classifier(check)
        if not args.gdb_peer_only:
            check_huge_layout(base, vm, aot, check)
            check_import_budget(base, vm, check)
            check_diagnostic_budget(base, vm, check)
            check_linear_names(base, vm, check)
            check_sidecar_limit(base, tc, check)
            check_test_runner_types(tc, check)
        check_gdb_access(base, vm, check, args.require_cross_user)

    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        print(f"security hardening: {checks - len(failures)}/{checks}")
        return 1
    print(f"security hardening: {checks}/{checks}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
