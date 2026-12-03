/* Floating target output helper. */
#include "backend/common/runtime_internal.h"

static int write_float(unsigned width, uint32_t newline, uint64_t bits) {
    char text[512];
    size_t length = 0;
    if (!tc_format_float(width, bits, text, sizeof(text))) {
        return 1;
    }
    while (text[length] != '\0') {
        length++;
    }
    if (newline != 0) {
        if (length + 2u > sizeof(text)) {
            return 1;
        }
        text[length++] = '\n';
        text[length] = '\0';
    }
    tc_rt_platform_stdout(text, length);
    return 0;
}

int tc_rt_write_float32(uint32_t tag, uint32_t newline, uint64_t bits) {
    (void)tag;
    return write_float(32u, newline, bits);
}

int tc_rt_write_float64(uint32_t tag, uint32_t newline, uint64_t bits) {
    (void)tag;
    return write_float(64u, newline, bits);
}
