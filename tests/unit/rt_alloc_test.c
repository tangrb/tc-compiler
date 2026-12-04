/* Private fixed-capacity runtime allocator alignment and boundary tests. */
#include <stdint.h>
#include <stdio.h>

#include "backend/common/rt_alloc.h"

static int failures;
static int checks;

#define CHECK(condition)                                                        \
    do {                                                                        \
        checks++;                                                               \
        if (!(condition)) {                                                     \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition);          \
            failures++;                                                         \
        }                                                                       \
    } while (0)

#define CHECK_EQ(actual, expected)                                               \
    do {                                                                       \
        checks++;                                                              \
        if ((actual) != (expected)) {                                           \
            printf("FAIL %s:%d: %s == %s (%zu != %zu)\n", __FILE__, __LINE__,   \
                   #actual, #expected, (size_t)(actual), (size_t)(expected));    \
            failures++;                                                        \
        }                                                                      \
    } while (0)

static int aligned16(const void *pointer) {
    return pointer != NULL && ((uintptr_t)pointer & 15u) == 0;
}

static void test_layout(void) {
#if UINTPTR_MAX == UINT32_MAX
    CHECK_EQ(sizeof(TcRtAllocBlock), 12);
    CHECK_EQ(TC_RT_ALLOC_HEADER_SIZE, 16);
#elif UINTPTR_MAX == UINT64_MAX
    CHECK_EQ(sizeof(TcRtAllocBlock), 24);
    CHECK_EQ(TC_RT_ALLOC_HEADER_SIZE, 32);
#else
#error Unsupported pointer width for runtime allocator layout test
#endif
    CHECK_EQ(TC_RT_ALLOC_HEADER_SIZE % TC_RT_ALLOC_ALIGNMENT, 0);
}

static void test_invalid_arenas(void) {
    _Alignas(16) unsigned char arena[65536];
    _Alignas(16) unsigned char unaligned[65536 + 16u];
    TcRtAllocBlock *head = NULL;
    CHECK(tc_rt_arena_allocator(NULL, sizeof(arena), &head) == NULL);
    CHECK(tc_rt_arena_allocator(arena, sizeof(arena), NULL) == NULL);
    CHECK(tc_rt_arena_allocator(unaligned + 1u, sizeof(arena), &head) == NULL);
    CHECK(tc_rt_arena_allocator(arena, TC_RT_ALLOC_HEADER_SIZE - 1u,
                                &head) == NULL);
}

static void test_alignment_split_reuse_and_realloc(void) {
    _Alignas(16) unsigned char arena[65536];
    TcRtAllocBlock *head = NULL;
    const TcAllocator *allocator = tc_rt_arena_allocator(arena, sizeof(arena),
                                                          &head);
    unsigned char *first;
    unsigned char *second;
    unsigned char *reused;
    unsigned char *moved;
    size_t i;
    CHECK(allocator != NULL);
    if (allocator == NULL) {
        return;
    }
    first = allocator->alloc(allocator->ctx, 1u);
    second = allocator->alloc(allocator->ctx, 64u);
    CHECK(aligned16(first));
    CHECK(aligned16(second));
    CHECK(first != NULL && second != NULL && first != second);
    if (first != NULL) {
        for (i = 0; i < 16u; i++) {
            first[i] = (unsigned char)(i + 1u);
        }
    }
    allocator->free(allocator->ctx, second);
    moved = allocator->realloc(allocator->ctx, first, 32u);
    CHECK(aligned16(moved));
    CHECK(moved == second);
    if (moved != NULL) {
        for (i = 0; i < 16u; i++) {
            CHECK(moved[i] == (unsigned char)(i + 1u));
        }
    }
    allocator->free(allocator->ctx, moved);
    reused = allocator->alloc(allocator->ctx, 16u);
    CHECK(aligned16(reused));
    CHECK(reused == first || reused == moved);
    allocator->free(allocator->ctx, reused);
}

static void test_realloc_paths(void) {
    _Alignas(16) unsigned char arena[65536];
    TcRtAllocBlock *head = NULL;
    const TcAllocator *allocator = tc_rt_arena_allocator(arena, sizeof(arena),
                                                          &head);
    unsigned char *pointer;
    unsigned char *original;
    unsigned char *fresh;
    size_t i;
    CHECK(allocator != NULL);
    if (allocator == NULL) {
        return;
    }
    fresh = allocator->realloc(allocator->ctx, NULL, 32u);
    CHECK(aligned16(fresh));
    allocator->free(allocator->ctx, fresh);

    pointer = allocator->alloc(allocator->ctx, 64u);
    CHECK(aligned16(pointer));
    if (pointer != NULL) {
        for (i = 0; i < 64u; i++) {
            pointer[i] = (unsigned char)(i + 1u);
        }
        pointer = allocator->realloc(allocator->ctx, pointer, 16u);
        CHECK(aligned16(pointer));
        if (pointer != NULL) {
            for (i = 0; i < 16u; i++) {
                CHECK(pointer[i] == (unsigned char)(i + 1u));
            }
        }
        original = pointer;
        pointer = allocator->realloc(allocator->ctx, pointer, sizeof(arena) + 1u);
        CHECK(pointer == NULL);
        CHECK(original[0] == 1u);
        allocator->free(allocator->ctx, original);
    }

    pointer = allocator->alloc(allocator->ctx, 16u);
    CHECK(aligned16(pointer));
    if (pointer != NULL) {
        pointer[0] = 73u;
    }
    CHECK(allocator->realloc(allocator->ctx, pointer, 0u) == NULL);
    fresh = allocator->alloc(allocator->ctx, 16u);
    CHECK(aligned16(fresh));
    CHECK(fresh == pointer);
    allocator->free(allocator->ctx, fresh);
}

static void test_capacity_and_overflow(void) {
    _Alignas(16) unsigned char exact[TC_RT_ALLOC_HEADER_SIZE + 16u];
    _Alignas(16) unsigned char arena[65536];
    TcRtAllocBlock *exact_head = NULL;
    TcRtAllocBlock *head = NULL;
    const TcAllocator *exact_allocator = tc_rt_arena_allocator(
        exact, sizeof(exact), &exact_head);
    const TcAllocator *allocator = tc_rt_arena_allocator(arena, sizeof(arena),
                                                          &head);
    void *pointer;
    CHECK(exact_allocator != NULL && allocator != NULL);
    if (exact_allocator == NULL || allocator == NULL) {
        return;
    }
    pointer = exact_allocator->alloc(exact_allocator->ctx, 16u);
    CHECK(aligned16(pointer));
    CHECK(exact_allocator->alloc(exact_allocator->ctx, 1u) == NULL);
    exact_allocator->free(exact_allocator->ctx, pointer);
    pointer = allocator->alloc(allocator->ctx, 0u);
    CHECK(aligned16(pointer));
    allocator->free(allocator->ctx, pointer);
    CHECK(allocator->alloc(allocator->ctx, SIZE_MAX) == NULL);
    CHECK(allocator->alloc(allocator->ctx, sizeof(arena)) == NULL);
}

int main(void) {
    test_layout();
    test_invalid_arenas();
    test_alignment_split_reuse_and_realloc();
    test_realloc_paths();
    test_capacity_and_overflow();
    if (failures != 0) {
        printf("runtime.allocator: %d failure(s), %d checks\n", failures, checks);
        return 1;
    }
    printf("runtime.allocator: %d checks passed\n", checks);
    return 0;
}
