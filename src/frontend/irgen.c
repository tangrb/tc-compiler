/* TC 0.0.46 IR finalization (design §3): parse IR + frozen SEM facts + CT
 * results -> TcIR.
 *
 * Runs only after SEM and CT accepted the program.  The frozen type table is
 * read-only; no source names survive in operands (field paths become base vreg
 * plus field indices), while call/make argument names are kept in TcArg.name
 * as design §3.1 requires.  A reference to an aggregate `const` is inlined as
 * a `make` of the const value at the use site; `const` occupies no object
 * (standard §4.7/§9.5).  Every module instance, struct, function, const and
 * static object carries its module id.
 */
#include "frontend/irgen.h"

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

typedef struct {
    TcAnalysis *an;
    TcIR *ir;
    TcObject *objects;
    size_t nobjects;
    size_t capobjects;
    TcConst *consts;
    size_t nconsts;
    size_t capconsts;
    uint32_t **static_ids;
    uint32_t **func_ids;
    /* program top-level var object per body statement (SIZE_MAX = none). */
    uint32_t *prog_vars;
    size_t nprog_vars;
    TcUnit *units;
    size_t nunits;
    size_t capunits;
} IrBuild;

/* ------------------------------------------------------------------------- */
/* Growable arena-backed arrays.                                             */
/* ------------------------------------------------------------------------- */

static void *ir_alloc(TcAnalysis *an, size_t size) {
    void *p = tc_arena_alloc0(&an->ir_builder, size == 0 ? 1u : size);
    if (p == NULL) {
        an->impl = TC_IMPL_OOM;
        longjmp(an->env, 1);
    }
    return p;
}

static char *ir_strdup(TcAnalysis *an, const char *text) {
    size_t size = strlen(text) + 1u;
    char *copy = (char *)ir_alloc(an, size);
    memcpy(copy, text, size);
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_copy(size);
#endif
    return copy;
}

static char *ir_strndup(TcAnalysis *an, const char *text, size_t length) {
    char *copy = (char *)ir_alloc(an, length + 1u);
    memcpy(copy, text, length);
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_copy(length);
#endif
    copy[length] = '\0';
    return copy;
}

static void *grow_array(TcAnalysis *an, void *old, size_t old_count,
                        size_t new_count, size_t element) {
    void *fresh = ir_alloc(an, new_count * element);
    if (old_count != 0) {
        memcpy(fresh, old, old_count * element);
#ifdef TC_FRONTEND_MEMORY_STATS
        tc_mem_stats_copy(old_count * element);
#endif
    }
    return fresh;
}

static uint32_t add_object(IrBuild *b, TcObject object) {
    if (b->nobjects == b->capobjects) {
        size_t cap = b->capobjects == 0 ? 16u : b->capobjects * 2u;
        TcObject *fresh = (TcObject *)ir_alloc(b->an, cap * sizeof(TcObject));
        if (b->nobjects != 0) {
            memcpy(fresh, b->objects, b->nobjects * sizeof(TcObject));
#ifdef TC_FRONTEND_MEMORY_STATS
            tc_mem_stats_copy(b->nobjects * sizeof(TcObject));
#endif
        }
        b->objects = fresh;
        b->capobjects = cap;
    }
    object.id = (uint32_t)b->nobjects;
    b->objects[b->nobjects] = object;
    return (uint32_t)b->nobjects++;
}

static uint32_t add_const(IrBuild *b, TcConst value) {
    if (b->nconsts == b->capconsts) {
        size_t cap = b->capconsts == 0 ? 16u : b->capconsts * 2u;
        TcConst *fresh = (TcConst *)ir_alloc(b->an, cap * sizeof(TcConst));
        if (b->nconsts != 0) {
            memcpy(fresh, b->consts, b->nconsts * sizeof(TcConst));
#ifdef TC_FRONTEND_MEMORY_STATS
            tc_mem_stats_copy(b->nconsts * sizeof(TcConst));
#endif
        }
        b->consts = fresh;
        b->capconsts = cap;
    }
    value.id = (uint32_t)b->nconsts;
    b->consts[b->nconsts] = value;
    return (uint32_t)b->nconsts++;
}

static void add_static_object(IrBuild *b, uint32_t module, size_t decl_index,
                              uint32_t object) {
    if (module >= b->an->nmodules || b->static_ids == NULL ||
        b->static_ids[module] == NULL ||
        decl_index >= b->an->modules[module].info->parse->nconsts ||
        b->static_ids[module][decl_index] != UINT32_MAX) {
        b->an->impl = TC_IMPL_INTERNAL;
        longjmp(b->an->env, 1);
    }
    b->static_ids[module][decl_index] = object;
    tc_perf_stats_index_insert(TC_PERF_INDEX_IR_STATIC);
}

static uint32_t static_object_for(const IrBuild *b, uint32_t module,
                                  size_t decl_index) {
    TcParseModule *parse;
    tc_perf_stats_lookup_call(TC_PERF_STATIC);
    if (module >= b->an->nmodules || b->static_ids == NULL) {
        b->an->impl = TC_IMPL_INTERNAL;
        longjmp(b->an->env, 1);
    }
    parse = b->an->modules[module].info->parse;
    if (decl_index >= parse->nconsts || b->static_ids[module] == NULL) {
        b->an->impl = TC_IMPL_INTERNAL;
        longjmp(b->an->env, 1);
    }
    tc_perf_stats_direct_access(TC_PERF_STATIC);
    return b->static_ids[module][decl_index];
}

static uint32_t func_id_for(const IrBuild *b, uint32_t module,
                            const TcParseFunc *func) {
    TcParseModule *parse;
    size_t parse_index;
    tc_perf_stats_lookup_call(TC_PERF_FUNCTION);
    if (module >= b->an->nmodules || b->func_ids == NULL || func == NULL) {
        b->an->impl = TC_IMPL_INTERNAL;
        longjmp(b->an->env, 1);
    }
    parse = b->an->modules[module].info->parse;
    parse_index = (size_t)(func - parse->funcs);
    if (parse_index >= parse->nfuncs || b->func_ids[module] == NULL) {
        b->an->impl = TC_IMPL_INTERNAL;
        longjmp(b->an->env, 1);
    }
    tc_perf_stats_direct_access(TC_PERF_FUNCTION);
    return b->func_ids[module][parse_index];
}

static TcUnit *add_unit(IrBuild *b) {
    TcUnit *unit;
    if (b->nunits == b->capunits) {
        size_t cap = b->capunits == 0 ? 8u : b->capunits * 2u;
        TcUnit *fresh = (TcUnit *)ir_alloc(b->an, cap * sizeof(TcUnit));
        if (b->nunits != 0) {
            memcpy(fresh, b->units, b->nunits * sizeof(TcUnit));
#ifdef TC_FRONTEND_MEMORY_STATS
            tc_mem_stats_copy(b->nunits * sizeof(TcUnit));
#endif
        }
        b->units = fresh;
        b->capunits = cap;
    }
    unit = &b->units[b->nunits++];
    memset(unit, 0, sizeof(*unit));
    return unit;
}

/* ------------------------------------------------------------------------- */
/* Static layout: import-DAG reverse topological order, module source order.  */
/* ------------------------------------------------------------------------- */

static void order_heap_push(size_t *heap, size_t *count, size_t value) {
    size_t at = (*count)++;
    while (at != 0) {
        size_t parent = (at - 1u) / 2u;
        if (heap[parent] <= value) {
            break;
        }
        heap[at] = heap[parent];
        at = parent;
    }
    heap[at] = value;
}

static size_t order_heap_pop(size_t *heap, size_t *count) {
    size_t result = heap[0];
    size_t value = heap[--(*count)];
    size_t at = 0;
    while (at * 2u + 1u < *count) {
        size_t child = at * 2u + 1u;
        if (child + 1u < *count && heap[child + 1u] < heap[child]) {
            child++;
        }
        if (value <= heap[child]) {
            break;
        }
        heap[at] = heap[child];
        at = child;
    }
    if (*count != 0) {
        heap[at] = value;
    }
    return result;
}

static size_t *reverse_module_order(IrBuild *b) {
    TcAnalysis *an = b->an;
    size_t n = an->nmodules;
    size_t *order = (size_t *)ir_alloc(an, (n == 0 ? 1u : n) * sizeof(size_t));
    uint8_t *done = (uint8_t *)ir_alloc(an, n == 0 ? 1u : n);
    size_t *indeg = (size_t *)ir_alloc(an, (n == 0 ? 1u : n) * sizeof(size_t));
    size_t *heap = (size_t *)ir_alloc(an, (n == 0 ? 1u : n) * sizeof(size_t));
    size_t heap_count = 0;
    size_t produced = 0;
    size_t i;
    memset(done, 0, n == 0 ? 1u : n);
    for (i = 0; i < n; i++) {
        indeg[i] = 0;
    }
    for (i = 0; i < n; i++) {
        TcModuleInfo *info = an->modules[i].info;
        size_t k;
        for (k = 0; k < info->nimports; k++) {
            uint32_t target = info->import_targets[k];
            if (target != TC_MODULE_NO_TARGET && target < n) {
                /* Reverse graph: the imported module gains an in-edge from
                 * its importer, so importers are emitted first. */
                indeg[target]++;
            }
        }
    }
    for (i = 0; i < n; i++) {
        if (indeg[i] == 0) {
            order_heap_push(heap, &heap_count, i);
        }
    }
    while (heap_count != 0) {
        size_t pick = order_heap_pop(heap, &heap_count);
        TcModuleInfo *info;
        size_t k;
        done[pick] = 1;
        order[produced++] = pick;
        info = an->modules[pick].info;
        for (k = 0; k < info->nimports; k++) {
            uint32_t target = info->import_targets[k];
            if (target != TC_MODULE_NO_TARGET && target < n && !done[target] &&
                indeg[target] != 0) {
                indeg[target]--;
                if (indeg[target] == 0) {
                    order_heap_push(heap, &heap_count, target);
                }
            }
        }
    }
    if (produced < n) {
        /* A cycle would have been diagnosed in IMPORT; keep determinism. */
        for (i = 0; i < n; i++) {
            if (!done[i]) {
                order[produced++] = i;
            }
        }
    }
    return order;
}

static int align_up(TcAnalysis *an, uint64_t value, uint64_t alignment,
                    uint64_t *out) {
    if (!tc_checked_align_up_u64(value, alignment, out)) {
        an->impl = TC_IMPL_INTERNAL;
        return 0;
    }
    return 1;
}

