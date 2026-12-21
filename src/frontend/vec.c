#include "frontend/vec.h"
#include "frontend/mem_stats.h"

#include <string.h>

size_t tc_checked_mul_size(size_t a, size_t b) {
    if (a != 0 && b > SIZE_MAX / a) {
        return SIZE_MAX;
    }
    return a * b;
}

static size_t chunk_vec_default_capacity(size_t element_size) {
    size_t capacity = 16384u / element_size;
    size_t maximum = 65536u / element_size;
    if (capacity == 0u) {
        capacity = 1u;
    }
    if (maximum != 0u && capacity > maximum) {
        capacity = maximum;
    }
    return capacity > 4096u ? 4096u : capacity;
}

int tc_chunk_vec_init(TcChunkVec *vec, TcArena *arena, size_t element_size) {
    if (vec == NULL || arena == NULL || element_size == 0) {
        return -1;
    }
    memset(vec, 0, sizeof(*vec));
    vec->arena = arena;
    vec->element_size = element_size;
    return 0;
}

int tc_chunk_vec_init_inline(TcChunkVec *vec, TcArena *arena, size_t element_size,
                             void **inline_chunks, unsigned char *inline_storage,
                             size_t inline_capacity) {
    if (vec == NULL || arena == NULL || element_size == 0 ||
        inline_chunks == NULL || inline_storage == NULL || inline_capacity == 0u ||
        tc_checked_mul_size(element_size, inline_capacity) == SIZE_MAX) {
        return -1;
    }
    memset(vec, 0, sizeof(*vec));
    vec->arena = arena;
    vec->element_size = element_size;
    vec->chunks = inline_chunks;
    vec->nchunks = 1u;
    vec->chunk_capacity = inline_capacity;
    vec->capacity = inline_capacity;
    vec->inline_storage = inline_storage;
    vec->inline_capacity = inline_capacity;
    inline_chunks[0] = inline_storage;
    return 0;
}

void *tc_chunk_vec_at(const TcChunkVec *vec, size_t index) {
    size_t chunk;
    size_t offset;
    if (vec == NULL || index >= vec->count || vec->chunk_capacity == 0) {
        return NULL;
    }
    chunk = index / vec->chunk_capacity;
    if (vec->chunks == NULL || chunk >= vec->nchunks) {
        return NULL;
    }
    offset = tc_checked_mul_size(index % vec->chunk_capacity,
                                 vec->element_size);
    if (offset == SIZE_MAX) {
        return NULL;
    }
    return (unsigned char *)vec->chunks[chunk] +
           offset;
}

