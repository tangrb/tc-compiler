#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "frontend/input.h"
#include "frontend/num.h"
#include "runtime/input.h"
#include "runtime/rt_config.h"
#include "runtime/semantics.h"

#define CHECK(condition)                                                       \
    do {                                                                       \
        checks++;                                                              \
        if (!(condition)) {                                                    \
            fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #condition);    \
            return 1;                                                          \
        }                                                                      \
    } while (0)

static int same_float32_binop(TcOpcode op, TcOpMode mode, uint64_t a, uint64_t b) {
    TcType type = {0};
    TcErrorKind generic_trap = 0;
    TcErrorKind typed_trap = 0;
    uint64_t generic = 0;
    uint64_t typed = 0;
    int generic_ok;
    int typed_ok;
    type.tag = TC_TY_F32;
    generic_ok = tc_sem_float_binop(64u, &type, op, mode, a, b, &generic,
                                    &generic_trap);
    typed_ok = tc_sem_float32_binop(64u, &type, op, mode, a, b, &typed,
                                    &typed_trap);
    return generic_ok == typed_ok && generic_trap == typed_trap &&
           generic == typed;
}

static int same_float32_compare(TcOpcode op, uint64_t a, uint64_t b) {
    TcType type = {0};
    uint64_t generic = 0;
    uint64_t typed = 0;
    int generic_ok;
    int typed_ok;
    type.tag = TC_TY_F32;
    generic_ok = tc_sem_compare(64u, &type, op, a, b, &generic);
    typed_ok = tc_sem_compare_float32(64u, &type, op, a, b, &typed);
    return generic_ok == typed_ok && generic == typed;
}

static int same_float32_cast(const TcType *source, const TcType *destination,
                             uint64_t bits) {
    TcErrorKind generic_trap = 0;
    TcErrorKind typed_trap = 0;
    uint64_t generic = 0;
    uint64_t typed = 0;
    int generic_ok = tc_sem_cast(64u, source, destination, bits, &generic,
                                 &generic_trap);
    int typed_ok = tc_sem_cast_float32(64u, source, destination, bits, &typed,
                                       &typed_trap);
    return generic_ok == typed_ok && generic_trap == typed_trap &&
           generic == typed;
}

typedef struct {
    const char *data;
    size_t size;
    size_t pos;
} TestSource;

static int source_read(void *ctx, uint8_t *buffer, size_t capacity,
                       size_t *count, TcIoStatus *status) {
    TestSource *source = (TestSource *)ctx;
    size_t remaining = source->size - source->pos;
    size_t take = remaining < capacity ? remaining : capacity;
    memcpy(buffer, source->data + source->pos, take);
    source->pos += take;
    *count = take;
    *status = take == 0 ? TC_IO_EOF : TC_IO_OK;
    return 0;
}

typedef struct {
    size_t limit;
    size_t calls;
} FailingAlloc;

static void *failing_alloc(void *ctx, size_t size) {
    FailingAlloc *alloc = (FailingAlloc *)ctx;
    alloc->calls++;
    return size <= alloc->limit ? malloc(size) : NULL;
}

static void *failing_realloc(void *ctx, void *ptr, size_t size) {
    FailingAlloc *alloc = (FailingAlloc *)ctx;
    alloc->calls++;
    if (size > alloc->limit) {
        return NULL;
    }
    return realloc(ptr, size);
}

static void failing_free(void *ctx, void *ptr) {
    (void)ctx;
    free(ptr);
}

static const TcAllocator failing_allocator = {
    failing_alloc, failing_realloc, failing_free, NULL
};

