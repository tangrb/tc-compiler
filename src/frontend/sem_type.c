/* TC 0.0.46 SEM support module: sem_type.c. */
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


static int out_type_is_pointer_like(TcAnalysis *an, const TcType *t);

/* ------------------------------------------------------------------------- */
/* Type syntax resolution and interning.                                     */
/* ------------------------------------------------------------------------- */

static const TcType *resolve_named_type(Sem *s, const TcParseType *type,
                                        TypeCtx ctx) {
    const char *fallback_components[2];
    TcSpan fallback_spans[2];
    const char **components = type->components;
    TcSpan *component_spans = type->component_spans;
    size_t ncomponents = type->ncomponents;
    const char *member_name;
    TcSpan name_span;
    TcSpan base_span;
    TcMember *member = NULL;
    int same_module = 1;
    int qualified = 0;
    if (ncomponents == 0u) {
        fallback_components[0] = type->base;
        fallback_spans[0] = type->span;
        if (type->member == NULL) {
            ncomponents = 1u;
        } else {
            fallback_components[1] = type->member;
            fallback_spans[1] = type->member_span;
            ncomponents = 2u;
        }
        components = fallback_components;
        component_spans = fallback_spans;
    }
    base_span = component_spans[0];
    name_span = component_spans[ncomponents - 1u];
    if (strcmp(type->base, "Self") == 0) {
        if (ncomponents != 2u) {
            sem_diag_simple(s, TC_CE_SYNTAX, base_span);
            return NULL;
        }
        qualified = 1;
        member_name = components[1];
        member = find_member(s->module, member_name);
    } else {
        size_t consumed = 0u;
        TcMember *import = tc_sem_find_import_prefix(
            s->module, components[0], components + 1, ncomponents - 1u,
            &consumed);
        if (import != NULL) {
            size_t remaining = ncomponents - consumed - 1u;
            if (remaining == 0u) {
                sem_diag_simple(s, TC_CE_TYPE_MISMATCH, base_span);
                return NULL;
            }
            if (remaining != 1u) {
                sem_diag_simple(s, TC_CE_UNDEFINED_NAME,
                                component_spans[consumed + 2u]);
                return NULL;
            }
            if (tc_member_import_target(import) == TC_MODULE_NO_TARGET) {
                return NULL;
            }
            same_module = 0;
            qualified = 1;
            member_name = components[consumed + 1u];
            name_span = component_spans[consumed + 1u];
            member = find_member_in(s->an, tc_member_import_target(import),
                                    member_name);
        } else if (ncomponents > 1u) {
            /* `x.T`: the first name is not an imported module.  A known value
             * or module name in a type position is a type mismatch. */
            TcLocal *local = lookup_local(s, components[0]);
            TcMember *value = find_member(s->module, components[0]);
            if (local != NULL || value != NULL) {
                sem_diag_simple(s, TC_CE_TYPE_MISMATCH, base_span);
            } else {
                sem_diag_simple(s, TC_CE_UNDEFINED_NAME, base_span);
            }
            return NULL;
        } else {
            member_name = components[0];
            member = find_member(s->module, member_name);
        }
    }
    if (member == NULL) {
        if (qualified) {
            /* A qualified member that does not exist is unresolved; a
             * same-named local is unrelated (standard §5.6/§6.13). */
            sem_diag_simple(s, TC_CE_UNDEFINED_NAME, name_span);
            return NULL;
        }
        /* A known value/label name in a type position is a type mismatch; an
         * unresolved bare name is UNDEFINED_NAME. */
        TcLocal *local = lookup_local(s, components[0]);
        TcMember *value = find_member(s->module, components[0]);
        int is_label = find_label_index(s, components[0]) >= 0;
        if (local != NULL || is_label ||
            (value != NULL && value->kind != TC_MEM_STRUCT &&
             value->kind != TC_MEM_ENUM)) {
            sem_diag_simple(s, TC_CE_TYPE_MISMATCH, base_span);
        } else {
            sem_diag_simple(s, TC_CE_UNDEFINED_NAME, base_span);
        }
        return NULL;
    }
    if (!same_module && !member->is_public) {
        if ((member->kind == TC_MEM_STRUCT || member->kind == TC_MEM_ENUM) &&
            ctx.public_position) {
            sem_diag_related(s, TC_CE_PRIVATE_TYPE, name_span, member->span);
        } else {
            sem_diag_related(s, TC_CE_PRIVATE_ACCESS, name_span, member->span);
        }
        return NULL;
    }
    if (member->kind != TC_MEM_STRUCT && member->kind != TC_MEM_ENUM) {
        sem_diag_simple(s, TC_CE_TYPE_MISMATCH, name_span);
        return NULL;
    }
    if (!member->is_public && ctx.public_position) {
        sem_diag_related(s, TC_CE_PRIVATE_TYPE, name_span, member->span);
        return NULL;
    }
    if (member->kind == TC_MEM_ENUM) {
        return tc_member_type(member);
    }
    {
        uint32_t id = tc_member_sdef_const(member)->id;
        TcStructSlot *slot = struct_slot(s->an, id);
        if (slot == NULL) {
            return NULL;
        }
        if (ctx.in_struct_field && slot->state != 2) {
            if (slot->state == 1 && id == ctx.self_id) {
                if (ctx.self_allowed) {
                    return tc_member_type(member);
                }
                sem_diag_simple(s, TC_CE_STRUCT_SELF_VALUE, name_span);
                return NULL;
            }
            sem_diag_simple(s, TC_CE_UNDEFINED_NAME, name_span);
            return NULL;
        }
        if (slot->state != 2) {
            sem_diag_simple(s, TC_CE_UNDEFINED_NAME, name_span);
            return NULL;
        }
        return tc_member_type(member);
    }
}

