/* TC 0.0.46 riscv32 emitter support module: emit_entry.c. */
#include "backend/riscv32/emit_internal.h"

#include <stdarg.h>
#include <stdlib.h>
#include <string.h>

#include "base/checked.h"
#include "backend/common/asm_emit.h"
#include "backend/common/debug_emit.h"
#include "backend/common/frame_analysis.h"
#include "backend/common/intrinsic_bits.h"
#include "backend/common/opt_facts.h"
#include "backend/common/rt_frame_table.h"
#include "diagnostic/diagnostic.h"
#include "frontend/perf_stats.h"
#include "ir/intrinsic.h"
#include "runtime/trap.h"

/* ------------------------------------------------------------------------- */
/* Preflight and entry point.                                                */
/* ------------------------------------------------------------------------- */

int riscv32_preflight_ir(TcRiscv32Emitter *emitter) {
    size_t u;
    size_t b;
    size_t i;
    size_t f;
    if (emitter->ir->profile != NULL &&
        emitter->ir->profile->addr_width != emitter->profile->addr_width) {
        tc_riscv32_error(
            emitter,
            "IR profile width does not match the emitter profile");
        return 0;
    }
    if (emitter->profile->addr_width != 32u ||
        emitter->profile->target == NULL ||
        emitter->profile->target->addr_width != 32u ||
        !emitter->profile->little_endian) {
        tc_riscv32_error(emitter,
                         "the RISC-V 32 backend requires a 32-bit "
                         "little-endian profile");
        return 0;
    }
    if (emitter->profile->target->abi != &tc_abi_ilp32_riscv) {
        tc_riscv32_error(emitter,
                         "the RISC-V 32 backend requires the ILP32 ABI");
        return 0;
    }
    if (emitter->profile->disable_icf != 1) {
        tc_riscv32_error(emitter, "the profile must disable ICF");
        return 0;
    }
    {
        uint64_t static_limit =
            emitter->profile->region[TC_REG_STATIC].size;
        size_t object_index;
        for (object_index = 0; object_index < emitter->ir->nobjects;
             object_index++) {
            const TcObject *object = &emitter->ir->objects[object_index];
            if (object->region != TC_REG_STATIC) {
                continue;
            }
            if (object->offset > static_limit ||
                object->size > static_limit - object->offset) {
                tc_riscv32_internal_error(
                    emitter,
                    "static object %u at offset %llu size %llu exceeds the "
                    "profile static region (%llu bytes)",
                    (unsigned)object_index,
                    (unsigned long long)object->offset,
                    (unsigned long long)object->size,
                    (unsigned long long)static_limit);
                return 0;
            }
        }
    }
    for (f = 0; f < emitter->ir->nfuncs; f++) {
        const TcFunc *func = &emitter->ir->funcs[f];
        size_t p;
        if (func->body == NULL) {
            tc_riscv32_error(emitter, "function %u has no body",
                             (unsigned)f);
            return 0;
        }
        for (p = 0; p < func->sig.nparams; p++) {
            const TcType *type = func->sig.params[p].type;
            int ok = 0;
            if (type == NULL ||
                (type->tag != TC_TY_STRUCT &&
                 !tc_riscv32_type_is_scalar_value(type))) {
                tc_riscv32_error(emitter,
                                 "function %u parameter %u has an "
                                 "unsupported type",
                                 (unsigned)f, (unsigned)p);
                return 0;
            }
            (void)tc_riscv32_type_size(emitter->ir, type, &ok);
            if (!ok) {
                tc_riscv32_error(emitter,
                                 "function %u parameter %u has an "
                                 "incomplete type",
                                 (unsigned)f, (unsigned)p);
                return 0;
            }
        }
        if (func->sig.ret != NULL && func->sig.ret->tag != TC_TY_VOID) {
            int ok = 0;
            const TcType *ret = func->sig.ret;
            if (ret->tag != TC_TY_STRUCT &&
                !tc_riscv32_type_is_scalar_value(ret)) {
                tc_riscv32_error(emitter,
                                 "function %u returns an unsupported type",
                                 (unsigned)f);
                return 0;
            }
            (void)tc_riscv32_type_size(emitter->ir, ret, &ok);
            if (!ok) {
                tc_riscv32_error(emitter,
                                 "function %u returns an incomplete type",
                                 (unsigned)f);
                return 0;
            }
        }
    }
    for (u = 0; u < emitter->ir->nunits; u++) {
        const TcUnit *unit = &emitter->ir->units[u];
        size_t v;
        if (unit->nblocks == 0 || unit->entry >= unit->nblocks) {
            tc_riscv32_error(emitter, "unit entry block is invalid");
            return 0;
        }
        for (v = 0; v < unit->nvregs; v++) {
            const TcType *type = unit->vreg_types[v];
            if (type == NULL) {
                tc_riscv32_error(emitter, "vreg %u has no type",
                                 (unsigned)v);
                return 0;
            }
            if (type->tag != TC_TY_STRUCT &&
                !tc_riscv32_type_is_scalar_value(type)) {
                tc_riscv32_error(emitter,
                                 "vreg %u has no supported value type",
                                 (unsigned)v);
                return 0;
            }
            if (unit->vreg_objects != NULL && v < unit->nvreg_objects &&
                unit->vreg_objects[v] != UINT32_MAX) {
                uint32_t oid = unit->vreg_objects[v];
                if (oid >= emitter->ir->nobjects) {
                    tc_riscv32_error(emitter,
                                     "vreg %u refers to invalid object %u",
                                     (unsigned)v, (unsigned)oid);
                    return 0;
                }
                if (emitter->ir->objects[oid].region != TC_REG_FRAME &&
                    emitter->ir->objects[oid].region != TC_REG_STATIC) {
                    tc_riscv32_error(
                        emitter,
                        "vreg %u has an unsupported object region",
                        (unsigned)v);
                    return 0;
                }
            }
        }
        if (unit->func_id != TC_UNIT_TOP_LEVEL &&
            unit->func_id < emitter->ir->nfuncs) {
            size_t nparams =
                emitter->ir->funcs[unit->func_id].sig.nparams;
            if (unit->nvregs < nparams) {
                tc_riscv32_error(
                    emitter,
                    "function %u has fewer vregs than parameters",
                    (unsigned)unit->func_id);
                return 0;
            }
        }
        for (b = 0; b < unit->nblocks; b++) {
            for (i = 0; i < unit->blocks[b].n; i++) {
                const TcInstr *instr = &unit->blocks[b].instrs[i];
                if (instr->op < 0 || instr->op >= TC_OPCODE_COUNT) {
                    tc_riscv32_error(emitter, "invalid opcode %d",
                                     (int)instr->op);
                    return 0;
                }
            }
        }
    }
    return 1;
}

