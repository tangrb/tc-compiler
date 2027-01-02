/* TC 0.0.46 SEM support module: sem_import.c. */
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
/* Member tables.                                                            */
/* ------------------------------------------------------------------------- */

TcMember *find_member(TcModuleSem *module, const char *name) {
    size_t index = 0;
    int found;
    if (module == NULL || name == NULL) {
        return NULL;
    }
    found = tc_name_index_find_counted(
        TC_PERF_MEMBER, &module->member_index, sem_member_key, module,
        module->nmembers, name, &index);
    if (found < 0) {
        module->analysis->impl = TC_IMPL_INTERNAL;
        longjmp(module->analysis->env, 1);
    }
    return found ? &module->members[index] : NULL;
}

TcMember *find_member_in(TcAnalysis *an, uint32_t module,
                                const char *name) {
    if (module >= an->nmodules) {
        return NULL;
    }
    return find_member(&an->modules[module], name);
}

TcMember *tc_sem_find_member(TcModuleSem *module, const char *name) {
    return find_member(module, name);
}

TcMember *tc_sem_find_member_in(TcAnalysis *an, uint32_t module,
                                const char *name) {
    return find_member_in(an, module, name);
}

static int compare_import_paths(const TcParseImport *left,
                                const TcParseImport *right) {
    size_t common = left->ncomponents < right->ncomponents
                        ? left->ncomponents
                        : right->ncomponents;
    size_t i;
    for (i = 0u; i < common; i++) {
        int order = strcmp(left->components[i], right->components[i]);
        if (order != 0) {
            return order;
        }
    }
    if (left->ncomponents < right->ncomponents) {
        return -1;
    }
    if (left->ncomponents > right->ncomponents) {
        return 1;
    }
    return 0;
}

static void merge_import_order(const TcParseModule *parse, size_t *order,
                               size_t *scratch, size_t begin, size_t end) {
    size_t middle;
    size_t left;
    size_t right;
    size_t out;
    if (end - begin < 2u) {
        return;
    }
    middle = begin + (end - begin) / 2u;
    merge_import_order(parse, order, scratch, begin, middle);
    merge_import_order(parse, order, scratch, middle, end);
    left = begin;
    right = middle;
    out = begin;
    while (left < middle && right < end) {
        const TcParseImport *left_import = &parse->imports[order[left]];
        const TcParseImport *right_import = &parse->imports[order[right]];
        if (compare_import_paths(left_import, right_import) <= 0) {
            scratch[out++] = order[left++];
        } else {
            scratch[out++] = order[right++];
        }
    }
    while (left < middle) {
        scratch[out++] = order[left++];
    }
    while (right < end) {
        scratch[out++] = order[right++];
    }
    {
        size_t copied = (end - begin) * sizeof(*order);
        memcpy(order + begin, scratch + begin, copied);
        tc_perf_stats_index_copy(TC_PERF_INDEX_SEM_MEMBER, copied);
    }
}

static void build_import_order(TcAnalysis *an, TcModuleSem *module) {
    TcParseModule *parse = module->info->parse;
    size_t bytes;
    size_t *scratch;
    size_t i;
    if (parse->nimports == 0u) {
        return;
    }
    if (parse->nimports > SIZE_MAX / sizeof(size_t)) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    bytes = parse->nimports * sizeof(size_t);
    module->import_order = (size_t *)an_alloc(an, bytes);
    scratch = (size_t *)sem_alloc(an, bytes);
    for (i = 0u; i < parse->nimports; i++) {
        module->import_order[i] = i;
    }
    merge_import_order(parse, module->import_order, scratch, 0u,
                       parse->nimports);
    for (i = 0u; i < parse->nimports; i++) {
        tc_perf_stats_index_insert(TC_PERF_INDEX_SEM_MEMBER);
    }
    tc_perf_stats_index_alloc(TC_PERF_INDEX_SEM_MEMBER, bytes);
    tc_perf_stats_index_alloc(TC_PERF_INDEX_SEM_MEMBER, bytes);
    tc_perf_stats_index_zero_slots(TC_PERF_INDEX_SEM_MEMBER, parse->nimports);
    tc_perf_stats_index_zero_slots(TC_PERF_INDEX_SEM_MEMBER, parse->nimports);
}

static int compare_import_query(const TcParseImport *edge, const char *base,
                                const char *const *fields,
                                size_t ncomponents) {
    size_t common = edge->ncomponents < ncomponents ? edge->ncomponents
                                                   : ncomponents;
    size_t i;
    for (i = 0u; i < common; i++) {
        const char *query = i == 0u ? base : fields[i - 1u];
        int order = strcmp(edge->components[i], query);
        if (order != 0) {
            return order;
        }
    }
    if (edge->ncomponents < ncomponents) {
        return -1;
    }
    if (edge->ncomponents > ncomponents) {
        return 1;
    }
    return 0;
}

static size_t import_order_lower_bound(TcModuleSem *module, const char *base,
                                       const char *const *fields,
                                       size_t ncomponents) {
    size_t low = 0u;
    size_t high = module->nimports;
    while (low < high) {
        size_t middle = low + (high - low) / 2u;
        size_t index = module->import_order[middle];
        const TcParseImport *edge = &module->info->parse->imports[index];
        tc_perf_stats_probe(TC_PERF_MEMBER);
        tc_perf_stats_comparison(TC_PERF_MEMBER);
        if (compare_import_query(edge, base, fields, ncomponents) < 0) {
            low = middle + 1u;
        } else {
            high = middle;
        }
    }
    return low;
}

TcMember *tc_sem_find_import_prefix(TcModuleSem *module, const char *base,
                                     const char *const *fields,
                                     size_t nfields, size_t *consumed) {
    size_t ncomponents;
    size_t length;
    if (consumed != NULL) {
        *consumed = 0u;
    }
    if (module == NULL || base == NULL || module->nimports == 0u ||
        module->import_order == NULL || nfields == SIZE_MAX) {
        return NULL;
    }
    tc_perf_stats_lookup_call(TC_PERF_MEMBER);
    ncomponents = nfields + 1u;
    length = ncomponents > TC_FRONTEND_MAX_MODULE_COMPONENTS
                 ? TC_FRONTEND_MAX_MODULE_COMPONENTS
                 : ncomponents;
    for (; length != 0u; length--) {
        size_t position = import_order_lower_bound(module, base, fields, length);
        if (position < module->nimports) {
            size_t index = module->import_order[position];
            const TcParseImport *edge = &module->info->parse->imports[index];
            if (edge->ncomponents == length) {
                tc_perf_stats_probe(TC_PERF_MEMBER);
                tc_perf_stats_comparison(TC_PERF_MEMBER);
                if (compare_import_query(edge, base, fields, length) == 0) {
                    if (consumed != NULL) {
                        *consumed = length - 1u;
                    }
                    return &module->imports[index];
                }
            }
        }
    }
    return NULL;
}

static int compare_retained_import_query(const TcMemberRetained *edge,
                                         const char *base,
                                         const char *const *fields,
                                         size_t ncomponents) {
    size_t common = edge->ncomponents < ncomponents ? edge->ncomponents
                                                   : ncomponents;
    size_t i;
    for (i = 0u; i < common; i++) {
        const char *query = i == 0u ? base : fields[i - 1u];
        int order = strcmp(edge->components[i], query);
        if (order != 0) {
            return order;
        }
    }
    if (edge->ncomponents < ncomponents) {
        return -1;
    }
    if (edge->ncomponents > ncomponents) {
        return 1;
    }
    return 0;
}