static const TcType *resolve_type(Sem *s, const TcParseType *type,
                                  TypeCtx ctx) {
    if (type == NULL) {
        return NULL;
    }
    switch (type->kind) {
    case TC_PTYPE_SCALAR:
        return tc_type_scalar(s->an->types, type->scalar);
    case TC_PTYPE_VOID:
        return tc_type_scalar(s->an->types, TC_TY_VOID);
    case TC_PTYPE_PTR: {
        TypeCtx inner = ctx;
        const TcType *pointee;
        inner.self_allowed = 1;
        pointee = resolve_type(s, type->pointee, inner);
        if (pointee == NULL) {
            return NULL;
        }
        if (type_is_void(pointee)) {
            sem_diag_simple(s, TC_CE_VOID, type->pointee->span);
            return NULL;
        }
        /* A frozen table only permits read-only lookup: every type argument
         * of an accepted program was already interned by SEM. */
        if (tc_type_table_is_frozen(s->an->types)) {
            return tc_type_ptr_find(s->an->types, pointee);
        }
        return tc_type_ptr(s->an->types, pointee);
    }
    case TC_PTYPE_FNPTR: {
        TypeCtx inner = ctx;
        const TcType *ret;
        const TcType **params;
        size_t n = type->nparams;
        size_t i;
        inner.self_allowed = 1;
        ret = resolve_type(s, type->ret, inner);
        if (ret == NULL) {
            return NULL;
        }
        params = (const TcType **)an_alloc(
            s->an, (n == 0 ? 1u : n) * sizeof(const TcType *));
        for (i = 0; i < n; i++) {
            params[i] = resolve_type(s, type->params[i], inner);
            if (params[i] == NULL) {
                return NULL;
            }
            if (type_is_void(params[i])) {
                sem_diag_simple(s, TC_CE_VOID, type->params[i]->span);
                return NULL;
            }
        }
        if (tc_type_table_is_frozen(s->an->types)) {
            return tc_type_fnptr_find(s->an->types, ret, params, n);
        }
        return tc_type_fnptr(s->an->types, ret, params, n);
    }
    case TC_PTYPE_NAME:
        return resolve_named_type(s, type, ctx);
    default:
        return NULL;
    }
}

/* Resolve a declared type and reject void where a value type is required. */
const TcType *resolve_value_type(Sem *s, const TcParseType *type,
                                        int public_position) {
    TypeCtx ctx;
    const TcType *t;
    ctx.public_position = public_position;
    ctx.in_struct_field = 0;
    ctx.self_allowed = 0;
    ctx.self_id = UINT32_MAX;
    t = resolve_type(s, type, ctx);
    if (t == NULL) {
        return NULL;
    }
    if (type_is_void(t)) {
        sem_diag_simple(s, TC_CE_VOID, type->span);
        return NULL;
    }
    return t;
}

static int read_padding(Sem *s, const TcParseField *field, uint64_t *out) {
    const TcParseAnnotation *ann = &field->padding;
    *out = 0;
    if (!field->has_padding) {
        return 1;
    }
    if (strcmp(ann->name, "padding") != 0 || ann->nargs != 1) {
        /* Non-@padding field annotations and argument counts belong to the
         * annotation validation stage; layout simply has no padding. */
        return 1;
    }
    {
        const TcParseValue *v = &ann->args[0];
        if (v->kind != TC_PVAL_INT || v->int_negative ||
            v->int_unsigned_suffix || v->int_radix != 10) {
            sem_diag_simple(s, TC_CE_CONST_FORM, v->span);
            return 0;
        }
        *out = v->int_magnitude;
    }
    return 1;
}

static int layout_add(TcAnalysis *an, uint64_t *total, uint64_t add) {
    uint64_t max = width_max(an->W);
    if (add > max || *total > max - add) {
        return 0;
    }
    *total += add;
    return 1;
}

/* Dependency-first module order: a DFS postorder puts every imported module
 * before its importers, including diamond cross-edges.  Diagnostics still use
 * module_order; this order only fixes layout/type-definition visits. */
static uint32_t *layout_order(TcAnalysis *an, size_t *nout) {
    unsigned char *visited = (unsigned char *)an_alloc(
        an, an->nmodules == 0 ? 1u : an->nmodules);
    uint32_t *order = (uint32_t *)an_alloc(
        an, (an->nmodules == 0 ? 1u : an->nmodules) * sizeof(uint32_t));
    uint32_t *stack = (uint32_t *)an_alloc(
        an, (an->nmodules == 0 ? 1u : an->nmodules) * sizeof(uint32_t));
    size_t *next = (size_t *)an_alloc(
        an, (an->nmodules == 0 ? 1u : an->nmodules) * sizeof(size_t));
    size_t norder = 0;
    size_t i;
    memset(visited, 0, an->nmodules == 0 ? 1u : an->nmodules);
    for (i = 0; i < an->nmodules; i++) {
        size_t top = 0;
        if (visited[i]) {
            continue;
        }
        visited[i] = 1;
        stack[top] = (uint32_t)i;
        next[top] = 0;
        top++;
        while (top != 0) {
            uint32_t module = stack[top - 1u];
            TcModuleInfo *info = an->modules[module].info;
            if (next[top - 1u] < info->nimports) {
                uint32_t target = info->import_targets[next[top - 1u]++];
                if (target != TC_MODULE_NO_TARGET && target < an->nmodules &&
                    !visited[target]) {
                    visited[target] = 1;
                    stack[top] = target;
                    next[top] = 0;
                    top++;
                }
            } else {
                order[norder++] = module;
                top--;
            }
        }
    }
    *nout = norder;
    return order;
}

