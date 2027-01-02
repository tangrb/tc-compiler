/* TC 0.0.46 SEM support module: sem_check.c. */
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


/* ------------------------------------------------------------------------- */
/* Instruction shape and type checking.                                      */
/* ------------------------------------------------------------------------- */

static int is_arith3(TcOpcode op) {
    return op == TC_ADD || op == TC_SUB || op == TC_MUL;
}

static int is_divmod(TcOpcode op) { return op == TC_DIV || op == TC_MOD; }

static int is_negabs(TcOpcode op) { return op == TC_NEG || op == TC_ABS; }

static int is_compare(TcOpcode op) {
    return op == TC_EQ || op == TC_NE || op == TC_LT || op == TC_LE ||
           op == TC_GT || op == TC_GE;
}

static int is_bitop(TcOpcode op) {
    return op == TC_AND || op == TC_OR || op == TC_XOR || op == TC_NOT;
}

static TcSpan suffix_span(const TcParseInstr *instr) {
    return instr->has_suffix ? instr->suffix_span : instr->span;
}

static int check_mode(Sem *s, const TcParseInstr *instr, const TcType *type,
                      int *type_family_ok) {
    TcOpMode mode = instr->mode;
    TcTypeCat cat = type_cat(s->an, type);
    *type_family_ok = 1;
    /* Type-family validity is decided before suffix applicability so a
     * pointer/struct/bool operand is TYPE_MISMATCH even when the suffix would
     * also be misplaced. */
    if (is_arith3(instr->op) || is_divmod(instr->op) ||
        is_negabs(instr->op)) {
        if (cat != TC_CAT_INT && cat != TC_CAT_FLOAT) {
            *type_family_ok = 0;
            return 0;
        }
    } else if (instr->op == TC_SHL || instr->op == TC_SHR) {
        if (cat != TC_CAT_INT) {
            *type_family_ok = 0;
            return 0;
        }
    } else if (is_bitop(instr->op)) {
        if (cat != TC_CAT_INT && cat != TC_CAT_BOOL) {
            *type_family_ok = 0;
            return 0;
        }
    } else if (is_compare(instr->op)) {
        if (cat != TC_CAT_INT && cat != TC_CAT_FLOAT && cat != TC_CAT_ENUM &&
            !(cat == TC_CAT_BOOL &&
              (instr->op == TC_EQ || instr->op == TC_NE))) {
            *type_family_ok = 0;
            return 0;
        }
    }
    if (mode == TC_NSW || mode == TC_NUW) {
        /* §10.9: type/sign mismatch is MODE; a legal integer base outside
         * @fast is ANNOTATION.  The more specific mismatch is checked first
         * when both conditions hold. */
        if (!type_is_integer(type)) {
            sem_diag_simple(s, TC_CE_MODE, suffix_span(instr));
            return 0;
        }
        if (type_is_signed_integer(type) && mode == TC_NUW) {
            sem_diag_simple(s, TC_CE_MODE, suffix_span(instr));
            return 0;
        }
        if (!type_is_signed_integer(type) && mode == TC_NSW) {
            sem_diag_simple(s, TC_CE_MODE, suffix_span(instr));
            return 0;
        }
        if (!s->fast) {
            sem_diag_simple(s, TC_CE_ANNOTATION, suffix_span(instr));
            return 0;
        }
    }
    if (is_arith3(instr->op)) {
        if (cat == TC_CAT_FLOAT) {
            if (mode == TC_STRICT || mode == TC_IEEE) {
                return 1;
            }
            sem_diag_simple(s, TC_CE_MODE, suffix_span(instr));
            return 0;
        }
        if (mode == TC_STRICT) {
            return 1;
        }
        if (mode == TC_WRAP) {
            if (!type_is_signed_integer(type)) {
                sem_diag_simple(s, TC_CE_MODE, suffix_span(instr));
                return 0;
            }
            return 1;
        }
        if (mode == TC_NSW || mode == TC_NUW) {
            return 1;
        }
        sem_diag_simple(s, TC_CE_MODE, suffix_span(instr));
        return 0;
    }
    if (is_divmod(instr->op)) {
        if (cat == TC_CAT_FLOAT) {
            if (mode == TC_STRICT || mode == TC_IEEE) {
                return 1;
            }
        } else if (mode == TC_STRICT) {
            return 1;
        }
        sem_diag_simple(s, TC_CE_MODE, suffix_span(instr));
        return 0;
    }
    if (is_negabs(instr->op)) {
        if (cat == TC_CAT_FLOAT && mode == TC_STRICT) {
            return 1;
        }
        if (cat == TC_CAT_INT) {
            if (mode == TC_STRICT) {
                return 1;
            }
            if (instr->op == TC_NEG && mode == TC_WRAP &&
                type_is_signed_integer(type)) {
                return 1;
            }
        }
        sem_diag_simple(s, TC_CE_MODE, suffix_span(instr));
        return 0;
    }
    if (instr->op == TC_SHL || instr->op == TC_SHR) {
        if (instr->op == TC_SHL) {
            if (mode == TC_STRICT || mode == TC_WRAP || mode == TC_NSW ||
                mode == TC_NUW) {
                return 1;
            }
        } else if (mode == TC_STRICT) {
            return 1;
        }
        sem_diag_simple(s, TC_CE_MODE, suffix_span(instr));
        return 0;
    }
    if (is_bitop(instr->op) || is_compare(instr->op)) {
        if (mode == TC_STRICT) {
            return 1;
        }
        sem_diag_simple(s, TC_CE_MODE, suffix_span(instr));
        return 0;
    }
    return 1;
}

static const TcType *check_arith(Sem *s, const TcParseInstr *instr) {
    const TcType *type;
    size_t operands;
    int family_ok = 1;
    if (instr->nargs < 1) {
        sem_diag_simple(s, TC_CE_OPERAND_COUNT, instr->span);
        return NULL;
    }
    type = check_type_arg(s, &instr->args[0]);
    if (type == NULL) {
        return NULL;
    }
    if (type_is_void(type)) {
        sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
        return NULL;
    }
    operands = instr->nargs - 1u;
    {
        size_t expected = (instr->op == TC_NEG || instr->op == TC_ABS ||
                           instr->op == TC_NOT)
                              ? 1u
                              : 2u;
        if (operands != expected) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, instr->span);
            return NULL;
        }
    }
    if (!check_mode(s, instr, type, &family_ok)) {
        if (!family_ok) {
            sem_diag_simple(s, TC_CE_TYPE_MISMATCH, instr->args[0].span);
        }
        return NULL;
    }
    {
        size_t i;
        for (i = 1; i < instr->nargs; i++) {
            if (!check_operand(s, &instr->args[i], type, NULL)) {
                return NULL;
            }
        }
    }
    return is_compare(instr->op)
               ? tc_type_scalar(s->an->types, TC_TY_BOOL)
               : type;
}