static size_t retained_import_order_lower_bound(TcModuleSem *module,
                                                const char *base,
                                                const char *const *fields,
                                                size_t ncomponents) {
    size_t low = 0u;
    size_t high = module->nimports;
    while (low < high) {
        size_t middle = low + (high - low) / 2u;
        size_t index = module->import_order[middle];
        const TcMemberRetained *edge = &module->retained_imports[index];
        tc_perf_stats_probe(TC_PERF_MEMBER);
        tc_perf_stats_comparison(TC_PERF_MEMBER);
        if (compare_retained_import_query(edge, base, fields, ncomponents) < 0) {
            low = middle + 1u;
        } else {
            high = middle;
        }
    }
    return low;
}

TcMemberRetained *tc_sem_find_retained_import_prefix(
    TcModuleSem *module, const char *base, const char *const *fields,
    size_t nfields, size_t *consumed) {
    size_t ncomponents;
    size_t length;
    if (consumed != NULL) {
        *consumed = 0u;
    }
    if (module == NULL || base == NULL || module->nimports == 0u ||
        module->retained_imports == NULL || module->import_order == NULL ||
        nfields == SIZE_MAX) {
        return NULL;
    }
    tc_perf_stats_lookup_call(TC_PERF_MEMBER);
    ncomponents = nfields + 1u;
    length = ncomponents > TC_FRONTEND_MAX_MODULE_COMPONENTS
                 ? TC_FRONTEND_MAX_MODULE_COMPONENTS
                 : ncomponents;
    for (; length != 0u; length--) {
        size_t position = retained_import_order_lower_bound(
            module, base, fields, length);
        if (position < module->nimports) {
            size_t index = module->import_order[position];
            TcMemberRetained *candidate = &module->retained_imports[index];
            if (candidate->ncomponents == length) {
                tc_perf_stats_probe(TC_PERF_MEMBER);
                tc_perf_stats_comparison(TC_PERF_MEMBER);
                if (compare_retained_import_query(
                        candidate, base, fields, length) == 0) {
                    if (consumed != NULL) {
                        *consumed = length - 1u;
                    }
                    return candidate;
                }
            }
        }
    }
    return NULL;
}

static void member_push(TcAnalysis *an, MemberVec *vec, const TcMember *member) {
    if (vec->count == vec->cap) {
        size_t cap = vec->cap == 0 ? 8u : vec->cap * 2u;
        TcMember *fresh = (TcMember *)sem_alloc(an, cap * sizeof(TcMember));
        if (vec->count != 0) {
            memcpy(fresh, vec->members, vec->count * sizeof(TcMember));
        }
        vec->members = fresh;
        vec->cap = cap;
    }
    vec->members[vec->count++] = *member;
}

static int span_before(TcSpan a, TcSpan b) {
    if (a.line != b.line) {
        return a.line < b.line;
    }
    return a.column < b.column;
}

static uint64_t sem_name_hash(const char *text) {
    return tc_frontend_name_hash(text);
}

static void sem_local_index_grow(Sem *s) {
    size_t cap = s->local_index.cap == 0 ? 16u : s->local_index.cap * 2u;
    uint32_t *slots;
    size_t i;
#ifdef TC_FRONTEND_MEMORY_STATS
    size_t occupied = 0;
#endif
    if (cap < s->local_index.cap || cap > SIZE_MAX / sizeof(uint32_t)) {
        s->an->impl = TC_IMPL_INTERNAL;
        longjmp(s->an->env, 1);
    }
    slots = (uint32_t *)function_alloc(s, cap * sizeof(uint32_t));
    tc_perf_stats_index_growth(TC_PERF_INDEX_SEM_LOCAL);
    tc_perf_stats_index_zero_slots(TC_PERF_INDEX_SEM_LOCAL, cap);
    tc_perf_stats_index_alloc(TC_PERF_INDEX_SEM_LOCAL,
                              cap * sizeof(uint32_t));
    for (i = 0; i < s->local_index.cap; i++) {
        uint32_t value = s->local_index.slots[i];
        if (value != 0u) {
            size_t slot;
            if ((size_t)value > s->nlocals) {
                s->an->impl = TC_IMPL_INTERNAL;
                longjmp(s->an->env, 1);
            }
#ifdef TC_FRONTEND_MEMORY_STATS
            occupied++;
#endif
            slot = (size_t)(sem_name_hash(s->locals[value - 1u].name) &
                            (cap - 1u));
            while (slots[slot] != 0u) {
                slot = (slot + 1u) & (cap - 1u);
            }
            slots[slot] = value;
        }
    }
    tc_perf_stats_index_rehash(TC_PERF_INDEX_SEM_LOCAL, occupied);
    s->local_index.slots = slots;
    s->local_index.cap = cap;
}

int sem_local_index_find_raw(const Sem *s, const char *name,
                                    size_t *out_value) {
    size_t slot;
    if (s->local_index.cap == 0u) {
        return 0;
    }
    slot = (size_t)(sem_name_hash(name) & (s->local_index.cap - 1u));
    while (s->local_index.slots[slot] != 0u) {
        size_t value = (size_t)s->local_index.slots[slot] - 1u;
        if (value >= s->nlocals) {
            s->an->impl = TC_IMPL_INTERNAL;
            longjmp(s->an->env, 1);
        }
        if (strcmp(s->locals[value].name, name) == 0) {
            *out_value = value;
            return 1;
        }
        slot = (slot + 1u) & (s->local_index.cap - 1u);
    }
    return 0;
}

static int sem_local_index_find_counted(Sem *s, const char *name,
                                        size_t *out_value) {
    size_t slot;
    if (s->local_index.cap == 0u) {
        return 0;
    }
    slot = (size_t)(sem_name_hash(name) & (s->local_index.cap - 1u));
    while (s->local_index.slots[slot] != 0u) {
        size_t value;
        tc_perf_stats_probe(TC_PERF_LOCAL);
        value = (size_t)s->local_index.slots[slot] - 1u;
        if (value >= s->nlocals) {
            s->an->impl = TC_IMPL_INTERNAL;
            longjmp(s->an->env, 1);
        }
        if (strcmp(s->locals[value].name, name) == 0) {
            tc_perf_stats_comparison(TC_PERF_LOCAL);
            *out_value = value;
            return 1;
        }
        tc_perf_stats_comparison(TC_PERF_LOCAL);
        slot = (slot + 1u) & (s->local_index.cap - 1u);
    }
    return 0;
}

void sem_local_index_insert(Sem *s, size_t index) {
    size_t slot;
    if (index >= UINT32_MAX) {
        s->an->impl = TC_IMPL_INTERNAL;
        longjmp(s->an->env, 1);
    }
    tc_perf_stats_index_insert(TC_PERF_INDEX_SEM_LOCAL);
    if (s->local_index.cap == 0u ||
        s->local_index.count + 1u >
            s->local_index.cap - s->local_index.cap / 4u) {
        sem_local_index_grow(s);
    }
    slot = (size_t)(sem_name_hash(s->locals[index].name) &
                    (s->local_index.cap - 1u));
    while (s->local_index.slots[slot] != 0u) {
        size_t prior = (size_t)s->local_index.slots[slot] - 1u;
        if (prior >= s->nlocals) {
            s->an->impl = TC_IMPL_INTERNAL;
            longjmp(s->an->env, 1);
        }
        if (strcmp(s->locals[prior].name, s->locals[index].name) == 0) {
            return;
        }
        slot = (slot + 1u) & (s->local_index.cap - 1u);
    }
    s->local_index.slots[slot] = (uint32_t)(index + 1u);
    s->local_index.count++;
}

