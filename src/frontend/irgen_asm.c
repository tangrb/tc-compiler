/* TC 0.0.46 IR finalization support module: irgen_asm.c. */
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


int lower_asm(UnitBuild *u, const TcParseInstr *instr,
                     const TcOperand *implicit_dst, TcInstr *out) {
    const TcParseAsm *parse = instr->asm_body;
    TcInstrAux *aux;
    TcAsmOperand implicit;
    TcAsmTarget target;
    int has_implicit;
    size_t output_count = 0u;
    size_t i;
    if (parse == NULL || !tc_asm_target_parse(parse->selector, &target)) {
        return 0;
    }
    aux = (TcInstrAux *)ir_alloc(u->an, sizeof(TcInstrAux));
    aux->u.asm_body.target = target;
    has_implicit = implicit_dst != NULL ||
                   (!instr->dst_discard && instr->dst_base != NULL);
    if (has_implicit &&
        !lower_asm_implicit_output(u, instr, implicit_dst, &implicit)) {
        return 0;
    }
    aux->kind = TC_INSTR_AUX_ASM;
    aux->u.asm_body.flags = parse->flags;
    aux->u.asm_body.text_size = parse->text_size;
    {
        char *text = (char *)ir_alloc(u->an, parse->text_size + 1u);
        if (parse->text_size != 0u) {
            memcpy(text, parse->text, parse->text_size);
#ifdef TC_FRONTEND_MEMORY_STATS
            tc_mem_stats_copy(parse->text_size);
#endif
        }
        text[parse->text_size] = '\0';
        aux->u.asm_body.text = text;
    }
    aux->u.asm_body.operand_count = parse->operand_count + (has_implicit ? 1u : 0u);
    aux->u.asm_body.operands = (TcAsmOperand *)ir_alloc(
        u->an, (aux->u.asm_body.operand_count == 0u
                    ? 1u
                    : aux->u.asm_body.operand_count) *
                   sizeof(TcAsmOperand));
    if (has_implicit) {
        aux->u.asm_body.operands[0] = implicit;
    }
    for (i = 0u; i < parse->operand_count; i++) {
        if (!lower_asm_operand(u, &parse->operands[i],
                               &aux->u.asm_body.operands[i + (has_implicit ? 1u : 0u)])) {
            return 0;
        }
    }
    for (i = 0u; i < aux->u.asm_body.operand_count; i++) {
        if (aux->u.asm_body.operands[i].dir == TC_ASM_OPERAND_OUTPUT ||
            aux->u.asm_body.operands[i].dir == TC_ASM_OPERAND_INOUT) {
            output_count++;
        }
    }
    aux->u.asm_body.output_object_count = output_count;
    aux->u.asm_body.output_objects = (uint32_t *)ir_alloc(
        u->an, (output_count == 0u ? 1u : output_count) * sizeof(uint32_t));
    output_count = 0u;
    for (i = 0u; i < aux->u.asm_body.operand_count; i++) {
        if (aux->u.asm_body.operands[i].dir == TC_ASM_OPERAND_OUTPUT ||
            aux->u.asm_body.operands[i].dir == TC_ASM_OPERAND_INOUT) {
            aux->u.asm_body.output_objects[output_count++] =
                aux->u.asm_body.operands[i].object_id;
        }
    }
    aux->u.asm_body.clobber_count = parse->clobber_count;
    aux->u.asm_body.clobbers = (TcAsmClobber *)ir_alloc(
        u->an, (parse->clobber_count == 0u ? 1u : parse->clobber_count) *
                   sizeof(TcAsmClobber));
    for (i = 0u; i < parse->clobber_count; i++) {
        aux->u.asm_body.clobbers[i].name = ir_strdup(u->an, parse->clobbers[i].name);
        aux->u.asm_body.clobbers[i].reg_id =
            asm_clobber_reg_id(aux->u.asm_body.target,
                               aux->u.asm_body.clobbers[i].name);
        aux->u.asm_body.clobbers[i].span = parse->clobbers[i].span;
    }
    if (!lower_asm_labels(u, parse, &aux->u.asm_body.labels,
                          &aux->u.asm_body.label_count)) {
        return 0;
    }
    aux->u.asm_body.line_count = parse->line_count;
    aux->u.asm_body.line_spans = (TcAsmLineSpan *)ir_alloc(
        u->an, (parse->line_count == 0u ? 1u : parse->line_count) *
                   sizeof(TcAsmLineSpan));
    if (parse->line_count != 0u) {
        memcpy(aux->u.asm_body.line_spans, parse->line_spans,
               parse->line_count * sizeof(TcAsmLineSpan));
#ifdef TC_FRONTEND_MEMORY_STATS
        tc_mem_stats_copy(parse->line_count * sizeof(TcAsmLineSpan));
#endif
    }
    memset(out, 0, sizeof(*out));
    out->op = TC_ASM;
    out->mode = TC_STRICT;
    out->type = tc_type_scalar(u->an->types, TC_TY_VOID);
    out->dst.kind = TC_OP_DISCARD;
    out->span = instr->span;
    out->aux = aux;
    return out->type != NULL;
}