int riscv32_abi_matches_classifier(const TcABIDesc *abi) {
    return abi != NULL && abi->hfa == 0 &&
           abi->composite_max_bytes == 8u && abi->stack_align == 16u &&
           abi->int64_pair == 1 && abi->float64_pair == 1 &&
           abi->composite_return == TC_ABI_RET_INDIRECT;
}

TcRiscv32EmitStatus tc_riscv32_emit_asm(FILE *out, const TcIR *ir,
                                        const TcPlatformProfile *profile,
                                        const TcTargetDesc *target,
                                        const TcLineMap *linemap,
                                        char *error_message,
                                        size_t error_capacity,
                                        TcTargetStats *target_stats,
                                         TcBeOptCollector *opt_collector) {
    TcRiscv32Emitter emitter;
    size_t u;
    int saw_top = 0;
    if (out == NULL || ir == NULL || profile == NULL || target == NULL) {
        if (error_message != NULL && error_capacity != 0) {
            snprintf(error_message, error_capacity,
                     "missing emitter argument");
        }
        return TC_RISCV32_EMIT_INTERNAL;
    }
    if (target != profile->target) {
        if (error_message != NULL && error_capacity != 0) {
            snprintf(error_message, error_capacity,
                     "target descriptor does not match the profile");
        }
        return TC_RISCV32_EMIT_INTERNAL;
    }
    if (!riscv32_abi_matches_classifier(target->abi)) {
        if (error_message != NULL && error_capacity != 0) {
            snprintf(error_message, error_capacity,
                     "profile ABI descriptor does not match the RISC-V 32 "
                     "classifier");
        }
        return TC_RISCV32_EMIT_INTERNAL;
    }
    memset(&emitter, 0, sizeof(emitter));
    if (target_stats != NULL) {
        memset(target_stats, 0, sizeof(*target_stats));
        emitter.emit_counter.active = 1;
        emitter.emit_counter.target = TC_EMIT_TARGET_RISCV32;
    }
    emitter.ir = ir;
    emitter.linemap = linemap;
    emitter.profile = profile;
    emitter.alloc = profile->alloc != NULL ? profile->alloc
                                           : tc_allocator_libc();
    emitter.out = out;
    emitter.error_message = error_message;
    emitter.error_capacity = error_capacity;
    emitter.opt_collector = opt_collector;
    if (!riscv32_preflight_ir(&emitter)) {
        emitter.alloc->free(emitter.alloc->ctx, emitter.types);
        emitter.alloc->free(emitter.alloc->ctx, emitter.type_ids);
        if (emitter.output_failed || ferror(out)) {
            return TC_RISCV32_EMIT_IO;
        }
        if (emitter.oom_failed) {
            return TC_RISCV32_EMIT_OOM;
        }
        if (emitter.internal_error) {
            return TC_RISCV32_EMIT_INTERNAL;
        }
        return emitter.failed ? TC_RISCV32_EMIT_UNSUPPORTED
                              : TC_RISCV32_EMIT_INTERNAL;
    }
    tc_riscv32_write(&emitter,
                     "  /* TC 0.0.46 RISC-V 32 assembly (profile %s) */\n"
                     "  .option norelax\n",
                     profile->target != NULL && profile->target->name != NULL
                         ? profile->target->name
                         : "?");
    if (linemap != NULL) {
        TcImplError impl = tc_debug_emit_files(out, linemap);
        if (impl == TC_IMPL_OK) {
            impl = tc_debug_emit_begin(out);
        }
        if (impl != TC_IMPL_OK) {
            tc_emit_stats_free(&emitter.emit_counter);
            emitter.alloc->free(emitter.alloc->ctx, emitter.types);
            emitter.alloc->free(emitter.alloc->ctx, emitter.type_ids);
            if (impl == TC_IMPL_IO) {
                return TC_RISCV32_EMIT_IO;
            }
            return TC_RISCV32_EMIT_INTERNAL;
        }
    }
    tc_source_files_init(&emitter.source_files, emitter.alloc);
    for (u = 0; u < ir->nunits; u++) {
        if (ir->units[u].func_id == TC_UNIT_TOP_LEVEL) {
            saw_top = 1;
        }
        riscv32_emit_unit(&emitter, &ir->units[u], u);
        if (emitter.failed) {
            break;
        }
    }
    if (!emitter.failed && linemap != NULL) {
        TcImplError impl = tc_debug_emit_end(out, linemap,
                                             target->addr_width / 8u);
        if (impl != TC_IMPL_OK) {
            emitter.failed = 1;
            if (impl == TC_IMPL_IO) {
                emitter.output_failed = 1;
            } else {
                emitter.internal_error = 1;
            }
        }
    }
    if (!emitter.failed && !saw_top) {
        tc_riscv32_error(&emitter, "program has no top-level unit");
    }
    if (!emitter.failed) {
        for (u = 0; u < ir->nunits; u++) {
            riscv32_emit_unit_descriptors(&emitter, &ir->units[u], u);
            if (emitter.failed) {
                break;
            }
        }
    }
    if (!emitter.failed) {
        (void)riscv32_emit_static_region(&emitter);
    }
    if (!emitter.failed) {
        riscv32_emit_platform_constants(&emitter);
    }
    if (!emitter.failed) {
        riscv32_emit_static_shadow(&emitter);
    }
    if (!emitter.failed) {
        riscv32_emit_source_file_strings(&emitter);
    }
    if (!emitter.failed) {
        tc_riscv32_write(&emitter,
                         "\n  .section .note.GNU-stack,\"\",@progbits\n");
    }
    tc_emit_stats_free(&emitter.emit_counter);
    tc_source_files_destroy(&emitter.source_files);
    emitter.alloc->free(emitter.alloc->ctx, emitter.types);
    emitter.alloc->free(emitter.alloc->ctx, emitter.type_ids);
    if (emitter.failed) {
        if (emitter.output_failed || ferror(out)) {
            return TC_RISCV32_EMIT_IO;
        }
        return emitter.oom_failed ? TC_RISCV32_EMIT_OOM
                                  : TC_RISCV32_EMIT_INTERNAL;
    }
    if (ferror(out)) {
        return TC_RISCV32_EMIT_IO;
    }
    if (emitter.emit_counter.code_bytes == UINT64_MAX) {
        return TC_RISCV32_EMIT_INTERNAL;
    }
    if (target_stats != NULL) {
        target_stats->frame_max = emitter.frame_max;
        target_stats->code_bytes = emitter.emit_counter.code_bytes;
    }
    return TC_RISCV32_EMIT_OK;
}