static void sem_name_map_grow_in(TcAnalysis *an, SemNameMap *map,
                                 TcArena *arena) {
    size_t cap = map->cap == 0 ? 16u : map->cap * 2u;
    const char **names;
    size_t *values;
    size_t i;
    if (cap < map->cap || cap > SIZE_MAX / sizeof(const char *) ||
        cap > SIZE_MAX / sizeof(size_t)) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    names = (const char **)tc_arena_alloc0(arena, cap * sizeof(const char *));
    values = (size_t *)tc_arena_alloc0(arena, cap * sizeof(size_t));
    if (names == NULL || values == NULL) {
        an->impl = TC_IMPL_OOM;
        longjmp(an->env, 1);
    }
    for (i = 0; i < map->cap; i++) {
        if (map->names[i] != NULL) {
            size_t slot = (size_t)(sem_name_hash(map->names[i]) & (cap - 1u));
            while (names[slot] != NULL) {
                slot = (slot + 1u) & (cap - 1u);
            }
            names[slot] = map->names[i];
            values[slot] = map->values[i];
        }
    }
    map->names = names;
    map->values = values;
    map->cap = cap;
}

static void sem_name_map_grow(TcAnalysis *an, SemNameMap *map) {
    sem_name_map_grow_in(an, map, &an->sem_scratch);
}

int sem_name_map_find(const SemNameMap *map, const char *name,
                             size_t *out_value) {
    size_t slot;
    if (map->cap == 0u) {
        return 0;
    }
    slot = (size_t)(sem_name_hash(name) & (map->cap - 1u));
    while (map->names[slot] != NULL) {
        if (strcmp(map->names[slot], name) == 0) {
            *out_value = map->values[slot];
            return 1;
        }
        slot = (slot + 1u) & (map->cap - 1u);
    }
    return 0;
}

void sem_name_map_insert(TcAnalysis *an, SemNameMap *map,
                                const char *name, size_t value) {
    size_t slot;
    if (map->cap == 0u || map->count + 1u > map->cap - map->cap / 4u) {
        sem_name_map_grow(an, map);
    }
    slot = (size_t)(sem_name_hash(name) & (map->cap - 1u));
    while (map->names[slot] != NULL) {
        if (strcmp(map->names[slot], name) == 0) {
            map->values[slot] = value;
            return;
        }
        slot = (slot + 1u) & (map->cap - 1u);
    }
    map->names[slot] = name;
    map->values[slot] = value;
    map->count++;
}

void build_members(TcAnalysis *an) {
    size_t mi;
    for (mi = 0; mi < an->nmodules; mi++) {
        TcModuleSem *module = &an->modules[mi];
        TcParseModule *parse = module->info->parse;
        MemberVec vec;
        size_t i;
        size_t map_bytes;
        memset(&vec, 0, sizeof(vec));
        module->nimports = parse->nimports;
        module->imports = (TcMember *)an_alloc(
            an, (parse->nimports == 0 ? 1u : parse->nimports) *
                    sizeof(TcMember));
        if (parse->nconsts > SIZE_MAX / sizeof(size_t)) {
            an->impl = TC_IMPL_INTERNAL;
            longjmp(an->env, 1);
        }
        map_bytes = (parse->nconsts == 0 ? 1u : parse->nconsts) *
                    sizeof(size_t);
        module->decl_to_member =
            (size_t *)sem_alloc(an, map_bytes);
        for (i = 0; i < parse->nconsts; i++) {
            module->decl_to_member[i] = SIZE_MAX;
        }
        tc_perf_stats_index_alloc(TC_PERF_INDEX_SEM_MEMBER, map_bytes);
        tc_perf_stats_index_zero_slots(TC_PERF_INDEX_SEM_MEMBER,
                                       parse->nconsts);
        for (i = 0; i < parse->nimports; i++) {
            TcMember m;
            memset(&m, 0, sizeof(m));
            m.name = parse->imports[i].name;
            m.span = parse->imports[i].name_span;
            m.is_public = 1;
            m.kind = TC_MEM_IMPORT;
            m.as.import_target = module->info->import_targets[i];
            m.parse_index = i;
            module->imports[i] = m;
        }
        build_import_order(an, module);
        for (i = 0; i < parse->nstructs; i++) {
            TcMember m;
            TcStructDef *def;
            size_t id = an->nstructs;
            memset(&m, 0, sizeof(m));
            m.name = parse->structs[i].name;
            m.span = parse->structs[i].name_span;
            m.is_public = parse->structs[i].is_public;
            m.kind = TC_MEM_STRUCT;
            m.as.structure = &parse->structs[i];
            m.parse_index = i;
            def = (TcStructDef *)an_alloc(an, sizeof(TcStructDef));
            memset(def, 0, sizeof(*def));
            def->id = (uint32_t)id;
            def->module = (uint32_t)mi;
            def->name = an_strdup(an, parse->structs[i].name);
            an->structs[id].def = def;
            an->structs[id].module = (uint32_t)mi;
            an->structs[id].structure = &parse->structs[i];
            an->structs[id].state = 0;
            m.result.structure.sdef = def;
            m.result.structure.type = tc_type_struct(an->types, (uint32_t)id);
            if (m.result.structure.type == NULL) {
                an->impl = TC_IMPL_OOM;
                longjmp(an->env, 1);
            }
            an->nstructs++;
            member_push(an, &vec, &m);
        }
        for (i = 0; i < parse->nenums; i++) {
            TcMember m;
            TcEnumDef *def;
            size_t id = an->nenums;
            size_t vi;
            memset(&m, 0, sizeof(m));
            m.name = parse->enums[i].name;
            m.span = parse->enums[i].name_span;
            m.is_public = parse->enums[i].is_public;
            m.kind = TC_MEM_ENUM;
            m.as.enumeration = &parse->enums[i];
            m.parse_index = i;
            def = (TcEnumDef *)an_alloc(an, sizeof(TcEnumDef));
            memset(def, 0, sizeof(*def));
            def->id = (uint32_t)id;
            def->module = (uint32_t)mi;
            def->name = an_strdup(an, parse->enums[i].name);
            def->nvariants = parse->enums[i].nvariants;
            def->variants = (TcEnumVariant *)an_alloc(
                an, (def->nvariants == 0 ? 1u : def->nvariants) *
                        sizeof(TcEnumVariant));
            memset(def->variants, 0,
                   (def->nvariants == 0 ? 1u : def->nvariants) *
                       sizeof(TcEnumVariant));
            for (vi = 0; vi < def->nvariants; vi++) {
                def->variants[vi].name =
                    an_strdup(an, parse->enums[i].variants[vi].name);
            }
            an->enums[id].def = def;
            an->enums[id].enumeration = &parse->enums[i];
            def->type = tc_type_struct(an->types,
                                       (uint32_t)(an->enum_base + id));
            if (def->type == NULL) {
                an->impl = TC_IMPL_OOM;
                longjmp(an->env, 1);
            }
            m.result.enumeration.edef = def;
            m.result.enumeration.type = def->type;
            an->nenums++;
            member_push(an, &vec, &m);
        }
        for (i = 0; i < parse->nconsts; i++) {
            TcMember m;
            memset(&m, 0, sizeof(m));
            m.name = parse->consts[i].name;
            m.span = parse->consts[i].name_span;
            m.is_public = parse->consts[i].is_public;
            m.kind = parse->consts[i].is_static ? TC_MEM_STATIC : TC_MEM_CONST;
            m.as.value_decl = &parse->consts[i];
            m.decl_index = i;
            m.parse_index = i;
            member_push(an, &vec, &m);
            module->decl_to_member[i] = vec.count - 1u;
            tc_perf_stats_index_insert(TC_PERF_INDEX_SEM_MEMBER);
        }
        for (i = 0; i < parse->nfuncs; i++) {
            TcMember m;
            memset(&m, 0, sizeof(m));
            m.name = parse->funcs[i].name;
            m.span = parse->funcs[i].name_span;
            m.is_public = parse->funcs[i].is_public;
            m.kind = TC_MEM_FUNC;
            m.as.func = &parse->funcs[i];
            m.parse_index = i;
            member_push(an, &vec, &m);
        }
        module->members = vec.members;
        module->nmembers = vec.count;
        if (module->nmembers != 0u) {
            sem_index_status(
                an, tc_name_index_reserve(&an->sem_scratch,
                                          TC_PERF_INDEX_SEM_MEMBER,
                                          &module->member_index, module->nmembers));
        }
        for (i = 0; i < module->nmembers; i++) {
            sem_index_status(
                an, tc_name_index_insert(
                        &an->sem_scratch, TC_PERF_INDEX_SEM_MEMBER,
                        &module->member_index, sem_member_key, module,
                        module->nmembers, i));
        }
    }
}