int main(void) {
    static const uint64_t values[] = {
        0, UINT64_C(0x80000000), UINT64_C(0x3f800000),
        UINT64_C(0xbf800000), UINT64_C(0x7f800000),
        UINT64_C(0x7fc00000), UINT64_C(1)
    };
    static const TcOpcode ops[] = {TC_ADD, TC_SUB, TC_MUL, TC_DIV, TC_MOD};
    static const TcOpcode compares[] = {TC_EQ, TC_NE, TC_LT, TC_LE, TC_GT, TC_GE};
    TcType f32 = {0};
    TcType i32 = {0};
    TcType boolean = {0};
    TestSource source = {"41 1.5 -2.25\n", sizeof("41 1.5 -2.25\n") - 1u, 0};
    TcIoSrc io = {source_read, &source};
    TcInput input;
    uint64_t bits = 0;
    size_t i;
    size_t j;
    int checks = 0;

    f32.tag = TC_TY_F32;
    i32.tag = TC_TY_I32;
    boolean.tag = TC_TY_BOOL;
    for (i = 0; i < sizeof(values) / sizeof(values[0]); i++) {
        for (j = 0; j < sizeof(ops) / sizeof(ops[0]); j++) {
            CHECK(same_float32_binop(ops[j], TC_IEEE, values[i],
                                     values[(i + 1u) % 7u]));
            CHECK(same_float32_binop(ops[j], TC_STRICT, values[i],
                                     values[(i + 2u) % 7u]));
        }
        for (j = 0; j < sizeof(compares) / sizeof(compares[0]); j++) {
            CHECK(same_float32_compare(compares[j], values[i],
                                       values[(i + 3u) % 7u]));
        }
    }
    CHECK(same_float32_cast(&i32, &f32, UINT64_C(0xffffffff)));
    CHECK(same_float32_cast(&f32, &i32, UINT64_C(0xbf800000)));
    CHECK(same_float32_cast(&f32, &boolean, UINT64_C(0x80000000)));
    CHECK(same_float32_cast(&boolean, &f32, 1));

    tc_input_init(&input, &io, NULL);
    CHECK(tc_input_read_scalar(&input, 64u, &i32, &bits) == TC_INPUT_OK);
    CHECK(bits == 41u);
    CHECK(tc_input_read_scalar(&input, 64u, &f32, &bits) == TC_INPUT_OK);
    CHECK(bits == UINT64_C(0x3fc00000));
    CHECK(tc_input_read_scalar(&input, 64u, &f32, &bits) == TC_INPUT_OK);
    CHECK(bits == UINT64_C(0xc0100000));
    tc_input_destroy(&input);

    {
        char token_data[TC_INPUT_TOKEN_CAP];
        FailingAlloc failing = {0, 0};
        TcAllocator allocator = failing_allocator;
        TestSource token_source = {token_data, sizeof(token_data), 0};
        TcIoSrc token_io = {source_read, &token_source};
        TcArena arena;
        TcFloatRange range;
        uint64_t converted = 0;
        memset(token_data, '1', sizeof(token_data));
        token_data[sizeof(token_data) - 1u] = ' ';
        CHECK(tc_input_init_with_allocator(NULL, &token_io, NULL) ==
              TC_RT_INVALID_ARGUMENT);
        CHECK(tc_input_init_with_allocator(&input, NULL, NULL) ==
              TC_RT_INVALID_ARGUMENT);
        CHECK(tc_input_init_with_allocator(&input, &token_io, NULL) ==
              TC_RT_INVALID_ARGUMENT);
        allocator.ctx = &failing;
        CHECK(tc_input_init_with_allocator(&input, &token_io, &allocator) ==
              TC_RT_OOM);
        CHECK(failing.calls == 1u);
        failing.limit = SIZE_MAX;
        CHECK(tc_input_init_with_allocator(&input, &token_io, &allocator) ==
              TC_RT_OK);
        CHECK(tc_input_read_token(&input) == TC_INPUT_OK);
        CHECK(input.token_len == (TC_INPUT_TOKEN_CAP - 1u));
        CHECK(input.token_cap == TC_INPUT_TOKEN_CAP);
        CHECK(tc_input_restart(&input) == 0);
        CHECK(tc_input_read_token(&input) == TC_INPUT_OK);
        tc_input_destroy(&input);
        CHECK(tc_arena_init_with_allocator(&arena, NULL) ==
              TC_RT_INVALID_ARGUMENT);
        CHECK(tc_arena_init_with_allocator(&arena, &allocator) == TC_RT_OK);
        CHECK(tc_arena_alloc(&arena, 32u) != NULL);
        tc_arena_destroy(&arena);
        CHECK(tc_decimal_to_float_with_allocator(
                  "15", 2u, -1, 0, 32u, &allocator, &converted, &range) ==
              TC_RT_OK);
        CHECK(range == TC_FLOAT_OK && converted == UINT64_C(0x3fc00000));
        CHECK(tc_decimal_to_float_with_allocator(
                  "1x", 2u, 0, 0, 32u, &allocator, &converted, &range) ==
              TC_RT_INVALID_ARGUMENT);
        CHECK(tc_decimal_to_float_with_allocator(
                  "1", 1u, 0, 0, 31u, &allocator, &converted, &range) ==
              TC_RT_INVALID_ARGUMENT);
        CHECK(tc_decimal_to_float_with_allocator(
                  "1", TC_FRONTEND_MAX_TOKEN_BYTES + 1u, 0, 0, 32u,
                  &allocator, &converted, &range) == TC_RT_INVALID_ARGUMENT);
        failing.limit = 0;
        CHECK(tc_decimal_to_float_with_allocator(
                  "15", 2u, -1, 0, 32u, &allocator, &converted, &range) ==
              TC_RT_OOM);
    }
    CHECK(TC_RT_MAX_FRAMES == TC_RT_DEPTH_D + 1u);
    CHECK(TC_RT_INT_ARENA_SIZE == 65536u);
    CHECK(TC_RT_FLOAT_ARENA_SIZE == 393216u);
    CHECK(TC_INPUT_TOKEN_CAP == 16385u);
    CHECK(TC_INPUT_REPLAY_CAP == 16640u);
    printf("runtime.unit: %d checks\n", checks);
    return 0;
}
