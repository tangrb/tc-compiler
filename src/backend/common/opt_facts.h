/* TC 0.0.49 target-independent access facts (design §6.1). */
#ifndef TC_BACKEND_COMMON_OPT_FACTS_H
#define TC_BACKEND_COMMON_OPT_FACTS_H

#include <stddef.h>
#include <stdint.h>

#include "ir/type.h"

typedef enum {
    TC_BE_ADDR_DIRECT_FRAME = 0,
    TC_BE_ADDR_DIRECT_STATIC,
    TC_BE_ADDR_DIRECT_FIELD,
    TC_BE_ADDR_DERIVED_IN_OBJECT,
    TC_BE_ADDR_UNKNOWN
} TcBeAddressSource;

typedef enum {
    TC_BE_REGION_NORMAL = 0,
    TC_BE_REGION_READ_ONLY,
    TC_BE_REGION_CODE,
    TC_BE_REGION_DEVICE,
    TC_BE_REGION_UNKNOWN
} TcBeRegionPermission;

typedef enum {
    TC_BE_COMMIT_NATIVE = 0,
    TC_BE_COMMIT_CHECK_THEN_COMMIT
} TcBeCommitMode;

typedef struct {
    unsigned width;
    uint64_t offset;
    int compact;
    int bool_value;
    int little_endian;
    int volatile_access;
    int checked;
    TcBeAddressSource address_source;
    int writable;
    int bounds_proven;
    int defined_range_proven;
    int inline_shadow_check_available;
    TcBeRegionPermission region_permission;
    int native_volatile_supported;
    TcBeCommitMode commit_mode;
    int object_identity;
} TcBeOptFacts;

void tc_be_opt_facts_scalar(const TcType *type, unsigned addr_width, TcBeOptFacts *out);
int tc_be_opt_facts_direct_access(const TcBeOptFacts *facts, int is_store);

#endif /* TC_BACKEND_COMMON_OPT_FACTS_H */
