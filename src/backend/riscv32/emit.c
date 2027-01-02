/* TC 0.0.46 riscv32 emitter support module: emit.c. */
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


const char *tc_riscv32_reg_name(unsigned reg) {
    static const char *const names[32] = {
        "zero", "ra", "sp", "gp", "tp", "t0", "t1", "t2",
        "s0",   "s1", "a0", "a1", "a2", "a3", "a4", "a5",
        "a6",   "a7", "s2", "s3", "s4", "s5", "s6", "s7",
        "s8",   "s9", "s10", "s11", "t3", "t4", "t5", "t6"
    };
    return names[reg & 31u];
}

unsigned riscv32_pick_scratch(unsigned a, unsigned b, unsigned c) {
    static const unsigned candidates[6] = {
        TC_RISCV32_TMP0, TC_RISCV32_TMP1, TC_RISCV32_VALUE0,
        TC_RISCV32_VALUE1, TC_RISCV32_VALUE2, TC_RISCV32_VALUE3
    };
    size_t i;
    for (i = 0; i < 6; ++i) {
        if (candidates[i] != a && candidates[i] != b && candidates[i] != c) {
            return candidates[i];
        }
    }
    return TC_RISCV32_TMP0;
}

/* ------------------------------------------------------------------------- */
/* Diagnostics and output.                                                   */
/* ------------------------------------------------------------------------- */

