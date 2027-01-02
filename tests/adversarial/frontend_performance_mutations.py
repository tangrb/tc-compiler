#!/usr/bin/env python3
"""Run the frozen G16c-MUT-01 through G16c-MUT-16 source mutations."""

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

UNIT = "{build}/tests/tc_frontend_performance_unit"
VM = "{build}/src/driver/tc-vm"
AOT_TEST = "{build}/tests/tc_aot_test"
MEMBER_ADVERSARY = str(ROOT / "tests/adversarial/frontend_member_index_adversary.py")
LOCAL_ADVERSARY = str(ROOT / "tests/adversarial/frontend_local_index_adversary.py")


class MutationError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise MutationError(message)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def mutant(identifier: str, file: str, old: str, new: str,
           expected_failure: str, test: list[str], *, aot: bool = False) -> dict:
    commands = [test] if len(test) == 1 else [test[:1], test[1:]]
    return {"id": identifier, "file": file, "old": old, "new": new,
            "expected_failure": expected_failure, "test": commands,
            "targets": ["tc_aot_test"] if aot else
                       ["tc_frontend_performance_unit", "tc-vm"]}


MUTANTS = [
    mutant(
        "G16c-MUT-01", 'src/frontend/sem_import.c',
        "        for (i = 0; i < module->nmembers; i++) {\n"
        "            sem_index_status(\n"
        "                an, tc_name_index_insert(\n"
        "                        &an->sem_scratch, TC_PERF_INDEX_SEM_MEMBER,\n"
        "                        &module->member_index, sem_member_key, module,\n"
        "                        module->nmembers, i));\n"
        "        }",
        "        (void)i;",
        "lookup miss or operation-count regression", [UNIT]),
    mutant(
        "G16c-MUT-02", 'src/frontend/sem_import.c',
        "        if (strcmp(module->retained[module->name_slots[slot] - 1u].name,\n"
        "                   module->retained[index].name) == 0) {\n"
        "            return;\n"
        "        }",
        "        if (strcmp(module->retained[module->name_slots[slot] - 1u].name,\n"
        "                   module->retained[index].name) == 0) {\n"
        "            module->name_slots[slot] = (uint32_t)(index + 1u);\n"
        "            return;\n"
        "        }",
        "first-member or diagnostic-order mismatch",
        [UNIT, sys.executable, MEMBER_ADVERSARY, "--tc-vm", VM,
         "--work-dir", "{build}/mutation-member"]),
    mutant(
        "G16c-MUT-03", 'src/frontend/sem_type.c',
        "            sem_index_status(\n"
        "                an, tc_name_index_insert(\n"
        "                        &an->arena, TC_PERF_INDEX_SEM_FIELD,\n"
        "                        &slot->field_index, sem_field_key, def,\n"
        "                        structure->nfields, i));",
        "            (void)i;",
        "field identity, order or diagnostic mismatch",
        [UNIT, sys.executable, MEMBER_ADVERSARY, "--tc-vm", VM,
         "--work-dir", "{build}/mutation-member"]),
    mutant(
        "G16c-MUT-04", 'src/frontend/sem_import.c',
        "    if (s->locals[index].visible_from >= s->stmt_index) {\n"
        "        return NULL;\n"
        "    }",
        "    (void)s->stmt_index;",
        "scope or first-declaration mismatch",
        [UNIT, sys.executable, LOCAL_ADVERSARY, "--tc-vm", VM,
         "--work-dir", "{build}/mutation-local"]),
    mutant(
        "G16c-MUT-05", 'src/frontend/sem_flow.c',
        "        s->stmt_to_local[i] = s->nlocals - 1u;",
        "        s->stmt_to_local[i] = s->nlocals;",
        "wrong local slot or internal error",
        [UNIT, sys.executable, LOCAL_ADVERSARY, "--tc-vm", VM,
         "--work-dir", "{build}/mutation-local"]),
    mutant(
        "G16c-MUT-06", 'src/frontend/irgen_lower.c',
        "            if (local->is_param || local->stmt_index < stmt_index) {",
        "            if (local->is_param || local->stmt_index <= stmt_index) {",
        "IR identity or initialization mismatch",
        [UNIT, sys.executable, LOCAL_ADVERSARY, "--tc-vm", VM,
         "--work-dir", "{build}/mutation-local"]),
    mutant(
        "G16c-MUT-07", 'src/frontend/sem_import.c',
        "                module->parse_to_retained_func[src->parse_index] = (uint32_t)i;",
        "                module->parse_to_retained_func[src->parse_index] = (uint32_t)(i + 1u);",
        "CT function identity mismatch",
        [UNIT, sys.executable, MEMBER_ADVERSARY, "--tc-vm", VM,
         "--work-dir", "{build}/mutation-member"]),
    mutant(
        "G16c-MUT-08", "src/frontend/ct.c",
        "            map->decl_to_slot[i] = di;",
        "            map->decl_to_slot[i] = di + 1u;",
        "CT value/static identity mismatch",
        [UNIT, sys.executable, MEMBER_ADVERSARY, "--tc-vm", VM,
         "--work-dir", "{build}/mutation-member"]),
    mutant(
        "G16c-MUT-09", "src/frontend/ct.c",
        "        unit->stmt_to_local[i] = *li - 1u;",
        "        unit->stmt_to_local[i] = *li;",
        "CT local identity or visibility mismatch",
        [UNIT, sys.executable, MEMBER_ADVERSARY, "--tc-vm", VM,
         "--work-dir", "{build}/mutation-member"]),
    mutant(
        "G16c-MUT-10", "src/frontend/irgen.c",
        "    parse = b->an->modules[module].info->parse;\n"
        "    parse_index = (size_t)(func - parse->funcs);\n"
        "    if (parse_index >= parse->nfuncs || b->func_ids[module] == NULL) {\n"
        "        b->an->impl = TC_IMPL_INTERNAL;\n"
        "        longjmp(b->an->env, 1);\n"
        "    }\n"
        "    tc_perf_stats_direct_access(TC_PERF_FUNCTION);\n"
        "    return b->func_ids[module][parse_index];",
        "    module = (module + 1u) % b->an->nmodules;\n"
        "    parse = b->an->modules[module].info->parse;\n"
        "    parse_index = (size_t)(func - parse->funcs);\n"
        "    if (parse_index >= parse->nfuncs || b->func_ids[module] == NULL) {\n"
        "        b->an->impl = TC_IMPL_INTERNAL;\n"
        "        longjmp(b->an->env, 1);\n"
        "    }\n"
        "    tc_perf_stats_direct_access(TC_PERF_FUNCTION);\n"
        "    return b->func_ids[module][parse_index];",
        "function ID mismatch",
        [UNIT, sys.executable, MEMBER_ADVERSARY, "--tc-vm", VM,
         "--work-dir", "{build}/mutation-member"]),
    mutant(
        "G16c-MUT-11", "src/frontend/irgen.c",
        "    return b->static_ids[module][decl_index];",
        "    if (decl_index + 1u < parse->nconsts) {\n"
        "        return b->static_ids[module][decl_index + 1u];\n"
        "    }\n"
        "    return b->static_ids[module][decl_index];",
        "object ID or initializer mismatch",
        [UNIT, sys.executable, MEMBER_ADVERSARY, "--tc-vm", VM,
         "--work-dir", "{build}/mutation-member"]),
    mutant(
        "G16c-MUT-12", 'src/frontend/irgen_lower.c',
        "    out->kind = TC_OP_LABEL;\n"
        "    out->label = (uint32_t)index;",
        "    out->kind = TC_OP_LABEL;\n"
        "    out->label = (uint32_t)(index + 1u);",
        "branch/switch IR mismatch",
        [UNIT, sys.executable, MEMBER_ADVERSARY, "--tc-vm", VM,
         "--work-dir", "{build}/mutation-member"]),
    mutant(
        "G16c-MUT-13", "src/backend/common/source_files.c",
        "    if (found != 0) {\n"
        "        *out_index = index;\n"
        "        return TC_SOURCE_FILES_OK;\n"
        "    }",
        "    if (found != 0) {\n"
        "        *out_index = index + 1u;\n"
        "        return TC_SOURCE_FILES_OK;\n"
        "    }",
        "artifact source-file label mismatch", [UNIT]),
    mutant(
        "G16c-MUT-14", "src/backend/common/source_files.c",
        "    if (table->count >= UINT32_MAX) {",
        "    if (table->count >= 256u) {",
        "257-file product test fails", [UNIT]),
    mutant(
        "G16c-MUT-15", "src/frontend/name_index.h",
        "    for (i = 0; i < index->cap; i++) {",
        "    for (i = index->cap; i-- > 0;) {",
        "determinism or frozen probe-count mismatch", [UNIT]),
    mutant(
        "G16c-MUT-16", "src/backend/common/source_files.c",
        "        if (new_slots == NULL) {\n"
        "            if (new_items != NULL) {\n"
        "                table->alloc->free(table->alloc->ctx, (void *)new_items);\n"
        "            }\n"
        "            return TC_SOURCE_FILES_OOM;\n"
        "        }",
        "        if (new_slots == NULL) {\n"
        "            table->items = new_items;\n"
        "            table->capacity = item_capacity;\n"
        "            table->count = new_count;\n"
        "            return TC_SOURCE_FILES_OOM;\n"
        "        }",
        "partial source-file table publication after OOM", [AOT_TEST], aot=True),
]


