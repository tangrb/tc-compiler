#!/usr/bin/env python3
"""Slow source-mutation checks for critical TC-Compiler modules.

A private repository copy is configured once.  Each mutant is applied to that
copy, the affected target is rebuilt, and the focused test must fail.  A build
failure also kills the mutant.  The real working tree is never modified.
"""

from __future__ import annotations

import argparse
from contextlib import nullcontext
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


def fp_state_test(name: str) -> list[str]:
    return ["env", "TC_TOOLCHAIN_JSON={build}/tc-toolchain.json",
            "TC_AOT={build}/src/driver/tc-aot", "TC_AOT_LINKER=ld.lld",
            "TC_AOT_QEMU_SYSTEM=qemu-system-aarch64",
            "TC_AOT_QEMU_SYSTEM_ARM=qemu-system-arm",
            "TC_AOT_QEMU_SYSTEM_RISCV32=qemu-system-riscv32",
            sys.executable, "tests/tools/backend_efficiency_fp_state.py",
            "--check", "--tc-aot", "{build}/src/driver/tc-aot",
            "--clang", "clang", "--lld", "ld.lld", "--llvm-nm", "llvm-nm",
            "--qemu-aarch64", "qemu-system-aarch64",
            "--qemu-arm", "qemu-system-arm",
            "--qemu-riscv", "qemu-system-riscv32",
            "--work-dir", f"{{build}}/{name}", "--output", f"{{build}}/{name}.json"]