void resolve_structs(TcAnalysis *an) {
    uint32_t *order;
    size_t norder = 0;
    size_t oi;
    order = layout_order(an, &norder);
    for (oi = 0; oi < norder; oi++) {
        uint32_t module = order[oi];
        size_t id;
        for (id = 0; id < an->nstructs; id++) {
        TcStructSlot *slot = &an->structs[id];
        if (slot->module != module) {
            continue;
        }
        TcParseStruct *structure = slot->structure;
        TcStructDef *def = slot->def;
        Sem s;
        size_t i;
        SemNameMap first_fields;
        uint64_t total = 0;
        int overflow = 0;
        memset(&s, 0, sizeof(s));
        memset(&first_fields, 0, sizeof(first_fields));
        s.an = an;
        s.module_index = slot->module;
        s.module = &an->modules[slot->module];
        s.public_position = structure->is_public;
        slot->state = 1;
        def->fields = (TcField *)an_alloc(
            an, (structure->nfields == 0 ? 1u : structure->nfields) *
                    sizeof(TcField));
        slot->paddings = (uint64_t *)an_alloc(
            an, (structure->nfields == 0 ? 1u : structure->nfields) *
                    sizeof(uint64_t));
        memset(def->fields, 0,
               (structure->nfields == 0 ? 1u : structure->nfields) *
                   sizeof(TcField));
        def->nfields = structure->nfields;
        if (structure->nfields != 0u) {
            sem_index_status(
                an, tc_name_index_reserve(
                        &an->arena, TC_PERF_INDEX_SEM_FIELD,
                        &slot->field_index, structure->nfields));
        }
        if (structure->nfields == 0) {
            sem_diag_simple(&s, TC_CE_EMPTY_STRUCT, structure->name_span);
        }
        for (i = 0; i < structure->nfields; i++) {
            const TcParseField *field = &structure->fields[i];
            size_t first_index;
            TypeCtx ctx;
            const TcType *field_type;
            uint64_t padding = 0;
            int padding_ok;
            def->fields[i].name = an_strdup(an, field->name);
            def->fields[i].readonly = field->readonly;
            sem_index_status(
                an, tc_name_index_insert(
                        &an->arena, TC_PERF_INDEX_SEM_FIELD,
                        &slot->field_index, sem_field_key, def,
                        structure->nfields, i));
            if (sem_name_map_find(&first_fields, field->name, &first_index)) {
                sem_diag_related(&s, TC_CE_DUPLICATE_FIELD,
                                 field->name_span,
                                 structure->fields[first_index].name_span);
            } else {
                sem_name_map_insert(an, &first_fields, field->name, i);
            }
            if (field->has_padding &&
                strcmp(field->padding.name, "padding") != 0) {
                /* §14.3: the field_padding shape admits one ANNOTATION(INT),
                 * but only @padding is a field annotation (standard §2.6/
                 * §8.6); a non-@padding name is ANNOTATION, not syntax. */
                sem_diag_simple(&s, TC_CE_ANNOTATION, field->padding.span);
            }
            ctx.public_position = structure->is_public;
            ctx.in_struct_field = 1;
            ctx.self_allowed = 0;
            ctx.self_id = (uint32_t)id;
            field_type = resolve_type(&s, &field->type, ctx);
            if (field_type != NULL && type_is_void(field_type)) {
                sem_diag_simple(&s, TC_CE_VOID, field->type.span);
                field_type = NULL;
            }
            def->fields[i].type = field_type;
            padding_ok = read_padding(&s, field, &padding);
            slot->paddings[i] = padding_ok ? padding : 0;
            def->fields[i].padding = padding_ok ? padding : 0;
            def->fields[i].offset = total;
            if (field_type != NULL) {
                int size_ok = 0;
                uint64_t size = type_size(an, field_type, &size_ok);
                if (size_ok && !layout_add(an, &total, size)) {
                    overflow = 1;
                }
            }
            if (!overflow && !layout_add(an, &total, slot->paddings[i])) {
                overflow = 1;
            }
            if (overflow) {
                sem_diag_simple(&s, TC_CE_LAYOUT_OVERFLOW, field->name_span);
                break;
            }
        }
        def->size = overflow ? width_max(an->W) : total;
        slot->state = 2;
        }
    }
}

void resolve_enum_variants(TcAnalysis *an) {
    uint32_t *order;
    size_t norder = 0;
    size_t oi;
    order = layout_order(an, &norder);
    for (oi = 0; oi < norder; oi++) {
        uint32_t module = order[oi];
        size_t id;
        for (id = 0; id < an->nenums; id++) {
            TcEnumSlot *slot = &an->enums[id];
            TcParseEnum *enumeration = slot->enumeration;
            TcEnumDef *def = slot->def;
            Sem s;
            SemNameMap first;
            size_t i;
            memset(&s, 0, sizeof(s));
            memset(&first, 0, sizeof(first));
            if (slot->def->module != module) {
                continue;
            }
            s.an = an;
            s.module_index = module;
            s.module = &an->modules[module];
            s.public_position = enumeration->is_public;
            if (def->nvariants == 0u) {
                sem_diag_simple(&s, TC_CE_EMPTY_ENUM,
                                enumeration->name_span);
            }
            for (i = 0; i < def->nvariants; i++) {
                size_t first_index = 0;
                if (sem_name_map_find(&first, def->variants[i].name,
                                      &first_index)) {
                    sem_diag_related(
                        &s, TC_CE_DUPLICATE_ENUMERATOR,
                        enumeration->variants[i].name_span,
                        enumeration->variants[first_index].name_span);
                } else {
                    sem_name_map_insert(an, &first, def->variants[i].name, i);
                }
                if (enumeration->variants[i].has_value &&
                    def->underlying != NULL) {
                    s.enum_context = def;
                    s.enum_variant_index = i;
                    s.skip_safety = 1;
                    check_const_init(&s, &enumeration->variants[i].value,
                                     def->underlying);
                    s.enum_context = NULL;
                    s.enum_variant_index = 0;
                    s.skip_safety = 0;
                }
            }
        }
    }
}

void resolve_enum_underlyings(TcAnalysis *an) {
    size_t i;
    for (i = 0; i < an->nenums; i++) {
        TcEnumSlot *slot = &an->enums[i];
        TcParseEnum *enumeration = slot->enumeration;
        Sem s;
        memset(&s, 0, sizeof(s));
        s.an = an;
        s.module_index = slot->def->module;
        s.module = &an->modules[slot->def->module];
        s.public_position = enumeration->is_public;
        if (enumeration->underlying.kind == TC_PTYPE_SCALAR) {
            slot->def->underlying = resolve_type(
                &s, &enumeration->underlying,
                (TypeCtx){enumeration->is_public, 0, 0, UINT32_MAX});
        }
        if (slot->def->underlying == NULL ||
            !type_is_fixed_integer(slot->def->underlying)) {
            sem_diag_simple(&s, TC_CE_ENUM_UNDERLYING_TYPE,
                            enumeration->underlying.span);
            slot->def->underlying = NULL;
        }
    }
}

