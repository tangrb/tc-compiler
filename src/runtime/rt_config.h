/* Private runtime geometry shared by host profiles and target builds. */
#ifndef TC_RUNTIME_RT_CONFIG_H
#define TC_RUNTIME_RT_CONFIG_H

#define TC_RT_INT_ARENA_SIZE (64u * 1024u)
#define TC_RT_FLOAT_ARENA_SIZE (384u * 1024u)
#define TC_INPUT_TOKEN_CAP 16385u

#if !defined(TC_RT_PROFILE_AARCH64_LINUX) && \
    !defined(TC_RT_PROFILE_AARCH64_BAREMETAL) && \
    !defined(TC_RT_PROFILE_ARM32) && !defined(TC_RT_PROFILE_RISCV32)
#define TC_RT_PROFILE_AARCH64_LINUX 1
#endif

#define TC_RT_DEPTH_AARCH64_LINUX 512u
#define TC_RT_DEPTH_AARCH64_BAREMETAL 256u
#define TC_RT_DEPTH_ARM32 32u
#define TC_RT_DEPTH_RISCV32 64u

#if defined(TC_RT_PROFILE_AARCH64_LINUX)
#define TC_RT_DEPTH_D TC_RT_DEPTH_AARCH64_LINUX
#elif defined(TC_RT_PROFILE_AARCH64_BAREMETAL)
#define TC_RT_DEPTH_D TC_RT_DEPTH_AARCH64_BAREMETAL
#elif defined(TC_RT_PROFILE_ARM32)
#define TC_RT_DEPTH_D TC_RT_DEPTH_ARM32
#elif defined(TC_RT_PROFILE_RISCV32)
#define TC_RT_DEPTH_D TC_RT_DEPTH_RISCV32
#else
#error "exactly one private runtime profile must be selected"
#endif
#define TC_RT_MAX_FRAMES (TC_RT_DEPTH_D + 1u)

_Static_assert(TC_RT_INT_ARENA_SIZE >=
               16385u + 16640u + 16384u + 4096u,
               "integer runtime arena must cover token/replay/scratch/metadata");

#endif
