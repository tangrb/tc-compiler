#include "backend/common/target_caps.h"

#include <string.h>

int tc_be_target_caps(const TcPlatformProfile *profile, TcBeTargetCaps *out) {
    const char *name;
    if (out == NULL) {
        return 1;
    }
    memset(out, 0, sizeof(*out));
    if (profile == NULL || profile->target == NULL || profile->target->name == NULL) {
        return 1;
    }
    name = profile->target->name;
    if (strcmp(name, "aarch64-linux-user") == 0 ||
        strcmp(name, "aarch64-baremetal") == 0) {
        out->f32_native = 1;
        out->f64_native = 1;
        out->f32_required = 1;
        out->f64_required = 1;
        out->unaligned = TC_BE_UNALIGN_NATIVE;
        out->fp_registers = 8; /* v0-v7 */
        return 0;
    }
    if (strcmp(name, "arm32-baremetal") == 0) {
        out->f32_native = 1;
        out->f64_native = 0;
        out->f32_required = 1;
        out->f64_required = 0;
        out->unaligned = TC_BE_UNALIGN_SPLIT;
        out->fp_registers = 16; /* s0-s15 */
        return 0;
    }
    if (strcmp(name, "riscv32-baremetal") == 0) {
        out->f32_native = 1;
        out->f64_native = 1;
        out->f32_required = 1;
        out->f64_required = 1;
        out->unaligned = TC_BE_UNALIGN_CHECK_BYTES;
        out->fp_registers = 32; /* scalar F/D registers */
        return 0;
    }
    return 1;
}
