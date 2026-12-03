/* Hosted C interop compatibility; generated code uses type-specific helpers. */
#include "backend/common/runtime_internal.h"

int tc_rt_read_int(uint32_t tag, uint64_t *out);
int tc_rt_read_float32(uint32_t tag, uint64_t *out);
int tc_rt_read_float64(uint32_t tag, uint64_t *out);
int tc_rt_write_int(uint32_t tag, uint32_t newline, uint64_t bits);
int tc_rt_write_float32(uint32_t tag, uint32_t newline, uint64_t bits);
int tc_rt_write_float64(uint32_t tag, uint32_t newline, uint64_t bits);

int tc_rt_read_scalar(uint32_t tag, uint64_t *out) {
    if (tag == TC_TY_F32) {
        return tc_rt_read_float32(tag, out);
    }
    if (tag == TC_TY_F64) {
        return tc_rt_read_float64(tag, out);
    }
    return tc_rt_read_int(tag, out);
}

int tc_rt_write_scalar(uint32_t tag, uint32_t newline, uint64_t bits) {
    if (tag == TC_TY_F32) {
        return tc_rt_write_float32(tag, newline, bits);
    }
    if (tag == TC_TY_F64) {
        return tc_rt_write_float64(tag, newline, bits);
    }
    return tc_rt_write_int(tag, newline, bits);
}
