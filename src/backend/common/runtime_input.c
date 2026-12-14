/* Shared target input state and integer/bool read helper. */
#include "backend/common/runtime_internal.h"
#include "runtime/rt_memory.h"

static __attribute__((section(".bss.tc_rt_input_state"))) TcInput tc_input_state;
static __attribute__((section(".bss.tc_input_ready"))) int tc_input_ready;

static int platform_input_read(void *ctx, uint8_t *buffer, size_t capacity,
                               size_t *n, TcIoStatus *status) {
    size_t got = 0;
    int eof = 0;
    (void)ctx;
    if (tc_rt_platform_read((char *)buffer, capacity, &got, &eof) != 0) {
        *n = 0;
        *status = TC_IO_ERROR;
        return 0;
    }
    *n = got;
    *status = eof ? TC_IO_EOF : TC_IO_OK;
    return 0;
}

static const TcIoSrc tc_platform_source = { platform_input_read, NULL };

TcInput *tc_rt_input_state(void) {
    if (!tc_input_ready) {
        TcRtStatus status = tc_input_init_with_allocator(
            &tc_input_state, &tc_platform_source, tc_rt_allocator_int());
        if (status == TC_RT_INVALID_ARGUMENT) {
            tc_rt_internal_error("invalid integer input allocator");
        }
        if (status == TC_RT_OOM) {
            tc_rt_runtime_exit(70);
        }
        tc_input_ready = 1;
    }
    return tc_input_state.token != NULL ? &tc_input_state : NULL;
}

int tc_rt_read_int(uint32_t tag, uint64_t *out) {
    TcType type;
    TcInputStatus status;
    uint64_t bits = 0;
    TcInput *input;
    if (out == NULL) {
        tc_rt_internal_error("invalid integer read output");
    }
    input = tc_rt_input_state();
    if (input == NULL) {
        return 1;
    }
    tc_rt_memset(&type, 0, sizeof(type));
    type.tag = (TcTypeTag)tag;
    status = tc_input_read_scalar(input, TC_RT_W, &type, &bits);
    if (status == TC_INPUT_OOM) {
        tc_rt_runtime_exit(70);
    }
    if (status != TC_INPUT_OK) {
        return 1;
    }
    *out = bits;
    return 0;
}