MUTANTS = [
    {
        "name": "diagnostic-stage-order",
        "file": "src/diagnostic/diagnostic.c",
        "old": "c = cmp_u32((uint32_t)a->stage, (uint32_t)b->stage);",
        "new": "c = cmp_u32((uint32_t)b->stage, (uint32_t)a->stage);",
        "target": "tc_contract_test",
        "test": ["{build}/tests/tc_contract_test"],
    },
    {
        "name": "signed-overflow-check",
        "file": "src/runtime/semantics.c",
        "old": "int wrap = mode == TC_WRAP || !is_signed;",
        "new": "int wrap = 1;",
        "target": "tc_vm_test",
        "test": ["{build}/tests/tc_vm_test"],
    },
    {
        "name": "optional-trap-null-deref",
        "file": 'src/runtime/semantics.c',
        "old": "#if __STDC_HOSTED__\n"
               "    TcErrorKind local_trap;\n"
               "    if (trap == NULL) {\n"
               "        trap = &local_trap;\n"
               "    }\n"
               "#endif\n"
               "    if (trap != NULL) {\n"
               "        *trap = TC_SEM_NO_TRAP;\n"
               "    }",
        "new": "#if __STDC_HOSTED__\n"
               "    (void)trap;\n"
               "#endif\n"
               "    if (trap != NULL) {\n"
               "        *trap = TC_SEM_NO_TRAP;\n"
               "    }",
        "target": "tc_vm_test",
        "test": ["{build}/tests/tc_vm_test", "integer-semantics"],
    },
    {
        "name": "frame-analysis-null-object-map",
        "file": "src/backend/common/frame_analysis.c",
        "old": "        if (unit->vreg_objects == NULL) {\n"
               "            if (unit->nvreg_objects != 0) {\n"
               "                out->registry_required = 1;\n"
               "                out->checked_shadow_required = profile->checked_build;\n"
               "                out->frame_pointer_candidate = 1;\n"
               "                return;\n"
               "            }\n"
               "            continue;\n"
               "        }",
        "new": "        if (unit->vreg_objects == NULL) {\n"
               "            continue;\n"
               "        }",
        "target": "tc_backend_efficiency_test",
        "test": ["{build}/tests/tc_backend_efficiency_test", "frame_analysis",
                 "guarded"],
    },
    {
        "name": "frame-analysis-null-objects",
        "file": "src/backend/common/frame_analysis.c",
        "old": "    if (profile == NULL || ir == NULL || unit == NULL ||\n"
               "        (ir->objects == NULL && ir->nobjects != 0)) {",
        "new": "    if (profile == NULL || ir == NULL || unit == NULL) {",
        "target": "tc_backend_efficiency_test",
        "test": ["{build}/tests/tc_backend_efficiency_test", "frame_analysis",
                 "guarded"],
    },
    {
        "name": "aarch64-composite-threshold",
        "file": "src/backend/aarch64/emit_abi.c",
        "old": "if (size <= 16u) {",
        "new": "if (size <= 8u) {",
        "target": "tc_aot_test",
        "test": ["{build}/tests/tc_aot_test"],
    },
    {
        "name": "arm32-add-zero-identity",
        "file": "src/backend/arm32/emit_ops.c",
        "old": "return operand->kind == TC_OP_CONST && operand->konst.bits == 0u;",
        "new": "return operand->kind == TC_OP_CONST && operand->konst.bits == 1u;",
        "target": "tc_aot_test",
        "test": ["{build}/tests/tc_aot_test"],
    },
    {
        "name": "gdb-peer-identity-check",
        "file": "src/vm/gdb_peer.c",
        "old": "return peer_uid == effective_uid && peer_gid == effective_gid;",
        "new": "return 1;",
        "target": "tc_vm_test",
        "test": ["{build}/tests/tc_vm_test"],
    },
    {
        "name": "output-identity-check",
        "file": "src/driver/aot_driver.c",
        "old": "int tc_aot_same_identity(const struct stat *left, const struct stat *right) {\n"
               "    return left->st_dev == right->st_dev && left->st_ino == right->st_ino;\n"
               "}",
        "new": "int tc_aot_same_identity(const struct stat *left, const struct stat *right) {\n"
               "    (void)left;\n    (void)right;\n    return 1;\n"
               "}",
        "target": "tc-aot",
        "test": [sys.executable, str(ROOT / "tests/tools/t1_observe_test.py"),
                 "{build}/src/driver/tc-vm", "{build}/src/driver/tc-aot"],
    },
    {
        "name": "release-workflow-audit",
        "file": "tests/tools/s10_release_audit.py",
        "old": "def check_release_workflow(failures: list[str], workflow: str) -> None:\n",
        "new": "def check_release_workflow(failures: list[str], workflow: str) -> None:\n"
               "    return\n",
        "target": None,
        "test": [sys.executable, "tests/tools/s10_release_audit.py", "--selftest"],
    },
    {
        "name": "null-pointer-classification",
        "file": "src/vm/memory.c",
        "old": "    if (ptr == 0) {\n"
               "        return tc_vm_trap(vm, NULL, TC_EK_NULL_POINTER);\n"
               "    }\n",
        "new": "    if (0) {\n"
               "        return tc_vm_trap(vm, NULL, TC_EK_NULL_POINTER);\n"
               "    }\n",
        "target": "tc-vm",
        "test": [sys.executable, str(ROOT / "tests/adversarial/pointer_state_adversary.py"),
                 "{build}/src/driver/tc-vm"],
    },
    {
        "name": "input-token-limit",
        "file": "src/runtime/rt_config.h",
        "old": "#define TC_INPUT_TOKEN_CAP 16385u",
        "new": "#define TC_INPUT_TOKEN_CAP 16386u",
        "target": "tc-vm",
        "test": [sys.executable, str(ROOT / "tests/adversarial/semantics_oracle.py"),
                 "{build}/src/driver/tc-vm"],
    },
    {
        "name": "elf32-program-offset",
        "file": "tests/tools/runtime_size_baseline.py",
        "old": "                p_type, p_offset, _, _, p_filesz, _, _, p_align = fields",
        "new": "                p_type, _, p_offset, _, p_filesz, _, _, p_align = fields",
        "target": None,
        "test": [sys.executable, "tests/adversarial/runtime_size_adversary.py"],
    },
    {
        "name": "arena-injector-anchor",
        "file": "tests/tools/arena_capacity_check.py",
        "old": "    if anchor not in source:",
        "new": "    if False:",
        "target": None,
        "test": [sys.executable, "tests/adversarial/runtime_size_adversary.py"],
    },
    {
        "name": "arm32-frame-leave",
        "file": 'src/backend/arm32/emit_unit.c',
        "old": "                       \"  sub r4, r4, #1\\n\"\n",
        "new": "                       \"  sub r4, r4, #0\\n\"\n",
        "target": "tc-aot",
        "test": [sys.executable, "tests/tools/backend_efficiency_m2_mutation.py", "--check",
                 "--tc-aot", "{build}/src/driver/tc-aot",
                 "--qemu-arm", "qemu-system-arm",
                 "--work-dir", "{build}/mutation-frame-leave"],
    },
    {
        "name": "arm32-call-indirect-priority",
        "file": "src/backend/arm32/emit_ops.c",
        "old": "    if (indirect) {\n        unsigned id = tc_arm32_label(emitter);",
        "new": "    emit_depth_enter(emitter, &instr->span);\n"
               "    if (indirect) {\n        unsigned id = tc_arm32_label(emitter);",
        "target": "tc-aot",
        "test": [sys.executable, "tests/adversarial/backend_efficiency_m2_adversary.py",
                 "--check", "--tc-aot", "{build}/src/driver/tc-aot",
                 "--qemu-aarch64", "qemu-system-aarch64",
                 "--qemu-arm", "qemu-system-arm",
                 "--qemu-riscv", "qemu-system-riscv32",
                 "--work-dir", "{build}/mutation-arm32-call-indirect"],
    },
    {
        "name": "riscv32-call-indirect-priority",
        "file": "src/backend/riscv32/emit_ops.c",
        "old": "    if (indirect) {\n        unsigned id = tc_riscv32_label(emitter);",
        "new": "    emit_depth_enter(emitter, &instr->span);\n"
               "    if (indirect) {\n        unsigned id = tc_riscv32_label(emitter);",
        "target": "tc-aot",
        "test": [sys.executable, "tests/adversarial/backend_efficiency_m2_adversary.py",
                 "--check", "--tc-aot", "{build}/src/driver/tc-aot",
                 "--qemu-aarch64", "qemu-system-aarch64",
                 "--qemu-arm", "qemu-system-arm",
                 "--qemu-riscv", "qemu-system-riscv32",
                 "--work-dir", "{build}/mutation-riscv32-call-indirect"],
    },
    {
        "name": "aarch64-frame-table-stride",
        "file": 'src/backend/aarch64/emit_unit.c',
        "old": "\"  madd x9, x7, x11, x9\\n\"",
        "new": "\"  add x9, x9, x7, lsl #6\\n\"",
        "target": "tc-aot",
        "test": [sys.executable, "tests/adversarial/backend_efficiency_m2_adversary.py",
                 "--check", "--tc-aot", "{build}/src/driver/tc-aot",
                 "--qemu-aarch64", "qemu-system-aarch64",
                 "--qemu-arm", "qemu-system-arm",
                 "--qemu-riscv", "qemu-system-riscv32",
                 "--work-dir", "{build}/mutation-aarch64-frame-stride"],
    },
    {
        "name": "arm32-f32-nan-compare-abi",
        "file": "src/backend/arm32/emit_ops.c",
        "old": "        tc_arm32_write(emitter, \"  str r4, [sp, #0]\\n  str r5, [sp, #4]\\n\");",
        "new": "        tc_arm32_write(emitter, \"  str r3, [sp, #0]\\n  str r4, [sp, #4]\\n\"\n"
               "                                 \"  str r5, [sp, #8]\\n\");",
        "target": "tc-aot",
        "test": ["env", "TC_TOOLCHAIN_JSON={build}/tc-toolchain.json",
                 "TC_VM={build}/src/driver/tc-vm",
                 "TC_AOT={build}/src/driver/tc-aot", sys.executable,
                 "tests/tools/backend_efficiency_m3.py", "--check",
                 "--tc-aot", "{build}/src/driver/tc-aot", "--seeds", "1",
                 "--work-dir", "{build}/mutation-arm32-nan-compare"],
    },
    {
        "name": "aarch64-fp-state-restore",
        "file": 'src/backend/aarch64/emit_unit.c',
        "old": "        tc_a64_write(emitter, \"  msr fpsr, x9\\n\");",
        "new": "        tc_a64_write(emitter, \"  msr fpsr, xzr\\n\");",
        "target": "tc-aot",
        "test": fp_state_test("mutation-aarch64-fp-state"),
    },
    {
        "name": "arm32-fp-state-restore",
        "file": 'src/backend/arm32/emit_unit.c',
        "old": "        tc_arm32_write(emitter, \"  vmsr fpscr, r12\\n\");",
        "new": "        tc_arm32_write(emitter, \"  movs r12, #0\\n\"\n"
               "                                  \"  vmsr fpscr, r12\\n\");",
        "target": "tc-aot",
        "test": fp_state_test("mutation-arm32-fp-state"),
    },
    {
        "name": "riscv32-fp-state-save-clobber",
        "file": 'src/backend/riscv32/emit_unit.c',
        "old": "\"  csrr t1, mstatus\\n\"",
        "new": "\"  csrr t1, fcsr\\n\"",
        "target": "tc-aot",
        "test": fp_state_test("mutation-riscv32-fp-save"),
    },
    {
        "name": "riscv32-fp-state-restore-order",
        "file": 'src/backend/riscv32/emit_unit.c',
        "old": "\"  lw t0, %llu(s0)\\n\"\n"
               "                             \"  csrw fcsr, t0\\n\"\n"
               "                             \"  lw t0, %llu(s0)\\n\"\n"
               "                             \"  csrw mstatus, t0\\n\"",
        "new": "\"  lw t0, %llu(s0)\\n\"\n"
               "                             \"  csrw mstatus, t0\\n\"\n"
               "                             \"  lw t0, %llu(s0)\\n\"\n"
               "                             \"  csrw fcsr, t0\\n\"",
        "target": "tc-aot",
        "test": fp_state_test("mutation-riscv32-fp-state"),
    },
    {
        "name": "opt-report-contract-version",
        "file": "tests/tools/backend_efficiency_report.py",
        "old": "    require(report[\"contract_version\"] in (1, 2, 3), \"unsupported contract version\")",
        "new": "    require(True, \"unsupported contract version\")",
        "target": None,
        "test": [sys.executable, "tests/tools/backend_efficiency_report.py", "--selftest"],
    },
    {
        "name": "opt-report-reason-map",
        "file": "src/backend/common/opt_report.c",
        "old": "    {14, \"FP_HARDWARE_F32\"},",
        "new": "    {14, \"FP_HARDWARE_F64\"},",
        "target": "tc_backend_efficiency_test",
        "test": ["{build}/tests/tc_backend_efficiency_test", "report"],
    },
    {
        "name": "opt-report-saved-mask",
        "file": "src/backend/common/opt_report.c",
        "old": "        for (bit = 19; bit <= 28; bit++) {",
        "new": "        for (bit = 0; bit <= 28; bit++) {",
        "target": "tc_backend_efficiency_test",
        "test": ["{build}/tests/tc_backend_efficiency_test", "report"],
    },
    {
        "name": "opt-report-null-profile",
        "file": "src/backend/common/opt_report.c",
        "old": "    if (collector == NULL || ir == NULL || profile == NULL ||\n"
               "        profile->target == NULL || profile->target->name == NULL ||\n"
               "        optimization_level == NULL) {",
        "new": "    if (collector == NULL || ir == NULL || profile == NULL ||\n"
               "        optimization_level == NULL) {",
        "target": "tc_backend_efficiency_test",
        "test": ["{build}/tests/tc_backend_efficiency_test", "report", "guarded"],
    },
    {
        "name": "stage-trace-digest",
        "file": "tests/tools/backend_efficiency_stage.py",
        "old": "                    all(b0.valid_digest(value) for value in trace_digests),",
        "new": "                    True,",
        "target": None,
        "test": [sys.executable, "tests/adversarial/backend_efficiency_m2_adversary.py",
                 "--check", "--evidence-only"],
    },
    {
        "name": "stage-provenance-digest",
        "file": "tests/tools/backend_efficiency_stage.py",
        "old": "        require(b0.valid_digest(value.get(field)), f\"invalid provenance {field}\")",
        "new": "        require(True, f\"invalid provenance {field}\")",
        "target": None,
        "test": [sys.executable, "tests/adversarial/backend_efficiency_m2_adversary.py",
                 "--check", "--evidence-only"],
    },
    {
        "name": "smallvec-finalize-partial-mutation",
        "file": "src/frontend/vec.c",
        "old": "    fresh = tc_arena_alloc(arena, bytes);\n"
               "    if (fresh == NULL) {\n"
               "        return NULL;\n"
               "    }\n"
               "    memcpy(fresh, vec->items, bytes);",
        "new": "    fresh = tc_arena_alloc(arena, bytes);\n"
               "    if (fresh == NULL) {\n"
               "        vec->count = 0;\n"
               "        return NULL;\n"
               "    }\n"
               "    memcpy(fresh, vec->items, bytes);",
        "target": "tc_frontend_memory_unit",
        "test": ["{build}/tests/tc_frontend_memory_unit"],
    },
    {
        "name": "chunkvec-compact-capacity",
        "file": "src/frontend/vec.c",
        "old": "void *tc_chunk_vec_compact(TcChunkVec *vec, TcArena *destination) {\n"
               "    void *fresh;\n"
               "    size_t bytes;\n"
               "    size_t i;\n"
               "    if (vec == NULL || destination == NULL || vec->count == 0) {\n"
               "        return NULL;\n"
               "    }\n"
               "    bytes = tc_checked_mul_size(vec->count, vec->element_size);",
        "new": "void *tc_chunk_vec_compact(TcChunkVec *vec, TcArena *destination) {\n"
               "    void *fresh;\n"
               "    size_t bytes;\n"
               "    size_t i;\n"
               "    if (vec == NULL || destination == NULL || vec->count == 0) {\n"
               "        return NULL;\n"
               "    }\n"
               "    bytes = tc_checked_mul_size(vec->capacity, vec->element_size);",
        "target": "tc_frontend_memory_unit",
        "test": ["{build}/tests/tc_frontend_memory_unit"],
    },
    {
        "name": "token-string-early-release",
        "file": "src/frontend/parse.c",
        "old": "    parse_module_body(parser, module);\n"
               "    if (lex.has_diag) {",
        "new": "    tc_arena_destroy(&module->token_arena);\n"
               "    parse_module_body(parser, module);\n"
               "    if (lex.has_diag) {",
        "target": "tc_frontend_memory_unit",
        "test": ["{build}/tests/tc_frontend_memory_unit", "parse-lifetimes"],
    },
    {
        "name": "parse-union-kind-guard",
        "file": "src/frontend/parse.h",
        "old": "static inline TcParseInstr *tc_parse_stmt_instr(TcParseStmt *stmt) {\n"
               "    assert(stmt->kind == TC_STMT_INSTR);\n"
               "    return &stmt->as.instr;\n"
               "}",
        "new": "static inline TcParseInstr *tc_parse_stmt_instr(TcParseStmt *stmt) {\n"
               "    (void)stmt;\n"
               "    return &stmt->as.instr;\n"
               "}",
        "target": "tc_frontend_memory_unit",
        "test": ["{build}/tests/tc_frontend_memory_unit"],
    },
    {
        "name": "string-pool-dense-rehash",
        "file": "src/frontend/string_pool.c",
        "old": "        for (i = 0; i < pool->capacity; i++) {\n"
               "            if (pool->items[i] == NULL) {\n"
               "                continue;\n"
               "            }",
        "new": "        for (i = 0; i < pool->count; i++) {",
        "target": "tc_frontend_memory_unit",
        "test": ["{build}/tests/tc_frontend_memory_unit"],
    },
    {
        "name": "string-pool-embedded-nul",
        "file": "src/frontend/string_pool.c",
        "old": "    if (pool == NULL || bytes == NULL || size == SIZE_MAX ||\n"
               "        memchr(bytes, '\\0', size) != NULL) {",
        "new": "    if (pool == NULL || bytes == NULL || size == SIZE_MAX) {",
        "target": "tc_frontend_memory_unit",
        "test": ["{build}/tests/tc_frontend_memory_unit"],
    },
    {
        "name": "chunkvec-first-chunk-partial-publish",
        "file": "src/frontend/vec.c",
        "old": "        target = tc_arena_alloc(vec->arena, bytes);\n"
               "        if (target == NULL) {\n"
               "            return -1;\n"
               "        }\n"
               "        vec->chunks = chunks;",
        "new": "        vec->chunks = chunks;\n"
               "        target = tc_arena_alloc(vec->arena, bytes);\n"
               "        if (target == NULL) {\n"
               "            return -1;\n"
               "        }",
        "target": "tc_frontend_memory_unit",
        "test": ["{build}/tests/tc_frontend_memory_unit"],
    },
    {
        "name": "parse-body-scratch-retention",
        "file": "src/frontend/parse.c",
        "old": "    function.nbody = body.vec.count;\n"
               "    parse_scratch_release(p);\n"
               "    return function;",
        "new": "    function.nbody = body.vec.count;\n"
               "    return function;",
        "target": "tc_frontend_memory_unit",
        "test": ["{build}/tests/tc_frontend_memory_unit"],
    },
    {
        "name": "preflight-queued-fd-retention",
        "file": 'src/driver/aot_input.c',
        "old": "    queue->paths[queue->count] = canonical;\n"
               "    queue->identities[queue->count] = st;\n"
               "    queue->selected_hashes[queue->count] = 0u;\n"
               "    close(fd);\n"
               "    queue->count++;",
        "new": "    queue->paths[queue->count] = canonical;\n"
               "    queue->identities[queue->count] = st;\n"
               "    queue->selected_hashes[queue->count] = 0u;\n"
               "    queue->count++;",
        "target": "tc-aot",
        "test": [sys.executable, "tests/tools/frontend_memory_preflight_fd.py",
                 "--tc-aot", "{build}/src/driver/tc-aot"],
    },
    {
        "name": "frontend-evidence-measurement-content",
        "file": "tests/tools/frontend_memory_contract.py",
        "old": "    report = load_json(path)\n"
               "    validate_report(report)",
        "new": "    return\n"
               "    report = load_json(path)\n"
               "    validate_report(report)",
        "target": None,
        "test": [sys.executable, "tests/adversarial/frontend_memory_adversary.py"],
    },
    {
        "name": "di-candidate-omission",
        "file": 'src/frontend/sem_flow.c',
        "old": "        flow->local_bit[(size_t)(local - s->locals)] = 0;",
        "new": "        flow->local_bit[(size_t)(local - s->locals)] = -1;",
        "target": "tc_frontend_memory_probe",
        "test": [sys.executable, "tests/tools/frontend_memory_di.py",
                 "--build-dir", "{build}", "--require-m2",
                 "--case", "linear-ok"],
    },
    {
        "name": "di-addr-escape-omission",
        "file": 'src/frontend/sem_flow.c',
        "old": "    case TC_ADDR:\n"
               "        if (instr->nargs >= 2u && instr->args[1].kind == TC_PARG_VALUE) {\n"
               "            flow_mark_value(flow, s, tc_parse_arg_value_const(&instr->args[1]));\n"
               "        }\n"
               "        return;",
        "new": "    case TC_ADDR:\n"
               "        return;",
        "target": "tc_frontend_memory_probe",
        "test": [sys.executable, "tests/tools/frontend_memory_di.py",
                 "--build-dir", "{build}", "--require-m2",
                 "--case", "linear-addr"],
    },
    {
        "name": "di-field-base-omission",
        "file": 'src/frontend/sem_flow.c',
        "old": "static void flow_mark_value(TcFlow *flow, Sem *s, const TcParseValue *value) {\n"
               "    TcLocal *local;\n"
               "    if (value->kind != TC_PVAL_NAME || strcmp(value->base, \"Self\") == 0) {",
        "new": "static void flow_mark_value(TcFlow *flow, Sem *s, const TcParseValue *value) {\n"
               "    TcLocal *local;\n"
               "    if (value->kind != TC_PVAL_NAME || value->nfields != 0 ||\n"
               "        strcmp(value->base, \"Self\") == 0) {",
        "target": "tc_frontend_memory_probe",
        "test": [sys.executable, "tests/tools/frontend_memory_di.py",
                 "--build-dir", "{build}", "--require-m2",
                 "--case", "field-read-uninitialized"],
    },
    {
        "name": "di-unreachable-candidate",
        "file": 'src/frontend/sem_flow.c',
        "old": "        if (node == SIZE_MAX || !flow.reachable[node]) {",
        "new": "        if (node == SIZE_MAX) {",
        "target": "tc_frontend_memory_probe",
        "test": [sys.executable, "tests/tools/frontend_memory_di.py",
                 "--build-dir", "{build}", "--require-m2",
                 "--case", "unreachable"],
    },
    {
        "name": "di-linear-force",
        "file": 'src/frontend/sem_flow.c',
        "old": "    linear = flow_is_linear(&flow, body);",
        "new": "    linear = 1;\n    (void)flow_is_linear;",
        "target": "tc-vm",
        "test": [sys.executable, "tests/tools/frontend_memory_di.py",
                 "--build-dir", "{build}", "--require-m2",
                 "--case", "join-uninitialized"],
    },
    {
        "name": "di-block-base-reset",
        "file": 'src/frontend/sem_flow.c',
        "old": "            flow.bit_base = start;",
        "new": "            flow.bit_base = 0;",
        "target": "tc-vm",
        "test": [sys.executable, "tests/tools/frontend_memory_di.py",
                 "--build-dir", "{build}", "--require-m2",
                 "--case", "chunked-diagnostic-order"],
    },
    {
        "name": "di-pool-residency",
        "file": 'src/frontend/sem_flow.c',
        "old": "        uint64_t *in_pool = (uint64_t *)function_alloc(s, (size_t)(pool_bytes / 2u));\n"
               "        uint64_t *out_pool = (uint64_t *)function_alloc(s, (size_t)(pool_bytes / 2u));\n"
               "        size_t start;\n"
               "        scratch_in = (uint64_t *)function_alloc(\n"
               "            s, block_words * sizeof(uint64_t));\n"
               "        scratch_out = (uint64_t *)function_alloc(\n"
               "            s, block_words * sizeof(uint64_t));\n"
               "        for (start = 0; start < nbits; start += TC_DI_BLOCK_LOCALS) {\n"
               "            size_t block_bits = nbits - start;",
        "new": "        size_t start;\n"
               "        scratch_in = (uint64_t *)function_alloc(\n"
               "            s, block_words * sizeof(uint64_t));\n"
               "        scratch_out = (uint64_t *)function_alloc(\n"
               "            s, block_words * sizeof(uint64_t));\n"
               "        for (start = 0; start < nbits; start += TC_DI_BLOCK_LOCALS) {\n"
               "            uint64_t *in_pool = (uint64_t *)function_alloc(\n"
               "                s, (size_t)(pool_bytes / 2u));\n"
               "            uint64_t *out_pool = (uint64_t *)function_alloc(\n"
               "                s, (size_t)(pool_bytes / 2u));\n"
               "            size_t block_bits = nbits - start;",
        "target": "tc_frontend_memory_probe",
        "test": [sys.executable, "tests/tools/frontend_memory_di.py",
                 "--build-dir", "{build}", "--require-m2",
                 "--case", "chunked-many"],
    },
    {
        "name": "di-sequence-constant",
        "file": "src/diagnostic/diagnostic.c",
        "old": "        buffer->items[i].diag.sequence = (uint64_t)i + 1u;",
        "new": "        buffer->items[i].diag.sequence = 1;",
        "target": "tc_frontend_memory_probe",
        "test": [sys.executable, "tests/tools/frontend_memory_di.py",
                 "--build-dir", "{build}", "--require-m2",
                 "--case", "linear-ok"],
    },
    {
        "name": "di-sequence-counter-reset",
        "file": "src/diagnostic/diagnostic.c",
        "old": "static void diag_buffer_renumber(TcDiagBuffer *buffer) {\n"
               "    size_t i;\n"
               "    for (i = 0; i < buffer->count; i++) {\n"
               "        buffer->items[i].diag.sequence = (uint64_t)i + 1u;\n"
               "    }\n"
               "}",
        "new": "static void diag_buffer_renumber(TcDiagBuffer *buffer) {\n"
               "    size_t i;\n"
               "    for (i = 0; i < buffer->count; i++) {\n"
               "        buffer->items[i].diag.sequence = (uint64_t)i + 1u;\n"
               "    }\n"
               "    buffer->next_sequence = (uint64_t)buffer->count + 1u;\n"
               "}",
        "target": "tc_contract_test",
        "test": ["{build}/tests/tc_contract_test"],
    },
    {
        "name": "di-unit-ordinal-reset",
        "file": 'src/frontend/sem_flow.c',
        "old": "                fs.diag_unit = an->next_diag_unit++;",
        "new": "                fs.diag_unit = 0;",
        "target": "tc_frontend_memory_probe",
        "test": [sys.executable, "tests/tools/frontend_memory_di.py",
                 "--build-dir", "{build}", "--require-m2",
                 "--case", "linear-ok"],
    },
    {
        "name": "di-ordered-append",
        "file": "src/diagnostic/diagnostic.c",
        "old": "        if (diag_entry_compare(&candidate, &buffer->items[index - 1u]) >= 0) {",
        "new": "        if (1) {",
        "target": "tc_contract_test",
        "test": ["{build}/tests/tc_contract_test"],
    },
    {
        "name": "di-limit-off-by-one",
        "file": "src/frontend/sem.c",
        "old": "    if (tc_diag_buffer_count(s->an->diags) > TC_FRONTEND_MAX_DIAGNOSTICS) {",
        "new": "    if (tc_diag_buffer_count(s->an->diags) >= TC_FRONTEND_MAX_DIAGNOSTICS) {",
        "target": "tc-vm",
        "test": [sys.executable, "tests/tools/frontend_memory_di.py",
                 "--build-dir", "{build}", "--require-m2",
                 "--case", "diagnostic-limit-4096"],
    },
    {
        "name": "di-oom-priority",
        "file": "src/frontend/sem.c",
        "old": "    {\n"
                "        TcDiagOrder order;\n"
                "        TcImplError status;\n"
                "        order.module_index = s->module_index;\n"
                "        order.unit_index = s->diag_unit;\n"
                "        order.node_index = (uint32_t)s->flow_node;\n"
                "        order.check_order = s->flow_order++;\n"
                "        status = tc_diag_buffer_push_ordered_key(s->an->diags, diag, &order);\n"
                "        if (status != TC_IMPL_OK) {\n"
                "            s->an->impl = status == TC_IMPL_OOM ? TC_IMPL_OOM : TC_IMPL_INTERNAL;\n"
                "            longjmp(s->an->env, 1);\n"
                "        }\n"
                "    }\n"
                "    if (tc_diag_buffer_count(s->an->diags) > TC_FRONTEND_MAX_DIAGNOSTICS) {\n"
                "        s->an->impl = TC_IMPL_INTERNAL;\n"
                "        longjmp(s->an->env, 1);\n"
                "    }",
        "new": "    if (tc_diag_buffer_count(s->an->diags) >= TC_FRONTEND_MAX_DIAGNOSTICS) {\n"
                "        s->an->impl = TC_IMPL_INTERNAL;\n"
                "        longjmp(s->an->env, 1);\n"
                "    }\n"
                "    {\n"
                "        TcDiagOrder order;\n"
                "        TcImplError status;\n"
                "        order.module_index = s->module_index;\n"
                "        order.unit_index = s->diag_unit;\n"
                "        order.node_index = (uint32_t)s->flow_node;\n"
                "        order.check_order = s->flow_order++;\n"
                "        status = tc_diag_buffer_push_ordered_key(s->an->diags, diag, &order);\n"
                "        if (status != TC_IMPL_OK) {\n"
                "            s->an->impl = status == TC_IMPL_OOM ? TC_IMPL_OOM : TC_IMPL_INTERNAL;\n"
                "            longjmp(s->an->env, 1);\n"
                "        }\n"
                "    }",
        "target": "tc_oom_test",
        "test": ["{build}/tests/tc_oom_test"],
    },
    {
        "name": "di-cross-block-target-order",
        "file": 'src/frontend/sem_flow.c',
        "old": "    if (!bits_get(flow->nodes[node].in, (size_t)bit - flow->bit_base)) {\n"
               "        s->flow_order = 0;\n"
               "        sem_diag_flow(s, TC_CE_UNINITIALIZED, instr->dst_base_span);\n"
               "    }",
        "new": "    if (!bits_get(flow->nodes[node].in, (size_t)bit - flow->bit_base)) {\n"
               "        s->flow_order = 2;\n"
               "        sem_diag_flow(s, TC_CE_UNINITIALIZED, instr->dst_base_span);\n"
               "    }",
        "target": "tc_frontend_memory_probe",
        "test": [sys.executable, "tests/tools/frontend_memory_di.py",
                 "--build-dir", "{build}", "--require-m2",
                 "--case", "chunked-target-read-order"],
    },
    {
        "name": "frontend-evidence-symlink-escape",
        "file": "tests/tools/frontend_memory_contract.py",
        "old": "    try:\n"
               "        path.relative_to(resolved_root)\n"
               "    except ValueError as exc:\n"
               "        raise ContractError(f\"{label} escapes evidence root\") from exc",
        "new": "    try:\n"
               "        path.relative_to(resolved_root)\n"
               "    except ValueError:\n"
               "        pass",
        "target": None,
        "test": [sys.executable, "tests/adversarial/frontend_memory_adversary.py"],
    },
    {
        "name": "frontend-evidence-mutation-map",
        "file": "tests/tools/frontend_memory_contract.py",
        "old": "    \"DI candidate omission\": \"di-candidate-omission\",",
        "new": "    \"DI candidate omission\": \"wrong-mutant\",",
        "target": None,
        "test": [sys.executable, "tests/tools/frontend_memory_evidence.py", "--selftest"],
    },
    {
        "name": "frontend-stats-input-alias-disable",
        "file": "src/frontend/mem_stats.c",
        "old": "        tc_mem_stats_output_disabled = 1;",
        "new": "        (void)tc_mem_stats_output_disabled;",
        "target": "tc-vm",
        "test": [sys.executable, "tests/tools/frontend_memory_stats_isolation.py",
                 "--build-dir", "{build}", "--fixture", "FM-SMALL"],
    },
    {
        "name": "frontend-parse-other-telemetry",
        "file": 'src/frontend/mem_stats.c',
        "old": "    if ((unsigned)kind >= (unsigned)TC_MEM_VECTOR_COUNT) {",
        "new": "    if ((unsigned)kind < (unsigned)TC_MEM_VECTOR_TOKENS ||\n"
               "        (unsigned)kind >= (unsigned)TC_MEM_VECTOR_COUNT) {",
        "target": "tc_frontend_memory_lifecycle",
        "test": ["{build}/tests/tc_frontend_memory_lifecycle"],
    },
    {
        "name": "frontend-ir-freeze-copy-underflow",
        "file": 'src/frontend/irgen_freeze.c',
        "old": "        if (bytes != 0u) {\n"
               "            tc_mem_stats_copy(bytes);\n"
               "        }",
        "new": "        if (0) {\n"
               "            tc_mem_stats_copy(bytes);\n"
               "        }",
        "target": "tc_frontend_memory_lifecycle",
        "test": ["{build}/tests/tc_frontend_memory_lifecycle"],
    },
    {
        "name": "frontend-stats-atomic-publish",
        "file": "src/frontend/mem_stats.c",
        "old": "    if (!failed && rename(temporary, path) == 0) {",
        "new": "    if (!failed && rename(temporary, temporary) == 0) {",
        "target": "tc-vm",
        "test": [sys.executable, "tests/tools/frontend_memory_stats_isolation.py",
                 "--build-dir", "{build}", "--fixture", "FM-SMALL"],
    },
    {
        "name": "frontend-preflight-raw-state",
        "file": "src/driver/aot_input.c",
        "old": "        if (raw_asm) {",
        "new": "        if (0) {",
        "target": "tc-aot",
        "test": [sys.executable, "tests/tools/frontend_memory_preflight_fd.py",
                 "--tc-aot", "{build}/src/driver/tc-aot"],
    },
    {
        "name": "frontend-preflight-identity-bypass",
        "file": "src/driver/aot_driver.c",
        "old": "int tc_aot_same_identity(const struct stat *left, const struct stat *right) {\n"
               "    return left->st_dev == right->st_dev && left->st_ino == right->st_ino;\n"
               "}",
        "new": "int tc_aot_same_identity(const struct stat *left, const struct stat *right) {\n"
               "    (void)left;\n    (void)right;\n    return 0;\n"
               "}",
        "target": "tc-aot",
        "test": [sys.executable, "tests/tools/frontend_memory_preflight_fd.py",
                 "--tc-aot", "{build}/src/driver/tc-aot"],
    },
    {
        "name": "frontend-time-mode-disabled",
        "file": "tests/tools/frontend_memory_gate_reports.py",
        "old": "    return time_only and not sanitizer",
        "new": "    return False",
        "target": None,
        "test": [sys.executable, "tests/adversarial/frontend_memory_adversary.py"],
    },
    {
        "name": "frontend-time-iteration-drift",
        "file": "tests/tools/frontend_memory_gate_reports.py",
        "old": "    if repeat != expected:",
        "new": "    if False:",
        "target": None,
        "test": [sys.executable, "tests/adversarial/frontend_memory_adversary.py"],
    },
    {
        "name": "frontend-reproducible-candidate-binding",
        "file": "tests/tools/frontend_memory_reproducible.py",
        "old": "    require(digest(candidate_binary) == binary_sha256,",
        "new": "    require(True,",
        "target": None,
        "test": [sys.executable, "tests/adversarial/frontend_memory_adversary.py"],
    },
    {
        "name": "frontend-evidence-time-sampling",
        "file": "tests/tools/frontend_memory_contract.py",
        "old": "            time_sampling[\"iterations\"] ==\n"
               "            phase[\"metrics\"][\"time_policy\"][\"parameters\"][\"iterations\"],",
        "new": "            True,",
        "target": None,
        "test": [sys.executable, "tests/adversarial/frontend_memory_adversary.py"],
    },
    {
        "name": "arena-mark-generation-check",
        "file": "src/frontend/arena.c",
        "old": "        mark->generation != arena->generation || arena->nmarks == 0u ||",
        "new": "        0 || arena->nmarks == 0u ||",
        "target": "tc_frontend_memory_unit",
        "test": ["{build}/tests/tc_frontend_memory_unit"],
    },
    {
        "name": "arena-release-older-chain",
        "file": "src/frontend/arena.c",
        "old": "        keep->used = mark->used;",
        "new": "        keep->next = NULL;\n        keep->used = mark->used;",
        "target": "tc_frontend_memory_unit",
        "test": ["{build}/tests/tc_frontend_memory_unit"],
    },
    {
        "name": "m3-retained-index-omission",
        "file": 'src/frontend/sem_import.c',
        "old": "    module->name_slots[slot] = (uint32_t)(index + 1u);",
        "new": "    module->name_slots[slot] = 0u;",
        "target": "tc_frontend_memory_lifecycle",
        "test": ["{build}/tests/tc_frontend_memory_lifecycle"],
    },
    {
        "name": "m3-sem-scratch-retention",
        "file": 'src/frontend/sem_import.c',
        "old": "    tc_arena_destroy(&an->sem_scratch);",
        "new": "    (void)0;",
        "target": "tc_frontend_memory_lifecycle",
        "test": ["{build}/tests/tc_frontend_memory_lifecycle"],
    },
    {
        "name": "m3-function-scratch-retention",
        "file": 'src/frontend/sem_flow.c',
        "old": "    s->nlocals = 0;\n"
               "    s->nlabels = 0;\n"
               " #ifdef TC_FRONTEND_MEMORY_STATS\n"
               "    tc_mem_stats_lifecycle_release(TC_MEM_LIFECYCLE_FUNCTION_SCRATCH,\n"
               "                                   s->an->function_scratch.total);\n"
               " #endif\n"
               "    tc_arena_destroy(&s->an->function_scratch);",
        "new": "    s->nlocals = 0;\n"
               "    s->nlabels = 0;\n"
               " #ifdef TC_FRONTEND_MEMORY_STATS\n"
               "    tc_mem_stats_lifecycle_release(TC_MEM_LIFECYCLE_FUNCTION_SCRATCH,\n"
               "                                   s->an->function_scratch.total);\n"
               " #endif",
        "target": "tc_frontend_memory_lifecycle",
        "test": ["{build}/tests/tc_frontend_memory_lifecycle"],
    },
    {
        "name": "m3-ct-image-borrow",
        "file": 'src/frontend/irgen_freeze.c',
        "old": "    if (source == NULL) {\n"
               "        return NULL;\n"
               "    }\n"
               "    image = (TcInitImage *)freeze_object(an, sizeof(TcInitImage));",
        "new": "    if (source == NULL) {\n"
               "        return NULL;\n"
               "    }\n"
               "    return source;\n"
               "    image = (TcInitImage *)freeze_object(an, sizeof(TcInitImage));",
        "target": "tc_frontend_memory_lifecycle",
        "test": ["{build}/tests/tc_frontend_memory_lifecycle"],
    },
    {
        "name": "m3-ir-shallow-args",
        "file": 'src/frontend/irgen_freeze.c',
        "old": "        copy[i].args = (TcArg *)freeze_array(an, source[i].nargs, sizeof(TcArg));",
        "new": "        copy[i].args = source[i].args;",
        "target": "tc_frontend_memory_lifecycle",
        "test": ["{build}/tests/tc_frontend_memory_lifecycle"],
    },
    {
        "name": "m3-ct-arena-retention",
        "file": "src/frontend/ct.c",
        "old": "    tc_arena_destroy(&an->ct_arena);",
        "new": "    (void)0;",
        "target": "tc_frontend_memory_lifecycle",
        "test": ["{build}/tests/tc_frontend_memory_lifecycle"],
    },
    {
        "name": "m3-ir-builder-retention",
        "file": "src/frontend/sem.c",
        "old": "    tc_arena_destroy(&an->ir_builder);\n"
               "    *out_status = TC_ANALYSIS_OK;",
        "new": "    *out_status = TC_ANALYSIS_OK;",
        "target": "tc_frontend_memory_lifecycle",
        "test": ["{build}/tests/tc_frontend_memory_lifecycle"],
    },
    {
        "name": "m3-parse-early-release",
        "file": "src/frontend/sem.c",
        "old": "    if (tc_ir_build(an) != 0) {",
        "new": "    release_parse_arenas(an);\n"
               "    if (tc_ir_build(an) != 0) {",
        "target": "tc_frontend_memory_lifecycle",
        "test": ["{build}/tests/tc_frontend_memory_lifecycle"],
    },
    {
        "name": "m3-retained-void-fnptr",
        "file": 'src/frontend/sem_type.c',
        "old": "    case TC_PTYPE_VOID:\n"
               "        return tc_type_scalar(an->types, TC_TY_VOID);",
        "new": "    case TC_PTYPE_VOID:\n"
               "        return tc_type_scalar(an->types, type->scalar);",
        "target": "tc_frontend_memory_lifecycle",
        "test": ["{build}/tests/tc_frontend_memory_lifecycle"],
    },
    {
        "name": "m3-span-file-identity",
        "file": 'src/frontend/irgen_freeze.c',
        "old": "        if (an->freeze_file_keys[i] == span.file) {",
        "new": "        if (0) {",
        "target": "tc_frontend_memory_lifecycle",
        "test": ["{build}/tests/tc_frontend_memory_lifecycle"],
    },
    {
        "name": "m3-diagnostic-retained-omission",
        "file": "src/frontend/sem.c",
               "old": "            if (!tc_type_table_freeze(an->types)) {\n"
               "                an->impl = TC_IMPL_INTERNAL;\n"
               "                longjmp(an->env, 1);\n"
               "            }\n"
               "            set_result_diag(an, first);\n"
               "            if (tc_sem_publish_retained(an) != 0) {\n"
               "                an->impl = TC_IMPL_INTERNAL;\n"
               "                longjmp(an->env, 1);\n"
               "            }\n"
               "            if (sem_only) {\n",
               "new": "            if (!tc_type_table_freeze(an->types)) {\n"
               "                an->impl = TC_IMPL_INTERNAL;\n"
               "                longjmp(an->env, 1);\n"
               "            }\n"
               "            set_result_diag(an, first);\n"
               "            if (sem_only) {\n",
        "target": "tc_frontend_memory_lifecycle",
        "test": ["{build}/tests/tc_frontend_memory_lifecycle"],
    },
    {
        "name": "m3-sem-only-diagnostic-parse-retention",
        "file": "src/frontend/sem.c",
               "old": "            if (!tc_type_table_freeze(an->types)) {\n"
               "                an->impl = TC_IMPL_INTERNAL;\n"
               "                longjmp(an->env, 1);\n"
               "            }\n"
               "            set_result_diag(an, first);\n"
               "            if (tc_sem_publish_retained(an) != 0) {\n"
               "                an->impl = TC_IMPL_INTERNAL;\n"
               "                longjmp(an->env, 1);\n"
               "            }\n"
               "            if (sem_only) {\n"
               "                release_parse_arenas(an);\n"
               "            }\n"
               "            *out_status = TC_ANALYSIS_DIAGNOSTIC;\n",
               "new": "            if (!tc_type_table_freeze(an->types)) {\n"
               "                an->impl = TC_IMPL_INTERNAL;\n"
               "                longjmp(an->env, 1);\n"
               "            }\n"
               "            set_result_diag(an, first);\n"
               "            if (tc_sem_publish_retained(an) != 0) {\n"
               "                an->impl = TC_IMPL_INTERNAL;\n"
               "                longjmp(an->env, 1);\n"
               "            }\n"
               "            if (sem_only) {\n"
               "                (void)0;\n"
               "            }\n"
               "            *out_status = TC_ANALYSIS_DIAGNOSTIC;\n",
        "target": "tc_frontend_memory_lifecycle",
        "test": ["{build}/tests/tc_frontend_memory_lifecycle"],
    },
    {
        "name": "g16c-m1-sem-local-visibility",
        "file": 'src/frontend/sem_import.c',
        "old": "    if (s->locals[index].visible_from >= s->stmt_index) {\n"
               "        return NULL;\n"
               "    }",
        "new": "    (void)s->stmt_index;",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_local_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m1-sem-local-visibility"],
    },
    {
        "name": "g16c-m1-sem-statement-map-offset",
        "file": 'src/frontend/sem_flow.c',
        "old": "        s->stmt_to_local[i] = s->nlocals - 1u;",
        "new": "        s->stmt_to_local[i] = s->nlocals;",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_local_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m1-sem-statement-map-offset"],
    },
    {
        "name": "g16c-m1-irgen-local-index-omission",
        "file": 'src/frontend/irgen_instr.c',
        "old": "        ir_local_index_insert(&u, u.nlocals - 1u);",
        "new": "        (void)u.nlocals;",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_local_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m1-irgen-local-index-omission"],
    },
    {
        "name": "g16c-m2-sem-member-index-omission",
        "file": 'src/frontend/sem_import.c',
        "old": "        for (i = 0; i < module->nmembers; i++) {\n"
               "            sem_index_status(\n"
               "                an, tc_name_index_insert(\n"
               "                        &an->sem_scratch, TC_PERF_INDEX_SEM_MEMBER,\n"
               "                        &module->member_index, sem_member_key, module,\n"
               "                        module->nmembers, i));\n"
               "        }",
        "new": "        (void)i;",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_member_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m2-sem-member-index-omission"],
    },
    {
        "name": "g16c-m2-sem-field-index-omission",
        "file": 'src/frontend/sem_type.c',
        "old": "            sem_index_status(\n"
               "                an, tc_name_index_insert(\n"
               "                        &an->arena, TC_PERF_INDEX_SEM_FIELD,\n"
               "                        &slot->field_index, sem_field_key, def,\n"
               "                        structure->nfields, i));",
        "new": "            (void)i;",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_member_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m2-sem-field-index-omission"],
    },
    {
        "name": "g16c-m2-ct-decl-map-offset",
        "file": "src/frontend/ct.c",
        "old": "            map->decl_to_slot[i] = di;",
        "new": "            map->decl_to_slot[i] = di + 1u;",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_member_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m2-ct-decl-map-offset"],
    },
    {
        "name": "g16c-m2-irgen-function-map-omission",
        "file": "src/frontend/irgen.c",
        "old": "            b->func_ids[mi][i] = out->id;",
        "new": "            b->func_ids[mi][i] = UINT32_MAX;",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_member_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m2-irgen-function-map-omission"],
    },
    {
        "name": "g16c-m2-irgen-label-index-omission",
        "file": 'src/frontend/irgen_instr.c',
        "old": "        int status = tc_name_index_insert(\n"
               "            &b->an->ir_builder, TC_PERF_INDEX_IR_LABEL, &u.label_index,\n"
               "            ir_label_key, &u, u.nlabels, i);",
        "new": "        int status = 1;\n"
               "        (void)i;",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_member_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m2-irgen-label-index-omission"],
    },
    {
        "name": "g16c-m2-sem-field-wrong-index",
        "file": "src/frontend/sem.c",
        "old": "    return found ? &def->fields[index] : NULL;",
        "new": "    return found ? &def->fields[index == 0u ? 1u : index - 1u] : NULL;",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_member_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m2-sem-field-wrong-index"],
    },
    {
        "name": "g16c-m2-retained-decl-map-offset",
        "file": 'src/frontend/sem_import.c',
        "old": "                module->retained_decl_to_member[src->decl_index] = i;",
        "new": "                module->retained_decl_to_member[src->decl_index] = i + 1u;",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_member_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m2-retained-decl-map-offset"],
    },
    {
        "name": "g16c-m2-ct-function-map-omission",
        "file": 'src/frontend/sem_import.c',
        "old": "                module->parse_to_retained_func[src->parse_index] = (uint32_t)i;",
        "new": "                module->parse_to_retained_func[src->parse_index] = UINT32_MAX;",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_member_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m2-ct-function-map-omission"],
    },
    {
        "name": "g16c-m2-ct-local-stmt-map-offset",
        "file": "src/frontend/ct.c",
        "old": "        unit->stmt_to_local[i] = *li - 1u;",
        "new": "        unit->stmt_to_local[i] = *li;",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_member_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m2-ct-local-stmt-map-offset"],
    },
    {
        "name": "g16c-m2-ct-local-name-index-omission",
        "file": "src/frontend/ct.c",
        "old": "        ct_index_status(\n"
               "            ct->an, tc_name_index_insert(\n"
               "                        &ct->an->arena, TC_PERF_INDEX_CT_LOCAL, &unit->names,\n"
               "                        ct_unit_name_key, unit, unit->name_cap, i));",
        "new": "        (void)i;\n"
               "        (void)ct_unit_name_key;\n"
               "        (void)ct_index_status;",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_member_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m2-ct-local-name-index-omission"],
    },
    {
        "name": "g16c-m2-irgen-static-map-omission",
        "file": "src/frontend/irgen.c",
        "old": "    b->static_ids[module][decl_index] = object;",
        "new": "    (void)object;\n"
               "    b->static_ids[module][decl_index] = UINT32_MAX;",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_member_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m2-irgen-static-map-omission"],
    },
    {
        "name": "g16c-m2-irgen-function-map-offset",
        "file": "src/frontend/irgen.c",
        "old": "            b->func_ids[mi][i] = out->id;",
        "new": "            b->func_ids[mi][i] = out->id + 1u;",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_member_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m2-irgen-function-map-offset"],
    },
    {
        "name": "g16c-m2-irgen-label-operand-offset",
        "file": 'src/frontend/irgen_lower.c',
        "old": "    out->kind = TC_OP_LABEL;\n"
               "    out->label = (uint32_t)index;",
        "new": "    out->kind = TC_OP_LABEL;\n"
               "    out->label = (uint32_t)(index + 1u);",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_member_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m2-irgen-label-operand-offset"],
    },
    {
        "name": "g16c-m2-import-local-index-omission",
        "file": 'src/frontend/sem_import.c',
        "old": "    indexes->local_names[indexes->nlocals] = name;\n"
               "    indexes->local_spans[indexes->nlocals] = span;\n"
               "    sem_index_status(\n"
               "        an, tc_name_index_insert(\n"
               "                &an->sem_scratch, TC_PERF_INDEX_SEM_LOCAL, &indexes->locals,\n"
               "                import_local_key, indexes, indexes->local_capacity,\n"
               "                indexes->nlocals));\n"
               "    indexes->nlocals++;",
        "new": "    (void)name;\n"
               "    (void)span;",
        "target": "tc-vm",
        "test": [sys.executable,
                 str(ROOT / "tests/adversarial/frontend_member_index_adversary.py"),
                 "--tc-vm", "{build}/src/driver/tc-vm",
                 "--work-dir", "{build}/mutation-g16c-m2-import-local-index-omission"],
    },
]


