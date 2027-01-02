/* TC 0.0.46 riscv32 emitter support module: emit_slots.c. */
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

int tc_riscv32_slot_is_object(const TcRiscv32Slot *slot) {
    return slot->kind == TC_RISCV32_SLOT_FRAME ||
           slot->kind == TC_RISCV32_SLOT_STATIC;
}

void tc_riscv32_slot_address(TcRiscv32Emitter *emitter, uint32_t vreg,
                             unsigned dst_reg) {
    const TcRiscv32Slot *slot;
    if (vreg >= emitter->slot_count) {
        tc_riscv32_error(emitter, "invalid vreg %u", (unsigned)vreg);
        return;
    }
    slot = &emitter->slots[vreg];
    if (slot->kind == TC_RISCV32_SLOT_STATIC) {
        tc_riscv32_add_constant(emitter, dst_reg, TC_RISCV32_STATIC,
                                slot->offset);
    } else {
        tc_riscv32_add_constant(emitter, dst_reg, TC_RISCV32_LOCALS,
                                slot->offset);
    }
}

const TcType *tc_riscv32_operand_type(const TcUnit *unit,
                                      const TcOperand *operand) {
    if (operand == NULL) {
        return NULL;
    }
    if (operand->kind == TC_OP_VREG) {
        if (unit == NULL || operand->vreg >= unit->nvregs) {
            return NULL;
        }
        return unit->vreg_types[operand->vreg];
    }
    if (operand->kind == TC_OP_CONST) {
        return operand->konst.type;
    }
    return NULL;
}

const TcType *riscv32_field_operand_type(TcRiscv32Emitter *emitter,
                                        const TcOperand *operand) {
    const TcType *base;
    size_t i;
    if (operand->kind != TC_OP_FIELD) {
        return NULL;
    }
    if (operand->field.base >= emitter->unit->nvregs) {
        return NULL;
    }
    base = emitter->unit->vreg_types[operand->field.base];
    for (i = 0; i < operand->field.nfields; i++) {
        const TcField *field = tc_riscv32_field_at(emitter->ir, base,
                                                   operand->field.fields[i]);
        if (field == NULL) {
            return NULL;
        }
        base = field->type;
    }
    return base;
}

const TcType *tc_riscv32_value_type(TcRiscv32Emitter *emitter,
                                    const TcOperand *operand) {
    if (operand->kind == TC_OP_FIELD) {
        return riscv32_field_operand_type(emitter, operand);
    }
    return tc_riscv32_operand_type(emitter->unit, operand);
}

void tc_riscv32_operand_address(TcRiscv32Emitter *emitter,
                                const TcOperand *operand, unsigned dst_reg) {
    if (operand->kind == TC_OP_VREG) {
        tc_riscv32_slot_address(emitter, operand->vreg, dst_reg);
        return;
    }
    if (operand->kind == TC_OP_FIELD) {
        const TcType *base;
        size_t i;
        uint64_t offset = 0;
        if (operand->field.base >= emitter->slot_count) {
            tc_riscv32_error(emitter, "invalid field base vreg");
            return;
        }
        offset = emitter->slots[operand->field.base].offset;
        base = emitter->unit->vreg_types[operand->field.base];
        for (i = 0; i < operand->field.nfields; i++) {
            const TcField *field = tc_riscv32_field_at(
                emitter->ir, base, operand->field.fields[i]);
            if (field == NULL) {
                tc_riscv32_error(emitter, "invalid field path");
                return;
            }
            offset += field->offset;
            base = field->type;
        }
        tc_riscv32_add_constant(
            emitter, dst_reg,
            emitter->slots[operand->field.base].kind == TC_RISCV32_SLOT_STATIC
                ? TC_RISCV32_STATIC : TC_RISCV32_LOCALS,
            offset);
        return;
    }
    if (operand->kind == TC_OP_CONST) {
        const TcType *type = operand->konst.type;
        unsigned width = tc_riscv32_type_width(type);
        unsigned scratch = riscv32_pick_scratch(dst_reg, 32u, 32u);
        tc_riscv32_add_constant(emitter, dst_reg, TC_RISCV32_LOCALS,
                                emitter->scratch_offset);
        tc_riscv32_move_immediate(emitter, scratch,
                                  (uint32_t)operand->konst.bits);
        tc_riscv32_store_bits(emitter, dst_reg, 0, 4u, scratch);
        if (width > 32u) {
            tc_riscv32_move_immediate(
                emitter, scratch, (uint32_t)(operand->konst.bits >> 32));
            tc_riscv32_store_bits(emitter, dst_reg, 4, 4u, scratch);
        }
        return;
    }
    tc_riscv32_error(emitter, "operand kind %d has no address",
                     (int)operand->kind);
}

