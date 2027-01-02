/* TC 0.0.46 SEM support module: sem_const.c. */
#include "frontend/sem_private.h"

#include "frontend/ct.h"
#include "frontend/irgen.h"
#include "frontend/mem_stats.h"
#include "frontend/name_hash.h"
#include "frontend/perf_stats.h"
#include "ir/intrinsic.h"
#include "runtime/semantics.h"

#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>


static int eval_const_value_int(Sem *s, const TcParseValue *v,
                                const TcType *expected, TcConstInt *out,
                                unsigned depth);
static int eval_const_instr_int(Sem *s, const TcParseInstr *instr,
                                const TcType *expected, TcConstInt *out,
                                unsigned depth);
static int eval_field_from_init(Sem *s, const TcParseConstInit *init,
                                const TcType *value_type,
                                const char **fields, size_t nfields,
                                const TcType *expected, TcConstInt *out,
                                unsigned depth);
static int eval_field_from_value(Sem *s, const TcParseValue *v,
                                 const TcType *value_type,
                                 const char **fields, size_t nfields,
                                 const TcType *expected, TcConstInt *out,
                                 unsigned depth);

/* ------------------------------------------------------------------------- */
/* Annotation matrix (standard §2.6/§8.6).                                   */
/*                                                                          */
/* Positions, allowed names, mutual exclusion and parameter ranges are SEM   */
/* facts.  Parameter values may be INT literals or const paths: literals are */
/* checked here; const-path values that need compile-time evaluation are      */
/* completed by CT without changing the annotation diagnostics below.        */
/* Promise violations (@pure store, @nounwind trap, ...) are UB, never a     */
/* static rejection (standard §8.6/§10.2).                                    */
/* ------------------------------------------------------------------------- */

int annotation_name_in(const char *name, const char *const *names,
                              size_t count) {
    size_t i;
    for (i = 0; i < count; i++) {
        if (strcmp(name, names[i]) == 0) {
            return 1;
        }
    }
    return 0;
}

uint64_t integer_literal_bits(const TcParseValue *v, unsigned bits) {
    uint64_t mask = bits >= 64 ? ~(uint64_t)0
                               : (((uint64_t)1u << bits) - 1u);
    uint64_t magnitude = v->int_magnitude & mask;
    if (v->int_negative && magnitude != 0) {
        magnitude = (uint64_t)(0u - magnitude) & mask;
    }
    return magnitude;
}

/* Resolve a const_path annotation argument.  Bare names and Self.K denote
 * the current module; m.K requires a public const (standard §3.10/§4.6). */
const TcType *check_annotation_const(Sem *s, const TcParseValue *v,
                                            int require_integer,
                                            TcMember **out_member,
                                            uint32_t *out_module) {
    TcMember *member = NULL;
    uint32_t member_module = s->module_index;
    TcSpan name_span = v->base_span;
    if (out_member != NULL) {
        *out_member = NULL;
    }
    if (out_module != NULL) {
        *out_module = s->module_index;
    }
    if (v->kind != TC_PVAL_NAME) {
        sem_diag_simple(s, TC_CE_ANNOTATION, v->span);
        return NULL;
    }
    if (v->nfields == 0) {
        member = find_member(s->module, v->base);
    } else if (strcmp(v->base, "Self") == 0) {
        if (v->nfields != 1u) {
            sem_diag_simple(s, TC_CE_ANNOTATION, v->span);
            return NULL;
        }
        name_span = v->field_spans[0];
        member = find_member(s->module, v->fields[0]);
    } else {
        size_t consumed = 0u;
        TcMember *import = tc_sem_find_import_prefix(
            s->module, v->base, v->fields, v->nfields, &consumed);
        if (import == NULL || v->nfields - consumed != 1u) {
            sem_diag_simple(s, TC_CE_UNDEFINED_NAME, v->base_span);
            return NULL;
        }
        name_span = v->field_spans[consumed];
        if (tc_member_import_target(import) == TC_MODULE_NO_TARGET) {
            sem_diag_simple(s, TC_CE_UNDEFINED_NAME, v->base_span);
            return NULL;
        }
        member_module = tc_member_import_target(import);
        member = find_member_in(s->an, member_module, v->fields[consumed]);
        if (member != NULL && !member->is_public) {
            sem_diag_related(s, TC_CE_PRIVATE_ACCESS, name_span, member->span);
            return NULL;
        }
    }
    if (member == NULL) {
        sem_diag_simple(s, TC_CE_UNDEFINED_NAME, name_span);
        return NULL;
    }
    if (member->kind != TC_MEM_CONST) {
        sem_diag_simple(s, TC_CE_ANNOTATION, v->span);
        return NULL;
    }
    if (tc_member_type(member) == NULL) {
        return NULL;
    }
    if (require_integer && !type_is_integer(tc_member_type(member))) {
        sem_diag_simple(s, TC_CE_ANNOTATION, v->span);
        return NULL;
    }
    if (out_member != NULL) {
        *out_member = member;
    }
    if (out_module != NULL) {
        *out_module = member_module;
    }
    return tc_member_type(member);
}

/* SEM-time const value resolution for annotation endpoints.  Annotation
 * parameters are SEM facts (standard §8.6, code table), so their values must
 * be available before CT starts.  This resolver covers integer/bool literals,
 * const references and the integer pure-expression subset; expressions that
 * need float/aggregate CT evaluation are left to the CT-owned const machinery. */

uint64_t const_mask(unsigned bits) {
    return bits >= 64 ? ~(uint64_t)0 : (((uint64_t)1u << bits) - 1u);
}

static uint64_t const_sign_extend(uint64_t bits, unsigned width) {
    uint64_t mask = const_mask(width);
    if (width < 64 && (bits & ((uint64_t)1u << (width - 1u))) != 0) {
        return bits | ~mask;
    }
    return bits & mask;
}

int64_t const_sign_extend_i64(uint64_t bits, unsigned width) {
    uint64_t extended = const_sign_extend(bits, width);
    if (extended <= (uint64_t)INT64_MAX) {
        return (int64_t)extended;
    }
    return -1 - (int64_t)(UINT64_MAX - extended);
}

static float const_bits_to_f32(uint64_t bits) {
    uint32_t raw = (uint32_t)bits;
    float value;
    memcpy(&value, &raw, sizeof(value));
    return value;
}

static uint64_t const_f32_to_bits(float value) {
    uint32_t raw;
    memcpy(&raw, &value, sizeof(raw));
    return raw;
}

static double const_bits_to_f64(uint64_t bits) {
    double value;
    memcpy(&value, &bits, sizeof(value));
    return value;
}

static uint64_t const_f64_to_bits(double value) {
    uint64_t raw;
    memcpy(&raw, &value, sizeof(raw));
    return raw;
}

static int const_signed_fits_width(int64_t value, unsigned width) {
    if (width >= 64) {
        return 1;
    }
    return value >= -(int64_t)((uint64_t)1u << (width - 1u)) &&
           value <= (int64_t)(((uint64_t)1u << (width - 1u)) - 1u);
}

