/* TC 0.0.46 arm32 emitter support module: emit_slots.c. */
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

/* ------------------------------------------------------------------------- */
/* Slots, operands and memory transfers.                                     */
/* ------------------------------------------------------------------------- */

int tc_arm32_slot_is_object(const TcArm32Slot *slot) {
    return slot->kind == TC_ARM32_SLOT_FRAME ||
           slot->kind == TC_ARM32_SLOT_STATIC;
}

void tc_arm32_slot_address(TcArm32Emitter *emitter, uint32_t vreg,
                           unsigned dst_reg) {
    const TcArm32Slot *slot;
    if (vreg >= emitter->slot_count) {
        tc_arm32_error(emitter, "invalid vreg %u", (unsigned)vreg);
        return;
    }
    slot = &emitter->slots[vreg];
    if (slot->kind == TC_ARM32_SLOT_STATIC) {
        tc_arm32_add_constant(emitter, dst_reg, 10u, slot->offset);
    } else {
        tc_arm32_add_constant(emitter, dst_reg, 9u, slot->offset);
    }
}

const TcType *tc_arm32_operand_type(const TcUnit *unit,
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

const TcType *arm32_field_operand_type(TcArm32Emitter *emitter,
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
        const TcField *field = tc_arm32_field_at(emitter->ir, base,
                                                 operand->field.fields[i]);
        if (field == NULL) {
            return NULL;
        }
        base = field->type;
    }
    return base;
}

const TcType *tc_arm32_value_type(TcArm32Emitter *emitter,
                                  const TcOperand *operand) {
    if (operand->kind == TC_OP_FIELD) {
        return arm32_field_operand_type(emitter, operand);
    }
    return tc_arm32_operand_type(emitter->unit, operand);
}

void tc_arm32_operand_address(TcArm32Emitter *emitter,
                              const TcOperand *operand, unsigned dst_reg) {
    if (operand->kind == TC_OP_VREG) {
        tc_arm32_slot_address(emitter, operand->vreg, dst_reg);
        return;
    }
    if (operand->kind == TC_OP_FIELD) {
        const TcType *base;
        size_t i;
        uint64_t offset = 0;
        if (operand->field.base >= emitter->slot_count) {
            tc_arm32_error(emitter, "invalid field base vreg");
            return;
        }
        offset = emitter->slots[operand->field.base].offset;
        base = emitter->unit->vreg_types[operand->field.base];
        for (i = 0; i < operand->field.nfields; i++) {
            const TcField *field = tc_arm32_field_at(emitter->ir, base,
                                                     operand->field.fields[i]);
            if (field == NULL) {
                tc_arm32_error(emitter, "invalid field path");
                return;
            }
            offset += field->offset;
            base = field->type;
        }
        tc_arm32_add_constant(
            emitter, dst_reg,
            emitter->slots[operand->field.base].kind == TC_ARM32_SLOT_STATIC ? 10u : 9u,
            offset);
        return;
    }
    if (operand->kind == TC_OP_CONST) {
        const TcType *type = operand->konst.type;
        unsigned width = tc_arm32_type_width(type);
        unsigned scratch = dst_reg == TC_ARM32_TMP0 ? TC_ARM32_TMP1
                                                    : TC_ARM32_TMP0;
        tc_arm32_add_constant(emitter, dst_reg, 9u, emitter->scratch_offset);
        tc_arm32_move_immediate(emitter, scratch,
                                (uint32_t)operand->konst.bits);
        tc_arm32_write(emitter, "  str r%u, [r%u]\n", scratch, dst_reg);
        if (width > 32u) {
            tc_arm32_move_immediate(
                emitter, scratch, (uint32_t)(operand->konst.bits >> 32));
            tc_arm32_write(emitter, "  str r%u, [r%u, #4]\n", scratch,
                           dst_reg);
        }
        return;
    }
    tc_arm32_error(emitter, "operand kind %d has no address", (int)operand->kind);
}