def run(command: list[str], cwd: Path, timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, capture_output=True, timeout=timeout,
                          check=False)


def tail(result: subprocess.CompletedProcess, limit: int = 6000) -> str:
    return (result.stdout + result.stderr).decode("utf-8", "replace")[-limit:]


def build_targets(repo: Path, build: Path, targets: list[str], jobs: int) -> subprocess.CompletedProcess:
    return run(["cmake", "--build", str(build), "--target", *targets,
                "-j", str(jobs)], repo)


def binary_path(build: Path, target: str) -> Path | None:
    if target == "tc-vm":
        return build / "src/driver/tc-vm"
    if target == "tc-aot":
        return build / "src/driver/tc-aot"
    if target.startswith("tc_"):
        return build / "tests" / target
    return None


def file_digest(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    return digest(path.read_bytes())


def source_object(build: Path, repo: Path, source: Path) -> Path:
    relative = source.relative_to(repo / "src")
    return build / "src/CMakeFiles/tc_core.dir" / (str(relative) + ".o")


def atomic_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                         encoding="utf-8")
    os.replace(temporary, path)


def run_focused(commands: list[list[str]], repo: Path) -> tuple[bool, int, str]:
    outputs = []
    for command in commands:
        result = run(command, repo)
        outputs.append(tail(result))
        if result.returncode != 0:
            return False, result.returncode, "\n".join(outputs)
    return True, 0, "\n".join(outputs)


