/* TC 0.0.50 contract: instruction shape helpers. */
#include "ir/instr.h"

#include "base/assert.h"
#include "ir/intrinsic.h"

#include <stdlib.h>
#include <string.h>

TC_STATIC_ASSERT((size_t)TC_OPCODE_COUNT == 53, __LINE__);

int tc_opcode_has_result(TcOpcode op) {
    switch (op) {
    case TC_STORE:
    case TC_MEMMOVE:
    case TC_BR:
    case TC_BR_IF:
    case TC_SWITCH:
    case TC_RETURN:
    case TC_TRAP:
    case TC_WRITE:
    case TC_WRITELN:
    case TC_ASM:
    case TC_INTRINSIC:
        return 0;
    case TC_ADD:
    case TC_SUB:
    case TC_MUL:
    case TC_DIV:
    case TC_MOD:
    case TC_NEG:
    case TC_ABS:
    case TC_SHL:
    case TC_SHR:
    case TC_AND:
    case TC_OR:
    case TC_XOR:
    case TC_NOT:
    case TC_EQ:
    case TC_NE:
    case TC_LT:
    case TC_LE:
    case TC_GT:
    case TC_GE:
    case TC_CAST:
    case TC_TRUNC:
    case TC_BITCAST:
    case TC_LOAD:
    case TC_ADDR:
    case TC_PTRADD:
    case TC_PTRSUB:
    case TC_PTRDIFF:
    case TC_PTREQ:
    case TC_PTRNE:
    case TC_PTRLT:
    case TC_PTRLE:
    case TC_PTRGT:
    case TC_PTRGE:
    case TC_SIZEOF:
    case TC_FUNCADDR:
    case TC_CALL:
    case TC_CALL_INDIRECT:
    case TC_FUNCEQ:
    case TC_FUNCNE:
    case TC_MAKE:
    case TC_COPY:
    case TC_READ:
        return 1;
    case TC_OPCODE_COUNT:
    default:
        return 0;
    }
}

int tc_opcode_is_terminator(TcOpcode op) {
    switch (op) {
    case TC_BR:
    case TC_BR_IF:
    case TC_SWITCH:
    case TC_RETURN:
    case TC_TRAP:
        return 1;
    default:
        return 0;
    }
}

int tc_instr_has_result(const TcInstr *instr) {
    if (instr == NULL) {
        return 0;
    }
    if (instr->op == TC_INTRINSIC) {
        const TcIntrinsicInfo *info = instr->aux != NULL &&
                                              instr->aux->kind == TC_INSTR_AUX_INTRINSIC
                                          ? tc_intrinsic_info(instr->aux->u.intrinsic.id)
                                          : NULL;
        return info != NULL && info->result_tag != TC_TY_VOID;
    }
    return tc_opcode_has_result(instr->op);
}

int tc_instr_is_terminator(const TcInstr *instr) {
    if (instr == NULL) {
        return 0;
    }
    if (instr->op == TC_INTRINSIC) {
        const TcIntrinsicInfo *info = instr->aux != NULL &&
                                              instr->aux->kind == TC_INSTR_AUX_INTRINSIC
                                          ? tc_intrinsic_info(instr->aux->u.intrinsic.id)
                                          : NULL;
        return info != NULL && info->terminator;
    }
    return tc_opcode_is_terminator(instr->op);
}

int tc_instr_lhs_is_valid(const TcInstr *instr) {
    if (instr == NULL) {
        return 0;
    }
    /* Standard §6.15.1: any result instruction may discard its result with
     * `_` (including non-void call and read).  No-result instructions must use
     * `_`; a result instruction may also write a vreg/field. */
    if (instr->dst.kind == TC_OP_DISCARD) {
        return 1;
    }
    if (!tc_instr_has_result(instr)) {
        return 0;
    }
    return instr->dst.kind == TC_OP_VREG || instr->dst.kind == TC_OP_FIELD;
}

static int asm_reg_type_valid(const TcType *type) {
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
    case TC_TY_PTR:
    case TC_TY_FNPTR:
        return 1;
    default:
        return 0;
    }
}

static int asm_imm_type_valid(const TcType *type) {
    return type != NULL && tc_type_is_integer(type);
}

static int asm_imm_value_valid(const TcAsmOperand *operand, unsigned word_size) {
    unsigned width = tc_type_bits(operand->imm_type, word_size);
    uint64_t mask;
    uint64_t low;
    if (width == 0u) {
        return 0;
    }
    if (width >= 64u) {
        return 1;
    }
    mask = (UINT64_C(1) << width) - 1u;
    low = operand->imm_value & mask;
    if (tc_type_is_signed_integer(operand->imm_type) &&
        (low & (UINT64_C(1) << (width - 1u))) != 0u) {
        return operand->imm_value == (low | ~mask);
    }
    return operand->imm_value == low;
}