def run(command: list[str], cwd: Path, timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, capture_output=True, timeout=timeout)


def failure_tail(result: subprocess.CompletedProcess, limit: int = 4000) -> str:
    text = (result.stdout + result.stderr).decode("utf-8", "replace")
    return text[-limit:]


def target_binary(build: Path, target: str) -> Path | None:
    if target == "tc-aot":
        return build / "src/driver/tc-aot"
    if target == "tc-vm":
        return build / "src/driver/tc-vm"
    if target.startswith("tc_"):
        return build / "tests" / target
    return None


def file_digest(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_object(build: Path, repo: Path, source: Path) -> Path:
    relative = source.relative_to(repo / "src")
    return build / "src/CMakeFiles/tc_core.dir" / (str(relative) + ".o")


def build_target(repo: Path, build: Path, target: str, jobs: int) -> subprocess.CompletedProcess:
    cmake = shutil.which("cmake")
    assert cmake is not None
    return run([cmake, "--build", str(build), "--target", target,
                "-j", str(jobs)], repo, 900)


def focused_test_id(mutant: dict) -> str:
    for part in mutant["test"]:
        if part.endswith(".py"):
            return Path(part).stem
    return mutant["target"] or "source-mutation"


TARGET_ORDER = {
    "tc_contract_test": 0, "tc_vm_test": 1, "tc_aot_test": 2,
    "tc_backend_efficiency_test": 3, "tc-aot": 4, "tc-vm": 5, None: 6,
    "tc_frontend_memory_probe": 7, "tc_oom_test": 8,
    "tc_frontend_memory_lifecycle": 9, "tc_frontend_memory_unit": 10,
    "tc_sem_test": 11, "tc_ir_test": 12,
}


def ordered_mutants() -> list[dict]:
    return sorted(MUTANTS, key=lambda item: (
        TARGET_ORDER.get(item["target"], 99), item["name"]))


def partition_mutants(mutants: list[dict], shard_count: int) -> list[list[dict]]:
    if shard_count < 1:
        raise ValueError("shard count must be positive")
    groups: dict[object, list[dict]] = {}
    for mutant in mutants:
        groups.setdefault(mutant["target"], []).append(mutant)
    weighted = []
    for target, group in groups.items():
        weight = len(group) * 10 + (0 if target is None else 5)
        weighted.append((target, group, weight))
    weighted.sort(key=lambda item: (-item[2], TARGET_ORDER.get(item[0], 99)))
    buckets: list[list[dict]] = [[] for _ in range(shard_count)]
    loads = [0] * shard_count
    for target, group, weight in weighted:
        index = min(range(shard_count), key=lambda value: (loads[value], value))
        buckets[index].extend(group)
        loads[index] += weight
    for bucket in buckets:
        bucket.sort(key=lambda item: (TARGET_ORDER.get(item["target"], 99), item["name"]))
    expected = sorted(mutant["name"] for mutant in mutants)
    observed = sorted(mutant["name"] for bucket in buckets for mutant in bucket)
    if observed != expected:
        raise ValueError("mutant shards do not form an exact partition")
    return buckets


def select_mutants(only: list[str], shard_index: int | None,
                   shard_count: int | None) -> list[dict]:
    ordered = ordered_mutants()
    if only:
        selected = set(only)
        unknown = selected - {item["name"] for item in MUTANTS}
        if unknown:
            raise ValueError(f"unknown mutant(s): {sorted(unknown)}")
        ordered = [item for item in ordered if item["name"] in selected]
        if not ordered:
            raise ValueError("no mutants selected")
    if shard_index is None and shard_count is None:
        return ordered
    if shard_index is None or shard_count is None:
        raise ValueError("shard index and shard count must be supplied together")
    if shard_count < 1 or not 0 <= shard_index < shard_count:
        raise ValueError("invalid mutation shard selector")
    return partition_mutants(ordered, shard_count)[shard_index]


def baseline_targets(mutants: list[dict]) -> list[str]:
    targets = {mutant["target"] for mutant in mutants if mutant["target"] is not None}
    return sorted(targets, key=lambda value: (TARGET_ORDER.get(value, 99), value))


def validate_record(record: object, mutant: dict, commit: str) -> dict:
    if not isinstance(record, dict):
        raise ValueError("mutation record must be an object")
    expected = {
        "schema": "tc-g16-mutation-v1",
        "mutant": mutant["name"],
        "killed": True,
        "expected_failure": True,
        "commit": commit,
        "file": mutant["file"],
        "target": mutant["target"],
    }
    for key, value in expected.items():
        if record.get(key) != value:
            raise ValueError(f"{mutant['name']}: invalid {key}")
    if record.get("kill_kind") not in {"build", "test"}:
        raise ValueError(f"{mutant['name']}: invalid kill kind")
    exit_code = record.get("exit_code")
    if isinstance(exit_code, bool) or not isinstance(exit_code, int) or exit_code == 0:
        raise ValueError(f"{mutant['name']}: invalid exit code")
    if not isinstance(record.get("test_id"), str) or not record["test_id"]:
        raise ValueError(f"{mutant['name']}: invalid test id")
    return record


def validate_records(records: list[object], mutants: list[dict], commit: str) -> list[dict]:
    by_name = {mutant["name"]: mutant for mutant in mutants}
    validated: dict[str, dict] = {}
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("mutant"), str):
            raise ValueError("mutation record has no mutant name")
        name = record["mutant"]
        if name not in by_name:
            raise ValueError(f"unknown mutant record: {name}")
        if name in validated:
            raise ValueError(f"duplicate mutant record: {name}")
        validated[name] = validate_record(record, by_name[name], commit)
    missing = sorted(set(by_name) - set(validated))
    if missing:
        raise ValueError(f"missing mutant record(s): {missing}")
    return [validated[mutant["name"]] for mutant in mutants]