static const TcType *check_make(Sem *s, const TcParseInstr *instr) {
    const TcType *type;
    TcStructSlot *slot;
    const TcStructDef *def;
    size_t nfields = instr->nargs > 0 ? instr->nargs - 1u : 0;
    size_t i;
    int any_named = 0;
    int any_positional = 0;
    uint32_t site_id = ++s->an->next_site_id;
    if (instr->nargs < 1) {
        sem_diag_simple(s, TC_CE_OPERAND_COUNT, instr->span);
        return NULL;
    }
    if (instr->args[0].name != NULL) {
        sem_diag_simple(s, TC_CE_OPERAND_COUNT, instr->span);
        return NULL;
    }
    type = check_type_arg(s, &instr->args[0]);
    if (type == NULL) {
        return NULL;
    }
    if (type_is_void(type)) {
        sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
        return NULL;
    }
    if (!type_is_struct(s->an, type)) {
        sem_diag_simple(s, TC_CE_TYPE_MISMATCH, instr->args[0].span);
        return NULL;
    }
    slot = struct_slot(s->an, type->struct_.struct_id);
    if (slot == NULL || slot->state != 2) {
        return NULL;
    }
    def = slot->def;
    for (i = 1; i < instr->nargs; i++) {
        if (instr->args[i].name != NULL) {
            any_named = 1;
        } else {
            any_positional = 1;
        }
    }
    if (any_named) {
        /* duplicate -> unknown first, also for mixed forms (standard §6.2.7/
         * §12.2 #10). */
        for (i = 1; i < instr->nargs; i++) {
            size_t g;
            if (instr->args[i].name == NULL) {
                continue;
            }
            for (g = 1; g < i; g++) {
                if (instr->args[g].name != NULL &&
                    strcmp(instr->args[g].name, instr->args[i].name) == 0) {
                    sem_diag(s, TC_CE_DUPLICATE_FIELD, instr->args[i].span,
                             &instr->args[g].span, TC_DIAG_ORIGIN_CONSTRUCT,
                             TC_DIAG_SITE_MAKE, TC_DIAG_PHASE_ARGUMENTS,
                             site_id);
                    return NULL;
                }
            }
        }
        for (i = 1; i < instr->nargs; i++) {
            if (instr->args[i].name != NULL &&
                find_struct_field(s->an, def, instr->args[i].name) == NULL) {
                sem_diag(s, TC_CE_UNKNOWN_FIELD, instr->args[i].span, NULL,
                         TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_MAKE,
                         TC_DIAG_PHASE_ARGUMENTS, site_id);
                return NULL;
            }
        }
    }
    if (any_named && any_positional) {
        size_t positional = 0;
        int *covered = (int *)an_alloc(
            s->an, (def->nfields == 0 ? 1u : def->nfields) * sizeof(int));
        memset(covered, 0,
               (def->nfields == 0 ? 1u : def->nfields) * sizeof(int));
        for (i = 1; i < instr->nargs; i++) {
            if (instr->args[i].name == NULL) {
                positional++;
            }
        }
        if (positional > def->nfields) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, instr->span);
            return NULL;
        }
        for (i = 0; i < positional; i++) {
            covered[i] = 1;
        }
        for (i = 1; i < instr->nargs; i++) {
            const TcField *f;
            size_t fi;
            if (instr->args[i].name == NULL) {
                continue;
            }
            f = find_struct_field(s->an, def, instr->args[i].name);
            for (fi = 0; fi < def->nfields; fi++) {
                if (&def->fields[fi] == f) {
                    covered[fi] = 1;
                    break;
                }
            }
        }
        for (i = 0; i < def->nfields; i++) {
            if (!covered[i]) {
                sem_diag(s, TC_CE_MISSING_FIELD, instr->args[0].span, NULL,
                         TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_MAKE,
                         TC_DIAG_PHASE_ARGUMENTS, site_id);
                return NULL;
            }
        }
        for (i = 1; i < instr->nargs; i++) {
            if (instr->args[i].name != NULL) {
                /* Mixed form: the named field is the locatable offender
                 * (standard §12.5.1 names a field/argument name). */
                sem_diag(s, TC_CE_FIELD_ORDER, instr->args[i].span, NULL,
                         TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_MAKE,
                         TC_DIAG_PHASE_ARGUMENTS, site_id);
                return NULL;
            }
        }
        return NULL;
    }
    if (any_named) {
        if (instr->nargs - 1u < def->nfields) {
            sem_diag(s, TC_CE_MISSING_FIELD, instr->args[0].span, NULL,
                     TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_MAKE,
                     TC_DIAG_PHASE_ARGUMENTS, site_id);
            return NULL;
        }
        if (instr->nargs - 1u > def->nfields) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, instr->span);
            return NULL;
        }
        for (i = 1; i < instr->nargs; i++) {
            const TcField *f =
                find_struct_field(s->an, def, instr->args[i].name);
            if (f != &def->fields[i - 1u]) {
                sem_diag(s, TC_CE_FIELD_ORDER, instr->args[i].span, NULL,
                         TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_MAKE,
                         TC_DIAG_PHASE_ARGUMENTS, site_id);
                return NULL;
            }
        }
        for (i = 1; i < instr->nargs; i++) {
            if (!check_arg_value(s, &instr->args[i],
                                 def->fields[i - 1u].type)) {
                return NULL;
            }
        }
        return type;
    }
    /* Positional fields. */
    if (nfields > def->nfields) {
        sem_diag_simple(s, TC_CE_OPERAND_COUNT, instr->span);
        return NULL;
    }
    if (nfields < def->nfields) {
        sem_diag(s, TC_CE_MISSING_FIELD, instr->args[0].span, NULL,
                 TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_MAKE,
                 TC_DIAG_PHASE_ARGUMENTS, site_id);
        return NULL;
    }
    for (i = 0; i < nfields; i++) {
        if (!check_operand(s, &instr->args[i + 1u], def->fields[i].type,
                           NULL)) {
            return NULL;
        }
    }
    return type;
}

static const TcType *check_call_args(Sem *s, const TcParseInstr *instr,
                                     const TcFuncSig *sig, size_t first_arg,
                                     int indirect, uint32_t site_id,
                                     const TcParseFunc *callee) {
    size_t nargs = instr->nargs - first_arg;
    size_t i;
    int any_named = 0;
    int any_positional = 0;
    for (i = first_arg; i < instr->nargs; i++) {
        if (instr->args[i].name != NULL) {
            any_named = 1;
        } else {
            any_positional = 1;
        }
    }
    if (indirect && any_named) {
        for (i = first_arg; i < instr->nargs; i++) {
            if (instr->args[i].name != NULL) {
                sem_diag(s, TC_CE_UNKNOWN_ARGUMENT, instr->args[i].span, NULL,
                         TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_CALL,
                         TC_DIAG_PHASE_ARGUMENTS, site_id);
                return NULL;
            }
        }
    }
    if (any_named) {
        /* duplicate -> unknown first, also for mixed forms (§12.2 #10). */
        for (i = first_arg; i < instr->nargs; i++) {
            size_t g;
            if (instr->args[i].name == NULL) {
                continue;
            }
            for (g = first_arg; g < i; g++) {
                if (instr->args[g].name != NULL &&
                    strcmp(instr->args[g].name, instr->args[i].name) == 0) {
                    sem_diag(s, TC_CE_DUPLICATE_ARGUMENT, instr->args[i].span,
                             &instr->args[g].span, TC_DIAG_ORIGIN_CONSTRUCT,
                             TC_DIAG_SITE_CALL, TC_DIAG_PHASE_ARGUMENTS,
                             site_id);
                    return NULL;
                }
            }
        }
        for (i = first_arg; i < instr->nargs; i++) {
            size_t p;
            int found = 0;
            if (instr->args[i].name == NULL) {
                continue;
            }
            for (p = 0; p < sig->nparams; p++) {
                if (strcmp(sig->params[p].name, instr->args[i].name) == 0) {
                    found = 1;
                    break;
                }
            }
            if (!found) {
                sem_diag(s, TC_CE_UNKNOWN_ARGUMENT, instr->args[i].span, NULL,
                         TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_CALL,
                         TC_DIAG_PHASE_ARGUMENTS, site_id);
                return NULL;
            }
        }
    }
    if (any_named && any_positional) {
        size_t positional = 0;
        int *covered = (int *)an_alloc(
            s->an, (sig->nparams == 0 ? 1u : sig->nparams) * sizeof(int));
        memset(covered, 0,
               (sig->nparams == 0 ? 1u : sig->nparams) * sizeof(int));
        for (i = first_arg; i < instr->nargs; i++) {
            if (instr->args[i].name == NULL) {
                positional++;
            }
        }
        if (positional > sig->nparams) {
            sem_diag(s, TC_CE_ARGUMENT_COUNT, instr->span, NULL,
                     TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_CALL,
                     TC_DIAG_PHASE_ARGUMENTS, site_id);
            return NULL;
        }
        for (i = 0; i < positional; i++) {
            covered[i] = 1;
        }
        for (i = first_arg; i < instr->nargs; i++) {
            size_t p;
            if (instr->args[i].name == NULL) {
                continue;
            }
            for (p = 0; p < sig->nparams; p++) {
                if (strcmp(sig->params[p].name, instr->args[i].name) == 0) {
                    covered[p] = 1;
                    break;
                }
            }
        }
        for (i = 0; i < sig->nparams; i++) {
            if (!covered[i]) {
                const TcSpan *related =
                    (callee != NULL && i < callee->nparams)
                        ? &callee->params[i].name_span
                        : NULL;
                sem_diag(s, TC_CE_MISSING_ARGUMENT, instr->span, related,
                         TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_CALL,
                         TC_DIAG_PHASE_ARGUMENTS, site_id);
                return NULL;
            }
        }
        for (i = first_arg; i < instr->nargs; i++) {
            if (instr->args[i].name != NULL) {
                /* Mixed form: the named argument is the locatable offender
                 * (standard §12.5.1 names an argument name). */
                sem_diag(s, TC_CE_ARGUMENT_ORDER, instr->args[i].span, NULL,
                         TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_CALL,
                         TC_DIAG_PHASE_ARGUMENTS, site_id);
                return NULL;
            }
        }
        return NULL;
    }
    if (any_named) {
        if (nargs < sig->nparams) {
            size_t missing = 0;
            size_t p;
            for (p = 0; p < sig->nparams; p++) {
                int present = 0;
                for (i = first_arg; i < instr->nargs; i++) {
                    if (instr->args[i].name != NULL &&
                        sig->params[p].name != NULL &&
                        strcmp(instr->args[i].name, sig->params[p].name) ==
                            0) {
                        present = 1;
                        break;
                    }
                }
                if (!present) {
                    missing = p;
                    break;
                }
            }
            {
                const TcSpan *related =
                    (callee != NULL && missing < callee->nparams)
                        ? &callee->params[missing].name_span
                        : NULL;
                sem_diag(s, TC_CE_MISSING_ARGUMENT, instr->span, related,
                         TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_CALL,
                         TC_DIAG_PHASE_ARGUMENTS, site_id);
            }
            return NULL;
        }
        if (nargs > sig->nparams) {
            sem_diag(s, TC_CE_ARGUMENT_COUNT, instr->span, NULL,
                     TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_CALL,
                     TC_DIAG_PHASE_ARGUMENTS, site_id);
            return NULL;
        }
        for (i = first_arg; i < instr->nargs; i++) {
            size_t p;
            for (p = 0; p < sig->nparams; p++) {
                if (strcmp(sig->params[p].name, instr->args[i].name) == 0) {
                    break;
                }
            }
            if (p != i - first_arg) {
                sem_diag(s, TC_CE_ARGUMENT_ORDER, instr->args[i].span, NULL,
                         TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_CALL,
                         TC_DIAG_PHASE_ARGUMENTS, site_id);
                return NULL;
            }
        }
        for (i = first_arg; i < instr->nargs; i++) {
            size_t p = i - first_arg;
            if (!check_arg_value(s, &instr->args[i], sig->params[p].type)) {
                return NULL;
            }
        }
        return sig->ret;
    }
    if (nargs != sig->nparams) {
        sem_diag(s, TC_CE_ARGUMENT_COUNT, instr->span, NULL,
                 TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_CALL,
                 TC_DIAG_PHASE_ARGUMENTS, site_id);
        return NULL;
    }
    for (i = 0; i < nargs; i++) {
        if (!check_operand(s, &instr->args[first_arg + i],
                           sig->params[i].type, NULL)) {
            return NULL;
        }
    }
    return sig->ret;
}