void resolve_signatures(TcAnalysis *an) {
    size_t mi;
    for (mi = 0; mi < an->nmodules; mi++) {
        TcModuleSem *module = &an->modules[mi];
        size_t i;
        for (i = 0; i < module->nmembers; i++) {
            TcMember *m = &module->members[i];
            Sem s;
            TcParseFunc *func;
            size_t p;
            if (m->kind != TC_MEM_FUNC) {
                continue;
            }
            func = tc_member_func(m);
            memset(&s, 0, sizeof(s));
            s.an = an;
            s.module_index = (uint32_t)mi;
            s.module = module;
            m->sig.ret = resolve_type(&s, &func->ret,
                                      (TypeCtx){func->is_public, 0, 0,
                                                UINT32_MAX});
            m->sig.nparams = func->nparams;
            m->sig.params = (TcParam *)an_alloc(
                an, (func->nparams == 0 ? 1u : func->nparams) *
                        sizeof(TcParam));
            memset(m->sig.params, 0,
                   (func->nparams == 0 ? 1u : func->nparams) * sizeof(TcParam));
            for (p = 0; p < func->nparams; p++) {
                const TcType *param_type = resolve_value_type(
                    &s, &func->params[p].type, func->is_public);
                m->sig.params[p].name = an_strdup(an, func->params[p].name);
                m->sig.params[p].type = param_type;
            }
        }
    }
}

void resolve_module_value_types(TcAnalysis *an) {
    size_t mi;
    for (mi = 0; mi < an->nmodules; mi++) {
        TcModuleSem *module = &an->modules[mi];
        size_t i;
        Sem s;
        memset(&s, 0, sizeof(s));
        s.an = an;
        s.module_index = (uint32_t)mi;
        s.module = module;
        for (i = 0; i < module->nmembers; i++) {
            TcMember *m = &module->members[i];
            if (m->kind != TC_MEM_CONST && m->kind != TC_MEM_STATIC) {
                continue;
            }
            tc_member_set_type(m, resolve_value_type(
                &s, &tc_member_value_const(m)->type, m->is_public));
        }
    }
}

/* ------------------------------------------------------------------------- */
/* Literals and conversion matrices.                                         */
/* ------------------------------------------------------------------------- */


TcTypeCat type_cat(TcAnalysis *an, const TcType *t) {
    if (t == NULL) {
        return TC_CAT_INVALID;
    }
    if (type_is_enum(an, t)) {
        return TC_CAT_ENUM;
    }
    switch (t->tag) {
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
        return TC_CAT_INT;
    case TC_TY_F32:
    case TC_TY_F64:
        return TC_CAT_FLOAT;
    case TC_TY_BOOL:
        return TC_CAT_BOOL;
    case TC_TY_PTR:
        return TC_CAT_PTR;
    case TC_TY_FNPTR:
        return TC_CAT_FNPTR;
    case TC_TY_STRUCT:
        return TC_CAT_STRUCT;
    case TC_TY_VOID:
        return TC_CAT_VOID;
    default:
        return TC_CAT_INVALID;
    }
}

static int int_literal_fits(Sem *s, const TcParseValue *v,
                            const TcType *expected) {
    unsigned bits = type_bits(s->an, expected);
    if (v->int_unsigned_suffix) {
        return value_fits_unsigned(v->int_magnitude, 0, bits);
    }
    if (v->int_negative) {
        return value_fits_signed(v->int_magnitude, 1, bits);
    }
    if (type_is_signed_integer(expected)) {
        return value_fits_signed(v->int_magnitude, 0, bits);
    }
    return value_fits_unsigned(v->int_magnitude, 0, bits);
}

int check_literal_expected(Sem *s, const TcParseValue *v,
                                  const TcType *expected) {
    if (expected == NULL) {
        sem_diag_simple(s, TC_CE_LITERAL_TYPE, v->span);
        return 0;
    }
    switch (v->kind) {
    case TC_PVAL_INT:
        if (!type_is_integer(expected)) {
            sem_diag_simple(s, TC_CE_LITERAL_TYPE, v->span);
            return 0;
        }
        if (v->int_unsigned_suffix && type_is_signed_integer(expected)) {
            sem_diag_simple(s, TC_CE_LITERAL_TYPE, v->span);
            return 0;
        }
        if (v->int_negative && !type_is_signed_integer(expected)) {
            sem_diag_simple(s, TC_CE_LITERAL_TYPE, v->span);
            return 0;
        }
        if (!int_literal_fits(s, v, expected) &&
            !(s->enum_context != NULL &&
              tc_type_equal(expected, s->enum_context->underlying))) {
            sem_diag_simple(s, TC_CE_LITERAL_RANGE, v->span);
            return 0;
        }
        return 1;
    case TC_PVAL_FLOAT:
        if (type_is_float(expected) && type_bits(s->an, expected) ==
                                           v->float_width) {
            return 1;
        }
        sem_diag_simple(s, TC_CE_LITERAL_TYPE, v->span);
        return 0;
    case TC_PVAL_INF:
    case TC_PVAL_NAN:
        if (type_is_float(expected)) {
            return 1;
        }
        sem_diag_simple(s, TC_CE_LITERAL_TYPE, v->span);
        return 0;
    case TC_PVAL_BOOL:
        if (type_is_bool(expected)) {
            return 1;
        }
        sem_diag_simple(s, TC_CE_LITERAL_TYPE, v->span);
        return 0;
    case TC_PVAL_NULLPTR:
        if (type_is_ptr(expected) || type_is_fnptr(expected)) {
            return 1;
        }
        sem_diag_simple(s, TC_CE_LITERAL_TYPE, v->span);
        return 0;
    case TC_PVAL_NAME:
    default:
        sem_diag_simple(s, TC_CE_LITERAL_TYPE, v->span);
        return 0;
    }
}

static TcSpan const_ref_span(Sem *s, const TcParseValue *v) {
    if (v->nfields > 0) {
        if (strcmp(v->base, "Self") == 0) {
            return v->field_spans[0];
        }
        {
            size_t consumed = 0u;
            TcMember *import = tc_sem_find_import_prefix(
                s->module, v->base, v->fields, v->nfields, &consumed);
            if (import != NULL && consumed < v->nfields) {
                return v->field_spans[consumed];
            }
        }
    }
    return v->base_span;
}

