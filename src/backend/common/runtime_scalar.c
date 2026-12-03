/* Private scalar helpers used by generated code. */
#include "backend/common/runtime_internal.h"

static TcType type_from_tag(uint32_t tag) {
    TcType type;
    tc_rt_memset(&type, 0, sizeof(type));
    type.tag = (TcTypeTag)tag;
    return type;
}

static uint64_t checked_result(int ok, TcErrorKind trap, uint64_t out,
                               uint32_t line, uint32_t column,
                               const char *file) {
    if (!ok) {
        tc_rt_trap(trap == (TcErrorKind)0 ? (uint32_t)TC_EK_TRAP
                                         : (uint32_t)trap,
                   line, column, file);
    }
    return out;
}

uint64_t tc_rt_int_binop(uint32_t op, uint32_t mode, uint32_t tag,
                         uint64_t a, uint64_t b, uint32_t line,
                         uint32_t column, const char *file) {
    TcType type = type_from_tag(tag);
    TcErrorKind trap = (TcErrorKind)0;
    uint64_t out = 0;
    int ok = tc_sem_int_binop(TC_RT_W, &type, (TcOpcode)op, (TcOpMode)mode,
                              a, b, &out, &trap);
    return checked_result(ok, trap, out, line, column, file);
}

uint64_t tc_rt_int_unop(uint32_t op, uint32_t mode, uint32_t tag,
                        uint64_t a, uint32_t line, uint32_t column,
                        const char *file) {
    TcType type = type_from_tag(tag);
    TcErrorKind trap = (TcErrorKind)0;
    uint64_t out = 0;
    int ok = tc_sem_int_unop(TC_RT_W, &type, (TcOpcode)op, (TcOpMode)mode,
                             a, &out, &trap);
    return checked_result(ok, trap, out, line, column, file);
}

uint64_t tc_rt_int_compare(uint32_t op, uint32_t tag, uint64_t a, uint64_t b) {
    TcType type = type_from_tag(tag);
    uint64_t out = 0;
    if (!tc_sem_compare_int(TC_RT_W, &type, (TcOpcode)op, a, b, &out)) {
        tc_rt_trap((uint32_t)TC_EK_TRAP, 0, 0, "<runtime>");
    }
    return out;
}

static uint64_t float_binop(uint32_t op, uint32_t mode, uint32_t tag,
                            uint64_t a, uint64_t b, uint32_t line,
                            uint32_t column, const char *file) {
    TcType type = type_from_tag(tag);
    TcErrorKind trap = (TcErrorKind)0;
    uint64_t out = 0;
    int ok = tc_sem_float_binop(TC_RT_W, &type, (TcOpcode)op, (TcOpMode)mode,
                                a, b, &out, &trap);
    return checked_result(ok, trap, out, line, column, file);
}

uint64_t tc_rt_float32_binop(uint32_t op, uint32_t mode, uint32_t tag,
                             uint64_t a, uint64_t b, uint32_t line,
                             uint32_t column, const char *file) {
    if (tag != TC_TY_F32) {
        tc_rt_trap((uint32_t)TC_EK_TRAP, line, column, file);
    }
    {
        TcType type = type_from_tag(tag);
        TcErrorKind trap = (TcErrorKind)0;
        uint64_t out = 0;
        int ok = tc_sem_float32_binop(TC_RT_W, &type, (TcOpcode)op,
                                      (TcOpMode)mode, a, b, &out, &trap);
        return checked_result(ok, trap, out, line, column, file);
    }
}

uint64_t tc_rt_float64_binop(uint32_t op, uint32_t mode, uint32_t tag,
                             uint64_t a, uint64_t b, uint32_t line,
                             uint32_t column, const char *file) {
    return float_binop(op, mode, tag, a, b, line, column, file);
}

uint64_t tc_rt_float_unop(uint32_t op, uint32_t tag, uint64_t a) {
    TcType type = type_from_tag(tag);
    uint64_t out = 0;
    if (!tc_sem_float_unop(TC_RT_W, &type, (TcOpcode)op, a, &out)) {
        tc_rt_trap((uint32_t)TC_EK_TRAP, 0, 0, "<runtime>");
    }
    return out;
}

static uint64_t float_compare(uint32_t op, uint32_t tag, uint64_t a,
                              uint64_t b) {
    TcType type = type_from_tag(tag);
    uint64_t out = 0;
    if (!tc_sem_compare(TC_RT_W, &type, (TcOpcode)op, a, b, &out)) {
        tc_rt_trap((uint32_t)TC_EK_TRAP, 0, 0, "<runtime>");
    }
    return out;
}