static void intrinsic_const_arg(TcArg *arg, const TcType *type,
                                uint64_t bits) {
    memset(arg, 0, sizeof(*arg));
    arg->value.kind = TC_OP_CONST;
    arg->value.konst.type = type;
    arg->value.konst.bits = bits;
}

static const TcType *intrinsic_unsigned_type(UnitBuild *u,
                                             const TcType *type) {
    switch (type->tag) {
    case TC_TY_BOOL:
    case TC_TY_I8:
    case TC_TY_U8:
        return tc_type_scalar(u->an->types, TC_TY_U8);
    case TC_TY_I16:
    case TC_TY_U16:
        return tc_type_scalar(u->an->types, TC_TY_U16);
    case TC_TY_I32:
    case TC_TY_U32:
    case TC_TY_F32:
        return tc_type_scalar(u->an->types, TC_TY_U32);
    case TC_TY_I64:
    case TC_TY_U64:
    case TC_TY_F64:
        return tc_type_scalar(u->an->types, TC_TY_U64);
    case TC_TY_ISIZE:
    case TC_TY_USIZE:
        return tc_type_scalar(u->an->types, TC_TY_USIZE);
    default:
        return NULL;
    }
}

static int append_intrinsic_conversion(UnitBuild *u, TcOpcode op,
                                       const TcType *type,
                                       const TcOperand *source,
                                       TcSpan span, TcOperand *out) {
    TcInstr instr;
    TcArg *args;
    uint32_t vreg;
    args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
    memset(args, 0, sizeof(*args));
    args[0].value = *source;
    vreg = alloc_vreg(u, type, UINT32_MAX);
    memset(&instr, 0, sizeof(instr));
    instr.op = op;
    instr.mode = TC_STRICT;
    instr.type = type;
    instr.dst.kind = TC_OP_VREG;
    instr.dst.vreg = vreg;
    instr.args = args;
    instr.nargs = 1u;
    instr.span = span;
    append_instr(u, u->cur, &instr);
    memset(out, 0, sizeof(*out));
    out->kind = TC_OP_VREG;
    out->vreg = vreg;
    return 1;
}

static int lower_intrinsic_bits(UnitBuild *u, const TcParseValue *value,
                                const TcType *source_type, TcSpan span,
                                TcOperand *out) {
    TcOperand source;
    const TcType *unsigned_type;
    const TcType *u64;
    unsigned width;
    uint64_t mask;
    if (!lower_operand(u, value, source_type, &source)) {
        return 0;
    }
    width = tc_sem_type_bits(u->an, source_type);
    u64 = tc_type_scalar(u->an->types, TC_TY_U64);
    if (width == 0u || u64 == NULL) {
        return 0;
    }
    if (source.kind == TC_OP_CONST) {
        mask = width >= 64u ? UINT64_MAX
                            : (UINT64_C(1) << width) - 1u;
        memset(out, 0, sizeof(*out));
        out->kind = TC_OP_CONST;
        out->konst.type = u64;
        out->konst.bits = source.konst.bits & mask;
        return 1;
    }
    if (source_type->tag == TC_TY_BOOL) {
        return append_intrinsic_conversion(u, TC_CAST, u64, &source, span,
                                           out);
    }
    unsigned_type = intrinsic_unsigned_type(u, source_type);
    if (unsigned_type == NULL) {
        return 0;
    }
    if (source_type->tag != unsigned_type->tag) {
        if (!append_intrinsic_conversion(u, TC_BITCAST, unsigned_type,
                                         &source, span, &source)) {
            return 0;
        }
    }
    if (unsigned_type->tag == TC_TY_U64) {
        *out = source;
        return 1;
    }
    return append_intrinsic_conversion(u, TC_CAST, u64, &source, span, out);
}

