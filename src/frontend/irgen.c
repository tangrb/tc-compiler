/* TC 0.0.46 IR finalization support module: irgen.c. */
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
/* Growable arena-backed arrays.                                             */
/* ------------------------------------------------------------------------- */

void *ir_alloc(TcAnalysis *an, size_t size) {
    void *p = tc_arena_alloc0(&an->ir_builder, size == 0 ? 1u : size);
    if (p == NULL) {
        an->impl = TC_IMPL_OOM;
        longjmp(an->env, 1);
    }
    return p;
}

char *ir_strdup(TcAnalysis *an, const char *text) {
    size_t size = strlen(text) + 1u;
    char *copy = (char *)ir_alloc(an, size);
    memcpy(copy, text, size);
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_copy(size);
#endif
    return copy;
}

char *ir_strndup(TcAnalysis *an, const char *text, size_t length) {
    char *copy = (char *)ir_alloc(an, length + 1u);
    memcpy(copy, text, length);
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_copy(length);
#endif
    copy[length] = '\0';
    return copy;
}

void *grow_array(TcAnalysis *an, void *old, size_t old_count,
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

uint32_t add_object(IrBuild *b, TcObject object) {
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

uint32_t static_object_for(const IrBuild *b, uint32_t module,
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

uint32_t func_id_for(const IrBuild *b, uint32_t module,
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

TcUnit *add_unit(IrBuild *b) {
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

int align_up(TcAnalysis *an, uint64_t value, uint64_t alignment,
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
