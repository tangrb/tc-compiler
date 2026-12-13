#include "ir/intrinsic.h"

#include "base/assert.h"

#include <string.h>

static const TcIntrinsicInfo k_intrinsics[TC_INTRINSIC_ID_COUNT] = {
    {TC_INTR_RT_IO_READ_INT, "TC_INTR_RT_IO_READ_INT", TC_TY_U64,
     {TC_TY_U32}, 1u, 0, 1},
    {TC_INTR_RT_IO_READ_F32, "TC_INTR_RT_IO_READ_F32", TC_TY_U64,
     {TC_TY_U32}, 1u, 0, 1},
    {TC_INTR_RT_IO_READ_F64, "TC_INTR_RT_IO_READ_F64", TC_TY_U64,
     {TC_TY_U32}, 1u, 0, 1},
    {TC_INTR_RT_IO_WRITE_INT, "TC_INTR_RT_IO_WRITE_INT", TC_TY_VOID,
     {TC_TY_U32, TC_TY_U32, TC_TY_U64}, 3u, 0, 1},
    {TC_INTR_RT_IO_WRITE_F32, "TC_INTR_RT_IO_WRITE_F32", TC_TY_VOID,
     {TC_TY_U32, TC_TY_U32, TC_TY_U64}, 3u, 0, 1},
    {TC_INTR_RT_IO_WRITE_F64, "TC_INTR_RT_IO_WRITE_F64", TC_TY_VOID,
     {TC_TY_U32, TC_TY_U32, TC_TY_U64}, 3u, 0, 1},
    {TC_INTR_RT_PLATFORM_EXIT, "TC_INTR_RT_PLATFORM_EXIT", TC_TY_VOID,
     {TC_TY_U32}, 1u, 1, 1},
    {TC_INTR_RT_PLATFORM_TRAP, "TC_INTR_RT_PLATFORM_TRAP", TC_TY_VOID,
     {TC_TY_U32, TC_TY_U32, TC_TY_U32, TC_TY_PTR}, 4u, 1, 1},
    {TC_INTR_RT_HEAP_ALLOC, "TC_INTR_RT_HEAP_ALLOC", TC_TY_USIZE,
     {TC_TY_USIZE, TC_TY_USIZE}, 2u, 0, 0},
    {TC_INTR_RT_HEAP_FREE, "TC_INTR_RT_HEAP_FREE", TC_TY_VOID,
     {TC_TY_USIZE}, 1u, 0, 0},
};

TC_STATIC_ASSERT(sizeof(k_intrinsics) / sizeof(k_intrinsics[0]) ==
                     (size_t)TC_INTRINSIC_ID_COUNT,
                 __LINE__);

const TcIntrinsicInfo *tc_intrinsic_info(TcIntrinsicId id) {
    if ((unsigned)id >= (unsigned)TC_INTRINSIC_ID_COUNT) {
        return NULL;
    }
    return &k_intrinsics[(unsigned)id];
}

int tc_intrinsic_id_from_name(const char *name, TcIntrinsicId *out) {
    size_t i;
    if (name == NULL || out == NULL) {
        return 0;
    }
    for (i = 0u; i < (size_t)TC_INTRINSIC_ID_COUNT; i++) {
        if (strcmp(k_intrinsics[i].name, name) == 0) {
            *out = (TcIntrinsicId)i;
            return 1;
        }
    }
    return 0;
}

TcImplError tc_intrinsic_resolve(TcTypeTable *table, TcIntrinsicId id,
                                 TcIntrinsicSignature *out) {
    const TcIntrinsicInfo *info = tc_intrinsic_info(id);
    const TcType *u8;
    size_t i;
    if (info == NULL || table == NULL || out == NULL) {
        return TC_IMPL_INTERNAL;
    }
    u8 = tc_type_scalar(table, TC_TY_U8);
    if (u8 == NULL) {
        return TC_IMPL_INTERNAL;
    }
    out->result = tc_type_scalar(table, info->result_tag);
    if (out->result == NULL) {
        return TC_IMPL_INTERNAL;
    }
    out->nparams = info->param_count;
    out->terminator = info->terminator;
    out->available = info->available;
    for (i = 0u; i < info->param_count; i++) {
        TcTypeTag tag = info->param_tags[i];
        if (tag == TC_TY_PTR) {
            out->params[i] = tc_type_ptr_find(table, u8);
        } else {
            out->params[i] = tc_type_scalar(table, tag);
        }
        if (out->params[i] == NULL) {
            return TC_IMPL_INTERNAL;
        }
    }
    return TC_IMPL_OK;
}
