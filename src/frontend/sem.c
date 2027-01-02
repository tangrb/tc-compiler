/* TC 0.0.46 IMPORT and SEM implementation (standard §3–§6, §13.2). */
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
/* Analysis-private state.                                                   */
/* ------------------------------------------------------------------------- */


const char *sem_member_key(const void *context, size_t index) {
    const TcModuleSem *module = (const TcModuleSem *)context;
    return module->members[index].name;
}

const char *sem_field_key(const void *context, size_t index) {
    const TcStructDef *def = (const TcStructDef *)context;
    return def->fields[index].name;
}

const char *sem_label_key(const void *context, size_t index) {
    const Sem *sem = (const Sem *)context;
    return sem->labels[index];
}

void sem_index_status(TcAnalysis *an, int status) {
    if (status == 0) {
        an->impl = TC_IMPL_OOM;
        longjmp(an->env, 1);
    }
    if (status < 0) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
}

void sem_find_status(TcAnalysis *an, int status) {
    if (status < 0) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
}

int find_label_index(const Sem *s, const char *name) {
    size_t index = 0;
    int found = tc_name_index_find_counted(
        TC_PERF_LABEL, &s->label_index, sem_label_key, (void *)s, s->nlabels,
        name, &index);
    sem_find_status(s->an, found);
    if (!found) {
        return -1;
    }
    if (index > (size_t)INT_MAX) {
        s->an->impl = TC_IMPL_INTERNAL;
        longjmp(s->an->env, 1);
    }
    return (int)index;
}


/* ------------------------------------------------------------------------- */
/* Allocation and diagnostics.                                               */
/* ------------------------------------------------------------------------- */

void *an_alloc(TcAnalysis *an, size_t size) {
    void *p = tc_arena_alloc0(&an->arena, size);
    if (p == NULL) {
        an->impl = TC_IMPL_OOM;
        longjmp(an->env, 1);
    }
    return p;
}

void *sem_alloc(TcAnalysis *an, size_t size) {
    void *p = tc_arena_alloc0(&an->sem_scratch, size);
    if (p == NULL) {
        an->impl = TC_IMPL_OOM;
        longjmp(an->env, 1);
    }
    return p;
}

void *function_alloc(Sem *s, size_t size) {
    void *p = tc_arena_alloc0(s->scratch, size);
    if (p == NULL) {
        s->an->impl = TC_IMPL_OOM;
        longjmp(s->an->env, 1);
    }
    return p;
}

char *an_strdup(TcAnalysis *an, const char *text) {
    char *p = tc_arena_strdup(&an->arena, text);
    if (p == NULL) {
        an->impl = TC_IMPL_OOM;
        longjmp(an->env, 1);
    }
    return p;
}

static void sem_push_diag(TcAnalysis *an, const TcDiagnostic *diag) {
    if (tc_diag_buffer_count(an->diags) >= TC_FRONTEND_MAX_DIAGNOSTICS) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    if (tc_diag_buffer_push(an->diags, diag) != TC_IMPL_OK) {
        an->impl = TC_IMPL_OOM;
        longjmp(an->env, 1);
    }
}

static void sem_emit_diag(Sem *s, TcDiagnostic *diag) {
    if (!s->flow_ordered) {
        sem_push_diag(s->an, diag);
        return;
    }
    if (s->flow_node > UINT32_MAX || s->flow_order == UINT32_MAX) {
        s->an->impl = TC_IMPL_INTERNAL;
        longjmp(s->an->env, 1);
    }
    {
        TcDiagOrder order;
        TcImplError status;
        order.module_index = s->module_index;
        order.unit_index = s->diag_unit;
        order.node_index = (uint32_t)s->flow_node;
        order.check_order = s->flow_order++;
        status = tc_diag_buffer_push_ordered_key(s->an->diags, diag, &order);
        if (status != TC_IMPL_OK) {
            s->an->impl = status == TC_IMPL_OOM ? TC_IMPL_OOM : TC_IMPL_INTERNAL;
            longjmp(s->an->env, 1);
        }
    }
    if (tc_diag_buffer_count(s->an->diags) > TC_FRONTEND_MAX_DIAGNOSTICS) {
        s->an->impl = TC_IMPL_INTERNAL;
        longjmp(s->an->env, 1);
    }
}

void sem_push_import_diag(TcAnalysis *an, const TcDiagnostic *diag) {
    if (tc_diag_buffer_count(an->graph->import_diags) >=
        TC_FRONTEND_MAX_DIAGNOSTICS) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    if (tc_diag_buffer_push(an->graph->import_diags, diag) != TC_IMPL_OK) {
        an->impl = TC_IMPL_OOM;
        longjmp(an->env, 1);
    }
}

