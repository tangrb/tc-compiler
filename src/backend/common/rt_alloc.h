/* Private fixed-capacity allocator shared by the two runtime arenas. */
#ifndef TC_BACKEND_COMMON_RT_ALLOC_H
#define TC_BACKEND_COMMON_RT_ALLOC_H

#include <stddef.h>
#include "runtime/alloc.h"

typedef struct TcRtAllocBlock {
    size_t size;
    int free;
    struct TcRtAllocBlock *next;
} TcRtAllocBlock;

const TcAllocator *tc_rt_arena_allocator(unsigned char *arena, size_t capacity,
                                          TcRtAllocBlock **head);

#endif