def classify_test_failure(returncode: int) -> str:
    require(returncode != 0, "mutant survived")
    require(returncode not in {124, 137, -9, -15},
            "mutant test timed out or was killed by the infrastructure")
    return "test"


def selftest() -> None:
    require(classify_test_failure(1) == "test", "ordinary test failure was not a kill")
    require(classify_test_failure(-6) == "test", "abort termination was not a kill")
    require(classify_test_failure(-11) == "test", "fault termination was not a kill")
    for returncode in (124, 137, -9, -15):
        try:
            classify_test_failure(returncode)
        except MutationError:
            continue
        raise MutationError(f"infrastructure status {returncode} was accepted as a kill")


def execute(repo: Path, build: Path, item: dict, commit: str, jobs: int,
            evidence_dir: Path) -> dict:
    path = repo / item["file"]
    original = path.read_bytes()
    old = item["old"].encode("utf-8")
    new = item["new"].encode("utf-8")
    require(original.count(old) == 1,
            f"{item['id']}: mutation anchor is not unique")
    binaries = {target: binary_path(build, target) for target in item["targets"]}
    before = {target: file_digest(binary) for target, binary in binaries.items()}
    record = {
        "schema": "tc-g16c-mutation-v1", "id": item["id"],
        "target": item["file"], "test": "frontend.performance_unit"
                  if not item.get("targets") == ["tc_aot_test"] else
                  "adversarial.frontend_performance",
        "expected_failure": item["expected_failure"], "killed": False,
        "kill_kind": None, "exit_code": 0, "commit": commit,
        "file": item["file"], "anchor_sha256": digest(old),
        "mutant_sha256": digest(new), "command": [], "output": "",
    }
    try:
        path.write_bytes(original.replace(old, new, 1))
        future = time.time() + 5.0
        os.utime(path, (future, future))
        object_path = source_object(build, repo, path)
        if object_path.is_file():
            object_path.unlink()
        for binary in binaries.values():
            if binary is not None and binary.is_file():
                binary.unlink()
        library = build / "src/libtc_core.a"
        if library.is_file():
            library.unlink()
        built = build_targets(repo, build, item["targets"], jobs)
        record["command"] = ["cmake", "--build", str(build), "--target",
                             *item["targets"], "-j", str(jobs)]
        record["output"] = tail(built)
        if built.returncode < 0 or built.returncode in {124, 137}:
            raise MutationError(f"{item['id']}: mutant build died by signal or timeout")
        if built.returncode != 0:
            record.update({"killed": True, "kill_kind": "build",
                           "exit_code": built.returncode})
            return record
        for target, binary in binaries.items():
            if before[target] is not None and file_digest(binary) == before[target]:
                raise MutationError(f"{item['id']}: incremental build did not update {target}")
        command = [[part.format(build=build) for part in child]
                   for child in item["test"]]
        passed, exit_code, output = run_focused(command, repo)
        record["command"] = command
        record["output"] = output
        record["exit_code"] = exit_code
        if passed:
            raise MutationError(f"{item['id']}: mutant survived")
        record.update({"killed": True,
                       "kill_kind": classify_test_failure(exit_code)})
        return record
    finally:
        path.write_bytes(original)
        future = time.time() + 5.0
        os.utime(path, (future, future))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--only", action="append", default=[])
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    selftest()
    output_dir = args.output_dir.resolve()
    try:
        output_dir.relative_to(TMP_ROOT.resolve())
    except ValueError:
        parser.error("--output-dir must remain beneath .tmp/")
    require(not output_dir.exists() or
            all(path.name in {"evidence", "mutations.json"}
                for path in output_dir.iterdir()),
            "mutation output directory contains unrelated entries")
    output_dir.mkdir(parents=True, exist_ok=True)
    selected = list(MUTANTS)
    if args.only:
        names = set(args.only)
        known = {item["id"] for item in MUTANTS}
        require(names <= known, f"unknown mutation(s): {sorted(names - known)}")
        selected = [item for item in MUTANTS if item["id"] in names]
        require(bool(selected), "no mutations selected")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                     text=True).strip()
    failures = []
    records = []
    with tempfile.TemporaryDirectory(prefix="g16c-mutations-", dir=TMP_ROOT) as temporary:
        work = Path(temporary)
        repo = work / "repo"
        shutil.copytree(ROOT, repo,
                        ignore=shutil.ignore_patterns(".git", ".tmp", "build",
                                                      "build-*", "__pycache__"))
        build = repo / ".tmp" / "build"
        clang = toolchain.which("clang")
        configured = run(["cmake", "-S", str(repo), "-B", str(build),
                          f"-DCMAKE_C_COMPILER={clang}",
                          "-DTC_ENABLE_AOT_TESTS=OFF",
                          "-DTC_FRONTEND_MEMORY_STATS=ON",
                          "-DCMAKE_BUILD_TYPE=Release"], repo, 600)
        if configured.returncode != 0:
            print(tail(configured), file=sys.stderr)
            return 1
        baseline_targets = ["tc_frontend_performance_unit", "tc-vm", "tc_aot_test"]
        baseline = build_targets(repo, build, baseline_targets, args.jobs)
        if baseline.returncode != 0:
            print(tail(baseline), file=sys.stderr)
            return 1
        for item in selected:
            try:
                record = execute(repo, build, item, commit, args.jobs, output_dir)
            except (MutationError, OSError, subprocess.SubprocessError) as exc:
                failures.append(str(exc))
                print(f"FAIL: {exc}", file=sys.stderr)
                continue
            evidence_path = output_dir / "evidence" / f"{item['id']}.json"
            atomic_write(evidence_path, record)
            record["evidence"] = evidence_path.relative_to(output_dir).as_posix()
            record["sha256"] = file_digest(evidence_path)
            records.append(record)
            print(f"{item['id']}: killed by {record['kill_kind']}")
    summary = {
        "schema": "tc-g16c-mutations-v1", "commit": commit,
        "mutations": [{"id": item["id"], "killed": item["killed"],
                       "kill_kind": item["kill_kind"], "test": item["test"],
                       "target": item["target"],
                       "expected_failure": item["expected_failure"],
                       "evidence": item["evidence"], "sha256": item["sha256"]}
                      for item in records],
        "result": "pass" if not failures and len(records) == len(selected) else "fail",
    }
    atomic_write(output_dir / "mutations.json", summary)
    if failures or summary["result"] != "pass":
        return 1
    print(json.dumps({"mutations": len(records), "result": summary["result"]},
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
