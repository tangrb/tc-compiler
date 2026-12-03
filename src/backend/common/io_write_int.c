/* Integer/bool target output helper. */
#include "backend/common/runtime_internal.h"

int tc_rt_write_int(uint32_t tag, uint32_t newline, uint64_t bits) {
    char text[64];
    TcType type;
    size_t length = 0;
    tc_rt_memset(&type, 0, sizeof(type));
    type.tag = (TcTypeTag)tag;
    if (!tc_format_int(TC_RT_W, &type, bits, text, sizeof(text))) {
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