void sem_diag(Sem *s, TcDiagCode code, TcSpan span, const TcSpan *related,
                     TcDiagOrigin origin, TcDiagSite site, TcDiagPhase phase,
                     uint32_t site_id) {
    TcDiagnostic diag;
    const char *file = span.file;
    if (file == NULL) {
        file = s->an->graph->modules[s->module_index].path;
    }
    if (!tc_diag_make(&diag, code, TC_STAGE_SEM, s->module_index, file,
                      span.line, span.column)) {
        s->an->impl = TC_IMPL_INTERNAL;
        longjmp(s->an->env, 1);
    }
    diag.origin = origin;
    diag.site = site;
    diag.site_id = site_id;
    diag.site_phase = phase;
    if (related != NULL) {
        diag.has_related = 1;
        diag.related.file = related->file;
        diag.related.line = related->line;
        diag.related.column = related->column;
    }
    sem_emit_diag(s, &diag);
}

void sem_diag_simple(Sem *s, TcDiagCode code, TcSpan span) {
    sem_diag(s, code, span, NULL, TC_DIAG_ORIGIN_OPERAND, TC_DIAG_SITE_NONE,
             TC_DIAG_PHASE_NONE, 0);
}

void sem_diag_related(Sem *s, TcDiagCode code, TcSpan span,
                             TcSpan related) {
    sem_diag(s, code, span, &related, TC_DIAG_ORIGIN_OPERAND,
             TC_DIAG_SITE_NONE, TC_DIAG_PHASE_NONE, 0);
}

/* Safety diagnostics are construction-level: the operand checks of the same
 * construction still precede them at one position (standard §12.2 #9).  Call
 * safety is the §8.8.2 exception and is emitted in the call-site SAFETY phase
 * so it precedes the LHS and argument checks. */
static void sem_diag_safety(Sem *s, TcDiagCode code, TcSpan span,
                            int is_call, uint32_t site_id) {
    if (is_call) {
        sem_diag(s, code, span, NULL, TC_DIAG_ORIGIN_CONSTRUCT,
                 TC_DIAG_SITE_CALL, TC_DIAG_PHASE_SAFETY, site_id);
    } else {
        sem_diag(s, code, span, NULL, TC_DIAG_ORIGIN_CONSTRUCT,
                 TC_DIAG_SITE_NONE, TC_DIAG_PHASE_NONE, 0);
    }
}

/* Returns 0 after reporting an unsafe instruction used outside an unsafe
 * context.  const_expr shapes are deferred to CONST_FORM. */
int check_unsafe_operation(Sem *s, TcSpan span) {
    TcDiagCode code;
    if (s->skip_safety || s->unsafe_context) {
        return 1;
    }
    code = s->fn_safe ? TC_CE_SAFE_VIOLATION : TC_CE_UNSAFE_OPERATION;
    sem_diag_safety(s, code, span, 0, 0);
    return 0;
}

/* Direct call safety: target existence is checked before this (§8.8.2).  The
 * @safe assertion wins over UNSAFE_CALL/FAST_CALL (standard §9.3/§9.8). */
int check_call_safety(Sem *s, const TcMember *func, TcSpan span,
                             uint32_t site_id) {
    int callee_unsafe;
    int callee_fast;
    int callee_safe;
    TcDiagCode code;
    if (s->skip_safety || s->unsafe_context || func->kind != TC_MEM_FUNC) {
        return 1;
    }
    parse_func_effects(tc_member_func_const(func), &callee_unsafe, &callee_fast, &callee_safe);
    (void)callee_safe;
    if (callee_unsafe) {
        code = TC_CE_UNSAFE_CALL;
    } else if (callee_fast) {
        code = TC_CE_FAST_CALL;
    } else {
        return 1;
    }
    if (s->fn_safe) {
        code = TC_CE_SAFE_VIOLATION;
    }
    sem_diag_safety(s, code, span, 1, site_id);
    return 0;
}

void sem_diag_flow(Sem *s, TcDiagCode code, TcSpan span) {
    sem_diag(s, code, span, NULL, TC_DIAG_ORIGIN_CONSTRUCT,
             TC_DIAG_SITE_NONE, TC_DIAG_PHASE_NONE, 0);
}

int check_indirect_call_safety(Sem *s, TcSpan span, uint32_t site_id) {
    TcDiagCode code;
    if (s->skip_safety || s->unsafe_context) {
        return 1;
    }
    code = s->fn_safe ? TC_CE_SAFE_VIOLATION : TC_CE_UNSAFE_OPERATION;
    sem_diag_safety(s, code, span, 1, site_id);
    return 0;
}

/* ------------------------------------------------------------------------- */
/* Small type helpers.                                                       */
/* ------------------------------------------------------------------------- */

int type_is_integer(const TcType *t) {
    return t != NULL && tc_type_is_integer(t);
}

int type_is_fixed_integer(const TcType *t) {
    if (t == NULL) {
        return 0;
    }
    switch (t->tag) {
    case TC_TY_I8:
    case TC_TY_U8:
    case TC_TY_I16:
    case TC_TY_U16:
    case TC_TY_I32:
    case TC_TY_U32:
    case TC_TY_I64:
    case TC_TY_U64:
        return 1;
    default:
        return 0;
    }
}

int type_is_signed_integer(const TcType *t) {
    return t != NULL && tc_type_is_signed_integer(t);
}

