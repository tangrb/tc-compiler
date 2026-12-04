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

#define TC_RT_ALLOC_ALIGNMENT ((size_t)16u)
#define TC_RT_ALLOC_HEADER_SIZE \
    ((sizeof(TcRtAllocBlock) + TC_RT_ALLOC_ALIGNMENT - 1u) & \
     ~(TC_RT_ALLOC_ALIGNMENT - 1u))

const TcAllocator *tc_rt_arena_allocator(unsigned char *arena, size_t capacity,
                                          TcRtAllocBlock **head);

#endif
