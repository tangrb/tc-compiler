#!/usr/bin/env python3
"""TC 0.0.54 enum independent oracles and formal source mutations."""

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


def write(path: Path, data: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")
    return path


def run(command: list[str], cwd: Path, timeout: int = 180) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC",
                "TMPDIR": str(TMP_ROOT)})
    return subprocess.run(command, cwd=cwd, env=env, capture_output=True,
                          timeout=timeout, check=False)


def run_vm(vm: str, source: Path, profile: str = "aarch64-linux-user",
           static: bool = False) -> subprocess.CompletedProcess:
    argv = [vm, f"--profile={profile}"]
    if static:
        argv.append("--static-only")
    argv.append(str(source))
    return run(argv, source.parent)


def program(*lines: str) -> str:
    return "#program\n" + "".join(line + "\n" for line in lines)


def expect_diag(vm: str, source: Path, code: str, stage: str,
                label: str) -> None:
    result = run_vm(vm, source, static=True)
    require(result.returncode == 1 and code.encode() in result.stderr and
            f"[{stage}]".encode() in result.stderr,
            f"{label}: expected {code}/{stage}, got {result.returncode} "
            f"{result.stderr!r}")


def signed_bits(value: int, width: int) -> int:
    return value & ((1 << width) - 1)


def enum_value_cases() -> list[tuple[str, int, int, list[int | None], list[int], int]]:
    """Independent §3.7.1 value model derived from the standard."""
    return [
        ("defaults", 8, 1, [None, None, -2, None], [0, 1, 254, 255], -1),
        ("uint8-max", 8, 0, [255], [255], 255),
        ("int8-min", 8, 1, [-128], [128], -128),
        ("int16", 16, 1, [-32768, 32767], [32768, 32767], 32767),
        ("uint64-max", 64, 0, [(1 << 64) - 1], [(1 << 64) - 1],
         (1 << 64) - 1),
        ("previous", 8, 0, [2, "add"], [2, 5], 5),
    ]


def value_model_checks(vm: str, base: Path) -> None:
    for name, width, signed, explicit, expected, output in enum_value_cases():
        underlying = ("int" if signed else "uint") + str(width)
        lines = [f"enum E : {underlying} then"]
        for index, value in enumerate(explicit):
            if value == "add":
                lines.append(f"    V{index} = add {underlying}, E.V0, 3")
            elif value is None:
                lines.append(f"    V{index}")
            else:
                lines.append(f"    V{index} = {value}")
        lines.append("end")
        lines.append(f"var e: E = copy E, E.V{len(explicit) - 1}")
        lines.append(f"var n: {underlying} = cast {underlying}, e")
        lines.append(f"_ = writeln {underlying}, n")
        source = write(base / "values" / f"{name}.tc", program(*lines))
        result = run_vm(vm, source)
        want = f"{output}\n".encode()
        require(result.returncode == 0 and result.stdout == want,
                f"value model {name}: {result.returncode} {result.stdout!r} "
                f"{result.stderr!r}")

    invalid = {
        "duplicate": (program("enum E : uint8 then", "    A = 1",
                              "    B = 1", "end"),
                      "TC_CE_ENUM_VALUE_RANGE"),
        "range": (program("enum E : uint8 then", "    A = 256", "end"),
                  "TC_CE_ENUM_VALUE_RANGE"),
        "nested-range": (program("enum E : uint8 then",
                                 "    A = add uint8, 256, 0", "end"),
                         "TC_CE_ENUM_VALUE_RANGE"),
        "auto-overflow": (program("enum E : uint8 then", "    A = 255",
                                  "    B", "end"),
                          "TC_CE_ENUM_VALUE_RANGE"),
        "expression-overflow": (program("enum E : int8 then",
                                        "    A = add int8, 127, 1", "end"),
                                "TC_CE_CONST_OVERFLOW"),
    }
    for name, (text, code) in invalid.items():
        source = write(base / "values" / f"{name}.tc", text)
        expect_diag(vm, source, code, "CT", name)

    count = 100_000
    lines = ["enum E : uint32 then"]
    lines.extend(f"    V{index}" for index in range(count))
    lines.extend([
        "end",
        f"var e: E = copy E, E.V{count - 1}",
        "var n: uint32 = cast uint32, e",
        "_ = writeln uint32, n",
    ])
    source = write(base / "values" / "large.tc", program(*lines))
    result = run_vm(vm, source)
    require(result.returncode == 0 and result.stdout == f"{count - 1}\n".encode(),
            f"large enum: {result.returncode} {result.stdout!r} "
            f"{result.stderr!r}")