static void build_static_objects(IrBuild *b) {
    TcAnalysis *an = b->an;
    size_t *order = reverse_module_order(b);
    uint64_t pointer_align = an->W / 8u;
    uint64_t offset = 0;
    size_t oi;
    size_t mi;
    if (an->nmodules > SIZE_MAX / sizeof(uint32_t *)) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    b->static_ids = (uint32_t **)ir_alloc(
        an, (an->nmodules == 0 ? 1u : an->nmodules) * sizeof(uint32_t *));
    tc_perf_stats_index_alloc(
        TC_PERF_INDEX_IR_STATIC,
        (an->nmodules == 0 ? 1u : an->nmodules) * sizeof(uint32_t *));
    tc_perf_stats_index_zero_slots(TC_PERF_INDEX_IR_STATIC, an->nmodules);
    b->prog_vars = NULL;
    b->nprog_vars = 0;
    for (mi = 0; mi < an->nmodules; mi++) {
        TcParseModule *parse = an->modules[mi].info->parse;
        size_t map_count = parse->nconsts == 0 ? 1u : parse->nconsts;
        size_t map_bytes;
        if (map_count > SIZE_MAX / sizeof(uint32_t)) {
            an->impl = TC_IMPL_INTERNAL;
            longjmp(an->env, 1);
        }
        map_bytes = map_count * sizeof(uint32_t);
        b->static_ids[mi] = (uint32_t *)ir_alloc(an, map_bytes);
        for (oi = 0; oi < parse->nconsts; oi++) {
            b->static_ids[mi][oi] = UINT32_MAX;
        }
        tc_perf_stats_index_alloc(TC_PERF_INDEX_IR_STATIC, map_bytes);
        tc_perf_stats_index_zero_slots(TC_PERF_INDEX_IR_STATIC, parse->nconsts);
        if (parse->is_program) {
            b->nprog_vars = parse->nbody;
            b->prog_vars = (uint32_t *)ir_alloc(
                an, (parse->nbody == 0 ? 1u : parse->nbody) * sizeof(uint32_t));
            {
                size_t i;
                for (i = 0; i < parse->nbody; i++) {
                    b->prog_vars[i] = UINT32_MAX;
                }
            }
        }
    }
    for (oi = 0; oi < an->nmodules; oi++) {
        uint32_t module = (uint32_t)order[oi];
        TcParseModule *parse = an->modules[module].info->parse;
        if (parse->is_program) {
            size_t i;
            for (i = 0; i < parse->nbody; i++) {
                const TcParseStmt *stmt = &parse->body[i];
                TcObject object;
                int ok = 0;
                uint64_t size;
                const TcType *type;
                if (stmt->kind != TC_STMT_VAR) {
                    continue;
                }
                /* The declared type was resolved by SEM; resolve the parse
                 * type again through the frozen table (lookup only). */
                {
                    TcParseArg arg;
                    memset(&arg, 0, sizeof(arg));
                    arg.kind = TC_PARG_TYPE;
                    *tc_parse_arg_type(&arg) = tc_parse_stmt_var_const(stmt)->type;
                    type = tc_sem_resolve_type_arg(an, module, &arg);
                }
                if (type == NULL) {
                    an->impl = TC_IMPL_INTERNAL;
                    return;
                }
                size = tc_sem_type_size(an, type, &ok);
                if (!ok) {
                    if (an->impl == TC_IMPL_OK) {
                        an->impl = TC_IMPL_INTERNAL;
                    }
                    return;
                }
                memset(&object, 0, sizeof(object));
                object.module = module;
                object.region = TC_REG_STATIC;
                if (!align_up(an, offset, pointer_align, &offset)) {
                    return;
                }
                object.offset = offset;
                object.size = size;
                object.type = type;
                object.lifetime = TC_LIFE_PROGRAM;
                object.init = NULL;
                object.writable = 1;
                object.parent = TC_OBJECT_NO_PARENT;
                b->prog_vars[i] = add_object(b, object);
                if (!tc_checked_add_u64(offset, size, &offset)) {
                    if (an->impl == TC_IMPL_OK) {
                        an->impl = TC_IMPL_INTERNAL;
                    }
                    return;
                }
            }
        } else {
            size_t i;
            for (i = 0; i < parse->nconsts; i++) {
                const TcParseConstDecl *decl = &parse->consts[i];
                TcMemberRetained *member;
                TcCtValue *value;
                TcObject object;
                int ok = 0;
                uint64_t size;
                const TcInitImage *image;
                if (!decl->is_static) {
                    continue;
                }
                member = tc_sem_find_retained_member(&an->modules[module], decl->name);
                if (member == NULL || tc_member_retained_type(member) == NULL) {
                    an->impl = TC_IMPL_INTERNAL;
                    return;
                }
                value = (TcCtValue *)tc_ct_module_value_by_member(
                    an, module, member);
                size = tc_sem_type_size(an, tc_member_retained_type(member), &ok);
                if (value == NULL || !ok) {
                    if (an->impl == TC_IMPL_OK) {
                        an->impl = TC_IMPL_INTERNAL;
                    }
                    return;
                }
                image = tc_ct_value_image(an, value, &ok);
                if (!ok || image == NULL) {
                    if (an->impl == TC_IMPL_OK) {
                        an->impl = TC_IMPL_INTERNAL;
                    }
                    return;
                }
                memset(&object, 0, sizeof(object));
                object.module = module;
                object.region = TC_REG_STATIC;
                if (!align_up(an, offset, pointer_align, &offset)) {
                    return;
                }
                object.offset = offset;
                object.size = size;
                object.type = tc_member_retained_type(member);
                object.lifetime = TC_LIFE_PROGRAM;
                object.init = image;
                object.writable = 1;
                object.parent = TC_OBJECT_NO_PARENT;
                add_static_object(b, module, i, add_object(b, object));
                if (!tc_checked_add_u64(offset, size, &offset)) {
                    if (an->impl == TC_IMPL_OK) {
                        an->impl = TC_IMPL_INTERNAL;
                    }
                    return;
                }
            }
        }
    }
}

/* ------------------------------------------------------------------------- */
/* Module, struct, function and const tables.                                */
/* ------------------------------------------------------------------------- */

static void build_modules(IrBuild *b) {
    TcAnalysis *an = b->an;
    b->ir->modules = (TcModule *)ir_alloc(
        an, (an->nmodules == 0 ? 1u : an->nmodules) * sizeof(TcModule));
    b->ir->nmodules = an->nmodules;
    {
        size_t i;
        for (i = 0; i < an->nmodules; i++) {
            b->ir->modules[i].id = (uint32_t)i;
            b->ir->modules[i].path = an->modules[i].info->display_path;
        }
    }
}

static void build_structs(IrBuild *b) {
    TcAnalysis *an = b->an;
    b->ir->structs = (TcStructDef *)ir_alloc(
        an, (an->nstructs == 0 ? 1u : an->nstructs) * sizeof(TcStructDef));
    b->ir->nstructs = an->nstructs;
    {
        size_t i;
        for (i = 0; i < an->nstructs; i++) {
            b->ir->structs[i] = *an->structs[i].def;
        }
    }
}

static TcFuncFlags func_flags(const TcParseFunc *func) {
    TcFuncFlags flags = 0;
    size_t i;
    for (i = 0; i < func->nannotations; i++) {
        const char *name = func->annotations[i].name;
        if (strcmp(name, "unsafe") == 0) {
            flags |= TC_FN_UNSAFE;
        } else if (strcmp(name, "safe") == 0) {
            flags |= TC_FN_SAFE;
        } else if (strcmp(name, "fast") == 0) {
            flags |= TC_FN_FAST;
        } else if (strcmp(name, "fast_math") == 0) {
            flags |= TC_FN_FAST_MATH;
        } else if (strcmp(name, "pure") == 0) {
            flags |= TC_FN_PURE;
        } else if (strcmp(name, "readonly") == 0) {
            flags |= TC_FN_READONLY;
        } else if (strcmp(name, "nounwind") == 0) {
            flags |= TC_FN_NOUNWIND;
        } else if (strcmp(name, "willreturn") == 0) {
            flags |= TC_FN_WILLRETURN;
        } else if (strcmp(name, "no_overflow") == 0) {
            flags |= TC_FN_NO_OVERFLOW;
        } else if (strcmp(name, "inline") == 0) {
            flags |= TC_FN_INLINE;
        } else if (strcmp(name, "noinline") == 0) {
            flags |= TC_FN_NOINLINE;
        }
    }
    return flags;
}

static void build_funcs(IrBuild *b) {
    TcAnalysis *an = b->an;
    size_t total = 0;
    size_t mi;
    for (mi = 0; mi < an->nmodules; mi++) {
        size_t count = an->modules[mi].info->parse->nfuncs;
        if (count > SIZE_MAX - total) {
            an->impl = TC_IMPL_INTERNAL;
            longjmp(an->env, 1);
        }
        total += count;
    }
    if (total > UINT32_MAX || total > SIZE_MAX / sizeof(TcFunc) ||
        an->nmodules > SIZE_MAX / sizeof(uint32_t *)) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    b->ir->funcs = (TcFunc *)ir_alloc(
        an, (total == 0 ? 1u : total) * sizeof(TcFunc));
    b->ir->nfuncs = 0;
    b->func_ids = (uint32_t **)ir_alloc(
        an, (an->nmodules == 0 ? 1u : an->nmodules) * sizeof(uint32_t *));
    tc_perf_stats_index_alloc(
        TC_PERF_INDEX_IR_FUNCTION,
        (an->nmodules == 0 ? 1u : an->nmodules) * sizeof(uint32_t *));
    tc_perf_stats_index_zero_slots(TC_PERF_INDEX_IR_FUNCTION, an->nmodules);
    for (mi = 0; mi < an->nmodules; mi++) {
        TcParseModule *parse = an->modules[mi].info->parse;
        size_t map_count = parse->nfuncs == 0 ? 1u : parse->nfuncs;
        size_t map_bytes;
        if (map_count > SIZE_MAX / sizeof(uint32_t)) {
            an->impl = TC_IMPL_INTERNAL;
            longjmp(an->env, 1);
        }
        map_bytes = map_count * sizeof(uint32_t);
        b->func_ids[mi] = (uint32_t *)ir_alloc(an, map_bytes);
        {
            size_t i;
            for (i = 0; i < parse->nfuncs; i++) {
                b->func_ids[mi][i] = UINT32_MAX;
            }
        }
        tc_perf_stats_index_alloc(TC_PERF_INDEX_IR_FUNCTION, map_bytes);
        tc_perf_stats_index_zero_slots(TC_PERF_INDEX_IR_FUNCTION, parse->nfuncs);
    }
    for (mi = 0; mi < an->nmodules; mi++) {
        TcParseModule *parse = an->modules[mi].info->parse;
        size_t i;
        for (i = 0; i < parse->nfuncs; i++) {
            TcParseFunc *func = &parse->funcs[i];
            TcMemberRetained *member =
                tc_sem_retained_func_member(an, (uint32_t)mi, i);
            TcFunc *out;
            if (member == NULL || member->kind != TC_MEM_FUNC ||
                member->sig.ret == NULL) {
                an->impl = TC_IMPL_INTERNAL;
                return;
            }
            out = &b->ir->funcs[b->ir->nfuncs];
            memset(out, 0, sizeof(*out));
            out->id = (uint32_t)b->ir->nfuncs;
            out->module = (uint32_t)mi;
            out->name = func->name;
            out->sig = member->sig;
            out->flags = func_flags(func);
            out->body = NULL;
            b->func_ids[mi][i] = out->id;
            tc_perf_stats_index_insert(TC_PERF_INDEX_IR_FUNCTION);
            b->ir->nfuncs++;
        }
    }
}

