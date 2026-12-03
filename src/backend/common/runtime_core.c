#include "backend/common/runtime_internal.h"
#include "diagnostic/codes.h"

/* Abstract call depth (standard §1.2/design §10.3).  Defined in .bss so the
 * loader zero-initializes it. */
unsigned long __tc_call_depth = 0;

/* ------------------------------------------------------------------------- */
/* Trap and exit.                                                            */
/* ------------------------------------------------------------------------- */

static const char *tc_rt_trap_error_symbol(unsigned code) {
    switch ((TcDiagCode)code) {
    case TC_RE_INTEGER_OVERFLOW: return "TC_RE_INTEGER_OVERFLOW";
    case TC_RE_DIV_ZERO: return "TC_RE_DIV_ZERO";
    case TC_RE_NEGATIVE_SHIFT: return "TC_RE_NEGATIVE_SHIFT";
    case TC_RE_FLOAT_OVERFLOW: return "TC_RE_FLOAT_OVERFLOW";
    case TC_RE_FLOAT_UNDERFLOW: return "TC_RE_FLOAT_UNDERFLOW";
    case TC_RE_FLOAT_INVALID: return "TC_RE_FLOAT_INVALID";
    case TC_RE_CAST_OVERFLOW: return "TC_RE_CAST_OVERFLOW";
    case TC_RE_NULL_POINTER: return "TC_RE_NULL_POINTER";
    case TC_RE_PTRDIFF_OVERFLOW: return "TC_RE_PTRDIFF_OVERFLOW";
    case TC_RE_WRITE_PROTECTED: return "TC_RE_WRITE_PROTECTED";
    case TC_RE_ADDR_UNAVAILABLE: return "TC_RE_ADDR_UNAVAILABLE";
    case TC_RE_STACK_OVERFLOW: return "TC_RE_STACK_OVERFLOW";
    case TC_RE_NULL_FUNCTION_POINTER: return "TC_RE_NULL_FUNCTION_POINTER";
    case TC_RE_IO: return "TC_RE_IO";
    case TC_RE_TRAP: return "TC_RE_TRAP";
    default: return "TC_RE_TRAP";
    }
}

static size_t record_append(char *buffer, size_t capacity, size_t length,
                            const char *text) {
    while (text != NULL && *text != '\0' && length < capacity) {
        buffer[length++] = *text++;
    }
    return length;
}

static size_t record_append_u64(char *buffer, size_t capacity, size_t length,
                                uint64_t value) {
    char digits[24];
    size_t count = 0;
    if (value == 0) {
        return record_append(buffer, capacity, length, "0");
    }
    while (value != 0 && count < sizeof(digits)) {
        digits[count++] = (char)('0' + (value % 10u));
        value /= 10u;
    }
    while (count > 0 && length < capacity) {
        buffer[length++] = digits[--count];
    }
    return length;
}

static void record_emit(char *buffer, size_t length) {
    if (length > 0) {
        tc_rt_platform_record(buffer, length);
    }
}

_Noreturn void tc_rt_runtime_exit(uint32_t status) {
    char buffer[64];
    size_t length = 0;
    length = record_append(buffer, sizeof(buffer), length, "TC-EXIT ");
    length = record_append_u64(buffer, sizeof(buffer), length, status);
    length = record_append(buffer, sizeof(buffer), length, " none\n");
    record_emit(buffer, length);
    tc_rt_platform_exit(status);
}

/* Emitted once per process; a static buffer avoids charging the target stack
 * budget while the trap is being reported. */
static __attribute__((section(".bss.tc_rt_trap_record")))
    char tc_rt_trap_record[TC_RT_RECORD_BUFFER_SIZE];

_Noreturn void tc_rt_internal_error(const char *message) {
    char buffer[TC_RT_RECORD_BUFFER_SIZE];
    size_t length = 0;
    length = record_append(buffer, sizeof(buffer), length, "TC-INTERNAL ");
    length = record_append(buffer, sizeof(buffer), length,
                           message != NULL ? message : "runtime contract violation");
    length = record_append(buffer, sizeof(buffer), length, "\n");
    record_emit(buffer, length);
    tc_rt_platform_exit(71);
}

_Noreturn void tc_rt_trap(uint32_t code, uint32_t line,
                          uint32_t column, const char *file) {
    char *buffer = tc_rt_trap_record;
    const size_t capacity = sizeof(tc_rt_trap_record);
    uint32_t profile_status = (uint32_t)__tc_rt_trap_status;
    size_t length = 0;
    length = record_append(buffer, capacity, length, "error[RT]: ");
    length = record_append(buffer, capacity, length,
                           tc_rt_trap_error_symbol((unsigned)code));
    length = record_append(buffer, capacity, length, " at ");
    length = record_append(buffer, capacity, length,
                           file != NULL ? file : "<source>");
    length = record_append(buffer, capacity, length, ":");
    length = record_append_u64(buffer, capacity, length, line);
    length = record_append(buffer, capacity, length, ":");
    length = record_append_u64(buffer, capacity, length, column);
    length = record_append(buffer, capacity, length, "\n");
    length = record_append(buffer, capacity, length, "TC-EXIT ");
    length = record_append_u64(buffer, capacity, length, profile_status);
    length = record_append(buffer, capacity, length, " ");
    length = record_append(buffer, capacity, length,
                           tc_rt_trap_error_symbol((unsigned)code));
    length = record_append(buffer, capacity, length, "\n");
    record_emit(buffer, length);
    tc_rt_platform_exit(profile_status);
}

