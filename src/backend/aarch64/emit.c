/* TC 0.0.46 aarch64 emitter support module: emit.c. */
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
/* Diagnostics and output.                                                   */
/* ------------------------------------------------------------------------- */

void tc_a64_write(TcA64Emitter *emitter, const char *format, ...) {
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

void tc_a64_error(TcA64Emitter *emitter, const char *format, ...) {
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

void tc_a64_oom(TcA64Emitter *emitter, const char *format, ...) {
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

void tc_a64_internal_error(TcA64Emitter *emitter, const char *format, ...) {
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

unsigned tc_a64_label(TcA64Emitter *emitter) {
    return emitter->next_label++;
}

/* ------------------------------------------------------------------------- */
/* Types.                                                                    */
/* ------------------------------------------------------------------------- */

unsigned tc_a64_type_width(const TcType *type) {
    TcBeOptFacts facts;
    if (type == NULL) {
        return 0;
    }
    tc_be_opt_facts_scalar(type, 64u, &facts);
    return facts.width * 8u;
}

uint64_t tc_a64_type_size(const TcIR *ir, const TcType *type, int *ok) {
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
        unsigned width = tc_a64_type_width(type);
        if (width == 0) {
            return 0;
        }
        if (ok != NULL) {
            *ok = 1;
        }
        return width / 8u;
    }
}

uint64_t tc_a64_type_mask(const TcType *type) {
    unsigned width = tc_a64_type_width(type);
    if (width == 0) {
        return 0;
    }
    if (width >= 64u) {
        return UINT64_MAX;
    }
    return (UINT64_C(1) << width) - 1u;
}

int tc_a64_type_is_scalar_value(const TcType *type) {
    if (type == NULL) {
        return 0;
    }
    if (type->tag == TC_TY_BOOL || tc_type_is_integer(type)) {
        return 1;
    }
    return type->tag == TC_TY_PTR || type->tag == TC_TY_FNPTR ||
           tc_type_is_float(type);
}

int tc_a64_type_is_float(const TcType *type) {
    return type != NULL && tc_type_is_float(type);
}

const TcStructDef *tc_a64_struct_def(const TcIR *ir, const TcType *type) {
    uint32_t id;
    if (ir == NULL || type == NULL || type->tag != TC_TY_STRUCT) {
        return NULL;
    }
    id = type->struct_.struct_id;
    if (id >= ir->nstructs) {
        return NULL;
    }
    return &ir->structs[id];
}

const TcField *tc_a64_field_at(const TcIR *ir, const TcType *type,
                               uint32_t index) {
    const TcStructDef *def = tc_a64_struct_def(ir, type);
    if (def == NULL || index >= def->nfields) {
        return NULL;
    }
    return &def->fields[index];
}

uint32_t tc_a64_type_id(TcA64Emitter *emitter, const TcType *type) {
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
        size_t capacity = emitter->type_capacity == 0 ? 32u
                                                      : emitter->type_capacity * 2u;
        const TcType **types = (const TcType **)emitter->alloc->realloc(emitter->alloc->ctx,
            emitter->types, capacity * sizeof(*types));
        uint32_t *ids;
        if (types == NULL) {
            tc_a64_oom(emitter, "out of memory while interning types");
            return 0;
        }
        emitter->types = types;
        ids = (uint32_t *)emitter->alloc->realloc(emitter->alloc->ctx,  emitter->type_ids,
                                  capacity * sizeof(*ids));
        if (ids == NULL) {
            tc_a64_oom(emitter, "out of memory while interning types");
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
/* Machine-level helpers.                                                    */
/* ------------------------------------------------------------------------- */

void tc_a64_move_immediate(TcA64Emitter *emitter, unsigned reg, uint64_t value) {
    unsigned shift;
    int first = 1;
    if (value == 0) {
        tc_a64_write(emitter, "  movz x%u, #0\n", reg);
        return;
    }
    for (shift = 0; shift < 64u; shift += 16u) {
        uint64_t chunk = (value >> shift) & UINT64_C(0xffff);
        if (chunk == 0) {
            continue;
        }
        if (first) {
            tc_a64_write(emitter, "  movz x%u, #0x%llx", reg,
                         (unsigned long long)chunk);
            first = 0;
        } else {
            tc_a64_write(emitter, "  movk x%u, #0x%llx", reg,
                         (unsigned long long)chunk);
        }
        if (shift != 0) {
            tc_a64_write(emitter, ", lsl #%u", shift);
        }
        tc_a64_write(emitter, "\n");
    }
}

/* dst = base + value.  Uses x16 as scratch; dst must not be 16. */
void tc_a64_add_constant(TcA64Emitter *emitter, unsigned dst, unsigned base,
                         uint64_t value) {
    if (value == 0) {
        if (base == 31u) {
            tc_a64_write(emitter, "  mov x%u, sp\n", dst);
        } else {
            tc_a64_write(emitter, "  mov x%u, x%u\n", dst, base);
        }
        return;
    }
    if (value <= 4095u) {
        if (base == 31u) {
            tc_a64_write(emitter, "  add x%u, sp, #%llu\n", dst,
                         (unsigned long long)value);
        } else {
            tc_a64_write(emitter, "  add x%u, x%u, #%llu\n", dst, base,
                         (unsigned long long)value);
        }
        return;
    }
    {
        unsigned scratch = dst == 16u ? 13u : 16u;
        tc_a64_move_immediate(emitter, scratch, value);
        if (base == 31u) {
            tc_a64_write(emitter, "  add x%u, sp, x%u\n", dst, scratch);
        } else {
            tc_a64_write(emitter, "  add x%u, x%u, x%u\n", dst, base,
                         scratch);
        }
    }
}

void tc_a64_mask_register(TcA64Emitter *emitter, unsigned reg,
                          const TcType *type) {
    uint64_t mask = tc_a64_type_mask(type);
    if (type == NULL || type->tag == TC_TY_BOOL) {
        tc_a64_write(emitter, "  and x%u, x%u, #1\n", reg, reg);
        return;
    }
    if (mask == UINT64_MAX) {
        return;
    }
    if (mask == UINT64_C(0xff) || mask == UINT64_C(0xffff) ||
        mask == UINT64_C(0xffffffff)) {
        tc_a64_write(emitter, "  and x%u, x%u, #0x%llx\n", reg, reg,
                     (unsigned long long)mask);
        return;
    }
    {
        unsigned scratch = reg == 16u ? 13u : 16u;
        tc_a64_move_immediate(emitter, scratch, mask);
        tc_a64_write(emitter, "  and x%u, x%u, x%u\n", reg, reg, scratch);
    }
}

void tc_a64_sign_extend(TcA64Emitter *emitter, unsigned reg,
                        const TcType *type) {
    if (type == NULL || !tc_type_is_signed_integer(type)) {
        return;
    }
    switch (type->tag) {
    case TC_TY_I8:
        tc_a64_write(emitter, "  sxtb x%u, w%u\n", reg, reg);
        break;
    case TC_TY_I16:
        tc_a64_write(emitter, "  sxth x%u, w%u\n", reg, reg);
        break;
    case TC_TY_I32:
        tc_a64_write(emitter, "  sxtw x%u, w%u\n", reg, reg);
        break;
    default:
        break;
    }
}

void tc_a64_normalize_bool(TcA64Emitter *emitter, unsigned reg) {
    tc_a64_write(emitter, "  cmp w%u, #0\n  cset w%u, ne\n", reg, reg);
}

void tc_a64_load_bits(TcA64Emitter *emitter, unsigned base_reg,
                      uint64_t offset, unsigned bytes, unsigned dst_reg) {
    uint64_t off = offset;
    unsigned base = base_reg;
    if (offset > 4095u) {
        tc_a64_move_immediate(emitter, 17u, offset);
        tc_a64_write(emitter, "  add x17, x%u, x17\n", base_reg);
        base = 17u;
        off = 0;
    }
    switch (bytes) {
    case 1:
        tc_a64_write(emitter, "  ldrb w%u, [x%u, #%llu]\n", dst_reg, base,
                     (unsigned long long)off);
        break;
    case 2:
        tc_a64_write(emitter, "  ldrh w%u, [x%u, #%llu]\n", dst_reg, base,
                     (unsigned long long)off);
        break;
    case 4:
        tc_a64_write(emitter, "  ldr w%u, [x%u, #%llu]\n", dst_reg, base,
                     (unsigned long long)off);
        break;
    case 8:
        tc_a64_write(emitter, "  ldr x%u, [x%u, #%llu]\n", dst_reg, base,
                     (unsigned long long)off);
        break;
    default:
        tc_a64_error(emitter, "unsupported scalar width %u", bytes);
        break;
    }
}

void tc_a64_store_bits(TcA64Emitter *emitter, unsigned base_reg,
                       uint64_t offset, unsigned bytes, unsigned src_reg) {
    uint64_t off = offset;
    unsigned base = base_reg;
    if (offset > 4095u) {
        tc_a64_move_immediate(emitter, 17u, offset);
        tc_a64_write(emitter, "  add x17, x%u, x17\n", base_reg);
        base = 17u;
        off = 0;
    }
    switch (bytes) {
    case 1:
        tc_a64_write(emitter, "  strb w%u, [x%u, #%llu]\n", src_reg, base,
                     (unsigned long long)off);
        break;
    case 2:
        tc_a64_write(emitter, "  strh w%u, [x%u, #%llu]\n", src_reg, base,
                     (unsigned long long)off);
        break;
    case 4:
        tc_a64_write(emitter, "  str w%u, [x%u, #%llu]\n", src_reg, base,
                     (unsigned long long)off);
        break;
    case 8:
        tc_a64_write(emitter, "  str x%u, [x%u, #%llu]\n", src_reg, base,
                     (unsigned long long)off);
        break;
    default:
        tc_a64_error(emitter, "unsupported scalar width %u", bytes);
        break;
    }
}

size_t a64_source_file_index(TcA64Emitter *emitter, const char *file) {
    size_t index = 0u;
    TcSourceFilesStatus status =
        tc_source_files_find_or_add(&emitter->source_files, file, &index);
    if (status == TC_SOURCE_FILES_OOM) {
        tc_a64_oom(emitter, "too many source files to emit trap locations");
    } else if (status != TC_SOURCE_FILES_OK) {
        tc_a64_internal_error(emitter, "invalid source-file table");
    }
    return index;
}

void tc_a64_trap(TcA64Emitter *emitter, const TcSpan *span, TcErrorKind kind) {
    const TcDiagInfo *info = tc_diag_info((TcDiagCode)kind);
    const char *symbol = info != NULL ? info->symbol : "TC_RE_TRAP";
    const char *file = span != NULL && span->file != NULL ? span->file
                                                          : "<source>";
    size_t index = a64_source_file_index(emitter, file);
    if (emitter->failed) {
        return;
    }
    tc_a64_write(emitter, "  /* trap %s */\n", symbol);
    tc_a64_move_immediate(emitter, 0u, (uint64_t)kind);
    tc_a64_move_immediate(emitter, 1u, span != NULL ? span->line : 0u);
    tc_a64_move_immediate(emitter, 2u, span != NULL ? span->column : 0u);
    tc_a64_write(emitter,
                 "  adrp x3, .Lsource_file_%zu\n"
                 "  add x3, x3, :lo12:.Lsource_file_%zu\n"
                 "  bl %s\n"
                 "  brk #0\n",
                 index, index, TC_RT_SYM_TRAP);
}

/* Emit the line, column and file arguments for helper register `first`. */
void tc_a64_span_arguments(TcA64Emitter *emitter, const TcSpan *span,
                           unsigned first_reg) {
    const char *file = span != NULL && span->file != NULL ? span->file
                                                          : "<source>";
    size_t index = a64_source_file_index(emitter, file);
    if (emitter->failed) {
        return;
    }
    tc_a64_move_immediate(emitter, first_reg,
                          span != NULL ? span->line : 0u);
    tc_a64_move_immediate(emitter, first_reg + 1u,
                          span != NULL ? span->column : 0u);
    tc_a64_write(emitter,
                 "  adrp x%u, .Lsource_file_%zu\n"
                 "  add x%u, x%u, :lo12:.Lsource_file_%zu\n",
                 first_reg + 2u, index, first_reg + 2u, first_reg + 2u, index);
}

void tc_a64_emit_call0(TcA64Emitter *emitter, const char *symbol) {
    tc_a64_write(emitter, "  bl %s\n", symbol);
}