void tc_riscv32_operand_location(TcRiscv32Emitter *emitter,
                                 const TcOperand *operand,
                                 unsigned *base_reg, uint64_t *offset) {
    const TcRiscv32Slot *slot;
    const TcType *base;
    size_t i;
    *offset = 0;
    if (operand->kind == TC_OP_VREG) {
        if (operand->vreg >= emitter->slot_count) {
            tc_riscv32_error(emitter, "invalid vreg %u", (unsigned)operand->vreg);
            *base_reg = TC_RISCV32_LOCALS;
            return;
        }
        slot = &emitter->slots[operand->vreg];
        *base_reg = slot->kind == TC_RISCV32_SLOT_STATIC
                        ? TC_RISCV32_STATIC : TC_RISCV32_LOCALS;
        *offset = slot->offset;
        return;
    }
    if (operand->kind == TC_OP_FIELD) {
        if (operand->field.base >= emitter->slot_count) {
            tc_riscv32_error(emitter, "invalid field base vreg");
            *base_reg = TC_RISCV32_LOCALS;
            return;
        }
        slot = &emitter->slots[operand->field.base];
        *base_reg = slot->kind == TC_RISCV32_SLOT_STATIC
                        ? TC_RISCV32_STATIC : TC_RISCV32_LOCALS;
        *offset = slot->offset;
        base = emitter->unit->vreg_types[operand->field.base];
        for (i = 0; i < operand->field.nfields; i++) {
            const TcField *field = tc_riscv32_field_at(
                emitter->ir, base, operand->field.fields[i]);
            if (field == NULL) {
                tc_riscv32_error(emitter, "invalid field path");
                return;
            }
            *offset += field->offset;
            base = field->type;
        }
        return;
    }
    tc_riscv32_error(emitter, "operand has no memory location");
    *base_reg = TC_RISCV32_LOCALS;
}

void tc_riscv32_load_operand32(TcRiscv32Emitter *emitter,
                               const TcOperand *operand, unsigned dst_reg) {
    if (operand->kind == TC_OP_CONST) {
        tc_riscv32_move_immediate(emitter, dst_reg,
                                  (uint32_t)operand->konst.bits);
        return;
    }
    {
        unsigned width = tc_riscv32_type_width(
            tc_riscv32_value_type(emitter, operand));
        unsigned bytes = width == 0 ? 4u : (width >= 32u ? 4u : width / 8u);
        unsigned base_reg;
        uint64_t offset;
        tc_riscv32_operand_location(emitter, operand, &base_reg, &offset);
        if (offset % bytes == 0) {
            tc_riscv32_load_bits_native(emitter, base_reg, offset, bytes,
                                        dst_reg);
        } else {
            tc_riscv32_load_bits(emitter, base_reg, offset, bytes, dst_reg);
        }
    }
}

void riscv32_load_operand_high32(TcRiscv32Emitter *emitter,
                                        const TcOperand *operand,
                                        unsigned dst_reg) {
    const TcType *type = tc_riscv32_value_type(emitter, operand);
    if (operand->kind == TC_OP_CONST) {
        tc_riscv32_move_immediate(emitter, dst_reg,
                                  (uint32_t)(operand->konst.bits >> 32));
        return;
    }
    if (type != NULL && tc_riscv32_type_width(type) <= 32u) {
        tc_riscv32_move_immediate(emitter, dst_reg, 0u);
        return;
    }
    {
        unsigned base_reg;
        uint64_t offset;
        tc_riscv32_operand_location(emitter, operand, &base_reg, &offset);
        offset += 4u;
        if (offset % 4u == 0) {
            tc_riscv32_load_bits_native(emitter, base_reg, offset, 4u, dst_reg);
        } else {
            tc_riscv32_load_bits(emitter, base_reg, offset, 4u, dst_reg);
        }
    }
}

