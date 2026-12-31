/* TC 0.0.46 compile-time (CT) evaluation (standard §3.10/§4.10, §13.2.2).
 *
 * The evaluator runs after SEM accepted the program: name, type, conversion,
 * layout and const_expr form errors are already reported, so an unreachable
 * case here is an internal inconsistency, not a language diagnostic.
 * Evaluation is demand driven in `module_order`/module source order; every
 * declaration is evaluated at most once and success/failure is cached.  The
 * first encountered failure is reported at the target declaration and stops
 * CT (standard §4.10/§12.5.1).
 *
 * Strict arithmetic follows standard §6.3: signed integer overflow and strict
 * `shl` overflow are CONST_OVERFLOW, integer/strict float division by zero is
 * CONST_DIV_ZERO, negative shift counts are CONST_SHIFT, strict floating
 * invalid operations are CONST_FLOAT_INVALID, strict floating underflow is
 * CONST_FLOAT_UNDERFLOW, and a non-representable `cast` is CONST_CAST.
 */
#include "frontend/ct.h"
#include "frontend/mem_stats.h"
#include "frontend/perf_stats.h"

#include "runtime/semantics.h"

#include <float.h>
#include <limits.h>
#include <string.h>

/* CT floating evaluation must round once per instruction in the target
 * binary32/binary64 format (standard §6.3.2/§10.6).  The build disables FMA
 * contraction; hosts that evaluate in wider precision are rejected rather than
 * silently producing profile-dependent results. */
#if defined(FLT_EVAL_METHOD) && FLT_EVAL_METHOD != 0
#error "CT floating evaluation requires FLT_EVAL_METHOD == 0"
#endif

#define CT_NO_ERROR ((TcDiagCode)0)

/* ------------------------------------------------------------------------- */
/* Table state and scopes.                                                   */
/* ------------------------------------------------------------------------- */

typedef enum {
    TC_CT_EMPTY = 0,
    TC_CT_EVALUATING,
    TC_CT_SUCCESS,
    TC_CT_FAILURE
} TcCtState;

typedef struct {
    uint32_t module;
    size_t decl_index;
    TcMemberRetained *member;
    TcCtState state;
    const TcCtValue *value;
    TcCtDiagnostic diag;
} TcCtDecl;

typedef struct {
    uint32_t module;
    size_t func_member; /* SIZE_MAX == #program body */
    size_t stmt_index;
    const TcParseStmt *stmt;
    const TcType *type;
    TcCtState state;
    const TcCtValue *value;
    TcCtDiagnostic diag;
} TcCtLocal;

typedef struct {
    TcEnumDef *def;
    TcCtState state;
    size_t completed;
    TcCtDiagnostic diag;
} TcCtEnum;

typedef struct {
    TcNameIndex names;
    const char **name_keys;
    size_t name_cap;
    size_t *stmt_to_local;
    size_t stmt_cap;
    const TcParseStmt *body;
    size_t nbody;
} CtUnitIndex;

typedef struct {
    size_t *decl_to_slot;
    size_t decl_base;
    size_t enum_base;
    size_t local_base;
    size_t ndecls;
    size_t nenums;
    size_t nlocals;
} CtModuleMap;

typedef struct {
    TcAnalysis *an;
    TcCtDecl *decls;
    size_t ndecls;
    TcCtLocal *locals;
    size_t nlocals;
    TcCtEnum *enums;
    size_t nenums;
    CtModuleMap *module_maps;
    CtUnitIndex *units;
    size_t nunits;
    uint32_t *unit_by_func;
    size_t *unit_bases;
    size_t eval_count;
    int has_failure;
    TcCtDiagnostic failure;
    int internal;
} TcCt;

typedef struct {
    TcCt *ct;
    TcAnalysis *an;
    uint32_t module;
    const TcParseStmt *body; /* NULL at module level */
    size_t nbody;
    size_t func_member;
    size_t stmt_index;
    size_t unit_index;
    TcSpan decl_span;
    unsigned depth;
    int failed;
    int enum_explicit;
    const TcType *enum_underlying;
} CtScope;

static const char *ct_unit_name_key(const void *context, size_t index) {
    const CtUnitIndex *unit = (const CtUnitIndex *)context;
    return unit->name_keys[index];
}

static size_t ct_decl_slot(TcCt *ct, uint32_t module, size_t decl_index) {
    CtModuleMap *map;
    size_t slot;
    if (module >= ct->an->nmodules) {
        ct->an->impl = TC_IMPL_INTERNAL;
        longjmp(ct->an->env, 1);
    }
    map = &ct->module_maps[module];
    if (decl_index >= map->ndecls) {
        ct->an->impl = TC_IMPL_INTERNAL;
        longjmp(ct->an->env, 1);
    }
    slot = map->decl_to_slot[decl_index];
    if (slot == SIZE_MAX) {
        return SIZE_MAX;
    }
    if (slot >= ct->ndecls || ct->decls[slot].module != module ||
        ct->decls[slot].decl_index != decl_index) {
        ct->an->impl = TC_IMPL_INTERNAL;
        longjmp(ct->an->env, 1);
    }
    return slot;
}

static size_t ct_unit_slot(TcCt *ct, uint32_t module, size_t func_member) {
    size_t base;
    size_t key;
    uint32_t encoded;
    if (module >= ct->an->nmodules) {
        ct->an->impl = TC_IMPL_INTERNAL;
        longjmp(ct->an->env, 1);
    }
    if (func_member != SIZE_MAX &&
        func_member >= ct->an->modules[module].nretained) {
        ct->an->impl = TC_IMPL_INTERNAL;
        longjmp(ct->an->env, 1);
    }
    base = ct->unit_bases[module];
    key = func_member == SIZE_MAX ? ct->an->modules[module].nretained
                                  : func_member;
    encoded = ct->unit_by_func[base + key];
    if (encoded == UINT32_MAX) {
        return SIZE_MAX;
    }
    if ((size_t)(encoded - 1u) >= ct->nunits) {
        ct->an->impl = TC_IMPL_INTERNAL;
        longjmp(ct->an->env, 1);
    }
    return (size_t)(encoded - 1u);
}

static size_t ct_local_slot(TcCt *ct, uint32_t module, size_t func_member,
                            size_t stmt_index) {
    size_t unit_index = ct_unit_slot(ct, module, func_member);
    CtUnitIndex *unit;
    size_t slot;
    if (unit_index == SIZE_MAX) {
        return SIZE_MAX;
    }
    unit = &ct->units[unit_index];
    if (unit_index == 0u) {
        return SIZE_MAX;
    }
    if (stmt_index >= unit->stmt_cap) {
        ct->an->impl = TC_IMPL_INTERNAL;
        longjmp(ct->an->env, 1);
    }
    slot = unit->stmt_to_local[stmt_index];
    if (slot == SIZE_MAX) {
        return SIZE_MAX;
    }
    if (slot >= ct->nlocals || ct->locals[slot].module != module ||
        ct->locals[slot].func_member != func_member ||
        ct->locals[slot].stmt_index != stmt_index) {
        ct->an->impl = TC_IMPL_INTERNAL;
        longjmp(ct->an->env, 1);
    }
    return slot;
}

static void *ct_alloc(TcCt *ct, size_t size) {
    void *p = tc_arena_alloc0(&ct->an->ct_arena, size == 0 ? 1u : size);
    if (p == NULL) {
        ct->an->impl = TC_IMPL_OOM;
        longjmp(ct->an->env, 1);
    }
    return p;
}

static void *ct_retained_alloc(TcAnalysis *an, size_t size) {
    void *p = tc_arena_alloc0(&an->arena, size == 0 ? 1u : size);
    if (p == NULL) {
        an->impl = TC_IMPL_OOM;
        longjmp(an->env, 1);
    }
    return p;
}

static void *ct_index_alloc(TcAnalysis *an, size_t count, size_t element,
                            TcPerfIndexKind kind) {
    size_t bytes;
    void *memory;
    (void)kind;
    if (count == 0u) {
        count = 1u;
    }
    if (count > SIZE_MAX / element) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    bytes = count * element;
    memory = ct_retained_alloc(an, bytes);
    tc_perf_stats_index_alloc(kind, bytes);
    tc_perf_stats_index_zero_slots(kind, count);
    return memory;
}

static void ct_index_status(TcAnalysis *an, int status) {
    if (status == 0) {
        an->impl = TC_IMPL_OOM;
        longjmp(an->env, 1);
    }
    if (status < 0) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
}

static void ct_find_status(TcAnalysis *an, int status) {
    if (status < 0) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
}

static char *ct_copy_string(TcAnalysis *an, const char *text) {
    size_t size = strlen(text) + 1u;
    char *copy = (char *)ct_retained_alloc(an, size);
    memcpy(copy, text, size);
    return copy;
}

static TcSpan ct_copy_span(TcAnalysis *an, TcSpan span) {
    if (span.file != NULL) {
        char *copy = (char *)ct_retained_alloc(an, strlen(span.file) + 1u);
        strcpy(copy, span.file);
        span.file = copy;
    }
    return span;
}