uint64_t tc_rt_float32_compare(uint32_t op, uint32_t tag, uint64_t a,
                               uint64_t b) {
    {
        TcType type = type_from_tag(tag);
        uint64_t out = 0;
        if (tag != TC_TY_F32 ||
            !tc_sem_compare_float32(TC_RT_W, &type, (TcOpcode)op, a, b, &out)) {
            tc_rt_trap((uint32_t)TC_EK_TRAP, 0, 0, "<runtime>");
        }
        return out;
    }
}

uint64_t tc_rt_float64_compare(uint32_t op, uint32_t tag, uint64_t a,
                               uint64_t b) {
    return float_compare(op, tag, a, b);
}

static uint64_t cast_value(uint32_t src_tag, uint32_t dst_tag, uint64_t bits,
                           uint32_t line, uint32_t column, const char *file) {
    TcType source = type_from_tag(src_tag);
    TcType destination = type_from_tag(dst_tag);
    TcErrorKind trap = (TcErrorKind)0;
    uint64_t out = 0;
    int ok = tc_sem_cast(TC_RT_W, &source, &destination, bits, &out, &trap);
    return checked_result(ok, trap, out, line, column, file);
}

uint64_t tc_rt_cast_int(uint32_t src_tag, uint32_t dst_tag, uint64_t bits,
                         uint32_t line, uint32_t column, const char *file) {
    TcType source = type_from_tag(src_tag);
    TcType destination = type_from_tag(dst_tag);
    TcErrorKind trap = (TcErrorKind)0;
    uint64_t out = 0;
    int ok = tc_sem_cast_int(TC_RT_W, &source, &destination, bits, &out, &trap);
    return checked_result(ok, trap, out, line, column, file);
}

uint64_t tc_rt_cast_float32(uint32_t src_tag, uint32_t dst_tag, uint64_t bits,
                            uint32_t line, uint32_t column, const char *file) {
    TcType source = type_from_tag(src_tag);
    TcType destination = type_from_tag(dst_tag);
    TcErrorKind trap = (TcErrorKind)0;
    uint64_t out = 0;
    int ok = tc_sem_cast_float32(TC_RT_W, &source, &destination, bits, &out,
                                 &trap);
    return checked_result(ok, trap, out, line, column, file);
}

uint64_t tc_rt_cast_float64(uint32_t src_tag, uint32_t dst_tag, uint64_t bits,
                            uint32_t line, uint32_t column, const char *file) {
    return cast_value(src_tag, dst_tag, bits, line, column, file);
}

uint64_t tc_rt_cast_float32_to_float64(uint32_t src_tag, uint32_t dst_tag,
                                      uint64_t bits, uint32_t line,
                                      uint32_t column, const char *file) {
    return cast_value(src_tag, dst_tag, bits, line, column, file);
}

uint64_t tc_rt_cast_float64_to_float32(uint32_t src_tag, uint32_t dst_tag,
                                      uint64_t bits, uint32_t line,
                                      uint32_t column, const char *file) {
    return cast_value(src_tag, dst_tag, bits, line, column, file);
}

uint64_t tc_rt_trunc(uint32_t src_tag, uint32_t dst_tag, uint64_t bits) {
    TcType source = type_from_tag(src_tag);
    TcType destination = type_from_tag(dst_tag);
    uint64_t out = 0;
    if (!tc_sem_trunc(TC_RT_W, &source, &destination, bits, &out)) {
        tc_rt_trap((uint32_t)TC_EK_TRAP, 0, 0, "<runtime>");
    }
    return out;
}

uint64_t tc_rt_bitcast(uint32_t dst_tag, uint64_t bits) {
    TcType destination = type_from_tag(dst_tag);
    uint64_t out = 0;
    if (!tc_sem_bitcast(TC_RT_W, &destination, bits, &out)) {
        tc_rt_trap((uint32_t)TC_EK_TRAP, 0, 0, "<runtime>");
    }
    return out;
}

/* Compatibility for existing C interop fixtures. */
uint64_t tc_rt_float_binop(uint32_t op, uint32_t mode, uint32_t tag,
                           uint64_t a, uint64_t b, uint32_t line,
                           uint32_t column, const char *file) {
    return float_binop(op, mode, tag, a, b, line, column, file);
}

uint64_t tc_rt_float_compare(uint32_t op, uint32_t tag, uint64_t a,
                             uint64_t b) {
    return float_compare(op, tag, a, b);
}

uint64_t tc_rt_cast(uint32_t src_tag, uint32_t dst_tag, uint64_t bits,
                    uint32_t line, uint32_t column, const char *file) {
    return cast_value(src_tag, dst_tag, bits, line, column, file);
}