void arm32_operand_location(TcArm32Emitter *emitter,
                                   const TcOperand *operand, unsigned *base_reg,
                                   uint64_t *offset) {
    const TcArm32Slot *slot;
    const TcType *base;
    size_t i;
    *offset = 0;
    if (operand->kind == TC_OP_VREG) {
        if (operand->vreg >= emitter->slot_count) {
            tc_arm32_error(emitter, "invalid vreg %u", (unsigned)operand->vreg);
            *base_reg = 9u;
            return;
        }
        slot = &emitter->slots[operand->vreg];
        *base_reg = slot->kind == TC_ARM32_SLOT_STATIC ? 10u : 9u;
        *offset = slot->offset;
        return;
    }
    if (operand->kind == TC_OP_FIELD) {
        if (operand->field.base >= emitter->slot_count) {
            tc_arm32_error(emitter, "invalid field base vreg");
            *base_reg = 9u;
            return;
        }
        slot = &emitter->slots[operand->field.base];
        *base_reg = slot->kind == TC_ARM32_SLOT_STATIC ? 10u : 9u;
        *offset = slot->offset;
        base = emitter->unit->vreg_types[operand->field.base];
        for (i = 0; i < operand->field.nfields; i++) {
            const TcField *field = tc_arm32_field_at(
                emitter->ir, base, operand->field.fields[i]);
            if (field == NULL) {
                tc_arm32_error(emitter, "invalid field path");
                return;
            }
            *offset += field->offset;
            base = field->type;
        }
        return;
    }
    tc_arm32_error(emitter, "operand has no memory location");
    *base_reg = 9u;
}

void tc_arm32_load_operand32(TcArm32Emitter *emitter,
                             const TcOperand *operand, unsigned dst_reg) {
    if (operand->kind == TC_OP_CONST) {
        tc_arm32_move_immediate(emitter, dst_reg,
                                (uint32_t)operand->konst.bits);
        return;
    }
    {
        unsigned width = tc_arm32_type_width(
            tc_arm32_value_type(emitter, operand));
        unsigned bytes = width == 0 ? 4u : (width >= 32u ? 4u : width / 8u);
        unsigned base_reg;
        uint64_t offset;
        arm32_operand_location(emitter, operand, &base_reg, &offset);
        tc_arm32_load_bits(emitter, base_reg, offset, bytes, dst_reg);
    }
}

void arm32_load_operand_high32(TcArm32Emitter *emitter,
                                      const TcOperand *operand,
                                      unsigned dst_reg) {
    const TcType *type = tc_arm32_value_type(emitter, operand);
    if (operand->kind == TC_OP_CONST) {
        tc_arm32_move_immediate(emitter, dst_reg,
                                (uint32_t)(operand->konst.bits >> 32));
        return;
    }
    if (type != NULL && tc_arm32_type_width(type) <= 32u) {
        tc_arm32_move_immediate(emitter, dst_reg, 0u);
        return;
    }
    {
        unsigned base_reg;
        uint64_t offset;
        arm32_operand_location(emitter, operand, &base_reg, &offset);
        tc_arm32_load_bits(emitter, base_reg, offset + 4u, 4u, dst_reg);
    }
}

void tc_arm32_load_operand64(TcArm32Emitter *emitter,
                             const TcOperand *operand, unsigned dst_lo,
                             unsigned dst_hi) {
    const TcType *type = tc_arm32_value_type(emitter, operand);
    unsigned width = tc_arm32_type_width(type);
    if (operand->kind == TC_OP_CONST) {
        uint64_t bits = operand->konst.bits;
        tc_arm32_move_immediate(emitter, dst_lo, (uint32_t)bits);
        if (width > 32u) {
            tc_arm32_move_immediate(emitter, dst_hi,
                                    (uint32_t)(bits >> 32));
        } else {
            tc_arm32_write(emitter, "  movs r%u, #0\n", dst_hi);
        }
        return;
    }
    {
        unsigned base_reg;
        uint64_t offset;
        arm32_operand_location(emitter, operand, &base_reg, &offset);
        if (width > 32u) {
            tc_arm32_load_bits(emitter, base_reg, offset, 4u, dst_lo);
            tc_arm32_load_bits(emitter, base_reg, offset + 4u, 4u, dst_hi);
        } else {
            unsigned bytes = width == 0 ? 4u : width / 8u;
            tc_arm32_load_bits(emitter, base_reg, offset, bytes, dst_lo);
            tc_arm32_write(emitter, "  movs r%u, #0\n", dst_hi);
        }
    }
}