/* §8.8.2 call phases: result shape (void/`_`) precedes the argument checks;
 * the receiver/result type is checked only after them. */
static int check_call_result_form(Sem *s, const TcType *ret, int has_target,
                                  const TcType *expected, TcSpan tspan,
                                  uint32_t site_id) {
    if (ret == NULL) {
        return 1;
    }
    if (type_is_void(ret) && (has_target || expected != NULL)) {
        sem_diag(s, TC_CE_VOID, tspan, NULL, TC_DIAG_ORIGIN_CONSTRUCT,
                 TC_DIAG_SITE_CALL, TC_DIAG_PHASE_RESULT_SHAPE, site_id);
        return 0;
    }
    return 1;
}

static int check_call_receiver(Sem *s, const TcType *ret, int has_target,
                               const Ref *target, const TcType *expected,
                               TcSpan tspan, uint32_t site_id) {
    if (ret == NULL || type_is_void(ret)) {
        return 1;
    }
    if (expected != NULL && !tc_type_equal(ret, expected)) {
        sem_diag(s, TC_CE_TYPE_MISMATCH, tspan, NULL,
                 TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_CALL,
                 TC_DIAG_PHASE_RECEIVER, site_id);
        return 0;
    }
    if (has_target && !tc_type_equal(ret, target->type)) {
        sem_diag(s, TC_CE_TYPE_MISMATCH, tspan, NULL,
                 TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_CALL,
                 TC_DIAG_PHASE_RECEIVER, site_id);
        return 0;
    }
    return 1;
}

static int check_label_arg(Sem *s, const TcParseArg *arg) {
    if (arg->kind != TC_PARG_VALUE || arg->name != NULL ||
        tc_parse_arg_value_const(arg)->kind != TC_PVAL_NAME || tc_parse_arg_value_const(arg)->nfields != 0) {
        sem_diag_simple(s, TC_CE_OPERAND_COUNT, s->mnemonic_span);
        return 0;
    }
    if (find_label_index(s, tc_parse_arg_value_const(arg)->base) < 0) {
        sem_diag_simple(s, TC_CE_LABEL_NOT_FOUND, tc_parse_arg_value_const(arg)->base_span);
        /* A missing target removes an unknown edge; keep DI conservative. */
        s->cfg_incomplete = 1;
        return 0;
    }
    return 1;
}

static int asm_ident_start(uint8_t c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
}

static int asm_ident_char(uint8_t c) {
    return asm_ident_start(c) || (c >= '0' && c <= '9') || c == '_';
}

static TcSpan asm_span_at(const TcParseAsm *body, size_t offset) {
    TcSpan span = body->span;
    size_t i;
    if (body->line_count == 0u) {
        return span;
    }
    for (i = 0u; i < body->line_count; i++) {
        size_t start = body->line_spans[i].text_offset;
        size_t end = i + 1u < body->line_count
                         ? body->line_spans[i + 1u].text_offset
                         : body->text_size;
        if (offset < end || i + 1u == body->line_count) {
            span = body->line_spans[i].span;
            span.column += (uint32_t)(offset - start);
            return span;
        }
    }
    return span;
}

static int asm_target_matches(const TcPlatformProfile *profile, const char *selector) {
    const char *name = profile != NULL && profile->target != NULL
                           ? profile->target->name
                           : "";
    if (strcmp(selector, "aarch64") == 0) {
        return strstr(name, "aarch64") != NULL;
    }
    if (strcmp(selector, "arm32") == 0) {
        return strstr(name, "arm32") != NULL;
    }
    if (strcmp(selector, "riscv32") == 0) {
        return strstr(name, "riscv32") != NULL;
    }
    return 0;
}

static int asm_value_same_path(const TcParseValue *a, const TcParseValue *b) {
    size_t i;
    if (a->kind != TC_PVAL_NAME || b->kind != TC_PVAL_NAME ||
        strcmp(a->base, b->base) != 0 || a->nfields != b->nfields) {
        return 0;
    }
    for (i = 0u; i < a->nfields; i++) {
        if (strcmp(a->fields[i], b->fields[i]) != 0) {
            return 0;
        }
    }
    return 1;
}

static int asm_value_prefix(const TcParseValue *a, const TcParseValue *b) {
    size_t i;
    if (a->kind != TC_PVAL_NAME || b->kind != TC_PVAL_NAME ||
        strcmp(a->base, b->base) != 0 || a->nfields > b->nfields) {
        return 0;
    }
    for (i = 0u; i < a->nfields; i++) {
        if (strcmp(a->fields[i], b->fields[i]) != 0) {
            return 0;
        }
    }
    return 1;
}

static int asm_instr_value_overlap(const TcParseInstr *instr,
                                   const TcParseValue *value) {
    TcParseValue lhs;
    if (instr->dst_discard || instr->dst_base == NULL ||
        value->kind != TC_PVAL_NAME) {
        return 0;
    }
    memset(&lhs, 0, sizeof(lhs));
    lhs.kind = TC_PVAL_NAME;
    lhs.base = instr->dst_base;
    lhs.fields = instr->dst_fields;
    lhs.nfields = instr->dst_nfields;
    return asm_value_same_path(&lhs, value) || asm_value_prefix(&lhs, value) ||
           asm_value_prefix(value, &lhs);
}

static int asm_reg_type_allowed(const TcAnalysis *an, const TcType *type,
                                TcAsmTarget target) {
    unsigned bits;
    if (type == NULL) {
        return 0;
    }
    if (type->tag != TC_TY_I8 && type->tag != TC_TY_I16 &&
        type->tag != TC_TY_I32 && type->tag != TC_TY_I64 &&
        type->tag != TC_TY_U8 && type->tag != TC_TY_U16 &&
        type->tag != TC_TY_U32 && type->tag != TC_TY_U64 &&
        type->tag != TC_TY_ISIZE && type->tag != TC_TY_USIZE &&
        type->tag != TC_TY_PTR && type->tag != TC_TY_FNPTR) {
        return 0;
    }
    bits = type_bits(an, type);
    if (target == TC_ASM_AARCH64) {
        return bits == 8u || bits == 16u || bits == 32u || bits == 64u;
    }
    return bits > 0u && bits <= 32u;
}

