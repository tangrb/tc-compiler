#ifndef TC_BACKEND_COMMON_ASM_AUDIT_H
#define TC_BACKEND_COMMON_ASM_AUDIT_H

#include <stddef.h>

#include "diagnostic/diagnostic.h"
#include "ir/ir.h"

/* Audit the relocatable object before linking.  `allowed_symbols` is the
 * ordered platform/test descriptor set A; formal profiles pass an empty set. */
TcImplError tc_asm_audit_object_fd(int fd, const TcIR *ir,
                                   const char *const *allowed_symbols,
                                   size_t allowed_count,
                                   char *error, size_t error_capacity);

#endif