int type_is_float(const TcType *t) {
    return t != NULL && (t->tag == TC_TY_F32 || t->tag == TC_TY_F64);
}

int type_is_bool(const TcType *t) { return t != NULL && t->tag == TC_TY_BOOL; }

int type_is_ptr(const TcType *t) { return t != NULL && t->tag == TC_TY_PTR; }

int type_is_fnptr(const TcType *t) {
    return t != NULL && t->tag == TC_TY_FNPTR;
}

int type_is_enum(TcAnalysis *an, const TcType *t) {
    return enum_def_for_type(an, t) != NULL;
}

int type_is_struct(TcAnalysis *an, const TcType *t) {
    return t != NULL && t->tag == TC_TY_STRUCT && !type_is_enum(an, t);
}

int type_is_void(const TcType *t) { return t != NULL && t->tag == TC_TY_VOID; }

int parse_func_has_annotation(const TcParseFunc *func, const char *name) {
    size_t i;
    for (i = 0; i < func->nannotations; i++) {
        if (strcmp(func->annotations[i].name, name) == 0) {
            return 1;
        }
    }
    return 0;
}

/* Lexical safety/optimization effects of a function annotation set.  The
 * annotation matrix itself is validated separately; callers only need the
 * context a function body establishes and the caller requirements a target
 * imposes (standard §8.6/§9.3/§9.6). */
void parse_func_effects(const TcParseFunc *func, int *unsafe,
                               int *fast, int *safe_) {
    *unsafe = parse_func_has_annotation(func, "unsafe");
    *fast = parse_func_has_annotation(func, "fast") ||
            parse_func_has_annotation(func, "fast_math");
    *safe_ = parse_func_has_annotation(func, "safe");
}

uint64_t width_max(unsigned bits) {
    if (bits >= 64u) {
        return UINT64_MAX;
    }
    return (1ull << bits) - 1ull;
}

static uint64_t signed_min_magnitude(unsigned bits) {
    if (bits >= 64u) {
        return 1ull << 63;
    }
    return 1ull << (bits - 1u);
}

static uint64_t signed_max(unsigned bits) {
    if (bits >= 64u) {
        return (1ull << 63) - 1ull;
    }
    return (1ull << (bits - 1u)) - 1ull;
}

unsigned type_bits(const TcAnalysis *an, const TcType *t) {
    TcEnumDef *def = enum_def_for_type((TcAnalysis *)an, t);
    if (def != NULL) {
        return tc_type_bits(def->underlying, an->W);
    }
    return tc_type_bits(t, an->W);
}

TcStructSlot *struct_slot(TcAnalysis *an, uint32_t id) {
    if (id >= an->nstructs) {
        return NULL;
    }
    return &an->structs[id];
}

const TcField *find_struct_field(TcAnalysis *an,
                                        const TcStructDef *def,
                                        const char *name) {
    size_t index = 0;
    int found;
    if (def == NULL || name == NULL) {
        return NULL;
    }
    if (an == NULL || def->id >= an->nstructs ||
        an->structs[def->id].def != def) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    found = tc_name_index_find_counted(
        TC_PERF_FIELD, &an->structs[def->id].field_index, sem_field_key, def,
        def->nfields, name, &index);
    sem_find_status(an, found);
    return found ? &def->fields[index] : NULL;
}

/* Size of a value type in bytes; 0 with *ok = 0 for void/invalid. */
uint64_t type_size(TcAnalysis *an, const TcType *t, int *ok) {
    uint64_t bits;
    TcEnumDef *enum_def;
    if (t == NULL) {
        *ok = 0;
        return 0;
    }
    enum_def = enum_def_for_type(an, t);
    if (enum_def != NULL) {
        bits = tc_type_bits(enum_def->underlying, an->W);
        if (bits == 0) {
            *ok = 0;
            return 0;
        }
        *ok = 1;
        return (uint64_t)bits / 8u;
    }
    if (t->tag == TC_TY_STRUCT) {
        TcStructSlot *slot = struct_slot(an, t->struct_.struct_id);
        if (slot == NULL || slot->state != 2) {
            *ok = 0;
            return 0;
        }
        *ok = 1;
        return slot->def->size;
    }
    if (t->tag == TC_TY_VOID) {
        *ok = 0;
        return 0;
    }
    bits = tc_type_bits(t, an->W);
    if (bits == 0) {
        *ok = 0;
        return 0;
    }
    *ok = 1;
    return (uint64_t)bits / 8u;
}

const TcField *tc_sem_find_field(TcAnalysis *an, const TcStructDef *def,
                                 const char *name) {
    return find_struct_field(an, def, name);
}

unsigned tc_sem_type_bits(const TcAnalysis *an, const TcType *type) {
    return type_bits(an, type);
}

uint64_t tc_sem_type_size(TcAnalysis *an, const TcType *type, int *ok) {
    return type_size(an, type, ok);
}

int value_fits_signed(uint64_t magnitude, int negative, unsigned bits) {
    if (bits == 0 || bits > 64u) {
        return 0;
    }
    if (negative) {
        return magnitude <= signed_min_magnitude(bits);
    }
    return magnitude <= signed_max(bits);
}

