/* TC 0.0.46 arm32 emitter support module: emit.c. */
#include "backend/arm32/emit_internal.h"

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
/* Diagnostics and output.                                                   */
/* ------------------------------------------------------------------------- */

void tc_arm32_write(TcArm32Emitter *emitter, const char *format, ...) {
    va_list ap;
    if (emitter == NULL || emitter->failed) {
        return;
    }
    va_start(ap, format);
    {
        int result = tc_emit_stats_write(emitter->out, format, ap,
                                         &emitter->emit_counter);
        if (result != 0) {
            emitter->failed = 1;
            if (result == -1) {
                emitter->output_failed = 1;
            } else if (result == -2) {
                emitter->oom_failed = 1;
            } else {
                emitter->internal_error = 1;
            }
        }
    }
    va_end(ap);
}

void tc_arm32_error(TcArm32Emitter *emitter, const char *format, ...) {
    va_list ap;
    if (emitter == NULL || emitter->failed) {
        return;
    }
    emitter->failed = 1;
    if (emitter->error_message != NULL && emitter->error_capacity != 0) {
        va_start(ap, format);
        vsnprintf(emitter->error_message, emitter->error_capacity, format, ap);
        va_end(ap);
    }
}

void tc_arm32_oom(TcArm32Emitter *emitter, const char *format, ...) {
    va_list ap;
    if (emitter == NULL || emitter->failed) {
        return;
    }
    emitter->failed = 1;
    emitter->oom_failed = 1;
    if (emitter->error_message != NULL && emitter->error_capacity != 0) {
        va_start(ap, format);
        vsnprintf(emitter->error_message, emitter->error_capacity, format, ap);
        va_end(ap);
    }
}

void tc_arm32_internal_error(TcArm32Emitter *emitter, const char *format,
                             ...) {
    va_list ap;
    if (emitter == NULL || emitter->failed) {
        return;
    }
    emitter->failed = 1;
    emitter->internal_error = 1;
    if (emitter->error_message != NULL && emitter->error_capacity != 0) {
        va_start(ap, format);
        vsnprintf(emitter->error_message, emitter->error_capacity, format, ap);
        va_end(ap);
    }
}

unsigned tc_arm32_label(TcArm32Emitter *emitter) {
    return emitter->next_label++;
}

/* ------------------------------------------------------------------------- */
/* Types.                                                                    */
/* ------------------------------------------------------------------------- */

unsigned tc_arm32_type_width(const TcType *type) {
    TcBeOptFacts facts;
    if (type == NULL) {
        return 0;
    }
    tc_be_opt_facts_scalar(type, 32u, &facts);
    return facts.width * 8u;
}

uint64_t tc_arm32_type_size(const TcIR *ir, const TcType *type, int *ok) {
    if (ok != NULL) {
        *ok = 0;
    }
    if (type == NULL) {
        return 0;
    }
    if (type->tag == TC_TY_STRUCT) {
        uint32_t id = type->struct_.struct_id;
        if (ir == NULL || id >= ir->nstructs) {
            return 0;
        }
        if (ok != NULL) {
            *ok = 1;
        }
        return ir->structs[id].size;
    }
    {
        unsigned width = tc_arm32_type_width(type);
        if (width == 0) {
            return 0;
        }
        if (ok != NULL) {
            *ok = 1;
        }
        return width / 8u;
    }
}

uint64_t tc_arm32_type_mask(const TcType *type) {
    unsigned width = tc_arm32_type_width(type);
    if (width == 0) {
        return 0;
    }
    if (width >= 64u) {
        return UINT64_MAX;
    }
    return (UINT64_C(1) << width) - 1u;
}

int tc_arm32_type_is_scalar_value(const TcType *type) {
    if (type == NULL) {
        return 0;
    }
    switch (type->tag) {
    case TC_TY_I8:
    case TC_TY_I16:
    case TC_TY_I32:
    case TC_TY_I64:
    case TC_TY_U8:
    case TC_TY_U16:
    case TC_TY_U32:
    case TC_TY_U64:
    case TC_TY_ISIZE:
    case TC_TY_USIZE:
    case TC_TY_F32:
    case TC_TY_F64:
    case TC_TY_BOOL:
    case TC_TY_PTR:
    case TC_TY_FNPTR:
        return 1;
    default:
        return 0;
    }
}