static const TcInitImage *ct_copy_image(TcAnalysis *an,
                                        const TcInitImage *source) {
    TcInitImage *image;
    uint8_t *bytes;
    if (source == NULL) {
        return NULL;
    }
    image = (TcInitImage *)ct_retained_alloc(an, sizeof(TcInitImage));
    bytes = (uint8_t *)ct_retained_alloc(an, source->size);
    if (source->size != 0u) {
        memcpy(bytes, source->bytes, source->size);
    }
    image->bytes = bytes;
    image->size = source->size;
    return image;
}

typedef struct {
    const TcCtValue *source;
    TcCtValue *copy;
} CtCopyEntry;

typedef struct {
    CtCopyEntry *entries;
    size_t cap;
    size_t count;
} CtCopyMap;

static size_t ct_copy_hash(const TcCtValue *value) {
    uint64_t bits = (uint64_t)(uintptr_t)value;
    bits ^= bits >> 33;
    bits *= UINT64_C(0xff51afd7ed558ccd);
    bits ^= bits >> 33;
    bits *= UINT64_C(0xc4ceb9fe1a85ec53);
    bits ^= bits >> 33;
    return (size_t)bits;
}

static void ct_copy_map_grow(TcAnalysis *an, CtCopyMap *map) {
    size_t cap = map->cap == 0 ? 16u : map->cap * 2u;
    CtCopyEntry *entries;
    size_t i;
    if (cap < map->cap || cap > SIZE_MAX / sizeof(CtCopyEntry)) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    entries = (CtCopyEntry *)tc_arena_alloc0(&an->ct_arena,
                                             cap * sizeof(CtCopyEntry));
    if (entries == NULL) {
        an->impl = TC_IMPL_OOM;
        longjmp(an->env, 1);
    }
    for (i = 0; i < map->cap; i++) {
        if (map->entries[i].source != NULL) {
            size_t slot = ct_copy_hash(map->entries[i].source) & (cap - 1u);
            while (entries[slot].source != NULL) {
                slot = (slot + 1u) & (cap - 1u);
            }
            entries[slot] = map->entries[i];
        }
    }
    map->entries = entries;
    map->cap = cap;
}

static TcCtValue *ct_copy_value(TcAnalysis *an, const TcCtValue *source,
                                CtCopyMap *map) {
    TcCtValue *copy;
    size_t slot;
    size_t i;
    if (source == NULL) {
        return NULL;
    }
    if (map->cap == 0u ||
        map->count + 1u > map->cap - map->cap / 4u) {
        ct_copy_map_grow(an, map);
    }
    slot = ct_copy_hash(source) & (map->cap - 1u);
    while (map->entries[slot].source != NULL) {
        if (map->entries[slot].source == source) {
            return map->entries[slot].copy;
        }
        slot = (slot + 1u) & (map->cap - 1u);
    }
    copy = (TcCtValue *)ct_retained_alloc(an, sizeof(TcCtValue));
    *copy = *source;
    copy->fields = NULL;
    copy->image = NULL;
    map->entries[slot].source = source;
    map->entries[slot].copy = copy;
    map->count++;
    if (source->kind == TC_CT_STRUCT) {
        if (source->nfields > SIZE_MAX / sizeof(TcCtValue *)) {
            an->impl = TC_IMPL_INTERNAL;
            longjmp(an->env, 1);
        }
        copy->fields = (TcCtValue **)ct_retained_alloc(
            an, source->nfields * sizeof(TcCtValue *));
        for (i = 0; i < source->nfields; i++) {
            copy->fields[i] = ct_copy_value(an, source->fields[i], map);
        }
    }
    copy->image = ct_copy_image(an, source->image);
    return copy;
}

static TcCtDiagnostic ct_copy_diagnostic(TcAnalysis *an,
                                         TcCtDiagnostic source) {
    source.span = ct_copy_span(an, source.span);
    return source;
}

void tc_ct_release_arena(TcAnalysis *an) {
    TcCt *source;
    TcCt *copy;
    CtCopyMap values;
    size_t i;
    if (an == NULL || an->ct == NULL || an->ct_released) {
        return;
    }
    source = (TcCt *)an->ct;
    memset(&values, 0, sizeof(values));
    copy = (TcCt *)ct_retained_alloc(an, sizeof(TcCt));
    memset(copy, 0, sizeof(*copy));
    copy->an = an;
    copy->ndecls = source->ndecls;
    copy->nlocals = source->nlocals;
    copy->module_maps = source->module_maps;
    copy->units = source->units;
    copy->nunits = source->nunits;
    copy->unit_by_func = source->unit_by_func;
    copy->unit_bases = source->unit_bases;
    copy->eval_count = source->eval_count;
    copy->has_failure = source->has_failure;
    copy->failure = ct_copy_diagnostic(an, source->failure);
    copy->internal = source->internal;
    if (source->ndecls > SIZE_MAX / sizeof(TcCtDecl) ||
        source->nlocals > SIZE_MAX / sizeof(TcCtLocal)) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    copy->decls = (TcCtDecl *)ct_retained_alloc(
        an, source->ndecls * sizeof(TcCtDecl));
    copy->locals = (TcCtLocal *)ct_retained_alloc(
        an, source->nlocals * sizeof(TcCtLocal));
    for (i = 0; i < source->ndecls; i++) {
        copy->decls[i] = source->decls[i];
        copy->decls[i].diag = ct_copy_diagnostic(an, source->decls[i].diag);
        if (source->decls[i].state == TC_CT_SUCCESS) {
            copy->decls[i].value = ct_copy_value(an, source->decls[i].value,
                                                 &values);
        }
    }
    for (i = 0; i < source->nlocals; i++) {
        copy->locals[i] = source->locals[i];
        copy->locals[i].stmt = NULL;
        copy->locals[i].diag = ct_copy_diagnostic(an, source->locals[i].diag);
        if (source->locals[i].state == TC_CT_SUCCESS) {
            copy->locals[i].value = ct_copy_value(an, source->locals[i].value,
                                                  &values);
        }
    }
    for (i = 0; i < source->nunits; i++) {
        copy->units[i].body = NULL;
        copy->units[i].nbody = 0;
    }
    an->ct = copy;
    an->ct_released = 1;
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_lifecycle_release(TC_MEM_LIFECYCLE_CT,
                                   an->ct_arena.total);
#endif
    tc_arena_destroy(&an->ct_arena);
}

static const TcType *scalar_type(TcAnalysis *an, TcTypeTag tag) {
    return tc_type_scalar(an->types, tag);
}

static unsigned ct_bits(TcAnalysis *an, const TcType *type) {
    return tc_sem_type_bits(an, type);
}

static int ct_type_is_bool(const TcType *type) {
    return type != NULL && type->tag == TC_TY_BOOL;
}

static int ct_type_is_ptr(const TcType *type) {
    return type != NULL && type->tag == TC_TY_PTR;
}

static int ct_type_is_fnptr(const TcType *type) {
    return type != NULL && type->tag == TC_TY_FNPTR;
}

static int ct_type_is_struct(const TcType *type) {
    return type != NULL && type->tag == TC_TY_STRUCT;
}

static int ct_type_is_void(const TcType *type) {
    return type != NULL && type->tag == TC_TY_VOID;
}

static uint64_t ct_mask(unsigned bits) {
    return bits >= 64u ? ~(uint64_t)0 : ((UINT64_C(1) << bits) - 1u);
}

/* ------------------------------------------------------------------------- */
/* Values.                                                                   */
/* ------------------------------------------------------------------------- */

static TcCtValue *ct_value_alloc(TcCt *ct, const TcType *type) {
    TcCtValue *value = (TcCtValue *)ct_alloc(ct, sizeof(TcCtValue));
    value->type = type;
    value->kind = TC_CT_SCALAR;
    return value;
}

static const TcCtValue *ct_scalar(TcCt *ct, const TcType *type, uint64_t bits) {
    TcCtValue *value = ct_value_alloc(ct, type);
    value->kind = TC_CT_SCALAR;
    value->bits = type != NULL ? bits & ct_mask(ct_bits(ct->an, type)) : bits;
    return value;
}

/* ------------------------------------------------------------------------- */
/* Integer operations.                                                       */
/* ------------------------------------------------------------------------- */

/* Returns 1 with *out, or 0 with *error set. */
static int ct_int_binop(TcAnalysis *an, TcOpcode op, const TcType *type,
                        uint64_t a_bits, uint64_t b_bits, uint64_t *out,
                        TcDiagCode *error) {
    TcErrorKind trap = (TcErrorKind)0;
    uint64_t result = 0;
    if (!tc_sem_int_binop(an->W, type, op, TC_STRICT, a_bits, b_bits, &result,
                          &trap)) {
        switch (trap) {
        case TC_EK_INTEGER_OVERFLOW:
            *error = TC_CE_CONST_OVERFLOW;
            break;
        case TC_EK_DIV_ZERO:
            *error = TC_CE_CONST_DIV_ZERO;
            break;
        case TC_EK_NEGATIVE_SHIFT:
            *error = TC_CE_CONST_SHIFT;
            break;
        default:
            *error = CT_NO_ERROR;
            break;
        }
        return 0;
    }
    *out = result;
    return 1;
}

