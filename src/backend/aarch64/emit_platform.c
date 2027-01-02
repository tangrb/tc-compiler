/* TC 0.0.46 aarch64 emitter support module: emit_platform.c. */
#include "backend/aarch64/emit_internal.h"

#include <stdarg.h>
#include <stdlib.h>
#include <string.h>

#include "base/checked.h"
#include "backend/common/asm_emit.h"
#include "backend/common/debug_emit.h"
#include "backend/common/frame_analysis.h"
#include "backend/common/intrinsic_bits.h"
#include "backend/common/opt_facts.h"
#include "backend/common/rt_abi.h"
#include "backend/common/rt_frame_table.h"
#include "diagnostic/diagnostic.h"
#include "frontend/perf_stats.h"
#include "ir/intrinsic.h"
#include "runtime/trap.h"

/* ------------------------------------------------------------------------- */
/* Platform constants, source strings and entry point.                       */
/* ------------------------------------------------------------------------- */

void a64_emit_platform_constants(TcA64Emitter *emitter) {
    tc_a64_write(emitter,
                 "\n  .data\n  .p2align 3\n"
                 "  .globl %s\n%s:\n  .quad %llu\n"
                 "  .globl %s\n%s:\n  .quad %llu\n"
                 "  .globl %s\n%s:\n  .quad %llu\n"
                 "  .globl %s\n%s:\n  .quad %llu\n"
                 "  .globl %s\n%s:\n  .quad %llu\n"
                 "  .globl %s\n%s:\n  .quad %llu\n"
                 "  .globl %s\n%s:\n  .quad %llu\n"
                 "  .globl %s\n%s:\n  .quad %llu\n",
                 TC_RT_SYM_DEVICE_BASE, TC_RT_SYM_DEVICE_BASE,
                 (unsigned long long)emitter->profile->region[TC_REG_DEVICE].base,
                 TC_RT_SYM_DEVICE_SIZE, TC_RT_SYM_DEVICE_SIZE,
                 (unsigned long long)emitter->profile->region[TC_REG_DEVICE].size,
                 TC_RT_SYM_DEVICE_POLICY, TC_RT_SYM_DEVICE_POLICY,
                 (unsigned long long)emitter->profile->device,
                 TC_RT_SYM_HEAP_BASE, TC_RT_SYM_HEAP_BASE,
                 (unsigned long long)emitter->profile->region[TC_REG_HEAP].base,
                 TC_RT_SYM_HEAP_SIZE, TC_RT_SYM_HEAP_SIZE,
                 (unsigned long long)emitter->profile->region[TC_REG_HEAP].size,
                 TC_RT_SYM_CHECKED, TC_RT_SYM_CHECKED,
                 (unsigned long long)(emitter->profile->checked_build ? 1u : 0u),
                 TC_RT_SYM_NORMAL_STATUS, TC_RT_SYM_NORMAL_STATUS,
                 (unsigned long long)(emitter->profile->exit.normal_status),
                 TC_RT_SYM_TRAP_STATUS, TC_RT_SYM_TRAP_STATUS,
                 (unsigned long long)(emitter->profile->exit.trap_status));
}

void a64_emit_static_shadow(TcA64Emitter *emitter) {
    uint64_t size = 1;
    size_t i;
    for (i = 0; i < emitter->ir->nobjects; i++) {
        const TcObject *object = &emitter->ir->objects[i];
        if (object->region != TC_REG_STATIC) {
            continue;
        }
        if (object->offset + object->size > size) {
            size = object->offset + object->size;
        }
    }
    size = (size + 7u) / 8u;
    tc_a64_write(emitter,
                 "\n  .bss\n  .p2align 3\n"
                 "  .globl %s\n%s:\n  .zero %llu\n",
                 TC_RT_SYM_STATIC_SHADOW, TC_RT_SYM_STATIC_SHADOW,
                 (unsigned long long)size);
}

