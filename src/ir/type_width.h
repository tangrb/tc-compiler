/* TC 0.0.46 scalar width by type tag (design §2).
 *
 * The width of a scalar type depends only on its tag and the profile word
 * width, so it can be shared as a header-only fact between the front end, the
 * runtime semantic core and the freestanding AArch64 runtime archive.  Layout
 * (`sizeof`, field offsets) is never part of a type node; it stays a profile
 * function (standard §13.2.2).
 */
#ifndef TC_IR_TYPE_WIDTH_H
#define TC_IR_TYPE_WIDTH_H

#include "ir/type.h"

static const uint8_t tc_type_fixed_width[TC_TY_COUNT] = {
    8u, 16u, 32u, 64u, 8u, 16u, 32u, 64u,
    0u, 0u, 32u, 64u, 8u, 0u, 0u, 0u, 0u
};

static inline unsigned tc_type_width_of_tag(TcTypeTag tag, unsigned addr_width) {
    if (addr_width != 32u && addr_width != 64u) {
        return 0;
    }
    if (tag == TC_TY_ISIZE || tag == TC_TY_USIZE ||
        tag == TC_TY_PTR || tag == TC_TY_FNPTR) {
        return addr_width;
    }
    return tag >= 0 && tag < TC_TY_COUNT ? tc_type_fixed_width[tag] : 0u;
}

#endif /* TC_IR_TYPE_WIDTH_H */
