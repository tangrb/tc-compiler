#!/usr/bin/env python3
"""G17a module-path adversaries and formal source mutations."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
TMP_ROOT = ROOT / ".tmp"
sys.path.insert(0, str(ROOT / "tests"))
import toolchain  # noqa: E402

toolchain.install()


class AdversaryError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AdversaryError(message)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write(path: Path, data: str | bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data, encoding="utf-8")
    return path


def project(root: Path, sources: list[str] | None = None, version: int = 2,
            includes: list[str] | None = None) -> Path:
    lines = [f"tc-project {version}", f'name = "{root.name}"']
    if sources is None and version == 2:
        sources = ["src"]
    lines.extend(f'source = "{value}"' for value in (sources or []))
    lines.extend(f'include = "{value}"' for value in (includes or []))
    lines.append('profile = "aarch64-linux-user"')
    write(root / "tc.project", "\n".join(lines) + "\n")
    return root


def run_vm(vm: str, args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "TMPDIR": str(TMP_ROOT)})
    return subprocess.run([vm, *args], cwd=cwd, env=env, capture_output=True,
                          timeout=30, check=False)


def run_tool(tool: str, args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "TMPDIR": str(TMP_ROOT)})
    return subprocess.run([tool, *args], cwd=cwd, env=env, capture_output=True,
                          timeout=30, check=False)


def library(value: int) -> str:
    return ("#lib\npublic func f() int32 then\n"
            f"_ = return {value}\nend\n")


def static_library() -> str:
    return """#lib
public static var counter: int32 = 0
public func f() int32 then
Self.counter = add int32, Self.counter, 1
_ = return Self.counter
end
"""


def behavior_checks(vm: str, base: Path) -> None:
    root = project(base / "std-shadow")
    write(root / "src/std/probe.tc",
          "#lib\npublic func f() int32 then\n_ = return 99\nend\n")
    main = write(root / "src/main.tc", "#program\nimport std.probe\n")
    result = run_vm(vm, ["--sem-only", str(main)], base)
    require(result.returncode == 1 and b"TC_CE_IMPORT_NOT_FOUND" in result.stderr,
            f"user std path shadowed private root: {result.stderr!r}")

    root = project(base / "dotted")
    write(root / "src/a/b.tc",
          "#lib\npublic func f() int32 then\n_ = return 5\nend\n")
    main = write(root / "src/main.tc",
                 "#program\nimport a.b\nvar x: int32 = call a.b.f\n"
                 "_ = writeln int32, x\n")
    result = run_vm(vm, [str(main)], base)
    require(result.returncode == 0 and result.stdout == b"5\n",
            f"dotted import was flattened or misresolved: {result.stderr!r}")

    root = project(base / "escape")
    write(root / "outside/b.tc",
          "#lib\npublic func f() int32 then\n_ = return 6\nend\n")
    (root / "src").mkdir(parents=True)
    (root / "src/a").symlink_to(root / "outside", target_is_directory=True)
    main = write(root / "src/main.tc",
                 "#program\nimport a.b\nvar x: int32 = call a.b.f\n"
                 "_ = writeln int32, x\n")
    result = run_vm(vm, [str(main)], base)
    require(result.returncode == 70 and result.stdout == b"",
            f"intermediate symlink escaped source root: {result.stderr!r}")

    root = project(base / "shared")
    write(root / "src/a/b.tc",
          "#lib\npublic func f() int32 then\n_ = return 7\nend\n")
    write(root / "src/a/c.tc",
          "#lib\npublic func f() int32 then\n_ = return 8\nend\n")
    main = write(root / "src/main.tc",
                 "#program\nimport a.b\nimport a.c\n"
                 "var x: int32 = call a.b.f\nvar y: int32 = call a.c.f\n"
                 "_ = writeln int32, x\n_ = writeln int32, y\n")
    result = run_vm(vm, [str(main)], base)
    require(result.returncode == 0 and result.stdout == b"7\n8\n",
            f"shared prefix was rejected: {result.stderr!r}")

    conflict = write(root / "src/main.tc",
                     "#program\nimport a.b\nvar a: int32 = copy int32, 0\n")
    result = run_vm(vm, ["--sem-only", str(conflict)], base)
    require(result.returncode == 1 and
            b"TC_CE_IMPORT_NAME_CONFLICT" in result.stderr,
            f"prefix conflict was missed: {result.stderr!r}")

    missing = write(root / "src/main.tc", "#program\nimport a.missing\n")
    result = run_vm(vm, ["--sem-only", str(missing)], base)
    require(result.returncode == 1 and b"TC_CE_IMPORT_NOT_FOUND" in result.stderr,
            f"diagnostic code drifted: {result.stderr!r}")

    root = project(base / "hardlink-storage")
    write(root / "src/a/b.tc", static_library())
    (root / "src/c").mkdir(parents=True)
    os.link(root / "src/a/b.tc", root / "src/c/d.tc")
    main = write(root / "src/main.tc", """#program
