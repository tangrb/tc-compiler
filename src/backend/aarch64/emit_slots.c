/* TC 0.0.46 aarch64 emitter support module: emit_slots.c. */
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
/* Slots, operands and memory transfers.                                     */
/* ------------------------------------------------------------------------- */

int tc_a64_slot_is_object(const TcA64Slot *slot) {
    return slot->kind == TC_A64_SLOT_FRAME || slot->kind == TC_A64_SLOT_STATIC;
}

void tc_a64_slot_address(TcA64Emitter *emitter, uint32_t vreg,
                         unsigned dst_reg) {
    const TcA64Slot *slot;
    if (vreg >= emitter->slot_count) {
        tc_a64_error(emitter, "invalid vreg %u", (unsigned)vreg);
        return;
    }
    slot = &emitter->slots[vreg];
    tc_a64_add_constant(emitter, dst_reg,
                        slot->kind == TC_A64_SLOT_STATIC ? 20u : 19u,
                        slot->offset);
}

const TcType *tc_a64_operand_type(const TcUnit *unit,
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

const TcType *a64_field_operand_type(TcA64Emitter *emitter,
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
        const TcField *field = tc_a64_field_at(emitter->ir, base,
                                               operand->field.fields[i]);
        if (field == NULL) {
            return NULL;
        }
        base = field->type;
    }
    return base;
}

const TcType *tc_a64_value_type(TcA64Emitter *emitter,
                                const TcOperand *operand) {
    if (operand->kind == TC_OP_FIELD) {
        return a64_field_operand_type(emitter, operand);
    }
    return tc_a64_operand_type(emitter->unit, operand);
}

void tc_a64_operand_address(TcA64Emitter *emitter, const TcOperand *operand,
                            unsigned dst_reg) {
    if (operand->kind == TC_OP_VREG) {
        tc_a64_slot_address(emitter, operand->vreg, dst_reg);
        return;
    }
    if (operand->kind == TC_OP_FIELD) {
        const TcType *base;
        size_t i;
        uint64_t offset = 0;
        if (operand->field.base >= emitter->unit->nvregs) {
            tc_a64_error(emitter, "invalid field base vreg");
            return;
        }
        tc_a64_slot_address(emitter, operand->field.base, dst_reg);
        base = emitter->unit->vreg_types[operand->field.base];
        for (i = 0; i < operand->field.nfields; i++) {
            const TcField *field = tc_a64_field_at(emitter->ir, base,
                                                   operand->field.fields[i]);
            if (field == NULL) {
                tc_a64_error(emitter, "invalid field path");
                return;
            }
            offset += field->offset;
            base = field->type;
        }
        if (offset != 0) {
            tc_a64_add_constant(emitter, dst_reg, dst_reg, offset);
        }
        return;
    }
    tc_a64_error(emitter, "operand kind %d has no address", (int)operand->kind);
}

void tc_a64_load_operand(TcA64Emitter *emitter, const TcOperand *operand,
                         unsigned reg, int sign_extend) {
    const TcType *type = NULL;
    unsigned bytes;
    if (operand->kind == TC_OP_CONST) {
        type = operand->konst.type;
        if (!tc_a64_type_is_scalar_value(type)) {
            tc_a64_error(emitter, "unsupported constant operand type");
            return;
        }
        {
            uint64_t bits = operand->konst.bits & tc_a64_type_mask(type);
            if (type->tag == TC_TY_BOOL) {
                bits = bits != 0 ? 1u : 0u;
            }
            tc_a64_move_immediate(emitter, reg, bits);
        }
        if (sign_extend) {
            tc_a64_sign_extend(emitter, reg, type);
        }
        return;
    }
    type = operand->kind == TC_OP_FIELD ? a64_field_operand_type(emitter, operand)
                                       : tc_a64_operand_type(emitter->unit,
                                                             operand);
    if (!tc_a64_type_is_scalar_value(type)) {
        tc_a64_error(emitter, "operand has no scalar value");
        return;
    }
    tc_a64_operand_address(emitter, operand, 14u);
    bytes = (unsigned)(tc_a64_type_width(type) / 8u);
    /* AArch64 permits unaligned scalar accesses, so compact fields use their
     * exact canonical width instead of a byte loop. */
    tc_a64_load_bits(emitter, 14u, 0, bytes, reg);
    if (type->tag == TC_TY_BOOL) {
        tc_a64_normalize_bool(emitter, reg);
    } else if (sign_extend) {
        tc_a64_sign_extend(emitter, reg, type);
    }
}