static void build_consts(IrBuild *b) {
    TcAnalysis *an = b->an;
    size_t mi;
    size_t total = 0;
    for (mi = 0; mi < an->nmodules; mi++) {
        total += an->modules[mi].info->parse->nconsts;
    }
    b->consts = (TcConst *)ir_alloc(
        an, (total == 0 ? 1u : total) * sizeof(TcConst));
    b->nconsts = 0;
    b->capconsts = total == 0 ? 1u : total;
    for (mi = 0; mi < an->nmodules; mi++) {
        TcParseModule *parse = an->modules[mi].info->parse;
        size_t i;
        for (i = 0; i < parse->nconsts; i++) {
            const TcParseConstDecl *decl = &parse->consts[i];
            TcMemberRetained *member;
            const TcCtValue *value;
            TcConst entry;
            int ok = 0;
            if (decl->is_static) {
                continue;
            }
            member = tc_sem_find_retained_member(&an->modules[mi], decl->name);
            if (member == NULL || tc_member_retained_type(member) == NULL) {
                an->impl = TC_IMPL_INTERNAL;
                return;
            }
            value = tc_ct_module_value_by_member(an, (uint32_t)mi, member);
            if (value == NULL) {
                if (an->impl == TC_IMPL_OK) {
                    an->impl = TC_IMPL_INTERNAL;
                }
                return;
            }
            memset(&entry, 0, sizeof(entry));
            entry.module = (uint32_t)mi;
            entry.name = decl->name;
            entry.type = tc_member_retained_type(member);
            if (value->kind == TC_CT_STRUCT) {
                entry.bits = 0;
                entry.init = tc_ct_value_image(an, value, &ok);
                if (!ok) {
                    if (an->impl == TC_IMPL_OK) {
                        an->impl = TC_IMPL_INTERNAL;
                    }
                    return;
                }
            } else {
                entry.bits = value->bits;
                entry.init = NULL;
            }
            add_const(b, entry);
        }
    }
}

/* ------------------------------------------------------------------------- */
/* Unit lowering.                                                            */
/* ------------------------------------------------------------------------- */

typedef struct {
    const char *name;
    const TcType *type;
    int is_param;
    int is_const;
    size_t stmt_index; /* SIZE_MAX for parameters */
    uint32_t vreg;
    uint32_t object;
} IrLocal;

typedef TcNameIndex IrLocalIndex;

typedef struct {
    IrBuild *b;
    TcAnalysis *an;
    TcIR *ir;
    TcUnit *unit;
    uint32_t module;
    size_t func_member; /* SIZE_MAX for the program body */
    const TcParseStmt *body;
    size_t nbody;
    const TcParseFunc *func;
    IrLocal *locals;
    size_t nlocals;
    IrLocalIndex local_index;
    const char **labels;
    size_t nlabels;
    TcNameIndex label_index;
    uint32_t *label_block;
    TcBlock *blocks;
    size_t nblocks;
    size_t capblocks;
    size_t *instr_caps;
    size_t capinstr_slots;
    uint32_t cur;
    int terminated;
    const TcType **vreg_types;
    uint32_t *vreg_objects;
    size_t nvregs;
    size_t capvregs;
    size_t cur_stmt;
    unsigned depth;
    uint32_t next_asm_label_suffix;
} UnitBuild;

static const char *ir_label_key(const void *context, size_t index) {
    const UnitBuild *unit = (const UnitBuild *)context;
    return unit->labels[index];
}

static void ir_local_index_grow(UnitBuild *u) {
    size_t cap = u->local_index.cap == 0 ? 16u : u->local_index.cap * 2u;
    uint32_t *slots;
    size_t i;
#ifdef TC_FRONTEND_MEMORY_STATS
    size_t occupied = 0;
#endif
    if (cap < u->local_index.cap || cap > SIZE_MAX / sizeof(uint32_t)) {
        u->an->impl = TC_IMPL_INTERNAL;
        longjmp(u->an->env, 1);
    }
    slots = (uint32_t *)ir_alloc(u->an, cap * sizeof(uint32_t));
    tc_perf_stats_index_growth(TC_PERF_INDEX_SEM_LOCAL);
    tc_perf_stats_index_zero_slots(TC_PERF_INDEX_SEM_LOCAL, cap);
    tc_perf_stats_index_alloc(TC_PERF_INDEX_SEM_LOCAL,
                              cap * sizeof(uint32_t));
    for (i = 0; i < u->local_index.cap; i++) {
        uint32_t value = u->local_index.slots[i];
        if (value != 0u) {
            size_t slot;
            if ((size_t)value > u->nlocals) {
                u->an->impl = TC_IMPL_INTERNAL;
                longjmp(u->an->env, 1);
            }
#ifdef TC_FRONTEND_MEMORY_STATS
            occupied++;
#endif
            slot = (size_t)(tc_frontend_name_hash(u->locals[value - 1u].name) &
                            (cap - 1u));
            while (slots[slot] != 0u) {
                slot = (slot + 1u) & (cap - 1u);
            }
            slots[slot] = value;
        }
    }
    tc_perf_stats_index_rehash(TC_PERF_INDEX_SEM_LOCAL, occupied);
    u->local_index.slots = slots;
    u->local_index.cap = cap;
}

static void ir_local_index_insert(UnitBuild *u, size_t index) {
    size_t slot;
    if (index >= UINT32_MAX) {
        u->an->impl = TC_IMPL_INTERNAL;
        longjmp(u->an->env, 1);
    }
    tc_perf_stats_index_insert(TC_PERF_INDEX_SEM_LOCAL);
    if (u->local_index.cap == 0u ||
        u->local_index.count + 1u >
            u->local_index.cap - u->local_index.cap / 4u) {
        ir_local_index_grow(u);
    }
    slot = (size_t)(tc_frontend_name_hash(u->locals[index].name) &
                    (u->local_index.cap - 1u));
    while (u->local_index.slots[slot] != 0u) {
        size_t prior = (size_t)u->local_index.slots[slot] - 1u;
        if (prior >= u->nlocals) {
            u->an->impl = TC_IMPL_INTERNAL;
            longjmp(u->an->env, 1);
        }
        if (strcmp(u->locals[prior].name, u->locals[index].name) == 0) {
            return;
        }
        slot = (slot + 1u) & (u->local_index.cap - 1u);
    }
    u->local_index.slots[slot] = (uint32_t)(index + 1u);
    u->local_index.count++;
}

static uint32_t alloc_vreg(UnitBuild *u, const TcType *type, uint32_t object) {
    uint32_t id;
    if (u->nvregs == u->capvregs) {
        size_t cap = u->capvregs == 0 ? 16u : u->capvregs * 2u;
        u->vreg_types = (const TcType **)grow_array(
            u->an, u->vreg_types, u->nvregs, cap, sizeof(const TcType *));
        u->vreg_objects = (uint32_t *)grow_array(
            u->an, u->vreg_objects, u->nvregs, cap, sizeof(uint32_t));
        u->capvregs = cap;
    }
    id = (uint32_t)u->nvregs;
    u->vreg_types[u->nvregs] = type;
    u->vreg_objects[u->nvregs] = object;
    u->nvregs++;
    return id;
}

static size_t grow_capacity(TcAnalysis *an, size_t capacity,
                            size_t element_size) {
    size_t next = capacity == 0 ? 8u : capacity;
    if (capacity != 0) {
        if (capacity > SIZE_MAX / 2u) {
            an->impl = TC_IMPL_INTERNAL;
            longjmp(an->env, 1);
        }
        next = capacity * 2u;
    }
    if (next > SIZE_MAX / element_size) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    return next;
}

static TcBlock *new_block(UnitBuild *u) {
    TcBlock *block;
    if (u->nblocks >= UINT32_MAX) {
        u->an->impl = TC_IMPL_INTERNAL;
        longjmp(u->an->env, 1);
    }
    if (u->nblocks == u->capblocks) {
        size_t cap = grow_capacity(u->an, u->capblocks, sizeof(TcBlock));
        TcBlock *fresh = (TcBlock *)ir_alloc(u->an, cap * sizeof(TcBlock));
        size_t *fresh_caps =
            (size_t *)ir_alloc(u->an, cap * sizeof(*fresh_caps));
        if (u->nblocks != 0) {
            memcpy(fresh, u->blocks, u->nblocks * sizeof(TcBlock));
            memcpy(fresh_caps, u->instr_caps,
                   u->nblocks * sizeof(*fresh_caps));
#ifdef TC_FRONTEND_MEMORY_STATS
            tc_mem_stats_copy(u->nblocks * sizeof(TcBlock));
            tc_mem_stats_copy(u->nblocks * sizeof(*fresh_caps));
#endif
        }
        u->blocks = fresh;
        u->instr_caps = fresh_caps;
        u->capblocks = cap;
        u->capinstr_slots = cap;
    }
    block = &u->blocks[u->nblocks];
    memset(block, 0, sizeof(*block));
    block->id = (uint32_t)u->nblocks;
    u->nblocks++;
    return block;
}

static TcBlock *block_at(UnitBuild *u, uint32_t id) {
    if (id >= u->nblocks) {
        return NULL;
    }
    return &u->blocks[id];
}

static void append_instr(UnitBuild *u, uint32_t block_id,
                         const TcInstr *instr) {
    TcBlock *block = block_at(u, block_id);
    size_t capacity = u->instr_caps[block_id];
    if (block->n >= UINT32_MAX) {
        u->an->impl = TC_IMPL_INTERNAL;
        longjmp(u->an->env, 1);
    }
    if (block->n == capacity) {
        size_t next = grow_capacity(u->an, capacity, sizeof(TcInstr));
        TcInstr *fresh =
            (TcInstr *)ir_alloc(u->an, next * sizeof(TcInstr));
        if (block->n != 0) {
            memcpy(fresh, block->instrs, block->n * sizeof(TcInstr));
#ifdef TC_FRONTEND_MEMORY_STATS
            tc_mem_stats_copy(block->n * sizeof(TcInstr));
#endif
        }
        block->instrs = fresh;
        u->instr_caps[block_id] = next;
    }
    block->instrs[block->n++] = *instr;
}