static TcSpan retained_span(TcAnalysis *an, TcSpan span) {
    if (span.file != NULL) {
        span.file = an_strdup(an, span.file);
    }
    return span;
}

static void retained_index_grow(TcAnalysis *an, TcModuleSem *module) {
    size_t cap = module->name_cap == 0 ? 16u : module->name_cap * 2u;
    uint32_t *slots;
    size_t i;
#ifdef TC_FRONTEND_MEMORY_STATS
    size_t occupied = 0;
#endif
    if (cap < module->name_cap || cap > SIZE_MAX / sizeof(uint32_t)) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    slots = (uint32_t *)an_alloc(an, cap * sizeof(uint32_t));
    tc_perf_stats_index_growth(TC_PERF_INDEX_SEM_MEMBER);
    tc_perf_stats_index_zero_slots(TC_PERF_INDEX_SEM_MEMBER, cap);
    tc_perf_stats_index_alloc(TC_PERF_INDEX_SEM_MEMBER,
                              cap * sizeof(uint32_t));
    for (i = 0; i < module->name_cap; i++) {
        uint32_t value = module->name_slots[i];
        if (value != 0u) {
#ifdef TC_FRONTEND_MEMORY_STATS
            occupied++;
#endif
            size_t slot = (size_t)(sem_name_hash(module->retained[value - 1u].name) &
                                   (cap - 1u));
            while (slots[slot] != 0u) {
                slot = (slot + 1u) & (cap - 1u);
            }
            slots[slot] = value;
        }
    }
    tc_perf_stats_index_rehash(TC_PERF_INDEX_SEM_MEMBER, occupied);
    module->name_slots = slots;
    module->name_cap = cap;
}

static void retained_index_insert(TcAnalysis *an, TcModuleSem *module,
                                  size_t index) {
    size_t slot;
    if (index >= UINT32_MAX) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    tc_perf_stats_index_insert(TC_PERF_INDEX_SEM_MEMBER);
    if (module->name_cap == 0u ||
        module->name_count + 1u > module->name_cap - module->name_cap / 4u) {
        retained_index_grow(an, module);
    }
    slot = (size_t)(sem_name_hash(module->retained[index].name) &
                    (module->name_cap - 1u));
    while (module->name_slots[slot] != 0u) {
        if (strcmp(module->retained[module->name_slots[slot] - 1u].name,
                   module->retained[index].name) == 0) {
            return;
        }
        slot = (slot + 1u) & (module->name_cap - 1u);
    }
    module->name_slots[slot] = (uint32_t)(index + 1u);
    module->name_count++;
}

int tc_sem_publish_retained(TcAnalysis *an) {
    size_t mi;
    if (an == NULL || an->retained_published) {
        return -1;
    }
    for (mi = 0; mi < an->nmodules; mi++) {
        TcModuleSem *module = &an->modules[mi];
        TcParseModule *parse = module->info->parse;
        size_t i;
        size_t map_bytes;
        if (parse->nconsts > SIZE_MAX / sizeof(size_t) ||
            parse->nfuncs > SIZE_MAX / sizeof(uint32_t)) {
            an->impl = TC_IMPL_INTERNAL;
            longjmp(an->env, 1);
        }
        if (module->nmembers > SIZE_MAX / sizeof(TcMemberRetained)) {
            an->impl = TC_IMPL_INTERNAL;
            longjmp(an->env, 1);
        }
        module->retained = (TcMemberRetained *)an_alloc(
            an, (module->nmembers == 0 ? 1u : module->nmembers) *
                    sizeof(TcMemberRetained));
        module->nretained = module->nmembers;
        module->retained_imports = (TcMemberRetained *)an_alloc(
            an, (module->nimports == 0 ? 1u : module->nimports) *
                    sizeof(TcMemberRetained));
        for (i = 0u; i < module->nimports; i++) {
            const TcMember *src = &module->imports[i];
            const TcParseImport *edge = &parse->imports[i];
            TcMemberRetained *dst = &module->retained_imports[i];
            size_t j;
            memset(dst, 0, sizeof(*dst));
            dst->name = an_strdup(an, src->name);
            dst->span = retained_span(an, src->span);
            dst->is_public = 1;
            dst->kind = TC_MEM_IMPORT;
            dst->import_target = src->as.import_target;
            dst->parse_index = src->parse_index;
            dst->ncomponents = edge->ncomponents;
            dst->components = (const char **)an_alloc(
                an, edge->ncomponents * sizeof(*dst->components));
            if (dst->name == NULL || dst->components == NULL) {
                an->impl = TC_IMPL_OOM;
                longjmp(an->env, 1);
            }
            for (j = 0u; j < edge->ncomponents; j++) {
                dst->components[j] = an_strdup(an, edge->components[j]);
                if (dst->components[j] == NULL) {
                    an->impl = TC_IMPL_OOM;
                    longjmp(an->env, 1);
                }
            }
        }
        module->name_count = 0;
        {
            size_t unique_names = module->member_index.count;
            size_t name_cap = tc_name_index_capacity_for(unique_names);
            if (unique_names != 0u) {
                if (name_cap == 0u || name_cap > SIZE_MAX / sizeof(uint32_t)) {
                    an->impl = TC_IMPL_INTERNAL;
                    longjmp(an->env, 1);
                }
                module->name_slots =
                    (uint32_t *)an_alloc(an, name_cap * sizeof(uint32_t));
                module->name_cap = name_cap;
                tc_perf_stats_index_alloc(TC_PERF_INDEX_SEM_MEMBER,
                                          name_cap * sizeof(uint32_t));
                tc_perf_stats_index_zero_slots(TC_PERF_INDEX_SEM_MEMBER,
                                               name_cap);
            }
        }
        map_bytes = (parse->nconsts == 0 ? 1u : parse->nconsts) *
                    sizeof(size_t);
        module->retained_decl_to_member =
            (size_t *)an_alloc(an, map_bytes);
        for (i = 0; i < parse->nconsts; i++) {
            module->retained_decl_to_member[i] = SIZE_MAX;
        }
        tc_perf_stats_index_alloc(TC_PERF_INDEX_SEM_MEMBER, map_bytes);
        tc_perf_stats_index_zero_slots(TC_PERF_INDEX_SEM_MEMBER,
                                       parse->nconsts);
        map_bytes = (parse->nfuncs == 0 ? 1u : parse->nfuncs) *
                    sizeof(uint32_t);
        module->parse_to_retained_func =
            (uint32_t *)an_alloc(an, map_bytes);
        for (i = 0; i < parse->nfuncs; i++) {
            module->parse_to_retained_func[i] = UINT32_MAX;
        }
        tc_perf_stats_index_alloc(TC_PERF_INDEX_CT_FUNCTION, map_bytes);
        tc_perf_stats_index_zero_slots(TC_PERF_INDEX_CT_FUNCTION,
                                       parse->nfuncs);
        for (i = 0; i < module->nmembers; i++) {
            const TcMember *src = &module->members[i];
            TcMemberRetained *dst = &module->retained[i];
            memset(dst, 0, sizeof(*dst));
            dst->name = an_strdup(an, src->name);
            dst->span = retained_span(an, src->span);
            dst->is_public = src->is_public;
            dst->kind = src->kind;
            dst->decl_index = src->decl_index;
            dst->parse_index = src->parse_index;
            dst->sig = src->sig;
            if (src->kind == TC_MEM_IMPORT) {
                dst->import_target = src->as.import_target;
            } else if (src->kind == TC_MEM_STRUCT) {
                dst->result.structure.sdef = src->result.structure.sdef;
                dst->result.structure.type = src->result.structure.type;
            } else if (src->kind == TC_MEM_ENUM) {
                dst->result.enumeration.edef = src->result.enumeration.edef;
                dst->result.enumeration.type = src->result.enumeration.type;
            } else {
                dst->result.value_type = src->result.value_type;
            }
            if (src->kind == TC_MEM_CONST || src->kind == TC_MEM_STATIC) {
                module->retained_decl_to_member[src->decl_index] = i;
                tc_perf_stats_index_insert(TC_PERF_INDEX_SEM_MEMBER);
            } else if (src->kind == TC_MEM_FUNC) {
                if (i >= UINT32_MAX) {
                    an->impl = TC_IMPL_INTERNAL;
                    longjmp(an->env, 1);
                }
                module->parse_to_retained_func[src->parse_index] = (uint32_t)i;
                tc_perf_stats_index_insert(TC_PERF_INDEX_CT_FUNCTION);
            }
            retained_index_insert(an, module, i);
        }
        module->members = NULL;
        module->nmembers = 0;
        module->imports = NULL;
        module->member_index.slots = NULL;
        module->member_index.cap = 0;
        module->member_index.count = 0;
        module->decl_to_member = NULL;
    }
    an->retained_published = 1;
    tc_sem_release_scratch(an);
    return 0;
}

