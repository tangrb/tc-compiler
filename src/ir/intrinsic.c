#include "ir/intrinsic.h"

#include "base/assert.h"
#include "ir/type_width.h"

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

int tc_intrinsic_tag_valid(TcIntrinsicId id, uint32_t tag) {
    if (id == TC_INTR_RT_IO_READ_F32 || id == TC_INTR_RT_IO_WRITE_F32) {
        return tag == TC_TY_F32;
    }
    if (id == TC_INTR_RT_IO_READ_F64 || id == TC_INTR_RT_IO_WRITE_F64) {
        return tag == TC_TY_F64;
    }
    if (id == TC_INTR_RT_IO_READ_INT || id == TC_INTR_RT_IO_WRITE_INT) {
        switch ((TcTypeTag)tag) {
        case TC_TY_BOOL:
        case TC_TY_I8:
        case TC_TY_U8:
        case TC_TY_I16:
        case TC_TY_U16:
        case TC_TY_I32:
        case TC_TY_U32:
        case TC_TY_I64:
        case TC_TY_U64:
        case TC_TY_ISIZE:
        case TC_TY_USIZE:
            return 1;
        default:
            return 0;
        }
    }
    return 0;
}

int tc_intrinsic_bits_valid(TcIntrinsicId id, uint32_t tag, uint64_t bits,
                            unsigned word_size) {
    unsigned width;
    if (id != TC_INTR_RT_IO_WRITE_INT && id != TC_INTR_RT_IO_WRITE_F32 &&
        id != TC_INTR_RT_IO_WRITE_F64) {
        return 0;
    }
    if (!tc_intrinsic_tag_valid(id, tag)) {
        return 0;
    }
    if (tag == (uint32_t)TC_TY_BOOL) {
        return bits <= 1u;
    }
    width = tc_type_width_of_tag((TcTypeTag)tag, word_size);
    if (width == 0u) {
        return 0;
    }
    return width >= 64u || (bits >> width) == 0u;
}

int tc_intrinsic_runtime_code_valid(uint32_t code) {
    return code >= (uint32_t)TC_RE_INTEGER_OVERFLOW &&
           code <= (uint32_t)TC_RE_TRAP;
}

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

TcImplError tc_intrinsic_prepare_types(TcTypeTable *table) {
    const TcType *u8;
    if (table == NULL || tc_type_table_is_frozen(table)) {
        return TC_IMPL_INTERNAL;
    }
    u8 = tc_type_scalar(table, TC_TY_U8);
    if (u8 == NULL) {
        return TC_IMPL_INTERNAL;
    }
    if (tc_type_ptr_find(table, u8) == NULL &&
        tc_type_ptr(table, u8) == NULL) {
        return TC_IMPL_OOM;
    }
    return TC_IMPL_OK;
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