static int lower_resolve_field_path(UnitBuild *u, const TcType *base,
                                    const char **names, size_t nfields,
                                    uint32_t **out_fields,
                                    const TcType **out_type) {
    const TcType *cur = base;
    uint32_t *fields = (uint32_t *)ir_alloc(
        u->an, (nfields == 0 ? 1u : nfields) * sizeof(uint32_t));
    size_t i;
    for (i = 0; i < nfields; i++) {
        TcStructDef *def = tc_sem_struct_for_type(u->an, cur);
        const TcField *field;
        if (def == NULL) {
            return 0;
        }
        field = tc_sem_find_field(u->an, def, names[i]);
        if (field == NULL) {
            return 0;
        }
        fields[i] = (uint32_t)(field - def->fields);
        cur = field->type;
        if (cur == NULL) {
            return 0;
        }
    }
    if (out_fields != NULL) {
        *out_fields = fields;
    }
    if (out_type != NULL) {
        *out_type = cur;
    }
    return 1;
}

static IrLocal *find_local(UnitBuild *u, const char *name, size_t stmt_index) {
    size_t slot;
    tc_perf_stats_lookup_call(TC_PERF_LOCAL);
    if (u->local_index.cap == 0u) {
        return NULL;
    }
    slot = (size_t)(tc_frontend_name_hash(name) & (u->local_index.cap - 1u));
    while (u->local_index.slots[slot] != 0u) {
        size_t index;
        IrLocal *local;
        tc_perf_stats_probe(TC_PERF_LOCAL);
        index = (size_t)u->local_index.slots[slot] - 1u;
        if (index >= u->nlocals) {
            u->an->impl = TC_IMPL_INTERNAL;
            longjmp(u->an->env, 1);
        }
        local = &u->locals[index];
        if (strcmp(local->name, name) == 0) {
            tc_perf_stats_comparison(TC_PERF_LOCAL);
            if (local->is_param || local->stmt_index < stmt_index) {
                return local;
            }
            return NULL;
        }
        tc_perf_stats_comparison(TC_PERF_LOCAL);
        slot = (slot + 1u) & (u->local_index.cap - 1u);
    }
    return NULL;
}

#ifdef TC_FRONTEND_MEMORY_STATS
static const char *ir_visibility_probe_key(const void *context, size_t index) {
    const UnitBuild *unit = (const UnitBuild *)context;
    return unit->locals[index].name;
}

int tc_irgen_probe_local_visibility(void) {
    TcArena arena;
    UnitBuild unit;
    IrLocal local;
    int ok = 1;
    memset(&unit, 0, sizeof(unit));
    memset(&local, 0, sizeof(local));
    local.name = "probe";
    local.stmt_index = 0u;
    unit.locals = &local;
    unit.nlocals = 1u;
    tc_arena_init(&arena, NULL);
    if (tc_name_index_reserve(&arena, TC_PERF_INDEX_SEM_LOCAL,
                              &unit.local_index, 1u) != 1 ||
        tc_name_index_insert(&arena, TC_PERF_INDEX_SEM_LOCAL,
                             &unit.local_index, ir_visibility_probe_key,
                             &unit, 1u, 0u) != 1) {
        ok = 0;
    } else {
        ok = find_local(&unit, "probe", 0u) == NULL &&
             find_local(&unit, "probe", 1u) == &local;
    }
    tc_arena_destroy(&arena);
    return ok;
}
#endif

typedef enum {
    IR_REF_LOCAL_VAR = 0,
    IR_REF_LOCAL_CONST,
    IR_REF_STATIC,
    IR_REF_CONST,
    IR_REF_FUNC,
    IR_REF_ENUM_VARIANT
} IrRefKind;

typedef struct {
    IrRefKind kind;
    const TcType *type;
    uint32_t base_vreg;
    uint32_t *fields;
    size_t nfields;
    const TcCtValue *ct;
    uint32_t func;
    uint64_t bits;
} IrRef;

/* Resolve a value name path to its final SEM identity.  Like SEM, a bare name
 * first resolves a function/program local; then Self./import members. */
static int lower_resolve(UnitBuild *u, const TcParseValue *v, IrRef *out) {
    TcMemberRetained *member = NULL;
    uint32_t member_module = u->module;
    const char **fields = v->fields;
    size_t nfields = v->nfields;
    size_t consumed = 0;
    memset(out, 0, sizeof(*out));
    if (v->kind != TC_PVAL_NAME) {
        return 0;
    }
    if (strcmp(v->base, "Self") == 0) {
        if (nfields == 0) {
            return 0;
        }
        member = tc_sem_find_retained_member(&u->an->modules[member_module], fields[0]);
        consumed = 1;
    } else {
        TcMemberRetained *import = tc_sem_find_retained_import_prefix(
            &u->an->modules[u->module], v->base, fields, nfields, &consumed);
        if (import != NULL && consumed < nfields &&
            tc_member_retained_import_target(import) != TC_MODULE_NO_TARGET) {
            member_module = tc_member_retained_import_target(import);
            member = tc_sem_find_retained_member_in(u->an, member_module,
                                                    fields[consumed]);
            consumed++;
        }
    }
    if (member != NULL) {
        fields += consumed;
        nfields -= consumed;
        if (member->kind == TC_MEM_ENUM) {
            TcEnumDef *def = member->result.enumeration.edef;
            size_t i;
            if (nfields != 1u) {
                return 0;
            }
            for (i = 0; i < def->nvariants; i++) {
                if (strcmp(def->variants[i].name, fields[0]) == 0) {
                    out->kind = IR_REF_ENUM_VARIANT;
                    out->type = def->type;
                    out->bits = def->variants[i].bits;
                    return 1;
                }
            }
            return 0;
        }
        if (member->kind == TC_MEM_FUNC) {
            const TcParseFunc *func =
                &u->an->modules[member_module].info->parse->funcs[
                    member->parse_index];
            uint32_t id = func_id_for(u->b, member_module, func);
            if (id == UINT32_MAX) {
                return 0;
            }
            out->kind = IR_REF_FUNC;
            out->func = id;
            out->type = NULL;
            return 1;
        }
        if (member->kind == TC_MEM_CONST) {
            const TcCtValue *base = tc_ct_module_value_by_member(
                u->an, member_module, member);
            const TcCtValue *cur = base;
            size_t i;
            if (base == NULL) {
                return 0;
            }
            for (i = 0; i < nfields; i++) {
                TcStructDef *def;
                const TcField *field;
                size_t index;
                if (cur->kind != TC_CT_STRUCT) {
                    return 0;
                }
                def = tc_sem_struct_for_type(u->an, cur->type);
                if (def == NULL) {
                    return 0;
                }
                field = tc_sem_find_field(u->an, def, fields[i]);
                if (field == NULL) {
                    return 0;
                }
                index = (size_t)(field - def->fields);
                if (index >= cur->nfields || cur->fields[index] == NULL) {
                    return 0;
                }
                cur = cur->fields[index];
            }
            out->kind = IR_REF_CONST;
            out->type = cur->type;
            out->ct = cur;
            return 1;
        }
        if (member->kind == TC_MEM_STATIC) {
            uint32_t object = static_object_for(u->b, member_module,
                                                member->decl_index);
            uint32_t vreg;
            uint32_t *indices = NULL;
            const TcType *type = NULL;
            if (object == UINT32_MAX || tc_member_retained_type(member) == NULL) {
                return 0;
            }
            vreg = alloc_vreg(u, tc_member_retained_type(member), object);
            if (!lower_resolve_field_path(u, tc_member_retained_type(member), fields, nfields,
                                          &indices, &type)) {
                return 0;
            }
            out->kind = IR_REF_STATIC;
            out->base_vreg = vreg;
            out->fields = indices;
            out->nfields = nfields;
            out->type = type;
            return 1;
        }
        return 0;
    }
    {
        IrLocal *local = find_local(u, v->base, u->cur_stmt);
        uint32_t *indices = NULL;
        const TcType *type = NULL;
        if (local == NULL) {
            TcMemberRetained *member = tc_sem_find_retained_member_in(
                u->an, u->module, v->base);
            if (member != NULL && member->kind == TC_MEM_ENUM &&
                nfields == 1u) {
                TcEnumDef *def = member->result.enumeration.edef;
                size_t i;
                for (i = 0; i < def->nvariants; i++) {
                    if (strcmp(def->variants[i].name, fields[0]) == 0) {
                        out->kind = IR_REF_ENUM_VARIANT;
                        out->type = def->type;
                        out->bits = def->variants[i].bits;
                        return 1;
                    }
                }
            }
            return 0;
        }
        if (local->is_const) {
            const TcCtValue *base;
            const TcCtValue *cur;
            size_t i;
            base = tc_ct_local_value(u->an, u->module, u->func_member,
                                     local->stmt_index);
            if (base == NULL) {
                return 0;
            }
            cur = base;
            for (i = 0; i < nfields; i++) {
                TcStructDef *def;
                const TcField *field;
                size_t index;
                if (cur->kind != TC_CT_STRUCT) {
                    return 0;
                }
                def = tc_sem_struct_for_type(u->an, cur->type);
                if (def == NULL) {
                    return 0;
                }
                field = tc_sem_find_field(u->an, def, fields[i]);
                if (field == NULL) {
                    return 0;
                }
                index = (size_t)(field - def->fields);
                if (index >= cur->nfields || cur->fields[index] == NULL) {
                    return 0;
                }
                cur = cur->fields[index];
            }
            out->kind = IR_REF_LOCAL_CONST;
            out->type = cur->type;
            out->ct = cur;
            return 1;
        }
        if (!lower_resolve_field_path(u, local->type, fields, nfields,
                                      &indices, &type)) {
            return 0;
        }
        out->kind = IR_REF_LOCAL_VAR;
        out->base_vreg = local->vreg;
        out->fields = indices;
        out->nfields = nfields;
        out->type = type;
        return 1;
    }
    return 0;
}