void tc_sem_release_scratch(TcAnalysis *an) {
    size_t mi;
    if (an == NULL) {
        return;
    }
    for (mi = 0; mi < an->nmodules; mi++) {
        an->modules[mi].members = NULL;
        an->modules[mi].nmembers = 0;
        an->modules[mi].imports = NULL;
    }
 #ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_lifecycle_release(TC_MEM_LIFECYCLE_SEM_SCRATCH,
                                   an->sem_scratch.total);
 #endif
    tc_arena_destroy(&an->sem_scratch);
}

TcMemberRetained *find_retained_member_kind(TcModuleSem *module,
                                                   const char *name,
                                                   TcPerfLookupKind kind) {
    size_t slot;
    (void)kind;
    if (module == NULL || name == NULL || module->name_cap == 0u) {
        return NULL;
    }
    tc_perf_stats_lookup_call(kind);
    slot = (size_t)(sem_name_hash(name) & (module->name_cap - 1u));
    while (module->name_slots[slot] != 0u) {
        TcMemberRetained *member = &module->retained[module->name_slots[slot] - 1u];
        tc_perf_stats_probe(kind);
        if (strcmp(member->name, name) == 0) {
            tc_perf_stats_comparison(kind);
            return member;
        }
        tc_perf_stats_comparison(kind);
        slot = (slot + 1u) & (module->name_cap - 1u);
    }
    return NULL;
}

TcMemberRetained *find_retained_member(TcModuleSem *module,
                                              const char *name) {
    return find_retained_member_kind(module, name, TC_PERF_MEMBER);
}

TcMemberRetained *tc_sem_retained_value_member(TcAnalysis *an,
                                               uint32_t module_index,
                                               size_t decl_index) {
    TcModuleSem *module;
    size_t index;
    if (an == NULL) {
        return NULL;
    }
    if (module_index >= an->nmodules) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    module = &an->modules[module_index];
    if (decl_index >= module->info->parse->nconsts) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    index = module->retained_decl_to_member[decl_index];
    if (index == SIZE_MAX) {
        return NULL;
    }
    if (index >= module->nretained ||
        (module->retained[index].kind != TC_MEM_CONST &&
         module->retained[index].kind != TC_MEM_STATIC) ||
        module->retained[index].decl_index != decl_index) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    return &module->retained[index];
}

TcMemberRetained *tc_sem_retained_func_member(TcAnalysis *an,
                                             uint32_t module_index,
                                             size_t parse_index) {
    TcModuleSem *module;
    size_t index;
    if (an == NULL) {
        return NULL;
    }
    if (module_index >= an->nmodules) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    module = &an->modules[module_index];
    if (parse_index >= module->info->parse->nfuncs) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    index = module->parse_to_retained_func[parse_index];
    if (index == UINT32_MAX) {
        return NULL;
    }
    if (index >= module->nretained ||
        module->retained[index].kind != TC_MEM_FUNC ||
        module->retained[index].parse_index != parse_index) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    return &module->retained[index];
}

TcMemberRetained *tc_sem_find_retained_member(TcModuleSem *module,
                                              const char *name) {
    return find_retained_member(module, name);
}

TcMemberRetained *tc_sem_find_retained_member_in(TcAnalysis *an,
                                                 uint32_t module,
                                                 const char *name) {
    if (an == NULL || module >= an->nmodules) {
        return NULL;
    }
    return find_retained_member(&an->modules[module], name);
}

void check_duplicate_members(TcAnalysis *an) {
    size_t mi;
    for (mi = 0; mi < an->nmodules; mi++) {
        TcModuleSem *module = &an->modules[mi];
        Sem s;
        SemNameMap first;
        size_t j;
        memset(&s, 0, sizeof(s));
        memset(&first, 0, sizeof(first));
        s.an = an;
        s.module_index = (uint32_t)mi;
        s.module = module;
        for (j = 0; j < module->nmembers; j++) {
            size_t index = 0;
            TcMember *member = &module->members[j];
            if (sem_name_map_find(&first, member->name, &index)) {
                if (span_before(member->span, module->members[index].span)) {
                    sem_name_map_insert(an, &first, member->name, j);
                }
            } else {
                sem_name_map_insert(an, &first, member->name, j);
            }
        }
        for (j = 0; j < module->nmembers; j++) {
            size_t index = 0;
            TcMember *member = &module->members[j];
            if (sem_name_map_find(&first, member->name, &index) && index != j &&
                span_before(module->members[index].span, member->span)) {
                sem_diag_related(&s, TC_CE_DUPLICATE_MEMBER, member->span,
                                 module->members[index].span);
            }
        }
    }
}

static const char *import_name_key(const void *context, size_t index) {
    const TcParseModule *parse = (const TcParseModule *)context;
    return parse->imports[index].name;
}

static const char *import_local_key(const void *context, size_t index) {
    const ImportConflictIndex *indexes = (const ImportConflictIndex *)context;
    return indexes->local_names[index];
}