static int check_const_ref(Sem *s, const TcParseValue *v, Ref *out) {
    Ref ref = resolve_value(s, v);
    if (!ref.ok) {
        return 0;
    }
    if (s->const_context && !ref.is_const) {
        sem_diag_simple(s, TC_CE_CONST_FORM, const_ref_span(s, v));
        return 0;
    }
    if (out != NULL) {
        *out = ref;
    }
    return 1;
}

int check_value_expected(Sem *s, const TcParseValue *v,
                                const TcType *expected,
                                const TcType **out_type) {
    if (out_type != NULL) {
        *out_type = NULL;
    }
    if (v->kind == TC_PVAL_NAME) {
        Ref ref;
        if (!check_const_ref(s, v, &ref)) {
            return 0;
        }
        if (expected != NULL && !tc_type_equal(ref.type, expected)) {
            sem_diag_simple(s, TC_CE_TYPE_MISMATCH, v->base_span);
            return 0;
        }
        if (out_type != NULL) {
            *out_type = ref.type;
        }
        return 1;
    }
    if (!check_literal_expected(s, v, expected)) {
        return 0;
    }
    if (out_type != NULL) {
        *out_type = expected;
    }
    return 1;
}

int check_arg_value(Sem *s, const TcParseArg *arg,
                           const TcType *expected) {
    if (arg->kind != TC_PARG_VALUE) {
        sem_diag_simple(s, TC_CE_OPERAND_COUNT, s->mnemonic_span);
        return 0;
    }
    return check_value_expected(s, tc_parse_arg_value_const(arg), expected, NULL);
}

int check_operand(Sem *s, const TcParseArg *arg, const TcType *expected,
                         const TcType **out_type) {
    if (arg->kind != TC_PARG_VALUE || arg->name != NULL) {
        sem_diag_simple(s, TC_CE_OPERAND_COUNT, s->mnemonic_span);
        return 0;
    }
    return check_value_expected(s, tc_parse_arg_value_const(arg), expected, out_type);
}

static int type_arg_value(const TcParseArg *arg) {
    return arg->kind == TC_PARG_VALUE && tc_parse_arg_value_const(arg)->kind == TC_PVAL_NAME;
}

static void type_from_value(Sem *s, const TcParseValue *value,
                            TcParseType *type) {
    size_t ncomponents = value->nfields + 1u;
    size_t i;
    memset(type, 0, sizeof(*type));
    type->kind = TC_PTYPE_NAME;
    type->components = (const char **)sem_alloc(
        s->an, ncomponents * sizeof(*type->components));
    type->component_spans = (TcSpan *)sem_alloc(
        s->an, ncomponents * sizeof(*type->component_spans));
    type->components[0] = value->base;
    type->component_spans[0] = value->base_span;
    for (i = 0u; i < value->nfields; i++) {
        type->components[i + 1u] = value->fields[i];
        type->component_spans[i + 1u] = value->field_spans[i];
    }
    type->ncomponents = ncomponents;
    type->base = type->components[0];
    type->span = type->component_spans[0];
    if (ncomponents > 1u) {
        type->member = type->components[ncomponents - 1u];
        type->member_span = type->component_spans[ncomponents - 1u];
    }
}

const TcType *check_type_arg(Sem *s, const TcParseArg *arg) {
    TcParseType type;
    if (arg->kind == TC_PARG_TYPE) {
        TypeCtx ctx = {s->public_position, 0, 0, UINT32_MAX};
        return resolve_type(s, tc_parse_arg_type_const(arg), ctx);
    }
    if (!type_arg_value(arg)) {
        sem_diag_simple(s, TC_CE_OPERAND_COUNT, s->mnemonic_span);
        return NULL;
    }
    if (tc_parse_arg_value_const(arg)->nfields != 0u &&
        strcmp(tc_parse_arg_value_const(arg)->base, "Self") == 0) {
        /* Self is a keyword, not an IDENT, so Self.S is not a type argument
         * spelling. */
        sem_diag_simple(s, TC_CE_OPERAND_COUNT, s->mnemonic_span);
        return NULL;
    }
    type_from_value(s, tc_parse_arg_value_const(arg), &type);
    {
        TypeCtx ctx = {s->public_position, 0, 0, UINT32_MAX};
        return resolve_type(s, &type, ctx);
    }
}

static const TcType *resolve_retained_type(TcAnalysis *an, uint32_t module_index,
                                           const TcParseType *type) {
    const TcType *result;
    if (type == NULL) {
        return NULL;
    }
    switch (type->kind) {
    case TC_PTYPE_SCALAR:
        return tc_type_scalar(an->types, type->scalar);
    case TC_PTYPE_VOID:
        return tc_type_scalar(an->types, TC_TY_VOID);
    case TC_PTYPE_PTR: {
        const TcType *pointee = resolve_retained_type(an, module_index,
                                                      type->pointee);
        return pointee == NULL ? NULL : tc_type_ptr_find(an->types, pointee);
    }
    case TC_PTYPE_FNPTR: {
        const TcType *ret = resolve_retained_type(an, module_index, type->ret);
        const TcType **params;
        size_t i;
        if (ret == NULL) {
            return NULL;
        }
        params = (const TcType **)an_alloc(
            an, (type->nparams == 0 ? 1u : type->nparams) *
                    sizeof(const TcType *));
        for (i = 0; i < type->nparams; i++) {
            params[i] = resolve_retained_type(an, module_index, type->params[i]);
            if (params[i] == NULL) {
                return NULL;
            }
        }
        return tc_type_fnptr_find(an->types, ret, params, type->nparams);
    }
    case TC_PTYPE_NAME: {
        const char *fallback_components[2];
        const char **components = type->components;
        size_t ncomponents = type->ncomponents;
        TcMemberRetained *member = NULL;
        if (ncomponents == 0u) {
            fallback_components[0] = type->base;
            if (type->member == NULL) {
                ncomponents = 1u;
            } else {
                fallback_components[1] = type->member;
                ncomponents = 2u;
            }
            components = fallback_components;
        }
        if (strcmp(components[0], "Self") == 0) {
            if (ncomponents != 2u) {
                return NULL;
            }
            member = tc_sem_find_retained_member_in(an, module_index,
                                                    components[1]);
        } else {
            size_t consumed = 0u;
            TcMemberRetained *import = tc_sem_find_retained_import_prefix(
                &an->modules[module_index], components[0], components + 1u,
                ncomponents - 1u, &consumed);
            if (import != NULL) {
                if (ncomponents - consumed - 1u != 1u ||
                    tc_member_retained_import_target(import) ==
                        TC_MODULE_NO_TARGET) {
                    return NULL;
                }
                member = tc_sem_find_retained_member_in(
                    an, tc_member_retained_import_target(import),
                    components[consumed + 1u]);
            } else if (ncomponents == 1u) {
                member = tc_sem_find_retained_member_in(an, module_index,
                                                        components[0]);
            } else {
                return NULL;
            }
        }
        if (member == NULL ||
            (member->kind != TC_MEM_STRUCT && member->kind != TC_MEM_ENUM)) {
            return NULL;
        }
        result = tc_member_retained_type(member);
        return result;
    }
    default:
        return NULL;
    }
}

