/* TC 0.0.49 backend target capabilities (design §5.2).
 *
 * This table is private to the host compiler.  It does not extend the frozen
 * TcPlatformProfile and does not participate in target runtime builds.
 */
#ifndef TC_BACKEND_COMMON_TARGET_CAPS_H
#define TC_BACKEND_COMMON_TARGET_CAPS_H

#include "runtime/profile.h"

typedef enum {
    TC_BE_UNALIGN_NATIVE = 0,
    TC_BE_UNALIGN_SPLIT,
    TC_BE_UNALIGN_CHECK_BYTES,
    TC_BE_UNALIGN_UNKNOWN
} TcBeUnalignPolicy;

typedef struct {
    int f32_native;
    int f64_native;
    int f32_required;
    int f64_required;
    TcBeUnalignPolicy unaligned;
    unsigned fp_registers;
} TcBeTargetCaps;

/* Returns 0 for a supported AOT profile and fills out.  Returns 1 otherwise. */
int tc_be_target_caps(const TcPlatformProfile *profile, TcBeTargetCaps *out);

#endif /* TC_BACKEND_COMMON_TARGET_CAPS_H */
