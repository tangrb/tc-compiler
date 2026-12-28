#ifndef TC_FRONTEND_NAME_HASH_H
#define TC_FRONTEND_NAME_HASH_H

#include <stdint.h>

/* Shared deterministic frontend name hash.  Index ordering never depends on
 * this value; it only selects open-addressing probe starts. */
static inline uint64_t tc_frontend_name_hash(const char *text) {
    uint64_t hash = UINT64_C(1469598103934665603);
    const unsigned char *at = (const unsigned char *)text;
    while (*at != 0u) {
        hash ^= (uint64_t)*at++;
        hash *= UINT64_C(1099511628211);
    }
    return hash;
}

#endif /* TC_FRONTEND_NAME_HASH_H */