/* ------------------------------------------------------------------------- */
/* IEEE arithmetic (strict; standard §6.3/§6.3.1-§6.3.3).                     */
/* ------------------------------------------------------------------------- */
static int ct_float_binop(TcAnalysis *an, TcOpcode op, const TcType *type,
                          uint64_t a_bits, uint64_t b_bits, uint64_t *out,
                          TcDiagCode *error) {
    TcErrorKind trap = (TcErrorKind)0;
    uint64_t result = 0;
    if (!tc_sem_float_binop(an->W, type, op, TC_STRICT, a_bits, b_bits,
                            &result, &trap)) {
        switch (trap) {
        case TC_EK_FLOAT_INVALID:
            *error = TC_CE_CONST_FLOAT_INVALID;
            break;
        case TC_EK_DIV_ZERO:
            *error = TC_CE_CONST_DIV_ZERO;
            break;
        case TC_EK_FLOAT_OVERFLOW:
            *error = TC_CE_CONST_OVERFLOW;
            break;
        case TC_EK_FLOAT_UNDERFLOW:
            *error = TC_CE_CONST_FLOAT_UNDERFLOW;
            break;
        default:
            *error = CT_NO_ERROR;
            break;
        }
        return 0;
    }
    *out = result;
    return 1;
}

/* ------------------------------------------------------------------------- */
/* Evaluation context helpers.                                               */
/* ------------------------------------------------------------------------- */

static int ct_fail(CtScope *sc, TcDiagCode code) {
    sc->failed = 1;
    if (!sc->ct->has_failure) {
        sc->ct->has_failure = 1;
        sc->ct->failure.code = code;
        sc->ct->failure.span = sc->decl_span;
    }
    return 0;
}

static int ct_internal(CtScope *sc) {
    sc->ct->internal = 1;
    return 0;
}

static const TcType *ct_type_arg(CtScope *sc, const TcParseInstr *instr,
                                 size_t index) {
    if (index >= instr->nargs) {
        return NULL;
    }
    return tc_sem_resolve_type_arg(sc->an, sc->module,
                                   (const TcParseArg *)&instr->args[index]);
}

static int ct_eval_decl_slot(CtScope *sc, size_t slot,
                             const TcCtValue **out);
static int ct_eval_local_slot(CtScope *sc, size_t slot,
                              const TcCtValue **out);
static int ct_eval_enum_slot(CtScope *sc, size_t slot);
static int ct_enum_variant_value(CtScope *sc, TcEnumDef *def, size_t variant,
                                 const TcCtValue **out);
static int ct_enum_literal_bits(CtScope *sc, const TcType *underlying,
                                const TcParseValue *value, uint64_t *out);

static int ct_select_fields(CtScope *sc, const TcCtValue *base,
                            const char **fields, size_t nfields,
                            const TcCtValue **out) {
    const TcCtValue *cur = base;
    size_t i;
    for (i = 0; i < nfields; i++) {
        TcStructDef *def;
        const TcField *field;
        size_t index;
        if (cur == NULL || cur->kind != TC_CT_STRUCT) {
            return ct_internal(sc);
        }
        def = tc_sem_struct_for_type(sc->an, cur->type);
        if (def == NULL) {
            return ct_internal(sc);
        }
        field = tc_sem_find_field(sc->an, def, fields[i]);
        if (field == NULL) {
            return ct_internal(sc);
        }
        index = (size_t)(field - def->fields);
        if (index >= cur->nfields || cur->fields[index] == NULL) {
            return ct_internal(sc);
        }
        cur = cur->fields[index];
    }
    *out = cur;
    return 1;
}

/* Find the local const named `name` visible at the current statement. */
static int ct_find_local_entry(CtScope *sc, const char *name) {
    CtUnitIndex *unit;
    size_t stmt_index = 0;
    size_t slot;
    int found;
    if (sc->unit_index >= sc->ct->nunits) {
        return ct_internal(sc);
    }
    unit = &sc->ct->units[sc->unit_index];
    found = tc_name_index_find_counted(
        TC_PERF_CT_LOCAL, &unit->names, ct_unit_name_key, unit,
        unit->name_cap, name, &stmt_index);
    ct_find_status(sc->an, found);
    if (!found || stmt_index >= sc->stmt_index) {
        return -1;
    }
    tc_perf_stats_direct_access(TC_PERF_CT_LOCAL);
    slot = unit->stmt_to_local[stmt_index];
    if (slot == SIZE_MAX) {
        return ct_internal(sc);
    }
    if (slot >= sc->ct->nlocals ||
        sc->ct->locals[slot].module != sc->module ||
        sc->ct->locals[slot].func_member != sc->func_member ||
        sc->ct->locals[slot].stmt_index != stmt_index) {
        return ct_internal(sc);
    }
    if (slot > (size_t)INT_MAX) {
        return ct_internal(sc);
    }
    return (int)slot;
}

static int ct_eval_name(CtScope *sc, const TcParseValue *v,
                        const TcCtValue **out) {
    const TcCtValue *base = NULL;
    if (sc->body != NULL) {
        int local = ct_find_local_entry(sc, v->base);
        if (local >= 0) {
            if (!ct_eval_local_slot(sc, (size_t)local, &base)) {
                return 0;
            }
            return ct_select_fields(sc, base, v->fields, v->nfields, out);
        }
    }
    {
        TcEnumDef *enum_def = NULL;
        size_t variant = 0;
        if (tc_sem_resolve_enum_path(sc->an, sc->module, v, &enum_def,
                                     &variant)) {
            return ct_enum_variant_value(sc, enum_def, variant, out);
        }
    }
    {
        TcMemberRetained *member = NULL;
        uint32_t module = 0;
        const char **fields = NULL;
        size_t nfields = 0;
        size_t slot;
        if (!tc_sem_resolve_const_path(sc->an, sc->module, v, &member,
                                       &module, &fields, &nfields)) {
            return ct_internal(sc);
        }
        tc_perf_stats_lookup_call(TC_PERF_CT_VALUE);
        slot = ct_decl_slot(sc->ct, module, member->decl_index);
        if (slot == SIZE_MAX) {
            return ct_internal(sc);
        }
        tc_perf_stats_direct_access(TC_PERF_CT_VALUE);
        if (!ct_eval_decl_slot(sc, slot, &base)) {
            return 0;
        }
        return ct_select_fields(sc, base, fields, nfields, out);
    }
}

static int ct_eval_value(CtScope *sc, const TcParseValue *v,
                         const TcType *expected, const TcCtValue **out) {
    switch (v->kind) {
    case TC_PVAL_INT: {
        unsigned width;
        uint64_t bits;
        if (expected == NULL || !tc_type_is_integer(expected)) {
            return ct_internal(sc);
        }
        width = ct_bits(sc->an, expected);
        if (sc->enum_explicit &&
            tc_type_equal(expected, sc->enum_underlying)) {
            if (!ct_enum_literal_bits(sc, sc->enum_underlying, v, &bits)) {
                return 0;
            }
            *out = ct_scalar(sc->ct, expected, bits);
            return 1;
        }
        bits = v->int_magnitude & ct_mask(width);
        if (v->int_negative && bits != 0) {
            bits = (UINT64_C(0) - bits) & ct_mask(width);
        }
        *out = ct_scalar(sc->ct, expected, bits);
        return 1;
    }
    case TC_PVAL_BOOL:
        if (expected == NULL || !ct_type_is_bool(expected)) {
            return ct_internal(sc);
        }
        *out = ct_scalar(sc->ct, expected, v->bool_value != 0 ? 1u : 0u);
        return 1;
    case TC_PVAL_FLOAT: {
        unsigned width;
        if (expected == NULL || !tc_type_is_float(expected)) {
            return ct_internal(sc);
        }
        width = ct_bits(sc->an, expected);
        if (width != v->float_width) {
            return ct_internal(sc);
        }
        *out = ct_scalar(sc->ct, expected, v->float_bits);
        return 1;
    }
    case TC_PVAL_INF:
        if (expected == NULL || !tc_type_is_float(expected)) {
            return ct_internal(sc);
        }
        *out = ct_scalar(sc->ct, expected,
                         tc_sem_inf_bits(ct_bits(sc->an, expected),
                                     v->inf_negative));
        return 1;
    case TC_PVAL_NAN:
        if (expected == NULL || !tc_type_is_float(expected)) {
            return ct_internal(sc);
        }
        *out = ct_scalar(sc->ct, expected,
                         tc_sem_nan_bits(ct_bits(sc->an, expected)));
        return 1;
    case TC_PVAL_NULLPTR:
        if (expected == NULL ||
            (!ct_type_is_ptr(expected) && !ct_type_is_fnptr(expected))) {
            return ct_internal(sc);
        }
        *out = ct_scalar(sc->ct, expected, 0);
        return 1;
    case TC_PVAL_NAME:
        return ct_eval_name(sc, v, out);
    default:
        return ct_internal(sc);
    }
}

