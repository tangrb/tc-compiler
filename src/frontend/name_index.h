#ifndef TC_FRONTEND_NAME_INDEX_H
#define TC_FRONTEND_NAME_INDEX_H

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "frontend/input.h"
#include "frontend/name_hash.h"
#include "frontend/perf_stats.h"

/* Private deterministic open-addressing index.  Slots store key index + 1;
 * zero is empty.  The key array remains the sole owner of the names. */
typedef struct {
    uint32_t *slots;
    size_t cap;
    size_t count;
} TcNameIndex;

typedef const char *(*TcNameIndexKey)(const void *context, size_t index);

static inline size_t tc_name_index_capacity_for(size_t count) {
    size_t cap = 16u;
    while (count > cap - cap / 4u) {
        if (cap > SIZE_MAX / 2u) {
            return 0;
        }
        cap *= 2u;
    }
    return cap;
}

static inline int tc_name_index_reserve(TcArena *arena, TcPerfIndexKind kind,
                                        TcNameIndex *index, size_t count) {
    size_t cap = tc_name_index_capacity_for(count);
    uint32_t *slots;
    (void)kind;
    if (cap == 0u || cap > SIZE_MAX / sizeof(uint32_t)) {
        return -1;
    }
    slots = (uint32_t *)tc_arena_alloc0(arena, cap * sizeof(uint32_t));
    if (slots == NULL) {
        return 0;
    }
    tc_perf_stats_index_alloc(kind, cap * sizeof(uint32_t));
    tc_perf_stats_index_zero_slots(kind, cap);
    index->slots = slots;
    index->cap = cap;
    index->count = 0;
    return 1;
}

/* Returns 1 on success, 0 on OOM and -1 on an internal consistency error. */
static inline int tc_name_index_grow(TcArena *arena, TcPerfIndexKind kind,
                                     TcNameIndex *index,
                                     TcNameIndexKey key_at, const void *context,
                                     size_t key_count) {
    size_t cap;
    uint32_t *slots;
    size_t i;
#ifdef TC_FRONTEND_MEMORY_STATS
    size_t occupied = 0;
#endif
    (void)kind;
    if (index->cap > SIZE_MAX / 2u) {
        return -1;
    }
    cap = index->cap == 0u ? 16u : index->cap * 2u;
    if (cap > SIZE_MAX / sizeof(uint32_t)) {
        return -1;
    }
    slots = (uint32_t *)tc_arena_alloc0(arena, cap * sizeof(uint32_t));
    if (slots == NULL) {
        return 0;
    }
    tc_perf_stats_index_growth(kind);
    tc_perf_stats_index_zero_slots(kind, cap);
    tc_perf_stats_index_alloc(kind, cap * sizeof(uint32_t));
    for (i = 0; i < index->cap; i++) {
        uint32_t value = index->slots[i];
        if (value != 0u) {
            const char *name;
            size_t slot;
            if ((size_t)(value - 1u) >= key_count) {
                return -1;
            }
            name = key_at(context, (size_t)(value - 1u));
            if (name == NULL) {
                return -1;
            }
#ifdef TC_FRONTEND_MEMORY_STATS
            occupied++;
#endif
            slot = (size_t)(tc_frontend_name_hash(name) & (cap - 1u));
            while (slots[slot] != 0u) {
                slot = (slot + 1u) & (cap - 1u);
            }
            slots[slot] = value;
        }
    }
    tc_perf_stats_index_rehash(kind, occupied);
    index->slots = slots;
    index->cap = cap;
    return 1;
}

static inline int tc_name_index_insert(TcArena *arena, TcPerfIndexKind kind,
                                       TcNameIndex *index,
                                       TcNameIndexKey key_at, const void *context,
                                       size_t key_count, size_t key_index) {
    const char *name;
    size_t slot;
    int status;
    if (key_index >= key_count || key_index >= UINT32_MAX) {
        return -1;
    }
    if (index->count >= UINT32_MAX) {
        return -1;
    }
    name = key_at(context, key_index);
    if (name == NULL) {
        return -1;
    }
    tc_perf_stats_index_insert(kind);
    if (index->cap == 0u ||
        index->count + 1u > index->cap - index->cap / 4u) {
        status = tc_name_index_grow(arena, kind, index, key_at, context,
                                    key_count);
        if (status != 1) {
            return status;
        }
    }
    slot = (size_t)(tc_frontend_name_hash(name) & (index->cap - 1u));
    while (index->slots[slot] != 0u) {
        size_t prior = (size_t)(index->slots[slot] - 1u);
        const char *prior_name;
        if (prior >= key_count) {
            return -1;
        }
        prior_name = key_at(context, prior);
        if (prior_name == NULL) {
            return -1;
        }
        if (strcmp(prior_name, name) == 0) {
            return 1;
        }
        slot = (slot + 1u) & (index->cap - 1u);
    }
    index->slots[slot] = (uint32_t)(key_index + 1u);
    index->count++;
    return 1;
}

static inline int tc_name_index_find_raw(const TcNameIndex *index,
                                         TcNameIndexKey key_at,
                                         const void *context, size_t key_count,
                                         const char *name, size_t *out_value) {
    size_t slot;
    if (index->cap == 0u || name == NULL) {
        return 0;
    }
    slot = (size_t)(tc_frontend_name_hash(name) & (index->cap - 1u));
    while (index->slots[slot] != 0u) {
        size_t value = (size_t)(index->slots[slot] - 1u);
        const char *candidate;
        if (value >= key_count) {
            return -1;
        }
        candidate = key_at(context, value);
        if (candidate == NULL) {
            return -1;
        }
        if (strcmp(candidate, name) == 0) {
            *out_value = value;
            return 1;
        }
        slot = (slot + 1u) & (index->cap - 1u);
    }
    return 0;
}

static inline int tc_name_index_find_counted(TcPerfLookupKind lookup_kind,
                                             const TcNameIndex *index,
                                             TcNameIndexKey key_at,
                                             const void *context,
                                             size_t key_count,
                                             const char *name,
                                             size_t *out_value) {
    size_t slot;
    if (index->cap == 0u || name == NULL) {
        return 0;
    }
    (void)lookup_kind;
    tc_perf_stats_lookup_call(lookup_kind);
    slot = (size_t)(tc_frontend_name_hash(name) & (index->cap - 1u));
    while (index->slots[slot] != 0u) {
        size_t value = (size_t)(index->slots[slot] - 1u);
        const char *candidate;
        tc_perf_stats_probe(lookup_kind);
        if (value >= key_count) {
            return -1;
        }
        candidate = key_at(context, value);
        if (candidate == NULL) {
            return -1;
        }
        tc_perf_stats_comparison(lookup_kind);
        if (strcmp(candidate, name) == 0) {
            *out_value = value;
            return 1;
        }
        slot = (slot + 1u) & (index->cap - 1u);
    }
    return 0;
}

#endif /* TC_FRONTEND_NAME_INDEX_H */