int tc_chunk_vec_push(TcChunkVec *vec, const void *item, TcChunkVecRole role) {
    size_t index;
    size_t bytes;
    size_t offset;
    void *target;
    if (vec == NULL || item == NULL) {
        return -1;
    }
    (void)role;
    if (vec->chunk_capacity == 0) {
        vec->chunk_capacity = chunk_vec_default_capacity(vec->element_size);
    }
    if (vec->inline_storage != NULL && vec->count == vec->capacity) {
        size_t capacity = chunk_vec_default_capacity(vec->element_size);
        void **chunks;
        void *target;
        if (capacity <= vec->count) {
            if (vec->count == SIZE_MAX) {
                return -1;
            }
            capacity = vec->count + 1u;
        }
        bytes = tc_checked_mul_size(capacity, vec->element_size);
        if (bytes == SIZE_MAX) {
            return -1;
        }
        chunks = (void **)tc_arena_alloc(vec->arena, sizeof(void *));
        if (chunks == NULL) {
            return -1;
        }
        target = tc_arena_alloc(vec->arena, bytes);
        if (target == NULL) {
            return -1;
        }
        memcpy(target, vec->inline_storage,
               vec->count * vec->element_size);
        vec->chunks = chunks;
        vec->chunks[0] = target;
        vec->nchunks = 1u;
        vec->chunk_capacity = capacity;
        vec->capacity = capacity;
        vec->inline_storage = NULL;
        vec->inline_capacity = 0u;
#ifdef TC_FRONTEND_MEMORY_STATS
        tc_mem_stats_copy(vec->count * vec->element_size);
        {
            TcMemVectorKind kind = role == TC_CHUNK_VEC_TOKENS
                                       ? TC_MEM_VECTOR_TOKENS
                                       : role == TC_CHUNK_VEC_PARSE_BODY
                                             ? TC_MEM_VECTOR_PARSE_BODY
                                             : TC_MEM_VECTOR_PARSE_OTHER;
            tc_mem_stats_vector_growth(kind, vec->count * vec->element_size);
        }
#endif
    }
    index = vec->count;
    if (index == vec->capacity) {
        void **chunks = vec->chunks;
        if (vec->capacity > SIZE_MAX - vec->chunk_capacity) {
            return -1;
        }
        bytes = tc_checked_mul_size(vec->chunk_capacity, vec->element_size);
        if (bytes == SIZE_MAX) {
            return -1;
        }
        if (vec->nchunks == 0) {
            chunks = (void **)tc_arena_alloc(vec->arena, sizeof(void *));
            if (chunks == NULL) {
                return -1;
            }
        } else {
            size_t capacity = vec->nchunks * 2u;
            void **fresh;
            if (capacity < vec->nchunks ||
                tc_checked_mul_size(capacity, sizeof(void *)) == SIZE_MAX) {
                return -1;
            }
            fresh = (void **)tc_arena_alloc(vec->arena,
                                            capacity * sizeof(void *));
            if (fresh == NULL) {
                return -1;
            }
            memcpy(fresh, vec->chunks, vec->nchunks * sizeof(void *));
#ifdef TC_FRONTEND_MEMORY_STATS
            tc_mem_stats_copy(vec->nchunks * sizeof(void *));
#endif
            chunks = fresh;
        }
        target = tc_arena_alloc(vec->arena, bytes);
        if (target == NULL) {
            return -1;
        }
        vec->chunks = chunks;
        vec->chunks[vec->nchunks] = target;
        vec->nchunks++;
        vec->capacity += vec->chunk_capacity;
#ifdef TC_FRONTEND_MEMORY_STATS
        if (vec->nchunks > 1u) {
            TcMemVectorKind kind = role == TC_CHUNK_VEC_TOKENS
                                       ? TC_MEM_VECTOR_TOKENS
                                       : role == TC_CHUNK_VEC_PARSE_BODY
                                             ? TC_MEM_VECTOR_PARSE_BODY
                                             : TC_MEM_VECTOR_PARSE_OTHER;
            tc_mem_stats_vector_growth(kind, 0);
        }
#endif
    }
    offset = tc_checked_mul_size(index % vec->chunk_capacity,
                                 vec->element_size);
    if (offset == SIZE_MAX) {
        return -1;
    }
    target = (unsigned char *)vec->chunks[index / vec->chunk_capacity] + offset;
    memcpy(target, item, vec->element_size);
    vec->count++;
#ifdef TC_FRONTEND_MEMORY_STATS
    {
        TcMemVectorKind kind = role == TC_CHUNK_VEC_TOKENS
                                   ? TC_MEM_VECTOR_TOKENS
                                   : role == TC_CHUNK_VEC_PARSE_BODY
                                         ? TC_MEM_VECTOR_PARSE_BODY
                                         : TC_MEM_VECTOR_PARSE_OTHER;
        tc_mem_stats_vector_push(kind);
    }
#endif
    return 0;
}