static int const_special_float_bits(const TcParseValue *v, unsigned width,
                                  uint64_t *out) {
    if (v->kind == TC_PVAL_INF) {
        if (width == 32) {
            *out = v->inf_negative ? UINT64_C(0xff800000)
                                   : UINT64_C(0x7f800000);
            return 1;
        }
        if (width == 64) {
            *out = v->inf_negative ? UINT64_C(0xfff0000000000000)
                                   : UINT64_C(0x7ff0000000000000);
            return 1;
        }
        return 0;
    }
    if (v->kind == TC_PVAL_NAN) {
        if (width == 32) {
            *out = UINT64_C(0x7fc00000);
            return 1;
        }
        if (width == 64) {
            *out = UINT64_C(0x7ff8000000000000);
            return 1;
        }
        return 0;
    }
    return 0;
}

int const_is_negative(const TcAnalysis *an, const TcConstInt *value) {
    unsigned width;
    if (value == NULL || value->type == NULL ||
        !type_is_signed_integer(value->type)) {
        return 0;
    }
    width = type_bits(an, value->type);
    if (width == 0 || width > 64) {
        return 0;
    }
    if (width == 64) {
        return (int)((value->bits >> 63) & 1u);
    }
    return (int)((value->bits >> (width - 1u)) & 1u);
}

TcStructDef *struct_def_for_type(TcAnalysis *an,
                                        const TcType *type) {
    if (type == NULL || type->tag != TC_TY_STRUCT ||
        type->struct_.struct_id >= an->nstructs) {
        return NULL;
    }
    return an->structs[type->struct_.struct_id].def;
}

TcEnumDef *enum_def_for_type(TcAnalysis *an, const TcType *type) {
    uint32_t id;
    if (an == NULL || type == NULL ||
        (type->tag != TC_TY_STRUCT && !type_is_fixed_integer(type))) {
        return NULL;
    }
    id = type->struct_.struct_id;
    if (id < an->enum_base || id - an->enum_base >= an->nenums) {
        return NULL;
    }
    {
        TcEnumDef *def = an->enums[id - an->enum_base].def;
        return def != NULL && def->type == type ? def : NULL;
    }
}

TcStructDef *tc_sem_struct_for_type(TcAnalysis *an, const TcType *type) {
    return struct_def_for_type(an, type);
}

TcEnumDef *tc_sem_enum_for_type(TcAnalysis *an, const TcType *type) {
    return enum_def_for_type(an, type);
}

const TcEnumDef *tc_sem_enum_for_type_const(const TcAnalysis *an,
                                            const TcType *type) {
    return enum_def_for_type((TcAnalysis *)an, type);
}

TcEnumDef *tc_sem_find_enum(TcAnalysis *an, uint32_t module, const char *name) {
    TcMember *member;
    if (an == NULL || module >= an->nmodules || name == NULL) {
        return NULL;
    }
    member = find_member(&an->modules[module], name);
    return member != NULL && member->kind == TC_MEM_ENUM
               ? tc_member_edef(member)
               : NULL;
}

int tc_sem_resolve_enum_path(TcAnalysis *an, uint32_t module_index,
                             const TcParseValue *value, TcEnumDef **out_enum,
                             size_t *out_variant) {
    TcMemberRetained *member = NULL;
    uint32_t module = module_index;
    const char *variant_name = NULL;
    if (an == NULL || value == NULL || value->kind != TC_PVAL_NAME ||
        module_index >= an->nmodules) {
        return 0;
    }
    if (strcmp(value->base, "Self") == 0) {
        if (value->nfields != 2u) {
            return 0;
        }
        member = tc_sem_find_retained_member_in(an, module, value->fields[0]);
        variant_name = value->fields[1];
    } else {
        size_t consumed = 0;
        TcMemberRetained *import = tc_sem_find_retained_import_prefix(
            &an->modules[module], value->base, value->fields, value->nfields,
            &consumed);
        if (import != NULL && consumed < value->nfields) {
            if (value->nfields - consumed != 2u ||
                tc_member_retained_import_target(import) == TC_MODULE_NO_TARGET) {
                return 0;
            }
            module = tc_member_retained_import_target(import);
            member = tc_sem_find_retained_member_in(an, module,
                                                    value->fields[consumed]);
            variant_name = value->fields[consumed + 1u];
        } else if (value->nfields == 1u) {
            member = tc_sem_find_retained_member_in(an, module, value->base);
            variant_name = value->fields[0];
        } else {
            return 0;
        }
    }
    if (member == NULL || member->kind != TC_MEM_ENUM) {
        return 0;
    }
    {
        size_t index = find_enum_variant(member->result.enumeration.edef,
                                         variant_name);
        if (index == SIZE_MAX) {
            return 0;
        }
        if (out_enum != NULL) {
            *out_enum = member->result.enumeration.edef;
        }
        if (out_variant != NULL) {
            *out_variant = index;
        }
        return 1;
    }
}

static int resolve_const_path(Sem *s, const TcParseValue *v,
                              TcMember **out_member, uint32_t *out_module,
                              const char ***out_fields, size_t *out_nfields) {
    TcMember *member = NULL;
    uint32_t module = s->module_index;
    size_t consumed = 0;
    if (v->kind != TC_PVAL_NAME) {
        return 0;
    }
    if (v->nfields == 0) {
        member = find_member(s->module, v->base);
    } else if (strcmp(v->base, "Self") == 0) {
        member = find_member(s->module, v->fields[0]);
        consumed = 1;
    } else {
        size_t imported_fields = 0u;
        TcMember *import = tc_sem_find_import_prefix(
            s->module, v->base, v->fields, v->nfields, &imported_fields);
        if (import != NULL && imported_fields < v->nfields &&
            tc_member_import_target(import) != TC_MODULE_NO_TARGET) {
            module = tc_member_import_target(import);
            member = find_member_in(s->an, module, v->fields[imported_fields]);
            consumed = imported_fields + 1u;
        } else {
            member = find_member(s->module, v->base);
        }
    }
    if (member == NULL || member->kind != TC_MEM_CONST ||
        tc_member_type(member) == NULL) {
        return 0;
    }
    if (out_member != NULL) {
        *out_member = member;
    }
    if (out_module != NULL) {
        *out_module = module;
    }
    if (out_fields != NULL) {
        *out_fields = consumed == 0 ? v->fields : v->fields + consumed;
    }
    if (out_nfields != NULL) {
        *out_nfields = v->nfields - consumed;
    }
    return 1;
}

