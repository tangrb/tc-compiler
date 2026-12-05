#include "backend/common/opt_facts.h"

#include <string.h>

#include "ir/type.h"

void tc_be_opt_facts_scalar(const TcType *type, unsigned addr_width, TcBeOptFacts *out) {
    if (out == NULL) {
        return;
    }
    memset(out, 0, sizeof(*out));
    out->width = tc_type_bits(type, addr_width) / 8u;
    out->bool_value = type != NULL && type->tag == TC_TY_BOOL;
    out->little_endian = 1;
    out->address_source = TC_BE_ADDR_UNKNOWN;
    out->region_permission = TC_BE_REGION_UNKNOWN;
    out->commit_mode = TC_BE_COMMIT_CHECK_THEN_COMMIT;
}

int tc_be_opt_facts_direct_access(const TcBeOptFacts *facts, int is_store) {
    if (facts == NULL) {
        return 0;
    }
    if (facts->address_source != TC_BE_ADDR_DIRECT_FRAME &&
        facts->address_source != TC_BE_ADDR_DIRECT_STATIC &&
        facts->address_source != TC_BE_ADDR_DIRECT_FIELD &&
        facts->address_source != TC_BE_ADDR_DERIVED_IN_OBJECT) {
        return 0;
    }
    if (!facts->bounds_proven || facts->region_permission != TC_BE_REGION_NORMAL) {
        return 0;
    }
    if (is_store && !facts->writable) {
        return 0;
    }
    if (facts->checked &&
        !facts->defined_range_proven &&
        !facts->inline_shadow_check_available) {
        return 0;
    }
    if (facts->volatile_access && !facts->native_volatile_supported) {
        return 0;
    }
    return 1;
}