static uint64_t literal_bits(const TcParseValue *v, unsigned width) {
    uint64_t mask = width >= 64u ? ~(uint64_t)0
                                 : (UINT64_C(1) << width) - 1u;
    switch (v->kind) {
    case TC_PVAL_INT: {
        uint64_t bits = v->int_magnitude & mask;
        if (v->int_negative && bits != 0) {
            bits = (UINT64_C(0) - bits) & mask;
        }
        return bits;
    }
    case TC_PVAL_BOOL:
        return v->bool_value != 0 ? 1u : 0u;
    case TC_PVAL_FLOAT:
        return v->float_bits;
    case TC_PVAL_INF:
        if (width == 32) {
            return v->inf_negative ? UINT64_C(0xff800000)
                                   : UINT64_C(0x7f800000);
        }
        return v->inf_negative ? UINT64_C(0xfff0000000000000)
                               : UINT64_C(0x7ff0000000000000);
    case TC_PVAL_NAN:
        return width == 32 ? UINT64_C(0x7fc00000)
                           : UINT64_C(0x7ff8000000000000);
    case TC_PVAL_NULLPTR:
        return 0;
    default:
        return 0;
    }
}

static int emit_const_make(UnitBuild *u, const TcCtValue *value,
                           TcSpan span, uint32_t *out_vreg);
static int lower_operand(UnitBuild *u, const TcParseValue *v,
                         const TcType *expected, TcOperand *out);

static uint64_t canonical_imm_bits(TcAnalysis *an, const TcType *type,
                                   uint64_t bits) {
    unsigned width = tc_sem_type_bits(an, type);
    if (width != 0u && width < 64u) {
        uint64_t mask = (UINT64_C(1) << width) - 1u;
        bits &= mask;
        if (tc_type_is_signed_integer(type) &&
            (bits & (UINT64_C(1) << (width - 1u))) != 0u) {
            bits |= ~mask;
        }
    }
    return bits;
}

static int emit_const_operand(UnitBuild *u, const TcCtValue *value,
                              TcSpan span, TcOperand *out) {
    if (value->kind == TC_CT_STRUCT) {
        uint32_t vreg = 0;
        if (!emit_const_make(u, value, span, &vreg)) {
            return 0;
        }
        memset(out, 0, sizeof(*out));
        out->kind = TC_OP_VREG;
        out->vreg = vreg;
        return 1;
    }
    memset(out, 0, sizeof(*out));
    out->kind = TC_OP_CONST;
    out->konst.bits = value->bits;
    out->konst.type = value->type;
    return 1;
}

static int emit_const_make(UnitBuild *u, const TcCtValue *value, TcSpan span,
                           uint32_t *out_vreg) {
    TcStructDef *def = tc_sem_struct_for_type(u->an, value->type);
    TcInstr instr;
    TcArg *args;
    uint32_t vreg;
    size_t i;
    if (def == NULL || def->nfields != value->nfields || u->nblocks == 0) {
        return 0;
    }
    args = (TcArg *)ir_alloc(u->an, (def->nfields == 0 ? 1u : def->nfields) *
                                          sizeof(TcArg));
    memset(args, 0, (def->nfields == 0 ? 1u : def->nfields) * sizeof(TcArg));
    for (i = 0; i < def->nfields; i++) {
        const TcCtValue *field = value->fields[i];
        if (field == NULL) {
            return 0;
        }
        if (field->kind == TC_CT_STRUCT) {
            uint32_t nested = 0;
            if (!emit_const_make(u, field, span, &nested)) {
                return 0;
            }
            args[i].value.kind = TC_OP_VREG;
            args[i].value.vreg = nested;
        } else {
            args[i].value.kind = TC_OP_CONST;
            args[i].value.konst.bits = field->bits;
            args[i].value.konst.type = field->type;
        }
        args[i].name = NULL;
    }
    vreg = alloc_vreg(u, value->type, UINT32_MAX);
    memset(&instr, 0, sizeof(instr));
    instr.op = TC_MAKE;
    instr.mode = TC_STRICT;
    instr.type = value->type;
    instr.dst.kind = TC_OP_VREG;
    instr.dst.vreg = vreg;
    instr.args = args;
    instr.nargs = def->nfields;
    instr.span = span;
    append_instr(u, u->cur, &instr);
    *out_vreg = vreg;
    return 1;
}

static int lower_operand(UnitBuild *u, const TcParseValue *v,
                         const TcType *expected, TcOperand *out) {
    unsigned width;
    if (v->kind != TC_PVAL_NAME) {
        width = tc_sem_type_bits(u->an, expected);
        memset(out, 0, sizeof(*out));
        out->kind = TC_OP_CONST;
        out->konst.bits = literal_bits(v, width);
        out->konst.type = expected;
        return 1;
    }
    {
        IrRef ref;
        if (!lower_resolve(u, v, &ref)) {
            return 0;
        }
        if (ref.kind == IR_REF_ENUM_VARIANT) {
            memset(out, 0, sizeof(*out));
            out->kind = TC_OP_CONST;
            out->konst.bits = ref.bits;
            out->konst.type = ref.type;
            return 1;
        }
        if (ref.kind == IR_REF_LOCAL_CONST || ref.kind == IR_REF_CONST) {
            return emit_const_operand(u, ref.ct, v->span, out);
        }
        if (ref.kind == IR_REF_FUNC) {
            return 0;
        }
        memset(out, 0, sizeof(*out));
        if (ref.nfields == 0) {
            out->kind = TC_OP_VREG;
            out->vreg = ref.base_vreg;
        } else {
            out->kind = TC_OP_FIELD;
            out->field.base = ref.base_vreg;
            out->field.fields = ref.fields;
            out->field.nfields = ref.nfields;
        }
        return 1;
    }
}

static int lower_target(UnitBuild *u, const TcParseInstr *instr,
                        TcOperand *out) {
    TcParseValue value;
    IrRef ref;
    memset(out, 0, sizeof(*out));
    if (instr->dst_discard || instr->dst_base == NULL) {
        out->kind = TC_OP_DISCARD;
        return 1;
    }
    memset(&value, 0, sizeof(value));
    value.kind = TC_PVAL_NAME;
    value.base = instr->dst_base;
    value.base_span = instr->dst_base_span;
    value.fields = instr->dst_fields;
    value.field_spans = instr->dst_field_spans;
    value.nfields = instr->dst_nfields;
    if (!lower_resolve(u, &value, &ref)) {
        return 0;
    }
    if (ref.kind == IR_REF_LOCAL_VAR || ref.kind == IR_REF_STATIC) {
        if (ref.nfields == 0) {
            out->kind = TC_OP_VREG;
            out->vreg = ref.base_vreg;
        } else {
            out->kind = TC_OP_FIELD;
            out->field.base = ref.base_vreg;
            out->field.fields = ref.fields;
            out->field.nfields = ref.nfields;
        }
        return 1;
    }
    return 0;
}

static int label_index_of(UnitBuild *u, const char *name) {
    size_t index = 0;
    int found = tc_name_index_find_counted(
        TC_PERF_LABEL, &u->label_index, ir_label_key, u, u->nlabels, name,
        &index);
    if (found < 0) {
        u->an->impl = TC_IMPL_INTERNAL;
        longjmp(u->an->env, 1);
    }
    if (!found) {
        return -1;
    }
    if (index > (size_t)INT_MAX) {
        u->an->impl = TC_IMPL_INTERNAL;
        longjmp(u->an->env, 1);
    }
    return (int)index;
}

static int lower_label_operand(UnitBuild *u, const TcParseValue *v,
                               TcOperand *out) {
    int index;
    if (v->kind != TC_PVAL_NAME || v->nfields != 0) {
        return 0;
    }
    index = label_index_of(u, v->base);
    if (index < 0) {
        return 0;
    }
    memset(out, 0, sizeof(*out));
    out->kind = TC_OP_LABEL;
    out->label = (uint32_t)index;
    return 1;
}

static int lower_function_operand(UnitBuild *u, const TcParseValue *v,
                                  TcOperand *out) {
    IrRef ref;
    if (!lower_resolve(u, v, &ref) || ref.kind != IR_REF_FUNC) {
        return 0;
    }
    memset(out, 0, sizeof(*out));
    out->kind = TC_OP_FUNC;
    out->func = ref.func;
    return 1;
}

static const TcType *fnptr_type_of(UnitBuild *u, uint32_t func_id) {
    const TcFunc *func = &u->ir->funcs[func_id];
    const TcType **params;
    size_t i;
    params = (const TcType **)ir_alloc(
        u->an, (func->sig.nparams == 0 ? 1u : func->sig.nparams) *
                    sizeof(const TcType *));
    for (i = 0; i < func->sig.nparams; i++) {
        params[i] = func->sig.params[i].type;
        if (params[i] == NULL) {
            return NULL;
        }
    }
    return tc_type_fnptr_find(u->an->types, func->sig.ret, params,
                              func->sig.nparams);
}

static int lower_value_type(UnitBuild *u, const TcParseValue *v,
                            const TcType **out) {
    IrRef ref;
    if (v->kind != TC_PVAL_NAME) {
        return 0;
    }
    if (!lower_resolve(u, v, &ref)) {
        return 0;
    }
    if (ref.kind == IR_REF_FUNC) {
        return 0;
    }
    *out = ref.type;
    return 1;
}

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