int tc_sem_resolve_const_path(TcAnalysis *an, uint32_t module_index,
                               const TcParseValue *v,
                               TcMemberRetained **out_member,
                              uint32_t *out_module, const char ***out_fields,
                              size_t *out_nfields) {
    TcMemberRetained *member = NULL;
    uint32_t module = module_index;
    size_t consumed = 0;
    if (an == NULL || v == NULL || module_index >= an->nmodules) {
        return 0;
    }
    if (v->kind != TC_PVAL_NAME) {
        return 0;
    }
    if (v->nfields == 0) {
        member = tc_sem_find_retained_member_in(an, module, v->base);
    } else if (strcmp(v->base, "Self") == 0) {
        member = tc_sem_find_retained_member_in(an, module, v->fields[0]);
        consumed = 1;
    } else {
        size_t imported_fields = 0u;
        TcMemberRetained *import = tc_sem_find_retained_import_prefix(
            &an->modules[module], v->base, v->fields, v->nfields,
            &imported_fields);
        if (import != NULL && imported_fields < v->nfields &&
            tc_member_retained_import_target(import) != TC_MODULE_NO_TARGET) {
            module = tc_member_retained_import_target(import);
            member = tc_sem_find_retained_member_in(
                an, module, v->fields[imported_fields]);
            consumed = imported_fields + 1u;
        } else {
            member = tc_sem_find_retained_member_in(an, module, v->base);
        }
    }
    if (member == NULL || member->kind != TC_MEM_CONST ||
        tc_member_retained_type(member) == NULL) {
        return 0;
    }
    if (out_member != NULL) {
        *out_member = member;
    }
    if (out_module != NULL) {
        *out_module = module;
    }
    if (out_fields != NULL) {
        *out_fields = consumed == 0 ? v->fields : v->fields + consumed;
    }
    if (out_nfields != NULL) {
        *out_nfields = v->nfields - consumed;
    }
    return 1;
}

const TcType *infer_const_value_type(Sem *s, const TcParseValue *v) {
    const TcType *type;
    if (v->kind == TC_PVAL_NAME) {
        TcMember *member = NULL;
        uint32_t module = 0;
        const char **fields = NULL;
        size_t nfields = 0;
        size_t i;
        if (!resolve_const_path(s, v, &member, &module, &fields,
                                &nfields)) {
            return NULL;
        }
        (void)module;
        type = tc_member_type(member);
        for (i = 0; i < nfields; i++) {
            TcStructDef *def = struct_def_for_type(s->an, type);
            const TcField *field =
                find_struct_field(s->an, def, fields[i]);
            if (field == NULL) {
                return NULL;
            }
            type = field->type;
        }
        return type;
    }
    if (v->kind == TC_PVAL_INT) {
        return tc_type_scalar(s->an->types,
                              v->int_unsigned_suffix ? TC_TY_U64
                                                     : TC_TY_I64);
    }
    if (v->kind == TC_PVAL_BOOL) {
        return tc_type_scalar(s->an->types, TC_TY_BOOL);
    }
    if (v->kind == TC_PVAL_FLOAT) {
        return tc_type_scalar(s->an->types,
                              v->float_width == 32 ? TC_TY_F32 : TC_TY_F64);
    }
    return NULL;
}

int eval_const_decl_int(TcAnalysis *an, uint32_t module_index,
                               TcMember *member, TcConstInt *out,
                               unsigned depth) {
    Sem cs;
    if (depth > 256 || member == NULL || tc_member_value_const(member) == NULL ||
        tc_member_type(member) == NULL ||
        (!type_is_integer(tc_member_type(member)) && !type_is_bool(tc_member_type(member)) &&
         !type_is_float(tc_member_type(member)))) {
        return 0;
    }
    if (module_index >= an->nmodules) {
        return 0;
    }
    memset(&cs, 0, sizeof(cs));
    cs.an = an;
    cs.module_index = module_index;
    cs.module = &an->modules[module_index];
    if (tc_member_value_const(member)->init.kind == TC_PCONST_OP) {
        return eval_const_instr_int(&cs, tc_parse_const_init_op_const(&tc_member_value_const(member)->init),
                                    tc_member_type(member), out, depth + 1u);
    }
    return eval_const_value_int(&cs, tc_parse_const_init_value_const(&tc_member_value_const(member)->init),
                                tc_member_type(member), out, depth + 1u);
}

static int eval_const_value_int(Sem *s, const TcParseValue *v,
                                const TcType *expected, TcConstInt *out,
                                unsigned depth) {
    if (expected == NULL) {
        return 0;
    }
    if (v->kind == TC_PVAL_INT && type_is_integer(expected)) {
        out->bits = integer_literal_bits(v, type_bits(s->an, expected));
        out->type = expected;
        return 1;
    }
    if (v->kind == TC_PVAL_BOOL && type_is_bool(expected)) {
        out->bits = v->bool_value ? 1u : 0u;
        out->type = expected;
        return 1;
    }
    if (v->kind == TC_PVAL_FLOAT && type_is_float(expected)) {
        unsigned width = type_bits(s->an, expected);
        if ((v->float_width == 32 && width == 32) ||
            (v->float_width == 64 && width == 64)) {
            out->bits = v->float_bits;
            out->type = expected;
            return 1;
        }
        return 0;
    }
    if ((v->kind == TC_PVAL_INF || v->kind == TC_PVAL_NAN) &&
        type_is_float(expected)) {
        if (!const_special_float_bits(v, type_bits(s->an, expected),
                                      &out->bits)) {
            return 0;
        }
        out->type = expected;
        return 1;
    }
    if (v->kind == TC_PVAL_NAME) {
        TcMember *member = NULL;
        uint32_t member_module = s->module_index;
        const char **fields = NULL;
        size_t nfields = 0;
        if (!resolve_const_path(s, v, &member, &member_module, &fields,
                                &nfields)) {
            return 0;
        }
        if (nfields == 0) {
            if (!tc_type_equal(tc_member_type(member), expected)) {
                return 0;
            }
            return eval_const_decl_int(s->an, member_module, member, out,
                                       depth + 1u);
        }
        if (tc_member_value_const(member) == NULL) {
            return 0;
        }
        return eval_field_from_init(s, &tc_member_value_const(member)->init,
                                    tc_member_type(member), fields, nfields,
                                    expected, out, depth + 1u);
    }
    return 0;
}

static int eval_int_operand(Sem *s, const TcParseInstr *instr, size_t index,
                            const TcType *expected, TcConstInt *out,
                            unsigned depth) {
    if (index >= instr->nargs || instr->args[index].kind != TC_PARG_VALUE) {
        return 0;
    }
    return eval_const_value_int(s, tc_parse_arg_value_const(&instr->args[index]), expected, out,
                                depth + 1u);
}

static int eval_field_from_init(Sem *s, const TcParseConstInit *init,
                                const TcType *value_type,
                                const char **fields, size_t nfields,
                                const TcType *expected, TcConstInt *out,
                                unsigned depth) {
    TcStructDef *def;
    const TcField *field;
    size_t field_index;
    size_t i;
    if (depth > 256 || init == NULL || value_type == NULL) {
        return 0;
    }
    if (nfields == 0) {
        if ((init->kind == TC_PCONST_OP)) {
            return eval_const_instr_int(s, tc_parse_const_init_op_const(init), expected, out,
                                        depth + 1u);
        }
        return eval_const_value_int(s, tc_parse_const_init_value_const(init), expected, out,
                                    depth + 1u);
    }
    def = struct_def_for_type(s->an, value_type);
    if (def == NULL) {
        return 0;
    }
    field = find_struct_field(s->an, def, fields[0]);
    if (field == NULL || field->type == NULL) {
        return 0;
    }
    field_index = (size_t)(field - def->fields);
    if ((init->kind == TC_PCONST_OP)) {
        const TcParseInstr *instr = tc_parse_const_init_op_const(init);
        const TcParseArg *arg = NULL;
        if (instr->op != TC_MAKE) {
            return 0;
        }
        for (i = 1; i < instr->nargs; i++) {
            if (instr->args[i].kind != TC_PARG_VALUE) {
                continue;
            }
            if (instr->args[i].name != NULL) {
                if (strcmp(instr->args[i].name, fields[0]) == 0) {
                    arg = &instr->args[i];
                    break;
                }
            } else if (i - 1u == field_index) {
                arg = &instr->args[i];
                break;
            }
        }
        if (arg == NULL) {
            return 0;
        }
        if (nfields == 1) {
            return eval_const_value_int(s, tc_parse_arg_value_const(arg), field->type, out,
                                        depth + 1u);
        }
        return eval_field_from_value(s, tc_parse_arg_value_const(arg), field->type,
                                     fields + 1, nfields - 1, expected, out,
                                     depth + 1u);
    }
    return eval_field_from_value(s, tc_parse_const_init_value_const(init), value_type, fields,
                                 nfields, expected, out, depth + 1u);
}

