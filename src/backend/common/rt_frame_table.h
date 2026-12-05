/* TC 0.0.49 private generated-code/runtime frame-table contract (design §7.2). */
#ifndef TC_BACKEND_COMMON_RT_FRAME_TABLE_H
#define TC_BACKEND_COMMON_RT_FRAME_TABLE_H

#include <stddef.h>
#include <stdint.h>

#include "backend/common/rt_abi.h"
#include "runtime/rt_config.h"

typedef struct {
    const TcRtObjectDesc *objects;
    uint64_t count;
    uint64_t base;
    uint64_t size;
    uint8_t *shadow;
    uint64_t shadow_size;
} TcRtFrame;

typedef struct {
    uintptr_t count;
    TcRtFrame frames[TC_RT_MAX_FRAMES];
} TcRtFrameTable;

extern TcRtFrameTable __tc_frame_table;

#define TC_RT_FRAME_TABLE_FRAMES_OFFSET 8u
#define TC_RT_FRAME_BYTES 48u
#define TC_RT_FRAME_COUNT_OFFSET 8u
#define TC_RT_FRAME_BASE_OFFSET 16u
#define TC_RT_FRAME_SIZE_OFFSET 24u
#define TC_RT_FRAME_SHADOW_OFFSET 32u
#define TC_RT_FRAME_SHADOW_SIZE_OFFSET 40u

_Static_assert(sizeof(TcRtFrame) == TC_RT_FRAME_BYTES,
               "TcRtFrame layout differs from the generated-code contract");
_Static_assert(offsetof(TcRtFrameTable, frames) == TC_RT_FRAME_TABLE_FRAMES_OFFSET,
               "TcRtFrameTable frame-array offset differs from the generated-code contract");

#endif