static int asm_clobber_allowed(TcAsmTarget target, const char *name) {
    unsigned value = 0u;
    char tail = 0;
    if (strcmp(name, "cc") == 0) {
        return target != TC_ASM_RISCV32;
    }
    if (target == TC_ASM_AARCH64) {
        if (name[0] != 'x' || name[1] == '\0') {
            return 0;
        }
        if ((name[1] == '0' && name[2] != '\0') ||
            sscanf(name + 1, "%u%c", &value, &tail) != 1 || value > 28u || value == 18u) {
            return 0;
        }
        return 1;
    }
    if (target == TC_ASM_ARM32) {
        if (name[0] != 'r' || name[1] == '\0') {
            return 0;
        }
        if ((name[1] == '0' && name[2] != '\0') ||
            sscanf(name + 1, "%u%c", &value, &tail) != 1 ||
            !((value <= 8u) || (value >= 10u && value <= 12u))) {
            return 0;
        }
        return 1;
    }
    {
        static const char *const names[] = {
            "t0", "t1", "t2", "t3", "t4", "t5", "t6",
            "a0", "a1", "a2", "a3", "a4", "a5", "a6", "a7",
            "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11"
        };
        size_t i;
        for (i = 0u; i < sizeof(names) / sizeof(names[0]); i++) {
            if (strcmp(name, names[i]) == 0) {
                return 1;
            }
        }
    }
    return 0;
}

static int asm_clobber_in_pool(TcAsmTarget target, const char *name) {
    unsigned value = 0u;
    char tail = 0;
    if (target == TC_ASM_AARCH64) {
        if (name[0] != 'x' || sscanf(name + 1, "%u%c", &value, &tail) != 1) {
            return 0;
        }
        return value >= 9u && value <= 15u;
    }
    if (target == TC_ASM_ARM32) {
        if (name[0] != 'r' || sscanf(name + 1, "%u%c", &value, &tail) != 1) {
            return 0;
        }
        return value <= 3u || value == 12u;
    }
    return name[0] == 't' && name[1] >= '0' && name[1] <= '6' && name[2] == '\0';
}

