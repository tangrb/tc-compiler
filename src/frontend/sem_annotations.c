/* TC 0.0.46 SEM support module: sem_annotations.c. */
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


static const char *const tc_func_annotations[] = {
    "unsafe", "safe", "fast", "fast_math", "pure", "readonly",
    "nounwind", "willreturn", "no_overflow", "inline", "noinline"
};

static const char *const tc_param_annotations[] = {
    "nonnull", "no_alias", "align", "range"
};

static void check_func_annotations(Sem *s, const TcParseFunc *func) {
    size_t i;
    size_t j;
    int has_fast = parse_func_has_annotation(func, "fast");
    for (i = 0; i < func->nannotations; i++) {
        const TcParseAnnotation *ann = &func->annotations[i];
        if (!annotation_name_in(ann->name, tc_func_annotations,
                                sizeof(tc_func_annotations) /
                                    sizeof(tc_func_annotations[0]))) {
            sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
            continue;
        }
        if (ann->nargs != 0) {
            sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
            continue;
        }
        for (j = 0; j < i; j++) {
            if (strcmp(func->annotations[j].name, ann->name) == 0) {
                sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
                break;
            }
        }
        if (j < i) {
            continue;
        }
        if (strcmp(ann->name, "unsafe") == 0 ||
            strcmp(ann->name, "safe") == 0 ||
            strcmp(ann->name, "fast") == 0) {
            for (j = 0; j < i; j++) {
                const char *other = func->annotations[j].name;
                if (strcmp(other, "unsafe") == 0 ||
                    strcmp(other, "safe") == 0 ||
                    strcmp(other, "fast") == 0) {
                    sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
                    break;
                }
            }
        } else if (strcmp(ann->name, "inline") == 0) {
            for (j = 0; j < i; j++) {
                if (strcmp(func->annotations[j].name, "noinline") == 0) {
                    sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
                    break;
                }
            }
        } else if (strcmp(ann->name, "noinline") == 0) {
            for (j = 0; j < i; j++) {
                if (strcmp(func->annotations[j].name, "inline") == 0) {
                    sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
                    break;
                }
            }
        } else if (strcmp(ann->name, "fast_math") == 0) {
            if (!has_fast) {
                sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
            }
        } else if (strcmp(ann->name, "pure") == 0 ||
                   strcmp(ann->name, "readonly") == 0 ||
                   strcmp(ann->name, "nounwind") == 0 ||
                   strcmp(ann->name, "willreturn") == 0 ||
                   strcmp(ann->name, "no_overflow") == 0) {
            if (!has_fast) {
                sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
            }
        }
    }
}

/* Resolve one @range endpoint.  Returns 1 with a value, 0 when the value
 * requires the CT evaluator (a valid but unsupported expression form), and
 * -1 after emitting a diagnostic. */
static int annotation_range_endpoint(Sem *s, const TcParseValue *v,
                                     const TcType *param_type,
                                     TcConstInt *out) {
    if (v->kind == TC_PVAL_NAME) {
        TcMember *member = NULL;
        uint32_t module_index = 0;
        const TcType *type =
            check_annotation_const(s, v, 1, &member, &module_index);
        if (type == NULL) {
            return -1;
        }
        if (!tc_type_equal(type, param_type)) {
            sem_diag_simple(s, TC_CE_ANNOTATION, v->span);
            return -1;
        }
        if (!eval_const_decl_int(s->an, module_index, member, out, 0)) {
            return 0;
        }
        return 1;
    }
    if (v->kind != TC_PVAL_INT) {
        sem_diag_simple(s, TC_CE_ANNOTATION, v->span);
        return -1;
    }
    if (!check_literal_expected(s, v, param_type)) {
        return -1;
    }
    out->bits = integer_literal_bits(v, type_bits(s->an, param_type));
    out->type = param_type;
    return 1;
}

static int parse_type_is_integer_scalar(const TcParseType *type) {
    if (type == NULL || type->kind != TC_PTYPE_SCALAR) {
        return 0;
    }
    switch (type->scalar) {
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
        return 1;
    default:
        return 0;
    }
}

