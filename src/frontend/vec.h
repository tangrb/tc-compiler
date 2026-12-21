#ifndef TC_FRONTEND_VEC_H
#define TC_FRONTEND_VEC_H

#include <stddef.h>
#include <stdint.h>

#include "base/assert.h"
#include "frontend/input.h"

typedef enum {
    TC_CHUNK_VEC_TOKENS = 0,
    TC_CHUNK_VEC_PARSE_BODY,
    TC_CHUNK_VEC_PARSE_OTHER
} TcChunkVecRole;

typedef struct {
    void **chunks;
    size_t count;
    size_t nchunks;
    size_t chunk_capacity;
    size_t capacity;
    size_t element_size;
    TcArena *arena;
    unsigned char *inline_storage;
    size_t inline_capacity;
} TcChunkVec;

TC_STATIC_ASSERT(sizeof(TcChunkVec) == 9u * sizeof(void *),
                 chunk_vec_layout_is_portable);

int tc_chunk_vec_init(TcChunkVec *vec, TcArena *arena, size_t element_size);
int tc_chunk_vec_init_inline(TcChunkVec *vec, TcArena *arena, size_t element_size,
                             void **inline_chunks, unsigned char *inline_storage,
                             size_t inline_capacity);
void *tc_chunk_vec_at(const TcChunkVec *vec, size_t index);
int tc_chunk_vec_push(TcChunkVec *vec, const void *item, TcChunkVecRole role);
void *tc_chunk_vec_compact(TcChunkVec *vec, TcArena *destination);

typedef struct {
    void *items;
    size_t count;
    size_t capacity;
    size_t element_size;
    TcArena *arena;
    unsigned char *inline_storage;
} TcSmallVec;

typedef enum {
    TC_SMALL_VEC_PARSE_ARGS = 0,
    TC_SMALL_VEC_CONSTRUCT
} TcSmallVecRole;

#define TC_SMALL_VEC_TYPE(name, type) \
    typedef struct { TcSmallVec vec; type inline_storage[4]; } name

int tc_small_vec_init(TcSmallVec *vec, size_t element_size,
                      unsigned char *inline_storage, size_t inline_capacity);
int tc_small_vec_push(TcSmallVec *vec, const void *item, TcSmallVecRole role);
void *tc_small_vec_compact(TcSmallVec *vec, TcArena *arena);
size_t tc_checked_mul_size(size_t a, size_t b);

#endif
