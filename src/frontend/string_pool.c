#include "frontend/string_pool.h"
#include "frontend/mem_stats.h"

#include <string.h>

static uint64_t name_hash(const char *bytes, size_t size) {
    uint64_t hash = UINT64_C(14695981039346656037);
    size_t i;
    for (i = 0; i < size; i++) {
        hash ^= (unsigned char)bytes[i];
        hash *= UINT64_C(1099511628211);
    }
    hash ^= hash >> 33;
    hash *= UINT64_C(0xff51afd7ed558ccd);
    hash ^= hash >> 33;
    hash *= UINT64_C(0xc4ceb9fe1a85ec53);
    hash ^= hash >> 33;
    return hash;
}

void tc_string_pool_init(TcStringPool *pool, TcArena *arena) {
    pool->items = NULL;
    pool->hashes = NULL;
    pool->count = 0;
    pool->capacity = 0;
    pool->arena = arena;
}

const char *tc_string_pool_intern(TcStringPool *pool, const char *bytes,
                                  size_t size, int *ok) {
    uint64_t hash;
    size_t mask;
    size_t index;
    size_t step;
    if (ok != NULL) {
        *ok = 0;
    }
    if (pool == NULL || bytes == NULL || size == SIZE_MAX ||
        memchr(bytes, '\0', size) != NULL) {
        return NULL;
    }
    hash = name_hash(bytes, size);
    if (pool->capacity != 0) {
        mask = pool->capacity - 1u;
        index = (size_t)hash & mask;
        step = 0u;
        while (pool->items[index] != NULL) {
            if (pool->hashes[index] == hash &&
                strlen(pool->items[index]) == size &&
                memcmp(pool->items[index], bytes, size) == 0) {
                if (ok != NULL) {
                    *ok = 1;
                }
                return pool->items[index];
            }
            index = (index + ++step) & mask;
        }
    }
    if (pool->count + 1u > pool->capacity / 2u) {
        size_t capacity = pool->capacity == 0 ? 128u : pool->capacity * 2u;
        const char **items;
        uint64_t *hashes;
        size_t i;
        if (capacity < pool->capacity ||
            capacity > SIZE_MAX / sizeof(*items) ||
            capacity > SIZE_MAX / sizeof(*hashes)) {
            return NULL;
        }
        items = (const char **)tc_arena_alloc0(pool->arena,
                                               capacity * sizeof(*items));
        hashes = (uint64_t *)tc_arena_alloc(pool->arena,
                                            capacity * sizeof(*hashes));
        if (items == NULL || hashes == NULL) {
            return NULL;
        }
        mask = capacity - 1u;
        for (i = 0; i < pool->capacity; i++) {
            if (pool->items[i] == NULL) {
                continue;
            }
            index = (size_t)pool->hashes[i] & mask;
            step = 0u;
            while (items[index] != NULL) {
                index = (index + ++step) & mask;
            }
            items[index] = pool->items[i];
            hashes[index] = pool->hashes[i];
        }
        pool->items = items;
        pool->hashes = hashes;
        pool->capacity = capacity;
    }
    {
        char *copy = (char *)tc_arena_alloc(pool->arena, size + 1u);
        if (copy == NULL) {
            return NULL;
        }
        memcpy(copy, bytes, size);
        copy[size] = '\0';
        index = (size_t)hash & (pool->capacity - 1u);
        step = 0u;
        while (pool->items[index] != NULL) {
            index = (index + ++step) & (pool->capacity - 1u);
        }
        pool->items[index] = copy;
        pool->hashes[index] = hash;
        pool->count++;
#ifdef TC_FRONTEND_MEMORY_STATS
        tc_mem_stats_copy(size);
#endif
        if (ok != NULL) {
            *ok = 1;
        }
        return copy;
    }
}
