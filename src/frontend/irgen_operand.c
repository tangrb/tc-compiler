/* TC 0.0.46 IR finalization support module: irgen_operand.c. */
#include "frontend/irgen_internal.h"

#include <limits.h>
#include <stdlib.h>
#include <string.h>

#include "base/checked.h"
#include "frontend/ct.h"
#include "frontend/mem_stats.h"
#include "frontend/name_hash.h"
#include "frontend/name_index.h"
#include "frontend/perf_stats.h"
#include "ir/intrinsic.h"
#include "runtime/trap.h"


/* Source type of a cast/trunc/bitcast literal operand (standard §6.6.3). */
static const TcType *source_literal_type(UnitBuild *u, const TcParseInstr *instr,
                                         const TcParseValue *v,
                                         const TcType *target) {
    unsigned width = tc_sem_type_bits(u->an, target);
    if (v->kind == TC_PVAL_INT) {
        TcTypeTag tag;
        if (instr->op == TC_BITCAST) {
            switch (width) {
            case 8:
                tag = v->int_unsigned_suffix ? TC_TY_U8 : TC_TY_I8;
                break;
            case 16:
                tag = v->int_unsigned_suffix ? TC_TY_U16 : TC_TY_I16;
                break;
            case 32:
                tag = v->int_unsigned_suffix ? TC_TY_U32 : TC_TY_I32;
                break;
            default:
                tag = v->int_unsigned_suffix ? TC_TY_U64 : TC_TY_I64;
                break;
            }
        } else {
            tag = v->int_unsigned_suffix ? TC_TY_U64 : TC_TY_I64;
        }
        return tc_type_scalar(u->an->types, tag);
    }
    if (v->kind == TC_PVAL_FLOAT) {
        return tc_type_scalar(u->an->types,
                              v->float_width == 32 ? TC_TY_F32 : TC_TY_F64);
    }
    if (v->kind == TC_PVAL_BOOL) {
        return tc_type_scalar(u->an->types, TC_TY_BOOL);
    }
    if (v->kind == TC_PVAL_INF || v->kind == TC_PVAL_NAN) {
        return tc_type_scalar(u->an->types,
                              width == 32 ? TC_TY_F32 : TC_TY_F64);
    }
    return NULL;
}

int lower_source_operand(UnitBuild *u, const TcParseInstr *instr,
                                const TcType *target, TcOperand *out) {
    const TcParseValue *v;
    const TcType *source;
    if (instr->nargs < 2 || instr->args[1].kind != TC_PARG_VALUE) {
        return 0;
    }
    v = tc_parse_arg_value_const(&instr->args[1]);
    if (v->kind == TC_PVAL_NAME) {
        return lower_operand(u, v, NULL, out);
    }
    source = source_literal_type(u, instr, v, target);
    if (source == NULL) {
        return 0;
    }
    memset(out, 0, sizeof(*out));
    out->kind = TC_OP_CONST;
    out->konst.bits = literal_bits(v, tc_sem_type_bits(u->an, source));
    out->konst.type = source;
    return 1;
}

static uint32_t asm_output_object(UnitBuild *u, const IrRef *ref) {
    TcObject current;
    const TcType *type;
    size_t i;
    if (ref->base_vreg >= u->nvregs) {
        return TC_ASM_NO_OBJECT;
    }
    if (u->vreg_objects[ref->base_vreg] >= u->b->nobjects) {
        return TC_ASM_NO_OBJECT;
    }
    current = u->b->objects[u->vreg_objects[ref->base_vreg]];
    type = u->vreg_types[ref->base_vreg];
    for (i = 0u; i < ref->nfields; i++) {
        TcStructDef *def = tc_sem_struct_for_type(u->an, type);
        const TcField *field;
        TcObject child;
        uint64_t size;
        int ok = 0;
        size_t j;
        uint32_t child_id = TC_ASM_NO_OBJECT;
        if (def == NULL || ref->fields[i] >= def->nfields) {
            return TC_ASM_NO_OBJECT;
        }
        field = &def->fields[ref->fields[i]];
        if (field->offset > UINT64_MAX - current.offset) {
            return TC_ASM_NO_OBJECT;
        }
        size = tc_sem_type_size(u->an, field->type, &ok);
        if (!ok) {
            return TC_ASM_NO_OBJECT;
        }
        for (j = 0u; j < u->b->nobjects; j++) {
            TcObject *candidate = &u->b->objects[j];
            if (candidate->parent == current.id &&
                candidate->offset == current.offset + field->offset &&
                candidate->size == size && candidate->type == field->type) {
                child_id = candidate->id;
                break;
            }
        }
        if (child_id == TC_ASM_NO_OBJECT) {
            memset(&child, 0, sizeof(child));
            child.module = current.module;
            child.region = current.region;
            child.offset = current.offset + field->offset;
            child.size = size;
            child.type = field->type;
            child.lifetime = current.lifetime;
            child.writable = current.writable;
            child.parent = current.id;
            child_id = add_object(u->b, child);
        }
        current = u->b->objects[child_id];
        type = field->type;
    }
    return current.id;
}

