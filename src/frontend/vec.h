#ifndef TC_FRONTEND_VEC_H
#define TC_FRONTEND_VEC_H

#include <stddef.h>
#include <stdint.h>

#include "frontend/input.h"

typedef struct {
    void **chunks;
    size_t count;
    size_t nchunks;
    size_t chunk_capacity;
    size_t capacity;
    size_t element_size;
    TcArena *arena;
    int stats_kind;
} TcChunkVec;

int tc_chunk_vec_init(TcChunkVec *vec, TcArena *arena, size_t element_size);
void *tc_chunk_vec_at(const TcChunkVec *vec, size_t index);
int tc_chunk_vec_push(TcChunkVec *vec, const void *item);
void *tc_chunk_vec_compact(TcChunkVec *vec, TcArena *destination);

typedef struct {
    void *items;
    size_t count;
    size_t capacity;
    size_t element_size;
    TcArena *arena;
    unsigned char *inline_storage;
} TcSmallVec;

#define TC_SMALL_VEC_TYPE(name, type) \
    typedef struct { TcSmallVec vec; type inline_storage[4]; } name

int tc_small_vec_init(TcSmallVec *vec, size_t element_size,
                      unsigned char *inline_storage, size_t inline_capacity);
int tc_small_vec_push(TcSmallVec *vec, const void *item);
void *tc_small_vec_compact(TcSmallVec *vec, TcArena *arena);
size_t tc_checked_mul_size(size_t a, size_t b);

#endif