int lower_runtime_intrinsic(UnitBuild *u, const TcParseInstr *instr,
                                   const TcType *source_type,
                                   const TcOperand *dst, TcInstr *out) {
    TcIntrinsicId id;
    TcIntrinsicSignature signature;
    TcInstrAux *aux;
    TcArg *args;
    const TcType *u32;
    if (instr->op == TC_READ) {
        id = source_type->tag == TC_TY_F64
                 ? TC_INTR_RT_IO_READ_F64
                 : (source_type->tag == TC_TY_F32
                        ? TC_INTR_RT_IO_READ_F32
                        : TC_INTR_RT_IO_READ_INT);
    } else if (instr->op == TC_WRITE || instr->op == TC_WRITELN) {
        id = source_type->tag == TC_TY_F64
                 ? TC_INTR_RT_IO_WRITE_F64
                 : (source_type->tag == TC_TY_F32
                        ? TC_INTR_RT_IO_WRITE_F32
                        : TC_INTR_RT_IO_WRITE_INT);
    } else if (instr->op == TC_TRAP) {
        id = TC_INTR_RT_PLATFORM_TRAP;
    } else {
        return 0;
    }
    if (tc_intrinsic_resolve(u->an->types, id, &signature) != TC_IMPL_OK ||
        !signature.available) {
        return 0;
    }
    u32 = tc_type_scalar(u->an->types, TC_TY_U32);
    if (u32 == NULL) {
        return 0;
    }
    aux = (TcInstrAux *)ir_alloc(u->an, sizeof(TcInstrAux));
    args = (TcArg *)ir_alloc(u->an, signature.nparams * sizeof(TcArg));
    if (aux == NULL || args == NULL) {
        return 0;
    }
    memset(aux, 0, sizeof(*aux));
    memset(args, 0, signature.nparams * sizeof(TcArg));
    aux->kind = TC_INSTR_AUX_INTRINSIC;
    aux->u.intrinsic.id = id;
    if (instr->op == TC_READ) {
        intrinsic_const_arg(&args[0], u32, (uint32_t)source_type->tag);
    } else if (instr->op == TC_WRITE || instr->op == TC_WRITELN) {
        intrinsic_const_arg(&args[0], u32, (uint32_t)source_type->tag);
        intrinsic_const_arg(&args[1], u32, instr->op == TC_WRITELN ? 1u : 0u);
        if (!lower_intrinsic_bits(u, tc_parse_arg_value_const(&instr->args[1]), source_type,
                                  instr->span, &args[2].value)) {
            return 0;
        }
    } else {
        const TcType *ptr_u8 = tc_type_ptr_find(u->an->types,
                                                tc_type_scalar(u->an->types,
                                                               TC_TY_U8));
        if (ptr_u8 == NULL) {
            return 0;
        }
        intrinsic_const_arg(&args[0], u32, (uint32_t)TC_EK_TRAP);
        intrinsic_const_arg(&args[1], u32, instr->span.line);
        intrinsic_const_arg(&args[2], u32, instr->span.column);
        intrinsic_const_arg(&args[3], ptr_u8, 0u);
        args[3].name = instr->span.file != NULL ? instr->span.file : "<source>";
    }
    out->op = TC_INTRINSIC;
    out->mode = TC_STRICT;
    out->type = signature.result;
    out->dst = *dst;
    out->args = args;
    out->nargs = signature.nparams;
    out->aux = aux;
    out->span = instr->span;
    return 1;
}

int append_platform_exit(UnitBuild *u, TcSpan span) {
    TcIntrinsicSignature signature;
    TcInstrAux *aux;
    TcArg *args;
    TcInstr instr;
    const TcType *u32;
    if (tc_intrinsic_resolve(u->an->types, TC_INTR_RT_PLATFORM_EXIT,
                             &signature) != TC_IMPL_OK ||
        !signature.available) {
        return 0;
    }
    u32 = tc_type_scalar(u->an->types, TC_TY_U32);
    if (u32 == NULL) {
        return 0;
    }
    aux = (TcInstrAux *)ir_alloc(u->an, sizeof(TcInstrAux));
    args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
    if (aux == NULL || args == NULL) {
        return 0;
    }
    memset(aux, 0, sizeof(*aux));
    memset(&instr, 0, sizeof(instr));
    intrinsic_const_arg(args, u32, 0u);
    aux->kind = TC_INSTR_AUX_INTRINSIC;
    aux->u.intrinsic.id = TC_INTR_RT_PLATFORM_EXIT;
    instr.op = TC_INTRINSIC;
    instr.mode = TC_STRICT;
    instr.type = signature.result;
    instr.dst.kind = TC_OP_DISCARD;
    instr.args = args;
    instr.nargs = 1u;
    instr.aux = aux;
    instr.span = span;
    append_instr(u, u->cur, &instr);
    u->terminated = 1;
    return 1;
}