const TcStructDef *tc_arm32_struct_def(const TcIR *ir, const TcType *type) {
    if (ir == NULL || type == NULL || type->tag != TC_TY_STRUCT) {
        return NULL;
    }
    if (type->struct_.struct_id >= ir->nstructs) {
        return NULL;
    }
    return &ir->structs[type->struct_.struct_id];
}

const TcField *tc_arm32_field_at(const TcIR *ir, const TcType *type,
                                 uint32_t index) {
    const TcStructDef *def = tc_arm32_struct_def(ir, type);
    if (def == NULL || index >= def->nfields) {
        return NULL;
    }
    return &def->fields[index];
}

uint32_t tc_arm32_type_id(TcArm32Emitter *emitter, const TcType *type) {
    size_t i;
    if (type == NULL) {
        return 0;
    }
    for (i = 0; i < emitter->type_count; i++) {
        if (emitter->types[i] == type) {
            return emitter->type_ids[i];
        }
    }
    if (emitter->type_count == emitter->type_capacity) {
        size_t capacity = emitter->type_capacity == 0
                              ? 64u
                              : emitter->type_capacity * 2u;
        const TcType **types = (const TcType **)emitter->alloc->realloc(emitter->alloc->ctx,
            emitter->types, capacity * sizeof(*types));
        uint32_t *ids;
        if (types == NULL) {
            tc_arm32_oom(emitter, "out of memory while interning type ids");
            return 0;
        }
        emitter->types = types;
        ids = (uint32_t *)emitter->alloc->realloc(emitter->alloc->ctx,  emitter->type_ids,
                                  capacity * sizeof(*ids));
        if (ids == NULL) {
            tc_arm32_oom(emitter, "out of memory while interning type ids");
            return 0;
        }
        emitter->type_ids = ids;
        emitter->type_capacity = capacity;
    }
    emitter->types[emitter->type_count] = type;
    emitter->type_ids[emitter->type_count] = (uint32_t)(emitter->type_count + 1u);
    emitter->type_count++;
    return (uint32_t)emitter->type_count;
}

/* ------------------------------------------------------------------------- */
/* Immediates and register helpers.                                          */
/* ------------------------------------------------------------------------- */

void tc_arm32_move_immediate(TcArm32Emitter *emitter, unsigned reg,
                             uint32_t value) {
    if (value <= 0xffffu) {
        tc_arm32_write(emitter, "  movw r%u, #%u\n", reg, (unsigned)value);
        return;
    }
    tc_arm32_write(emitter, "  movw r%u, #%u\n", reg,
                   (unsigned)(value & 0xffffu));
    tc_arm32_write(emitter, "  movt r%u, #%u\n", reg,
                   (unsigned)(value >> 16));
}

void tc_arm32_load_symbol(TcArm32Emitter *emitter, unsigned reg,
                          const char *symbol) {
    tc_arm32_write(emitter, "  movw r%u, #:lower16:%s\n", reg, symbol);
    tc_arm32_write(emitter, "  movt r%u, #:upper16:%s\n", reg, symbol);
}

void tc_arm32_add_constant(TcArm32Emitter *emitter, unsigned dst,
                           unsigned base, uint64_t value) {
    if (value == 0) {
        if (dst != base) {
            tc_arm32_write(emitter, "  mov r%u, r%u\n", dst, base);
        }
        return;
    }
    if (value <= 4095u && base != 13u) {
        tc_arm32_write(emitter, "  addw r%u, r%u, #%llu\n", dst, base,
                       (unsigned long long)value);
        return;
    }
    {
        unsigned scratch = (dst != TC_ARM32_TMP0 && base != TC_ARM32_TMP0)
                               ? TC_ARM32_TMP0
                               : ((dst != TC_ARM32_TMP1 &&
                                   base != TC_ARM32_TMP1)
                                      ? TC_ARM32_TMP1
                                      : TC_ARM32_VALUE0);
        if (base == 13u) {
            tc_arm32_write(emitter, "  mov r%u, sp\n", dst);
            tc_arm32_move_immediate(emitter, scratch, (uint32_t)value);
            tc_arm32_write(emitter, "  add r%u, r%u, r%u\n", dst, dst,
                           scratch);
            return;
        }
        tc_arm32_move_immediate(emitter, scratch, (uint32_t)value);
        tc_arm32_write(emitter, "  add r%u, r%u, r%u\n", dst, base, scratch);
    }
}