static int ct_eval_operand(CtScope *sc, const TcParseInstr *instr,
                           size_t index, const TcType *type,
                           const TcCtValue **out) {
    if (index >= instr->nargs || instr->args[index].kind != TC_PARG_VALUE) {
        return ct_internal(sc);
    }
    return ct_eval_value(sc, tc_parse_arg_value_const(&instr->args[index]), type, out);
}

/* Typed source operand for cast/trunc/bitcast (standard §6.6.3). */
static int ct_eval_source(CtScope *sc, const TcParseInstr *instr,
                          const TcType *target, const TcCtValue **out) {
    const TcParseValue *v;
    const TcType *source = NULL;
    if (instr->nargs < 2 || instr->args[1].kind != TC_PARG_VALUE) {
        return ct_internal(sc);
    }
    v = tc_parse_arg_value_const(&instr->args[1]);
    if (v->kind == TC_PVAL_NAME) {
        return ct_eval_name(sc, v, out);
    }
    switch (v->kind) {
    case TC_PVAL_INT: {
        TcTypeTag tag;
        unsigned width = ct_bits(sc->an, target);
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
        source = scalar_type(sc->an, tag);
        break;
    }
    case TC_PVAL_FLOAT:
        source = scalar_type(sc->an,
                             v->float_width == 32 ? TC_TY_F32 : TC_TY_F64);
        break;
    case TC_PVAL_BOOL:
        source = scalar_type(sc->an, TC_TY_BOOL);
        break;
    case TC_PVAL_INF:
    case TC_PVAL_NAN:
        source = scalar_type(sc->an,
                             ct_bits(sc->an, target) == 32 ? TC_TY_F32
                                                           : TC_TY_F64);
        break;
    default:
        return ct_internal(sc);
    }
    if (source == NULL) {
        return ct_internal(sc);
    }
    return ct_eval_value(sc, v, source, out);
}

static int ct_cast_value(CtScope *sc, const TcType *target,
                         const TcCtValue *source, const TcCtValue **out) {
    TcErrorKind trap = (TcErrorKind)0;
    uint64_t bits = 0;
    if (source == NULL || ct_type_is_void(source->type)) {
        return ct_internal(sc);
    }
    if (!tc_sem_cast(sc->an->W, source->type, target, source->bits, &bits,
                     &trap)) {
        if (trap == TC_EK_CAST_OVERFLOW) {
            return ct_fail(sc, TC_CE_CONST_CAST);
        }
        return ct_internal(sc);
    }
    *out = ct_scalar(sc->ct, target,
                     bits & ct_mask(ct_bits(sc->an, target)));
    return 1;
}

static int ct_trunc_value(CtScope *sc, const TcType *target,
                          const TcCtValue *source, const TcCtValue **out) {
    uint64_t bits = 0;
    if (!tc_type_is_integer(target) || source == NULL ||
        !tc_type_is_integer(source->type) ||
        !tc_sem_trunc(sc->an->W, source->type, target, source->bits, &bits)) {
        return ct_internal(sc);
    }
    *out = ct_scalar(sc->ct, target, bits);
    return 1;
}

static int ct_bitcast_value(CtScope *sc, const TcType *target,
                            const TcCtValue *source, const TcCtValue **out) {
    uint64_t bits = 0;
    if (source == NULL ||
        !tc_sem_bitcast(sc->an->W, target, source->bits, &bits)) {
        return ct_internal(sc);
    }
    *out = ct_scalar(sc->ct, target, bits);
    return 1;
}

static int ct_eval_make(CtScope *sc, const TcParseInstr *instr,
                        const TcType *expected, const TcCtValue **out) {
    const TcType *type = ct_type_arg(sc, instr, 0);
    TcStructDef *def;
    TcCtValue *value;
    size_t i;
    int named;
    if (type == NULL || !ct_type_is_struct(type)) {
        return ct_internal(sc);
    }
    def = tc_sem_struct_for_type(sc->an, type);
    if (def == NULL) {
        return ct_internal(sc);
    }
    if (expected != NULL && !tc_type_equal(expected, type)) {
        return ct_internal(sc);
    }
    value = ct_value_alloc(sc->ct, type);
    value->kind = TC_CT_STRUCT;
    value->nfields = def->nfields;
    value->fields = (TcCtValue **)ct_alloc(
        sc->ct, (def->nfields == 0 ? 1u : def->nfields) *
                    sizeof(TcCtValue *));
    named = instr->nargs > 1 && instr->args[1].name != NULL;
    if (named) {
        for (i = 1; i < instr->nargs; i++) {
            const TcParseArg *arg = &instr->args[i];
            const TcField *field;
            size_t index;
            if (arg->kind != TC_PARG_VALUE || arg->name == NULL) {
                return ct_internal(sc);
            }
            field = tc_sem_find_field(sc->an, def, arg->name);
            if (field == NULL) {
                return ct_internal(sc);
            }
            index = (size_t)(field - def->fields);
            if (index >= def->nfields) {
                return ct_internal(sc);
            }
            {
                const TcCtValue *field_value = NULL;
                if (!ct_eval_value(sc, tc_parse_arg_value_const(arg), field->type,
                                   &field_value)) {
                    return 0;
                }
                value->fields[index] = (TcCtValue *)field_value;
            }
        }
    } else {
        if (instr->nargs - 1u != def->nfields) {
            return ct_internal(sc);
        }
        for (i = 0; i < def->nfields; i++) {
            const TcParseArg *arg = &instr->args[i + 1u];
            if (arg->kind != TC_PARG_VALUE || arg->name != NULL) {
                return ct_internal(sc);
            }
            {
                const TcCtValue *field_value = NULL;
                if (!ct_eval_value(sc, tc_parse_arg_value_const(arg), def->fields[i].type,
                                   &field_value)) {
                    return 0;
                }
                value->fields[i] = (TcCtValue *)field_value;
            }
        }
    }
    for (i = 0; i < def->nfields; i++) {
        if (value->fields[i] == NULL) {
            return ct_internal(sc);
        }
    }
    *out = value;
    return 1;
}

