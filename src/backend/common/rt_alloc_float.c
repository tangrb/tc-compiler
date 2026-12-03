#include "backend/common/rt_alloc.h"
#include "runtime/rt_config.h"

static _Alignas(16) __attribute__((section(".bss.tc_alloc_float")))
    unsigned char tc_alloc_float[TC_RT_FLOAT_ARENA_SIZE];
static TcRtAllocBlock *tc_alloc_float_head;

const TcAllocator *tc_rt_allocator_float(void) {
    return tc_rt_arena_allocator(tc_alloc_float, sizeof(tc_alloc_float),
                                 &tc_alloc_float_head);
}