void a64_emit_source_file_strings(TcA64Emitter *emitter) {
    size_t i;
    if (emitter->source_files.count == 0) {
        return;
    }
    tc_a64_write(emitter, "\n  .section .rodata.tc_source_files,\"a\",%%progbits\n");
    for (i = 0; i < emitter->source_files.count; i++) {
        const char *p = tc_source_files_at(&emitter->source_files, i);
        if (p == NULL) {
            tc_a64_internal_error(emitter, "invalid source-file table");
            return;
        }
        tc_a64_write(emitter, ".Lsource_file_%zu:\n  .asciz \"", i);
        while (*p != '\0') {
            unsigned char c = (unsigned char)*p++;
            if (c == '"' || c == '\\') {
                tc_a64_write(emitter, "\\%c", c);
            } else if (c >= 0x20 && c < 0x7f) {
                tc_a64_write(emitter, "%c", c);
            } else {
                tc_a64_write(emitter, "\\%03o", (unsigned)c);
            }
        }
        tc_a64_write(emitter, "\"\n");
    }
}

int a64_preflight_ir(TcA64Emitter *emitter) {
    size_t u;
    size_t b;
    size_t i;
    size_t f;
    if (emitter->ir->profile != NULL &&
        emitter->ir->profile->addr_width != emitter->profile->addr_width) {
        tc_a64_error(emitter, "IR profile width does not match the emitter profile");
        return 0;
    }
    if (emitter->profile->addr_width != 64u ||
        emitter->profile->target == NULL ||
        emitter->profile->target->addr_width != 64u ||
        !emitter->profile->little_endian) {
        tc_a64_error(emitter,
                     "the AArch64 backend requires a 64-bit little-endian "
                     "profile");
        return 0;
    }
    if (emitter->profile->target != NULL &&
        emitter->profile->target->name != NULL &&
        strcmp(emitter->profile->target->name, "aarch64-linux-user") == 0 &&
        emitter->profile->device != TC_DEV_REJECT) {
        /* The hosted semihosting platform instance maps no device memory; a
         * non-reject policy needs the freestanding device instance. */
        tc_a64_error(emitter,
                     "the hosted AArch64 platform instance requires the "
                     "TC_DEV_REJECT device policy");
        return 0;
    }
    if (emitter->profile->disable_icf != 1) {
        tc_a64_error(emitter, "the profile must disable ICF");
        return 0;
    }
    {
        /* The platform profile bounds the static region; the reference VM
         * rejects a program whose static layout exceeds it as an
         * implementation error, so the backend applies the same bound. */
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
                tc_a64_internal_error(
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
            tc_a64_error(emitter, "function %u has no body", (unsigned)f);
            return 0;
        }
        for (p = 0; p < func->sig.nparams; p++) {
            const TcType *type = func->sig.params[p].type;
            int ok = 0;
            if (type == NULL ||
                (type->tag != TC_TY_STRUCT &&
                 !tc_a64_type_is_scalar_value(type))) {
                tc_a64_error(emitter, "function %u parameter %u has an "
                                      "unsupported type",
                             (unsigned)f, (unsigned)p);
                return 0;
            }
            (void)tc_a64_type_size(emitter->ir, type, &ok);
            if (!ok) {
                tc_a64_error(emitter, "function %u parameter %u has an "
                                      "incomplete type",
                             (unsigned)f, (unsigned)p);
                return 0;
            }
        }
        if (func->sig.ret != NULL && func->sig.ret->tag != TC_TY_VOID) {
            int ok = 0;
            const TcType *ret = func->sig.ret;
            if (ret->tag != TC_TY_STRUCT && !tc_a64_type_is_scalar_value(ret)) {
                tc_a64_error(emitter, "function %u returns an unsupported type",
                             (unsigned)f);
                return 0;
            }
            (void)tc_a64_type_size(emitter->ir, ret, &ok);
            if (!ok) {
                tc_a64_error(emitter, "function %u returns an incomplete type",
                             (unsigned)f);
                return 0;
            }
        }
    }
    for (u = 0; u < emitter->ir->nunits; u++) {
        const TcUnit *unit = &emitter->ir->units[u];
        size_t v;
        if (unit->nblocks == 0 || unit->entry >= unit->nblocks) {
            tc_a64_error(emitter, "unit entry block is invalid");
            return 0;
        }
        for (v = 0; v < unit->nvregs; v++) {
            const TcType *type = unit->vreg_types[v];
            if (type == NULL) {
                tc_a64_error(emitter, "vreg %u has no type", (unsigned)v);
                return 0;
            }
            if (type->tag != TC_TY_STRUCT &&
                !tc_a64_type_is_scalar_value(type)) {
                tc_a64_error(emitter, "vreg %u has no supported value type",
                             (unsigned)v);
                return 0;
            }
            if (unit->vreg_objects != NULL && v < unit->nvreg_objects &&
                unit->vreg_objects[v] != UINT32_MAX) {
                uint32_t oid = unit->vreg_objects[v];
                if (oid >= emitter->ir->nobjects) {
                    tc_a64_error(emitter, "vreg %u refers to invalid object %u",
                                 (unsigned)v, (unsigned)oid);
                    return 0;
                }
                if (emitter->ir->objects[oid].region != TC_REG_FRAME &&
                    emitter->ir->objects[oid].region != TC_REG_STATIC) {
                    tc_a64_error(emitter,
                                 "vreg %u has an unsupported object region",
                                 (unsigned)v);
                    return 0;
                }
            }
        }
        if (unit->func_id != TC_UNIT_TOP_LEVEL &&
            unit->func_id < emitter->ir->nfuncs) {
            size_t nparams = emitter->ir->funcs[unit->func_id].sig.nparams;
            if (unit->nvregs < nparams) {
                tc_a64_error(emitter,
                             "function %u has fewer vregs than parameters",
                             (unsigned)unit->func_id);
                return 0;
            }
        }
        for (b = 0; b < unit->nblocks; b++) {
            for (i = 0; i < unit->blocks[b].n; i++) {
                const TcInstr *instr = &unit->blocks[b].instrs[i];
                if (instr->op < 0 || instr->op >= TC_OPCODE_COUNT) {
                    tc_a64_error(emitter, "invalid opcode %d", (int)instr->op);
                    return 0;
                }
            }
        }
    }
    return 1;
}