void tc_riscv32_write(TcRiscv32Emitter *emitter, const char *format, ...) {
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

void tc_riscv32_error(TcRiscv32Emitter *emitter, const char *format, ...) {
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

void tc_riscv32_oom(TcRiscv32Emitter *emitter, const char *format, ...) {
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

void tc_riscv32_internal_error(TcRiscv32Emitter *emitter,
                               const char *format, ...) {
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

unsigned tc_riscv32_label(TcRiscv32Emitter *emitter) {
    return emitter->next_label++;
}

/* ------------------------------------------------------------------------- */
/* Types.                                                                    */
/* ------------------------------------------------------------------------- */

unsigned tc_riscv32_type_width(const TcType *type) {
    TcBeOptFacts facts;
    if (type == NULL) {
        return 0;
    }
    tc_be_opt_facts_scalar(type, 32u, &facts);
    return facts.width * 8u;
}

uint64_t tc_riscv32_type_size(const TcIR *ir, const TcType *type, int *ok) {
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
        unsigned width = tc_riscv32_type_width(type);
        if (width == 0) {
            return 0;
        }
        if (ok != NULL) {
            *ok = 1;
        }
        return width / 8u;
    }
}

uint64_t tc_riscv32_type_mask(const TcType *type) {
    unsigned width = tc_riscv32_type_width(type);
    if (width == 0) {
        return 0;
    }
    if (width >= 64u) {
        return UINT64_MAX;
    }
    return (UINT64_C(1) << width) - 1u;
}

int tc_riscv32_type_is_scalar_value(const TcType *type) {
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

const TcStructDef *tc_riscv32_struct_def(const TcIR *ir, const TcType *type) {
    if (ir == NULL || type == NULL || type->tag != TC_TY_STRUCT) {
        return NULL;
    }
    if (type->struct_.struct_id >= ir->nstructs) {
        return NULL;
    }
    return &ir->structs[type->struct_.struct_id];
}

const TcField *tc_riscv32_field_at(const TcIR *ir, const TcType *type,
                                   uint32_t index) {
    const TcStructDef *def = tc_riscv32_struct_def(ir, type);
    if (def == NULL || index >= def->nfields) {
        return NULL;
    }
    return &def->fields[index];
}

uint32_t tc_riscv32_type_id(TcRiscv32Emitter *emitter, const TcType *type) {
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
            tc_riscv32_oom(emitter,
                           "out of memory while interning type ids");
            return 0;
        }
        emitter->types = types;
        ids = (uint32_t *)emitter->alloc->realloc(emitter->alloc->ctx,  emitter->type_ids,
                                  capacity * sizeof(*ids));
        if (ids == NULL) {
            tc_riscv32_oom(emitter,
                           "out of memory while interning type ids");
            return 0;
        }
        emitter->type_ids = ids;
        emitter->type_capacity = capacity;
    }
    emitter->types[emitter->type_count] = type;
    emitter->type_ids[emitter->type_count] =
        (uint32_t)(emitter->type_count + 1u);
    emitter->type_count++;
    return (uint32_t)emitter->type_count;
}

/* ------------------------------------------------------------------------- */
/* Immediates and register helpers.                                          */
/* ------------------------------------------------------------------------- */

void tc_riscv32_move_immediate(TcRiscv32Emitter *emitter, unsigned reg,
                               uint32_t value) {
    const char *name = tc_riscv32_reg_name(reg);
    if (value <= 2047u || value >= UINT32_C(0xfffff800)) {
        int32_t immediate = value <= INT32_MAX
                                ? (int32_t)value
                                : -1 - (int32_t)(UINT32_MAX - value);
        tc_riscv32_write(emitter, "  addi %s, zero, %d\n", name, immediate);
        return;
    }
    {
        uint32_t high = (value + UINT32_C(0x800)) >> 12;
        uint32_t low = value & UINT32_C(0xfff);
        tc_riscv32_write(emitter, "  lui %s, 0x%x\n", name, (unsigned)high);
        if (low != 0u) {
            int32_t signed_low = (int32_t)low;
            if (signed_low >= 2048) {
                signed_low -= 4096;
            }
            tc_riscv32_write(emitter, "  addi %s, %s, %d\n", name, name,
                             signed_low);
        }
    }
}

void tc_riscv32_load_symbol(TcRiscv32Emitter *emitter, unsigned reg,
                            const char *symbol) {
    tc_riscv32_write(emitter, "  lui %s, %%hi(%s)\n", tc_riscv32_reg_name(reg), symbol);
    tc_riscv32_write(emitter, "  addi %s, %s, %%lo(%s)\n", tc_riscv32_reg_name(reg),
                     tc_riscv32_reg_name(reg), symbol);
}

void tc_riscv32_add_constant(TcRiscv32Emitter *emitter, unsigned dst,
                             unsigned base, uint64_t value) {
    uint32_t offset = (uint32_t)value;
    if (offset == 0) {
        if (dst != base) {
            tc_riscv32_write(emitter, "  mv %s, %s\n", tc_riscv32_reg_name(dst),
                             tc_riscv32_reg_name(base));
        }
        return;
    }
    if (offset <= 2047u) {
        tc_riscv32_write(emitter, "  addi %s, %s, %u\n", tc_riscv32_reg_name(dst),
                         tc_riscv32_reg_name(base), (unsigned)offset);
        return;
    }
    {
        unsigned scratch = riscv32_pick_scratch(dst, base, 32u);
        tc_riscv32_move_immediate(emitter, scratch, offset);
        tc_riscv32_write(emitter, "  add %s, %s, %s\n", tc_riscv32_reg_name(dst),
                         tc_riscv32_reg_name(base), tc_riscv32_reg_name(scratch));
    }
}

void tc_riscv32_mask_register(TcRiscv32Emitter *emitter, unsigned reg,
                              const TcType *type) {
    unsigned width = tc_riscv32_type_width(type);
    if (width == 0 || width >= 32u) {
        return;
    }
    if (width == 8u) {
        tc_riscv32_write(emitter, "  andi %s, %s, 255\n", tc_riscv32_reg_name(reg),
                         tc_riscv32_reg_name(reg));
        return;
    }
    {
        unsigned scratch = riscv32_pick_scratch(reg, 32u, 32u);
        tc_riscv32_move_immediate(emitter, scratch,
                                  (uint32_t)tc_riscv32_type_mask(type));
        tc_riscv32_write(emitter, "  and %s, %s, %s\n", tc_riscv32_reg_name(reg),
                         tc_riscv32_reg_name(reg), tc_riscv32_reg_name(scratch));
    }
}

void tc_riscv32_normalize_bool(TcRiscv32Emitter *emitter, unsigned reg) {
    tc_riscv32_write(emitter, "  sltu %s, zero, %s\n", tc_riscv32_reg_name(reg),
                     tc_riscv32_reg_name(reg));
}

void tc_riscv32_sign_extend_narrow(TcRiscv32Emitter *emitter, unsigned reg,
                                   const TcType *type) {
    unsigned width = tc_riscv32_type_width(type);
    if (width == 8u) {
        tc_riscv32_write(emitter, "  slli %s, %s, 24\n", tc_riscv32_reg_name(reg),
                         tc_riscv32_reg_name(reg));
        tc_riscv32_write(emitter, "  srai %s, %s, 24\n", tc_riscv32_reg_name(reg),
                         tc_riscv32_reg_name(reg));
    } else if (width == 16u) {
        tc_riscv32_write(emitter, "  slli %s, %s, 16\n", tc_riscv32_reg_name(reg),
                         tc_riscv32_reg_name(reg));
        tc_riscv32_write(emitter, "  srai %s, %s, 16\n", tc_riscv32_reg_name(reg),
                         tc_riscv32_reg_name(reg));
    }
}

/* ------------------------------------------------------------------------- */
/* Unaligned-safe scalar memory transfer.                                    */
/* ------------------------------------------------------------------------- */

void tc_riscv32_load_bits(TcRiscv32Emitter *emitter, unsigned base_reg,
                          uint64_t offset, unsigned bytes, unsigned dst_reg) {
    unsigned i;
    unsigned scratch;
    if (bytes == 0 || bytes > 4u) {
        tc_riscv32_error(emitter, "internal: load_bits size %u", bytes);
        return;
    }
    if (offset + (uint64_t)bytes - 1u > 2047u) {
        unsigned new_base = riscv32_pick_scratch(base_reg, dst_reg, 32u);
        tc_riscv32_add_constant(emitter, new_base, base_reg, offset);
        base_reg = new_base;
        offset = 0;
    }
    scratch = riscv32_pick_scratch(base_reg, dst_reg, 32u);
    if (dst_reg != base_reg) {
        tc_riscv32_write(emitter, "  lbu %s, %llu(%s)\n",
                         tc_riscv32_reg_name(dst_reg),
                         (unsigned long long)offset,
                         tc_riscv32_reg_name(base_reg));
    } else {
        tc_riscv32_write(emitter, "  lbu %s, %llu(%s)\n",
                         tc_riscv32_reg_name(scratch),
                         (unsigned long long)offset,
                         tc_riscv32_reg_name(base_reg));
        tc_riscv32_write(emitter, "  mv %s, %s\n", tc_riscv32_reg_name(dst_reg),
                         tc_riscv32_reg_name(scratch));
    }
    for (i = 1; i < bytes; i++) {
        tc_riscv32_write(emitter, "  lbu %s, %llu(%s)\n", tc_riscv32_reg_name(scratch),
                         (unsigned long long)(offset + (uint64_t)i),
                         tc_riscv32_reg_name(base_reg));
        tc_riscv32_write(emitter, "  slli %s, %s, %u\n",
                         tc_riscv32_reg_name(scratch), tc_riscv32_reg_name(scratch), 8u * i);
        tc_riscv32_write(emitter, "  or %s, %s, %s\n", tc_riscv32_reg_name(dst_reg),
                         tc_riscv32_reg_name(dst_reg), tc_riscv32_reg_name(scratch));
    }
}

void tc_riscv32_store_bits(TcRiscv32Emitter *emitter, unsigned base_reg,
                           uint64_t offset, unsigned bytes, unsigned src_reg) {
    unsigned i;
    unsigned scratch;
    if (bytes == 0 || bytes > 4u) {
        tc_riscv32_error(emitter, "internal: store_bits size %u", bytes);
        return;
    }
    if (offset + (uint64_t)bytes - 1u > 2047u) {
        unsigned new_base = riscv32_pick_scratch(base_reg, src_reg, 32u);
        tc_riscv32_add_constant(emitter, new_base, base_reg, offset);
        base_reg = new_base;
        offset = 0;
    }
    scratch = riscv32_pick_scratch(base_reg, src_reg, 32u);
    tc_riscv32_write(emitter, "  mv %s, %s\n", tc_riscv32_reg_name(scratch),
                     tc_riscv32_reg_name(src_reg));
    for (i = 0; i < bytes; i++) {
        tc_riscv32_write(emitter, "  sb %s, %llu(%s)\n", tc_riscv32_reg_name(scratch),
                         (unsigned long long)(offset + (uint64_t)i),
                         tc_riscv32_reg_name(base_reg));
        if (i + 1u < bytes) {
            tc_riscv32_write(emitter, "  srli %s, %s, 8\n",
                             tc_riscv32_reg_name(scratch), tc_riscv32_reg_name(scratch));
        }
    }
}

void tc_riscv32_load_bytes_from_address(TcRiscv32Emitter *emitter,
                                        unsigned address_reg, unsigned bytes,
                                        unsigned dst_reg, unsigned scratch_reg) {
    unsigned i;
    if (bytes == 0u || bytes > 4u || address_reg == dst_reg ||
        address_reg == scratch_reg || dst_reg == scratch_reg) {
        tc_riscv32_error(emitter, "invalid byte-load register set");
        return;
    }
    tc_riscv32_write(emitter, "  lbu %s, 0(%s)\n",
                     tc_riscv32_reg_name(dst_reg),
                     tc_riscv32_reg_name(address_reg));
    for (i = 1u; i < bytes; i++) {
        tc_riscv32_write(emitter, "  lbu %s, %u(%s)\n",
                         tc_riscv32_reg_name(scratch_reg), i,
                         tc_riscv32_reg_name(address_reg));
        tc_riscv32_write(emitter, "  slli %s, %s, %u\n",
                         tc_riscv32_reg_name(scratch_reg),
                         tc_riscv32_reg_name(scratch_reg), 8u * i);
        tc_riscv32_write(emitter, "  or %s, %s, %s\n",
                         tc_riscv32_reg_name(dst_reg),
                         tc_riscv32_reg_name(dst_reg),
                         tc_riscv32_reg_name(scratch_reg));
    }
}

void tc_riscv32_store_bytes_to_address(TcRiscv32Emitter *emitter,
                                       unsigned address_reg, unsigned bytes,
                                       unsigned src_reg, unsigned scratch_reg) {
    unsigned i;
    if (bytes == 0u || bytes > 4u || address_reg == src_reg ||
        address_reg == scratch_reg || src_reg == scratch_reg) {
        tc_riscv32_error(emitter, "invalid byte-store register set");
        return;
    }
    tc_riscv32_write(emitter, "  mv %s, %s\n",
                     tc_riscv32_reg_name(scratch_reg),
                     tc_riscv32_reg_name(src_reg));
    for (i = 0u; i < bytes; i++) {
        tc_riscv32_write(emitter, "  sb %s, %u(%s)\n",
                         tc_riscv32_reg_name(scratch_reg), i,
                         tc_riscv32_reg_name(address_reg));
        if (i + 1u < bytes) {
            tc_riscv32_write(emitter, "  srli %s, %s, 8\n",
                             tc_riscv32_reg_name(scratch_reg),
                             tc_riscv32_reg_name(scratch_reg));
        }
    }
}

void tc_riscv32_load_bits_native(TcRiscv32Emitter *emitter, unsigned base_reg,
                                uint64_t offset, unsigned bytes,
                                unsigned dst_reg) {
    const char *instruction;
    if (bytes != 1u && bytes != 2u && bytes != 4u) {
        tc_riscv32_error(emitter, "internal: native load size %u", bytes);
        return;
    }
    if (offset > 2047u) {
        unsigned new_base = riscv32_pick_scratch(base_reg, dst_reg, 32u);
        tc_riscv32_add_constant(emitter, new_base, base_reg, offset);
        base_reg = new_base;
        offset = 0;
    }
    instruction = bytes == 1u ? "lbu" : bytes == 2u ? "lhu" : "lw";
    tc_riscv32_write(emitter, "  %s %s, %llu(%s)\n", instruction,
                     tc_riscv32_reg_name(dst_reg),
                     (unsigned long long)offset,
                     tc_riscv32_reg_name(base_reg));
}

void tc_riscv32_store_bits_native(TcRiscv32Emitter *emitter, unsigned base_reg,
                                 uint64_t offset, unsigned bytes,
                                 unsigned src_reg) {
    const char *instruction;
    if (bytes != 1u && bytes != 2u && bytes != 4u) {
        tc_riscv32_error(emitter, "internal: native store size %u", bytes);
        return;
    }
    if (offset > 2047u) {
        unsigned new_base = riscv32_pick_scratch(base_reg, src_reg, 32u);
        tc_riscv32_add_constant(emitter, new_base, base_reg, offset);
        base_reg = new_base;
        offset = 0;
    }
    instruction = bytes == 1u ? "sb" : bytes == 2u ? "sh" : "sw";
    tc_riscv32_write(emitter, "  %s %s, %llu(%s)\n", instruction,
                     tc_riscv32_reg_name(src_reg),
                     (unsigned long long)offset,
                     tc_riscv32_reg_name(base_reg));
}

/* ------------------------------------------------------------------------- */
/* Trap sites.                                                               */
/* ------------------------------------------------------------------------- */

size_t riscv32_source_file_index(TcRiscv32Emitter *emitter, const char *file) {
    size_t index = 0u;
    TcSourceFilesStatus status =
        tc_source_files_find_or_add(&emitter->source_files, file, &index);
    if (status == TC_SOURCE_FILES_OOM) {
        tc_riscv32_oom(emitter, "too many source files to emit trap locations");
    } else if (status != TC_SOURCE_FILES_OK) {
        tc_riscv32_internal_error(emitter, "invalid source-file table");
    }
    return index;
}

void tc_riscv32_trap(TcRiscv32Emitter *emitter, const TcSpan *span,
                     TcErrorKind kind) {
    const char *file =
        span != NULL && span->file != NULL ? span->file : "<source>";
    size_t index = riscv32_source_file_index(emitter, file);
    if (emitter->failed) {
        return;
    }
    tc_riscv32_move_immediate(emitter, 10u, (uint32_t)kind);
    tc_riscv32_move_immediate(emitter, 11u, span != NULL ? span->line : 0u);
    tc_riscv32_move_immediate(emitter, 12u, span != NULL ? span->column : 0u);
    {
        char label[64];
        snprintf(label, sizeof(label), ".Lsource_file_%zu", index);
        tc_riscv32_load_symbol(emitter, 13u, label);
    }
    tc_riscv32_write(emitter, "  call %s\n  ebreak\n", TC_RT_SYM_TRAP);
}

/* ------------------------------------------------------------------------- */
/* Slots, operands and memory transfers.                                     */