int value_fits_unsigned(uint64_t magnitude, int negative, unsigned bits) {
    if (bits == 0 || bits > 64u || negative) {
        return 0;
    }
    return magnitude <= width_max(bits);
}

/* ------------------------------------------------------------------------- */
/* Analysis entry point.                                                     */
/* ------------------------------------------------------------------------- */

static void set_result_diag(TcAnalysis *an, const TcDiagnostic *diag) {
    TcAnalysisDiag *out = &an->result_diag;
    if (diag == NULL) {
        return;
    }
    memset(out, 0, sizeof(*out));
    out->code = diag->code;
    out->stage = diag->stage;
    out->span = (TcSpan){0};
    out->span.invalid_byte_offset = TC_SPAN_NO_INVALID_BYTE;
    out->span.file = an_strdup(an, diag->primary.file);
    out->span.line = diag->primary.line;
    out->span.column = diag->primary.column;
    if (diag->has_related) {
        out->has_related = 1;
        out->related = (TcSpan){0};
        out->related.invalid_byte_offset = TC_SPAN_NO_INVALID_BYTE;
        out->related.file = an_strdup(an, diag->related.file);
        out->related.line = diag->related.line;
        out->related.column = diag->related.column;
    }
}

/* CT-stage result diagnostic (standard §4.10/§12.5.1).  The primary position
 * is the target declaration; CT reports at most one failure and keeps no
 * related position. */
void tc_sem_set_result_diag(TcAnalysis *an, TcDiagCode code, TcStage stage,
                            const TcSpan *span) {
    TcAnalysisDiag *out = &an->result_diag;
    memset(out, 0, sizeof(*out));
    out->code = code;
    out->stage = stage;
    out->span = (TcSpan){0};
    out->span.invalid_byte_offset = TC_SPAN_NO_INVALID_BYTE;
    out->span.file = an_strdup(an, span != NULL ? span->file : NULL);
    out->span.line = span != NULL ? span->line : 0;
    out->span.column = span != NULL ? span->column : 0;
}

static void set_lexsyn_diag(TcAnalysis *an, const TcFrontendDiag *diag) {
    TcAnalysisDiag *out = &an->result_diag;
    memset(out, 0, sizeof(*out));
    out->code = diag->code;
    out->stage = diag->stage;
    out->span = diag->span;
    out->span.file = an_strdup(an, diag->span.file);
    if (diag->has_related) {
        out->has_related = 1;
        out->related = diag->related;
        out->related.file = an_strdup(an, diag->related.file);
    }
}

static void release_parse_arenas(TcAnalysis *an) {
    if (an == NULL || an->parse_released) {
        return;
    }
    tc_module_graph_release_parse(an->graph);
    an->parse_released = 1;
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_lifecycle_parse_released(an->nmodules);
#endif
}