int lower_asm_operand(UnitBuild *u, const TcParseAsmOperand *parse,
                             TcAsmOperand *out) {
    IrRef ref;
    memset(out, 0, sizeof(*out));
    out->cls = parse->cls;
    out->dir = parse->dir;
    out->span = parse->value.span;
    out->object_id = TC_ASM_NO_OBJECT;
    if (parse->dir == TC_ASM_OPERAND_OUTPUT ||
        parse->dir == TC_ASM_OPERAND_INOUT) {
        if (parse->value.kind != TC_PVAL_NAME ||
            !lower_resolve(u, &parse->value, &ref) ||
            (ref.kind != IR_REF_LOCAL_VAR && ref.kind != IR_REF_STATIC)) {
            return 0;
        }
        out->type = ref.type;
        out->object_id = asm_output_object(u, &ref);
        if (out->object_id == TC_ASM_NO_OBJECT) {
            return 0;
        }
        if (parse->dir == TC_ASM_OPERAND_INOUT) {
            if (!lower_operand(u, &parse->value, ref.type, &out->src)) {
                return 0;
            }
        } else {
            out->src.kind = TC_OP_DISCARD;
        }
        return 1;
    }
    if (parse->cls == TC_ASM_OPERAND_IMM) {
        if (parse->value.kind == TC_PVAL_INT) {
            out->imm_type = tc_type_scalar(
                u->an->types, parse->value.int_unsigned_suffix ? TC_TY_U64
                                                              : TC_TY_I64);
            out->imm_value = literal_bits(&parse->value, 64u);
            out->src.kind = TC_OP_DISCARD;
            return out->imm_type != NULL;
        }
        if (parse->value.kind == TC_PVAL_NAME &&
            lower_resolve(u, &parse->value, &ref) &&
            (ref.kind == IR_REF_CONST || ref.kind == IR_REF_LOCAL_CONST) &&
            ref.ct != NULL && ref.ct->kind == TC_CT_SCALAR &&
            tc_type_is_integer(ref.ct->type)) {
            out->imm_type = ref.ct->type;
            out->imm_value = canonical_imm_bits(u->an, ref.ct->type,
                                                 ref.ct->bits);
            out->src.kind = TC_OP_DISCARD;
            return 1;
        }
        return 0;
    }
    if (parse->value.kind == TC_PVAL_NAME) {
        if (!lower_resolve(u, &parse->value, &ref) || ref.kind == IR_REF_FUNC) {
            return 0;
        }
        out->type = ref.type;
        return lower_operand(u, &parse->value, ref.type, &out->src);
    }
    if (parse->value.kind == TC_PVAL_INT) {
        out->type = tc_type_scalar(
            u->an->types, parse->value.int_unsigned_suffix ? TC_TY_U64
                                                          : TC_TY_I64);
        return out->type != NULL &&
               lower_operand(u, &parse->value, out->type, &out->src);
    }
    return 0;
}

