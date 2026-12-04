/* Compile-time runtime allocator layout assertions for each target width. */
#include <stdint.h>

#include "backend/common/rt_alloc.h"

#if UINTPTR_MAX == UINT32_MAX
_Static_assert(sizeof(TcRtAllocBlock) == 12u, "ILP32 allocator block layout");
_Static_assert(TC_RT_ALLOC_HEADER_SIZE == 16u, "ILP32 allocator header layout");
#elif UINTPTR_MAX == UINT64_MAX
_Static_assert(sizeof(TcRtAllocBlock) == 24u, "LP64 allocator block layout");
_Static_assert(TC_RT_ALLOC_HEADER_SIZE == 32u, "LP64 allocator header layout");
#else
#error Unsupported pointer width for runtime allocator layout probe
#endif

_Static_assert(TC_RT_ALLOC_HEADER_SIZE % TC_RT_ALLOC_ALIGNMENT == 0u,
               "allocator header must preserve payload alignment");

int tc_rt_alloc_layout_probe(void) {
    return 0;
}