static int asm_reserved_ident(const char *text, size_t length) {
    return (length >= 3u && memcmp(text, "tc_", 3u) == 0) ||
           (length >= 5u && memcmp(text, "__tc_", 5u) == 0);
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

static size_t asm_skip_space(const TcParseAsm *body, size_t offset, size_t end) {
    while (offset < end && (body->text[offset] == ' ' || body->text[offset] == '\t')) {
        offset++;
    }
    return offset;
}

static int asm_managed_def(const TcParseAsm *body, size_t offset, size_t end,
                           size_t *after, size_t *ident_offset, size_t *ident_len) {
    size_t p;
    if (offset + 3u > end || body->text[offset] != '@' ||
        body->text[offset + 1u] != '@' ||
        !asm_ident_start((uint8_t)body->text[offset + 2u])) {
        return 0;
    }
    p = offset + 2u;
    *ident_offset = p;
    while (p < end && asm_ident_char((uint8_t)body->text[p])) {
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

static void check_asm_raw(Sem *s, const TcParseAsm *body, size_t operand_count) {
    size_t label_count = 0u;
    size_t label_capacity = 0u;
    AsmLabelDef *labels = NULL;
    size_t *definition_offsets = NULL;
    size_t *name_slots = NULL;
    size_t slot_capacity = 1u;
    size_t i;
    if (body->text_size == 0u) {
        return;
    }
    for (i = 0u; i < body->line_count; i++) {
        size_t start = body->line_spans[i].text_offset;
        size_t end = asm_line_end(body, i);
        size_t p = asm_skip_space(body, start, end);
        for (;;) {
            size_t after;
            size_t ident_offset;
            size_t ident_len;
            if (asm_managed_def(body, p, end, &after, &ident_offset, &ident_len)) {
                label_count++;
                p = asm_skip_space(body, after, end);
                continue;
            }
            if (p + 2u < end && body->text[p] == '@' && body->text[p + 1u] == '@' &&
                asm_ident_start((uint8_t)body->text[p + 2u])) {
                size_t q = p + 2u;
                while (q < end && asm_ident_char((uint8_t)body->text[q])) {
                    q++;
                }
                q = asm_skip_space(body, q, end);
                if (q < end && body->text[q] == ':') {
                    sem_diag_simple(s, TC_CE_ASM_LABEL, asm_span_at(body, p));
                }
                break;
            }
            break;
        }
        p = asm_skip_space(body, p, end);
        if (p < end && asm_ident_start((uint8_t)body->text[p])) {
            size_t q = p + 1u;
            while (q < end && asm_ident_char((uint8_t)body->text[q])) {
                q++;
            }
            {
                size_t after = asm_skip_space(body, q, end);
                if (after < end && body->text[after] == ':') {
                    sem_diag_simple(s, TC_CE_ASM_LABEL, asm_span_at(body, p));
                } else if (after < end && body->text[after] == '=') {
                    sem_diag_simple(s, TC_CE_ASM_SYMBOL, asm_span_at(body, p));
                }
            }
        } else if (p < end && body->text[p] >= '0' && body->text[p] <= '9') {
            size_t q = p + 1u;
            while (q < end && body->text[q] >= '0' && body->text[q] <= '9') {
                q++;
            }
            q = asm_skip_space(body, q, end);
            if (q < end && body->text[q] == ':') {
                sem_diag_simple(s, TC_CE_ASM_LABEL, asm_span_at(body, p));
            }
        }
    }
    if (label_count != 0u) {
        if (label_count > SIZE_MAX / sizeof(AsmLabelDef) ||
            label_count > SIZE_MAX / sizeof(size_t)) {
            s->an->impl = TC_IMPL_INTERNAL;
            longjmp(s->an->env, 1);
        }
        while (slot_capacity < label_count * 2u) {
            if (slot_capacity > SIZE_MAX / 2u) {
                s->an->impl = TC_IMPL_INTERNAL;
                longjmp(s->an->env, 1);
            }
            slot_capacity *= 2u;
        }
        labels = (AsmLabelDef *)function_alloc(s, label_count * sizeof(AsmLabelDef));
        definition_offsets = (size_t *)function_alloc(
            s, label_count * sizeof(size_t));
        name_slots = (size_t *)function_alloc(
            s, slot_capacity * sizeof(size_t));
        memset(name_slots, 0, slot_capacity * sizeof(size_t));
        label_capacity = label_count;
        label_count = 0u;
    }
    for (i = 0u; i < body->line_count; i++) {
        size_t start = body->line_spans[i].text_offset;
        size_t end = asm_line_end(body, i);
        size_t p = asm_skip_space(body, start, end);
        for (;;) {
            size_t after;
            size_t ident_offset;
            size_t ident_len;
            if (!asm_managed_def(body, p, end, &after, &ident_offset, &ident_len)) {
                break;
            }
            if (label_count < label_capacity) {
                size_t slot = asm_label_hash(body->text + ident_offset,
                                             ident_len) & (slot_capacity - 1u);
                int duplicate = 0;
                while (name_slots[slot] != 0u) {
                    size_t prior = name_slots[slot] - 1u;
                    if (labels[prior].length == ident_len &&
                        memcmp(labels[prior].name, body->text + ident_offset,
                               ident_len) == 0) {
                        duplicate = 1;
                        break;
                    }
                    slot = (slot + 1u) & (slot_capacity - 1u);
                }
                if (duplicate) {
                    sem_diag_simple(s, TC_CE_ASM_LABEL, asm_span_at(body, p));
                }
                labels[label_count].name = body->text + ident_offset;
                labels[label_count].length = ident_len;
                labels[label_count].offset = p;
                definition_offsets[label_count] = p;
                label_count++;
                if (!duplicate) {
                    name_slots[slot] = label_count;
                }
                if (asm_reserved_ident(body->text + ident_offset, ident_len)) {
                    sem_diag_simple(s, TC_CE_ASM_SYMBOL,
                                    asm_span_at(body, ident_offset));
                }
            }
            p = asm_skip_space(body, after, end);
        }
    }
    for (i = 0u; i < body->text_size; i++) {
        uint8_t c = (uint8_t)body->text[i];
        uint8_t prev = i == 0u ? 0u : (uint8_t)body->text[i - 1u];
        if (c == '%') {
            size_t p = i;
            if (p + 1u < body->text_size && body->text[p + 1u] == '%') {
                i++;
                continue;
            }
            p++;
            if (p < body->text_size && body->text[p] == '0') {
                p++;
            } else if (p < body->text_size && body->text[p] >= '1' &&
                       body->text[p] <= '9') {
                uint64_t value = 0u;
                while (p < body->text_size && body->text[p] >= '0' &&
                       body->text[p] <= '9') {
                    if (value <= operand_count) {
                        value = value * 10u + (uint64_t)(body->text[p] - '0');
                    }
                    p++;
                }
                if (p < body->text_size && asm_ident_char((uint8_t)body->text[p])) {
                    sem_diag_simple(s, TC_CE_ASM_OPERAND, asm_span_at(body, i));
                } else if (value >= operand_count) {
                    sem_diag_simple(s, TC_CE_ASM_OPERAND, asm_span_at(body, i));
                }
                continue;
            } else {
                sem_diag_simple(s, TC_CE_ASM_OPERAND, asm_span_at(body, i));
                continue;
            }
            if (p < body->text_size && asm_ident_char((uint8_t)body->text[p])) {
                sem_diag_simple(s, TC_CE_ASM_OPERAND, asm_span_at(body, i));
            } else if (operand_count == 0u) {
                sem_diag_simple(s, TC_CE_ASM_OPERAND, asm_span_at(body, i));
            }
            continue;
        }
        if (c == '@' && i + 1u < body->text_size && body->text[i + 1u] == '@') {
            if (!asm_offset_defined(definition_offsets, label_count, i)) {
                size_t p = i + 2u;
                if (p >= body->text_size ||
                    !asm_ident_start((uint8_t)body->text[p])) {
                    sem_diag_simple(s, TC_CE_ASM_LABEL, asm_span_at(body, i));
                } else {
                    size_t ident = p;
                    int found = 0;
                    while (p < body->text_size &&
                           asm_ident_char((uint8_t)body->text[p])) {
                        p++;
                    }
                    if (p < body->text_size &&
                        (asm_ident_char((uint8_t)body->text[p]) ||
                         body->text[p] == '.' || body->text[p] == '$' ||
                         body->text[p] == '#' || body->text[p] == '@' ||
                         body->text[p] == ':')) {
                        sem_diag_simple(s, TC_CE_ASM_LABEL, asm_span_at(body, i));
                    }
                    if (label_count != 0u) {
                        size_t slot = asm_label_hash(body->text + ident,
                                                     p - ident) &
                                      (slot_capacity - 1u);
                        while (name_slots[slot] != 0u) {
                            size_t label_index = name_slots[slot] - 1u;
                            if (labels[label_index].length == p - ident &&
                                memcmp(labels[label_index].name,
                                       body->text + ident, p - ident) == 0) {
                                found = 1;
                                break;
                            }
                            slot = (slot + 1u) & (slot_capacity - 1u);
                        }
                    }
                    if (!found) {
                        sem_diag_simple(s, TC_CE_ASM_LABEL, asm_span_at(body, i));
                    }
                    if (asm_reserved_ident(body->text + ident, p - ident)) {
                        sem_diag_simple(s, TC_CE_ASM_SYMBOL, asm_span_at(body, ident));
                    }
                }
            }
            i++;
            continue;
        }
        if (c >= '0' && c <= '9' &&
            !(asm_ident_char(prev) || prev == '#' || prev == '$' || prev == '.')) {
            size_t p = i + 1u;
            while (p < body->text_size && body->text[p] >= '0' &&
                   body->text[p] <= '9') {
                p++;
            }
            if (p < body->text_size &&
                (body->text[p] == 'f' || body->text[p] == 'F' ||
                 body->text[p] == 'b' || body->text[p] == 'B')) {
                uint8_t next = p + 1u < body->text_size
                                   ? (uint8_t)body->text[p + 1u]
                                   : 0u;
                if (!(asm_ident_char(next) || next == '#' || next == '$' || next == '.')) {
                    sem_diag_simple(s, TC_CE_ASM_LABEL, asm_span_at(body, i));
                }
            }
        }
        if (c == '.' &&
            !(asm_ident_char(prev) || prev == '.' || prev == '$')) {
            sem_diag_simple(s, TC_CE_ASM_SYMBOL, asm_span_at(body, i));
        }
        if (!(asm_ident_char(prev) || prev == '.' || prev == '$') &&
            ((c == 't' && i + 2u < body->text_size &&
              memcmp(body->text + i, "tc_", 3u) == 0) ||
             (c == '_' && i + 4u < body->text_size &&
              memcmp(body->text + i, "__tc_", 5u) == 0))) {
            sem_diag_simple(s, TC_CE_ASM_SYMBOL, asm_span_at(body, i));
        }
    }
}

static Ref asm_resolve_output(Sem *s, const TcParseAsmOperand *operand) {
    TcParseInstr target;
    Ref ref;
    memset(&target, 0, sizeof(target));
    memset(&ref, 0, sizeof(ref));
    target.dst_base = operand->value.base;
    target.dst_base_span = operand->value.base_span;
    target.dst_fields = operand->value.fields;
    target.dst_field_spans = operand->value.field_spans;
    target.dst_nfields = operand->value.nfields;
    ref = resolve_target(s, &target);
    return ref;
}

static const TcType *check_asm(Sem *s, const TcParseInstr *instr,
                               const TcType *expected_result,
                               int implicit_result) {
    const TcParseAsm *body = instr->asm_body;
    TcAsmTarget target;
    Ref implicit_ref;
    const TcType *implicit_type = NULL;
    int has_implicit = 0;
    int operand_failed = 0;
    int clobber_failed = 0;
    int shape_failed = 0;
    size_t required_regs = 0u;
    size_t available_regs;
    size_t total_operands;
    size_t i;
    size_t diag_before_raw;
    static const unsigned pool_sizes[] = {7u, 5u, 7u};

    if (body == NULL) {
        s->an->impl = TC_IMPL_INTERNAL;
        longjmp(s->an->env, 1);
    }
    if (!s->an->aot_mode) {
        sem_diag_simple(s, TC_CE_ASM_VM, instr->span);
        return NULL;
    }
    if (!tc_asm_target_parse(body->selector, &target) ||
        !asm_target_matches(s->an->profile, body->selector)) {
        sem_diag_simple(s, TC_CE_ASM_TARGET, instr->span);
        return NULL;
    }
    if (!s->module_const_init && !check_unsafe_operation(s, instr->span)) {
        return NULL;
    }
    if (s->const_context || s->module_const_init) {
        sem_diag_simple(s, TC_CE_CONST_FORM, instr->span);
        return NULL;
    }

    memset(&implicit_ref, 0, sizeof(implicit_ref));
    if (implicit_result) {
        has_implicit = 1;
        implicit_type = expected_result;
    } else if (!instr->dst_discard && instr->dst_base != NULL) {
        implicit_ref = resolve_target(s, instr);
        if (!implicit_ref.ok) {
            return NULL;
        }
        has_implicit = 1;
        implicit_type = implicit_ref.type;
    }

    for (i = 0u; i < body->operand_count; i++) {
        const TcParseAsmOperand *operand = &body->operands[i];
        if (strcmp(operand->class_name, "reg") != 0 &&
            strcmp(operand->class_name, "imm") != 0) {
            sem_diag_simple(s, TC_CE_ASM_OPERAND, operand->class_span);
            operand_failed = 1;
            continue;
        }
        if (operand->dir == TC_ASM_OPERAND_OUTPUT ||
            operand->dir == TC_ASM_OPERAND_INOUT) {
            Ref ref;
            if (operand->cls != TC_ASM_OPERAND_REG || operand->is_discard ||
                operand->value.kind != TC_PVAL_NAME) {
                sem_diag_simple(s, TC_CE_ASM_OPERAND, operand->value.span);
                operand_failed = 1;
                continue;
            }
            if (implicit_result && s->declaring_name != NULL &&
                strcmp(operand->value.base, s->declaring_name) == 0) {
                ref.ok = expected_result != NULL;
                ref.type = expected_result;
                ref.writable = 1;
            } else {
                ref = asm_resolve_output(s, operand);
            }
            if (!ref.ok) {
                operand_failed = 1;
                continue;
            }
            if (!asm_reg_type_allowed(s->an, ref.type, target)) {
                sem_diag_simple(s, TC_CE_ASM_OPERAND, operand->value.span);
                operand_failed = 1;
            }
        } else if (operand->cls == TC_ASM_OPERAND_REG) {
            Ref ref;
            const TcType *type = NULL;
            if (operand->is_discard) {
                sem_diag_simple(s, TC_CE_ASM_OPERAND, operand->value.span);
                operand_failed = 1;
                continue;
            }
            if (operand->value.kind == TC_PVAL_NAME) {
                ref = resolve_value(s, &operand->value);
                if (!ref.ok) {
                    operand_failed = 1;
                    continue;
                }
                type = ref.type;
            } else if (operand->value.kind == TC_PVAL_INT) {
                int negative = 0;
                if (!literal_source_integer(s, &operand->value, &type, &negative)) {
                    operand_failed = 1;
                    continue;
                }
            } else {
                sem_diag_simple(s, TC_CE_ASM_OPERAND, operand->value.span);
                operand_failed = 1;
                continue;
            }
            if (!asm_reg_type_allowed(s->an, type, target)) {
                sem_diag_simple(s, TC_CE_ASM_OPERAND, operand->value.span);
                operand_failed = 1;
            }
        } else {
            if (operand->is_discard) {
                sem_diag_simple(s, TC_CE_ASM_OPERAND, operand->value.span);
                operand_failed = 1;
                continue;
            }
            if (operand->value.kind == TC_PVAL_INT) {
                const TcType *type = NULL;
                int negative = 0;
                if (!literal_source_integer(s, &operand->value, &type, &negative)) {
                    operand_failed = 1;
                }
            } else if (operand->value.kind == TC_PVAL_NAME) {
                Ref ref = resolve_value(s, &operand->value);
                if (!ref.ok) {
                    operand_failed = 1;
                } else if (!ref.is_const || !type_is_integer(ref.type)) {
                    sem_diag_simple(s, TC_CE_ASM_OPERAND, operand->value.span);
                    operand_failed = 1;
                }
            } else {
                sem_diag_simple(s, TC_CE_ASM_OPERAND, operand->value.span);
                operand_failed = 1;
            }
        }
    }
    if (has_implicit && !asm_reg_type_allowed(s->an, implicit_type, target)) {
        sem_diag_simple(s, TC_CE_ASM_OPERAND,
                        implicit_result ? instr->span : instr->dst_base_span);
        operand_failed = 1;
    }
    if (operand_failed) {
        return NULL;
    }

    for (i = 0u; i < body->clobber_count; i++) {
        size_t j;
        if (!asm_clobber_allowed(target, body->clobbers[i].name)) {
            sem_diag_simple(s, TC_CE_ASM_CLOBBER, body->clobbers[i].span);
            clobber_failed = 1;
        }
        for (j = 0u; j < i; j++) {
            if (strcmp(body->clobbers[j].name, body->clobbers[i].name) == 0) {
                sem_diag_simple(s, TC_CE_ASM_CLOBBER, body->clobbers[i].span);
                clobber_failed = 1;
                break;
            }
        }
    }
    if (clobber_failed) {
        return NULL;
    }

    {
        int seen[4] = {0, 0, 0, 0};
        int last = -1;
        for (i = 0u; i < body->clause_count; i++) {
            int kind = (int)body->clause_kinds[i];
            if (body->clause_empty[i]) {
                sem_diag_simple(s, TC_CE_ASM_OPERAND, body->clause_spans[i]);
                shape_failed = 1;
            }
            if (seen[kind]) {
                sem_diag_simple(s, TC_CE_ASM_OPERAND, body->clause_spans[i]);
                shape_failed = 1;
            }
            if (kind < last) {
                sem_diag_simple(s, TC_CE_ASM_OPERAND, body->clause_spans[i]);
                shape_failed = 1;
            }
            seen[kind] = 1;
            last = kind;
        }
    }
    if (has_implicit) {
        for (i = 0u; i < body->clause_count; i++) {
            if (body->clause_kinds[i] == TC_PASM_CLAUSE_OUT ||
                body->clause_kinds[i] == TC_PASM_CLAUSE_INOUT) {
                sem_diag_simple(s, TC_CE_ASM_OPERAND, body->clause_spans[i]);
                shape_failed = 1;
            }
        }
    }
    for (i = 0u; i < body->operand_count; i++) {
        const TcParseAsmOperand *a = &body->operands[i];
        size_t j;
        if (a->dir != TC_ASM_OPERAND_OUTPUT && a->dir != TC_ASM_OPERAND_INOUT) {
            continue;
        }
        if (has_implicit && !implicit_result && asm_instr_value_overlap(instr, &a->value)) {
            sem_diag_simple(s, TC_CE_ASM_OPERAND, a->value.span);
            shape_failed = 1;
        }
        for (j = 0u; j < i; j++) {
            const TcParseAsmOperand *b = &body->operands[j];
            if ((b->dir == TC_ASM_OPERAND_OUTPUT || b->dir == TC_ASM_OPERAND_INOUT) &&
                (asm_value_prefix(&a->value, &b->value) ||
                 asm_value_prefix(&b->value, &a->value))) {
                sem_diag_simple(s, TC_CE_ASM_OPERAND, a->value.span);
                shape_failed = 1;
            }
        }
    }
    required_regs = has_implicit ? 1u : 0u;
    total_operands = body->operand_count + required_regs;
    for (i = 0u; i < body->operand_count; i++) {
        if (body->operands[i].cls == TC_ASM_OPERAND_REG) {
            required_regs++;
        }
    }
    available_regs = pool_sizes[(unsigned)target];
    for (i = 0u; i < body->clobber_count; i++) {
        if (asm_clobber_in_pool(target, body->clobbers[i].name)) {
            available_regs--;
        }
    }
    if (required_regs > available_regs) {
        sem_diag_simple(s, TC_CE_ASM_OPERAND, instr->span);
        shape_failed = 1;
    }
    if (shape_failed) {
        return NULL;
    }

    diag_before_raw = tc_diag_buffer_count(s->an->diags);
    check_asm_raw(s, body, total_operands);
    if (tc_diag_buffer_count(s->an->diags) != diag_before_raw) {
        return NULL;
    }

    {
        int seen_volatile = 0;
        int seen_memory = 0;
        for (i = 0u; i < body->effect_count; i++) {
            uint32_t flag = body->effect_flags[i];
            if (flag == TC_ASM_VOLATILE) {
                if (seen_volatile || seen_memory) {
                    sem_diag_simple(s, TC_CE_ASM_EFFECT, body->effect_spans[i]);
                }
                seen_volatile = 1;
            } else if (flag == TC_ASM_MEMORY) {
                if (seen_memory) {
                    sem_diag_simple(s, TC_CE_ASM_EFFECT, body->effect_spans[i]);
                }
                seen_memory = 1;
            }
        }
    }
    return has_implicit ? implicit_type : NULL;
}

const TcType *check_instr(Sem *s, const TcParseInstr *instr,
                                 const TcType *expected_result,
                                 int implicit_result) {
    const TcType *result = NULL;
    Ref target;
    int has_target = 0;
    int result_checked = 0;
    int has_result = tc_opcode_has_result(instr->op);
    int explicit_target = !instr->dst_discard && instr->dst_base != NULL;
    TcSpan tspan = instr->span;
    s->mnemonic_span = tspan;
    memset(&target, 0, sizeof(target));
    if (instr->op == TC_ASM) {
        return check_asm(s, instr, expected_result, implicit_result);
    }
    switch (instr->op) {
    case TC_LOAD:
    case TC_STORE:
    case TC_MEMMOVE:
    case TC_PTRADD:
    case TC_PTRSUB:
        if (!check_unsafe_operation(s, tspan)) {
            return NULL;
        }
        break;
    default:
        break;
    }
    /* A var declaration target is the instruction's LHS even though the parse
     * IR keeps dst_base empty for an initializer; a no-result op there has no
     * legal `_` and is OPERAND_COUNT (standard §6.15.1). */
    if (!has_result && (implicit_result || explicit_target)) {
        sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
        return NULL;
    }
    if (has_result && explicit_target && instr->op != TC_CALL &&
        instr->op != TC_CALL_INDIRECT) {
        target = resolve_target(s, instr);
        if (!target.ok) {
            return NULL;
        }
        has_target = 1;
    }
    if (instr->op != TC_CALL && instr->op != TC_CALL_INDIRECT &&
        instr->op != TC_MAKE) {
        size_t ai;
        for (ai = 0; ai < instr->nargs; ai++) {
            if (instr->args[ai].name != NULL) {
                /* Named operands exist only for call arguments and make fields
                 * (standard §6.1 rules 8-9). */
                sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
                return NULL;
            }
        }
    }
    switch (instr->op) {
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
        result = check_arith(s, instr);
        break;
    case TC_CAST:
        result = check_cast(s, instr);
        break;
    case TC_TRUNC:
        result = check_trunc(s, instr);
        break;
    case TC_BITCAST: {
        int unsafe_cast = 0;
        result = check_bitcast(s, instr, &unsafe_cast);
        if (result != NULL && unsafe_cast &&
            !check_unsafe_operation(s, tspan)) {
            return NULL;
        }
        break;
    }
    case TC_LOAD: {
        const TcType *type;
        if (instr->nargs != 2) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL) {
            break;
        }
        if (type_is_void(type)) {
            sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
            break;
        }
        {
            const TcType *pointer = tc_type_ptr(s->an->types, type);
            if (pointer == NULL || !check_operand(s, &instr->args[1], pointer,
                                                   NULL)) {
                break;
            }
        }
        result = type;
        break;
    }
    case TC_STORE: {
        const TcType *type;
        if (instr->nargs != 3) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL) {
            break;
        }
        if (type_is_void(type)) {
            sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
            break;
        }
        if (!check_operand(s, &instr->args[1], tc_type_ptr(s->an->types, type),
                           NULL)) {
            break;
        }
        check_operand(s, &instr->args[2], type, NULL);
        break;
    }
    case TC_MEMMOVE: {
        const TcType *type;
        const TcType *usize;
        if (instr->nargs != 4) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL) {
            break;
        }
        if (type_is_void(type)) {
            sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
            break;
        }
        usize = tc_type_scalar(s->an->types, TC_TY_USIZE);
        if (!check_operand(s, &instr->args[1], tc_type_ptr(s->an->types, type),
                           NULL) ||
            !check_operand(s, &instr->args[2], tc_type_ptr(s->an->types, type),
                           NULL) ||
            !check_operand(s, &instr->args[3], usize, NULL)) {
            break;
        }
        break;
    }
    case TC_ADDR: {
        const TcType *type;
        Ref ref;
        if (instr->nargs != 2) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL) {
            break;
        }
        if (type_is_void(type)) {
            sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
            break;
        }
        if (instr->args[1].kind != TC_PARG_VALUE ||
            tc_parse_arg_value_const(&instr->args[1])->kind != TC_PVAL_NAME) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, s->mnemonic_span);
            break;
        }
        ref = resolve_value(s, tc_parse_arg_value_const(&instr->args[1]));
        if (!ref.ok) {
            break;
        }
        if (ref.is_const) {
            sem_diag_simple(s, TC_CE_ADDR_OF_CONST, ref.span);
            break;
        }
        if (!tc_type_equal(ref.type, type)) {
            sem_diag_simple(s, TC_CE_TYPE_MISMATCH, instr->args[1].span);
            break;
        }
        result = tc_type_ptr(s->an->types, type);
        break;
    }
    case TC_PTRADD:
    case TC_PTRSUB: {
        const TcType *type;
        const TcType *usize;
        if (instr->nargs != 3) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL) {
            break;
        }
        if (type_is_void(type)) {
            sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
            break;
        }
        usize = tc_type_scalar(s->an->types, TC_TY_USIZE);
        if (!check_operand(s, &instr->args[1], tc_type_ptr(s->an->types, type),
                           NULL) ||
            !check_operand(s, &instr->args[2], usize, NULL)) {
            break;
        }
        result = tc_type_ptr(s->an->types, type);
        break;
    }
    case TC_PTRDIFF: {
        const TcType *type;
        if (instr->nargs != 3) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL) {
            break;
        }
        if (type_is_void(type)) {
            sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
            break;
        }
        if (!check_operand(s, &instr->args[1], tc_type_ptr(s->an->types, type),
                           NULL) ||
            !check_operand(s, &instr->args[2], tc_type_ptr(s->an->types, type),
                           NULL)) {
            break;
        }
        result = tc_type_scalar(s->an->types, TC_TY_ISIZE);
        break;
    }
    case TC_PTREQ:
    case TC_PTRNE:
    case TC_PTRLT:
    case TC_PTRLE:
    case TC_PTRGT:
    case TC_PTRGE: {
        const TcType *type;
        const TcType *pointer;
        if (instr->nargs != 3) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL) {
            break;
        }
        if (type_is_void(type)) {
            sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
            break;
        }
        pointer = tc_type_ptr(s->an->types, type);
        if (pointer == NULL ||
            !check_operand(s, &instr->args[1], pointer, NULL) ||
            !check_operand(s, &instr->args[2], pointer, NULL)) {
            break;
        }
        result = tc_type_scalar(s->an->types, TC_TY_BOOL);
        break;
    }
    case TC_SIZEOF: {
        const TcType *type;
        if (instr->nargs != 1) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL) {
            break;
        }
        if (type_is_void(type)) {
            sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
            break;
        }
        result = tc_type_scalar(s->an->types, TC_TY_USIZE);
        break;
    }
    case TC_FUNCADDR: {
        TcSpan name_span;
        TcMember *func;
        const TcType *pointer;
        if (instr->nargs != 1) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        func = resolve_function_arg(s, &instr->args[0], &name_span);
        if (func == NULL) {
            break;
        }
        pointer = function_pointer_type(s->an, &func->sig);
        if (pointer == NULL) {
            break;
        }
        result = pointer;
        break;
    }
    case TC_CALL: {
        TcSpan name_span;
        TcMember *func;
        const TcType *ret;
        uint32_t site_id = ++s->an->next_site_id;
        if (instr->nargs < 1) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        if (instr->args[0].name != NULL) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        /* §8.8.2: target existence/visibility, then call safety, then the
         * call-site LHS and arguments. */
        func = resolve_function_arg(s, &instr->args[0], &name_span);
        if (func == NULL) {
            break;
        }
        if (!check_call_safety(s, func, tspan, site_id)) {
            break;
        }
        if (explicit_target) {
            target = resolve_target(s, instr);
            if (!target.ok) {
                break;
            }
            has_target = 1;
        }
        ret = func->sig.ret;
        if (!check_call_result_form(s, ret, has_target, expected_result,
                                    tspan, site_id)) {
            break;
        }
        if (check_call_args(s, instr, &func->sig, 1, 0, site_id,
                            tc_member_func_const(func)) == NULL) {
            break;
        }
        if (!check_call_receiver(s, ret, has_target, &target, expected_result,
                                 tspan, site_id)) {
            break;
        }
        result = ret;
        result_checked = 1;
        break;
    }
    case TC_CALL_INDIRECT: {
        const TcType *signature = NULL;
        const TcType *ret;
        uint32_t site_id = ++s->an->next_site_id;
        if (instr->nargs < 1) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        if (instr->args[0].kind != TC_PARG_VALUE ||
            instr->args[0].name != NULL) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        if (tc_parse_arg_value_const(&instr->args[0])->kind == TC_PVAL_NAME) {
            Ref ref = resolve_value(s, tc_parse_arg_value_const(&instr->args[0]));
            if (!ref.ok) {
                break;
            }
            if (!type_is_fnptr(ref.type)) {
                sem_diag_simple(s, TC_CE_TYPE_MISMATCH,
                                instr->args[0].span);
                break;
            }
            signature = ref.type;
        } else {
            sem_diag_simple(s, TC_CE_LITERAL_TYPE, instr->args[0].span);
            break;
        }
        if (!check_indirect_call_safety(s, tspan, site_id)) {
            break;
        }
        if (explicit_target) {
            target = resolve_target(s, instr);
            if (!target.ok) {
                break;
            }
            has_target = 1;
        }
        ret = signature->fnptr.ret;
        if (!check_call_result_form(s, ret, has_target, expected_result,
                                    tspan, site_id)) {
            break;
        }
        {
            TcFuncSig sig;
            size_t i;
            sig.ret = ret;
            sig.nparams = signature->fnptr.n;
            sig.params = (TcParam *)an_alloc(
                s->an, (sig.nparams == 0 ? 1u : sig.nparams) * sizeof(TcParam));
            memset(sig.params, 0,
                   (sig.nparams == 0 ? 1u : sig.nparams) * sizeof(TcParam));
            for (i = 0; i < sig.nparams; i++) {
                sig.params[i].type = signature->fnptr.params[i];
            }
            if (check_call_args(s, instr, &sig, 1, 1, site_id, NULL) == NULL) {
                break;
            }
        }
        if (!check_call_receiver(s, ret, has_target, &target, expected_result,
                                 tspan, site_id)) {
            break;
        }
        result = ret;
        result_checked = 1;
        break;
    }
    case TC_FUNCEQ:
    case TC_FUNCNE: {
        const TcType *type;
        if (instr->nargs != 3) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL) {
            break;
        }
        if (type_is_void(type)) {
            sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
            break;
        }
        if (!type_is_fnptr(type)) {
            sem_diag_simple(s, TC_CE_TYPE_MISMATCH, instr->args[0].span);
            break;
        }
        if (!check_operand(s, &instr->args[1], type, NULL) ||
            !check_operand(s, &instr->args[2], type, NULL)) {
            break;
        }
        result = tc_type_scalar(s->an->types, TC_TY_BOOL);
        break;
    }
    case TC_MAKE:
        result = check_make(s, instr);
        break;
    case TC_COPY: {
        const TcType *type;
        if (instr->nargs != 2) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL) {
            break;
        }
        if (type_is_void(type)) {
            sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
            break;
        }
        if (!check_operand(s, &instr->args[1], type, NULL)) {
            break;
        }
        result = type;
        break;
    }
    case TC_BR:
        if (instr->nargs != 1) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        (void)check_label_arg(s, &instr->args[0]);
        break;
    case TC_BR_IF: {
        const TcType *boolean;
        if (instr->nargs != 2) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        boolean = tc_type_scalar(s->an->types, TC_TY_BOOL);
        if (instr->args[0].kind != TC_PARG_VALUE ||
            instr->args[0].name != NULL) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, s->mnemonic_span);
            break;
        }
        if (tc_parse_arg_value_const(&instr->args[0])->kind == TC_PVAL_NAME) {
            Ref ref = resolve_value(s, tc_parse_arg_value_const(&instr->args[0]));
            if (!ref.ok) {
                break;
            }
            if (!tc_type_equal(ref.type, boolean)) {
                sem_diag_simple(s, TC_CE_CONDITION_TYPE,
                                instr->args[0].span);
                break;
            }
        } else if (!check_literal_expected(s, tc_parse_arg_value_const(&instr->args[0]),
                                           boolean)) {
            break;
        }
        (void)check_label_arg(s, &instr->args[1]);
        break;
    }
    case TC_SWITCH: {
        const TcType *cat_type = NULL;
        size_t i;
        if (instr->nargs < 2) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        if (instr->args[0].kind != TC_PARG_VALUE ||
            instr->args[0].name != NULL) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, s->mnemonic_span);
            break;
        }
        if (tc_parse_arg_value_const(&instr->args[0])->kind == TC_PVAL_NAME) {
            Ref ref = resolve_value(s, tc_parse_arg_value_const(&instr->args[0]));
            if (!ref.ok) {
                break;
            }
            if (!type_is_integer(ref.type) &&
                !type_is_enum(s->an, ref.type)) {
                sem_diag_simple(s, TC_CE_SWITCH_TYPE, instr->args[0].span);
                break;
            }
            cat_type = ref.type;
        } else if (tc_parse_arg_value_const(&instr->args[0])->kind == TC_PVAL_INT) {
            const TcType *source = NULL;
            /* A switch selector has no declared expected type, so an integer
             * literal is typed by its own source type (int64/uint64) before
             * the integer check (standard §6.6.3/§12.2 #9). */
            if (!literal_source_integer(s, tc_parse_arg_value_const(&instr->args[0]), &source,
                                        NULL)) {
                break;
            }
            cat_type = source;
        } else {
            sem_diag_simple(s, TC_CE_LITERAL_TYPE, instr->args[0].span);
            break;
        }
        (void)cat_type;
        for (i = 1; i < instr->nargs; i++) {
            if (!check_label_arg(s, &instr->args[i])) {
                return NULL;
            }
        }
        break;
    }
    case TC_RETURN:
        if (s->func == NULL) {
            sem_diag_simple(s, TC_CE_RETURN_OUTSIDE_FUNCTION, tspan);
            break;
        }
        if (s->ret == NULL) {
            break;
        }
        if (type_is_void(s->ret)) {
            if (instr->nargs != 0) {
                sem_diag_simple(s, TC_CE_RETURN_FORM, tspan);
                break;
            }
        } else {
            if (instr->nargs != 1) {
                sem_diag_simple(s, TC_CE_RETURN_FORM, tspan);
                break;
            }
            if (instr->args[0].kind != TC_PARG_VALUE) {
                sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
                break;
            }
            if (tc_parse_arg_value_const(&instr->args[0])->kind == TC_PVAL_NAME) {
                Ref ref = resolve_value(s, tc_parse_arg_value_const(&instr->args[0]));
                if (!ref.ok) {
                    break;
                }
                if (!tc_type_equal(ref.type, s->ret)) {
                    sem_diag_simple(s, TC_CE_RETURN_TYPE,
                                    instr->args[0].span);
                    break;
                }
            } else if (!check_literal_expected(s, tc_parse_arg_value_const(&instr->args[0]),
                                               s->ret)) {
                break;
            }
        }
        break;
    case TC_TRAP:
        if (instr->nargs != 0) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        break;
    case TC_READ: {
        const TcType *type;
        if (instr->nargs != 1) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL) {
            break;
        }
        if (type_is_void(type)) {
            sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
            break;
        }
        if (!tc_type_is_scalar(type)) {
            sem_diag_simple(s, TC_CE_TYPE_MISMATCH, instr->args[0].span);
            break;
        }
        result = type;
        break;
    }
    case TC_WRITE:
    case TC_WRITELN: {
        const TcType *type;
        if (instr->nargs != 2) {
            sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
            break;
        }
        type = check_type_arg(s, &instr->args[0]);
        if (type == NULL) {
            break;
        }
        if (type_is_void(type)) {
            sem_diag_simple(s, TC_CE_VOID, instr->args[0].span);
            break;
        }
        if (!tc_type_is_scalar(type)) {
            sem_diag_simple(s, TC_CE_TYPE_MISMATCH, instr->args[0].span);
            break;
        }
        check_operand(s, &instr->args[1], type, NULL);
        break;
    }
    case TC_OPCODE_COUNT:
    default:
        sem_diag_simple(s, TC_CE_OPERAND_COUNT, tspan);
        break;
    }
    if (result != NULL && !result_checked) {
        if (type_is_void(result) && (expected_result != NULL || has_target)) {
            sem_diag_simple(s, TC_CE_VOID, tspan);
            return NULL;
        }
        if (expected_result != NULL &&
            !tc_type_equal(result, expected_result)) {
            sem_diag_simple(s, TC_CE_TYPE_MISMATCH, tspan);
            return NULL;
        }
        if (has_target) {
            if (type_is_void(result)) {
                sem_diag_simple(s, TC_CE_VOID, tspan);
                return NULL;
            }
            if (!tc_type_equal(result, target.type)) {
                sem_diag_simple(s, TC_CE_TYPE_MISMATCH, tspan);
                return NULL;
            }
        }
    }
    return result;
}