static void retained_type_from_value(TcAnalysis *an, const TcParseValue *value,
                                     TcParseType *type) {
    size_t ncomponents = value->nfields + 1u;
    size_t i;
    memset(type, 0, sizeof(*type));
    type->kind = TC_PTYPE_NAME;
    type->components = (const char **)an_alloc(
        an, ncomponents * sizeof(*type->components));
    type->component_spans = (TcSpan *)an_alloc(
        an, ncomponents * sizeof(*type->component_spans));
    type->components[0] = value->base;
    type->component_spans[0] = value->base_span;
    for (i = 0u; i < value->nfields; i++) {
        type->components[i + 1u] = value->fields[i];
        type->component_spans[i + 1u] = value->field_spans[i];
    }
    type->ncomponents = ncomponents;
    type->base = type->components[0];
    type->span = type->component_spans[0];
    if (ncomponents > 1u) {
        type->member = type->components[ncomponents - 1u];
        type->member_span = type->component_spans[ncomponents - 1u];
    }
}

const TcType *tc_sem_resolve_type_arg(TcAnalysis *an, uint32_t module_index,
                                      const TcParseArg *arg) {
    if (an == NULL || arg == NULL || module_index >= an->nmodules) {
        return NULL;
    }
    if (arg->kind == TC_PARG_TYPE) {
        return resolve_retained_type(an, module_index,
                                     tc_parse_arg_type_const(arg));
    }
    if (arg->kind != TC_PARG_VALUE ||
        tc_parse_arg_value_const(arg)->kind != TC_PVAL_NAME) {
        return NULL;
    }
    {
        const TcParseValue *value = tc_parse_arg_value_const(arg);
        TcParseType type;
        if (value->nfields != 0u && strcmp(value->base, "Self") == 0) {
            return NULL;
        }
        retained_type_from_value(an, value, &type);
        return resolve_retained_type(an, module_index, &type);
    }
}

/* Construct the fnptr<sig> for a directly referenced function. */
const TcType *function_pointer_type(TcAnalysis *an, const TcFuncSig *sig) {
    const TcType **params;
    size_t i;
    if (sig->ret == NULL) {
        return NULL;
    }
    params = (const TcType **)an_alloc(
        an, (sig->nparams == 0 ? 1u : sig->nparams) * sizeof(const TcType *));
    for (i = 0; i < sig->nparams; i++) {
        if (sig->params[i].type == NULL) {
            return NULL;
        }
        params[i] = sig->params[i].type;
    }
    return tc_type_fnptr(an->types, sig->ret, params, sig->nparams);
}

TcMember *resolve_function_arg(Sem *s, const TcParseArg *arg,
                                      TcSpan *name_span) {
    const TcParseValue *v;
    TcMember *target;
    int imported = 0;
    if (arg->kind != TC_PARG_VALUE || tc_parse_arg_value_const(arg)->kind != TC_PVAL_NAME) {
        sem_diag_simple(s, TC_CE_OPERAND_COUNT, s->mnemonic_span);
        return NULL;
    }
    v = tc_parse_arg_value_const(arg);
    *name_span = v->nfields == 0u ? v->base_span
                                 : v->field_spans[v->nfields - 1u];
    if (strcmp(v->base, "Self") == 0) {
        if (v->nfields != 1u) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, s->mnemonic_span);
            return NULL;
        }
        *name_span = v->field_spans[0];
        target = find_member(s->module, v->fields[0]);
    } else {
        size_t consumed = 0u;
        TcMember *import = tc_sem_find_import_prefix(
            s->module, v->base, v->fields, v->nfields, &consumed);
        if (import == NULL || v->nfields - consumed != 1u ||
            tc_member_import_target(import) == TC_MODULE_NO_TARGET) {
            sem_diag_simple(s, TC_CE_UNDEFINED_FUNCTION, *name_span);
            return NULL;
        }
        imported = 1;
        *name_span = v->field_spans[consumed];
        target = find_member_in(s->an, tc_member_import_target(import),
                                v->fields[consumed]);
    }
    if (target == NULL) {
        sem_diag_simple(s, TC_CE_UNDEFINED_FUNCTION, *name_span);
        return NULL;
    }
    /* A private imported member is PRIVATE_ACCESS even if its kind is not a
     * function; §4.11.3 forbids downgrading it to UNDEFINED_FUNCTION. */
    if (imported && !target->is_public) {
        sem_diag_related(s, TC_CE_PRIVATE_ACCESS, *name_span, target->span);
        return NULL;
    }
    if (target->kind != TC_MEM_FUNC) {
        sem_diag_simple(s, TC_CE_UNDEFINED_FUNCTION, *name_span);
        return NULL;
    }
    return target;
}

/* Unsuffixed integer literal source type for cast/trunc is int64; `u` is
 * uint64 (standard §6.6.3). */