int a64_abi_matches_classifier(const TcABIDesc *abi) {
    return abi != NULL && abi->hfa == 1 &&
           abi->composite_max_bytes == 16u && abi->hfa_max_regs == 4u &&
           abi->stack_align == 16u;
}

TcAArch64EmitStatus tc_aarch64_emit_asm(FILE *out, const TcIR *ir,
                                        const TcPlatformProfile *profile,
                                        const TcTargetDesc *target,
                                        const TcLineMap *linemap,
                                        char *error_message,
                                        size_t error_capacity,
                                        TcTargetStats *target_stats,
                                         TcBeOptCollector *opt_collector) {
    TcA64Emitter emitter;
    size_t u;
    int saw_top = 0;
    if (out == NULL || ir == NULL || profile == NULL || target == NULL) {
        if (error_message != NULL && error_capacity != 0) {
            snprintf(error_message, error_capacity, "missing emitter argument");
        }
        return TC_AARCH64_EMIT_INTERNAL;
    }
    if (target != profile->target) {
        if (error_message != NULL && error_capacity != 0) {
            snprintf(error_message, error_capacity,
                     "target descriptor does not match the profile");
        }
        return TC_AARCH64_EMIT_INTERNAL;
    }
    if (!a64_abi_matches_classifier(target->abi)) {
        if (error_message != NULL && error_capacity != 0) {
            snprintf(error_message, error_capacity,
                     "profile ABI descriptor does not match the AArch64 "
                     "classifier");
        }
        return TC_AARCH64_EMIT_INTERNAL;
    }
    memset(&emitter, 0, sizeof(emitter));
    if (target_stats != NULL) {
        memset(target_stats, 0, sizeof(*target_stats));
        emitter.emit_counter.active = 1;
        emitter.emit_counter.target = TC_EMIT_TARGET_FIXED4;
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
    if (!a64_preflight_ir(&emitter)) {
        emitter.alloc->free(emitter.alloc->ctx, emitter.types);
        emitter.alloc->free(emitter.alloc->ctx, emitter.type_ids);
        if (emitter.output_failed || ferror(out)) {
            return TC_AARCH64_EMIT_IO;
        }
        if (emitter.oom_failed) {
            return TC_AARCH64_EMIT_OOM;
        }
        if (emitter.internal_error) {
            return TC_AARCH64_EMIT_INTERNAL;
        }
        return emitter.failed ? TC_AARCH64_EMIT_UNSUPPORTED
                              : TC_AARCH64_EMIT_INTERNAL;
    }
    tc_a64_write(&emitter,
                 "  /* TC 0.0.46 AArch64 assembly (profile %s) */\n",
                 profile->target != NULL && profile->target->name != NULL
                     ? profile->target->name
                     : "?");
    if (linemap != NULL) {
        TcImplError impl = tc_debug_emit_files(out, linemap);
        if (impl == TC_IMPL_OK) {
            impl = tc_debug_emit_begin(out);
        }
        if (impl != TC_IMPL_OK) {
            emitter.alloc->free(emitter.alloc->ctx, emitter.types);
            emitter.alloc->free(emitter.alloc->ctx, emitter.type_ids);
            if (impl == TC_IMPL_IO) {
                return TC_AARCH64_EMIT_IO;
            }
            return TC_AARCH64_EMIT_INTERNAL;
        }
    }
    tc_source_files_init(&emitter.source_files, emitter.alloc);
    for (u = 0; u < ir->nunits; u++) {
        if (ir->units[u].func_id == TC_UNIT_TOP_LEVEL) {
            saw_top = 1;
        }
        a64_emit_unit(&emitter, &ir->units[u], u);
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
        tc_a64_error(&emitter, "program has no top-level unit");
    }
    if (!emitter.failed) {
        for (u = 0; u < ir->nunits; u++) {
            a64_emit_unit_descriptors(&emitter, &ir->units[u], u);
            if (emitter.failed) {
                break;
            }
        }
    }
    if (!emitter.failed) {
        a64_emit_static_region(&emitter);
    }
    if (!emitter.failed) {
        a64_emit_platform_constants(&emitter);
    }
    if (!emitter.failed) {
        a64_emit_static_shadow(&emitter);
    }
    if (!emitter.failed) {
        a64_emit_source_file_strings(&emitter);
    }
    if (!emitter.failed) {
        tc_a64_write(&emitter,
                     "\n  .section .note.GNU-stack,\"\",%%progbits\n");
    }
    tc_emit_stats_free(&emitter.emit_counter);
    tc_source_files_destroy(&emitter.source_files);
    emitter.alloc->free(emitter.alloc->ctx, emitter.types);
    emitter.alloc->free(emitter.alloc->ctx, emitter.type_ids);
    if (emitter.failed) {
        if (emitter.output_failed || ferror(out)) {
            return TC_AARCH64_EMIT_IO;
        }
        return emitter.oom_failed ? TC_AARCH64_EMIT_OOM
                                  : TC_AARCH64_EMIT_INTERNAL;
    }
    if (ferror(out)) {
        return TC_AARCH64_EMIT_IO;
    }
    if (emitter.emit_counter.code_bytes == UINT64_MAX) {
        return TC_AARCH64_EMIT_INTERNAL;
    }
    if (target_stats != NULL) {
        target_stats->frame_max = emitter.frame_max;
        target_stats->code_bytes = emitter.emit_counter.code_bytes;
    }
    return TC_AARCH64_EMIT_OK;
}