int lower_asm_implicit_output(UnitBuild *u, const TcParseInstr *instr,
                                     const TcOperand *implicit_dst,
                                     TcAsmOperand *out) {
    IrRef ref;
    memset(out, 0, sizeof(*out));
    out->cls = TC_ASM_OPERAND_REG;
    out->dir = TC_ASM_OPERAND_OUTPUT;
    out->src.kind = TC_OP_DISCARD;
    out->span = instr->span;
    if (implicit_dst != NULL) {
        if (implicit_dst->kind != TC_OP_VREG ||
            implicit_dst->vreg >= u->nvregs) {
            return 0;
        }
        out->type = u->vreg_types[implicit_dst->vreg];
        out->object_id = u->vreg_objects[implicit_dst->vreg];
        return out->type != NULL && out->object_id != TC_ASM_NO_OBJECT;
    }
    if (instr->dst_discard || instr->dst_base == NULL) {
        return 0;
    }
    {
        TcParseValue value;
        memset(&value, 0, sizeof(value));
        value.kind = TC_PVAL_NAME;
        value.base = instr->dst_base;
        value.base_span = instr->dst_base_span;
        value.fields = instr->dst_fields;
        value.field_spans = instr->dst_field_spans;
        value.nfields = instr->dst_nfields;
        if (!lower_resolve(u, &value, &ref) ||
            (ref.kind != IR_REF_LOCAL_VAR && ref.kind != IR_REF_STATIC)) {
            return 0;
        }
    }
    out->type = ref.type;
    out->object_id = asm_output_object(u, &ref);
    out->span = instr->dst_base_span;
    return out->type != NULL && out->object_id != TC_ASM_NO_OBJECT;
}

static int irgen_ident_start(uint8_t c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
}

static int irgen_ident_char(uint8_t c) {
    return irgen_ident_start(c) || (c >= '0' && c <= '9') || c == '_';
}