static int ct_eval_op(CtScope *sc, const TcParseInstr *instr,
                      const TcType *expected, const TcCtValue **out) {
    const TcType *type;
    const TcCtValue *a = NULL;
    const TcCtValue *b = NULL;
    uint64_t bits = 0;
    TcDiagCode error = CT_NO_ERROR;
    switch (instr->op) {
    case TC_ADD:
    case TC_SUB:
    case TC_MUL:
    case TC_DIV:
    case TC_MOD:
    case TC_SHL:
    case TC_SHR:
    case TC_AND:
    case TC_OR:
    case TC_XOR:
        type = ct_type_arg(sc, instr, 0);
        if (type == NULL) {
            return ct_internal(sc);
        }
        if (!ct_eval_operand(sc, instr, 1, type, &a)) {
            return 0;
        }
        if (!ct_eval_operand(sc, instr, 2, type, &b)) {
            return 0;
        }
        if (tc_type_is_float(type)) {
            if (!ct_float_binop(sc->an, instr->op, type, a->bits, b->bits,
                                &bits, &error)) {
                return error != CT_NO_ERROR ? ct_fail(sc, error)
                                            : ct_internal(sc);
            }
        } else if (ct_type_is_bool(type)) {
            uint64_t x = a->bits != 0 ? 1u : 0u;
            uint64_t y = b->bits != 0 ? 1u : 0u;
            if (instr->op == TC_AND) {
                bits = x & y;
            } else if (instr->op == TC_OR) {
                bits = x | y;
            } else if (instr->op == TC_XOR) {
                bits = x ^ y;
            } else {
                return ct_internal(sc);
            }
        } else if (tc_type_is_integer(type)) {
            if (!ct_int_binop(sc->an, instr->op, type, a->bits, b->bits,
                              &bits, &error)) {
                return error != CT_NO_ERROR ? ct_fail(sc, error)
                                            : ct_internal(sc);
            }
        } else {
            return ct_internal(sc);
        }
        *out = ct_scalar(sc->ct, type, bits);
        return 1;
    case TC_NEG:
    case TC_ABS:
    case TC_NOT:
        type = ct_type_arg(sc, instr, 0);
        if (type == NULL) {
            return ct_internal(sc);
        }
        if (!ct_eval_operand(sc, instr, 1, type, &a)) {
            return 0;
        }
        if (tc_type_is_float(type)) {
            if (instr->op == TC_NOT ||
                !tc_sem_float_unop(sc->an->W, type, instr->op, a->bits,
                                   &bits)) {
                return ct_internal(sc);
            }
        } else if (ct_type_is_bool(type)) {
            if (instr->op != TC_NOT) {
                return ct_internal(sc);
            }
            bits = a->bits != 0 ? 0u : 1u;
        } else if (tc_type_is_integer(type)) {
            TcErrorKind trap = (TcErrorKind)0;
            if (!tc_sem_int_unop(sc->an->W, type, instr->op, TC_STRICT,
                                 a->bits, &bits, &trap)) {
                if (trap == TC_EK_INTEGER_OVERFLOW) {
                    return ct_fail(sc, TC_CE_CONST_OVERFLOW);
                }
                return ct_internal(sc);
            }
        } else {
            return ct_internal(sc);
        }
        *out = ct_scalar(sc->ct, type, bits);
        return 1;
    case TC_EQ:
    case TC_NE:
    case TC_LT:
    case TC_LE:
    case TC_GT:
    case TC_GE: {
        int result = 0;
        type = ct_type_arg(sc, instr, 0);
        if (type == NULL) {
            return ct_internal(sc);
        }
        if (!ct_eval_operand(sc, instr, 1, type, &a)) {
            return 0;
        }
        if (!ct_eval_operand(sc, instr, 2, type, &b)) {
            return 0;
        }
        if (!tc_sem_compare(sc->an->W, type, instr->op, a->bits, b->bits,
                            &bits)) {
            return ct_internal(sc);
        }
        result = bits != 0;
        *out = ct_scalar(sc->ct, scalar_type(sc->an, TC_TY_BOOL),
                         result != 0 ? 1u : 0u);
        return 1;
    }
    case TC_CAST:
    case TC_TRUNC:
    case TC_BITCAST: {
        const TcCtValue *source = NULL;
        type = ct_type_arg(sc, instr, 0);
        if (type == NULL) {
            return ct_internal(sc);
        }
        if (!ct_eval_source(sc, instr, type, &source)) {
            return 0;
        }
        if (instr->op == TC_CAST) {
            return ct_cast_value(sc, type, source, out);
        }
        if (instr->op == TC_TRUNC) {
            return ct_trunc_value(sc, type, source, out);
        }
        return ct_bitcast_value(sc, type, source, out);
    }
    case TC_SIZEOF: {
        int ok = 0;
        uint64_t size;
        type = ct_type_arg(sc, instr, 0);
        if (type == NULL) {
            return ct_internal(sc);
        }
        size = tc_sem_type_size(sc->an, type, &ok);
        if (!ok) {
            return ct_internal(sc);
        }
        if (expected != NULL &&
            !tc_type_equal(expected, scalar_type(sc->an, TC_TY_USIZE))) {
            return ct_internal(sc);
        }
        *out = ct_scalar(sc->ct, scalar_type(sc->an, TC_TY_USIZE), size);
        return 1;
    }
    case TC_MAKE:
        return ct_eval_make(sc, instr, expected, out);
    default:
        return ct_internal(sc);
    }
}

/* ------------------------------------------------------------------------- */
/* Declaration and local evaluation.                                         */
/* ------------------------------------------------------------------------- */

static int ct_eval_init(CtScope *sc, const TcParseConstInit *init,
                        const TcType *expected, const TcCtValue **out) {
    if ((init->kind == TC_PCONST_OP)) {
        return ct_eval_op(sc, tc_parse_const_init_op_const(init), expected, out);
    }
    return ct_eval_value(sc, tc_parse_const_init_value_const(init), expected, out);
}

static int ct_enum_literal_bits(CtScope *sc, const TcType *underlying,
                                const TcParseValue *value, uint64_t *out) {
    unsigned width = ct_bits(sc->an, underlying);
    uint64_t mask = ct_mask(width);
    if (width == 0u || width > 64u) {
        return ct_internal(sc);
    }
    if (value->int_unsigned_suffix &&
        tc_type_is_signed_integer(underlying)) {
        return ct_internal(sc);
    }
    if (value->int_negative &&
        !tc_type_is_signed_integer(underlying)) {
        return ct_internal(sc);
    }
    if (tc_type_is_signed_integer(underlying)) {
        uint64_t limit = UINT64_C(1) << (width - 1u);
        if (value->int_negative) {
            if (value->int_magnitude > limit) {
                return ct_fail(sc, TC_CE_ENUM_VALUE_RANGE);
            }
        } else if (value->int_magnitude >= limit) {
            return ct_fail(sc, TC_CE_ENUM_VALUE_RANGE);
        }
    } else if (value->int_magnitude > mask) {
        return ct_fail(sc, TC_CE_ENUM_VALUE_RANGE);
    }
    *out = value->int_magnitude & mask;
    if (value->int_negative && *out != 0u) {
        *out = (UINT64_C(0) - *out) & mask;
    }
    return 1;
}

static uint64_t ct_enum_value_hash(uint64_t value) {
    value ^= value >> 30;
    value *= UINT64_C(0xbf58476d1ce4e5b9);
    value ^= value >> 27;
    value *= UINT64_C(0x94d049bb133111eb);
    value ^= value >> 31;
    return value;
}

static int ct_enum_value_insert(uint64_t *slots, unsigned char *used,
                                size_t capacity, uint64_t bits) {
    size_t slot = (size_t)ct_enum_value_hash(bits) & (capacity - 1u);
    while (used[slot] != 0u) {
        if (slots[slot] == bits) {
            return 0;
        }
        slot = (slot + 1u) & (capacity - 1u);
    }
    used[slot] = 1u;
    slots[slot] = bits;
    return 1;
}

static int ct_eval_enum_slot(CtScope *sc, size_t slot) {
    TcCt *ct = sc->ct;
    TcCtEnum *entry;
    TcEnumDef *def;
    TcParseEnum *parse;
    uint64_t *seen = NULL;
    unsigned char *seen_used = NULL;
    size_t seen_capacity = 0;
    size_t i;
    if (slot >= ct->nenums) {
        return ct_internal(sc);
    }
    entry = &ct->enums[slot];
    if (entry->state == TC_CT_SUCCESS) {
        return 1;
    }
    if (entry->state == TC_CT_FAILURE) {
        if (!ct->has_failure) {
            ct->has_failure = 1;
            ct->failure = entry->diag;
        }
        return 0;
    }
    if (entry->state == TC_CT_EVALUATING || sc->depth >= 256u) {
        return ct_internal(sc);
    }
    def = entry->def;
    if (def == NULL || def->id != slot || def->underlying == NULL ||
        def->module >= sc->an->nmodules) {
        return ct_internal(sc);
    }
    parse = sc->an->enums[slot].enumeration;
    if (parse->nvariants != def->nvariants) {
        return ct_internal(sc);
    }
    if (def->nvariants > 1u) {
        if (def->nvariants > SIZE_MAX / 2u) {
            return ct_internal(sc);
        }
        seen_capacity = 16u;
        while (seen_capacity < def->nvariants * 2u) {
            if (seen_capacity > SIZE_MAX / 2u) {
                return ct_internal(sc);
            }
            seen_capacity *= 2u;
        }
        if (seen_capacity > SIZE_MAX / sizeof(*seen)) {
            return ct_internal(sc);
        }
        seen = (uint64_t *)ct_alloc(ct,
                                    seen_capacity * sizeof(*seen));
        seen_used = (unsigned char *)ct_alloc(ct, seen_capacity);
    }
    entry->state = TC_CT_EVALUATING;
    entry->completed = 0;
    for (i = 0; i < def->nvariants; i++) {
        CtScope inner;
        uint64_t bits = 0;
        memset(&inner, 0, sizeof(inner));
        inner.ct = ct;
        inner.an = sc->an;
        inner.module = def->module;
        inner.decl_span = parse->variants[i].name_span;
        inner.depth = sc->depth + 1u;
        inner.enum_explicit = 1;
        inner.enum_underlying = def->underlying;
        if (parse->variants[i].has_value) {
            if (parse->variants[i].value.kind == TC_PCONST_VALUE &&
                tc_parse_const_init_value_const(&parse->variants[i].value)
                        ->kind == TC_PVAL_INT) {
                if (!ct_enum_literal_bits(
                        &inner, def->underlying,
                        tc_parse_const_init_value_const(&parse->variants[i].value),
                        &bits)) {
                    entry->state = TC_CT_FAILURE;
                    entry->diag = ct->failure;
                    return 0;
                }
            } else {
                const TcCtValue *value = NULL;
                if (!ct_eval_init(&inner, &parse->variants[i].value,
                                  def->underlying, &value)) {
                    entry->state = TC_CT_FAILURE;
                    entry->diag = ct->failure;
                    return 0;
                }
                bits = value->bits;
            }
        } else if (i == 0u) {
            bits = 0;
        } else {
            unsigned width = ct_bits(sc->an, def->underlying);
            uint64_t max = tc_type_is_signed_integer(def->underlying)
                               ? ct_mask(width - 1u)
                               : ct_mask(width);
            if (def->variants[i - 1u].bits == max) {
                ct_fail(&inner, TC_CE_ENUM_VALUE_RANGE);
                entry->state = TC_CT_FAILURE;
                entry->diag = ct->failure;
                return 0;
            }
            bits = (def->variants[i - 1u].bits + 1u) & ct_mask(width);
        }
        if (seen != NULL &&
            !ct_enum_value_insert(seen, seen_used, seen_capacity, bits)) {
            ct_fail(&inner, TC_CE_ENUM_VALUE_RANGE);
            entry->state = TC_CT_FAILURE;
            entry->diag = ct->failure;
            return 0;
        }
        def->variants[i].bits = bits;
        entry->completed = i + 1u;
        ct->eval_count++;
    }
    entry->state = TC_CT_SUCCESS;
    return 1;
}