int literal_source_integer(Sem *s, const TcParseValue *v,
                                  const TcType **out_type, int *out_negative) {
    const TcType *source;
    unsigned bits = 64;
    int negative = v->int_negative;
    source = tc_type_scalar(s->an->types, negative ? TC_TY_I64 : TC_TY_U64);
    if (!v->int_unsigned_suffix) {
        source = tc_type_scalar(s->an->types, TC_TY_I64);
        if (!value_fits_signed(v->int_magnitude, negative, bits)) {
            sem_diag_simple(s, TC_CE_LITERAL_RANGE, v->span);
            return 0;
        }
    } else {
        if (!value_fits_unsigned(v->int_magnitude, 0, bits)) {
            sem_diag_simple(s, TC_CE_LITERAL_RANGE, v->span);
            return 0;
        }
    }
    *out_type = source;
    if (out_negative != NULL) {
        *out_negative = negative;
    }
    return 1;
}

static int scalar_for_bits(Sem *s, unsigned bits, int is_signed,
                           const TcType **out) {
    TcTypeTag tag;
    switch (bits) {
    case 8: tag = is_signed ? TC_TY_I8 : TC_TY_U8; break;
    case 16: tag = is_signed ? TC_TY_I16 : TC_TY_U16; break;
    case 32: tag = is_signed ? TC_TY_I32 : TC_TY_U32; break;
    case 64: tag = is_signed ? TC_TY_I64 : TC_TY_U64; break;
    default: return 0;
    }
    *out = tc_type_scalar(s->an->types, tag);
    return 1;
}

static int bitcast_category_allowed(TcTypeCat src, TcTypeCat dst) {
    switch (src) {
    case TC_CAT_INT:
        return dst == TC_CAT_INT || dst == TC_CAT_FLOAT || dst == TC_CAT_PTR ||
               dst == TC_CAT_FNPTR;
    case TC_CAT_FLOAT:
        return dst == TC_CAT_INT || dst == TC_CAT_FLOAT;
    case TC_CAT_PTR:
        return dst == TC_CAT_PTR || dst == TC_CAT_INT;
    case TC_CAT_FNPTR:
        return dst == TC_CAT_FNPTR || dst == TC_CAT_INT;
    default:
        return 0;
    }
}

const TcType *check_cast(Sem *s, const TcParseInstr *instr) {
    const TcType *target;
    TcTypeCat tc;
    const TcType *source = NULL;
    const TcParseArg *arg;
    if (instr->nargs != 2) {
        sem_diag_simple(s, TC_CE_OPERAND_COUNT, instr->span);
        return NULL;
    }
    arg = &instr->args[1];
    target = check_type_arg(s, &instr->args[0]);
    if (target == NULL) {
        return NULL;
    }
    tc = type_cat(s->an, target);
    if (tc == TC_CAT_VOID) {
        sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
        return NULL;
    }
    if (tc != TC_CAT_INT && tc != TC_CAT_FLOAT && tc != TC_CAT_BOOL) {
        sem_diag_simple(s, TC_CE_TYPE_MISMATCH, instr->args[0].span);
        return NULL;
    }
    if (arg->kind == TC_PARG_VALUE && tc_parse_arg_value_const(arg)->kind != TC_PVAL_NAME) {
        switch (tc_parse_arg_value_const(arg)->kind) {
        case TC_PVAL_INT:
            if (!literal_source_integer(s, tc_parse_arg_value_const(arg), &source, NULL)) {
                return NULL;
            }
            break;
        case TC_PVAL_FLOAT:
            source = tc_type_scalar(s->an->types,
                                    tc_parse_arg_value_const(arg)->float_width == 32 ? TC_TY_F32
                                                                 : TC_TY_F64);
            break;
        case TC_PVAL_INF:
        case TC_PVAL_NAN:
            if (!type_is_float(target)) {
                sem_diag_simple(s, TC_CE_LITERAL_TYPE, tc_parse_arg_value_const(arg)->span);
                return NULL;
            }
            source = target;
            break;
        case TC_PVAL_BOOL:
            source = tc_type_scalar(s->an->types, TC_TY_BOOL);
            break;
        case TC_PVAL_NULLPTR:
        default:
            sem_diag_simple(s, TC_CE_LITERAL_TYPE, tc_parse_arg_value_const(arg)->span);
            return NULL;
        }
        if (out_type_is_pointer_like(s->an, source)) {
            sem_diag_simple(s, TC_CE_TYPE_MISMATCH, tc_parse_arg_value_const(arg)->span);
            return NULL;
        }
    } else {
        if (arg->kind != TC_PARG_VALUE || arg->name != NULL) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, s->mnemonic_span);
            return NULL;
        }
        {
            Ref ref;
            if (!check_const_ref(s, tc_parse_arg_value_const(arg), &ref)) {
                return NULL;
            }
            source = ref.type;
        }
        if (type_cat(s->an, source) != TC_CAT_INT &&
            type_cat(s->an, source) != TC_CAT_FLOAT &&
            type_cat(s->an, source) != TC_CAT_BOOL &&
            type_cat(s->an, source) != TC_CAT_ENUM) {
            sem_diag_simple(s, TC_CE_TYPE_MISMATCH, arg->span);
            return NULL;
        }
        if (type_cat(s->an, source) == TC_CAT_ENUM) {
            TcEnumDef *def = enum_def_for_type(s->an, source);
            if (def == NULL || !tc_type_equal(def->underlying, target)) {
                sem_diag_simple(s, TC_CE_TYPE_MISMATCH, arg->span);
                return NULL;
            }
        }
    }
    (void)source;
    return target;
}

static int out_type_is_pointer_like(TcAnalysis *an, const TcType *t) {
    return type_is_ptr(t) || type_is_fnptr(t) || type_is_struct(an, t);
}