static int lower_source_operand(UnitBuild *u, const TcParseInstr *instr,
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

static int lower_asm_operand(UnitBuild *u, const TcParseAsmOperand *parse,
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

static int lower_asm_implicit_output(UnitBuild *u, const TcParseInstr *instr,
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

static uint32_t asm_clobber_reg_id(TcAsmTarget target, const char *name) {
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

static int lower_asm_labels(UnitBuild *u, const TcParseAsm *body,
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

static int lower_asm(UnitBuild *u, const TcParseInstr *instr,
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

static int lower_runtime_intrinsic(UnitBuild *u, const TcParseInstr *instr,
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

static int append_platform_exit(UnitBuild *u, TcSpan span) {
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

static int lower_instr(UnitBuild *u, const TcParseInstr *instr,
                       const TcOperand *implicit_dst) {
    TcInstr out;
    TcArg *args = NULL;
    size_t nargs = 0;
    TcOperand dst;
    const TcType *type = NULL;
    TcOpcode op = instr->op;
    memset(&out, 0, sizeof(out));
    out.op = op;
    out.mode = instr->mode;
    out.span = instr->span;
    if (op == TC_ASM) {
        if (!lower_asm(u, instr, implicit_dst, &out)) {
            return 0;
        }
        append_instr(u, u->cur, &out);
        return 1;
    }
    if (implicit_dst != NULL) {
        dst = *implicit_dst;
    } else if (!tc_opcode_has_result(op)) {
        dst.kind = TC_OP_DISCARD;
    } else if (!lower_target(u, instr, &dst)) {
        return 0;
    }
    switch (op) {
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
    case TC_EQ:
    case TC_NE:
    case TC_LT:
    case TC_LE:
    case TC_GT:
    case TC_GE:
    case TC_CAST:
    case TC_TRUNC:
    case TC_BITCAST:
    case TC_LOAD:
    case TC_STORE:
    case TC_MEMMOVE:
    case TC_ADDR:
    case TC_PTRADD:
    case TC_PTRSUB:
    case TC_PTRDIFF:
    case TC_PTREQ:
    case TC_PTRNE:
    case TC_PTRLT:
    case TC_PTRLE:
    case TC_PTRGT:
    case TC_PTRGE:
    case TC_SIZEOF:
    case TC_FUNCEQ:
    case TC_FUNCNE:
    case TC_MAKE:
    case TC_COPY:
    case TC_READ:
    case TC_WRITE:
    case TC_WRITELN:
        type = tc_sem_resolve_type_arg(u->an, u->module,
                                       &instr->args[0]);
        if (type == NULL) {
            return 0;
        }
        break;
    default:
        break;
    }
    out.type = type;
    if (op == TC_READ || op == TC_WRITE || op == TC_WRITELN ||
        op == TC_TRAP) {
        if (!lower_runtime_intrinsic(u, instr, type, &dst, &out)) {
            return 0;
        }
        append_instr(u, u->cur, &out);
        if (tc_instr_is_terminator(&out)) {
            u->terminated = 1;
        }
        return 1;
    }
    switch (op) {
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
    case TC_EQ:
    case TC_NE:
    case TC_LT:
    case TC_LE:
    case TC_GT:
    case TC_GE:
        nargs = 2;
        args = (TcArg *)ir_alloc(u->an, nargs * sizeof(TcArg));
        memset(args, 0, nargs * sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), type, &args[0].value) ||
            !lower_operand(u, tc_parse_arg_value_const(&instr->args[2]), type, &args[1].value)) {
            return 0;
        }
        break;
    case TC_NEG:
    case TC_ABS:
    case TC_NOT:
        type = tc_sem_resolve_type_arg(u->an, u->module, &instr->args[0]);
        out.type = type;
        nargs = 1;
        args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
        memset(args, 0, sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), type, &args[0].value)) {
            return 0;
        }
        break;
    case TC_CAST:
    case TC_TRUNC:
    case TC_BITCAST:
        nargs = 1;
        args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
        memset(args, 0, sizeof(TcArg));
        if (!lower_source_operand(u, instr, type, &args[0].value)) {
            return 0;
        }
        break;
    case TC_COPY:
        nargs = 1;
        args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
        memset(args, 0, sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), type, &args[0].value)) {
            return 0;
        }
        break;
    case TC_LOAD:
        nargs = 1;
        args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
        memset(args, 0, sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]),
                           tc_type_ptr_find(u->an->types, type),
                           &args[0].value)) {
            return 0;
        }
        break;
    case TC_READ:
        nargs = 0;
        break;
    case TC_STORE:
    case TC_WRITE:
    case TC_WRITELN:
        nargs = op == TC_STORE ? 2u : 1u;
        args = (TcArg *)ir_alloc(u->an, nargs * sizeof(TcArg));
        memset(args, 0, nargs * sizeof(TcArg));
        if (op == TC_STORE) {
            if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]),
                               tc_type_ptr_find(u->an->types, type),
                               &args[0].value) ||
                !lower_operand(u, tc_parse_arg_value_const(&instr->args[2]), type,
                               &args[1].value)) {
                return 0;
            }
        } else if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), type,
                                  &args[0].value)) {
            return 0;
        }
        break;
    case TC_MEMMOVE: {
        const TcType *pointer = tc_type_ptr_find(u->an->types, type);
        const TcType *usize = tc_type_scalar(u->an->types, TC_TY_USIZE);
        nargs = 3;
        args = (TcArg *)ir_alloc(u->an, nargs * sizeof(TcArg));
        memset(args, 0, nargs * sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), pointer,
                           &args[0].value) ||
            !lower_operand(u, tc_parse_arg_value_const(&instr->args[2]), pointer,
                           &args[1].value) ||
            !lower_operand(u, tc_parse_arg_value_const(&instr->args[3]), usize,
                           &args[2].value)) {
            return 0;
        }
        break;
    }
    case TC_ADDR:
        nargs = 1;
        args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
        memset(args, 0, sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), type, &args[0].value)) {
            return 0;
        }
        break;
    case TC_PTRADD:
    case TC_PTRSUB: {
        const TcType *pointer = tc_type_ptr_find(u->an->types, type);
        const TcType *usize = tc_type_scalar(u->an->types, TC_TY_USIZE);
        nargs = 2;
        args = (TcArg *)ir_alloc(u->an, nargs * sizeof(TcArg));
        memset(args, 0, nargs * sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), pointer,
                           &args[0].value) ||
            !lower_operand(u, tc_parse_arg_value_const(&instr->args[2]), usize,
                           &args[1].value)) {
            return 0;
        }
        break;
    }
    case TC_PTRDIFF: {
        const TcType *pointer = tc_type_ptr_find(u->an->types, type);
        nargs = 2;
        args = (TcArg *)ir_alloc(u->an, nargs * sizeof(TcArg));
        memset(args, 0, nargs * sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), pointer,
                           &args[0].value) ||
            !lower_operand(u, tc_parse_arg_value_const(&instr->args[2]), pointer,
                           &args[1].value)) {
            return 0;
        }
        break;
    }
    case TC_PTREQ:
    case TC_PTRNE:
    case TC_PTRLT:
    case TC_PTRLE:
    case TC_PTRGT:
    case TC_PTRGE: {
        const TcType *pointer = tc_type_ptr_find(u->an->types, type);
        nargs = 2;
        args = (TcArg *)ir_alloc(u->an, nargs * sizeof(TcArg));
        memset(args, 0, nargs * sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), pointer,
                           &args[0].value) ||
            !lower_operand(u, tc_parse_arg_value_const(&instr->args[2]), pointer,
                           &args[1].value)) {
            return 0;
        }
        break;
    }
    case TC_SIZEOF:
        nargs = 0;
        break;
    case TC_FUNCADDR: {
        TcOperand func;
        if (!lower_function_operand(u, tc_parse_arg_value_const(&instr->args[0]), &func)) {
            return 0;
        }
        out.type = fnptr_type_of(u, func.func);
        nargs = 1;
        args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
        memset(args, 0, sizeof(TcArg));
        args[0].value = func;
        break;
    }
    case TC_CALL: {
        TcOperand func;
        const TcFunc *callee;
        size_t i;
        if (!lower_function_operand(u, tc_parse_arg_value_const(&instr->args[0]), &func)) {
            return 0;
        }
        callee = &u->ir->funcs[func.func];
        nargs = instr->nargs;
        args = (TcArg *)ir_alloc(
            u->an, (nargs == 0 ? 1u : nargs) * sizeof(TcArg));
        memset(args, 0, (nargs == 0 ? 1u : nargs) * sizeof(TcArg));
        args[0].value = func;
        for (i = 1; i < instr->nargs; i++) {
            if (i - 1u >= callee->sig.nparams) {
                return 0;
            }
            args[i].name = instr->args[i].name;
            if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[i]),
                               callee->sig.params[i - 1u].type,
                               &args[i].value)) {
                return 0;
            }
        }
        break;
    }
    case TC_CALL_INDIRECT: {
        const TcType *signature = NULL;
        size_t i;
        nargs = instr->nargs;
        args = (TcArg *)ir_alloc(
            u->an, (nargs == 0 ? 1u : nargs) * sizeof(TcArg));
        memset(args, 0, (nargs == 0 ? 1u : nargs) * sizeof(TcArg));
        if (instr->nargs == 0 ||
            !lower_value_type(u, tc_parse_arg_value_const(&instr->args[0]), &signature) ||
            signature->tag != TC_TY_FNPTR) {
            return 0;
        }
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[0]), signature,
                           &args[0].value)) {
            return 0;
        }
        for (i = 1; i < instr->nargs; i++) {
            if (i - 1u >= signature->fnptr.n) {
                return 0;
            }
            args[i].name = instr->args[i].name;
            if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[i]),
                               signature->fnptr.params[i - 1u],
                               &args[i].value)) {
                return 0;
            }
        }
        break;
    }
    case TC_FUNCEQ:
    case TC_FUNCNE:
        nargs = 2;
        args = (TcArg *)ir_alloc(u->an, nargs * sizeof(TcArg));
        memset(args, 0, nargs * sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), type,
                           &args[0].value) ||
            !lower_operand(u, tc_parse_arg_value_const(&instr->args[2]), type,
                           &args[1].value)) {
            return 0;
        }
        break;
    case TC_MAKE: {
        TcStructDef *def = tc_sem_struct_for_type(u->an, type);
        size_t i;
        if (def == NULL || instr->nargs - 1u != def->nfields) {
            return 0;
        }
        nargs = def->nfields;
        args = (TcArg *)ir_alloc(
            u->an, (nargs == 0 ? 1u : nargs) * sizeof(TcArg));
        memset(args, 0, (nargs == 0 ? 1u : nargs) * sizeof(TcArg));
        if (instr->args[1].name != NULL) {
            for (i = 1; i < instr->nargs; i++) {
                const TcField *field =
                    tc_sem_find_field(u->an, def, instr->args[i].name);
                size_t index;
                if (field == NULL) {
                    return 0;
                }
                index = (size_t)(field - def->fields);
                args[index].name = instr->args[i].name;
                if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[i]), field->type,
                                   &args[index].value)) {
                    return 0;
                }
            }
        } else {
            for (i = 0; i < def->nfields; i++) {
                if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[i + 1u]),
                                   def->fields[i].type,
                                   &args[i].value)) {
                    return 0;
                }
            }
        }
        break;
    }
    case TC_BR:
        nargs = 1;
        args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
        memset(args, 0, sizeof(TcArg));
        if (!lower_label_operand(u, tc_parse_arg_value_const(&instr->args[0]), &args[0].value)) {
            return 0;
        }
        break;
    case TC_BR_IF: {
        const TcType *boolean = tc_type_scalar(u->an->types, TC_TY_BOOL);
        nargs = 2;
        args = (TcArg *)ir_alloc(u->an, nargs * sizeof(TcArg));
        memset(args, 0, nargs * sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[0]), boolean,
                           &args[0].value) ||
            !lower_label_operand(u, tc_parse_arg_value_const(&instr->args[1]), &args[1].value)) {
            return 0;
        }
        break;
    }
    case TC_SWITCH: {
        size_t i;
        uint32_t *targets = (uint32_t *)ir_alloc(
            u->an, (instr->ntargets == 0 ? 1u : instr->ntargets) *
                        sizeof(uint32_t));
        const TcType *selector = NULL;
        if (instr->nargs < 2 || instr->ntargets != instr->nargs - 1u) {
            return 0;
        }
        if (tc_parse_arg_value_const(&instr->args[0])->kind == TC_PVAL_NAME) {
            if (!lower_value_type(u, tc_parse_arg_value_const(&instr->args[0]), &selector)) {
                return 0;
            }
        } else if (tc_parse_arg_value_const(&instr->args[0])->kind == TC_PVAL_INT) {
            selector = tc_type_scalar(
                u->an->types, tc_parse_arg_value_const(&instr->args[0])->int_unsigned_suffix
                                  ? TC_TY_U64
                                  : TC_TY_I64);
        } else {
            return 0;
        }
        for (i = 0; i < instr->ntargets; i++) {
            TcOperand label;
            if (!lower_label_operand(u, &instr->switch_targets[i], &label)) {
                return 0;
            }
            targets[i] = label.label;
        }
        nargs = 1;
        args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
        memset(args, 0, sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[0]), selector,
                           &args[0].value)) {
            return 0;
        }
        out.switch_targets = targets;
        out.ntargets = instr->ntargets;
        break;
    }
    case TC_RETURN:
        if (instr->nargs == 1) {
            const TcType *ret = u->unit->func_id == TC_UNIT_TOP_LEVEL
                                    ? NULL
                                    : u->ir->funcs[u->unit->func_id].sig.ret;
            nargs = 1;
            args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
            memset(args, 0, sizeof(TcArg));
            if (ret == NULL) {
                return 0;
            }
            if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[0]), ret,
                               &args[0].value)) {
                return 0;
            }
        }
        break;
    case TC_TRAP:
        nargs = 0;
        break;
    default:
        return 0;
    }
    out.dst = dst;
    out.args = args;
    out.nargs = nargs;
    append_instr(u, u->cur, &out);
    if (tc_instr_is_terminator(&out)) {
        u->terminated = 1;
    }
    return 1;
}