static int ct_enum_variant_value(CtScope *sc, TcEnumDef *def, size_t variant,
                                 const TcCtValue **out) {
    TcCtEnum *entry;
    if (def == NULL || def->id >= sc->ct->nenums ||
        variant >= def->nvariants) {
        return ct_internal(sc);
    }
    entry = &sc->ct->enums[def->id];
    if (entry->state == TC_CT_EMPTY) {
        if (!ct_eval_enum_slot(sc, def->id)) {
            return 0;
        }
    } else if (entry->state == TC_CT_FAILURE) {
        if (!sc->ct->has_failure) {
            sc->ct->has_failure = 1;
            sc->ct->failure = entry->diag;
        }
        return 0;
    } else if (entry->state == TC_CT_EVALUATING &&
               variant >= entry->completed) {
        return ct_internal(sc);
    }
    if (entry->state != TC_CT_SUCCESS &&
        !(entry->state == TC_CT_EVALUATING && variant < entry->completed)) {
        return ct_internal(sc);
    }
    *out = ct_scalar(sc->ct, def->type, def->variants[variant].bits);
    return 1;
}

static int ct_eval_decl_slot(CtScope *sc, size_t slot,
                             const TcCtValue **out) {
    TcCt *ct = sc->ct;
    TcCtDecl *decl = &ct->decls[slot];
    CtScope inner;
    const TcCtValue *value = NULL;
    if (decl->state == TC_CT_SUCCESS) {
        *out = decl->value;
        return 1;
    }
    if (decl->state == TC_CT_FAILURE) {
        if (!ct->has_failure) {
            ct->has_failure = 1;
            ct->failure = decl->diag;
        }
        return 0;
    }
    if (decl->state == TC_CT_EVALUATING) {
        return ct_internal(sc);
    }
    if (sc->depth >= 256u) {
        return ct_internal(sc);
    }
    if (decl->member == NULL || decl->member->parse_index >=
            sc->an->modules[decl->module].info->parse->nconsts ||
        tc_member_retained_type(decl->member) == NULL) {
        return ct_internal(sc);
    }
    {
        const TcParseConstDecl *parse_decl =
            &sc->an->modules[decl->module].info->parse->consts[
                decl->member->parse_index];
        memset(&inner, 0, sizeof(inner));
        inner.ct = ct;
        inner.an = sc->an;
        inner.module = decl->module;
        inner.func_member = SIZE_MAX;
        inner.decl_span = parse_decl->name_span;
        inner.depth = sc->depth + 1u;
        decl->state = TC_CT_EVALUATING;
        ct->eval_count++;
        if (!ct_eval_init(&inner, &parse_decl->init,
                          tc_member_retained_type(decl->member), &value)) {
            decl->state = TC_CT_FAILURE;
            if (!ct->has_failure) {
                return ct_internal(&inner);
            }
            decl->diag = ct->failure;
            return 0;
        }
    }
    decl->state = TC_CT_SUCCESS;
    decl->value = value;
    *out = value;
    return 1;
}

static int ct_eval_local_slot(CtScope *sc, size_t slot,
                              const TcCtValue **out) {
    TcCt *ct = sc->ct;
    TcCtLocal *local = &ct->locals[slot];
    CtScope inner;
    const TcCtValue *value = NULL;
    if (local->state == TC_CT_SUCCESS) {
        *out = local->value;
        return 1;
    }
    if (local->state == TC_CT_FAILURE) {
        if (!ct->has_failure) {
            ct->has_failure = 1;
            ct->failure = local->diag;
        }
        return 0;
    }
    if (local->state == TC_CT_EVALUATING) {
        return ct_internal(sc);
    }
    if (sc->depth >= 256u) {
        return ct_internal(sc);
    }
    if (local->stmt == NULL || local->type == NULL) {
        return ct_internal(sc);
    }
    memset(&inner, 0, sizeof(inner));
    inner.ct = ct;
    inner.an = sc->an;
    inner.module = local->module;
    inner.body = sc->body;
    inner.nbody = sc->nbody;
    inner.func_member = local->func_member;
    inner.stmt_index = local->stmt_index;
    inner.unit_index = sc->unit_index;
    inner.decl_span = tc_parse_stmt_cnst_const(local->stmt)->name_span;
    inner.depth = sc->depth + 1u;
    local->state = TC_CT_EVALUATING;
    ct->eval_count++;
    if (!ct_eval_init(&inner, &tc_parse_stmt_cnst_const(local->stmt)->init, local->type, &value)) {
        local->state = TC_CT_FAILURE;
        if (!ct->has_failure) {
            return ct_internal(&inner);
        }
        local->diag = ct->failure;
        return 0;
    }
    local->state = TC_CT_SUCCESS;
    local->value = value;
    *out = value;
    return 1;
}

/* ------------------------------------------------------------------------- */
/* Start-order tables and the driver.                                        */
/* ------------------------------------------------------------------------- */

static TcMemberRetained *value_member(TcModuleSem *module, size_t decl_index) {
    TcMemberRetained *member;
    tc_perf_stats_lookup_call(TC_PERF_CT_VALUE);
    member = tc_sem_retained_value_member(module->analysis,
                                          module->index, decl_index);
    if (member != NULL) {
        tc_perf_stats_direct_access(TC_PERF_CT_VALUE);
    }
    return member;
}

static size_t func_member_index(TcModuleSem *module, const TcParseFunc *func) {
    size_t parse_index = (size_t)(func - module->info->parse->funcs);
    TcMemberRetained *member;
    tc_perf_stats_lookup_call(TC_PERF_FUNCTION);
    if (parse_index >= module->info->parse->nfuncs) {
        module->analysis->impl = TC_IMPL_INTERNAL;
        longjmp(module->analysis->env, 1);
    }
    member = tc_sem_retained_func_member(module->analysis, module->index,
                                         parse_index);
    if (member == NULL) {
        return SIZE_MAX;
    }
    tc_perf_stats_direct_access(TC_PERF_FUNCTION);
    return (size_t)(member - module->retained);
}

static const TcType *local_const_type(TcAnalysis *an, uint32_t module,
                                      const TcParseStmt *stmt) {
    TcParseArg arg;
    memset(&arg, 0, sizeof(arg));
    arg.kind = TC_PARG_TYPE;
    *tc_parse_arg_type(&arg) = tc_parse_stmt_cnst_const(stmt)->type;
    return tc_sem_resolve_type_arg(an, module, &arg);
}

static int count_locals(TcAnalysis *an) {
    size_t total = 0;
    size_t mi;
    for (mi = 0; mi < an->nmodules; mi++) {
        TcParseModule *parse = an->modules[mi].info->parse;
        size_t i;
        if (parse->is_program) {
            for (i = 0; i < parse->nbody; i++) {
                if (parse->body[i].kind == TC_STMT_CONST) {
                    total++;
                }
            }
        } else {
            size_t f;
            for (f = 0; f < parse->nfuncs; f++) {
                for (i = 0; i < parse->funcs[f].nbody; i++) {
                    if (parse->funcs[f].body[i].kind == TC_STMT_CONST) {
                        total++;
                    }
                }
            }
        }
    }
    return total;
}

static void add_locals(TcCt *ct, uint32_t module, const TcParseStmt *body,
                       size_t nbody, size_t func_member, CtUnitIndex *unit,
                       size_t *li) {
    size_t i;
    memset(unit, 0, sizeof(*unit));
    unit->body = body;
    unit->nbody = nbody;
    if (nbody == SIZE_MAX) {
        ct->an->impl = TC_IMPL_INTERNAL;
        longjmp(ct->an->env, 1);
    }
    unit->stmt_cap = nbody + 1u;
    unit->name_cap = nbody + 1u;
    unit->stmt_to_local = (size_t *)ct_index_alloc(
        ct->an, unit->stmt_cap, sizeof(size_t), TC_PERF_INDEX_CT_LOCAL);
    unit->name_keys = (const char **)ct_index_alloc(
        ct->an, unit->name_cap, sizeof(const char *), TC_PERF_INDEX_CT_LOCAL);
    for (i = 0; i < unit->stmt_cap; i++) {
        unit->stmt_to_local[i] = SIZE_MAX;
    }
    for (i = 0; i < nbody; i++) {
        const TcParseStmt *stmt = &body[i];
        TcCtLocal *local;
        if (stmt->kind != TC_STMT_CONST) {
            continue;
        }
        local = &ct->locals[(*li)++];
        local->module = module;
        local->func_member = func_member;
        local->stmt_index = i;
        local->stmt = stmt;
        local->type = local_const_type(ct->an, module, stmt);
        local->state = TC_CT_EMPTY;
        unit->stmt_to_local[i] = *li - 1u;
        unit->name_keys[i] = ct_copy_string(
            ct->an, tc_parse_stmt_cnst_const(stmt)->name);
        ct_index_status(
            ct->an, tc_name_index_insert(
                        &ct->an->arena, TC_PERF_INDEX_CT_LOCAL, &unit->names,
                        ct_unit_name_key, unit, unit->name_cap, i));
    }
}