static void import_index_add_local(TcAnalysis *an, ImportConflictIndex *indexes,
                                   TcParseModule *parse, const char *name,
                                   TcSpan span) {
    size_t import_index = 0;
    int imported = tc_name_index_find_raw(
        &indexes->imports, import_name_key, parse, parse->nimports, name,
        &import_index);
    sem_find_status(an, imported);
    if (!imported) {
        return;
    }
    {
        size_t existing = 0;
        int seen = tc_name_index_find_raw(
            &indexes->locals, import_local_key, indexes, indexes->local_capacity,
            name, &existing);
        sem_find_status(an, seen);
        if (seen) {
            return;
        }
    }
    if (indexes->nlocals >= indexes->local_capacity) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    indexes->local_names[indexes->nlocals] = name;
    indexes->local_spans[indexes->nlocals] = span;
    sem_index_status(
        an, tc_name_index_insert(
                &an->sem_scratch, TC_PERF_INDEX_SEM_LOCAL, &indexes->locals,
                import_local_key, indexes, indexes->local_capacity,
                indexes->nlocals));
    indexes->nlocals++;
}

static void import_index_build(TcAnalysis *an, TcParseModule *parse,
                               ImportConflictIndex *indexes) {
    size_t capacity = parse->nbody;
    size_t i;
    size_t f;
    memset(indexes, 0, sizeof(*indexes));
    indexes->analysis = an;
    for (f = 0; f < parse->nfuncs; f++) {
        if (parse->funcs[f].nparams > SIZE_MAX - capacity ||
            parse->funcs[f].nbody > SIZE_MAX - capacity -
                                       parse->funcs[f].nparams) {
            an->impl = TC_IMPL_INTERNAL;
            longjmp(an->env, 1);
        }
        capacity += parse->funcs[f].nparams + parse->funcs[f].nbody;
    }
    sem_index_status(
        an, tc_name_index_reserve(&an->sem_scratch,
                                  TC_PERF_INDEX_SEM_MEMBER, &indexes->imports,
                                  parse->nimports));
    for (i = 0; i < parse->nimports; i++) {
        sem_index_status(
            an, tc_name_index_insert(
                    &an->sem_scratch, TC_PERF_INDEX_SEM_MEMBER,
                    &indexes->imports, import_name_key, parse, parse->nimports,
                    i));
    }
    indexes->local_capacity = capacity < parse->nimports ? capacity
                                                         : parse->nimports;
    if (indexes->local_capacity != 0u) {
        indexes->local_names = (const char **)sem_alloc(
            an, indexes->local_capacity * sizeof(const char *));
        indexes->local_spans = (TcSpan *)sem_alloc(
            an, indexes->local_capacity * sizeof(TcSpan));
        sem_index_status(
            an, tc_name_index_reserve(&an->sem_scratch,
                                      TC_PERF_INDEX_SEM_LOCAL, &indexes->locals,
                                      indexes->local_capacity));
    }
    for (f = 0; f < parse->nfuncs; f++) {
        const TcParseFunc *func = &parse->funcs[f];
        for (i = 0; i < func->nparams; i++) {
            import_index_add_local(an, indexes, parse, func->params[i].name,
                                   func->params[i].name_span);
        }
        for (i = 0; i < func->nbody; i++) {
            const TcParseStmt *stmt = &func->body[i];
            if (stmt->kind == TC_STMT_VAR) {
                import_index_add_local(
                    an, indexes, parse, tc_parse_stmt_var_const(stmt)->name,
                    tc_parse_stmt_var_const(stmt)->name_span);
            } else if (stmt->kind == TC_STMT_CONST) {
                import_index_add_local(
                    an, indexes, parse, tc_parse_stmt_cnst_const(stmt)->name,
                    tc_parse_stmt_cnst_const(stmt)->name_span);
            }
        }
    }
    for (i = 0; i < parse->nbody; i++) {
        const TcParseStmt *stmt = &parse->body[i];
        if (stmt->kind == TC_STMT_VAR) {
            import_index_add_local(an, indexes, parse,
                                   tc_parse_stmt_var_const(stmt)->name,
                                   tc_parse_stmt_var_const(stmt)->name_span);
        } else if (stmt->kind == TC_STMT_CONST) {
            import_index_add_local(an, indexes, parse,
                                   tc_parse_stmt_cnst_const(stmt)->name,
                                   tc_parse_stmt_cnst_const(stmt)->name_span);
        }
    }
}

static int body_has_local_named(const ImportConflictIndex *indexes,
                                const char *name, TcSpan *out_span) {
    size_t index = 0;
    int found = tc_name_index_find_counted(
        TC_PERF_LOCAL, &indexes->locals, import_local_key, (void *)indexes,
        indexes->local_capacity, name, &index);
    sem_find_status(indexes->analysis, found);
    if (!found) {
        return 0;
    }
    *out_span = indexes->local_spans[index];
    return 1;
}

static int func_has_name(const ImportConflictIndex *indexes, const char *name,
                         TcSpan *out_span) {
    return body_has_local_named(indexes, name, out_span);
}

static void emit_import_conflict(TcAnalysis *an, uint32_t module, TcSpan span,
                                 TcSpan related) {
    TcDiagnostic diag;
    if (!tc_diag_make(&diag, TC_CE_IMPORT_NAME_CONFLICT, TC_STAGE_IMPORT,
                      module, span.file, span.line, span.column)) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    diag.has_related = 1;
    diag.related.file = related.file;
    diag.related.line = related.line;
    diag.related.column = related.column;
    sem_push_import_diag(an, &diag);
}

/* IMPORT stage: an import name occupies the module namespace.  It must not
 * collide with another import or with a member/local name of this module. */
void check_import_name_conflicts(TcAnalysis *an) {
    size_t mi;
    for (mi = 0; mi < an->nmodules; mi++) {
        TcModuleSem *module = &an->modules[mi];
        TcParseModule *parse = module->info->parse;
        ImportConflictIndex indexes;
        size_t i;
        if (parse->nimports == 0u) {
            continue;
        }
        import_index_build(an, parse, &indexes);
        for (i = 0; i < parse->nimports; i++) {
            const char *name = parse->imports[i].components[0];
            TcSpan span = parse->imports[i].component_spans[0];
            {
                size_t member_index = 0u;
                int member_found = tc_name_index_find_counted(
                    TC_PERF_MEMBER, &module->member_index, sem_member_key,
                    module, module->nmembers, name, &member_index);
                TcMember *member;
                if (member_found < 0) {
                    an->impl = TC_IMPL_INTERNAL;
                    longjmp(an->env, 1);
                }
                member = member_found ? &module->members[member_index] : NULL;
                if (member != NULL && member->kind != TC_MEM_IMPORT) {
                    emit_import_conflict(an, (uint32_t)mi, span, member->span);
                    continue;
                }
            }
            {
                TcSpan local_span;
                if (func_has_name(&indexes, name, &local_span)) {
                    emit_import_conflict(an, (uint32_t)mi, span, local_span);
                }
            }
        }
    }
}

/* ------------------------------------------------------------------------- */
/* Name resolution.                                                          */
/* ------------------------------------------------------------------------- */

TcLocal *lookup_local(Sem *s, const char *name) {
    size_t index;
    tc_perf_stats_lookup_call(TC_PERF_LOCAL);
    if (!sem_local_index_find_counted(s, name, &index)) {
        return NULL;
    }
    if (index >= s->nlocals) {
        s->an->impl = TC_IMPL_INTERNAL;
        longjmp(s->an->env, 1);
    }
    if (s->locals[index].visible_from >= s->stmt_index) {
        return NULL;
    }
    return &s->locals[index];
}