import a.b
import c.d
var x: int32 = call a.b.f
var y: int32 = call c.d.f
var z: int32 = call a.b.f
_ = writeln int32, x
_ = writeln int32, y
_ = writeln int32, z
""")
    result = run_vm(vm, [str(main)], base)
    require(result.returncode == 0 and result.stdout == b"1\n1\n2\n",
             f"hardlink dirents shared static storage: {result.stderr!r}")

    root = project(base / "shared-storage")
    write(root / "src/a/b.tc", static_library())
    write(root / "src/a/c.tc", """#lib
import a.b
public func f() int32 then
var x: int32 = call a.b.f
_ = return x
end
""")
    write(root / "src/a/d.tc", """#lib
import a.b
public func f() int32 then
var x: int32 = call a.b.f
_ = return x
end
""")
    main = write(root / "src/main.tc", """#program
import a.c
import a.d
var x: int32 = call a.c.f
var y: int32 = call a.d.f
_ = writeln int32, x
_ = writeln int32, y
""")
    result = run_vm(vm, [str(main)], base)
    require(result.returncode == 0 and result.stdout == b"1\n2\n",
             f"shared module instance lost static storage: {result.stderr!r}")

    root = project(base / "nested-roots", ["src", "src/a"])
    write(root / "src/a/b/c.tc", library(7))
    main = write(root / "src/main.tc", "#program\nimport a.b.c\nimport b.c\n")
    result = run_vm(vm, ["--sem-only", str(main)], base)
    require(result.returncode == 2 and result.stdout == b"",
             f"one instance acquired two package paths: {result.stderr!r}")

    root = project(base / "alias-duplicate")
    write(root / "src/a/b.tc", library(7))
    (root / "src/b.tc").symlink_to(root / "src/a/b.tc")
    main = write(root / "src/main.tc", "#program\nimport a.b\nimport b\n")
    result = run_vm(vm, ["--sem-only", str(main)], base)
    require(result.returncode == 1 and b"TC_CE_DUPLICATE_IMPORT" in result.stderr and
             b"src/main.tc:3:8" in result.stderr and
             b"src/main.tc:2:10" in result.stderr,
             f"aliased duplicate import was not classified: {result.stderr!r}")

    root = project(base / "mixed-prefix")
    write(root / "src/a.tc", library(7))
    write(root / "src/a/b.tc", library(8))
    main = write(root / "src/main.tc", """#program
import a
import a.b
var x: int32 = call a.f
var y: int32 = call a.b.f
_ = writeln int32, x
_ = writeln int32, y
""")
    result = run_vm(vm, [str(main)], base)
    require(result.returncode == 0 and result.stdout == b"7\n8\n",
             f"single and dotted shared prefix misresolved: {result.stderr!r}")

    root = project(base / "program-target")
    write(root / "src/a/b.tc", "#program\nimport missing.child\n")
    main = write(root / "src/main.tc", "#program\nimport a.b\n")
    result = run_vm(vm, ["--sem-only", str(main)], base)
    require(result.returncode == 1 and b"TC_CE_IMPORT_NOT_LIB" in result.stderr and
             b"TC_CE_IMPORT_NOT_FOUND" not in result.stderr,
             f"program target imports were discovered: {result.stderr!r}")

    root = project(base / "final-symlink", ["first", "second"])
    write(root / "real/b.tc", library(7))
    (root / "first/a").mkdir(parents=True)
    (root / "first/a/b.tc").symlink_to(root / "real/b.tc")
    write(root / "second/a/b.tc", library(8))
    main = write(root / "main-file.tc", """#program