static size_t body_const_count(const TcParseStmt *body, size_t nbody) {
    size_t count = 0;
    size_t i;
    for (i = 0; i < nbody; i++) {
        if (body[i].kind == TC_STMT_CONST) {
            count++;
        }
    }
    return count;
}

static void build_tables(TcCt *ct) {
    TcAnalysis *an = ct->an;
    size_t ndecls = 0;
    size_t nlocals = count_locals(an);
    size_t local_units = 0;
    size_t nunits = 0;
    size_t func_slots = 0;
    size_t func_base = 0;
    size_t mi;
    size_t ei = 0;
    size_t di = 0;
    size_t li = 0;
    for (mi = 0; mi < an->nmodules; mi++) {
        TcParseModule *parse = an->modules[mi].info->parse;
        if (parse->nconsts > SIZE_MAX - ndecls ||
            an->modules[mi].nretained == SIZE_MAX ||
            func_slots > SIZE_MAX - an->modules[mi].nretained - 1u) {
            an->impl = TC_IMPL_INTERNAL;
            longjmp(an->env, 1);
        }
        ndecls += parse->nconsts;
        func_slots += an->modules[mi].nretained + 1u;
        if (parse->is_program) {
            if (body_const_count(parse->body, parse->nbody) != 0u) {
                if (local_units == SIZE_MAX) {
                    an->impl = TC_IMPL_INTERNAL;
                    longjmp(an->env, 1);
                }
                local_units++;
            }
        } else {
            size_t f;
            for (f = 0; f < parse->nfuncs; f++) {
                if (body_const_count(parse->funcs[f].body,
                                     parse->funcs[f].nbody) != 0u) {
                    if (local_units == SIZE_MAX) {
                        an->impl = TC_IMPL_INTERNAL;
                        longjmp(an->env, 1);
                    }
                    local_units++;
                }
            }
        }
    }
    if (local_units == SIZE_MAX) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    nunits = local_units + 1u;
    ct->decls = (TcCtDecl *)ct_alloc(
        ct, (ndecls == 0 ? 1u : ndecls) * sizeof(TcCtDecl));
    ct->ndecls = ndecls;
    ct->locals = (TcCtLocal *)ct_alloc(
        ct, (nlocals == 0 ? 1u : nlocals) * sizeof(TcCtLocal));
    ct->nlocals = nlocals;
    ct->nenums = an->nenums;
    if (an->nenums != 0u) {
        ct->enums = (TcCtEnum *)ct_alloc(
            ct, an->nenums * sizeof(TcCtEnum));
        for (mi = 0; mi < an->nenums; mi++) {
            ct->enums[mi].def = an->enums[mi].def;
            ct->enums[mi].state = TC_CT_EMPTY;
            ct->enums[mi].completed = 0;
        }
    }
    ct->module_maps = (CtModuleMap *)ct_index_alloc(
        an, an->nmodules, sizeof(CtModuleMap), TC_PERF_INDEX_CT_DECL);
    ct->units = (CtUnitIndex *)ct_index_alloc(
        an, nunits, sizeof(CtUnitIndex), TC_PERF_INDEX_CT_LOCAL);
    ct->nunits = 1;
    ct->unit_by_func = (uint32_t *)ct_index_alloc(
        an, func_slots, sizeof(uint32_t), TC_PERF_INDEX_CT_LOCAL);
    ct->unit_bases = (size_t *)ct_index_alloc(
        an, an->nmodules, sizeof(size_t), TC_PERF_INDEX_CT_LOCAL);
    for (mi = 0; mi < func_slots; mi++) {
        ct->unit_by_func[mi] = 1u;
    }
    for (mi = 0; mi < an->nmodules; mi++) {
        TcModuleSem *module = &an->modules[mi];
        TcParseModule *parse = module->info->parse;
        CtModuleMap *map = &ct->module_maps[mi];
        size_t i;
        if (parse->nenums > SIZE_MAX - ei) {
            an->impl = TC_IMPL_INTERNAL;
            longjmp(an->env, 1);
        }
        map->enum_base = ei;
        map->nenums = parse->nenums;
        ei += parse->nenums;
        map->decl_base = di;
        map->ndecls = parse->nconsts;
        map->local_base = li;
        map->decl_to_slot = (size_t *)ct_index_alloc(
            an, parse->nconsts, sizeof(size_t), TC_PERF_INDEX_CT_DECL);
        for (i = 0; i < parse->nconsts; i++) {
            map->decl_to_slot[i] = SIZE_MAX;
        }
        ct->unit_bases[mi] = func_base;
        for (i = 0; i < parse->nconsts; i++) {
            map->decl_to_slot[i] = di;
            ct->decls[di].module = (uint32_t)mi;
            ct->decls[di].decl_index = i;
            ct->decls[di].member = value_member(module, i);
            ct->decls[di].state = TC_CT_EMPTY;
            di++;
        }
        if (parse->is_program) {
            if (body_const_count(parse->body, parse->nbody) != 0u) {
                if (ct->nunits >= UINT32_MAX) {
                    an->impl = TC_IMPL_INTERNAL;
                    longjmp(an->env, 1);
                }
                ct->unit_by_func[func_base + module->nretained] =
                    (uint32_t)(ct->nunits + 1u);
                add_locals(ct, (uint32_t)mi, parse->body, parse->nbody,
                           SIZE_MAX, &ct->units[ct->nunits], &li);
                ct->nunits++;
            }
        } else {
            size_t f;
            for (f = 0; f < parse->nfuncs; f++) {
                size_t member_index = func_member_index(module, &parse->funcs[f]);
                if (member_index == SIZE_MAX) {
                    an->impl = TC_IMPL_INTERNAL;
                    longjmp(an->env, 1);
                }
                if (body_const_count(parse->funcs[f].body,
                                     parse->funcs[f].nbody) != 0u) {
                    if (ct->nunits >= UINT32_MAX) {
                        an->impl = TC_IMPL_INTERNAL;
                        longjmp(an->env, 1);
                    }
                    ct->unit_by_func[func_base + member_index] =
                        (uint32_t)(ct->nunits + 1u);
                    add_locals(ct, (uint32_t)mi, parse->funcs[f].body,
                               parse->funcs[f].nbody, member_index,
                               &ct->units[ct->nunits], &li);
                    ct->nunits++;
                }
            }
        }
        map->nlocals = li - map->local_base;
        func_base += module->nretained + 1u;
    }
    if (ei != ct->nenums || di != ndecls || li != nlocals ||
        ct->nunits != nunits) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
}

static int eval_enum_range(TcCt *ct, size_t begin, size_t end) {
    size_t i;
    for (i = begin; i < end; i++) {
        CtScope sc;
        if (ct->enums[i].state == TC_CT_SUCCESS ||
            ct->enums[i].state == TC_CT_FAILURE) {
            continue;
        }
        memset(&sc, 0, sizeof(sc));
        sc.ct = ct;
        sc.an = ct->an;
        sc.module = ct->enums[i].def->module;
        if (!ct_eval_enum_slot(&sc, i)) {
            return 0;
        }
    }
    return 1;
}

static int eval_decl_range(TcCt *ct, size_t begin, size_t end) {
    size_t i;
    for (i = begin; i < end; i++) {
        CtScope sc;
        const TcCtValue *value = NULL;
        if (ct->decls[i].state == TC_CT_SUCCESS ||
            ct->decls[i].state == TC_CT_FAILURE) {
            continue;
        }
        memset(&sc, 0, sizeof(sc));
        sc.ct = ct;
        sc.an = ct->an;
        sc.module = ct->decls[i].module;
        sc.func_member = SIZE_MAX;
        if (!ct_eval_decl_slot(&sc, i, &value)) {
            return 0;
        }
    }
    return 1;
}

static int eval_local_slot(TcCt *ct, size_t i) {
    CtScope sc;
    const TcCtValue *value = NULL;
    CtUnitIndex *unit;
    size_t unit_index;
    if (ct->locals[i].state != TC_CT_EMPTY) {
        return 1;
    }
    unit_index = ct_unit_slot(ct, ct->locals[i].module,
                              ct->locals[i].func_member);
    if (unit_index == SIZE_MAX) {
        ct->internal = 1;
        return 0;
    }
    unit = &ct->units[unit_index];
    memset(&sc, 0, sizeof(sc));
    sc.ct = ct;
    sc.an = ct->an;
    sc.module = ct->locals[i].module;
    sc.body = unit->body;
    sc.nbody = unit->nbody;
    sc.func_member = ct->locals[i].func_member;
    sc.stmt_index = ct->locals[i].stmt_index;
    sc.unit_index = unit_index;
    if (!ct_eval_local_slot(&sc, i, &value)) {
        return 0;
    }
    return 1;
}

