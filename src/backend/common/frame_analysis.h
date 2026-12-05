/* TC 0.0.49 conservative target-independent frame analysis (design §7.1). */
#ifndef TC_BACKEND_COMMON_FRAME_ANALYSIS_H
#define TC_BACKEND_COMMON_FRAME_ANALYSIS_H

#include "ir/ir.h"
#include "runtime/profile.h"

typedef struct {
    int has_frame_objects;
    int no_escape_proven;
    int address_may_escape;
    int has_calls;
    int has_static_access;
} TcBeFrameAnalysisInput;

typedef struct {
    int registry_required;
    int checked_shadow_required;
    int frame_pointer_candidate;
    int static_base_required;
} TcBeFrameFacts;

void tc_be_frame_analysis(const TcPlatformProfile *profile,
                          const TcBeFrameAnalysisInput *input,
                          TcBeFrameFacts *out);
void tc_be_frame_analysis_unit(const TcPlatformProfile *profile, const TcIR *ir,
                               const TcUnit *unit, TcBeFrameFacts *out);
/* Conservative proof that the finalized unit lowers without any call, including
 * helper and trap paths.  Registry fallback calls are checked by the caller. */
int tc_be_unit_machine_leaf(const TcPlatformProfile *profile, const TcIR *ir,
                            const TcUnit *unit);

#endif /* TC_BACKEND_COMMON_FRAME_ANALYSIS_H */