static int eval_field_from_value(Sem *s, const TcParseValue *v,
                                 const TcType *value_type,
                                 const char **fields, size_t nfields,
                                 const TcType *expected, TcConstInt *out,
                                 unsigned depth) {
    TcMember *member = NULL;
    uint32_t module = 0;
    const char **own_fields = NULL;
    size_t own_nfields = 0;
    const char **combined;
    size_t i;
    if (depth > 256 || v == NULL || value_type == NULL) {
        return 0;
    }
    if (nfields == 0) {
        return eval_const_value_int(s, v, expected, out, depth + 1u);
    }
    if (v->kind != TC_PVAL_NAME ||
        !tc_type_equal(infer_const_value_type(s, v), value_type) ||
        !resolve_const_path(s, v, &member, &module, &own_fields,
                            &own_nfields) ||
        tc_member_value_const(member) == NULL) {
        return 0;
    }
    (void)module;
    combined = (const char **)an_alloc(
        s->an, (own_nfields + nfields) * sizeof(*combined));
    for (i = 0; i < own_nfields; i++) {
        combined[i] = own_fields[i];
    }
    for (i = 0; i < nfields; i++) {
        combined[own_nfields + i] = fields[i];
    }
    return eval_field_from_init(s, &tc_member_value_const(member)->init,
                                tc_member_type(member), combined,
                                own_nfields + nfields, expected, out,
                                depth + 1u);
}

static const TcType *infer_const_source_type(Sem *s,
                                            const TcParseValue *v) {
    if (v->kind == TC_PVAL_NAME) {
        return infer_const_value_type(s, v);
    }
    if (v->kind == TC_PVAL_INT) {
        return tc_type_scalar(s->an->types,
                              v->int_unsigned_suffix ? TC_TY_U64
                                                     : TC_TY_I64);
    }
    if (v->kind == TC_PVAL_BOOL) {
        return tc_type_scalar(s->an->types, TC_TY_BOOL);
    }
    if (v->kind == TC_PVAL_FLOAT) {
        return tc_type_scalar(s->an->types,
                              v->float_width == 32 ? TC_TY_F32 : TC_TY_F64);
    }
    return NULL;
}

static const TcType *infer_bitcast_source_type(Sem *s,
                                                const TcType *target,
                                                const TcParseValue *v) {
    unsigned width;
    TcTypeTag tag;
    if (v->kind != TC_PVAL_INT) {
        return infer_const_source_type(s, v);
    }
    width = type_bits(s->an, target);
    switch (width) {
    case 8: tag = v->int_unsigned_suffix ? TC_TY_U8 : TC_TY_I8; break;
    case 16: tag = v->int_unsigned_suffix ? TC_TY_U16 : TC_TY_I16; break;
    case 32: tag = v->int_unsigned_suffix ? TC_TY_U32 : TC_TY_I32; break;
    case 64: tag = v->int_unsigned_suffix ? TC_TY_U64 : TC_TY_I64; break;
    default: return NULL;
    }
    return tc_type_scalar(s->an->types, tag);
}

static int eval_const_source(Sem *s, const TcParseValue *v, TcConstInt *out,
                             unsigned depth) {
    const TcType *source = infer_const_source_type(s, v);
    if (source == NULL) {
        return 0;
    }
    return eval_const_value_int(s, v, source, out, depth + 1u);
}

static int const_int_cast_fits(const TcConstInt *source,
                               const TcType *target, TcAnalysis *an) {
    unsigned sw;
    unsigned tw;
    uint64_t smask;
    if (source == NULL || source->type == NULL || target == NULL ||
        !type_is_integer(target)) {
        return 0;
    }
    if (type_is_bool(source->type)) {
        return 1;
    }
    if (!type_is_integer(source->type)) {
        return 0;
    }
    sw = type_bits(an, source->type);
    tw = type_bits(an, target);
    if (sw == 0 || sw > 64 || tw == 0 || tw > 64) {
        return 0;
    }
    smask = const_mask(sw);
    if (type_is_signed_integer(source->type)) {
        int64_t value = const_sign_extend_i64(source->bits, sw);
        if (type_is_signed_integer(target)) {
            int64_t max = tw == 64
                              ? INT64_MAX
                              : (int64_t)(((uint64_t)1u << (tw - 1u)) - 1u);
            int64_t min = tw == 64
                              ? INT64_MIN
                              : -(int64_t)((uint64_t)1u << (tw - 1u));
            return value >= min && value <= max;
        }
        return value >= 0 &&
               (uint64_t)value <= width_max(tw);
    }
    {
        uint64_t value = source->bits & smask;
        if (type_is_signed_integer(target)) {
            uint64_t max = tw == 64
                               ? (uint64_t)INT64_MAX
                               : (((uint64_t)1u << (tw - 1u)) - 1u);
            return value <= max;
        }
        return value <= width_max(tw);
    }
}


static int const_float_parts(uint64_t bits, unsigned width,
                             TcFloatParts *out) {
    memset(out, 0, sizeof(*out));
    if (width == 32) {
        unsigned exp = (unsigned)((bits >> 23) & 0xffu);
        uint64_t frac = bits & UINT64_C(0x7fffff);
        out->sign = (int)((bits >> 31) & 1u);
        if (exp == 0xffu) {
            out->is_inf = frac == 0;
            out->is_nan = frac != 0;
            out->mantissa = frac;
            return 1;
        }
        if (exp == 0) {
            out->mantissa = frac;
            out->scale = -149;
            out->is_zero = frac == 0;
            out->is_subnormal = frac != 0;
        } else {
            out->mantissa = frac | (UINT64_C(1) << 23);
            out->scale = (int)exp - 127 - 23;
        }
        return 1;
    }
    if (width == 64) {
        unsigned exp = (unsigned)((bits >> 52) & 0x7ffu);
        uint64_t frac = bits & UINT64_C(0xfffffffffffff);
        out->sign = (int)((bits >> 63) & 1u);
        if (exp == 0x7ffu) {
            out->is_inf = frac == 0;
            out->is_nan = frac != 0;
            out->mantissa = frac;
            return 1;
        }
        if (exp == 0) {
            out->mantissa = frac;
            out->scale = -1074;
            out->is_zero = frac == 0;
            out->is_subnormal = frac != 0;
        } else {
            out->mantissa = frac | (UINT64_C(1) << 52);
            out->scale = (int)exp - 1023 - 52;
        }
        return 1;
    }
    return 0;
}