static uint32_t frame_object(IrBuild *b, const TcType *type, int writable,
                             uint64_t *offset) {
    TcObject object;
    int ok = 0;
    uint64_t size = tc_sem_type_size(b->an, type, &ok);
    uint64_t align = b->an->W / 8u;
    uint64_t object_offset;
    if (!ok || !align_up(b->an, *offset, align, &object_offset) ||
        !tc_checked_add_u64(object_offset, size, offset)) {
        if (b->an->impl == TC_IMPL_OK) {
            b->an->impl = TC_IMPL_INTERNAL;
        }
        return UINT32_MAX;
    }
    memset(&object, 0, sizeof(object));
    object.module = TC_OBJECT_NO_MODULE;
    object.region = TC_REG_FRAME;
    object.offset = object_offset;
    object.size = size;
    object.type = type;
    object.lifetime = TC_LIFE_FRAME;
    object.init = NULL;
    object.writable = writable;
    object.parent = TC_OBJECT_NO_PARENT;
    return add_object(b, object);
}

static int build_unit(IrBuild *b, uint32_t module, TcMemberRetained *member,
                      uint32_t func_id, const TcParseFunc *func,
                      size_t func_member, const TcParseStmt *body,
                      size_t nbody) {
    UnitBuild u;
    TcUnit *unit;
    size_t i;
    size_t nparams = func != NULL ? func->nparams : 0;
    size_t expected_locals = nparams;
    uint64_t frame_offset = 0;
    memset(&u, 0, sizeof(u));
    u.b = b;
    u.an = b->an;
    u.ir = b->ir;
    u.module = module;
    u.func = func;
    u.func_member = func_member;
    u.body = body;
    u.nbody = nbody;
    unit = add_unit(b);
    u.unit = unit;
    /* Label table (source order). */
    for (i = 0; i < nbody; i++) {
        if (body[i].kind == TC_STMT_LABEL) {
            u.nlabels++;
        } else if (body[i].kind == TC_STMT_VAR ||
                   body[i].kind == TC_STMT_CONST) {
            expected_locals++;
        }
    }
    u.labels = (const char **)ir_alloc(
        b->an, (u.nlabels == 0 ? 1u : u.nlabels) * sizeof(const char *));
    u.label_block = (uint32_t *)ir_alloc(
        b->an, (u.nlabels == 0 ? 1u : u.nlabels) * sizeof(uint32_t));
    {
        size_t li = 0;
        for (i = 0; i < nbody; i++) {
            if (body[i].kind == TC_STMT_LABEL) {
                u.labels[li] = tc_parse_stmt_label_const(&body[i])->name;
                u.label_block[li] = UINT32_MAX;
                li++;
            }
        }
    }
    if (u.nlabels != 0u) {
        int reserved = tc_name_index_reserve(
            &b->an->ir_builder, TC_PERF_INDEX_IR_LABEL, &u.label_index,
            u.nlabels);
        if (reserved == 0) {
            b->an->impl = TC_IMPL_OOM;
            return 0;
        }
        if (reserved < 0) {
            b->an->impl = TC_IMPL_INTERNAL;
            return 0;
        }
    }
    for (i = 0; i < u.nlabels; i++) {
        int status = tc_name_index_insert(
            &b->an->ir_builder, TC_PERF_INDEX_IR_LABEL, &u.label_index,
            ir_label_key, &u, u.nlabels, i);
        if (status == 0) {
            b->an->impl = TC_IMPL_OOM;
            return 0;
        }
        if (status < 0) {
            b->an->impl = TC_IMPL_INTERNAL;
            return 0;
        }
    }
    /* Local table: parameters first, then var/const declarations. */
    if (nbody == SIZE_MAX || nparams > SIZE_MAX - nbody) {
        b->an->impl = TC_IMPL_INTERNAL;
        return 0;
    }
    u.nlocals = nparams + nbody;
    if (u.nlocals > SIZE_MAX / sizeof(IrLocal)) {
        b->an->impl = TC_IMPL_INTERNAL;
        return 0;
    }
    u.locals = (IrLocal *)ir_alloc(
        b->an, (u.nlocals == 0 ? 1u : u.nlocals) * sizeof(IrLocal));
    memset(u.locals, 0, (u.nlocals == 0 ? 1u : u.nlocals) * sizeof(IrLocal));
    u.nlocals = 0;
    if (expected_locals != 0u) {
        int reserved = tc_name_index_reserve(
            &b->an->ir_builder, TC_PERF_INDEX_SEM_LOCAL, &u.local_index,
            expected_locals);
        if (reserved == 0) {
            b->an->impl = TC_IMPL_OOM;
            return 0;
        }
        if (reserved < 0) {
            b->an->impl = TC_IMPL_INTERNAL;
            return 0;
        }
    }
    unit->func_id = func_id;
    unit->entry = 0;
    /* Pre-assign parameter and var vregs so references are stable. */
    for (i = 0; i < nparams; i++) {
        const TcType *type = member != NULL ? member->sig.params[i].type
                                            : NULL;
        IrLocal *local = &u.locals[u.nlocals++];
        uint32_t object;
        local->name = func->params[i].name;
        local->type = type;
        local->is_param = 1;
        local->stmt_index = SIZE_MAX;
        if (type == NULL) {
            b->an->impl = TC_IMPL_INTERNAL;
            return 0;
        }
        object = frame_object(b, type, 0, &frame_offset);
        if (object == UINT32_MAX) {
            return 0;
        }
        local->object = object;
        local->vreg = alloc_vreg(&u, type, object);
        ir_local_index_insert(&u, u.nlocals - 1u);
    }
    for (i = 0; i < nbody; i++) {
        const TcParseStmt *stmt = &body[i];
        if (stmt->kind != TC_STMT_VAR && stmt->kind != TC_STMT_CONST) {
            continue;
        }
        {
            TcParseArg arg;
            const TcType *type;
            IrLocal *local = &u.locals[u.nlocals++];
            memset(&arg, 0, sizeof(arg));
            arg.kind = TC_PARG_TYPE;
            *tc_parse_arg_type(&arg) =
                stmt->kind == TC_STMT_VAR ? tc_parse_stmt_var_const(stmt)->type
                                          : tc_parse_stmt_cnst_const(stmt)->type;
            type = tc_sem_resolve_type_arg(b->an, module, &arg);
            if (type == NULL) {
                b->an->impl = TC_IMPL_INTERNAL;
                return 0;
            }
            local->name = stmt->kind == TC_STMT_VAR ? tc_parse_stmt_var_const(stmt)->name
                                                    : tc_parse_stmt_cnst_const(stmt)->name;
            local->type = type;
            local->is_param = 0;
            local->stmt_index = i;
            if (stmt->kind == TC_STMT_VAR) {
                uint32_t object;
                if (func == NULL) {
                    if (i >= b->nprog_vars ||
                        b->prog_vars[i] == UINT32_MAX) {
                        b->an->impl = TC_IMPL_INTERNAL;
                        return 0;
                    }
                    object = b->prog_vars[i];
                } else {
                    object = frame_object(b, type, 1, &frame_offset);
                    if (object == UINT32_MAX) {
                        return 0;
                    }
                }
                local->object = object;
                local->vreg = alloc_vreg(&u, type, object);
            } else {
                local->is_const = 1;
                local->object = UINT32_MAX;
                local->vreg = UINT32_MAX;
            }
            ir_local_index_insert(&u, u.nlocals - 1u);
        }
    }
    /* Blocks and instructions. */
    u.cur = 0;
    u.terminated = 0;
    new_block(&u);
    for (i = 0; i < nbody; i++) {
        const TcParseStmt *stmt = &body[i];
        u.cur_stmt = i;
        if (stmt->kind == TC_STMT_LABEL) {
            int label = label_index_of(&u, tc_parse_stmt_label_const(stmt)->name);
            TcBlock *current = block_at(&u, u.cur);
            if (label < 0) {
                b->an->impl = TC_IMPL_INTERNAL;
                return 0;
            }
            if (current->n != 0 || u.terminated) {
                u.cur = (uint32_t)u.nblocks;
                new_block(&u);
                u.terminated = 0;
            }
            if (u.label_block[(size_t)label] == UINT32_MAX) {
                u.label_block[(size_t)label] = u.cur;
            }
            continue;
        }
        if (stmt->kind == TC_STMT_INSTR || stmt->kind == TC_STMT_VAR) {
            const TcParseInstr *instr =
                stmt->kind == TC_STMT_VAR ? &tc_parse_stmt_var_const(stmt)->init
                                          : tc_parse_stmt_instr_const(stmt);
            if (u.terminated) {
                u.cur = (uint32_t)u.nblocks;
                new_block(&u);
                u.terminated = 0;
            }
            if (stmt->kind == TC_STMT_VAR) {
                IrLocal *local = find_local(&u, tc_parse_stmt_var_const(stmt)->name, i + 1u);
                TcOperand dst;
                if (local == NULL || local->vreg == UINT32_MAX) {
                    b->an->impl = TC_IMPL_INTERNAL;
                    return 0;
                }
                memset(&dst, 0, sizeof(dst));
                dst.kind = TC_OP_VREG;
                dst.vreg = local->vreg;
                if (!lower_instr(&u, instr, &dst)) {
                    b->an->impl = TC_IMPL_INTERNAL;
                    return 0;
                }
            } else if (!lower_instr(&u, instr, NULL)) {
                b->an->impl = TC_IMPL_INTERNAL;
                return 0;
            }
        }
    }
    if (func_id == TC_UNIT_TOP_LEVEL) {
        int needs_exit = !u.terminated;
        if (!needs_exit && u.nblocks != 0u) {
            TcBlock *last = block_at(&u, u.cur);
            needs_exit = last != NULL && last->n != 0u &&
                         last->instrs[last->n - 1u].op == TC_BR_IF;
        }
        if (needs_exit) {
            TcSpan span;
            if (u.terminated) {
                u.cur = (uint32_t)u.nblocks;
                new_block(&u);
                u.terminated = 0;
            }
            span.file = b->an->modules[module].info->display_path;
            span.line = 1u;
            span.column = 1u;
            if (nbody != 0u) {
                span = body[nbody - 1u].span;
            }
            if (!append_platform_exit(&u, span)) {
                b->an->impl = TC_IMPL_INTERNAL;
                return 0;
            }
        }
    }
    unit->blocks = u.blocks;
    unit->nblocks = u.nblocks;
    unit->entry = 0;
    unit->vreg_types = u.vreg_types;
    unit->nvregs = u.nvregs;
    unit->vreg_objects = u.vreg_objects;
    unit->nvreg_objects = u.nvregs;
    /* Patch label operands (label index -> block id). */
    {
        size_t bi;
        for (bi = 0; bi < u.nblocks; bi++) {
            TcBlock *block = &u.blocks[bi];
            size_t k;
            for (k = 0; k < block->n; k++) {
                TcInstr *instr = &block->instrs[k];
                size_t ai;
                for (ai = 0; ai < instr->nargs; ai++) {
                    if (instr->args[ai].value.kind == TC_OP_LABEL) {
                        uint32_t li = instr->args[ai].value.label;
                        if (li >= u.nlabels ||
                            u.label_block[li] == UINT32_MAX) {
                            b->an->impl = TC_IMPL_INTERNAL;
                            return 0;
                        }
                        instr->args[ai].value.label = u.label_block[li];
                    }
                }
                for (ai = 0; ai < instr->ntargets; ai++) {
                    uint32_t li = instr->switch_targets[ai];
                    if (li >= u.nlabels ||
                        u.label_block[li] == UINT32_MAX) {
                        b->an->impl = TC_IMPL_INTERNAL;
                        return 0;
                    }
                    instr->switch_targets[ai] = u.label_block[li];
                }
            }
        }
    }
    /* CFG edges. */
    {
        size_t bi;
        for (bi = 0; bi < u.nblocks; bi++) {
            TcBlock *block = &u.blocks[bi];
            /* Successor capacity follows the terminator: a switch block has
             * one successor per target and target count is unbounded. */
            size_t succ_cap = 2;
            if (block->n != 0 &&
                block->instrs[block->n - 1u].op == TC_SWITCH &&
                block->instrs[block->n - 1u].ntargets > succ_cap) {
                succ_cap = block->instrs[block->n - 1u].ntargets;
            }
            uint32_t *succs = (uint32_t *)ir_alloc(
                b->an, succ_cap * sizeof(uint32_t));
            size_t nsucc = 0;
            uint32_t fallthrough = bi + 1u < u.nblocks
                                       ? (uint32_t)(bi + 1u)
                                       : UINT32_MAX;
            int terminates = 0;
            if (block->n != 0) {
                TcInstr *last = &block->instrs[block->n - 1u];
                switch (last->op) {
                case TC_BR:
                    if (last->nargs == 1 &&
                        last->args[0].value.kind == TC_OP_LABEL) {
                        succs[nsucc++] = last->args[0].value.label;
                    }
                    terminates = 1;
                    break;
                case TC_BR_IF:
                    if (last->nargs == 2 &&
                        last->args[1].value.kind == TC_OP_LABEL) {
                        succs[nsucc++] = last->args[1].value.label;
                    }
                    if (fallthrough != UINT32_MAX) {
                        succs[nsucc++] = fallthrough;
                    }
                    terminates = 1;
                    break;
                case TC_SWITCH: {
                    size_t k;
                    for (k = 0; k < last->ntargets; k++) {
                        succs[nsucc++] = last->switch_targets[k];
                    }
                    terminates = 1;
                    break;
                }
                case TC_RETURN:
                case TC_TRAP:
                    terminates = 1;
                    break;
                case TC_INTRINSIC:
                    if (tc_instr_is_terminator(last)) {
                        terminates = 1;
                    }
                    break;
                default:
                    break;
                }
            }
            if (!terminates && fallthrough != UINT32_MAX) {
                succs[nsucc++] = fallthrough;
            }
            {
                uint32_t *unique = (uint32_t *)ir_alloc(
                    b->an, (nsucc == 0 ? 1u : nsucc) * sizeof(uint32_t));
                size_t count = 0;
                size_t k;
                for (k = 0; k < nsucc; k++) {
                    size_t j;
                    int seen = 0;
                    for (j = 0; j < count; j++) {
                        if (unique[j] == succs[k]) {
                            seen = 1;
                        }
                    }
                    if (!seen) {
                        unique[count++] = succs[k];
                    }
                }
                block->succs = unique;
                block->nsucc = count;
            }
        }
        for (bi = 0; bi < u.nblocks; bi++) {
            size_t k;
            for (k = 0; k < u.blocks[bi].nsucc; k++) {
                u.blocks[u.blocks[bi].succs[k]].npred++;
            }
        }
        {
            size_t total_preds = 0;
            uint32_t *pred_pool;
            size_t offset = 0;
            for (bi = 0; bi < u.nblocks; bi++) {
                total_preds += u.blocks[bi].npred;
            }
            pred_pool = (uint32_t *)ir_alloc(
                b->an, (total_preds == 0 ? 1u : total_preds) *
                           sizeof(uint32_t));
            for (bi = 0; bi < u.nblocks; bi++) {
                u.blocks[bi].preds = pred_pool + offset;
                offset += u.blocks[bi].npred;
                u.blocks[bi].npred = 0;
            }
            for (bi = 0; bi < u.nblocks; bi++) {
                size_t k;
                for (k = 0; k < u.blocks[bi].nsucc; k++) {
                    u.blocks[u.blocks[bi].succs[k]].preds[
                        u.blocks[u.blocks[bi].succs[k]].npred++] =
                        (uint32_t)bi;
                }
            }
        }
    }
    return 1;
}