int a64_operand_is_tracked_object(TcA64Emitter *emitter,
                                     const TcOperand *operand) {
    if (operand->kind == TC_OP_FIELD) {
        if (operand->field.base >= emitter->slot_count) {
            return 0;
        }
        return tc_a64_slot_is_object(&emitter->slots[operand->field.base]);
    }
    if (operand->kind == TC_OP_VREG) {
        if (operand->vreg >= emitter->slot_count) {
            return 0;
        }
        return tc_a64_slot_is_object(&emitter->slots[operand->vreg]);
    }
    return 0;
}

void tc_a64_store_operand(TcA64Emitter *emitter, const TcOperand *operand,
                          unsigned reg) {
    const TcType *type = operand->kind == TC_OP_FIELD
                             ? a64_field_operand_type(emitter, operand)
                             : tc_a64_operand_type(emitter->unit, operand);
    unsigned bytes;
    if (!tc_a64_type_is_scalar_value(type)) {
        tc_a64_error(emitter, "store destination has no scalar type");
        return;
    }
    bytes = (unsigned)(tc_a64_type_width(type) / 8u);
    if (type->tag == TC_TY_BOOL) {
        tc_a64_normalize_bool(emitter, reg);
    } else {
        tc_a64_mask_register(emitter, reg, type);
    }
    tc_a64_operand_address(emitter, operand, 14u);
    tc_a64_store_bits(emitter, 14u, 0, bytes, reg);
    if (a64_operand_is_tracked_object(emitter, operand) &&
        emitter->profile->checked_build) {
        tc_a64_define_range(emitter, 14u, bytes);
    }
}

void tc_a64_store_result(TcA64Emitter *emitter, const TcInstr *instr,
                         unsigned reg) {
    if (instr->dst.kind == TC_OP_DISCARD) {
        return;
    }
    if (instr->dst.kind == TC_OP_VREG || instr->dst.kind == TC_OP_FIELD) {
        TcOperand operand = instr->dst;
        tc_a64_store_operand(emitter, &operand, reg);
        return;
    }
    tc_a64_error(emitter, "unsupported result operand kind %d",
                 (int)instr->dst.kind);
}

void tc_a64_load_const_to_scratch(TcA64Emitter *emitter,
                                  const TcOperand *operand) {
    const TcType *type = operand->konst.type;
    unsigned bytes;
    if (!tc_a64_type_is_scalar_value(type)) {
        tc_a64_error(emitter, "unsupported constant operand type");
        return;
    }
    bytes = (unsigned)(tc_a64_type_width(type) / 8u);
    tc_a64_load_operand(emitter, operand, 16u, 0);
    tc_a64_store_bits(emitter, 19u, emitter->scratch_offset, bytes, 16u);
}

/* Copy `size` bytes from [x17] to [x16]; clobbers x9 and x10 only. */
void tc_a64_copy_bytes(TcA64Emitter *emitter, uint64_t size) {
    unsigned id = tc_a64_label(emitter);
    if (size == 0) {
        return;
    }
    if (size <= 16u) {
        uint64_t offset = 0;
        while (size - offset >= 8u) {
            tc_a64_write(emitter, "  ldr x9, [x17, #%llu]\n"
                         "  str x9, [x16, #%llu]\n",
                         (unsigned long long)offset,
                         (unsigned long long)offset);
            offset += 8u;
        }
        if (size - offset >= 4u) {
            tc_a64_write(emitter, "  ldr w9, [x17, #%llu]\n"
                         "  str w9, [x16, #%llu]\n",
                         (unsigned long long)offset,
                         (unsigned long long)offset);
            offset += 4u;
        }
        if (size - offset >= 2u) {
            tc_a64_write(emitter, "  ldrh w9, [x17, #%llu]\n"
                         "  strh w9, [x16, #%llu]\n",
                         (unsigned long long)offset,
                         (unsigned long long)offset);
            offset += 2u;
        }
        if (offset < size) {
            tc_a64_write(emitter, "  ldrb w9, [x17, #%llu]\n"
                         "  strb w9, [x16, #%llu]\n",
                         (unsigned long long)offset,
                         (unsigned long long)offset);
        }
        return;
    }
    tc_a64_move_immediate(emitter, 9u, size);
    tc_a64_write(emitter,
                 ".Lcopy_%u:\n"
                 "  ldrb w10, [x17], #1\n"
                 "  strb w10, [x16], #1\n"
                 "  subs x9, x9, #1\n"
                 "  b.ne .Lcopy_%u\n",
                 id, id);
}

void tc_a64_define_range(TcA64Emitter *emitter, unsigned address_reg,
                         uint64_t size) {
    if (!emitter->profile->checked_build || size == 0) {
        return;
    }
    if (address_reg != 0u) {
        tc_a64_write(emitter, "  mov x0, x%u\n", address_reg);
    }
    tc_a64_move_immediate(emitter, 1u, size);
    tc_a64_emit_call0(emitter, TC_RT_SYM_DEFINE);
}