static TcAnalysis *analyze_impl(const char *root_path,
                                const TcPlatformProfile *profile,
                                unsigned addr_width,
                                const char *const *include_roots,
                                size_t ninclude_roots, int sem_only,
                                TcPathContext *paths,
                                const TcModuleRootSource *source, int aot_mode,
                                TcAnalysisStatus *out_status,
                                TcAnalysisDiag *out_diag, TcImplError *out_impl) {
    const TcAllocator *alloc;
    TcAnalysis *an;
    TcModuleGraph *graph;
    TcPlatformProfile fallback;
    size_t total_structs = 0;
    size_t total_enums = 0;
    size_t mi;
    int jumped;
    if (out_status == NULL || out_diag == NULL || out_impl == NULL ||
        root_path == NULL || (addr_width != 32 && addr_width != 64)) {
        if (out_impl != NULL) {
            *out_impl = TC_IMPL_USAGE;
        }
        return NULL;
    }
    if (profile == NULL) {
        int ok = addr_width == 32 ? tc_profile_init_generic_w32(&fallback)
                                  : tc_profile_init_aarch64_linux_user(&fallback);
        if (!ok) {
            *out_impl = TC_IMPL_INTERNAL;
            return NULL;
        }
        profile = &fallback;
    }
    alloc = profile->alloc != NULL ? profile->alloc : tc_allocator_libc();
    if (profile->addr_width != addr_width) {
        *out_impl = TC_IMPL_USAGE;
        return NULL;
    }
    memset(out_diag, 0, sizeof(*out_diag));
    *out_impl = TC_IMPL_OK;
    {
        TcConditionEnv conditions;
        TcModuleRootSource source_copy;
        const TcModuleRootSource *load_source = source;
        memset(&conditions, 0, sizeof(conditions));
        conditions.word_size = addr_width;
        conditions.mode = TC_COND_STATIC;
        conditions.target = TC_COND_TARGET_NONE;
        conditions.platform = TC_COND_PLATFORM_NONE;
        conditions.checked = profile->checked_build;
        if (source != NULL && source->conditions == NULL) {
            source_copy = *source;
            source_copy.conditions = &conditions;
            load_source = &source_copy;
        }
        graph = load_source != NULL
                    ? tc_module_graph_load_source(load_source, include_roots,
                                                  ninclude_roots, paths)
                    : tc_module_graph_load_with_paths_conditions(
                          root_path, include_roots, ninclude_roots, paths,
                          &conditions);
    }
    if (graph == NULL) {
        *out_status = TC_ANALYSIS_IMPL;
        *out_impl = TC_IMPL_OOM;
        return NULL;
    }
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_set_stage(TC_MEM_STAGE_SEM);
#endif
    an = (TcAnalysis *)alloc->alloc(alloc->ctx, sizeof(TcAnalysis));
    if (an == NULL) {
        tc_module_graph_destroy(graph);
        *out_status = TC_ANALYSIS_IMPL;
        *out_impl = TC_IMPL_OOM;
        return NULL;
    }
    memset(an, 0, sizeof(*an));
    an->alloc = alloc;
    /* Independent arenas must not add a 64 KiB reservation to tiny programs. */
    tc_arena_init_compact(&an->arena, alloc);
    tc_arena_init_compact(&an->sem_scratch, alloc);
    tc_arena_init_compact(&an->function_scratch, alloc);
    tc_arena_init_compact(&an->ct_arena, alloc);
    tc_arena_init_compact(&an->ir_builder, alloc);
    tc_arena_init_compact(&an->ir_arena, alloc);
    an->W = addr_width;
    an->aot_mode = aot_mode;
    an->graph = graph;
    jumped = setjmp(an->env);
    if (jumped != 0) {
        *out_status = TC_ANALYSIS_IMPL;
        *out_impl = an->impl != TC_IMPL_OK ? an->impl : TC_IMPL_INTERNAL;
        return an;
    }
    an->profile = (TcPlatformProfile *)an_alloc(an, sizeof(TcPlatformProfile));
    *an->profile = *profile;
    if (profile->include_roots != NULL && profile->ninclude_roots != 0) {
        const char **roots = (const char **)an_alloc(
            an, profile->ninclude_roots * sizeof(const char *));
        size_t ri;
        for (ri = 0; ri < profile->ninclude_roots; ri++) {
            roots[ri] = an_strdup(an, profile->include_roots[ri]);
        }
        an->profile->include_roots = roots;
    } else {
        an->profile->include_roots = NULL;
        an->profile->ninclude_roots = 0;
    }
    an->diags = tc_diag_buffer_create(alloc);
    an->types = tc_type_table_create(alloc);
    if (an->diags == NULL || an->types == NULL) {
        tc_analysis_destroy(an);
        *out_status = TC_ANALYSIS_IMPL;
        *out_impl = TC_IMPL_OOM;
        return NULL;
    }
    if (graph->impl != TC_IMPL_OK) {
        *out_status = TC_ANALYSIS_IMPL;
        *out_impl = graph->impl;
        return an;
    }
    if (graph->root_not_program) {
        *out_status = TC_ANALYSIS_ROOT_NOT_PROGRAM;
        *out_impl = TC_IMPL_USAGE;
        return an;
    }
    if (graph->has_lexsyn) {
        set_lexsyn_diag(an, &graph->lexsyn);
        *out_status = TC_ANALYSIS_DIAGNOSTIC;
        *out_diag = an->result_diag;
        return an;
    }
    an->nmodules = graph->nmodules;
    an->modules = (TcModuleSem *)an_alloc(
        an, (an->nmodules == 0 ? 1u : an->nmodules) * sizeof(TcModuleSem));
    memset(an->modules, 0,
           (an->nmodules == 0 ? 1u : an->nmodules) * sizeof(TcModuleSem));
    for (mi = 0; mi < an->nmodules; mi++) {
        an->modules[mi].info = &graph->modules[mi];
        an->modules[mi].analysis = an;
        an->modules[mi].index = (uint32_t)mi;
        total_structs += graph->modules[mi].parse->nstructs;
        total_enums += graph->modules[mi].parse->nenums;
    }
    an->structs = (TcStructSlot *)an_alloc(
        an, (total_structs == 0 ? 1u : total_structs) * sizeof(TcStructSlot));
    memset(an->structs, 0,
           (total_structs == 0 ? 1u : total_structs) * sizeof(TcStructSlot));
    an->enum_base = total_structs;
    if (total_enums != 0u) {
        an->enums = (TcEnumSlot *)an_alloc(
            an, total_enums * sizeof(TcEnumSlot));
        memset(an->enums, 0, total_enums * sizeof(TcEnumSlot));
    }
    build_members(an);
    check_duplicate_members(an);
    check_import_name_conflicts(an);
    {
        const TcDiagnostic *first = tc_diag_buffer_first(graph->import_diags);
        if (first != NULL) {
            set_result_diag(an, first);
            if (tc_sem_publish_retained(an) != 0) {
                an->impl = TC_IMPL_INTERNAL;
                longjmp(an->env, 1);
            }
            if (sem_only) {
                release_parse_arenas(an);
            }
            *out_status = TC_ANALYSIS_DIAGNOSTIC;
            *out_diag = an->result_diag;
            return an;
        }
    }
    resolve_enum_underlyings(an);
    resolve_structs(an);
    resolve_signatures(an);
    resolve_module_value_types(an);
    resolve_enum_variants(an);
    check_annotations(an);
    check_all_units(an);
    {
        TcImplError intrinsic_types =
            tc_intrinsic_prepare_types(an->types);
        if (intrinsic_types != TC_IMPL_OK) {
            an->impl = intrinsic_types == TC_IMPL_OOM
                           ? TC_IMPL_OOM
                           : TC_IMPL_INTERNAL;
            longjmp(an->env, 1);
        }
    }
    {
        const TcDiagnostic *first = tc_diag_buffer_first(an->diags);
        if (first != NULL) {
            if (!tc_type_table_freeze(an->types)) {
                an->impl = TC_IMPL_INTERNAL;
                longjmp(an->env, 1);
            }
            set_result_diag(an, first);
            if (tc_sem_publish_retained(an) != 0) {
                an->impl = TC_IMPL_INTERNAL;
                longjmp(an->env, 1);
            }
            if (sem_only) {
                release_parse_arenas(an);
            }
            *out_status = TC_ANALYSIS_DIAGNOSTIC;
            *out_diag = an->result_diag;
            return an;
        }
    }
    if (sem_only) {
        if (!tc_type_table_freeze(an->types)) {
            an->impl = TC_IMPL_INTERNAL;
            longjmp(an->env, 1);
        }
        if (tc_sem_publish_retained(an) != 0) {
            an->impl = TC_IMPL_INTERNAL;
            longjmp(an->env, 1);
        }
        release_parse_arenas(an);
        *out_status = TC_ANALYSIS_OK;
        return an;
    }
    {
        size_t i;
        for (i = 0; i < an->nenums; i++) {
            if (an->enums[i].def->underlying == NULL ||
                !tc_type_table_lower_enum(an->types, an->enums[i].def->type,
                                          an->enums[i].def->underlying)) {
                an->impl = TC_IMPL_INTERNAL;
                longjmp(an->env, 1);
            }
        }
    }
    if (!tc_type_table_freeze(an->types)) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    if (tc_sem_publish_retained(an) != 0) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    {
        TcCtDiagnostic ct_diag;
        int ct_status;
        memset(&ct_diag, 0, sizeof(ct_diag));
        ct_status = tc_ct_run(an, &ct_diag);
        if (ct_status != 1) {
            if (ct_status < 0 || an->impl != TC_IMPL_OK) {
                *out_status = TC_ANALYSIS_IMPL;
                *out_impl = an->impl != TC_IMPL_OK ? an->impl
                                                   : TC_IMPL_INTERNAL;
                return an;
            }
            tc_sem_set_result_diag(an, ct_diag.code, TC_STAGE_CT,
                                   &ct_diag.span);
            *out_status = TC_ANALYSIS_DIAGNOSTIC;
            *out_diag = an->result_diag;
            return an;
        }
    }
    if (tc_ir_build(an) != 0) {
        *out_status = TC_ANALYSIS_IMPL;
        *out_impl = an->impl != TC_IMPL_OK ? an->impl : TC_IMPL_INTERNAL;
        return an;
    }
    release_parse_arenas(an);
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_lifecycle_release(TC_MEM_LIFECYCLE_IR_BUILDER,
                                   an->ir_builder.total);
#endif
    tc_arena_destroy(&an->ir_builder);
    *out_status = TC_ANALYSIS_OK;
    return an;
}