void *tc_chunk_vec_compact(TcChunkVec *vec, TcArena *destination) {
    void *fresh;
    size_t bytes;
    size_t i;
    if (vec == NULL || destination == NULL || vec->count == 0) {
        return NULL;
    }
    bytes = tc_checked_mul_size(vec->count, vec->element_size);
    if (bytes == SIZE_MAX) {
        return NULL;
    }
    fresh = tc_arena_alloc(destination, bytes);
    if (fresh == NULL) {
        return NULL;
    }
    for (i = 0; i < vec->count; i++) {
        const void *source = tc_chunk_vec_at(vec, i);
        if (source == NULL) {
            return NULL;
        }
        memcpy((unsigned char *)fresh + i * vec->element_size,
               source, vec->element_size);
    }
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_copy(bytes);
#endif
    return fresh;
}

int tc_small_vec_init(TcSmallVec *vec, size_t element_size,
                      unsigned char *inline_storage, size_t inline_capacity) {
    size_t bytes = tc_checked_mul_size(element_size, inline_capacity);
    if (vec == NULL || element_size == 0 || inline_storage == NULL ||
        inline_capacity != 4 || bytes == SIZE_MAX) {
        return -1;
    }
    memset(vec, 0, sizeof(*vec));
    vec->element_size = element_size;
    vec->items = inline_storage;
    vec->capacity = inline_capacity;
    vec->inline_storage = inline_storage;
    return 0;
}

int tc_small_vec_push(TcSmallVec *vec, const void *item, TcSmallVecRole role) {
    size_t bytes;
    void *fresh;
    size_t old_capacity = vec == NULL ? 0u : vec->capacity;
    if (vec == NULL || item == NULL) {
        return -1;
    }
    (void)role;
    if (vec->count < vec->capacity) {
        memcpy((unsigned char *)vec->items + vec->count * vec->element_size,
               item, vec->element_size);
        vec->count++;
#ifdef TC_FRONTEND_MEMORY_STATS
        if (role == TC_SMALL_VEC_PARSE_ARGS) {
            tc_mem_stats_vector_push(TC_MEM_VECTOR_PARSE_ARGS);
            if (vec->items == vec->inline_storage) {
                tc_mem_stats_vector_inline_hit();
            }
        }
#endif
        return 0;
    }
    if (vec->capacity == 4) {
        vec->capacity = 8;
    } else {
        if (vec->capacity > SIZE_MAX / 2u) {
            return -1;
        }
        vec->capacity *= 2u;
    }
    bytes = tc_checked_mul_size(vec->capacity, vec->element_size);
    if (bytes == SIZE_MAX) {
        vec->capacity = old_capacity;
        return -1;
    }
    fresh = tc_arena_alloc(vec->arena, bytes);
    if (fresh == NULL) {
        vec->capacity = old_capacity;
        return -1;
    }
    memcpy(fresh, vec->items, vec->count * vec->element_size);
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_copy(vec->count * vec->element_size);
    if (role == TC_SMALL_VEC_PARSE_ARGS) {
        tc_mem_stats_vector_growth(TC_MEM_VECTOR_PARSE_ARGS,
                                   vec->count * vec->element_size);
    }
#endif
    vec->items = fresh;
    memcpy((unsigned char *)fresh + vec->count * vec->element_size,
           item, vec->element_size);
    vec->count++;
#ifdef TC_FRONTEND_MEMORY_STATS
    if (role == TC_SMALL_VEC_PARSE_ARGS) {
        tc_mem_stats_vector_push(TC_MEM_VECTOR_PARSE_ARGS);
    }
#endif
    return 0;
}

void *tc_small_vec_compact(TcSmallVec *vec, TcArena *arena) {
    void *fresh;
    size_t bytes;
    if (vec == NULL || vec->count == 0) {
        return NULL;
    }
    bytes = tc_checked_mul_size(vec->count, vec->element_size);
    if (bytes == SIZE_MAX) {
        return NULL;
    }
    fresh = tc_arena_alloc(arena, bytes);
    if (fresh == NULL) {
        return NULL;
    }
    memcpy(fresh, vec->items, bytes);
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_copy(bytes);
#endif
    return fresh;
}
