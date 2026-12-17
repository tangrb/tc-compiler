#ifndef TC_BASE_CHECKED_H
#define TC_BASE_CHECKED_H

#include <stdint.h>

/* Checked unsigned arithmetic shared by frontend layout, VM storage and
 * backend frame planning.  These helpers never wrap and do not depend on
 * target word size. */
static inline int tc_checked_add_u64(uint64_t left, uint64_t right,
                                     uint64_t *out) {
    if (out == NULL || left > UINT64_MAX - right) {
        return 0;
    }
    *out = left + right;
    return 1;
}

static inline int tc_checked_mul_u64(uint64_t left, uint64_t right,
                                     uint64_t *out) {
    if (out == NULL || (right != 0u && left > UINT64_MAX / right)) {
        return 0;
    }
    *out = left * right;
    return 1;
}

static inline int tc_checked_align_up_u64(uint64_t value, uint64_t alignment,
                                          uint64_t *out) {
    uint64_t adjusted;
    if (out == NULL || alignment == 0u ||
        (alignment & (alignment - 1u)) != 0u ||
        value > UINT64_MAX - (alignment - 1u)) {
        return 0;
    }
    adjusted = value + alignment - 1u;
    *out = adjusted & ~(alignment - 1u);
    return 1;
}

#endif /* TC_BASE_CHECKED_H */