static int const_op_form_allowed(TcOpcode op) {
    switch (op) {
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
    case TC_MAKE:
    case TC_SIZEOF:
        return 1;
    default:
        return 0;
    }
}

static const TcType *const_form_value_type(Sem *s,
                                           const TcParseValue *v) {
    TcLocal *local;
    const TcType *type;
    size_t i;
    if (v->kind != TC_PVAL_NAME) {
        return infer_const_value_type(s, v);
    }
    local = lookup_local(s, v->base);
    if (local == NULL || local->kind != TC_LOC_CONST ||
        local->type == NULL) {
        return infer_const_value_type(s, v);
    }
    type = local->type;
    for (i = 0; i < v->nfields; i++) {
        TcStructDef *def = struct_def_for_type(s->an, type);
        const TcField *field =
            find_struct_field(s->an, def, v->fields[i]);
        if (field == NULL) {
            return NULL;
        }
        type = field->type;
    }
    return type;
}

static int const_bitcast_has_pointer(Sem *s, const TcParseInstr *instr) {
    const TcType *source_type;
    if (instr->nargs < 2) {
        return 0;
    }
    if (instr->args[0].kind == TC_PARG_TYPE &&
        (tc_parse_arg_type_const(&instr->args[0])->kind == TC_PTYPE_PTR ||
         tc_parse_arg_type_const(&instr->args[0])->kind == TC_PTYPE_FNPTR)) {
        return 1;
    }
    source_type = const_form_value_type(s, tc_parse_arg_value_const(&instr->args[1]));
    return type_is_ptr(source_type) || type_is_fnptr(source_type);
}

