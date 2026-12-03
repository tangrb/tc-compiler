/* Private status codes for allocator-aware runtime entry points. */
#ifndef TC_RUNTIME_RT_STATUS_H
#define TC_RUNTIME_RT_STATUS_H

typedef enum TcRtStatus {
    TC_RT_OK = 0,
    TC_RT_INVALID_ARGUMENT = -1,
    TC_RT_OOM = -2
} TcRtStatus;

#endif