const TcType *check_trunc(Sem *s, const TcParseInstr *instr) {
    const TcType *target;
    const TcType *source = NULL;
    const TcParseArg *arg;
    unsigned target_bits;
    unsigned source_bits;
    if (instr->nargs != 2) {
        sem_diag_simple(s, TC_CE_OPERAND_COUNT, instr->span);
        return NULL;
    }
    arg = &instr->args[1];
    target = check_type_arg(s, &instr->args[0]);
    if (target == NULL) {
        return NULL;
    }
    if (type_is_void(target)) {
        sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
        return NULL;
    }
    if (!type_is_integer(target)) {
        sem_diag_simple(s, TC_CE_TYPE_MISMATCH, instr->args[0].span);
        return NULL;
    }
    if (arg->kind == TC_PARG_VALUE && tc_parse_arg_value_const(arg)->kind != TC_PVAL_NAME) {
        if (tc_parse_arg_value_const(arg)->kind != TC_PVAL_INT) {
            sem_diag_simple(s, TC_CE_LITERAL_TYPE, tc_parse_arg_value_const(arg)->span);
            return NULL;
        }
        if (!literal_source_integer(s, tc_parse_arg_value_const(arg), &source, NULL)) {
            return NULL;
        }
    } else {
        Ref ref;
        if (arg->kind != TC_PARG_VALUE || arg->name != NULL) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, s->mnemonic_span);
            return NULL;
        }
        if (!check_const_ref(s, tc_parse_arg_value_const(arg), &ref)) {
            return NULL;
        }
        if (!type_is_integer(ref.type)) {
            sem_diag_simple(s, TC_CE_TYPE_MISMATCH, arg->span);
            return NULL;
        }
        source = ref.type;
    }
    target_bits = type_bits(s->an, target);
    source_bits = type_bits(s->an, source);
    if (target_bits >= source_bits) {
        sem_diag_simple(s, TC_CE_TRUNC_WIDTH, instr->args[0].span);
        return NULL;
    }
    return target;
}

const TcType *check_bitcast(Sem *s, const TcParseInstr *instr,
                                   int *unsafe_out) {
    const TcType *target;
    const TcType *source = NULL;
    const TcParseArg *arg;
    TcTypeCat sc;
    TcTypeCat tc;
    unsigned target_bits;
    unsigned source_bits;
    if (instr->nargs != 2) {
        sem_diag_simple(s, TC_CE_OPERAND_COUNT, instr->span);
        return NULL;
    }
    arg = &instr->args[1];
    target = check_type_arg(s, &instr->args[0]);
    if (target == NULL) {
        return NULL;
    }
    tc = type_cat(s->an, target);
    if (tc == TC_CAT_VOID) {
        sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
        return NULL;
    }
    if (arg->kind == TC_PARG_VALUE && tc_parse_arg_value_const(arg)->kind != TC_PVAL_NAME) {
        const TcParseValue *v = tc_parse_arg_value_const(arg);
        if (v->kind == TC_PVAL_NULLPTR) {
            sem_diag_simple(s, TC_CE_LITERAL_TYPE, v->span);
            return NULL;
        }
        if (v->kind == TC_PVAL_INT) {
            unsigned width;
            if (tc == TC_CAT_INT) {
                width = type_bits(s->an, target);
            } else if (tc == TC_CAT_PTR || tc == TC_CAT_FNPTR) {
                width = s->an->W;
            } else if (tc == TC_CAT_FLOAT) {
                width = type_bits(s->an, target);
            } else {
                sem_diag_simple(s, TC_CE_TYPE_MISMATCH, v->span);
                return NULL;
            }
            if (!scalar_for_bits(s, width, !v->int_unsigned_suffix, &source)) {
                sem_diag_simple(s, TC_CE_TYPE_MISMATCH, v->span);
                return NULL;
            }
            if (v->int_unsigned_suffix
                    ? !value_fits_unsigned(v->int_magnitude, 0, width)
                    : !value_fits_signed(v->int_magnitude, v->int_negative,
                                         width)) {
                sem_diag_simple(s, TC_CE_LITERAL_RANGE, v->span);
                return NULL;
            }
        } else if (v->kind == TC_PVAL_FLOAT) {
            source = tc_type_scalar(s->an->types,
                                    v->float_width == 32 ? TC_TY_F32 : TC_TY_F64);
        } else if (v->kind == TC_PVAL_INF || v->kind == TC_PVAL_NAN) {
            unsigned width;
            if (tc == TC_CAT_BOOL || tc == TC_CAT_STRUCT || tc == TC_CAT_VOID) {
                sem_diag_simple(s, TC_CE_TYPE_MISMATCH, v->span);
                return NULL;
            }
            width = tc == TC_CAT_FNPTR || tc == TC_CAT_PTR
                        ? s->an->W
                        : type_bits(s->an, target);
            if (width == 32) {
                source = tc_type_scalar(s->an->types, TC_TY_F32);
            } else if (width == 64) {
                source = tc_type_scalar(s->an->types, TC_TY_F64);
            } else {
                sem_diag_simple(s, TC_CE_BITCAST_WIDTH, v->span);
                return NULL;
            }
        } else if (v->kind == TC_PVAL_BOOL) {
            source = tc_type_scalar(s->an->types, TC_TY_BOOL);
        } else {
            sem_diag_simple(s, TC_CE_LITERAL_TYPE, v->span);
            return NULL;
        }
    } else {
        Ref ref;
        if (arg->kind != TC_PARG_VALUE || arg->name != NULL) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, s->mnemonic_span);
            return NULL;
        }
        if (!check_const_ref(s, tc_parse_arg_value_const(arg), &ref)) {
            return NULL;
        }
        source = ref.type;
    }
    sc = type_cat(s->an, source);
    if (!bitcast_category_allowed(sc, tc)) {
        sem_diag_simple(s, TC_CE_TYPE_MISMATCH, arg->span);
        return NULL;
    }
    if (sc == TC_CAT_FNPTR && tc == TC_CAT_FNPTR) {
        if (!tc_type_equal(source, target)) {
            sem_diag_simple(s, TC_CE_TYPE_MISMATCH, arg->span);
            return NULL;
        }
    }
    source_bits = type_bits(s->an, source);
    target_bits = type_bits(s->an, target);
    if (source_bits == 0 || target_bits == 0 || source_bits != target_bits) {
        sem_diag_simple(s, TC_CE_BITCAST_WIDTH, arg->span);
        return NULL;
    }
    /* §9.2: pointer<->integer and fnptr<->integer bit reinterpretation is
     * unsafe; numeric, ptr<->ptr and same-signature fnptr<->fnptr are safe. */
    *unsafe_out = (sc == TC_CAT_INT &&
                   (tc == TC_CAT_PTR || tc == TC_CAT_FNPTR)) ||
                  ((sc == TC_CAT_PTR || sc == TC_CAT_FNPTR) &&
                   tc == TC_CAT_INT);
    return target;
}
