#ifndef TC_FRONTEND_STRING_POOL_H
#define TC_FRONTEND_STRING_POOL_H

#include <stddef.h>
#include <stdint.h>

#include "frontend/input.h"

typedef struct {
    const char **items;
    uint64_t *hashes;
    size_t count;
    size_t capacity;
    TcArena *arena;
} TcStringPool;

void tc_string_pool_init(TcStringPool *pool, TcArena *arena);
const char *tc_string_pool_intern(TcStringPool *pool, const char *bytes,
                                  size_t size, int *ok);

#endif