int arm32_operand_is_tracked_object(TcArm32Emitter *emitter,
                                     const TcOperand *operand) {
    if (operand->kind == TC_OP_FIELD) {
        if (operand->field.base >= emitter->slot_count) {
            return 0;
        }
        return tc_arm32_slot_is_object(&emitter->slots[operand->field.base]);
    }
    if (operand->kind == TC_OP_VREG) {
        if (operand->vreg >= emitter->slot_count) {
            return 0;
        }
        return tc_arm32_slot_is_object(&emitter->slots[operand->vreg]);
    }
    return 0;
}

void arm32_store_at_operand(TcArm32Emitter *emitter,
                             const TcOperand *operand, unsigned src_lo,
                             unsigned src_hi) {
    const TcType *type = tc_arm32_value_type(emitter, operand);
    unsigned width = tc_arm32_type_width(type);
    unsigned bytes;
    unsigned base_reg;
    uint64_t offset;
    arm32_operand_location(emitter, operand, &base_reg, &offset);
    if (width > 32u) {
        tc_arm32_store_bits(emitter, base_reg, offset, 4u, src_lo);
        tc_arm32_store_bits(emitter, base_reg, offset + 4u, 4u, src_hi);
        bytes = 8u;
    } else {
        bytes = width == 0 ? 4u : width / 8u;
        tc_arm32_store_bits(emitter, base_reg, offset, bytes, src_lo);
    }
    if (emitter->profile->checked_build &&
        arm32_operand_is_tracked_object(emitter, operand)) {
        tc_arm32_operand_address(emitter, operand, TC_ARM32_TMP0);
        tc_arm32_define_range(emitter, TC_ARM32_TMP0, bytes);
    }
}

void tc_arm32_store_result64(TcArm32Emitter *emitter, const TcInstr *instr,
                             unsigned src_lo, unsigned src_hi) {
    if (instr->dst.kind == TC_OP_DISCARD) {
        tc_arm32_add_constant(emitter, TC_ARM32_TMP0, 9u,
                              emitter->scratch_buffer_offset);
        if (tc_arm32_type_width(instr->type) > 32u) {
            tc_arm32_store_bits(emitter, TC_ARM32_TMP0, 4, 4u, src_hi);
        }
        tc_arm32_store_bits(emitter, TC_ARM32_TMP0, 0, 4u, src_lo);
        return;
    }
    arm32_store_at_operand(emitter, &instr->dst, src_lo, src_hi);
}

void tc_arm32_store_operand64(TcArm32Emitter *emitter,
                              const TcOperand *operand, unsigned src_lo,
                              unsigned src_hi) {
    arm32_store_at_operand(emitter, operand, src_lo, src_hi);
}

void tc_arm32_copy_bytes(TcArm32Emitter *emitter, unsigned src_reg,
                         unsigned dst_reg, uint64_t size) {
    if (size <= 16u) {
        uint64_t offset = 0;
        if (src_reg == 0u) {
            unsigned scratch = dst_reg == 3u ? 4u : 3u;
            tc_arm32_write(emitter, "  mov r%u, r0\n", scratch);
            tc_arm32_write(emitter, "  mov r0, r%u\n", dst_reg);
            tc_arm32_write(emitter, "  mov r1, r%u\n", scratch);
        } else {
            tc_arm32_write(emitter, "  mov r0, r%u\n", dst_reg);
            tc_arm32_write(emitter, "  mov r1, r%u\n", src_reg);
        }
        while (size - offset >= 4u) {
            tc_arm32_write(emitter, "  ldr r2, [r1], #4\n"
                         "  str r2, [r0], #4\n");
            offset += 4u;
        }
        if (size - offset >= 2u) {
            tc_arm32_write(emitter, "  ldrh r2, [r1], #2\n"
                         "  strh r2, [r0], #2\n");
            offset += 2u;
        }
        if (offset < size) {
            tc_arm32_write(emitter, "  ldrb r2, [r1], #1\n"
                         "  strb r2, [r0], #1\n");
        }
        return;
    }
    tc_arm32_write(emitter, "  mov r0, r%u\n", dst_reg);
    tc_arm32_write(emitter, "  mov r1, r%u\n", src_reg);
    tc_arm32_move_immediate(emitter, 2u, (uint32_t)size);
    tc_arm32_write(emitter, "  bl memcpy\n");
}