import a.b
var x: int32 = call a.b.f
_ = writeln int32, x
""")
    result = run_vm(vm, [str(main)], base)
    require(result.returncode == 0 and result.stdout == b"7\n",
             f"final symlink or non-identifier root failed: {result.stderr!r}")
    (root / "first/a/b.tc").unlink()
    (root / "first/a/b.tc").symlink_to(root / "real/missing.tc")
    result = run_vm(vm, [str(main)], base)
    require(result.returncode == 70 and b"first/a/b.tc" in result.stderr,
             f"dangling observed candidate fell back: {result.stderr!r}")

    root = project(base / "reserved-not-global")
    write(root / "src/a/std/b.tc", library(9))
    main = write(root / "src/main.tc", """#program
import a.std.b
var x: int32 = call a.std.b.f
_ = writeln int32, x
""")
    result = run_vm(vm, [str(main)], base)
    require(result.returncode == 0 and result.stdout == b"9\n",
             f"std was reserved outside the first component: {result.stderr!r}")


def surface_checks(vm: str, tc: str, aot: str, base: Path) -> None:
    root = project(base / "v1-invalid-src", [], version=1, includes=["vendor"])
    write(root / "src", "not a directory\n")
    write(root / "vendor/m.tc", library(9))
    main = write(root / "main.tc", """#program
import m
var x: int32 = call m.f
_ = writeln int32, x
""")
    result = run_tool(vm, [str(main)], root)
    require(result.returncode == 0 and result.stdout == b"9\n",
             f"v1 single import was blocked by unused src: {result.stderr!r}")
    output = root / "v1.s"
    result = run_tool(aot, ["--emit=asm", f"--output={output}", str(main)], root)
    require(result.returncode == 0 and output.is_file(),
             f"AOT v1 single import was blocked by unused src: {result.stderr!r}")
    write(root / "tests/smoke/main.tc", main.read_text())
    write(root / "tests/smoke/stdout.bin", b"9\n")
    result = run_tool(tc, ["--test"], root)
    require(result.returncode == 0 and b"1 passed, 0 failed\n" in result.stdout,
             f"tc --test v1 single import was blocked by unused src: "
             f"{result.stderr!r}")
    write(root / "tests/smoke/main.tc", "#program\nimport a.b\n")
    result = run_tool(tc, ["--test"], root)
    require(result.returncode == 2,
             f"tc --test v1 dotted import accepted invalid src: {result.stderr!r}")
    dotted = write(root / "dotted.tc", "#program\nimport a.b\n")
    result = run_tool(vm, ["--sem-only", str(dotted)], root)
    require(result.returncode == 2,
             f"v1 dotted import accepted invalid src: {result.stderr!r}")
    rejected = root / "rejected.s"
    result = run_tool(aot, ["--emit=asm", f"--output={rejected}", str(dotted)], root)
    require(result.returncode == 2 and not rejected.exists(),
             f"AOT v1 dotted import published or misclassified invalid src: "
             f"{result.stderr!r}")

    root = project(base / "runner-first-match", [], includes=["first", "second"])
    write(root / "first/m.tc", library(12))
    (root / "second").mkdir(parents=True)
    (root / "second/m.tc").symlink_to(root / "second/m.tc")
    write(root / "tests/smoke/main.tc", """#program
import m
var x: int32 = call m.f
_ = writeln int32, x
""")
    write(root / "tests/smoke/stdout.bin", b"12\n")
    result = run_tool(tc, ["--test"], root)
    require(result.returncode == 0 and b"1 passed, 0 failed\n" in result.stdout,
             f"test preflight passed the first include match: {result.stderr!r}")

    root = project(base / "runner-test-isolation", [], includes=["vendor"])
    write(root / "vendor/m.tc", library(13))
    write(root / "tests/a/main.tc", """#program
import m
var x: int32 = call m.f
_ = writeln int32, x
""")
    write(root / "tests/a/stdout.bin", b"13\n")
    write(root / "tests/b/main.tc", "#program\n")
    write(root / "tests/b/stdout.bin", b"")
    (root / "tests/b/m.tc").symlink_to(root / "tests/b/m.tc")
    result = run_tool(tc, ["--test"], root)
    require(result.returncode == 0 and b"2 passed, 0 failed\n" in result.stdout,
             f"test preflight searched another test directory: {result.stderr!r}")

    root = project(base / "runner-per-test-helpers", [], includes=["vendor"])
    write(root / "vendor/lib.tc", """#lib