def read_jsonl(path: Path) -> list[object]:
    records = []
    with path.open("r", encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                raise ValueError(f"{path}:{number}: blank mutation record")
            try:
                records.append(json.loads(line))
            except ValueError as exc:
                raise ValueError(f"{path}:{number}: invalid JSON") from exc
    return records


def aggregate_shards(args: argparse.Namespace) -> int:
    if args.shard_count is None or args.shard_count < 1 or \
            args.shard_dir is None or args.jsonl is None:
        raise ValueError("aggregate requires --shard-count, --shard-dir and --jsonl")
    shard_dir = args.shard_dir.resolve()
    jsonl_path = args.jsonl.resolve()
    for path in (shard_dir, jsonl_path):
        try:
            path.relative_to(TMP_ROOT.resolve())
        except ValueError as exc:
            raise ValueError("mutation evidence must remain beneath .tmp/") from exc
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                     text=True).strip()
    mutants = ordered_mutants()
    records: list[object] = []
    for index in range(args.shard_count):
        path = shard_dir / f"shard-{index}.jsonl"
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"missing mutation shard: {path}")
        records.extend(read_jsonl(path))
    validated = validate_records(records, mutants, commit)
    if jsonl_path.is_symlink():
        raise ValueError(f"refusing symlink mutation output: {jsonl_path}")
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    with jsonl_path.open("w", encoding="utf-8") as stream:
        for record in validated:
            stream.write(json.dumps(record, sort_keys=True) + "\n")
    print(f"adversarial mutation: aggregated {len(validated)} mutants from "
          f"{args.shard_count} shard(s)")
    return 0