def nominal_and_visibility_checks(vm: str, base: Path) -> None:
    allowed = program(
        "enum E : uint8 then", "    A = 1", "end",
        "var a: E = copy E, E.A",
        "var b: E = copy E, a",
        "var same: bool = eq E, a, b",
        "var size: usize = sizeof E",
        "var n: uint8 = cast uint8, a",
        "_ = writeln uint8, n",
    )
    source = write(base / "nominal" / "allowed.tc", allowed)
    result = run_vm(vm, source)
    require(result.returncode == 0 and result.stdout == b"1\n",
            f"allowed enum operations: {result.stderr!r}")

    denied = {
        "integer-to-enum": program("enum E : uint8 then", "    A", "end",
                                   "var e: E = cast E, 1"),
        "enum-to-other-int": program("enum E : uint8 then", "    A", "end",
                                     "var n: int8 = cast int8, E.A"),
        "arithmetic": program("enum E : uint8 then", "    A", "end",
                              "var e: E = add E, E.A, E.A"),
        "bitop": program("enum E : uint8 then", "    A", "end",
                         "var e: E = and E, E.A, E.A"),
        "trunc": program("enum E : uint16 then", "    A", "end",
                         "var e: E = trunc E, E.A"),
        "bitcast": program("enum E : uint8 then", "    A", "end",
                           "var e: E = bitcast E, 1"),
        "io": program("enum E : uint8 then", "    A", "end",
                      "_ = writeln E, E.A"),
    }
    for name, text in denied.items():
        source = write(base / "nominal" / f"{name}.tc", text)
        expect_diag(vm, source, "TC_CE_TYPE_MISMATCH", "SEM", name)

    lib = write(base / "visibility" / "lib.tc", """#lib
public enum E : uint8 then
    A
    B
end
private enum H : uint8 then
    X
end
public const K: uint8 = 5
""")
    imported = write(base / "visibility" / "imported.tc", """#program
import lib
enum R : uint8 then
    A = lib.K
    B
end
var e: lib.E = copy lib.E, lib.E.B
var r: R = copy R, R.B
var n: uint8 = cast uint8, r
var m: uint8 = cast uint8, e
_ = writeln uint8, n
_ = writeln uint8, m
""")
    result = run_vm(vm, imported)
    require(result.returncode == 0 and result.stdout == b"6\n1\n",
            f"imported enum/public const: {result.stderr!r}")
    private = write(base / "visibility" / "private.tc",
                    "#program\nimport lib\n"
                    "var n: uint8 = cast uint8, lib.H.X\n")
    expect_diag(vm, private, "TC_CE_PRIVATE_ACCESS", "SEM", "private enum")
    leak_lib = write(base / "visibility" / "leak_lib.tc", """#lib
private enum H : uint8 then
    X
end
public func f() H then
    _ = return H.X
end
""")
    leak_root = write(base / "visibility" / "leak_root.tc",
                      "#program\nimport leak_lib\n")
    result = run_vm(vm, leak_root, static=True)
    require(result.returncode == 1 and b"TC_CE_PRIVATE_TYPE" in result.stderr,
            f"private enum in public signature: {result.stderr!r}")


def lowering_and_order_checks(vm: str, base: Path) -> None:
    source = write(base / "lowering" / "all-bits.tc", program(
        "enum E : uint8 then", "    A = 1", "end",
        "var e: E = copy E, E.A",
        "unsafe then",
        "    var p: ptr<E> = addr E, e",
        "    var raw: ptr<uint8> = bitcast ptr<uint8>, p",
        "    var v: uint8 = copy uint8, 200",
        "    _ = store uint8, raw, v",
        "    var x: E = load E, p",
        "    var n: uint8 = cast uint8, x",
        "    _ = writeln uint8, n",
        "end",
    ))
    result = run_vm(vm, source)
    require(result.returncode == 0 and result.stdout == b"200\n",
            f"all bit patterns lowered without enum trap: {result.stderr!r}")

    first = write(base / "lowering" / "first.tc", program(
        "enum E : uint8 then", "    A", "    A", "    B = 256", "end"))
    expect_diag(vm, first, "TC_CE_DUPLICATE_ENUMERATOR", "SEM",
                "SEM duplicate precedes CT range")
    second = write(base / "lowering" / "second.tc", program(
        "enum E : bool then", "end"))
    expect_diag(vm, second, "TC_CE_EMPTY_ENUM", "SEM",
                "earlier enum-name position precedes underlying type")