import helper
public func f() int32 then
var x: int32 = call helper.f
_ = return x
end
""")
    for name, value in (("a", 21), ("b", 22)):
        write(root / f"tests/{name}/helper.tc", library(value))
        write(root / f"tests/{name}/main.tc", """#program
import lib
var x: int32 = call lib.f
_ = writeln int32, x
""")
        write(root / f"tests/{name}/stdout.bin", f"{value}\n".encode())
    result = run_tool(tc, ["--test"], root)
    require(result.returncode == 0 and b"2 passed, 0 failed\n" in result.stdout,
             f"per-test helper fixtures are invalid: {result.stderr!r}")
    alias = root / "tests/b/helper.tc"
    before = alias.read_bytes()
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "TMPDIR": str(TMP_ROOT)})
    with alias.open("ab") as sink:
        result = subprocess.run([tc, "--test"], cwd=root, env=env, stdout=sink,
                                stderr=subprocess.PIPE, timeout=30, check=False)
    require(result.returncode != 0 and alias.read_bytes() == before,
             f"per-test helper escaped stdout alias protection: "
             f"{result.returncode} {result.stderr!r}")

    root = project(base / "runner-source-order")
    write(root / "src/pkg/util.tc", library(31))
    write(root / "tests/smoke/pkg/util.tc", library(99))
    write(root / "tests/smoke/main.tc", """#program
import pkg.util
var x: int32 = call pkg.util.f
_ = writeln int32, x
""")
    write(root / "tests/smoke/stdout.bin", b"31\n")
    result = run_tool(tc, ["--test"], root)
    require(result.returncode == 0 and b"1 passed, 0 failed\n" in result.stdout,
             f"test source root did not remain last: {result.stderr!r}")

    root = project(base / "stdlib-budget", [f"s{i}" for i in range(32)])
    main = write(root / "main.tc", "#program\nimport std.missing\n")
    result = run_tool(vm, ["--sem-only", str(main)], root)
    require(result.returncode == 2,
             f"private stdlib root escaped shared root budget: {result.stderr!r}")
    root = project(base / "stdlib-budget-once", [f"s{i}" for i in range(31)])
    main = write(root / "main.tc",
                 "#program\nimport std.missing\nimport std.missing\n")
    result = run_tool(vm, ["--sem-only", str(main)], root)
    require(result.returncode == 1 and b"TC_CE_IMPORT_NOT_FOUND" in result.stderr,
             f"repeated std use double-counted the private root: {result.stderr!r}")

    root = project(base / "v1-root-budget", [], version=1,
                   includes=[f"i{i}" for i in range(32)])
    write(root / "i0/m.tc", library(32))
    single = write(root / "single.tc", """#program
import m
var x: int32 = call m.f
_ = writeln int32, x
""")
    result = run_tool(vm, [str(single)], root)
    require(result.returncode == 0 and result.stdout == b"32\n",
             f"v1 single import counted an unused source root: {result.stderr!r}")
    dotted = write(root / "dotted.tc", "#program\nimport a.b\n")
    result = run_tool(vm, ["--sem-only", str(dotted)], root)
    require(result.returncode == 2,
             f"v1 implicit source root escaped shared budget: {result.stderr!r}")

    root = project(base / "root-types", ["missing", "valid"])
    write(root / "valid/a/b.tc", library(41))
    main = write(root / "main.tc", """#program
import a.b
var x: int32 = call a.b.f
_ = writeln int32, x
""")
    result = run_tool(vm, [str(main)], root)
    require(result.returncode == 0 and result.stdout == b"41\n",
             f"missing source root was not an empty candidate: {result.stderr!r}")
    write(root / "file-root", "not a directory\n")
    project(root, ["file-root", "valid"])
    result = run_tool(vm, ["--sem-only", str(main)], root)
    require(result.returncode == 2,
             f"non-directory source root was skipped: {result.stderr!r}")
    root = project(base / "duplicate-root-budget", ["same"] * 33)
    main = write(root / "main.tc", "#program\n")
    result = run_tool(vm, ["--sem-only", str(main)], root)
    require(result.returncode == 2,
             f"duplicate roots were silently deduplicated: {result.stderr!r}")

    root = project(base / "source-root-symlink", ["link"])
    write(root / "real/a/b.tc", library(42))
    (root / "link").symlink_to(root / "real", target_is_directory=True)
    main = write(root / "main.tc", """#program