void tc_arm32_mask_register(TcArm32Emitter *emitter, unsigned reg,
                            const TcType *type) {
    unsigned width = tc_arm32_type_width(type);
    if (width == 0 || width >= 32u) {
        return;
    }
    {
        unsigned scratch = reg == TC_ARM32_TMP0 ? TC_ARM32_TMP1
                                                : TC_ARM32_TMP0;
        if (width == 8u) {
            tc_arm32_write(emitter, "  and r%u, r%u, #255\n", reg, reg);
            return;
        }
        tc_arm32_move_immediate(emitter, scratch,
                                (uint32_t)tc_arm32_type_mask(type));
        tc_arm32_write(emitter, "  and r%u, r%u, r%u\n", reg, reg, scratch);
    }
}

void tc_arm32_normalize_bool(TcArm32Emitter *emitter, unsigned reg) {
    unsigned id = tc_arm32_label(emitter);
    tc_arm32_write(emitter,
                   "  cmp r%u, #0\n"
                   "  beq .Lbool_zero_%u\n"
                   "  movs r%u, #1\n"
                   ".Lbool_zero_%u:\n",
                   reg, id, reg, id);
}

/* ------------------------------------------------------------------------- */
/* Unaligned-safe scalar memory transfer.                                    */
/* ------------------------------------------------------------------------- */

void tc_arm32_load_bits(TcArm32Emitter *emitter, unsigned base_reg,
                        uint64_t offset, unsigned bytes, unsigned dst_reg) {
    unsigned i;
    unsigned scratch;
    if (bytes == 0 || bytes > 4u) {
        tc_arm32_error(emitter, "internal: load_bits size %u", bytes);
        return;
    }
    if (offset > 4095u) {
        unsigned new_base = (base_reg != TC_ARM32_TMP0 &&
                             dst_reg != TC_ARM32_TMP0)
                                ? TC_ARM32_TMP0
                                : TC_ARM32_TMP1;
        if (new_base == dst_reg) {
            new_base = TC_ARM32_VALUE0;
        }
        tc_arm32_add_constant(emitter, new_base, base_reg, offset);
        base_reg = new_base;
        offset = 0;
    }
    if (bytes == 4u) {
        tc_arm32_write(emitter, "  ldr r%u, [r%u, #%llu]\n", dst_reg,
                       base_reg, (unsigned long long)offset);
        return;
    }
    if (bytes == 2u) {
        tc_arm32_write(emitter, "  ldrh r%u, [r%u, #%llu]\n", dst_reg,
                       base_reg, (unsigned long long)offset);
        return;
    }
    if (bytes == 1u) {
        tc_arm32_write(emitter, "  ldrb r%u, [r%u, #%llu]\n", dst_reg,
                       base_reg, (unsigned long long)offset);
        return;
    }
    scratch = TC_ARM32_TMP0;
    if (scratch == base_reg || scratch == dst_reg) {
        scratch = TC_ARM32_TMP1;
    }
    if (scratch == base_reg || scratch == dst_reg) {
        scratch = TC_ARM32_VALUE0;
    }
    tc_arm32_write(emitter, "  movs r%u, #0\n", dst_reg);
    for (i = 0; i < bytes; i++) {
        tc_arm32_write(emitter,
                       "  ldrb r%u, [r%u, #%llu]\n",
                       scratch, base_reg,
                       (unsigned long long)(offset + (uint64_t)i));
        if (i == 0) {
            tc_arm32_write(emitter, "  mov r%u, r%u\n", dst_reg, scratch);
        } else {
            tc_arm32_write(emitter, "  orr r%u, r%u, r%u, lsl #%u\n",
                           dst_reg, dst_reg, scratch, 8u * i);
        }
    }
}