void tc_riscv32_load_operand64(TcRiscv32Emitter *emitter,
                               const TcOperand *operand, unsigned dst_lo,
                               unsigned dst_hi) {
    const TcType *type = tc_riscv32_value_type(emitter, operand);
    unsigned width = tc_riscv32_type_width(type);
    if (operand->kind == TC_OP_CONST) {
        uint64_t bits = operand->konst.bits;
        tc_riscv32_move_immediate(emitter, dst_lo, (uint32_t)bits);
        if (width > 32u) {
            tc_riscv32_move_immediate(emitter, dst_hi,
                                      (uint32_t)(bits >> 32));
        } else {
            tc_riscv32_write(emitter, "  li %s, 0\n", tc_riscv32_reg_name(dst_hi));
        }
        return;
    }
    {
        unsigned base_reg;
        uint64_t offset;
        tc_riscv32_operand_location(emitter, operand, &base_reg, &offset);
        if (width > 32u) {
            if (offset % 4u == 0) {
                tc_riscv32_load_bits_native(emitter, base_reg, offset, 4u,
                                            dst_lo);
                tc_riscv32_load_bits_native(emitter, base_reg, offset + 4u, 4u,
                                            dst_hi);
            } else {
                tc_riscv32_load_bits(emitter, base_reg, offset, 4u, dst_lo);
                tc_riscv32_load_bits(emitter, base_reg, offset + 4u, 4u, dst_hi);
            }
        } else {
            unsigned bytes = width == 0 ? 4u : width / 8u;
            if (offset % bytes == 0) {
                tc_riscv32_load_bits_native(emitter, base_reg, offset, bytes,
                                            dst_lo);
            } else {
                tc_riscv32_load_bits(emitter, base_reg, offset, bytes, dst_lo);
            }
            tc_riscv32_write(emitter, "  li %s, 0\n", tc_riscv32_reg_name(dst_hi));
        }
    }
}

int riscv32_operand_is_tracked_object(TcRiscv32Emitter *emitter,
                                     const TcOperand *operand) {
    if (operand->kind == TC_OP_FIELD) {
        if (operand->field.base >= emitter->slot_count) {
            return 0;
        }
        return tc_riscv32_slot_is_object(
            &emitter->slots[operand->field.base]);
    }
    if (operand->kind == TC_OP_VREG) {
        if (operand->vreg >= emitter->slot_count) {
            return 0;
        }
        return tc_riscv32_slot_is_object(&emitter->slots[operand->vreg]);
    }
    return 0;
}

void riscv32_store_at_operand(TcRiscv32Emitter *emitter,
                             const TcOperand *operand, unsigned src_lo,
                             unsigned src_hi) {
    const TcType *type = tc_riscv32_value_type(emitter, operand);
    unsigned width = tc_riscv32_type_width(type);
    unsigned bytes;
    unsigned base_reg;
    uint64_t offset;
    tc_riscv32_operand_location(emitter, operand, &base_reg, &offset);
    if (width > 32u) {
        if (offset % 4u == 0) {
            tc_riscv32_store_bits_native(emitter, base_reg, offset, 4u,
                                         src_lo);
            tc_riscv32_store_bits_native(emitter, base_reg, offset + 4u, 4u,
                                         src_hi);
        } else {
            tc_riscv32_store_bits(emitter, base_reg, offset, 4u, src_lo);
            tc_riscv32_store_bits(emitter, base_reg, offset + 4u, 4u, src_hi);
        }
        bytes = 8u;
    } else {
        bytes = width == 0 ? 4u : width / 8u;
        if (offset % bytes == 0) {
            tc_riscv32_store_bits_native(emitter, base_reg, offset, bytes,
                                         src_lo);
        } else {
            tc_riscv32_store_bits(emitter, base_reg, offset, bytes, src_lo);
        }
    }
    if (emitter->profile->checked_build &&
        riscv32_operand_is_tracked_object(emitter, operand)) {
        tc_riscv32_operand_address(emitter, operand, TC_RISCV32_TMP0);
        tc_riscv32_define_range(emitter, TC_RISCV32_TMP0, bytes);
    }
}