def selftest() -> int:
    mutants = ordered_mutants()
    for count in (1, 2, 3, 4, 7):
        buckets = partition_mutants(mutants, count)
        if sorted(item["name"] for bucket in buckets for item in bucket) != \
                sorted(item["name"] for item in mutants):
            raise AssertionError(f"invalid partition for {count} shards")
    commit = "0" * 40
    records = [{
        "schema": "tc-g16-mutation-v1", "mutant": mutant["name"],
        "killed": True, "kill_kind": "test", "test_id": "selftest",
        "exit_code": 1, "expected_failure": True, "commit": commit,
        "file": mutant["file"], "target": mutant["target"],
    } for mutant in mutants]
    validate_records(records, mutants, commit)
    for invalid in (records[:-1], [*records, records[0]]):
        try:
            validate_records(invalid, mutants, commit)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid mutation aggregate was accepted")
    print("mutation sharding: partition and fail-closed checks passed")
    return 0


def run_mutants(args: argparse.Namespace, ordered: list[dict],
                jsonl_path: Path | None) -> int:
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                     text=True).strip()
    failures: list[str] = []
    jsonl_context = jsonl_path.open("w", encoding="utf-8") \
        if jsonl_path is not None else nullcontext(None)
    with jsonl_context as jsonl_stream, \
            tempfile.TemporaryDirectory(prefix="adversarial-mutation-",
                                        dir=TMP_ROOT) as temporary:
        work = Path(temporary)
        repo = work / "repo"
        shutil.copytree(
            ROOT, repo,
            ignore=shutil.ignore_patterns(".git", ".tmp", "build", "build-*", "__pycache__"),
        )
        build = repo / ".tmp" / "build"
        cmake = shutil.which("cmake")
        clang = toolchain.which("clang")
        if cmake is None:
            print("mutation test: cmake is required", file=sys.stderr)
            return 1
        configure = run([cmake, "-S", str(repo), "-B", str(build),
                         f"-DCMAKE_C_COMPILER={clang}",
                         "-DTC_ENABLE_AOT_TESTS=OFF",
                         "-DTC_FRONTEND_MEMORY_STATS=ON"], repo, 600)
        if configure.returncode != 0:
            print("mutation test: configure failed\n" + failure_tail(configure), file=sys.stderr)
            return 1
        targets = baseline_targets(ordered)
        if targets:
            baseline = run([cmake, "--build", str(build), "--target", *targets,
                            "-j", str(args.jobs)], repo, 900)
            if baseline.returncode != 0:
                print("mutation test: baseline build failed\n" + failure_tail(baseline),
                      file=sys.stderr)
                return 1
        previous_target = None
        for mutant in ordered:
            if previous_target is not None and previous_target != mutant["target"]:
                restored = build_target(repo, build, previous_target, args.jobs)
                if restored.returncode != 0:
                    failures.append(
                        f"baseline restore for {previous_target} failed\n"
                        + failure_tail(restored))
            previous_target = mutant["target"]
            path = repo / mutant["file"]
            original = path.read_text(encoding="utf-8")
            if mutant["old"] not in original:
                failures.append(f"{mutant['name']}: mutation anchor not found")
                continue
            binary = target_binary(build, mutant["target"]) \
                if mutant["target"] is not None else None
            before = file_digest(binary)
            try:
                path.write_text(original.replace(mutant["old"], mutant["new"], 1),
                                encoding="utf-8")
                future = time.time() + 5.0
                os.utime(path, (future, future))
                if mutant["target"] is not None:
                    object_path = source_object(build, repo, path)
                    if object_path.is_file():
                        object_path.unlink()
                    if binary is not None and binary.is_file():
                        binary.unlink()
                    core_library = build / "src/libtc_core.a"
                    if core_library.is_file():
                        core_library.unlink()
                    built = build_target(repo, build, mutant["target"], args.jobs)
                    if built.returncode < 0 or built.returncode in {124, 137}:
                        failures.append(
                            f"{mutant['name']}: mutant build died by signal or timeout")
                        print(f"{mutant['name']}: INVALID BUILD KILL\n"
                              f"{failure_tail(built, 2000)}")
                        continue
                    if built.returncode != 0:
                        if jsonl_stream is not None:
                            record = {
                                "schema": "tc-g16-mutation-v1", "mutant": mutant["name"],
                                "killed": True, "kill_kind": "build",
                                "test_id": focused_test_id(mutant),
                                "exit_code": built.returncode, "expected_failure": True,
                                "commit": commit, "file": mutant["file"],
                                "target": mutant["target"],
                                "command": ["cmake", "--build", str(build), "--target",
                                            mutant["target"], "-j", str(args.jobs)],
                            }
                            jsonl_stream.write(json.dumps(record, sort_keys=True) + "\n")
                            jsonl_stream.flush()
                        print(f"{mutant['name']}: killed at build")
                        continue
                    after = file_digest(binary)
                    if before is not None and after == before:
                        failures.append(
                            f"{mutant['name']}: incremental build did not change "
                            f"{mutant['target']} (object={object_path}, "
                            f"binary={binary}, before={before}, after={after})")
                        continue
                command = [part.format(build=build) for part in mutant["test"]]
                result = run(command, repo, 900)
                if result.returncode == 0:
                    failures.append(f"{mutant['name']}: mutant survived")
                    print(f"{mutant['name']}: SURVIVED\n{failure_tail(result, 2000)}")
                elif result.returncode < 0 or result.returncode in {124, 137}:
                    failures.append(f"{mutant['name']}: mutant died by signal or timeout")
                    print(f"{mutant['name']}: INVALID KILL\n{failure_tail(result, 2000)}")
                else:
                    if jsonl_stream is not None:
                        record = {
                            "schema": "tc-g16-mutation-v1", "mutant": mutant["name"],
                            "killed": True, "kill_kind": "test",
                            "test_id": focused_test_id(mutant),
                            "exit_code": result.returncode, "expected_failure": True,
                            "commit": commit, "file": mutant["file"],
                            "target": mutant["target"], "command": command,
                        }
                        jsonl_stream.write(json.dumps(record, sort_keys=True) + "\n")
                        jsonl_stream.flush()
                    print(f"{mutant['name']}: killed by test")
            finally:
                path.write_text(original, encoding="utf-8")
                future = time.time() + 5.0
                os.utime(path, (future, future))
    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        print(f"adversarial mutation: {len(failures)} failure(s)")
        return 1
    print(f"adversarial mutation: {len(ordered)} mutants killed")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--only", action="append", default=[],
                        help="run only named mutants (repeatable)")
    parser.add_argument("--jsonl", type=Path,
                        help="write structured kill records beneath .tmp/")
    parser.add_argument("--shard-index", type=int)
    parser.add_argument("--shard-count", type=int)
    parser.add_argument("--shard-dir", type=Path,
                        help="directory containing shard-N.jsonl records")
    parser.add_argument("--aggregate", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.selftest:
        return selftest()
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    jsonl_path = None
    if args.jsonl is not None:
        jsonl_path = args.jsonl.resolve()
        try:
            jsonl_path.relative_to(TMP_ROOT.resolve())
        except ValueError:
            parser.error("--jsonl must remain beneath .tmp/")
        jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if args.aggregate:
            if args.only or args.shard_index is not None:
                parser.error("--aggregate cannot be combined with --only or --shard-index")
            try:
                return aggregate_shards(args)
            except ValueError as exc:
                print(f"mutation test: {exc}", file=sys.stderr)
                return 1
        ordered = select_mutants(args.only, args.shard_index, args.shard_count)
    except ValueError as exc:
        print(f"mutation test: {exc}", file=sys.stderr)
        return 2
    return run_mutants(args, ordered, jsonl_path)


if __name__ == "__main__":
    raise SystemExit(main())