void tc_arm32_define_range(TcArm32Emitter *emitter, unsigned address_reg,
                           uint64_t size) {
    tc_arm32_write(emitter, "  mov r0, r%u\n", address_reg);
    tc_arm32_move_immediate(emitter, 1u, (uint32_t)size);
    tc_arm32_write(emitter, "  bl %s\n", TC_RT_SYM_DEFINE);
}

void tc_arm32_emit_call0(TcArm32Emitter *emitter, const char *symbol) {
    tc_arm32_write(emitter, "  bl %s\n", symbol);
}

/* ------------------------------------------------------------------------- */
/* Helper-call argument words.                                               */
/* ------------------------------------------------------------------------- */

void tc_arm32_arg_immediate(TcArm32Emitter *emitter, unsigned word,
                            uint32_t value) {
    if (word < 4u) {
        tc_arm32_move_immediate(emitter, word, value);
    } else {
        tc_arm32_move_immediate(emitter, TC_ARM32_TMP0, value);
        tc_arm32_write(emitter, "  str r%u, [sp, #%u]\n", TC_ARM32_TMP0,
                       (word - 4u) * 4u);
    }
}

void tc_arm32_arg_reg(TcArm32Emitter *emitter, unsigned word, unsigned reg) {
    if (word < 4u) {
        tc_arm32_write(emitter, "  mov r%u, r%u\n", word, reg);
    } else {
        tc_arm32_write(emitter, "  str r%u, [sp, #%u]\n", reg,
                       (word - 4u) * 4u);
    }
}

void tc_arm32_arg_operand(TcArm32Emitter *emitter, unsigned word,
                          const TcOperand *operand, int high) {
    const TcType *type = tc_arm32_value_type(emitter, operand);
    if (high && type != NULL && tc_arm32_type_width(type) <= 32u) {
        if (word < 4u) {
            tc_arm32_move_immediate(emitter, word, 0u);
        } else {
            tc_arm32_move_immediate(emitter, TC_ARM32_TMP0, 0u);
            tc_arm32_write(emitter, "  str r%u, [sp, #%u]\n", TC_ARM32_TMP0,
                           (word - 4u) * 4u);
        }
        return;
    }
    if (word < 4u) {
        if (!high) {
            tc_arm32_load_operand32(emitter, operand, word);
        } else {
            arm32_load_operand_high32(emitter, operand, word);
        }
        return;
    }
    if (high) {
        arm32_load_operand_high32(emitter, operand, TC_ARM32_VALUE1);
        tc_arm32_write(emitter, "  str r%u, [sp, #%u]\n", TC_ARM32_VALUE1,
                       (word - 4u) * 4u);
    } else {
        tc_arm32_load_operand32(emitter, operand, TC_ARM32_VALUE0);
        tc_arm32_write(emitter, "  str r%u, [sp, #%u]\n", TC_ARM32_VALUE0,
                       (word - 4u) * 4u);
    }
}

void tc_arm32_arg_address(TcArm32Emitter *emitter, unsigned word,
                          const TcOperand *operand) {
    tc_arm32_operand_address(emitter, operand, TC_ARM32_TMP0);
    tc_arm32_arg_reg(emitter, word, TC_ARM32_TMP0);
}

void tc_arm32_arg_file(TcArm32Emitter *emitter, unsigned word,
                       const TcSpan *span) {
    const char *file =
        span != NULL && span->file != NULL ? span->file : "<source>";
    size_t index = arm32_source_file_index(emitter, file);
    if (emitter->failed) {
        return;
    }
    {
        char label[64];
        snprintf(label, sizeof(label), ".Lsource_file_%zu", index);
        tc_arm32_load_symbol(emitter, TC_ARM32_TMP0, label);
    }
    tc_arm32_arg_reg(emitter, word, TC_ARM32_TMP0);
}

/* ------------------------------------------------------------------------- */