static int check_const_form(Sem *s, const TcParseConstInit *init) {
    const TcParseInstr *instr;
    if (!(init->kind == TC_PCONST_OP)) {
        return 1;
    }
    instr = tc_parse_const_init_op_const(init);
    if (instr->op == TC_ASM) {
        return 1;
    }
    if (!const_op_form_allowed(instr->op)) {
        sem_diag_simple(s, TC_CE_CONST_FORM, instr->span);
        return 0;
    }
    if (instr->has_suffix) {
        sem_diag_simple(s, TC_CE_CONST_FORM, instr->suffix_span);
        return 0;
    }
    if (instr->op == TC_BITCAST &&
        const_bitcast_has_pointer(s, instr)) {
        sem_diag_simple(s, TC_CE_CONST_FORM, instr->span);
        return 0;
    }
    return 1;
}

void check_const_init(Sem *s, const TcParseConstInit *init,
                             const TcType *expected) {
    int saved = s->const_context;
    s->const_context = 1;
    if (!check_const_form(s, init)) {
        s->const_context = saved;
        return;
    }
    if ((init->kind == TC_PCONST_OP)) {
        check_instr(s, tc_parse_const_init_op_const(init), expected, 0);
    } else {
        check_value_expected(s, tc_parse_const_init_value_const(init), expected, NULL);
    }
    s->const_context = saved;
}