import a.b
var x: int32 = call a.b.f
_ = writeln int32, x
""")
    result = run_tool(vm, [str(main)], root)
    require(result.returncode == 0 and result.stdout == b"42\n",
             f"source root symlink was not canonicalized: {result.stderr!r}")

    root = project(base / "aot-nested-alias")
    imported = write(root / "src/a/b.tc", "#lib\nimport c.d\n")
    write(root / "src/c/d.tc", library(43))
    main = write(root / "src/main.tc", "#program\nimport a.b\nvar x: int32 =\n")
    before = imported.read_bytes()
    result = run_tool(aot, ["--emit=asm", f"--output={imported}", str(main)], root)
    require(result.returncode == 2 and imported.read_bytes() == before,
             f"AOT nested import output alias was not rejected: {result.stderr!r}")


MUTANTS = [
    {
        "id": "G17-MUT-04", "target": "SLI identity forgery",
        "expected_failure": "用户同名模块/路径不得启用 SLI。",
        "file": "src/driver/frontend_driver.c",
        "old": "    root_source.stdlib_root = paths->stdlib_root;\n"
               "    root_source.stdlib_fd = paths->stdlib_fd;",
        "new": "    root_source.stdlib_root = paths->implicit_source;\n"
               "    root_source.stdlib_fd = paths->implicit_source_fd;",
    },
    {
        "id": "G17-MUT-09", "target": "dotted import flattened",
        "expected_failure": "a.b 不得被错误映射为平铺文件名。",
        "file": "src/frontend/module.c",
        "old": "    for (i = 1u; i < ncomponents; i++) {\n"
               "        char *next = tc_path_join(relative, components[i]);\n"
               "        free(relative);\n"
               "        if (next == NULL) {\n"
               "            return NULL;\n"
               "        }\n"
               "        relative = next;\n"
               "    }",
        "new": "    (void)i;",
    },
    {
        "id": "G17-MUT-10", "target": "intermediate symlink escape",
        "expected_failure": "中间目录 symlink 不得逃逸已绑定根。",
        "file": "src/frontend/module.c",
        "old": "        if (S_ISLNK(st.st_mode) || !S_ISDIR(st.st_mode)) {\n"
               "            (void)close(dir_fd);\n"
               "            return TC_IMPORT_IO;\n"
               "        }\n"
               "        next_fd = tc_fd_openat(dir_fd, components[i],\n"
               "                               O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);",
        "new": "        (void)st;\n"
               "        next_fd = tc_fd_openat(dir_fd, components[i],\n"
               "                               O_RDONLY | O_DIRECTORY | O_CLOEXEC);",
    },
    {
        "id": "G17-MUT-11", "target": "stdlib root shadow",
        "expected_failure": "用户路径不得覆盖 std.* 私有根。",
        "file": "src/frontend/module.c",
        "old": "    is_std = strcmp(components[0], \"std\") == 0;",
        "new": "    is_std = 0;",
    },
    {
        "id": "G17-MUT-12", "target": "shared prefix duplicate",
        "expected_failure": "a.b 与 a.c 不得被误报重复导入。",
        "file": "src/frontend/sem.c",
        "old": "        import_index_build(an, parse, &indexes);\n"
               "        for (i = 0; i < parse->nimports; i++) {\n"
               "            const char *name = parse->imports[i].components[0];",
        "new": "        import_index_build(an, parse, &indexes);\n"
               "        for (i = 0; i < parse->nimports; i++) {\n"
               "            size_t prior;\n"
               "            for (prior = 0; prior < i; prior++) {\n"
               "                if (strcmp(parse->imports[i].components[0],\n"
               "                           parse->imports[prior].components[0]) == 0) {\n"
               "                    emit_import_conflict(an, (uint32_t)mi,\n"
               "                                         parse->imports[i].component_spans[0],\n"
               "                                         parse->imports[prior].component_spans[0]);\n"
               "                    break;\n"
               "                }\n"
               "            }\n"
               "        }\n"
               "        for (i = 0; i < parse->nimports; i++) {\n"
               "            const char *name = parse->imports[i].components[0];",
    },
    {
        "id": "G17-MUT-13", "target": "prefix conflict missed",
        "expected_failure": "导入首组件与本地成员冲突必须失败关闭。",
        "file": "src/frontend/sem.c",
        "old": "static void check_import_name_conflicts(TcAnalysis *an) {\n",
        "new": "static void check_import_name_conflicts(TcAnalysis *an) {\n"
               "    return;\n",
    },
    {
        "id": "G17-MUT-18", "target": "diagnostic code or order drift",
        "expected_failure": "新诊断码、位置和首诊顺序必须稳定。",
        "file": "src/frontend/module.c",
        "old": "            import_diag(loader, importer_id, TC_CE_IMPORT_NOT_FOUND,\n"
               "                        edge->final_span, 0, edge->final_span);",
        "new": "            import_diag(loader, importer_id, TC_CE_SYNTAX,\n"
               "                        edge->final_span, 0, edge->final_span);",
    },
]


def run(command: list[str], cwd: Path, timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, capture_output=True, timeout=timeout,
                          check=False)


def tail(result: subprocess.CompletedProcess, limit: int = 8000) -> str:
    return (result.stdout + result.stderr).decode("utf-8", "replace")[-limit:]


def file_digest(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    return digest(path.read_bytes())


def atomic_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                         encoding="utf-8")
    os.replace(temporary, path)


def execute_mutation(repo: Path, build: Path, item: dict, vm: Path,
                     commit: str, jobs: int) -> dict:
    path = repo / item["file"]
    original = path.read_bytes()
    old = item["old"].encode("utf-8")
    new = item["new"].encode("utf-8")
    require(original.count(old) == 1, f"{item['id']}: mutation anchor is not unique")
    before = file_digest(vm)
    record = {
        "schema": "tc-g17a-mutation-v1", "id": item["id"],
        "target": item["target"], "expected_failure": item["expected_failure"],
        "file": item["file"], "commit": commit, "killed": False,
        "kill_kind": None, "exit_code": 0, "anchor_sha256": digest(old),
        "mutant_sha256": digest(new), "command": [], "output": "",
    }
    try:
        path.write_bytes(original.replace(old, new, 1))
        future = time.time() + 5.0
        os.utime(path, (future, future))
        library = build / "src/libtc_core.a"
        if library.is_file():
            library.unlink()
        if vm.is_file():
            vm.unlink()
        built = run(["cmake", "--build", str(build), "--target", "tc-vm",
                     "-j", str(jobs)], repo)
        record["command"] = ["cmake", "--build", str(build), "--target",
                             "tc-vm", "-j", str(jobs)]
        record["output"] = tail(built)
        if built.returncode != 0:
            record.update({"killed": True, "kill_kind": "build",
                           "exit_code": built.returncode})
            return record
        require(file_digest(vm) != before, f"{item['id']}: mutant binary did not change")
        command = [sys.executable,
                   str(repo / "tests/adversarial/module_path_adversary.py"),
                   "--behavior-only", "--tc-vm", str(vm)]
        result = run(command, repo, 120)
        record["command"] = command
        record["output"] = tail(result)
        record["exit_code"] = result.returncode
        require(result.returncode != 0, f"{item['id']}: mutant survived")
        require(result.returncode not in {124, 137, -9, -15},
                f"{item['id']}: infrastructure timeout or signal")
        record.update({"killed": True, "kill_kind": "test"})
        return record
    finally:
        path.write_bytes(original)
        future = time.time() + 5.0
        os.utime(path, (future, future))


def mutation_run(args: argparse.Namespace) -> int:
    output_dir = args.output_dir.resolve()
    try:
        output_dir.relative_to(TMP_ROOT.resolve())
    except ValueError as exc:
        raise AdversaryError("--output-dir must remain beneath .tmp/") from exc
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="g17a-surface-", dir=TMP_ROOT) as tmp:
        surface_checks(str(Path(args.tc_vm).resolve()),
                       str(Path(args.tc).resolve()),
                       str(Path(args.aot).resolve()), Path(tmp))
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                     text=True).strip()
    selected = list(MUTANTS)
    if args.only:
        names = set(args.only)
        known = {item["id"] for item in MUTANTS}
        require(names <= known, f"unknown mutation(s): {sorted(names - known)}")
        selected = [item for item in MUTANTS if item["id"] in names]
    records = []
    failures = []
    with tempfile.TemporaryDirectory(prefix="g17a-mutations-", dir=TMP_ROOT) as tmp:
        work = Path(tmp)
        repo = work / "repo"
        shutil.copytree(ROOT, repo,
                        ignore=shutil.ignore_patterns(".git", ".tmp", "build",
                                                      "build-*", "__pycache__"))
        build = repo / ".tmp/build"
        clang = toolchain.which("clang")
        configured = run(["cmake", "-S", str(repo), "-B", str(build),
                          f"-DCMAKE_C_COMPILER={clang}",
                          "-DTC_ENABLE_AOT_TESTS=OFF",
                          "-DCMAKE_BUILD_TYPE=Release"], repo)
        if configured.returncode != 0:
            print(tail(configured), file=sys.stderr)
            return 1
        built = run(["cmake", "--build", str(build), "--target", "tc-vm",
                     "tc_aot_resources", "-j", str(args.jobs)], repo)
        if built.returncode != 0:
            print(tail(built), file=sys.stderr)
            return 1
        vm = build / "src/driver/tc-vm"
        with tempfile.TemporaryDirectory(prefix="g17a-baseline-", dir=TMP_ROOT) as baseline:
            behavior_checks(str(vm), Path(baseline))
        for item in selected:
            try:
                record = execute_mutation(repo, build, item, vm, commit, args.jobs)
            except (AdversaryError, OSError, subprocess.SubprocessError) as exc:
                failures.append(str(exc))
                print(f"FAIL: {exc}", file=sys.stderr)
                continue
            evidence = output_dir / "evidence" / f"{item['id']}.json"
            atomic_json(evidence, record)
            record["evidence"] = evidence.relative_to(output_dir).as_posix()
            record["sha256"] = file_digest(evidence)
            records.append(record)
            print(f"{item['id']}: killed by {record['kill_kind']}")
    summary = {
        "schema": "tc-g17a-mutations-v1", "commit": commit,
        "mutations": [{"id": item["id"], "target": item["target"],
                       "expected_failure": item["expected_failure"],
                       "killed": item["killed"], "kill_kind": item["kill_kind"],
                       "evidence": item["evidence"], "sha256": item["sha256"]}
                      for item in records],
        "result": "pass" if not failures and len(records) == len(selected) else "fail",
    }
    atomic_json(output_dir / "mutations.json", summary)
    return 0 if summary["result"] == "pass" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--behavior-only", action="store_true")
    parser.add_argument("--surface-only", action="store_true")
    parser.add_argument("--tc-vm")
    parser.add_argument("--tc")
    parser.add_argument("--aot")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--only", action="append", default=[])
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.behavior_only:
            if not args.tc_vm:
                parser.error("--behavior-only requires --tc-vm")
            with tempfile.TemporaryDirectory(prefix="g17a-behavior-", dir=TMP_ROOT) as tmp:
                behavior_checks(str(Path(args.tc_vm).resolve()), Path(tmp))
            print("adversarial.module_path: behavior checks passed")
            return 0
        if args.surface_only:
            if not args.tc_vm or not args.tc or not args.aot:
                parser.error("--surface-only requires --tc-vm, --tc and --aot")
            with tempfile.TemporaryDirectory(prefix="g17a-surface-", dir=TMP_ROOT) as tmp:
                surface_checks(str(Path(args.tc_vm).resolve()),
                               str(Path(args.tc).resolve()),
                               str(Path(args.aot).resolve()), Path(tmp))
            print("adversarial.module_path: expanded surface checks passed")
            return 0
        if args.output_dir is None:
            parser.error("--output-dir is required")
        if not args.tc_vm or not args.tc or not args.aot:
            parser.error("mutation mode requires --tc-vm, --tc and --aot")
        if args.jobs < 1:
            parser.error("--jobs must be positive")
        return mutation_run(args)
    except (AdversaryError, OSError, subprocess.SubprocessError) as exc:
        print(f"adversarial.module_path: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