TcAnalysis *tc_analyze_with_profile(const char *root_path,
                                    const TcPlatformProfile *profile,
                                    unsigned addr_width,
                                    const char *const *include_roots,
                                    size_t ninclude_roots,
                                    TcAnalysisStatus *out_status,
                                    TcAnalysisDiag *out_diag,
                                    TcImplError *out_impl) {
    return analyze_impl(root_path, profile, addr_width, include_roots,
                        ninclude_roots, 0, NULL, NULL, 1, out_status, out_diag,
                        out_impl);
}

TcAnalysis *tc_analyze_with_paths(const char *root_path,
                                  const TcPlatformProfile *profile,
                                  unsigned addr_width,
                                  const char *const *include_roots,
                                  size_t ninclude_roots,
                                  TcPathContext *paths,
                                  TcAnalysisStatus *out_status,
                                  TcAnalysisDiag *out_diag,
                                  TcImplError *out_impl) {
    return analyze_impl(root_path, profile, addr_width, include_roots,
                        ninclude_roots, 0, paths, NULL, 1, out_status, out_diag,
                        out_impl);
}

TcAnalysis *tc_analyze_with_paths_mode(const char *root_path,
                                       const TcPlatformProfile *profile,
                                       unsigned addr_width,
                                       const char *const *include_roots,
                                       size_t ninclude_roots,
                                       TcPathContext *paths, int aot_mode,
                                       TcAnalysisStatus *out_status,
                                       TcAnalysisDiag *out_diag,
                                       TcImplError *out_impl) {
    return analyze_impl(root_path, profile, addr_width, include_roots,
                        ninclude_roots, 0, paths, NULL, aot_mode, out_status,
                        out_diag, out_impl);
}