static uint32_t asm_expected_clobber_reg(TcAsmTarget target, const char *name) {
    static const char *const riscv_names[] = {
        "t0", "t1", "t2", "t3", "t4", "t5", "t6",
        "a0", "a1", "a2", "a3", "a4", "a5", "a6", "a7",
        "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11"
    };
    static const uint32_t riscv_regs[] = {
        5u, 6u, 7u, 28u, 29u, 30u, 31u,
        10u, 11u, 12u, 13u, 14u, 15u, 16u, 17u,
        18u, 19u, 20u, 21u, 22u, 23u, 24u, 25u, 26u, 27u
    };
    size_t i;
    if (strcmp(name, "cc") == 0) {
        return UINT32_MAX;
    }
    if (target == TC_ASM_AARCH64 && name[0] == 'x' && name[1] != '\0') {
        return (uint32_t)strtoul(name + 1, NULL, 10);
    }
    if (target == TC_ASM_ARM32 && name[0] == 'r' && name[1] != '\0') {
        return (uint32_t)strtoul(name + 1, NULL, 10);
    }
    if (target == TC_ASM_RISCV32) {
        for (i = 0u; i < sizeof(riscv_names) / sizeof(riscv_names[0]); i++) {
            if (strcmp(name, riscv_names[i]) == 0) {
                return riscv_regs[i];
            }
        }
    }
    return UINT32_MAX;
}

static int intrinsic_field_operand_valid(const TcOperand *operand) {
    return operand->kind != TC_OP_FIELD || operand->field.nfields == 0u ||
           operand->field.fields != NULL;
}