void tc_riscv32_store_result64(TcRiscv32Emitter *emitter,
                               const TcInstr *instr, unsigned src_lo,
                               unsigned src_hi) {
    if (instr->dst.kind == TC_OP_DISCARD) {
        tc_riscv32_add_constant(emitter, TC_RISCV32_TMP0,
                                TC_RISCV32_LOCALS,
                                emitter->scratch_buffer_offset);
        if (tc_riscv32_type_width(instr->type) > 32u) {
            tc_riscv32_store_bits(emitter, TC_RISCV32_TMP0, 4, 4u, src_hi);
        }
        tc_riscv32_store_bits(emitter, TC_RISCV32_TMP0, 0, 4u, src_lo);
        return;
    }
    riscv32_store_at_operand(emitter, &instr->dst, src_lo, src_hi);
}

void tc_riscv32_store_operand64(TcRiscv32Emitter *emitter,
                                const TcOperand *operand, unsigned src_lo,
                                unsigned src_hi) {
    riscv32_store_at_operand(emitter, operand, src_lo, src_hi);
}

void tc_riscv32_copy_bytes(TcRiscv32Emitter *emitter, unsigned src_reg,
                           unsigned dst_reg, uint64_t size) {
    unsigned word_id;
    unsigned byte_id;
    uint64_t offset;
    if (size == 0) {
        return;
    }
    if (size <= 16u) {
        if (src_reg == 10u) {
            tc_riscv32_write(emitter, "  mv t3, a0\n");
            tc_riscv32_write(emitter, "  mv a0, %s\n", tc_riscv32_reg_name(dst_reg));
            tc_riscv32_write(emitter, "  mv a1, t3\n");
        } else {
            tc_riscv32_write(emitter, "  mv a0, %s\n", tc_riscv32_reg_name(dst_reg));
            tc_riscv32_write(emitter, "  mv a1, %s\n", tc_riscv32_reg_name(src_reg));
        }
        if (size < 4u) {
            byte_id = tc_riscv32_label(emitter);
            tc_riscv32_move_immediate(emitter, 6u, (uint32_t)size);
            tc_riscv32_write(emitter, ".Lcopy_byte_%u:\n", byte_id);
            tc_riscv32_write(emitter, "  lbu t0, 0(a1)\n  sb t0, 0(a0)\n"
                         "  addi a1, a1, 1\n  addi a0, a0, 1\n"
                         "  addi t1, t1, -1\n  bnez t1, .Lcopy_byte_%u\n",
                         byte_id);
            return;
        }
        word_id = tc_riscv32_label(emitter);
        byte_id = tc_riscv32_label(emitter);
        tc_riscv32_write(emitter, "  andi t0, a0, 3\n  bnez t0, .Lcopy_byte_%u\n"
                     "  andi t0, a1, 3\n  bnez t0, .Lcopy_byte_%u\n",
                     byte_id, byte_id);
        for (offset = 0; offset + 4u <= size; offset += 4u) {
            tc_riscv32_write(emitter, "  lw t0, %llu(a1)\n  sw t0, %llu(a0)\n",
                             (unsigned long long)offset,
                             (unsigned long long)offset);
        }
        for (; offset < size; offset++) {
            tc_riscv32_write(emitter, "  lbu t0, %llu(a1)\n  sb t0, %llu(a0)\n",
                             (unsigned long long)offset,
                             (unsigned long long)offset);
        }
        tc_riscv32_write(emitter, "  j .Lcopy_done_%u\n.Lcopy_byte_%u:\n",
                         word_id, byte_id);
        tc_riscv32_move_immediate(emitter, 6u, (uint32_t)size);
        tc_riscv32_write(emitter, ".Lcopy_byte_loop_%u:\n"
                     "  lbu t0, 0(a1)\n  sb t0, 0(a0)\n"
                     "  addi a1, a1, 1\n  addi a0, a0, 1\n"
                     "  addi t1, t1, -1\n  bnez t1, .Lcopy_byte_loop_%u\n"
                     ".Lcopy_done_%u:\n", byte_id, byte_id, word_id);
        return;
    }
    tc_riscv32_write(emitter, "  mv a0, %s\n", tc_riscv32_reg_name(dst_reg));
    tc_riscv32_write(emitter, "  mv a1, %s\n", tc_riscv32_reg_name(src_reg));
    tc_riscv32_move_immediate(emitter, 12u, (uint32_t)size);
    tc_riscv32_write(emitter, "  call memcpy\n");
}

void tc_riscv32_define_range(TcRiscv32Emitter *emitter, unsigned address_reg,
                             uint64_t size) {
    tc_riscv32_write(emitter, "  mv a0, %s\n", tc_riscv32_reg_name(address_reg));
    tc_riscv32_move_immediate(emitter, 11u, (uint32_t)size);
    tc_riscv32_write(emitter, "  call %s\n", TC_RT_SYM_DEFINE);
}