static int eval_local_range(TcCt *ct, size_t begin, size_t end) {
    size_t i;
    for (i = begin; i < end; i++) {
        if (!eval_local_slot(ct, i)) {
            return 0;
        }
    }
    return 1;
}

static int eval_all_roots(TcCt *ct) {
    size_t module;
    /* Start roots in module_order. Within a module the grammar orders enum
     * declarations before module values and function/program bodies. */
    for (module = 0; module < ct->an->nmodules; module++) {
        CtModuleMap *map = &ct->module_maps[module];
        if (map->enum_base > ct->nenums ||
            map->decl_base > ct->ndecls ||
            map->local_base > ct->nlocals ||
            map->nenums > ct->nenums - map->enum_base ||
            map->ndecls > ct->ndecls - map->decl_base ||
            map->nlocals > ct->nlocals - map->local_base) {
            ct->internal = 1;
            return 0;
        }
        if (!eval_enum_range(ct, map->enum_base,
                             map->enum_base + map->nenums) ||
            !eval_decl_range(ct, map->decl_base,
                             map->decl_base + map->ndecls) ||
            !eval_local_range(ct, map->local_base,
                              map->local_base + map->nlocals)) {
            return 0;
        }
    }
    return 1;
}

int tc_ct_run(TcAnalysis *an, TcCtDiagnostic *out_diag) {
    TcCt *ct;
    if (an == NULL || an->ct != NULL) {
        return -1;
    }
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_set_stage(TC_MEM_STAGE_CT);
#endif
    ct = (TcCt *)tc_arena_alloc0(&an->ct_arena, sizeof(TcCt));
    if (ct == NULL) {
        an->impl = TC_IMPL_OOM;
        return -1;
    }
    memset(ct, 0, sizeof(*ct));
    ct->an = an;
    an->ct = ct;
    build_tables(ct);
    if (!eval_all_roots(ct) || ct->internal) {
        if (ct->internal || !ct->has_failure) {
            if (an->impl == TC_IMPL_OK) {
                an->impl = TC_IMPL_INTERNAL;
            }
            return -1;
        }
        if (out_diag != NULL) {
            *out_diag = ct->failure;
        }
        return 0;
    }
    return 1;
}

/* ------------------------------------------------------------------------- */
/* Result accessors and byte images.                                         */
/* ------------------------------------------------------------------------- */

const TcCtValue *tc_ct_module_value(const TcAnalysis *an, uint32_t module,
                                    size_t decl_index) {
    TcCt *ct = an != NULL ? (TcCt *)an->ct : NULL;
    size_t slot;
    if (ct == NULL) {
        return NULL;
    }
    if (module >= an->nmodules ||
        decl_index >= ct->module_maps[module].ndecls) {
        return NULL;
    }
    tc_perf_stats_lookup_call(TC_PERF_CT_VALUE);
    slot = ct_decl_slot(ct, module, decl_index);
    if (slot == SIZE_MAX) {
        return NULL;
    }
    tc_perf_stats_direct_access(TC_PERF_CT_VALUE);
    return ct->decls[slot].state == TC_CT_SUCCESS ? ct->decls[slot].value
                                                 : NULL;
}

const TcCtValue *tc_ct_module_value_by_member(const TcAnalysis *an,
                                              uint32_t module,
                                               const TcMemberRetained *member) {
    if (member == NULL) {
        return NULL;
    }
    return tc_ct_module_value(an, module, member->decl_index);
}

const TcCtValue *tc_ct_local_value(const TcAnalysis *an, uint32_t module,
                                   size_t func_member, size_t stmt_index) {
    TcCt *ct = an != NULL ? (TcCt *)an->ct : NULL;
    size_t slot;
    if (ct == NULL) {
        return NULL;
    }
    if (module >= an->nmodules ||
        (func_member != SIZE_MAX &&
         func_member >= an->modules[module].nretained)) {
        return NULL;
    }
    tc_perf_stats_lookup_call(TC_PERF_CT_LOCAL);
    slot = ct_local_slot(ct, module, func_member, stmt_index);
    if (slot == SIZE_MAX) {
        return NULL;
    }
    tc_perf_stats_direct_access(TC_PERF_CT_LOCAL);
    tc_perf_stats_direct_access(TC_PERF_CT_LOCAL);
    return ct->locals[slot].state == TC_CT_SUCCESS ? ct->locals[slot].value
                                                  : NULL;
}

size_t tc_ct_eval_count(const TcAnalysis *an) {
    const TcCt *ct = an != NULL ? (const TcCt *)an->ct : NULL;
    return ct != NULL ? ct->eval_count : 0;
}

int tc_ct_decl_is_static(const TcAnalysis *an, uint32_t module,
                         size_t decl_index) {
    TcCt *ct = an != NULL ? (TcCt *)an->ct : NULL;
    size_t slot;
    if (ct == NULL) {
        return -1;
    }
    if (module >= an->nmodules ||
        decl_index >= ct->module_maps[module].ndecls) {
        return -1;
    }
    tc_perf_stats_lookup_call(TC_PERF_CT_VALUE);
    slot = ct_decl_slot(ct, module, decl_index);
    if (slot == SIZE_MAX) {
        return -1;
    }
    tc_perf_stats_direct_access(TC_PERF_CT_VALUE);
    return ct->decls[slot].member != NULL &&
                   ct->decls[slot].member->kind == TC_MEM_STATIC
               ? 1
               : 0;
}

static void write_scalar_image(uint8_t *bytes, uint64_t bits, unsigned width,
                               int little_endian) {
    unsigned size = width / 8u;
    unsigned i;
    for (i = 0; i < size; i++) {
        unsigned shift = little_endian ? i * 8u : (size - 1u - i) * 8u;
        bytes[i] = (uint8_t)((bits >> shift) & 0xffu);
    }
}

static int fill_image(TcAnalysis *an, const TcCtValue *value, uint8_t *bytes,
                      size_t size, size_t offset) {
    size_t value_size;
    int ok = 0;
    unsigned width;
    int little_endian = an->profile != NULL ? an->profile->little_endian : 1;
    value_size = (size_t)tc_sem_type_size(an, value->type, &ok);
    if (!ok || offset > size || value_size > size - offset) {
        return 0;
    }
    if (value->kind == TC_CT_STRUCT) {
        TcStructDef *def = tc_sem_struct_for_type(an, value->type);
        size_t i;
        if (def == NULL || def->nfields != value->nfields) {
            return 0;
        }
        for (i = 0; i < def->nfields; i++) {
            if (value->fields[i] == NULL ||
                !fill_image(an, value->fields[i], bytes, size,
                            offset + (size_t)def->fields[i].offset)) {
                return 0;
            }
        }
        return 1;
    }
    width = ct_bits(an, value->type);
    if (width == 0 || width != value_size * 8u) {
        return 0;
    }
    write_scalar_image(bytes + offset, value->bits, width, little_endian);
    return 1;
}

#define TC_CT_MAX_IMAGE_BYTES (64u * 1024u * 1024u)

const TcInitImage *tc_ct_value_image(TcAnalysis *an, const TcCtValue *value,
                                     int *ok) {
    TcCtValue *mutable_value = (TcCtValue *)value;
    TcInitImage *image;
    uint8_t *bytes;
    size_t size;
    int size_ok = 0;
    TcArena *arena;
    if (ok != NULL) {
        *ok = 0;
    }
    if (an == NULL || value == NULL) {
        return NULL;
    }
    arena = an->ct_released ? &an->arena : &an->ct_arena;
    if (value->image != NULL) {
        if (ok != NULL) {
            *ok = 1;
        }
        return value->image;
    }
    size = (size_t)tc_sem_type_size(an, value->type, &size_ok);
    if (!size_ok || size == 0) {
        return NULL;
    }
    if (size > TC_CT_MAX_IMAGE_BYTES) {
        an->impl = TC_IMPL_INTERNAL;
        return NULL;
    }
    image = (TcInitImage *)tc_arena_alloc0(arena, sizeof(TcInitImage));
    bytes = (uint8_t *)tc_arena_alloc0(arena, size);
    if (image == NULL || bytes == NULL) {
        /* Image materialization is also a read-only query after Analyze; do
         * not jump into a completed analysis frame. */
        an->impl = TC_IMPL_OOM;
        return NULL;
    }
    if (!fill_image(an, value, bytes, size, 0)) {
        return NULL;
    }
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_copy(size);
#endif
    image->bytes = bytes;
    image->size = size;
    mutable_value->image = image;
    if (ok != NULL) {
        *ok = 1;
    }
    return image;
}