TcAnalysis *tc_analyze_source(const TcModuleRootSource *source,
                              const TcPlatformProfile *profile,
                              unsigned addr_width,
                              const char *const *include_roots,
                              size_t ninclude_roots,
                              TcPathContext *paths,
                              TcAnalysisStatus *out_status,
                              TcAnalysisDiag *out_diag,
                              TcImplError *out_impl) {
    if (source == NULL) {
        if (out_impl != NULL) {
            *out_impl = TC_IMPL_USAGE;
        }
        return NULL;
    }
    return analyze_impl(source->path, profile, addr_width, include_roots,
                        ninclude_roots, 0, paths, source, 1, out_status, out_diag,
                        out_impl);
}

TcAnalysis *tc_analyze_source_mode(const TcModuleRootSource *source,
                                   const TcPlatformProfile *profile,
                                   unsigned addr_width,
                                   const char *const *include_roots,
                                   size_t ninclude_roots,
                                   TcPathContext *paths, int aot_mode,
                                   TcAnalysisStatus *out_status,
                                   TcAnalysisDiag *out_diag,
                                   TcImplError *out_impl) {
    if (source == NULL) {
        if (out_impl != NULL) {
            *out_impl = TC_IMPL_USAGE;
        }
        return NULL;
    }
    return analyze_impl(source->path, profile, addr_width, include_roots,
                        ninclude_roots, 0, paths, source, aot_mode, out_status,
                        out_diag, out_impl);
}

TcAnalysis *tc_analyze(const char *root_path, unsigned addr_width,
                       const char *const *include_roots,
                       size_t ninclude_roots, TcAnalysisStatus *out_status,
                       TcAnalysisDiag *out_diag, TcImplError *out_impl) {
    return analyze_impl(root_path, NULL, addr_width, include_roots,
                        ninclude_roots, 0, NULL, NULL, 1, out_status, out_diag,
                        out_impl);
}

TcAnalysis *tc_analyze_sem_only(const char *root_path, unsigned addr_width,
                                const char *const *include_roots,
                                size_t ninclude_roots,
                                TcAnalysisStatus *out_status,
                                TcAnalysisDiag *out_diag,
                                TcImplError *out_impl) {
    return analyze_impl(root_path, NULL, addr_width, include_roots,
                        ninclude_roots, 1, NULL, NULL, 1, out_status, out_diag,
                        out_impl);
}

TcAnalysis *tc_analyze_sem_only_with_paths(
    const char *root_path, unsigned addr_width,
    const char *const *include_roots, size_t ninclude_roots,
    TcPathContext *paths, TcAnalysisStatus *out_status,
    TcAnalysisDiag *out_diag, TcImplError *out_impl) {
    return analyze_impl(root_path, NULL, addr_width, include_roots,
                        ninclude_roots, 1, paths, NULL, 1, out_status, out_diag,
                        out_impl);
}

TcAnalysis *tc_analyze_sem_only_with_paths_mode(
    const char *root_path, const TcPlatformProfile *profile,
    unsigned addr_width, const char *const *include_roots,
    size_t ninclude_roots, TcPathContext *paths, int aot_mode,
    TcAnalysisStatus *out_status, TcAnalysisDiag *out_diag,
    TcImplError *out_impl) {
    return analyze_impl(root_path, profile, addr_width, include_roots,
                        ninclude_roots, 1, paths, NULL, aot_mode, out_status,
                        out_diag, out_impl);
}

TcAnalysis *tc_analyze_sem_only_source_mode(
    const TcModuleRootSource *source, const TcPlatformProfile *profile,
    unsigned addr_width, const char *const *include_roots,
    size_t ninclude_roots, TcPathContext *paths, int aot_mode,
    TcAnalysisStatus *out_status, TcAnalysisDiag *out_diag,
    TcImplError *out_impl) {
    if (source == NULL) {
        if (out_impl != NULL) {
            *out_impl = TC_IMPL_USAGE;
        }
        return NULL;
    }
    return analyze_impl(source->path, profile, addr_width, include_roots,
                        ninclude_roots, 1, paths, source, aot_mode, out_status,
                        out_diag, out_impl);
}

void tc_analysis_destroy(TcAnalysis *analysis) {
    const TcAllocator *alloc;
    size_t mi;
    if (analysis == NULL) {
        return;
    }
    alloc = analysis->alloc;
    (void)mi;
    tc_type_table_destroy(analysis->types);
    tc_diag_buffer_destroy(analysis->diags);
    tc_arena_destroy(&analysis->ir_builder);
    tc_arena_destroy(&analysis->ct_arena);
    tc_arena_destroy(&analysis->sem_scratch);
    tc_arena_destroy(&analysis->function_scratch);
    tc_arena_destroy(&analysis->ir_arena);
    if (analysis->graph != NULL) {
        tc_module_graph_destroy(analysis->graph);
    }
    tc_arena_destroy(&analysis->arena);
    alloc->free(alloc->ctx, analysis);
}

