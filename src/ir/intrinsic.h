/* TC 0.0.50 private runtime-intrinsic registry. */
#ifndef TC_IR_INTRINSIC_H
#define TC_IR_INTRINSIC_H

#include <stddef.h>

#include "diagnostic/diagnostic.h"
#include "ir/asm.h"
#include "ir/type.h"

#define TC_INTRINSIC_MAX_PARAMS 4u

typedef struct {
    TcIntrinsicId id;
    const char *name;
    TcTypeTag result_tag;
    TcTypeTag param_tags[TC_INTRINSIC_MAX_PARAMS];
    size_t param_count;
    int terminator;
    int available;
} TcIntrinsicInfo;

typedef struct {
    const TcType *result;
    const TcType *params[TC_INTRINSIC_MAX_PARAMS];
    size_t nparams;
    int terminator;
    int available;
} TcIntrinsicSignature;

const TcIntrinsicInfo *tc_intrinsic_info(TcIntrinsicId id);
int tc_intrinsic_id_from_name(const char *name, TcIntrinsicId *out);
TcImplError tc_intrinsic_resolve(TcTypeTable *table, TcIntrinsicId id,
                                 TcIntrinsicSignature *out);

#endif /* TC_IR_INTRINSIC_H */