void tc_arm32_store_bits(TcArm32Emitter *emitter, unsigned base_reg,
                         uint64_t offset, unsigned bytes, unsigned src_reg) {
    unsigned i;
    unsigned scratch;
    if (bytes == 0 || bytes > 4u) {
        tc_arm32_error(emitter, "internal: store_bits size %u", bytes);
        return;
    }
    if (offset > 4095u) {
        unsigned new_base = (base_reg != TC_ARM32_TMP0 &&
                             src_reg != TC_ARM32_TMP0)
                                ? TC_ARM32_TMP0
                                : TC_ARM32_TMP1;
        if (new_base == src_reg) {
            new_base = TC_ARM32_VALUE0;
        }
        tc_arm32_add_constant(emitter, new_base, base_reg, offset);
        base_reg = new_base;
        offset = 0;
    }
    scratch = TC_ARM32_TMP0;
    if (scratch == base_reg || scratch == src_reg) {
        scratch = TC_ARM32_TMP1;
    }
    if (scratch == base_reg || scratch == src_reg) {
        scratch = TC_ARM32_VALUE0;
    }
    if (bytes == 2u) {
        tc_arm32_write(emitter, "  strh r%u, [r%u, #%llu]\n", src_reg,
                       base_reg, (unsigned long long)offset);
        return;
    }
    if (bytes == 1u) {
        tc_arm32_write(emitter, "  strb r%u, [r%u, #%llu]\n", src_reg,
                       base_reg, (unsigned long long)offset);
        return;
    }
    if (bytes == 3u) {
        tc_arm32_write(emitter, "  mov r%u, r%u\n", scratch, src_reg);
        for (i = 0; i < bytes; i++) {
            tc_arm32_write(emitter, "  strb r%u, [r%u, #%llu]\n", scratch,
                           base_reg,
                           (unsigned long long)(offset + (uint64_t)i));
            if (i + 1u < bytes) {
                tc_arm32_write(emitter, "  lsr r%u, r%u, #8\n", scratch,
                               scratch);
            }
        }
        return;
    }
    tc_arm32_write(emitter, "  str r%u, [r%u, #%llu]\n", src_reg, base_reg,
                   (unsigned long long)offset);
}

/* ------------------------------------------------------------------------- */
/* Trap sites.                                                               */
/* ------------------------------------------------------------------------- */

size_t arm32_source_file_index(TcArm32Emitter *emitter, const char *file) {
    size_t index = 0u;
    TcSourceFilesStatus status =
        tc_source_files_find_or_add(&emitter->source_files, file, &index);
    if (status == TC_SOURCE_FILES_OOM) {
        tc_arm32_oom(emitter, "too many source files to emit trap locations");
    } else if (status != TC_SOURCE_FILES_OK) {
        tc_arm32_internal_error(emitter, "invalid source-file table");
    }
    return index;
}

void tc_arm32_trap(TcArm32Emitter *emitter, const TcSpan *span,
                   TcErrorKind kind) {
    const char *file =
        span != NULL && span->file != NULL ? span->file : "<source>";
    size_t index = arm32_source_file_index(emitter, file);
    if (emitter->failed) {
        return;
    }
    tc_arm32_move_immediate(emitter, 0u, (uint32_t)kind);
    tc_arm32_move_immediate(emitter, 1u, span != NULL ? span->line : 0u);
    tc_arm32_move_immediate(emitter, 2u, span != NULL ? span->column : 0u);
    {
        char label[64];
        snprintf(label, sizeof(label), ".Lsource_file_%zu", index);
        tc_arm32_load_symbol(emitter, 3u, label);
    }
    tc_arm32_write(emitter, "  bl %s\n  udf #0\n", TC_RT_SYM_TRAP);
}