const TcIR *tc_analysis_ir(const TcAnalysis *analysis) {
    return analysis == NULL ? NULL : analysis->ir;
}

const char *tc_analysis_failure_path(const TcAnalysis *analysis) {
    return analysis == NULL || analysis->graph == NULL
               ? NULL
               : analysis->graph->failed_display;
}

const TcTypeTable *tc_analysis_type_table(const TcAnalysis *analysis) {
    return analysis == NULL ? NULL : analysis->types;
}

int tc_analysis_type_table_frozen(const TcAnalysis *analysis) {
    return analysis != NULL && analysis->types != NULL &&
           tc_type_table_is_frozen(analysis->types);
}

unsigned tc_analysis_addr_width(const TcAnalysis *analysis) {
    return analysis == NULL ? 0 : analysis->W;
}

size_t tc_analysis_module_count(const TcAnalysis *analysis) {
    return analysis == NULL ? 0 : analysis->nmodules;
}

const char *tc_analysis_module_path(const TcAnalysis *analysis, size_t index) {
    if (analysis == NULL || index >= analysis->nmodules) {
        return NULL;
    }
    return analysis->modules[index].info->path;
}

size_t tc_analysis_input_count(const TcAnalysis *analysis) {
    return analysis == NULL || analysis->graph == NULL
               ? 0u
               : analysis->graph->nmodules +
                     (analysis->graph->failed_path != NULL ? 1u : 0u);
}

const char *tc_analysis_input_path(const TcAnalysis *analysis, size_t index) {
    if (analysis == NULL || analysis->graph == NULL) {
        return NULL;
    }
    if (index < analysis->graph->nmodules) {
        return analysis->graph->modules[index].path;
    }
    if (index == analysis->graph->nmodules) {
        return analysis->graph->failed_path;
    }
    return NULL;
}

uint64_t tc_analysis_input_selected_hash(const TcAnalysis *analysis, size_t index) {
    if (analysis == NULL || analysis->graph == NULL ||
        index >= tc_analysis_input_count(analysis)) {
        return 0u;
    }
    if (index < analysis->graph->nmodules) {
        return analysis->graph->modules[index].selected_token_hash;
    }
    return 0u;
}

const TcStructDef *tc_analysis_find_struct(const TcAnalysis *analysis,
                                           const char *module_path,
                                           const char *struct_name) {
    size_t mi;
    if (analysis == NULL || struct_name == NULL) {
        return NULL;
    }
    for (mi = 0; mi < analysis->nmodules; mi++) {
        TcModuleSem *module = &analysis->modules[mi];
        if (module_path != NULL &&
            strcmp(module->info->path, module_path) != 0) {
            continue;
        }
        {
            TcMemberRetained *m = find_retained_member(module, struct_name);
            if (m != NULL && m->kind == TC_MEM_STRUCT) {
                return tc_member_retained_sdef_const(m);
            }
        }
    }
    return NULL;
}

const TcEnumDef *tc_analysis_find_enum(const TcAnalysis *analysis,
                                       const char *module_path,
                                       const char *enum_name) {
    size_t mi;
    if (analysis == NULL || enum_name == NULL) {
        return NULL;
    }
    for (mi = 0; mi < analysis->nmodules; mi++) {
        TcModuleSem *module = &analysis->modules[mi];
        if (module_path != NULL &&
            strcmp(module->info->path, module_path) != 0) {
            continue;
        }
        {
            TcMemberRetained *member = find_retained_member(module, enum_name);
            if (member != NULL && member->kind == TC_MEM_ENUM) {
                return member->result.enumeration.edef;
            }
        }
    }
    return NULL;
}

const TcFuncSig *tc_analysis_find_func(const TcAnalysis *analysis,
                                       const char *module_path,
                                       const char *func_name) {
    size_t mi;
    if (analysis == NULL || func_name == NULL) {
        return NULL;
    }
    for (mi = 0; mi < analysis->nmodules; mi++) {
        TcModuleSem *module = &analysis->modules[mi];
        TcMemberRetained *member;
        if (module_path != NULL &&
            strcmp(module->info->path, module_path) != 0) {
            continue;
        }
        member = find_retained_member_kind(module, func_name, TC_PERF_FUNCTION);
        if (member != NULL && member->kind == TC_MEM_FUNC) {
            return &member->sig;
        }
    }
    return NULL;
}

const char *tc_analysis_member_module(const TcAnalysis *analysis,
                                      const char *module_path,
                                      const char *member_name) {
    size_t mi;
    if (analysis == NULL || member_name == NULL) {
        return NULL;
    }
    for (mi = 0; mi < analysis->nmodules; mi++) {
        TcModuleSem *module = &analysis->modules[mi];
        if (module_path != NULL &&
            strcmp(module->info->path, module_path) != 0) {
            continue;
        }
        if (find_retained_member(module, member_name) != NULL) {
            return module->info->path;
        }
    }
    return NULL;
}
