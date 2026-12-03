#include "backend/common/rt_alloc.h"
#include "runtime/rt_config.h"

static _Alignas(16) __attribute__((section(".bss.tc_alloc_int")))
    unsigned char tc_alloc_int[TC_RT_INT_ARENA_SIZE];
static TcRtAllocBlock *tc_alloc_int_head;

const TcAllocator *tc_rt_allocator_int(void) {
    return tc_rt_arena_allocator(tc_alloc_int, sizeof(tc_alloc_int),
                                 &tc_alloc_int_head);
}

const TcAllocator *tc_allocator_libc(void) {
    return tc_rt_allocator_int();
}