static int build_units(IrBuild *b) {
    TcAnalysis *an = b->an;
    size_t mi;
    for (mi = 0; mi < an->nmodules; mi++) {
        TcParseModule *parse = an->modules[mi].info->parse;
        if (parse->is_program) {
            if (!build_unit(b, (uint32_t)mi, NULL, TC_UNIT_TOP_LEVEL, NULL,
                            SIZE_MAX, parse->body, parse->nbody)) {
                return 0;
            }
        }
    }
    for (mi = 0; mi < an->nmodules; mi++) {
        TcParseModule *parse = an->modules[mi].info->parse;
        size_t i;
        for (i = 0; i < parse->nfuncs; i++) {
            TcMemberRetained *member =
                tc_sem_retained_func_member(an, (uint32_t)mi, i);
            size_t fm = SIZE_MAX;
            if (member == NULL || member->kind != TC_MEM_FUNC) {
                an->impl = TC_IMPL_INTERNAL;
                return 0;
            }
            fm = (size_t)(member - an->modules[mi].retained);
            {
                uint32_t fid = func_id_for(b, (uint32_t)mi,
                                           &parse->funcs[i]);
                if (fid == UINT32_MAX ||
                    !build_unit(b, (uint32_t)mi, member, fid,
                                &parse->funcs[i], fm,
                                parse->funcs[i].body,
                                parse->funcs[i].nbody)) {
                    return 0;
                }
            }
        }
    }
    /* `units` grows by reallocation while functions are built, so body
     * pointers captured during the loop would dangle.  Fix them up once the
     * unit array is final. */
    {
        size_t unit_index;
        for (unit_index = 0; unit_index < b->nunits; unit_index++) {
            uint32_t function_id = b->units[unit_index].func_id;
            if (function_id != TC_UNIT_TOP_LEVEL &&
                function_id < b->ir->nfuncs) {
                b->ir->funcs[function_id].body = &b->units[unit_index];
            }
        }
    }
    return 1;
}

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

static TcOperand freeze_operand(TcAnalysis *an, TcOperand source);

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

static TcOperand freeze_operand(TcAnalysis *an, TcOperand source) {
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

static TcIR *freeze_ir(TcAnalysis *an, const TcIR *source) {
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

static int validate_final_ir(TcAnalysis *an, const TcIR *ir) {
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

/* ------------------------------------------------------------------------- */
/* Entry point.                                                              */
/* ------------------------------------------------------------------------- */

int tc_ir_build(TcAnalysis *an) {
    IrBuild b;
    TcIR *frozen;
    if (an == NULL || an->ir != NULL || an->ct == NULL) {
        return -1;
    }
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_set_stage(TC_MEM_STAGE_IR_BUILD);
#endif
    memset(&b, 0, sizeof(b));
    b.an = an;
    b.ir = (TcIR *)ir_alloc(an, sizeof(TcIR));
    memset(b.ir, 0, sizeof(*b.ir));
    b.ir->types = an->types;
    b.ir->profile = an->profile;
    build_modules(&b);
    build_structs(&b);
    build_funcs(&b);
    if (an->impl != TC_IMPL_OK) {
        return -1;
    }
    build_consts(&b);
    build_static_objects(&b);
    if (an->impl != TC_IMPL_OK) {
        return -1;
    }
    if (!build_units(&b)) {
        return -1;
    }
    if (an->impl != TC_IMPL_OK) {
        return -1;
    }
    b.ir->objects = b.objects;
    b.ir->nobjects = b.nobjects;
    b.ir->consts = b.consts;
    b.ir->nconsts = b.nconsts;
    b.ir->units = b.units;
    b.ir->nunits = b.nunits;
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_set_stage(TC_MEM_STAGE_IR_FROZEN);
#endif
    frozen = freeze_ir(an, b.ir);
    if (!validate_final_ir(an, frozen)) {
        if (an->impl == TC_IMPL_OK) {
            an->impl = TC_IMPL_INTERNAL;
        }
        return -1;
    }
    tc_ct_release_arena(an);
    an->ir = frozen;
    return 0;
}