size_t find_enum_variant(const TcEnumDef *def, const char *name) {
    size_t i;
    if (def == NULL || name == NULL) {
        return SIZE_MAX;
    }
    for (i = 0; i < def->nvariants; i++) {
        if (strcmp(def->variants[i].name, name) == 0) {
            return i;
        }
    }
    return SIZE_MAX;
}

/* Resolve a module member reference.  `base_is_self` selects the current
 * module; otherwise `module_id` is the imported instance. */
static TcMember *lookup_module_member(Sem *s, uint32_t module_id,
                                      const char *name, TcSpan name_span,
                                      int write, int qualified,
                                      const char **fields,
                                      TcSpan *field_spans, size_t nfields,
                                      size_t *next_field, Ref *out) {
    TcMember *m = find_member_in(s->an, module_id, name);
    int same = module_id == s->module_index;
    if (next_field != NULL) {
        *next_field = 0;
    }
    if (m == NULL) {
        sem_diag_simple(s, TC_CE_UNDEFINED_NAME,
                        nfields > 0 ? name_span : name_span);
        return NULL;
    }
    if (!same && !m->is_public) {
        sem_diag_related(s, TC_CE_PRIVATE_ACCESS, name_span, m->span);
        return NULL;
    }
    if (m->kind == TC_MEM_FUNC) {
        TcDiagCode code = same && !qualified ? TC_CE_FUNCTION_SCOPE_ACCESS
                                             : TC_CE_TYPE_MISMATCH;
        sem_diag_simple(s, code, name_span);
        return NULL;
    }
    if (m->kind == TC_MEM_ENUM) {
        TcEnumDef *def = tc_member_edef(m);
        size_t variant;
        if (nfields != 1u) {
            sem_diag_simple(s, TC_CE_TYPE_MISMATCH,
                            nfields == 0 ? name_span : field_spans[0]);
            return NULL;
        }
        variant = find_enum_variant(def, fields[0]);
        if (variant == SIZE_MAX) {
            sem_diag_simple(s, TC_CE_UNDEFINED_NAME, field_spans[0]);
            return NULL;
        }
        if (write) {
            sem_diag_simple(s, TC_CE_CONST_ASSIGNMENT, field_spans[0]);
            return NULL;
        }
        out->writable = 0;
        out->is_const = 1;
        out->type = def->type;
        if (s->enum_context != NULL && s->enum_context == def) {
            if (variant >= s->enum_variant_index) {
                sem_diag_simple(s, TC_CE_UNDEFINED_NAME, field_spans[0]);
                return NULL;
            }
            out->type = def->underlying;
        }
        out->ok = out->type != NULL;
        out->name = fields[0];
        out->span = field_spans[0];
        if (next_field != NULL) {
            *next_field = nfields;
        }
        return out->ok ? m : NULL;
    }
    if (m->kind == TC_MEM_STRUCT || m->kind == TC_MEM_IMPORT) {
        sem_diag_simple(s, TC_CE_TYPE_MISMATCH, name_span);
        return NULL;
    }
    if (s->enum_context != NULL && same &&
        (m->kind == TC_MEM_CONST || m->kind == TC_MEM_STATIC)) {
        sem_diag_simple(s, TC_CE_UNDEFINED_NAME, name_span);
        return NULL;
    }
    if (m->kind == TC_MEM_CONST) {
        if (s->module_const_init && same &&
            m->decl_index >= s->const_decl_index) {
            sem_diag_simple(s, TC_CE_UNDEFINED_NAME, name_span);
            return NULL;
        }
        out->writable = 0;
        out->is_const = 1;
    } else {
        out->writable = 1;
        out->is_const = 0;
    }
    if (write && out->is_const) {
        sem_diag_simple(s, TC_CE_CONST_ASSIGNMENT, name_span);
        return NULL;
    }
    out->type = tc_member_type(m);
    out->ok = out->type != NULL;
    out->name = name;
    out->span = name_span;
    (void)field_spans;
    (void)next_field;
    if (!out->ok) {
        return NULL;
    }
    return m;
}

static int resolve_fields(Sem *s, Ref *ref, const char **fields,
                          TcSpan *field_spans, size_t nfields,
                          int for_write) {
    size_t i;
    const TcType *cur;
    /* A const_expr value must be a const.  Check the base kind before field
     * resolution so a non-const base is diagnosed at its own (earlier)
     * token even when the field path is also invalid. */
    if (s->const_context && ref->ok && !ref->is_const) {
        sem_diag_simple(s, TC_CE_CONST_FORM, ref->span);
        ref->ok = 0;
        return 0;
    }
    /* §5.7.3 steps 3 then 4: existence and intermediate-struct checks for the
     * whole path come before the readonly path rule. */
    cur = ref->type;
    for (i = 0; i < nfields; i++) {
        TcStructSlot *slot;
        const TcField *field;
        if (!ref->ok || cur == NULL) {
            return 0;
        }
        if (!type_is_struct(s->an, cur)) {
            sem_diag_simple(s, TC_CE_TYPE_MISMATCH, field_spans[i]);
            ref->ok = 0;
            return 0;
        }
        slot = struct_slot(s->an, cur->struct_.struct_id);
        if (slot == NULL || slot->state != 2) {
            ref->ok = 0;
            return 0;
        }
        field = find_struct_field(s->an, slot->def, fields[i]);
        if (field == NULL) {
            sem_diag_simple(s, TC_CE_UNKNOWN_FIELD, field_spans[i]);
            ref->ok = 0;
            return 0;
        }
        cur = field->type;
        if (cur == NULL) {
            ref->ok = 0;
            return 0;
        }
    }
    if (for_write) {
        const TcType *path = ref->type;
        for (i = 0; i < nfields; i++) {
            TcStructSlot *slot = struct_slot(s->an, path->struct_.struct_id);
            const TcField *field =
                find_struct_field(s->an, slot->def, fields[i]);
            if (field->readonly) {
                sem_diag_simple(s, TC_CE_IMMUTABLE_FIELD, field_spans[i]);
                ref->ok = 0;
                return 0;
            }
            path = field->type;
        }
    }
    ref->type = cur;
    ref->ok = cur != NULL;
    return ref->ok;
}