int tc_instr_validate_word_size(const TcInstr *instr, unsigned word_size) {
    size_t i;
    size_t outputs = 0u;
    if (word_size != 32u && word_size != 64u) {
        return 0;
    }
    if (instr == NULL || (unsigned)instr->op >= (unsigned)TC_OPCODE_COUNT) {
        return 0;
    }
    if (instr->op != TC_ASM && instr->op != TC_INTRINSIC) {
        return instr->aux == NULL && tc_instr_lhs_is_valid(instr);
    }
    if (instr->aux == NULL) {
        return 0;
    }
    if (instr->op == TC_INTRINSIC) {
        const TcIntrinsicInfo *info;
        if (instr->aux->kind != TC_INSTR_AUX_INTRINSIC) {
            return 0;
        }
        info = tc_intrinsic_info(instr->aux->u.intrinsic.id);
        if (info == NULL || !info->available ||
            instr->nargs != info->param_count ||
            (info->param_count != 0u && instr->args == NULL) ||
            instr->type == NULL || instr->type->tag != info->result_tag) {
            return 0;
        }
        switch (instr->aux->u.intrinsic.id) {
        case TC_INTR_RT_IO_READ_INT:
        case TC_INTR_RT_IO_READ_F32:
        case TC_INTR_RT_IO_READ_F64:
            if (instr->args[0].value.kind != TC_OP_CONST ||
                instr->args[0].value.konst.type == NULL ||
                instr->args[0].value.konst.type->tag != TC_TY_U32 ||
                !tc_intrinsic_tag_valid(instr->aux->u.intrinsic.id,
                                        (uint32_t)instr->args[0].value.konst.bits) ||
                !intrinsic_field_operand_valid(&instr->dst)) {
                return 0;
            }
            break;
        case TC_INTR_RT_IO_WRITE_INT:
        case TC_INTR_RT_IO_WRITE_F32:
        case TC_INTR_RT_IO_WRITE_F64:
            if (instr->args[0].value.kind != TC_OP_CONST ||
                instr->args[0].value.konst.type == NULL ||
                instr->args[0].value.konst.type->tag != TC_TY_U32 ||
                !tc_intrinsic_tag_valid(instr->aux->u.intrinsic.id,
                                        (uint32_t)instr->args[0].value.konst.bits) ||
                instr->args[1].value.kind != TC_OP_CONST ||
                instr->args[1].value.konst.type == NULL ||
                instr->args[1].value.konst.type->tag != TC_TY_U32 ||
                instr->args[1].value.konst.bits > 1u ||
                (instr->args[2].value.kind != TC_OP_CONST &&
                 instr->args[2].value.kind != TC_OP_VREG &&
                 instr->args[2].value.kind != TC_OP_FIELD) ||
                (instr->args[2].value.kind == TC_OP_CONST &&
                 (instr->args[2].value.konst.type == NULL ||
                  instr->args[2].value.konst.type->tag != TC_TY_U64)) ||
                !intrinsic_field_operand_valid(&instr->args[2].value)) {
                return 0;
            }
            break;
        case TC_INTR_RT_PLATFORM_EXIT:
            if (instr->args[0].value.kind != TC_OP_CONST ||
                instr->args[0].value.konst.type == NULL ||
                instr->args[0].value.konst.type->tag != TC_TY_U32 ||
                instr->args[0].value.konst.bits != 0u) {
                return 0;
            }
            break;
        case TC_INTR_RT_PLATFORM_TRAP:
            if (instr->args[0].value.kind != TC_OP_CONST ||
                instr->args[0].value.konst.type == NULL ||
                instr->args[0].value.konst.type->tag != TC_TY_U32 ||
                !tc_intrinsic_runtime_code_valid(
                    (uint32_t)instr->args[0].value.konst.bits) ||
                instr->args[1].value.kind != TC_OP_CONST ||
                instr->args[1].value.konst.type == NULL ||
                instr->args[1].value.konst.type->tag != TC_TY_U32 ||
                instr->args[2].value.kind != TC_OP_CONST ||
                instr->args[2].value.konst.type == NULL ||
                instr->args[2].value.konst.type->tag != TC_TY_U32 ||
                instr->args[3].value.kind != TC_OP_CONST ||
                instr->args[3].value.konst.type == NULL ||
                instr->args[3].value.konst.type->tag != TC_TY_PTR ||
                instr->args[3].value.konst.type->ptr.pointee == NULL ||
                instr->args[3].value.konst.type->ptr.pointee->tag != TC_TY_U8 ||
                instr->args[3].value.konst.bits != 0u ||
                instr->args[3].name == NULL || instr->args[3].name[0] == '\0') {
                return 0;
            }
            break;
        default:
            return 0;
        }
        return tc_instr_lhs_is_valid(instr);
    }
    if (instr->aux->kind != TC_INSTR_AUX_ASM || instr->type == NULL ||
        instr->type->tag != TC_TY_VOID || instr->dst.kind != TC_OP_DISCARD ||
        instr->nargs != 0u) {
        return 0;
    }
    if ((unsigned)instr->aux->u.asm_body.target >= (unsigned)TC_ASM_RISCV32 + 1u) {
        return 0;
    }
    if ((instr->aux->u.asm_body.flags &
         ~(uint32_t)(TC_ASM_VOLATILE | TC_ASM_MEMORY)) != 0u) {
        return 0;
    }
    if (instr->aux->u.asm_body.text_size != 0u &&
        memchr(instr->aux->u.asm_body.text, '\0',
               instr->aux->u.asm_body.text_size) != NULL) {
        return 0;
    }
    if ((instr->aux->u.asm_body.text_size != 0u &&
         (instr->aux->u.asm_body.text == NULL ||
          instr->aux->u.asm_body.line_count == 0u)) ||
        (instr->aux->u.asm_body.operand_count != 0u &&
         instr->aux->u.asm_body.operands == NULL) ||
        (instr->aux->u.asm_body.output_object_count != 0u &&
         instr->aux->u.asm_body.output_objects == NULL) ||
        (instr->aux->u.asm_body.clobber_count != 0u &&
         instr->aux->u.asm_body.clobbers == NULL) ||
        (instr->aux->u.asm_body.label_count != 0u &&
         instr->aux->u.asm_body.labels == NULL) ||
        (instr->aux->u.asm_body.line_count != 0u &&
         (instr->aux->u.asm_body.text_size == 0u ||
          instr->aux->u.asm_body.line_spans == NULL))) {
        return 0;
    }
    for (i = 0u; i < instr->aux->u.asm_body.operand_count; i++) {
        const TcAsmOperand *operand = &instr->aux->u.asm_body.operands[i];
        if ((operand->cls != TC_ASM_OPERAND_REG &&
             operand->cls != TC_ASM_OPERAND_IMM) ||
            (operand->dir != TC_ASM_OPERAND_OUTPUT &&
             operand->dir != TC_ASM_OPERAND_INOUT &&
             operand->dir != TC_ASM_OPERAND_INPUT) ||
            (unsigned)operand->src.kind > (unsigned)TC_OP_DISCARD) {
            return 0;
        }
        if (operand->cls == TC_ASM_OPERAND_REG) {
            if (!asm_reg_type_valid(operand->type) ||
                operand->imm_type != NULL || operand->imm_value != 0u) {
                return 0;
            }
        } else if (operand->type != NULL ||
                   !asm_imm_type_valid(operand->imm_type) ||
                   !asm_imm_value_valid(operand, word_size) ||
                   operand->src.kind != TC_OP_DISCARD) {
            return 0;
        }
        if (operand->dir == TC_ASM_OPERAND_OUTPUT ||
            operand->dir == TC_ASM_OPERAND_INOUT) {
            if (operand->object_id == TC_ASM_NO_OBJECT ||
                operand->cls != TC_ASM_OPERAND_REG) {
                return 0;
            }
            outputs++;
            if ((operand->dir == TC_ASM_OPERAND_OUTPUT &&
                 operand->src.kind != TC_OP_DISCARD) ||
                (operand->dir == TC_ASM_OPERAND_INOUT &&
                 operand->src.kind == TC_OP_DISCARD)) {
                return 0;
            }
        } else if (operand->object_id != TC_ASM_NO_OBJECT ||
                   (operand->cls == TC_ASM_OPERAND_REG &&
                    operand->src.kind == TC_OP_DISCARD)) {
            return 0;
        }
    }
    if (outputs != instr->aux->u.asm_body.output_object_count) {
        return 0;
    }
    {
        size_t output = 0u;
        for (i = 0u; i < instr->aux->u.asm_body.operand_count; i++) {
            const TcAsmOperand *operand = &instr->aux->u.asm_body.operands[i];
            if (operand->dir == TC_ASM_OPERAND_OUTPUT ||
                operand->dir == TC_ASM_OPERAND_INOUT) {
                if (output >= instr->aux->u.asm_body.output_object_count ||
                    instr->aux->u.asm_body.output_objects[output++] !=
                        operand->object_id) {
                    return 0;
                }
            }
        }
    }
    for (i = 0u; i < instr->aux->u.asm_body.output_object_count; i++) {
        size_t j;
        for (j = 0u; j < i; j++) {
            if (instr->aux->u.asm_body.output_objects[i] ==
                instr->aux->u.asm_body.output_objects[j]) {
                return 0;
            }
        }
    }
    for (i = 0u; i < instr->aux->u.asm_body.clobber_count; i++) {
        const TcAsmClobber *clobber = &instr->aux->u.asm_body.clobbers[i];
        int is_cc;
        size_t j;
        if (clobber->name == NULL || clobber->name[0] == '\0') {
            return 0;
        }
        is_cc = strcmp(clobber->name, "cc") == 0;
        if ((instr->aux->u.asm_body.target == TC_ASM_RISCV32 && is_cc) ||
            (is_cc && clobber->reg_id != UINT32_MAX) ||
            (!is_cc && clobber->reg_id == UINT32_MAX)) {
            return 0;
        }
        if (clobber->reg_id !=
            asm_expected_clobber_reg(instr->aux->u.asm_body.target,
                                     clobber->name)) {
            return 0;
        }
        for (j = 0u; j < i; j++) {
            if (strcmp(clobber->name,
                       instr->aux->u.asm_body.clobbers[j].name) == 0) {
                return 0;
            }
        }
    }
    for (i = 0u; i < instr->aux->u.asm_body.label_count; i++) {
        const TcAsmLabel *label = &instr->aux->u.asm_body.labels[i];
        if (label->name == NULL || label->name[0] == '\0' ||
            (label->def_line != UINT32_MAX &&
             (label->def_line == 0u ||
              label->def_line > instr->aux->u.asm_body.line_count)) ||
            (label->first_ref_line != UINT32_MAX &&
             (label->first_ref_line == 0u ||
              label->first_ref_line > instr->aux->u.asm_body.line_count))) {
            return 0;
        }
    }
    if (instr->aux->u.asm_body.label_count <= 16u) {
        for (i = 0u; i < instr->aux->u.asm_body.label_count; i++) {
            size_t j;
            for (j = 0u; j < i; j++) {
                const TcAsmLabel *prior =
                    &instr->aux->u.asm_body.labels[j];
                if (strcmp(prior->name,
                           instr->aux->u.asm_body.labels[i].name) == 0 ||
                    prior->symbol_suffix ==
                        instr->aux->u.asm_body.labels[i].symbol_suffix) {
                    return 0;
                }
            }
        }
    }
    {
        size_t offset = 0u;
        for (i = 0u; i < instr->aux->u.asm_body.line_count; i++) {
            const TcAsmLineSpan *line = &instr->aux->u.asm_body.line_spans[i];
            if (line->span.file == NULL || line->span.line == 0u ||
                line->span.column == 0u || line->text_offset != offset) {
                return 0;
            }
            while (offset < instr->aux->u.asm_body.text_size &&
                   instr->aux->u.asm_body.text[offset] != '\n') {
                offset++;
            }
            if (offset < instr->aux->u.asm_body.text_size) {
                offset++;
            }
        }
        if (offset != instr->aux->u.asm_body.text_size) {
            return 0;
        }
    }
    return 1;
}

int tc_instr_validate(const TcInstr *instr) {
    return tc_instr_validate_word_size(instr, 64u);
}
