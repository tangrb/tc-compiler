#include "backend/common/intrinsic_bits.h"

#include "ir/intrinsic.h"

static int operand_refs_vreg(const TcOperand *operand, uint32_t vreg) {
    if (operand->kind == TC_OP_VREG) {
        return operand->vreg == vreg;
    }
    if (operand->kind == TC_OP_FIELD) {
        return operand->field.base == vreg;
    }
    return 0;
}

static int instr_refs_vreg(const TcInstr *instr, uint32_t vreg) {
    size_t i;
    if (operand_refs_vreg(&instr->dst, vreg)) {
        return 1;
    }
    for (i = 0u; i < instr->nargs; i++) {
        if (operand_refs_vreg(&instr->args[i].value, vreg)) {
            return 1;
        }
    }
    return 0;
}

static size_t vreg_ref_count(const TcUnit *unit, uint32_t vreg) {
    size_t count = 0u;
    size_t block;
    for (block = 0u; block < unit->nblocks; block++) {
        const TcBlock *current = &unit->blocks[block];
        size_t i;
        for (i = 0u; i < current->n; i++) {
            if (instr_refs_vreg(&current->instrs[i], vreg)) {
                count++;
            }
        }
    }
    return count;
}

static const TcType *operand_type(const TcIR *ir, const TcUnit *unit,
                                  const TcOperand *operand) {
    const TcType *type;
    size_t i;
    if (operand->kind == TC_OP_CONST) {
        return operand->konst.type;
    }
    if (operand->kind == TC_OP_VREG) {
        return operand->vreg < unit->nvregs ? unit->vreg_types[operand->vreg]
                                            : NULL;
    }
    if (operand->kind != TC_OP_FIELD || operand->field.base >= unit->nvregs ||
        (operand->field.nfields != 0u && operand->field.fields == NULL)) {
        return NULL;
    }
    type = unit->vreg_types[operand->field.base];
    for (i = 0u; i < operand->field.nfields; i++) {
        const TcStructDef *def;
        const TcField *field;
        if (type == NULL || type->tag != TC_TY_STRUCT ||
            type->struct_.struct_id >= ir->nstructs) {
            return NULL;
        }
        def = &ir->structs[type->struct_.struct_id];
        if (operand->field.fields[i] >= def->nfields) {
            return NULL;
        }
        field = &def->fields[operand->field.fields[i]];
        type = field->type;
    }
    return type;
}

static int is_write_intrinsic(const TcInstr *instr) {
    if (instr->op != TC_INTRINSIC || instr->aux == NULL ||
        instr->aux->kind != TC_INSTR_AUX_INTRINSIC) {
        return 0;
    }
    return instr->aux->u.intrinsic.id == TC_INTR_RT_IO_WRITE_INT ||
           instr->aux->u.intrinsic.id == TC_INTR_RT_IO_WRITE_F32 ||
           instr->aux->u.intrinsic.id == TC_INTR_RT_IO_WRITE_F64;
}

int tc_be_intrinsic_bits_fold_at(const TcIR *ir, const TcUnit *unit,
                                 unsigned word_size, size_t block,
                                 size_t index, const TcOperand **source) {
    const TcBlock *current;
    const TcInstr *conversion;
    const TcInstr *write;
    const TcType *source_type;
    const TcType *tag_type;
    unsigned source_width;
    unsigned target_width;
    if (ir == NULL || unit == NULL || block >= unit->nblocks) {
        return 0;
    }
    current = &unit->blocks[block];
    if (index >= current->n || current->n - index < 2u) {
        return 0;
    }
    conversion = &current->instrs[index];
    write = &current->instrs[index + 1u];
    if (conversion->op != TC_BITCAST || conversion->nargs != 1u ||
        conversion->dst.kind != TC_OP_VREG || !is_write_intrinsic(write) ||
        write->nargs != 3u || write->args[2].value.kind != TC_OP_VREG ||
        write->args[2].value.vreg != conversion->dst.vreg ||
        conversion->span.file != write->span.file ||
        conversion->span.line != write->span.line ||
        conversion->span.column != write->span.column) {
        return 0;
    }
    source_type = operand_type(ir, unit, &conversion->args[0].value);
    if (source_type == NULL || conversion->type == NULL ||
        conversion->type->tag != TC_TY_U64 ||
        source_type->tag == TC_TY_BOOL || conversion->type->tag == TC_TY_BOOL ||
        write->args[0].value.kind != TC_OP_CONST ||
        write->args[0].value.konst.type == NULL ||
        write->args[0].value.konst.type->tag != TC_TY_U32 ||
        !tc_intrinsic_tag_valid(write->aux->u.intrinsic.id,
                                (uint32_t)write->args[0].value.konst.bits)) {
        return 0;
    }
    tag_type = tc_type_scalar(ir->types,
                              (TcTypeTag)write->args[0].value.konst.bits);
    if (tag_type != source_type) {
        return 0;
    }
    source_width = tc_type_bits(source_type, word_size);
    target_width = tc_type_bits(conversion->type, word_size);
    if (source_width == 0u || source_width != target_width ||
        vreg_ref_count(unit, conversion->dst.vreg) != 2u) {
        return 0;
    }
    if (source != NULL) {
        *source = &conversion->args[0].value;
    }
    return 1;
}

int tc_be_intrinsic_bits_folded_source(const TcIR *ir, const TcUnit *unit,
                                       unsigned word_size,
                                       const TcInstr *write,
                                       const TcOperand **source) {
    size_t block;
    if (ir == NULL || unit == NULL || write == NULL) {
        return 0;
    }
    for (block = 0u; block < unit->nblocks; block++) {
        const TcBlock *current = &unit->blocks[block];
        size_t i;
        for (i = 0u; i < current->n; i++) {
            if (&current->instrs[i] != write) {
                continue;
            }
            if (i == 0u) {
                return 0;
            }
            return tc_be_intrinsic_bits_fold_at(ir, unit, word_size, block,
                                                i - 1u, source);
        }
    }
    return 0;
}
