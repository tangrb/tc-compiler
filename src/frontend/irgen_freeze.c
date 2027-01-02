/* TC 0.0.46 IR finalization support module: irgen_freeze.c. */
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



/* ------------------------------------------------------------------------- */
/* Final IR validation.                                                      */
/* ------------------------------------------------------------------------- */

static int object_prefix(const TcIR *ir, uint32_t parent, uint32_t child) {
    size_t steps = 0u;
    while (child != TC_OBJECT_NO_PARENT) {
        if (child >= ir->nobjects || steps++ >= ir->nobjects) {
            return 0;
        }
        if (parent == child) {
            return 1;
        }
        child = ir->objects[child].parent;
    }
    return 0;
}

static const TcType *irgen_operand_type(const TcIR *ir, const TcUnit *unit,
                                       const TcOperand *operand) {
    const TcType *type;
    size_t i;
    if (operand == NULL || unit == NULL) {
        return NULL;
    }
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

static int validate_intrinsic_types(const TcIR *ir, const TcUnit *unit,
                                    const TcInstr *instr) {
    TcIntrinsicId id;
    const TcType *type;
    if (instr->op != TC_INTRINSIC) {
        return 1;
    }
    id = instr->aux->u.intrinsic.id;
    if (id == TC_INTR_RT_IO_READ_INT || id == TC_INTR_RT_IO_READ_F32 ||
        id == TC_INTR_RT_IO_READ_F64) {
        type = tc_type_scalar(ir->types,
                              (TcTypeTag)instr->args[0].value.konst.bits);
        return type != NULL &&
               (instr->dst.kind == TC_OP_DISCARD ||
                irgen_operand_type(ir, unit, &instr->dst) == type);
    }
    if (id == TC_INTR_RT_IO_WRITE_INT || id == TC_INTR_RT_IO_WRITE_F32 ||
        id == TC_INTR_RT_IO_WRITE_F64) {
        uint32_t tag;
        type = tc_type_scalar(ir->types, TC_TY_U64);
        if (type == NULL ||
            irgen_operand_type(ir, unit, &instr->args[2].value) != type) {
            return 0;
        }
        tag = (uint32_t)instr->args[0].value.konst.bits;
        return instr->args[2].value.kind != TC_OP_CONST ||
               tc_intrinsic_bits_valid(id, tag,
                                       instr->args[2].value.konst.bits,
                                       ir->profile->addr_width);
    }
    return 1;
}

static int asm_target_matches_profile(const TcIR *ir, TcAsmTarget target) {
    const char *name = ir->profile->target->name;
    if (target == TC_ASM_AARCH64) {
        return strstr(name, "aarch64") != NULL;
    }
    if (target == TC_ASM_ARM32) {
        return strstr(name, "arm32") != NULL;
    }
    return strstr(name, "riscv32") != NULL;
}

static void *freeze_alloc(TcAnalysis *an, size_t size) {
    void *p = tc_arena_alloc0(&an->ir_arena, size == 0 ? 1u : size);
    if (p == NULL) {
        an->impl = TC_IMPL_OOM;
        longjmp(an->env, 1);
    }
    return p;
}

static void *freeze_object(TcAnalysis *an, size_t size) {
    void *p = freeze_alloc(an, size);
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_copy(size);
#endif
    return p;
}

static void *freeze_array(TcAnalysis *an, size_t count, size_t element) {
    size_t bytes;
    if (element != 0u && count > SIZE_MAX / element) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    bytes = count * element;
    {
        void *p = freeze_alloc(an, bytes);
#ifdef TC_FRONTEND_MEMORY_STATS
        if (bytes != 0u) {
            tc_mem_stats_copy(bytes);
        }
#endif
        return p;
    }
}

static char *freeze_strdup(TcAnalysis *an, const char *text) {
    size_t size;
    char *copy;
    if (text == NULL) {
        return NULL;
    }
    size = strlen(text) + 1u;
    copy = (char *)freeze_alloc(an, size);
    memcpy(copy, text, size);
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_copy(size);
#endif
    return copy;
}

static TcSpan freeze_span(TcAnalysis *an, TcSpan span) {
    size_t i;
    if (span.file == NULL) {
        return span;
    }
    for (i = 0u; i < an->freeze_file_count; i++) {
        if (an->freeze_file_keys[i] == span.file) {
            span.file = an->freeze_file_values[i];
            return span;
        }
    }
    if (an->freeze_file_count == an->freeze_file_cap) {
        size_t cap = an->freeze_file_cap == 0 ? 8u : an->freeze_file_cap * 2u;
        const char **keys;
        const char **values;
        if (cap < an->freeze_file_cap || cap > SIZE_MAX / sizeof(*keys) ||
            cap > SIZE_MAX / sizeof(*values)) {
            an->impl = TC_IMPL_INTERNAL;
            longjmp(an->env, 1);
        }
        keys = (const char **)ir_alloc(an, cap * sizeof(*keys));
        values = (const char **)ir_alloc(an, cap * sizeof(*values));
        if (an->freeze_file_count != 0u) {
            memcpy(keys, an->freeze_file_keys,
                   an->freeze_file_count * sizeof(*keys));
            memcpy(values, an->freeze_file_values,
                   an->freeze_file_count * sizeof(*values));
#ifdef TC_FRONTEND_MEMORY_STATS
            tc_mem_stats_copy(an->freeze_file_count *
                              (sizeof(*keys) + sizeof(*values)));
#endif
        }
        an->freeze_file_keys = keys;
        an->freeze_file_values = values;
        an->freeze_file_cap = cap;
    }
    an->freeze_file_keys[an->freeze_file_count] = span.file;
    an->freeze_file_values[an->freeze_file_count] =
        freeze_strdup(an, span.file);
    span.file = an->freeze_file_values[an->freeze_file_count++];
    return span;
}

static const TcInitImage *freeze_image(TcAnalysis *an,
                                       const TcInitImage *source) {
    TcInitImage *image;
    uint8_t *bytes;
    if (source == NULL) {
        return NULL;
    }
    image = (TcInitImage *)freeze_object(an, sizeof(TcInitImage));
    bytes = (uint8_t *)freeze_alloc(an, source->size);
    if (source->size != 0u) {
        memcpy(bytes, source->bytes, source->size);
#ifdef TC_FRONTEND_MEMORY_STATS
        tc_mem_stats_copy(source->size);
#endif
    }
    image->bytes = bytes;
    image->size = source->size;
    return image;
}

static const TcInstrAux *freeze_aux(TcAnalysis *an, const TcInstrAux *source) {
    TcInstrAux *copy;
    size_t i;
    if (source == NULL) {
        return NULL;
    }
    copy = (TcInstrAux *)freeze_object(an, sizeof(TcInstrAux));
    copy->kind = source->kind;
    if (source->kind == TC_INSTR_AUX_INTRINSIC) {
        copy->u.intrinsic.id = source->u.intrinsic.id;
        return copy;
    }
    copy->u.asm_body.target = source->u.asm_body.target;
    copy->u.asm_body.flags = source->u.asm_body.flags;
    copy->u.asm_body.text = freeze_strdup(an, source->u.asm_body.text);
    copy->u.asm_body.text_size = source->u.asm_body.text_size;
    copy->u.asm_body.operand_count = source->u.asm_body.operand_count;
    copy->u.asm_body.operands = (TcAsmOperand *)freeze_array(
        an, source->u.asm_body.operand_count, sizeof(TcAsmOperand));
    for (i = 0; i < source->u.asm_body.operand_count; i++) {
        copy->u.asm_body.operands[i] = source->u.asm_body.operands[i];
        copy->u.asm_body.operands[i].src =
            freeze_operand(an, source->u.asm_body.operands[i].src);
        copy->u.asm_body.operands[i].span =
            freeze_span(an, source->u.asm_body.operands[i].span);
    }
    copy->u.asm_body.output_object_count =
        source->u.asm_body.output_object_count;
    copy->u.asm_body.output_objects = (uint32_t *)freeze_array(
        an, source->u.asm_body.output_object_count, sizeof(uint32_t));
    if (source->u.asm_body.output_object_count != 0u) {
        memcpy(copy->u.asm_body.output_objects,
               source->u.asm_body.output_objects,
               source->u.asm_body.output_object_count * sizeof(uint32_t));
    }
    copy->u.asm_body.clobber_count = source->u.asm_body.clobber_count;
    copy->u.asm_body.clobbers = (TcAsmClobber *)freeze_array(
        an, source->u.asm_body.clobber_count, sizeof(TcAsmClobber));
    for (i = 0; i < source->u.asm_body.clobber_count; i++) {
        copy->u.asm_body.clobbers[i] = source->u.asm_body.clobbers[i];
        copy->u.asm_body.clobbers[i].name =
            freeze_strdup(an, source->u.asm_body.clobbers[i].name);
        copy->u.asm_body.clobbers[i].span =
            freeze_span(an, source->u.asm_body.clobbers[i].span);
    }
    copy->u.asm_body.label_count = source->u.asm_body.label_count;
    copy->u.asm_body.labels = (TcAsmLabel *)freeze_array(
        an, source->u.asm_body.label_count, sizeof(TcAsmLabel));
    for (i = 0; i < source->u.asm_body.label_count; i++) {
        copy->u.asm_body.labels[i] = source->u.asm_body.labels[i];
        copy->u.asm_body.labels[i].name =
            freeze_strdup(an, source->u.asm_body.labels[i].name);
    }
    copy->u.asm_body.line_count = source->u.asm_body.line_count;
    copy->u.asm_body.line_spans = (TcAsmLineSpan *)freeze_array(
        an, source->u.asm_body.line_count, sizeof(TcAsmLineSpan));
    for (i = 0; i < source->u.asm_body.line_count; i++) {
        copy->u.asm_body.line_spans[i] = source->u.asm_body.line_spans[i];
        copy->u.asm_body.line_spans[i].span =
            freeze_span(an, source->u.asm_body.line_spans[i].span);
    }
    return copy;
}

TcOperand freeze_operand(TcAnalysis *an, TcOperand source) {
    TcOperand copy = source;
    if (source.kind == TC_OP_FIELD) {
        copy.field.fields = (uint32_t *)freeze_array(
            an, source.field.nfields, sizeof(uint32_t));
        if (source.field.nfields != 0u) {
            memcpy(copy.field.fields, source.field.fields,
                   source.field.nfields * sizeof(uint32_t));
        }
    }
    return copy;
}

static TcInstr *freeze_instrs(TcAnalysis *an, const TcInstr *source,
                              size_t count) {
    TcInstr *copy;
    size_t i;
    copy = (TcInstr *)freeze_array(an, count, sizeof(TcInstr));
    for (i = 0; i < count; i++) {
        size_t j;
        copy[i] = source[i];
        copy[i].span = freeze_span(an, source[i].span);
        copy[i].dst = freeze_operand(an, source[i].dst);
        copy[i].args = (TcArg *)freeze_array(an, source[i].nargs, sizeof(TcArg));
        for (j = 0; j < source[i].nargs; j++) {
            copy[i].args[j] = source[i].args[j];
            copy[i].args[j].name = freeze_strdup(an, source[i].args[j].name);
            copy[i].args[j].value = freeze_operand(an, source[i].args[j].value);
        }
        copy[i].switch_targets = (uint32_t *)freeze_array(
            an, source[i].ntargets, sizeof(uint32_t));
        if (source[i].ntargets != 0u) {
            memcpy(copy[i].switch_targets, source[i].switch_targets,
                   source[i].ntargets * sizeof(uint32_t));
        }
        copy[i].aux = freeze_aux(an, source[i].aux);
    }
    return copy;
}

static TcBlock *freeze_blocks(TcAnalysis *an, const TcBlock *source,
                              size_t count) {
    TcBlock *copy;
    size_t i;
    copy = (TcBlock *)freeze_array(an, count, sizeof(TcBlock));
    for (i = 0; i < count; i++) {
        copy[i] = source[i];
        copy[i].instrs = freeze_instrs(an, source[i].instrs, source[i].n);
        copy[i].succs = (uint32_t *)freeze_array(
            an, source[i].nsucc, sizeof(uint32_t));
        copy[i].preds = (uint32_t *)freeze_array(
            an, source[i].npred, sizeof(uint32_t));
        if (source[i].nsucc != 0u) {
            memcpy(copy[i].succs, source[i].succs,
                   source[i].nsucc * sizeof(uint32_t));
        }
        if (source[i].npred != 0u) {
            memcpy(copy[i].preds, source[i].preds,
                   source[i].npred * sizeof(uint32_t));
        }
    }
    return copy;
}

static TcUnit *freeze_units(TcAnalysis *an, const TcUnit *source,
                            size_t count) {
    TcUnit *copy;
    size_t i;
    copy = (TcUnit *)freeze_array(an, count, sizeof(TcUnit));
    for (i = 0; i < count; i++) {
        copy[i] = source[i];
        copy[i].blocks = freeze_blocks(an, source[i].blocks, source[i].nblocks);
        copy[i].vreg_types = (const TcType **)freeze_array(
            an, source[i].nvregs, sizeof(const TcType *));
        copy[i].vreg_objects = (uint32_t *)freeze_array(
            an, source[i].nvreg_objects, sizeof(uint32_t));
        if (source[i].nvregs != 0u) {
            memcpy(copy[i].vreg_types, source[i].vreg_types,
                   source[i].nvregs * sizeof(const TcType *));
        }
        if (source[i].nvreg_objects != 0u) {
            memcpy(copy[i].vreg_objects, source[i].vreg_objects,
                   source[i].nvreg_objects * sizeof(uint32_t));
        }
    }
    return copy;
}

TcIR *freeze_ir(TcAnalysis *an, const TcIR *source) {
    TcIR *copy;
    size_t i;
    copy = (TcIR *)freeze_object(an, sizeof(TcIR));
    copy->types = source->types;
    copy->profile = source->profile;
    copy->nmodules = source->nmodules;
    copy->modules = (TcModule *)freeze_array(an, source->nmodules,
                                             sizeof(TcModule));
    for (i = 0; i < source->nmodules; i++) {
        copy->modules[i] = source->modules[i];
        copy->modules[i].path = freeze_strdup(an, source->modules[i].path);
    }
    copy->nstructs = source->nstructs;
    copy->structs = (TcStructDef *)freeze_array(an, source->nstructs,
                                                sizeof(TcStructDef));
    for (i = 0; i < source->nstructs; i++) {
        size_t f;
        copy->structs[i] = source->structs[i];
        copy->structs[i].name = freeze_strdup(an, source->structs[i].name);
        copy->structs[i].fields = (TcField *)freeze_array(
            an, source->structs[i].nfields, sizeof(TcField));
        for (f = 0; f < source->structs[i].nfields; f++) {
            copy->structs[i].fields[f] = source->structs[i].fields[f];
            copy->structs[i].fields[f].name =
                freeze_strdup(an, source->structs[i].fields[f].name);
        }
    }
    copy->nobjects = source->nobjects;
    copy->objects = (TcObject *)freeze_array(an, source->nobjects,
                                             sizeof(TcObject));
    for (i = 0; i < source->nobjects; i++) {
        copy->objects[i] = source->objects[i];
        copy->objects[i].init = freeze_image(an, source->objects[i].init);
    }
    copy->nconsts = source->nconsts;
    copy->consts = (TcConst *)freeze_array(an, source->nconsts,
                                           sizeof(TcConst));
    for (i = 0; i < source->nconsts; i++) {
        copy->consts[i] = source->consts[i];
        copy->consts[i].name = freeze_strdup(an, source->consts[i].name);
        copy->consts[i].init = freeze_image(an, source->consts[i].init);
    }
    copy->nunits = source->nunits;
    copy->units = freeze_units(an, source->units, source->nunits);
    copy->nfuncs = source->nfuncs;
    copy->funcs = (TcFunc *)freeze_array(an, source->nfuncs, sizeof(TcFunc));
    for (i = 0; i < source->nfuncs; i++) {
        size_t p;
        copy->funcs[i] = source->funcs[i];
        copy->funcs[i].name = freeze_strdup(an, source->funcs[i].name);
        copy->funcs[i].sig.params = (TcParam *)freeze_array(
            an, source->funcs[i].sig.nparams, sizeof(TcParam));
        for (p = 0; p < source->funcs[i].sig.nparams; p++) {
            copy->funcs[i].sig.params[p] = source->funcs[i].sig.params[p];
            copy->funcs[i].sig.params[p].name =
                freeze_strdup(an, source->funcs[i].sig.params[p].name);
        }
        if (source->funcs[i].body != NULL) {
            size_t unit_index = (size_t)(source->funcs[i].body - source->units);
            if (unit_index >= source->nunits) {
                an->impl = TC_IMPL_INTERNAL;
                longjmp(an->env, 1);
            }
            copy->funcs[i].body = &copy->units[unit_index];
        }
    }
    an->freeze_file_keys = NULL;
    an->freeze_file_values = NULL;
    an->freeze_file_count = 0u;
    an->freeze_file_cap = 0u;
    return copy;
}

int validate_final_ir(TcAnalysis *an, const TcIR *ir) {
    size_t u;
    for (u = 0u; u < ir->nunits; u++) {
        const TcUnit *unit = &ir->units[u];
        size_t b;
        for (b = 0u; b < unit->nblocks; b++) {
            const TcBlock *block = &unit->blocks[b];
            size_t i;
            for (i = 0u; i < block->n; i++) {
                const TcInstr *instr = &block->instrs[i];
                size_t j;
                if (!tc_instr_validate_word_size(
                        instr, ir->profile->addr_width) ||
                    !validate_intrinsic_types(ir, unit, instr)) {
                    return 0;
                }
                if (instr->op != TC_ASM) {
                    continue;
                }
                if (!asm_target_matches_profile(
                        ir, instr->aux->u.asm_body.target)) {
                    return 0;
                }
                {
                    TcImplError label_impl = tc_asm_validate_labels(
                        instr->aux->u.asm_body.labels,
                        instr->aux->u.asm_body.label_count, an->arena.alloc);
                    if (label_impl != TC_IMPL_OK) {
                        an->impl = label_impl;
                        return 0;
                    }
                }
                for (j = 0u; j < instr->aux->u.asm_body.operand_count; j++) {
                    const TcAsmOperand *operand = &instr->aux->u.asm_body.operands[j];
                    if (operand->object_id != TC_ASM_NO_OBJECT &&
                        operand->object_id >= ir->nobjects) {
                        return 0;
                    }
                    if (operand->object_id != TC_ASM_NO_OBJECT &&
                        ir->objects[operand->object_id].type != operand->type) {
                        return 0;
                    }
                }
                for (j = 0u; j < instr->aux->u.asm_body.output_object_count; j++) {
                    uint32_t object = instr->aux->u.asm_body.output_objects[j];
                    size_t k;
                    if (object >= ir->nobjects) {
                        return 0;
                    }
                    for (k = 0u; k < j; k++) {
                        uint32_t prior = instr->aux->u.asm_body.output_objects[k];
                        if (object_prefix(ir, prior, object) ||
                            object_prefix(ir, object, prior)) {
                            return 0;
                        }
                    }
                }
            }
        }
    }
    return 1;
}