uint32_t asm_clobber_reg_id(TcAsmTarget target, const char *name) {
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

static size_t asm_line_end(const TcParseAsm *body, size_t index) {
    size_t start = body->line_spans[index].text_offset;
    size_t end = index + 1u < body->line_count
                     ? body->line_spans[index + 1u].text_offset
                     : body->text_size;
    if (end > start && body->text[end - 1u] == '\n') {
        end--;
    }
    return end;
}

static int asm_managed_def(const TcParseAsm *body, size_t offset, size_t end,
                           size_t *after, size_t *ident_offset,
                           size_t *ident_len) {
    size_t p;
    if (offset + 3u > end || body->text[offset] != '@' ||
        body->text[offset + 1u] != '@' ||
        !irgen_ident_start((uint8_t)body->text[offset + 2u])) {
        return 0;
    }
    p = offset + 2u;
    *ident_offset = p;
    while (p < end && irgen_ident_char((uint8_t)body->text[p])) {
        p++;
    }
    *ident_len = p - *ident_offset;
    if (p >= end || body->text[p] != ':') {
        return 0;
    }
    *after = p + 1u;
    return 1;
}

static size_t asm_label_hash(const char *text, size_t length) {
    uint64_t hash = UINT64_C(1469598103934665603);
    size_t i;
    for (i = 0u; i < length; i++) {
        hash ^= (uint8_t)text[i];
        hash *= UINT64_C(1099511628211);
    }
    return (size_t)hash;
}

static int asm_offset_defined(const size_t *offsets, size_t count,
                              size_t offset) {
    size_t low = 0u;
    size_t high = count;
    while (low < high) {
        size_t middle = low + (high - low) / 2u;
        if (offsets[middle] == offset) {
            return 1;
        }
        if (offsets[middle] < offset) {
            low = middle + 1u;
        } else {
            high = middle;
        }
    }
    return 0;
}

int lower_asm_labels(UnitBuild *u, const TcParseAsm *body,
                            TcAsmLabel **out, size_t *out_count) {
    size_t count = 0u;
    size_t index = 0u;
    size_t i;
    size_t slot_capacity = 1u;
    size_t *definition_offsets;
    size_t *name_slots;
    TcAsmLabel *labels = NULL;
    *out = NULL;
    *out_count = 0u;
    for (i = 0u; i < body->line_count; i++) {
        size_t start = body->line_spans[i].text_offset;
        size_t end = asm_line_end(body, i);
        size_t p = start;
        while (p < end && (body->text[p] == ' ' || body->text[p] == '\t')) {
            p++;
        }
        for (;;) {
            size_t after;
            size_t ident_offset;
            size_t ident_len;
            if (!asm_managed_def(body, p, end, &after, &ident_offset,
                                 &ident_len)) {
                break;
            }
            count++;
            p = after;
            while (p < end && (body->text[p] == ' ' || body->text[p] == '\t')) {
                p++;
            }
        }
    }
    if (count == 0u) {
        return 1;
    }
    while (slot_capacity < count * 2u) {
        slot_capacity *= 2u;
    }
    labels = (TcAsmLabel *)ir_alloc(u->an, count * sizeof(TcAsmLabel));
    definition_offsets = (size_t *)ir_alloc(u->an, count * sizeof(size_t));
    name_slots = (size_t *)ir_alloc(u->an, slot_capacity * sizeof(size_t));
    for (i = 0u; i < body->line_count; i++) {
        size_t start = body->line_spans[i].text_offset;
        size_t end = asm_line_end(body, i);
        size_t p = start;
        while (p < end && (body->text[p] == ' ' || body->text[p] == '\t')) {
            p++;
        }
        for (;;) {
            size_t after;
            size_t ident_offset;
            size_t ident_len;
            size_t slot;
            if (!asm_managed_def(body, p, end, &after, &ident_offset,
                                 &ident_len)) {
                break;
            }
            labels[index].name = ir_strndup(u->an, body->text + ident_offset,
                                            ident_len);
            labels[index].symbol_suffix = ++u->next_asm_label_suffix;
            labels[index].def_line = (uint32_t)i + 1u;
            labels[index].first_ref_line = UINT32_MAX;
            definition_offsets[index] = ident_offset - 2u;
            slot = asm_label_hash(labels[index].name, ident_len) &
                   (slot_capacity - 1u);
            while (name_slots[slot] != 0u) {
                size_t prior = name_slots[slot] - 1u;
                if (strlen(labels[prior].name) == ident_len &&
                    memcmp(labels[prior].name, labels[index].name, ident_len) == 0) {
                    return 0;
                }
                slot = (slot + 1u) & (slot_capacity - 1u);
            }
            name_slots[slot] = index + 1u;
            index++;
            p = after;
            while (p < end && (body->text[p] == ' ' || body->text[p] == '\t')) {
                p++;
            }
        }
    }
    {
        size_t reference_line = 0u;
        for (i = 0u; i + 1u < body->text_size; i++) {
            size_t ident;
            size_t end;
            size_t slot;
            size_t label_index;
            int found = 0;
            if (body->text[i] != '@' || body->text[i + 1u] != '@') {
                continue;
            }
            if (asm_offset_defined(definition_offsets, index, i)) {
                i++;
                continue;
            }
            ident = i + 2u;
            if (ident >= body->text_size ||
                !irgen_ident_start((uint8_t)body->text[ident])) {
                return 0;
            }
            end = ident + 1u;
            while (end < body->text_size &&
                   irgen_ident_char((uint8_t)body->text[end])) {
                end++;
            }
            slot = asm_label_hash(body->text + ident, end - ident) &
                   (slot_capacity - 1u);
            while (name_slots[slot] != 0u) {
                label_index = name_slots[slot] - 1u;
                if (strlen(labels[label_index].name) == end - ident &&
                    memcmp(labels[label_index].name, body->text + ident,
                           end - ident) == 0) {
                    found = 1;
                    break;
                }
                slot = (slot + 1u) & (slot_capacity - 1u);
            }
            if (!found) {
                return 0;
            }
            if (labels[label_index].first_ref_line == UINT32_MAX) {
                while (reference_line + 1u < body->line_count &&
                       i >= body->line_spans[reference_line + 1u].text_offset) {
                    reference_line++;
                }
                labels[label_index].first_ref_line = (uint32_t)reference_line + 1u;
            }
            i++;
        }
    }
    *out = labels;
    *out_count = index;
    return 1;
}