Ref resolve_value(Sem *s, const TcParseValue *value) {
    Ref ref;
    memset(&ref, 0, sizeof(ref));
    if (value->kind != TC_PVAL_NAME) {
        ref.ok = 0;
        return ref;
    }
    if (s->declaring_name != NULL &&
        strcmp(value->base, s->declaring_name) == 0) {
        sem_diag_simple(s, TC_CE_UNDEFINED_NAME, value->base_span);
        return ref;
    }
    if (strcmp(value->base, "Self") == 0) {
        if (value->nfields == 0) {
            sem_diag_simple(s, TC_CE_SYNTAX, value->base_span);
            return ref;
        }
        {
            size_t next_field = 0;
            lookup_module_member(s, s->module_index, value->fields[0],
                                 value->field_spans[0], 0, 1,
                                 value->fields + 1,
                                 value->field_spans + 1, value->nfields - 1,
                                 &next_field, &ref);
            if (ref.ok) {
                resolve_fields(s, &ref,
                               value->fields + 1u + next_field,
                               value->field_spans + 1u + next_field,
                               value->nfields - 1u - next_field, 0);
            }
            return ref;
        }
    }
    {
        size_t consumed = 0u;
        TcMember *import = tc_sem_find_import_prefix(
            s->module, value->base, value->fields, value->nfields, &consumed);
        if (import != NULL && import->kind == TC_MEM_IMPORT) {
            if (consumed == value->nfields) {
                sem_diag_simple(s, TC_CE_TYPE_MISMATCH, value->base_span);
                return ref;
            }
            if (tc_member_import_target(import) == TC_MODULE_NO_TARGET) {
                ref.ok = 0;
                return ref;
            }
            {
                size_t next_field = 0;
                lookup_module_member(s, tc_member_import_target(import),
                                     value->fields[consumed],
                                     value->field_spans[consumed], 0, 1,
                                     value->fields + consumed + 1,
                                     value->field_spans + consumed + 1,
                                     value->nfields - consumed - 1,
                                     &next_field, &ref);
                if (ref.ok) {
                    resolve_fields(
                        s, &ref,
                        value->fields + consumed + 1u + next_field,
                        value->field_spans + consumed + 1u + next_field,
                        value->nfields - consumed - 1u - next_field, 0);
                }
                return ref;
            }
        }
    }
    {
        TcLocal *local = lookup_local(s, value->base);
        if (local != NULL) {
            ref.type = local->type;
            ref.ok = local->type != NULL;
            ref.writable = local->kind == TC_LOC_VAR;
            ref.is_const = local->kind == TC_LOC_CONST;
            ref.is_param = local->kind == TC_LOC_PARAM;
            ref.name = value->base;
            ref.span = value->base_span;
            if (!ref.ok) {
                return ref;
            }
            resolve_fields(s, &ref, value->fields, value->field_spans,
                           value->nfields, 0);
            return ref;
        }
    }
    /* Module const/static value member: bare access is only legal in a
     * module-level const initializer; in a body it is FUNCTION_SCOPE_ACCESS
     * for value members and TYPE_MISMATCH for a struct name. */
    {
        TcMember *m = find_member(s->module, value->base);
        if (m != NULL) {
            if (m->kind == TC_MEM_STRUCT || m->kind == TC_MEM_IMPORT) {
                sem_diag_simple(s, TC_CE_TYPE_MISMATCH, value->base_span);
                return ref;
            }
            if (m->kind == TC_MEM_ENUM) {
                size_t next_field = 0;
                lookup_module_member(s, s->module_index, value->base,
                                     value->base_span, 0, 0,
                                     value->fields,
                                     value->field_spans, value->nfields,
                                     &next_field, &ref);
                if (ref.ok) {
                    resolve_fields(s, &ref, value->fields + next_field,
                                   value->field_spans + next_field,
                                   value->nfields - next_field, 0);
                }
                return ref;
            }
            if ((m->kind == TC_MEM_CONST || m->kind == TC_MEM_STATIC ||
                 m->kind == TC_MEM_FUNC) &&
                !s->module_const_init) {
                if (s->enum_context != NULL) {
                    sem_diag_simple(s, TC_CE_UNDEFINED_NAME, value->base_span);
                    return ref;
                }
                sem_diag_simple(s, TC_CE_FUNCTION_SCOPE_ACCESS,
                                value->base_span);
                return ref;
            }
            if (m->kind == TC_MEM_CONST || m->kind == TC_MEM_STATIC) {
                lookup_module_member(s, s->module_index, value->base,
                                     value->base_span, 0, 0,
                                     value->fields,
                                     value->field_spans, value->nfields, NULL,
                                     &ref);
                if (ref.ok) {
                    resolve_fields(s, &ref, value->fields, value->field_spans,
                                   value->nfields, 0);
                }
                return ref;
            }
        }
    }
    sem_diag_simple(s, TC_CE_UNDEFINED_NAME, value->base_span);
    return ref;
}

Ref resolve_target(Sem *s, const TcParseInstr *instr) {
    Ref ref;
    const char **fields = instr->dst_fields;
    TcSpan *field_spans = instr->dst_field_spans;
    size_t nfields = instr->dst_nfields;
    size_t first_field = 0;
    memset(&ref, 0, sizeof(ref));
    if (strcmp(instr->dst_base, "Self") == 0) {
        if (nfields == 0) {
            sem_diag_simple(s, TC_CE_SYNTAX, instr->dst_base_span);
            return ref;
        }
        {
            size_t next_field = 0;
            lookup_module_member(s, s->module_index, fields[0], field_spans[0], 1,
                                 1, fields + 1, field_spans + 1, nfields - 1,
                                 &next_field,
                                 &ref);
            first_field = 1u + next_field;
        }
    } else {
        size_t consumed = 0u;
        TcMember *import = tc_sem_find_import_prefix(
            s->module, instr->dst_base, fields, nfields, &consumed);
        if (import != NULL && import->kind == TC_MEM_IMPORT) {
            if (consumed == nfields) {
                sem_diag_simple(s, TC_CE_TYPE_MISMATCH, instr->dst_base_span);
                return ref;
            }
            if (tc_member_import_target(import) == TC_MODULE_NO_TARGET) {
                return ref;
            }
            {
                size_t next_field = 0;
                lookup_module_member(s, tc_member_import_target(import),
                                     fields[consumed], field_spans[consumed], 1, 1,
                                     fields + consumed + 1,
                                     field_spans + consumed + 1,
                                     nfields - consumed - 1, &next_field, &ref);
                first_field = consumed + 1u + next_field;
            }
        } else {
            TcLocal *local = lookup_local(s, instr->dst_base);
            if (local != NULL) {
                if (local->kind == TC_LOC_CONST) {
                    sem_diag_simple(s, TC_CE_CONST_ASSIGNMENT,
                                    instr->dst_base_span);
                    return ref;
                }
                if (local->kind == TC_LOC_PARAM) {
                    sem_diag_simple(s, TC_CE_PARAMETER_ASSIGNMENT,
                                    instr->dst_base_span);
                    return ref;
                }
                ref.type = local->type;
                ref.ok = local->type != NULL;
                ref.writable = 1;
                ref.name = local->name;
                ref.span = instr->dst_base_span;
            } else {
                TcMember *m = find_member(s->module, instr->dst_base);
                if (m == NULL) {
                    sem_diag_simple(s, TC_CE_UNDEFINED_NAME,
                                    instr->dst_base_span);
                    return ref;
                }
                if (m->kind == TC_MEM_FUNC) {
                    sem_diag_simple(s, TC_CE_FUNCTION_SCOPE_ACCESS,
                                    instr->dst_base_span);
                    return ref;
                }
                if (m->kind == TC_MEM_CONST || m->kind == TC_MEM_STATIC) {
                    /* Module value members require Self./m.; a bare const or
                     * static var as an assignment target is
                     * FUNCTION_SCOPE_ACCESS (standard §5.6/§6.14). */
                    sem_diag_simple(s, TC_CE_FUNCTION_SCOPE_ACCESS,
                                    instr->dst_base_span);
                    return ref;
                }
                if (m->kind == TC_MEM_ENUM) {
                    size_t next_field = 0;
                    lookup_module_member(s, s->module_index, instr->dst_base,
                                         instr->dst_base_span, 1, 0,
                                         fields,
                                         field_spans, nfields, &next_field, &ref);
                    return ref;
                }
                if (m->kind == TC_MEM_STRUCT || m->kind == TC_MEM_IMPORT) {
                    sem_diag_simple(s, TC_CE_TYPE_MISMATCH,
                                    instr->dst_base_span);
                    return ref;
                }
                ref.type = tc_member_type(m);
                ref.ok = tc_member_type(m) != NULL;
                ref.writable = 1;
                ref.name = m->name;
                ref.span = m->span;
            }
        }
}
    if (ref.ok) {
        resolve_fields(s, &ref, first_field == 0 ? fields : fields + first_field,
                       first_field == 0 ? field_spans : field_spans + first_field,
                       nfields - first_field, 1);
    }
    return ref;
}