void tc_riscv32_emit_call0(TcRiscv32Emitter *emitter, const char *symbol) {
    tc_riscv32_write(emitter, "  call %s\n", symbol);
}

/* ------------------------------------------------------------------------- */
/* Helper-call argument words.                                               */
/* ------------------------------------------------------------------------- */

void tc_riscv32_arg_immediate(TcRiscv32Emitter *emitter, unsigned word,
                              uint32_t value) {
    if (word < TC_RISCV32_ARG_REGS) {
        tc_riscv32_move_immediate(emitter, 10u + word, value);
    } else {
        tc_riscv32_move_immediate(emitter, TC_RISCV32_TMP0, value);
        tc_riscv32_write(emitter, "  sw %s, %u(sp)\n",
                         tc_riscv32_reg_name(TC_RISCV32_TMP0),
                         (unsigned)((word - TC_RISCV32_ARG_REGS) * 4u));
    }
}

void tc_riscv32_arg_reg(TcRiscv32Emitter *emitter, unsigned word,
                        unsigned reg) {
    if (word < TC_RISCV32_ARG_REGS) {
        tc_riscv32_write(emitter, "  mv %s, %s\n", tc_riscv32_reg_name(10u + word),
                         tc_riscv32_reg_name(reg));
    } else {
        tc_riscv32_write(emitter, "  sw %s, %u(sp)\n", tc_riscv32_reg_name(reg),
                         (unsigned)((word - TC_RISCV32_ARG_REGS) * 4u));
    }
}

void tc_riscv32_arg_operand(TcRiscv32Emitter *emitter, unsigned word,
                            const TcOperand *operand, int high) {
    const TcType *type = tc_riscv32_value_type(emitter, operand);
    if (high && type != NULL && tc_riscv32_type_width(type) <= 32u) {
        if (word < TC_RISCV32_ARG_REGS) {
            tc_riscv32_move_immediate(emitter, 10u + word, 0u);
        } else {
            tc_riscv32_move_immediate(emitter, TC_RISCV32_TMP0, 0u);
            tc_riscv32_write(emitter, "  sw %s, %u(sp)\n",
                             tc_riscv32_reg_name(TC_RISCV32_TMP0),
                             (unsigned)((word - TC_RISCV32_ARG_REGS) * 4u));
        }
        return;
    }
    if (word < TC_RISCV32_ARG_REGS) {
        if (!high) {
            tc_riscv32_load_operand32(emitter, operand, 10u + word);
        } else {
            riscv32_load_operand_high32(emitter, operand, 10u + word);
        }
        return;
    }
    if (high) {
        riscv32_load_operand_high32(emitter, operand, TC_RISCV32_VALUE1);
        tc_riscv32_write(emitter, "  sw %s, %u(sp)\n",
                         tc_riscv32_reg_name(TC_RISCV32_VALUE1),
                         (unsigned)((word - TC_RISCV32_ARG_REGS) * 4u));
    } else {
        tc_riscv32_load_operand32(emitter, operand, TC_RISCV32_VALUE0);
        tc_riscv32_write(emitter, "  sw %s, %u(sp)\n",
                         tc_riscv32_reg_name(TC_RISCV32_VALUE0),
                         (unsigned)((word - TC_RISCV32_ARG_REGS) * 4u));
    }
}

void tc_riscv32_arg_address(TcRiscv32Emitter *emitter, unsigned word,
                            const TcOperand *operand) {
    tc_riscv32_operand_address(emitter, operand, TC_RISCV32_TMP0);
    tc_riscv32_arg_reg(emitter, word, TC_RISCV32_TMP0);
}

void tc_riscv32_arg_file(TcRiscv32Emitter *emitter, unsigned word,
                         const TcSpan *span) {
    const char *file =
        span != NULL && span->file != NULL ? span->file : "<source>";
    size_t index = riscv32_source_file_index(emitter, file);
    if (emitter->failed) {
        return;
    }
    {
        char label[64];
        snprintf(label, sizeof(label), ".Lsource_file_%zu", index);
        tc_riscv32_load_symbol(emitter, TC_RISCV32_TMP0, label);
    }
    tc_riscv32_arg_reg(emitter, word, TC_RISCV32_TMP0);
}