static TcU128 const_u128_mul(uint64_t a, uint64_t b) {
    uint64_t a0 = a & UINT64_C(0xffffffff);
    uint64_t a1 = a >> 32;
    uint64_t b0 = b & UINT64_C(0xffffffff);
    uint64_t b1 = b >> 32;
    uint64_t p0 = a0 * b0;
    uint64_t p1 = a0 * b1;
    uint64_t p2 = a1 * b0;
    uint64_t p3 = a1 * b1;
    uint64_t mid = (p0 >> 32) + (p1 & UINT64_C(0xffffffff)) +
                  (p2 & UINT64_C(0xffffffff));
    TcU128 out;
    out.lo = (p0 & UINT64_C(0xffffffff)) | (mid << 32);
    out.hi = p3 + (p1 >> 32) + (p2 >> 32) + (mid >> 32);
    return out;
}

static TcU128 const_u128_shl(TcU128 value, unsigned shift) {
    TcU128 out;
    if (shift >= 128) {
        out.hi = 0;
        out.lo = 0;
    } else if (shift >= 64) {
        out.hi = value.lo << (shift - 64);
        out.lo = 0;
    } else if (shift == 0) {
        out = value;
    } else {
        out.hi = (value.hi << shift) | (value.lo >> (64 - shift));
        out.lo = value.lo << shift;
    }
    return out;
}

static int const_u128_equals_u64(TcU128 value, uint64_t expected) {
    return value.hi == 0 && value.lo == expected;
}

static int const_mul_subnormal_exact(const TcConstInt *a,
                                     const TcConstInt *b,
                                     const TcConstInt *result,
                                     unsigned width) {
    TcFloatParts pa;
    TcFloatParts pb;
    TcFloatParts pr;
    TcU128 product;
    int diff;
    if (!const_float_parts(a->bits, width, &pa) ||
        !const_float_parts(b->bits, width, &pb) ||
        !const_float_parts(result->bits, width, &pr) ||
        !pr.is_subnormal || pa.is_nan || pb.is_nan ||
        pa.is_inf || pb.is_inf || pa.is_zero || pb.is_zero) {
        return 0;
    }
    product = const_u128_mul(pa.mantissa, pb.mantissa);
    diff = (pa.scale + pb.scale) - pr.scale;
    if (diff >= 0) {
        product = const_u128_shl(product, (unsigned)diff);
        return const_u128_equals_u64(product, pr.mantissa);
    }
    {
        TcU128 shifted = const_u128_shl(
            (TcU128){0, pr.mantissa}, (unsigned)(-diff));
        return shifted.hi == product.hi && shifted.lo == product.lo;
    }
}

static uint64_t const_float_nan_bits(unsigned width) {
    return width == 32 ? UINT64_C(0x7fc00000)
                       : UINT64_C(0x7ff8000000000000);
}

static uint64_t const_float_inf_bits(unsigned width, int sign) {
    if (width == 32) {
        return sign ? UINT64_C(0xff800000) : UINT64_C(0x7f800000);
    }
    return sign ? UINT64_C(0xfff0000000000000)
                : UINT64_C(0x7ff0000000000000);
}

static int eval_float_to_int(const TcConstInt *source,
                             const TcType *target, TcAnalysis *an,
                             uint64_t *out) {
    TcFloatParts parts;
    unsigned width;
    uint64_t magnitude;
    uint64_t mask;
    unsigned source_width;
    if (source == NULL || source->type == NULL || target == NULL ||
        !type_is_float(source->type) || !type_is_integer(target)) {
        return 0;
    }
    source_width = type_bits(an, source->type);
    if (!const_float_parts(source->bits, source_width, &parts) ||
        parts.is_nan || parts.is_inf) {
        return 0;
    }
    width = type_bits(an, target);
    if (width == 0 || width > 64) {
        return 0;
    }
    mask = const_mask(width);
    if (parts.is_zero) {
        *out = 0;
        return 1;
    }
    if (parts.scale >= 0) {
        unsigned shift = (unsigned)parts.scale;
        if (shift >= 64 ||
            parts.mantissa > (UINT64_MAX >> shift)) {
            return 0;
        }
        magnitude = parts.mantissa << shift;
    } else {
        unsigned shift = (unsigned)(-parts.scale);
        magnitude = shift >= 64 ? 0 : parts.mantissa >> shift;
    }
    if (type_is_signed_integer(target)) {
        uint64_t limit = width == 64
                             ? (UINT64_C(1) << 63)
                             : (UINT64_C(1) << (width - 1u));
        if (parts.sign ? magnitude > limit : magnitude >= limit) {
            return 0;
        }
        *out = (parts.sign ? (UINT64_C(0) - magnitude) : magnitude) & mask;
    } else {
        if (parts.sign && magnitude != 0) {
            return 0;
        }
        if (width < 64 && magnitude >= (UINT64_C(1) << width)) {
            return 0;
        }
        *out = magnitude & mask;
    }
    return 1;
}

static int eval_to_float(const TcConstInt *source, const TcType *target,
                         TcAnalysis *an, uint64_t *out) {
    unsigned target_width;
    unsigned source_width;
    TcFloatParts parts;
    if (source == NULL || source->type == NULL || target == NULL ||
        !type_is_float(target)) {
        return 0;
    }
    target_width = type_bits(an, target);
    if (target_width != 32 && target_width != 64) {
        return 0;
    }
    if (type_is_float(source->type)) {
        source_width = type_bits(an, source->type);
        if (source_width == target_width) {
            *out = source->bits; /* same-type cast preserves all bits */
            return 1;
        }
        if (!const_float_parts(source->bits, source_width, &parts)) {
            return 0;
        }
        if (parts.is_nan) {
            *out = const_float_nan_bits(target_width);
            return 1;
        }
        if (parts.is_inf) {
            *out = const_float_inf_bits(target_width, parts.sign);
            return 1;
        }
        if (source_width == 32) {
            float value = const_bits_to_f32(source->bits);
            *out = const_f64_to_bits((double)value);
        } else {
            double value = const_bits_to_f64(source->bits);
            float narrowed = (float)value;
            if (isinf(narrowed)) {
                return 0; /* strict cast overflow; CT owns CONST_CAST */
            }
            *out = const_f32_to_bits(narrowed);
        }
        return 1;
    }
    if (type_is_bool(source->type)) {
        double value = source->bits != 0 ? 1.0 : 0.0;
        *out = target_width == 32 ? const_f32_to_bits((float)value)
                                  : const_f64_to_bits(value);
        return 1;
    }
    if (type_is_integer(source->type)) {
        unsigned width = type_bits(an, source->type);
        if (width == 0 || width > 64) {
            return 0;
        }
        if (type_is_signed_integer(source->type)) {
            int64_t value = const_sign_extend_i64(source->bits, width);
            *out = target_width == 32 ? const_f32_to_bits((float)value)
                                      : const_f64_to_bits((double)value);
        } else {
            uint64_t value = source->bits & const_mask(width);
            *out = target_width == 32 ? const_f32_to_bits((float)value)
                                      : const_f64_to_bits((double)value);
        }
        return 1;
    }
    return 0;
}