MUTANTS = [
    {
        "id": "G17-MUT-14", "target": "enum nominal check skipped",
        "expected_failure": "枚举不得在 SEM 前降为裸整数而跳过类型检查。",
        "file": "src/frontend/sem.c",
        "old": "    if (tc != TC_CAT_INT && tc != TC_CAT_FLOAT && tc != TC_CAT_BOOL) {\n",
        "new": "    if (tc != TC_CAT_INT && tc != TC_CAT_FLOAT && tc != TC_CAT_BOOL &&\n"
               "        tc != TC_CAT_ENUM) {\n",
    },
    {
        "id": "G17-MUT-15", "target": "duplicate enum value accepted",
        "expected_failure": "重复枚举值必须 TC_CE_ENUM_VALUE_RANGE。",
        "file": "src/frontend/ct.c",
        "old": "        if (slots[slot] == bits) {\n",
        "new": "        if (0) {\n",
    },
    {
        "id": "G17-MUT-16", "target": "private enumerator leak",
        "expected_failure": "私有枚举器不得通过导入路径访问。",
        "file": "src/frontend/sem.c",
        "old": "    if (!same && !m->is_public) {\n"
               "        sem_diag_related(s, TC_CE_PRIVATE_ACCESS, name_span, m->span);\n",
        "new": "    if (!same && !m->is_public && m->kind != TC_MEM_ENUM) {\n"
               "        sem_diag_related(s, TC_CE_PRIVATE_ACCESS, name_span, m->span);\n",
    },
    {
        "id": "G17-MUT-17", "target": "CT enum drift",
        "expected_failure": "CT 枚举值必须与独立模型一致。",
        "file": "src/frontend/ct.c",
        "old": "            bits = def->variants[i - 1u].bits + 1u;\n",
        "new": "            bits = def->variants[i - 1u].bits;\n",
    },
    {
        "id": "G17-MUT-18", "target": "enum diagnostic code drift",
        "expected_failure": "新诊断码、位置和首诊顺序必须稳定。",
        "file": "src/frontend/ct.c",
        "old": "            !ct_enum_value_insert(seen, seen_used, seen_capacity, bits)) {\n"
               "            ct_fail(&inner, TC_CE_ENUM_VALUE_RANGE);\n",
        "new": "            !ct_enum_value_insert(seen, seen_used, seen_capacity, bits)) {\n"
               "            ct_fail(&inner, TC_CE_CONST_OVERFLOW);\n",
    },
]


def behavior_checks(vm: str, base: Path) -> None:
    value_model_checks(vm, base)
    nominal_and_visibility_checks(vm, base)
    lowering_and_order_checks(vm, base)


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
        "schema": "tc-g17b-mutation-v1", "id": item["id"],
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
                   str(repo / "tests/adversarial/enum_adversary.py"),
                   "--behavior-only", "--tc-vm", str(vm)]
        result = run(command, repo, 180)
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
    vm = Path(args.tc_vm).resolve()
    with tempfile.TemporaryDirectory(prefix="g17b-baseline-", dir=TMP_ROOT) as tmp:
        behavior_checks(str(vm), Path(tmp))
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
    with tempfile.TemporaryDirectory(prefix="g17b-mutations-", dir=TMP_ROOT) as tmp:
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
                     "-j", str(args.jobs)], repo)
        if built.returncode != 0:
            print(tail(built), file=sys.stderr)
            return 1
        mutant_vm = build / "src/driver/tc-vm"
        for item in selected:
            try:
                record = execute_mutation(repo, build, item, mutant_vm, commit,
                                          args.jobs)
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
        "schema": "tc-g17b-mutations-v1", "commit": commit,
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
    parser.add_argument("--tc-vm")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--only", action="append", default=[])
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.behavior_only:
            if not args.tc_vm:
                parser.error("--behavior-only requires --tc-vm")
            with tempfile.TemporaryDirectory(prefix="g17b-behavior-", dir=TMP_ROOT) as tmp:
                behavior_checks(str(Path(args.tc_vm).resolve()), Path(tmp))
            print("adversarial.enum: behavior checks passed")
            return 0
        if args.output_dir is None:
            parser.error("--output-dir is required")
        if not args.tc_vm:
            parser.error("mutation mode requires --tc-vm")
        if args.jobs < 1:
            parser.error("--jobs must be positive")
        return mutation_run(args)
    except (AdversaryError, OSError, subprocess.SubprocessError) as exc:
        print(f"adversarial.enum: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