static void check_param_annotations(Sem *s, const TcParseParam *param,
                                    TcParam *out, const TcType *param_type,
                                    int fast) {
    size_t a;
    for (a = 0; a < param->nannotations; a++) {
        const TcParseAnnotation *ann = &param->annotations[a];
        size_t j;
        if (!annotation_name_in(ann->name, tc_param_annotations,
                                sizeof(tc_param_annotations) /
                                    sizeof(tc_param_annotations[0]))) {
            sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
            continue;
        }
        if (!fast) {
            sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
            continue;
        }
        for (j = 0; j < a; j++) {
            if (strcmp(param->annotations[j].name, ann->name) == 0) {
                sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
                break;
            }
        }
        if (j < a) {
            continue;
        }
        if (strcmp(ann->name, "nonnull") == 0 ||
            strcmp(ann->name, "no_alias") == 0) {
            if (ann->nargs != 0) {
                sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
                continue;
            }
            if (param_type == NULL) {
                if (param->type.kind == TC_PTYPE_PTR) {
                    continue;
                }
                sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
                continue;
            }
            if (!type_is_ptr(param_type)) {
                sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
                continue;
            }
            if (strcmp(ann->name, "nonnull") == 0) {
                out->flags |= TC_PARAM_NONNULL;
            } else {
                out->flags |= TC_PARAM_NO_ALIAS;
            }
        } else if (strcmp(ann->name, "align") == 0) {
            const TcParseValue *v;
            uint64_t n;
            if (ann->nargs != 1) {
                sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
                continue;
            }
            if (param_type == NULL && param->type.kind != TC_PTYPE_PTR) {
                /* A bare name is a struct type, so the annotation position is
                 * invalid regardless of whether the name resolves.  Only a
                 * syntactic pointer can continue to the N check. */
                sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
                continue;
            }
            if (param_type != NULL && !type_is_ptr(param_type)) {
                sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
                continue;
            }
            v = &ann->args[0];
            if (v->kind == TC_PVAL_NAME) {
                TcMember *member = NULL;
                uint32_t module_index = 0;
                TcConstInt value;
                if (check_annotation_const(s, v, 1, &member,
                                           &module_index) == NULL) {
                    continue;
                }
                if (!eval_const_decl_int(s->an, module_index, member,
                                         &value, 0)) {
                    continue; /* CT-owned expression form */
                }
                n = value.bits;
                if (const_is_negative(s->an, &value) || n == 0 ||
                    (n & (n - 1ull)) != 0) {
                    sem_diag_simple(s, TC_CE_ANNOTATION, v->span);
                    continue;
                }
                if (n > width_max(s->an->W)) {
                    sem_diag_simple(s, TC_CE_ANNOTATION, v->span);
                    continue;
                }
                if (param_type == NULL) {
                    continue;
                }
                out->flags |= TC_PARAM_ALIGN;
                out->align = n;
                continue;
            }
            if (v->kind != TC_PVAL_INT) {
                sem_diag_simple(s, TC_CE_ANNOTATION, v->span);
                continue;
            }
            n = v->int_magnitude;
            if (v->int_negative || n == 0 || (n & (n - 1ull)) != 0) {
                sem_diag_simple(s, TC_CE_ANNOTATION, v->span);
                continue;
            }
            if (n > width_max(s->an->W)) {
                sem_diag_simple(s, TC_CE_ANNOTATION, v->span);
                continue;
            }
            if (param_type == NULL) {
                continue;
            }
            out->flags |= TC_PARAM_ALIGN;
            out->align = n;
        } else if (strcmp(ann->name, "range") == 0) {
            const TcParseValue *lo;
            const TcParseValue *hi;
            if (ann->nargs != 2) {
                sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
                continue;
            }
            if (param_type == NULL) {
                if (param->type.kind == TC_PTYPE_SCALAR &&
                    parse_type_is_integer_scalar(&param->type)) {
                    continue;
                }
                sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
                continue;
            }
            if (!type_is_integer(param_type)) {
                sem_diag_simple(s, TC_CE_ANNOTATION, ann->span);
                continue;
            }
            lo = &ann->args[0];
            hi = &ann->args[1];
            {
                TcConstInt lo_value;
                TcConstInt hi_value;
                int lo_status = annotation_range_endpoint(
                    s, lo, param_type, &lo_value);
                int hi_status = annotation_range_endpoint(
                    s, hi, param_type, &hi_value);
                unsigned width;
                uint64_t mask;
                int bad_order = 0;
                if (lo_status < 0 || hi_status < 0) {
                    continue;
                }
                if (lo_status == 0 || hi_status == 0) {
                    continue; /* CT-owned expression form */
                }
                width = type_bits(s->an, param_type);
                mask = const_mask(width);
                lo_value.bits &= mask;
                hi_value.bits &= mask;
                if (type_is_signed_integer(param_type)) {
                    int64_t l = const_sign_extend_i64(lo_value.bits, width);
                    int64_t h = const_sign_extend_i64(hi_value.bits, width);
                    bad_order = l > h;
                } else {
                    bad_order = lo_value.bits > hi_value.bits;
                }
                if (bad_order) {
                    sem_diag_simple(s, TC_CE_ANNOTATION, hi->span);
                    continue;
                }
                out->flags |= TC_PARAM_RANGE;
                out->lo = lo_value.bits;
                out->hi = hi_value.bits;
            }
        }
    }
}

void check_annotations(TcAnalysis *an) {
    size_t mi;
    for (mi = 0; mi < an->nmodules; mi++) {
        TcModuleSem *module = &an->modules[mi];
        size_t i;
        for (i = 0; i < module->nmembers; i++) {
            TcMember *m = &module->members[i];
            Sem s;
            size_t p;
            int fast;
            if (m->kind != TC_MEM_FUNC) {
                continue;
            }
            memset(&s, 0, sizeof(s));
            s.an = an;
            s.module_index = (uint32_t)mi;
            s.module = module;
            s.func = tc_member_func(m);
            s.ret = m->sig.ret;
            check_func_annotations(&s, tc_member_func(m));
            fast = parse_func_has_annotation(tc_member_func(m), "fast");
            for (p = 0; p < tc_member_func(m)->nparams; p++) {
                check_param_annotations(&s, &tc_member_func(m)->params[p],
                                        &m->sig.params[p],
                                        m->sig.params[p].type, fast);
            }
        }
    }
}