static int const_div_subnormal_exact(const TcConstInt *a,
                                     const TcConstInt *b,
                                     const TcConstInt *result,
                                     unsigned width) {
    TcFloatParts pa;
    TcFloatParts pb;
    TcFloatParts pr;
    TcU128 product;
    int diff;
    if (!const_float_parts(a->bits, width, &pa) ||
        !const_float_parts(b->bits, width, &pb) ||
        !const_float_parts(result->bits, width, &pr) ||
        !pr.is_subnormal || pa.is_nan || pb.is_nan ||
        pa.is_inf || pb.is_inf || pa.is_zero || pb.is_zero) {
        return 0;
    }
    product = const_u128_mul(pr.mantissa, pb.mantissa);
    diff = (pr.scale + pb.scale) - pa.scale;
    if (diff >= 0) {
        product = const_u128_shl(product, (unsigned)diff);
        return const_u128_equals_u64(product, pa.mantissa);
    }
    {
        TcU128 shifted = const_u128_shl(
            (TcU128){0, pa.mantissa}, (unsigned)(-diff));
        return shifted.hi == product.hi && shifted.lo == product.lo;
    }
}

static int eval_const_instr_int(Sem *s, const TcParseInstr *instr,
                                const TcType *expected, TcConstInt *out,
                                unsigned depth) {
    const TcType *type = NULL;
    TcConstInt a;
    TcConstInt b;
    unsigned width;
    uint64_t mask;
    int64_t sa;
    int64_t sb;
    if (depth > 256) {
        return 0;
    }
    if (instr->op == TC_SIZEOF) {
        int size_ok = 0;
        uint64_t size;
        if (instr->nargs != 1) {
            return 0;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL) {
            return 0;
        }
        size = type_size(s->an, type, &size_ok);
        if (!size_ok) {
            return 0;
        }
        out->bits = size;
        out->type = expected;
        return 1;
    }
    switch (instr->op) {
    case TC_ADD:
    case TC_SUB:
    case TC_MUL:
    case TC_DIV:
    case TC_MOD:
    case TC_AND:
    case TC_OR:
    case TC_XOR:
    case TC_SHL:
    case TC_SHR:
        if (instr->nargs < 3) {
            return 0;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL) {
            return 0;
        }
        if (!eval_int_operand(s, instr, 1, type, &a, depth) ||
            !eval_int_operand(s, instr, 2, type, &b, depth)) {
            return 0;
        }
        if (type_is_float(type)) {
            if (instr->op != TC_ADD && instr->op != TC_SUB &&
                instr->op != TC_MUL && instr->op != TC_DIV &&
                instr->op != TC_MOD) {
                return 0;
            }
            if (const_mask(type_bits(s->an, type)) == 0) {
                return 0;
            }
            if (type_bits(s->an, type) == 32) {
                float fa = const_bits_to_f32(a.bits);
                float fb = const_bits_to_f32(b.bits);
                float r;
                int a_nan = isnan(fa) != 0;
                int b_nan = isnan(fb) != 0;
                int a_inf = isinf(fa) != 0;
                int b_inf = isinf(fb) != 0;
                if (a_nan || b_nan) {
                    return 0; /* strict NaN input; CT owns FLOAT_INVALID */
                }
                if (instr->op == TC_ADD) {
                    if (a_inf && b_inf && signbit(fa) != signbit(fb)) {
                        return 0;
                    }
                    r = fa + fb;
                } else if (instr->op == TC_SUB) {
                    if (a_inf && b_inf && signbit(fa) == signbit(fb)) {
                        return 0;
                    }
                    r = fa - fb;
                } else if (instr->op == TC_MUL) {
                    if ((a_inf && fb == 0.0f) || (b_inf && fa == 0.0f)) {
                        return 0;
                    }
                    r = fa * fb;
                } else if (instr->op == TC_DIV) {
                    if (a_inf && b_inf) {
                        return 0;
                    }
                    if (fb == 0.0f) {
                        if (fa == 0.0f || !a_inf) {
                            return 0;
                        }
                    }
                    r = fa / fb;
                } else {
                    if (a_inf || fb == 0.0f) {
                        return 0;
                    }
                    if (b_inf) {
                        out->bits = a.bits;
                        out->type = type;
                        return 1;
                    }
                    r = fmodf(fa, fb);
                }
                if (isnan(r) != 0) {
                    return 0;
                }
                if (isinf(r) != 0 && !a_inf && !b_inf) {
                    return 0; /* strict finite overflow */
                }
                if (r == 0.0f &&
                    (instr->op == TC_MUL || instr->op == TC_DIV) &&
                    fa != 0.0f && fb != 0.0f &&
                    !(instr->op == TC_DIV && b_inf)) {
                    return 0; /* strict underflow to zero */
                }
                out->bits = const_f32_to_bits(r);
                if (instr->op == TC_MUL || instr->op == TC_DIV) {
                    TcFloatParts pr;
                    if (const_float_parts(out->bits, 32, &pr) &&
                        pr.is_subnormal) {
                        TcConstInt result;
                        result.bits = out->bits;
                        result.type = type;
                        if (!(instr->op == TC_MUL
                                  ? const_mul_subnormal_exact(&a, &b,
                                                              &result, 32)
                                  : const_div_subnormal_exact(&a, &b,
                                                              &result, 32))) {
                            return 0;
                        }
                    }
                }
            } else {
                double da = const_bits_to_f64(a.bits);
                double db = const_bits_to_f64(b.bits);
                double r;
                int a_nan = isnan(da) != 0;
                int b_nan = isnan(db) != 0;
                int a_inf = isinf(da) != 0;
                int b_inf = isinf(db) != 0;
                if (a_nan || b_nan) {
                    return 0;
                }
                if (instr->op == TC_ADD) {
                    if (a_inf && b_inf && signbit(da) != signbit(db)) {
                        return 0;
                    }
                    r = da + db;
                } else if (instr->op == TC_SUB) {
                    if (a_inf && b_inf && signbit(da) == signbit(db)) {
                        return 0;
                    }
                    r = da - db;
                } else if (instr->op == TC_MUL) {
                    if ((a_inf && db == 0.0) || (b_inf && da == 0.0)) {
                        return 0;
                    }
                    r = da * db;
                } else if (instr->op == TC_DIV) {
                    if (a_inf && b_inf) {
                        return 0;
                    }
                    if (db == 0.0) {
                        if (da == 0.0 || !a_inf) {
                            return 0;
                        }
                    }
                    r = da / db;
                } else {
                    if (a_inf || db == 0.0) {
                        return 0;
                    }
                    if (b_inf) {
                        out->bits = a.bits;
                        out->type = type;
                        return 1;
                    }
                    r = fmod(da, db);
                }
                if (isnan(r) != 0) {
                    return 0;
                }
                if (isinf(r) != 0 && !a_inf && !b_inf) {
                    return 0;
                }
                if (r == 0.0 &&
                    (instr->op == TC_MUL || instr->op == TC_DIV) &&
                    da != 0.0 && db != 0.0 &&
                    !(instr->op == TC_DIV && b_inf)) {
                    return 0;
                }
                out->bits = const_f64_to_bits(r);
                if (instr->op == TC_MUL || instr->op == TC_DIV) {
                    TcFloatParts pr;
                    if (const_float_parts(out->bits, 64, &pr) &&
                        pr.is_subnormal) {
                        TcConstInt result;
                        result.bits = out->bits;
                        result.type = type;
                        if (!(instr->op == TC_MUL
                                  ? const_mul_subnormal_exact(&a, &b,
                                                              &result, 64)
                                  : const_div_subnormal_exact(&a, &b,
                                                              &result, 64))) {
                            return 0;
                        }
                    }
                }
            }
            out->type = type;
            return 1;
        }
        if (type_is_bool(type)) {
            if (instr->op == TC_AND) {
                out->bits = a.bits && b.bits;
            } else if (instr->op == TC_OR) {
                out->bits = a.bits || b.bits;
            } else if (instr->op == TC_XOR) {
                out->bits = (a.bits != 0) != (b.bits != 0);
            } else {
                return 0;
            }
            out->type = type;
            return 1;
        }
        if (!type_is_integer(type)) {
            return 0;
        }
        width = type_bits(s->an, type);
        if (width == 0 || width > 64) {
            return 0;
        }
        mask = const_mask(width);
        switch (instr->op) {
        case TC_ADD:
        case TC_SUB:
        case TC_MUL:
            if (type_is_signed_integer(type)) {
                int64_t sa = const_sign_extend_i64(a.bits, width);
                int64_t sb = const_sign_extend_i64(b.bits, width);
                int64_t result;
                int overflow;
                if (instr->op == TC_ADD) {
                    overflow = tc_sem_i64_add_overflow(sa, sb, &result);
                } else if (instr->op == TC_SUB) {
                    overflow = tc_sem_i64_sub_overflow(sa, sb, &result);
                } else {
                    overflow = tc_sem_i64_mul_overflow(sa, sb, &result);
                }
                if (overflow || !const_signed_fits_width(result, width)) {
                    return 0;
                }
                out->bits = (uint64_t)result & mask;
            } else {
                uint64_t ua = a.bits & mask;
                uint64_t ub = b.bits & mask;
                if (instr->op == TC_ADD) {
                    out->bits = (ua + ub) & mask;
                } else if (instr->op == TC_SUB) {
                    out->bits = (ua - ub) & mask;
                } else {
                    out->bits = (ua * ub) & mask;
                }
            }
            break;
        case TC_AND: out->bits = (a.bits & b.bits) & mask; break;
        case TC_OR: out->bits = (a.bits | b.bits) & mask; break;
        case TC_XOR: out->bits = (a.bits ^ b.bits) & mask; break;
        case TC_DIV:
        case TC_MOD:
            if (b.bits == 0) {
                return 0;
            }
            if (type_is_signed_integer(type)) {
                uint64_t min_bits = (uint64_t)1u << (width - 1u);
                sa = const_sign_extend_i64(a.bits, width);
                sb = const_sign_extend_i64(b.bits, width);
                if (sb == 0) {
                    return 0;
                }
                if ((a.bits & mask) == min_bits && (b.bits & mask) == mask) {
                    if (instr->op == TC_DIV) {
                        return 0;
                    }
                    out->bits = 0;
                    break;
                }
                out->bits = (instr->op == TC_DIV ? (uint64_t)(sa / sb)
                                                 : (uint64_t)(sa % sb)) & mask;
            } else {
                out->bits = (instr->op == TC_DIV ? (a.bits / b.bits)
                                                 : (a.bits % b.bits)) & mask;
            }
            break;
        case TC_SHL:
        case TC_SHR: {
            uint64_t count = b.bits;
            if (type_is_signed_integer(type)) {
                sb = const_sign_extend_i64(b.bits, width);
                if (sb < 0) {
                    return 0;
                }
                count = (uint64_t)sb;
            }
            if (count >= width) {
                if (instr->op == TC_SHL && (a.bits & mask) != 0) {
                    return 0;
                }
                out->bits = 0;
                break;
            }
            if (instr->op == TC_SHL) {
                if (type_is_signed_integer(type)) {
                    uint64_t magnitude;
                    uint64_t limit = UINT64_C(1) << (width - 1u);
                    sa = const_sign_extend_i64(a.bits, width);
                    magnitude = sa < 0 ? (UINT64_C(0) - (uint64_t)sa)
                                       : (uint64_t)sa;
                    if (count != 0 && magnitude > (limit >> count)) {
                        return 0;
                    }
                    if (sa >= 0 && count != 0 &&
                        magnitude > ((limit - 1u) >> count)) {
                        return 0;
                    }
                } else {
                    uint64_t ua = a.bits & mask;
                    if (count != 0 && (ua >> (width - count)) != 0) {
                        return 0;
                    }
                }
                out->bits = (a.bits << count) & mask;
            } else if (type_is_signed_integer(type)) {
                uint64_t ua = a.bits & mask;
                uint64_t result = ua >> count;
                if (count != 0 &&
                    (ua & (UINT64_C(1) << (width - 1u))) != 0) {
                    result |= mask ^ (mask >> count);
                }
                out->bits = result & mask;
            } else {
                out->bits = (a.bits >> count) & mask;
            }
            break;
        }
        default:
            return 0;
        }
        out->type = type;
        return 1;
    case TC_NEG:
    case TC_ABS:
    case TC_NOT:
        if (instr->nargs < 2) {
            return 0;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL) {
            return 0;
        }
        if (type_is_float(type)) {
            uint64_t sign;
            if (instr->op != TC_NEG && instr->op != TC_ABS) {
                return 0;
            }
            if (!eval_int_operand(s, instr, 1, type, &a, depth)) {
                return 0;
            }
            width = type_bits(s->an, type);
            if (width == 32) {
                sign = UINT64_C(1) << 31;
            } else if (width == 64) {
                sign = UINT64_C(1) << 63;
            } else {
                return 0;
            }
            out->bits = instr->op == TC_NEG ? (a.bits ^ sign) : (a.bits & ~sign);
            out->type = type;
            return 1;
        }
        if (type_is_bool(type)) {
            if (instr->op != TC_NOT ||
                !eval_int_operand(s, instr, 1, type, &a, depth)) {
                return 0;
            }
            out->bits = a.bits == 0 ? 1u : 0u;
            out->type = type;
            return 1;
        }
        if (!type_is_integer(type)) {
            return 0;
        }
        if (!eval_int_operand(s, instr, 1, type, &a, depth)) {
            return 0;
        }
        width = type_bits(s->an, type);
        if (width == 0 || width > 64) {
            return 0;
        }
        mask = const_mask(width);
        if (instr->op == TC_NOT) {
            out->bits = (~a.bits) & mask;
        } else if (!type_is_signed_integer(type)) {
            if (instr->op == TC_NEG) {
                out->bits = (0u - a.bits) & mask;
            } else {
                out->bits = a.bits & mask;
            }
        } else {
            uint64_t min_bits = (uint64_t)1u << (width - 1u);
            if ((a.bits & mask) == min_bits) {
                return 0;
            }
            if (instr->op == TC_NEG) {
                out->bits = (0u - a.bits) & mask;
            } else {
                sa = const_sign_extend_i64(a.bits, width);
                out->bits = (sa < 0 ? (0u - a.bits) : a.bits) & mask;
            }
        }
        out->type = type;
        return 1;
    case TC_EQ:
    case TC_NE:
    case TC_LT:
    case TC_LE:
    case TC_GT:
    case TC_GE: {
        TcConstInt rhs;
        unsigned width;
        int result = 0;
        if (instr->nargs < 3) {
            return 0;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL ||
            !eval_int_operand(s, instr, 1, type, &a, depth) ||
            !eval_int_operand(s, instr, 2, type, &rhs, depth)) {
            return 0;
        }
        if (type_is_float(type)) {
            if (type_bits(s->an, type) == 32) {
                float fa = const_bits_to_f32(a.bits);
                float fb = const_bits_to_f32(rhs.bits);
                switch (instr->op) {
                case TC_EQ: result = fa == fb; break;
                case TC_NE: result = fa != fb; break;
                case TC_LT: result = fa < fb; break;
                case TC_LE: result = fa <= fb; break;
                case TC_GT: result = fa > fb; break;
                case TC_GE: result = fa >= fb; break;
                default: return 0;
                }
            } else {
                double da = const_bits_to_f64(a.bits);
                double db = const_bits_to_f64(rhs.bits);
                switch (instr->op) {
                case TC_EQ: result = da == db; break;
                case TC_NE: result = da != db; break;
                case TC_LT: result = da < db; break;
                case TC_LE: result = da <= db; break;
                case TC_GT: result = da > db; break;
                case TC_GE: result = da >= db; break;
                default: return 0;
                }
            }
        } else if (type_is_bool(type)) {
            if (instr->op != TC_EQ && instr->op != TC_NE) {
                return 0;
            }
            result = instr->op == TC_EQ ? (a.bits == rhs.bits)
                                        : (a.bits != rhs.bits);
        } else if (type_is_integer(type)) {
            width = type_bits(s->an, type);
            if (width == 0 || width > 64) {
                return 0;
            }
            if (type_is_signed_integer(type)) {
                int64_t sa = const_sign_extend_i64(a.bits, width);
                int64_t sb = const_sign_extend_i64(rhs.bits, width);
                switch (instr->op) {
                case TC_EQ: result = sa == sb; break;
                case TC_NE: result = sa != sb; break;
                case TC_LT: result = sa < sb; break;
                case TC_LE: result = sa <= sb; break;
                case TC_GT: result = sa > sb; break;
                case TC_GE: result = sa >= sb; break;
                default: return 0;
                }
            } else {
                uint64_t ua = a.bits & const_mask(width);
                uint64_t ub = rhs.bits & const_mask(width);
                switch (instr->op) {
                case TC_EQ: result = ua == ub; break;
                case TC_NE: result = ua != ub; break;
                case TC_LT: result = ua < ub; break;
                case TC_LE: result = ua <= ub; break;
                case TC_GT: result = ua > ub; break;
                case TC_GE: result = ua >= ub; break;
                default: return 0;
                }
            }
        } else {
            return 0;
        }
        out->bits = result ? 1u : 0u;
        out->type = tc_type_scalar(s->an->types, TC_TY_BOOL);
        return 1;
    }
    case TC_CAST:
    case TC_TRUNC:
    case TC_BITCAST: {
        TcConstInt source;
        unsigned target_width;
        unsigned source_width;
        if (instr->nargs < 2) {
            return 0;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL) {
            return 0;
        }
        if ((tc_parse_arg_value_const(&instr->args[1])->kind == TC_PVAL_INF ||
             tc_parse_arg_value_const(&instr->args[1])->kind == TC_PVAL_NAN) &&
            (instr->op == TC_CAST || instr->op == TC_BITCAST)) {
            unsigned width = type_bits(s->an, type);
            const TcType *source_type = NULL;
            if (instr->op == TC_CAST && type_is_float(type)) {
                source_type = type;
            } else if (instr->op == TC_BITCAST && width != 0) {
                source_type = tc_type_scalar(s->an->types,
                                             width == 32 ? TC_TY_F32
                                                         : TC_TY_F64);
            }
            if (source_type == NULL ||
                !const_special_float_bits(tc_parse_arg_value_const(&instr->args[1]), width,
                                          &source.bits)) {
                return 0;
            }
            source.type = source_type;
        } else if (instr->op == TC_BITCAST) {
            const TcType *source_type = infer_bitcast_source_type(
                s, type, tc_parse_arg_value_const(&instr->args[1]));
            if (source_type == NULL ||
                !eval_const_value_int(s, tc_parse_arg_value_const(&instr->args[1]),
                                      source_type, &source, depth)) {
                return 0;
            }
        } else if (!eval_const_source(s, tc_parse_arg_value_const(&instr->args[1]), &source,
                                      depth)) {
            return 0;
        }
        if (instr->op == TC_CAST) {
            if (type_is_bool(type)) {
                if (type_is_float(source.type)) {
                    if (type_bits(s->an, source.type) == 32) {
                        float f;
                        uint32_t bits = (uint32_t)source.bits;
                        memcpy(&f, &bits, sizeof(f));
                        out->bits = f != 0.0f;
                    } else {
                        double d;
                        memcpy(&d, &source.bits, sizeof(d));
                        out->bits = d != 0.0;
                    }
                } else if (type_is_bool(source.type) ||
                           type_is_integer(source.type)) {
                    out->bits = source.bits != 0;
                } else {
                    return 0;
                }
            } else if (type_is_integer(type)) {
                if (type_is_float(source.type)) {
                    if (!eval_float_to_int(&source, type, s->an,
                                           &out->bits)) {
                        return 0;
                    }
                } else if (type_is_bool(source.type)) {
                    out->bits = source.bits != 0;
                } else if (type_is_integer(source.type)) {
                    unsigned source_width =
                        type_bits(s->an, source.type);
                    uint64_t bits;
                    if (!const_int_cast_fits(&source, type, s->an) ||
                        source_width == 0 || source_width > 64) {
                        return 0;
                    }
                    bits = source.bits & const_mask(source_width);
                    if (type_is_signed_integer(source.type)) {
                        bits = const_sign_extend(bits, source_width);
                    }
                    out->bits = bits &
                                const_mask(type_bits(s->an, type));
                } else {
                    return 0;
                }
            } else if (type_is_float(type)) {
                if (!eval_to_float(&source, type, s->an, &out->bits)) {
                    return 0;
                }
            } else {
                return 0;
            }
            out->type = type;
            return 1;
        }
        if (instr->op == TC_TRUNC) {
            if (!type_is_integer(type) || !type_is_integer(source.type)) {
                return 0;
            }
            out->bits = source.bits & const_mask(type_bits(s->an, type));
            out->type = type;
            return 1;
        }
        if ((!type_is_integer(type) && !type_is_float(type)) ||
            (!type_is_integer(source.type) && !type_is_float(source.type))) {
            return 0;
        }
        target_width = type_bits(s->an, type);
        source_width = type_bits(s->an, source.type);
        if (target_width == 0 || target_width != source_width) {
            return 0;
        }
        out->bits = source.bits & const_mask(target_width);
        out->type = type;
        return 1;
    }
    default:
        return 0;
    }
}
