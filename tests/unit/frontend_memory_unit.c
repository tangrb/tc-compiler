#define _POSIX_C_SOURCE 200809L

#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

#include "frontend/parse.h"
#include "frontend/sem_internal.h"
#include "frontend/string_pool.h"
#include "frontend/vec.h"

static int failures;
static size_t checks;

#define CHECK(condition)                                                       \
    do {                                                                       \
        checks++;                                                              \
        if (!(condition)) {                                                    \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition);         \
            failures++;                                                        \
        }                                                                      \
    } while (0)

typedef struct {
    TcAllocator allocator;
    size_t calls;
    size_t fail_at;
    size_t live;
} FaultAllocator;

typedef struct {
    TcAllocator allocator;
    size_t live;
} PoisonAllocator;

typedef union {
    max_align_t alignment;
    size_t size;
} PoisonHeader;

typedef struct {
    TcAllocator allocator;
    size_t live_bytes;
    size_t peak_bytes;
} TrackingAllocator;

typedef union {
    max_align_t alignment;
    size_t size;
} TrackingHeader;

static void *tracking_alloc(void *ctx, size_t size) {
    TrackingAllocator *allocator = (TrackingAllocator *)ctx;
    TrackingHeader *memory = (TrackingHeader *)malloc(sizeof(*memory) + size);
    if (memory == NULL) {
        return NULL;
    }
    memory->size = size;
    allocator->live_bytes += size;
    if (allocator->live_bytes > allocator->peak_bytes) {
        allocator->peak_bytes = allocator->live_bytes;
    }
    return memory + 1;
}

static void *tracking_realloc(void *ctx, void *ptr, size_t size) {
    TrackingAllocator *allocator = (TrackingAllocator *)ctx;
    TrackingHeader *memory;
    if (ptr == NULL) {
        return tracking_alloc(ctx, size);
    }
    memory = (TrackingHeader *)ptr - 1;
    if (size > SIZE_MAX - sizeof(*memory)) {
        return NULL;
    }
    allocator->live_bytes -= memory->size;
    memory = (TrackingHeader *)realloc(memory, sizeof(*memory) + size);
    if (memory == NULL) {
        allocator->live_bytes += ((TrackingHeader *)ptr - 1)->size;
        return NULL;
    }
    memory->size = size;
    allocator->live_bytes += size;
    if (allocator->live_bytes > allocator->peak_bytes) {
        allocator->peak_bytes = allocator->live_bytes;
    }
    return memory + 1;
}

static void tracking_free(void *ctx, void *ptr) {
    TrackingAllocator *allocator = (TrackingAllocator *)ctx;
    if (ptr != NULL) {
        TrackingHeader *memory = (TrackingHeader *)ptr - 1;
        allocator->live_bytes -= memory->size;
        free(memory);
    }
}

static void init_tracking(TrackingAllocator *allocator) {
    memset(allocator, 0, sizeof(*allocator));
    allocator->allocator.alloc = tracking_alloc;
    allocator->allocator.realloc = tracking_realloc;
    allocator->allocator.free = tracking_free;
    allocator->allocator.ctx = allocator;
}

static void *poison_alloc(void *ctx, size_t size) {
    PoisonAllocator *allocator = (PoisonAllocator *)ctx;
    PoisonHeader *memory = (PoisonHeader *)malloc(sizeof(*memory) + size);
    if (memory == NULL) {
        return NULL;
    }
    memory->size = size;
    allocator->live++;
    return memory + 1;
}

static void *poison_realloc(void *ctx, void *ptr, size_t size) {
    PoisonAllocator *allocator = (PoisonAllocator *)ctx;
    PoisonHeader *memory;
    if (ptr == NULL) {
        return poison_alloc(ctx, size);
    }
    memory = (PoisonHeader *)ptr - 1;
    memory = (PoisonHeader *)realloc(memory, sizeof(*memory) + size);
    if (memory == NULL) {
        return NULL;
    }
    memory->size = size;
    (void)allocator;
    return memory + 1;
}

static void poison_free(void *ctx, void *ptr) {
    PoisonAllocator *allocator = (PoisonAllocator *)ctx;
    if (ptr != NULL) {
        PoisonHeader *memory = (PoisonHeader *)ptr - 1;
        memset(memory, 0xa5, sizeof(*memory) + memory->size);
        free(memory);
        allocator->live = allocator->live == 0 ? SIZE_MAX : allocator->live - 1u;
    }
}

static int should_fail(FaultAllocator *allocator) {
    size_t call = allocator->calls++;
    return call == allocator->fail_at;
}

static void *fault_alloc(void *ctx, size_t size) {
    FaultAllocator *allocator = (FaultAllocator *)ctx;
    void *memory;
    if (should_fail(allocator)) {
        return NULL;
    }
    memory = malloc(size);
    if (memory != NULL) {
        allocator->live++;
    }
    return memory;
}

static void *fault_realloc(void *ctx, void *ptr, size_t size) {
    FaultAllocator *allocator = (FaultAllocator *)ctx;
    void *memory;
    if (should_fail(allocator)) {
        return NULL;
    }
    memory = realloc(ptr, size);
    if (memory != NULL && ptr == NULL) {
        allocator->live++;
    }
    return memory;
}

static void fault_free(void *ctx, void *ptr) {
    FaultAllocator *allocator = (FaultAllocator *)ctx;
    if (ptr != NULL) {
        allocator->live = allocator->live == 0 ? SIZE_MAX : allocator->live - 1u;
    }
    free(ptr);
}

static void init_fault(FaultAllocator *allocator) {
    memset(allocator, 0, sizeof(*allocator));
    allocator->allocator.alloc = fault_alloc;
    allocator->allocator.realloc = fault_realloc;
    allocator->allocator.free = fault_free;
    allocator->allocator.ctx = allocator;
    allocator->fail_at = SIZE_MAX;
}

static void test_arena_marks(void) {
    FaultAllocator allocator;
    TcArena arena;
    TcArena other;
    TcArena stale_arena;
    TcArenaMark empty;
    TcArenaMark outer;
    TcArenaMark inner;
    TcArenaMark stale_mark;
    TcArenaMark fresh_mark;
    TcArenaMark tampered;
    void *retained;
    void *after_mark;
    void *reused;
    size_t total;

    init_fault(&allocator);
    CHECK(tc_arena_init_with_allocator(&arena, &allocator.allocator) == TC_RT_OK);
    CHECK(tc_arena_init_with_allocator(&other, &allocator.allocator) == TC_RT_OK);
    CHECK(tc_arena_init_with_allocator(&stale_arena, &allocator.allocator) == TC_RT_OK);
    CHECK(tc_arena_mark(&stale_arena, &stale_mark) == TC_RT_OK);
    tc_arena_destroy(&stale_arena);
    CHECK(tc_arena_init_with_allocator(&stale_arena, &allocator.allocator) == TC_RT_OK);
    CHECK(tc_arena_mark(&stale_arena, &fresh_mark) == TC_RT_OK);
    CHECK(tc_arena_release(&stale_arena, &stale_mark) == TC_RT_INVALID_ARGUMENT);
    CHECK(tc_arena_release(&stale_arena, &fresh_mark) == TC_RT_OK);
    tc_arena_destroy(&stale_arena);
    CHECK(tc_arena_mark(&arena, &empty) == TC_RT_OK);
    CHECK(tc_arena_release(&arena, &empty) == TC_RT_OK);
    CHECK(tc_arena_release(&arena, &empty) == TC_RT_INVALID_ARGUMENT);

    retained = tc_arena_alloc(&arena, 17u);
    CHECK(retained != NULL);
    CHECK(tc_arena_mark(&arena, &outer) == TC_RT_OK);
    after_mark = tc_arena_alloc(&arena, 5000u);
    CHECK(after_mark != NULL);
    CHECK(tc_arena_mark(&arena, &inner) == TC_RT_OK);
    CHECK(tc_arena_alloc(&arena, 70000u) != NULL);
    CHECK(tc_arena_alloc(&arena, 70000u) != NULL);
    total = arena.total;
    CHECK(tc_arena_release(&other, &inner) == TC_RT_INVALID_ARGUMENT);
    CHECK(tc_arena_release(&arena, &outer) == TC_RT_INVALID_ARGUMENT);
    CHECK(arena.total == total);
    tampered = inner;
    tampered.used = 0u;
    CHECK(tc_arena_release(&arena, &tampered) == TC_RT_INVALID_ARGUMENT);
    CHECK(arena.total == total);
    CHECK(tc_arena_release(&arena, &inner) == TC_RT_OK);
    CHECK(tc_arena_release(&arena, &inner) == TC_RT_INVALID_ARGUMENT);
    CHECK(tc_arena_release(&arena, &outer) == TC_RT_OK);
    CHECK(arena.total == total);
    CHECK(tc_arena_contains(&arena, retained));
    reused = tc_arena_alloc(&arena, 5000u);
    CHECK(reused == after_mark);

    CHECK(tc_arena_mark(&arena, &outer) == TC_RT_OK);
    tc_arena_destroy(&arena);
    CHECK(tc_arena_init_with_allocator(&arena, &allocator.allocator) == TC_RT_OK);
    CHECK(tc_arena_release(&arena, &outer) == TC_RT_INVALID_ARGUMENT);

    allocator.fail_at = allocator.calls;
    CHECK(tc_arena_mark(&arena, &outer) == TC_RT_OOM);
    CHECK(arena.nmarks == 0u);
    allocator.fail_at = SIZE_MAX;
    CHECK(tc_arena_mark(&arena, &outer) == TC_RT_OK);
    CHECK(tc_arena_release(&arena, &outer) == TC_RT_OK);
    tc_arena_destroy(&arena);
    tc_arena_destroy(&other);
    CHECK(allocator.live == 0u);
}

static void test_arena_mark_preserves_older_blocks(void) {
    FaultAllocator allocator;
    TcArena arena;
    TcArenaMark mark;
    void *older;
    void *marked;
    void *newer;

    init_fault(&allocator);
    CHECK(tc_arena_init_with_allocator(&arena, &allocator.allocator) == TC_RT_OK);
    older = tc_arena_alloc(&arena, 70000u);
    marked = tc_arena_alloc(&arena, 70000u);
    CHECK(older != NULL && marked != NULL);
    CHECK(tc_arena_mark(&arena, &mark) == TC_RT_OK);
    newer = tc_arena_alloc(&arena, 70000u);
    CHECK(newer != NULL);
    CHECK(tc_arena_release(&arena, &mark) == TC_RT_OK);
    CHECK(tc_arena_contains(&arena, older));
    CHECK(tc_arena_contains(&arena, marked));
    CHECK(!tc_arena_contains(&arena, newer));
    tc_arena_destroy(&arena);
    CHECK(allocator.live == 0u);
}

static void test_arena_nested_marks_across_blocks(void) {
    FaultAllocator allocator;
    TcArena arena;
    TcArenaMark outer;
    TcArenaMark inner;
    void *older;
    void *middle;
    void *newer;

    init_fault(&allocator);
    CHECK(tc_arena_init_with_allocator(&arena, &allocator.allocator) == TC_RT_OK);
    older = tc_arena_alloc(&arena, 70000u);
    CHECK(older != NULL);
    CHECK(tc_arena_mark(&arena, &outer) == TC_RT_OK);
    middle = tc_arena_alloc(&arena, 70000u);
    CHECK(middle != NULL);
    CHECK(tc_arena_mark(&arena, &inner) == TC_RT_OK);
    newer = tc_arena_alloc(&arena, 70000u);
    CHECK(newer != NULL);
    CHECK(tc_arena_release(&arena, &inner) == TC_RT_OK);
    CHECK(tc_arena_contains(&arena, older));
    CHECK(tc_arena_contains(&arena, middle));
    CHECK(!tc_arena_contains(&arena, newer));
    CHECK(tc_arena_release(&arena, &outer) == TC_RT_OK);
    CHECK(tc_arena_contains(&arena, older));
    CHECK(!tc_arena_contains(&arena, middle));
    CHECK(!tc_arena_contains(&arena, newer));
    tc_arena_destroy(&arena);
    CHECK(allocator.live == 0u);
}

TC_SMALL_VEC_TYPE(IntSmallVec, int);

static void test_small_vec(void) {
    FaultAllocator allocator;
    TcArena arena;
    TcArena destination;
    IntSmallVec values;
    int value;
    size_t i;
    init_fault(&allocator);
    tc_arena_init_with_allocator(&arena, &allocator.allocator);
    tc_arena_init_with_allocator(&destination, &allocator.allocator);
    CHECK(tc_small_vec_init(&values.vec, sizeof(int),
                            (unsigned char *)values.inline_storage, 4) == 0);
    values.vec.arena = &arena;
    for (i = 0; i < 5u; i++) {
        value = (int)i;
        CHECK(tc_small_vec_push(&values.vec, &value, TC_SMALL_VEC_PARSE_ARGS) == 0);
    }
    CHECK(values.vec.count == 5u);
    CHECK(values.vec.items != values.inline_storage);
    CHECK(allocator.live == 1u);
    value = 99;
    CHECK(tc_small_vec_push(&values.vec, &value, TC_SMALL_VEC_PARSE_ARGS) == 0);
    for (i = 0; i < 6u; i++) {
        int *item = (int *)values.vec.items + i;
        CHECK(*item == (i == 5u ? 99 : (int)i));
    }
    allocator.fail_at = allocator.calls;
    CHECK(tc_small_vec_compact(&values.vec, &destination) == NULL);
    CHECK(values.vec.count == 6u);
    CHECK(values.vec.capacity == 8u);
    allocator.fail_at = SIZE_MAX;
    {
        int *exact = (int *)tc_small_vec_compact(&values.vec, &destination);
        CHECK(exact != NULL);
        if (exact != NULL) {
            for (i = 0; i < 6u; i++) {
                CHECK(exact[i] == (i == 5u ? 99 : (int)i));
            }
        }
    }
    tc_arena_destroy(&arena);
    tc_arena_destroy(&destination);
    CHECK(allocator.live == 0u);
}

typedef struct {
    unsigned char bytes[64];
} ChunkItem;

static void test_chunk_vec(void) {
    FaultAllocator allocator;
    TcArena scratch;
    TcArena retained;
    TcChunkVec vec;
    ChunkItem item;
    ChunkItem *first;
    size_t i;
    init_fault(&allocator);
    tc_arena_init_with_allocator(&scratch, &allocator.allocator);
    tc_arena_init_with_allocator(&retained, &allocator.allocator);
    CHECK(tc_chunk_vec_init(&vec, &scratch, sizeof(item)) == 0);
    memset(&item, 0, sizeof(item));
    for (i = 0; i < 257u; i++) {
        item.bytes[0] = (unsigned char)i;
        CHECK(tc_chunk_vec_push(&vec, &item, TC_CHUNK_VEC_PARSE_OTHER) == 0);
    }
    CHECK(vec.count == 257u);
    CHECK(vec.nchunks == 2u);
    first = (ChunkItem *)tc_chunk_vec_at(&vec, 0);
    CHECK(first != NULL);
    for (i = 1; i < 257u; i++) {
        ChunkItem *current = (ChunkItem *)tc_chunk_vec_at(&vec, i);
        CHECK(current != NULL);
        if (current != NULL) {
            CHECK(current->bytes[0] == (unsigned char)i);
        }
    }
    CHECK(tc_chunk_vec_at(&vec, 0) == first);
    allocator.fail_at = allocator.calls;
    CHECK(tc_chunk_vec_compact(&vec, &retained) == NULL);
    CHECK(vec.count == 257u);
    allocator.fail_at = SIZE_MAX;
    {
        ChunkItem *exact = (ChunkItem *)tc_chunk_vec_compact(&vec, &retained);
        CHECK(exact != NULL);
        if (exact != NULL) {
            for (i = 0; i < 257u; i++) {
                CHECK(exact[i].bytes[0] == (unsigned char)i);
            }
        }
    }
    tc_arena_destroy(&retained);
    tc_arena_destroy(&scratch);
    CHECK(allocator.live == 0u);
}

typedef struct {
    unsigned char bytes[256];
} LargeChunkItem;

static void test_chunk_vec_exact_compact(void) {
    TcArena scratch;
    TcArena retained;
    TcChunkVec vec;
    LargeChunkItem item;
    size_t i;
    tc_arena_init(&scratch, NULL);
    tc_arena_init(&retained, NULL);
    CHECK(tc_chunk_vec_init(&vec, &scratch, sizeof(item)) == 0);
    memset(&item, 0, sizeof(item));
    for (i = 0; i < 257u; i++) {
        item.bytes[0] = (unsigned char)i;
        CHECK(tc_chunk_vec_push(&vec, &item, TC_CHUNK_VEC_PARSE_OTHER) == 0);
    }
    CHECK(tc_chunk_vec_compact(&vec, &retained) != NULL);
    CHECK(retained.total == 257u * sizeof(item));
    tc_arena_destroy(&retained);
    tc_arena_destroy(&scratch);
}

static void test_chunk_vec_inline_spill(void) {
    FaultAllocator allocator;
    TcArena arena;
    TcChunkVec vec;
    void *inline_chunks[1];
    union {
        max_align_t alignment;
        unsigned char bytes[64];
    } inline_storage;
    int value;
    size_t i;
    init_fault(&allocator);
    tc_arena_init_with_allocator(&arena, &allocator.allocator);
    CHECK(tc_chunk_vec_init_inline(&vec, &arena, sizeof(int), inline_chunks,
                                   inline_storage.bytes, 16u) == 0);
    for (i = 0; i < 20u; i++) {
        value = (int)i;
        CHECK(tc_chunk_vec_push(&vec, &value, TC_CHUNK_VEC_PARSE_OTHER) == 0);
    }
    CHECK(vec.count == 20u && vec.inline_storage == NULL);
    for (i = 0; i < 20u; i++) {
        int *item = (int *)tc_chunk_vec_at(&vec, i);
        CHECK(item != NULL && *item == (int)i);
    }
    tc_arena_destroy(&arena);
    CHECK(allocator.live == 0u);
}

static void test_string_pool(void) {
    TcArena arena;
    TcStringPool pool;
    char name[32];
    const char *first;
    const char *again;
    size_t i;
    int ok = 0;
    tc_arena_init(&arena, NULL);
    tc_string_pool_init(&pool, &arena);
    first = tc_string_pool_intern(&pool, "unique", 6, &ok);
    CHECK(ok && first != NULL);
    again = tc_string_pool_intern(&pool, "unique", 6, &ok);
    CHECK(ok && again == first);
    for (i = 0; i < 300u; i++) {
        int length = snprintf(name, sizeof(name), "name_%zu", i);
        CHECK(length > 0 && (size_t)length < sizeof(name));
        CHECK(tc_string_pool_intern(&pool, name, (size_t)length, &ok) != NULL);
        CHECK(ok);
    }
    CHECK(pool.count == 301u);
    for (i = 0; i < 300u; i++) {
        int length = snprintf(name, sizeof(name), "name_%zu", i);
        const char *found = tc_string_pool_intern(&pool, name, (size_t)length, &ok);
        CHECK(ok && found != NULL);
        CHECK(found != NULL && strcmp(found, name) == 0);
    }
    CHECK(pool.count == 301u);
    tc_arena_destroy(&arena);
}

static void test_container_overflow_boundaries(void) {
    TcArena arena;
    TcChunkVec chunks;
    IntSmallVec values;
    TcStringPool pool;
    int value = 1;
    int ok = 1;
    CHECK(tc_checked_mul_size(SIZE_MAX, 2u) == SIZE_MAX);
    tc_arena_init(&arena, NULL);
    CHECK(tc_chunk_vec_init(&chunks, &arena, SIZE_MAX) == 0);
    CHECK(tc_chunk_vec_push(&chunks, &value, TC_CHUNK_VEC_PARSE_OTHER) == -1);
    CHECK(chunks.count == 0u);
    CHECK(tc_chunk_vec_at(&chunks, 0u) == NULL);
    CHECK(tc_small_vec_init(&values.vec, SIZE_MAX,
                            (unsigned char *)values.inline_storage, 4) == -1);
    tc_string_pool_init(&pool, &arena);
    CHECK(tc_string_pool_intern(&pool, "x", SIZE_MAX, &ok) == NULL);
    CHECK(!ok);
    CHECK(tc_string_pool_intern(&pool, "a\0b", 3u, &ok) == NULL);
    CHECK(!ok);
    tc_arena_destroy(&arena);
}

static void test_string_pool_order_independence(void) {
    enum { NAME_COUNT = 1000 };
    TcArena arena_a;
    TcArena arena_b;
    TcStringPool pool_a;
    TcStringPool pool_b;
    char name[32];
    size_t i;
    int ok = 0;
    tc_arena_init(&arena_a, NULL);
    tc_arena_init(&arena_b, NULL);
    tc_string_pool_init(&pool_a, &arena_a);
    tc_string_pool_init(&pool_b, &arena_b);
    for (i = 0; i < NAME_COUNT; i++) {
        int length = snprintf(name, sizeof(name), "ordered_%zu", i);
        CHECK(length > 0 && (size_t)length < sizeof(name));
        CHECK(tc_string_pool_intern(&pool_a, name, (size_t)length, &ok) != NULL);
    }
    for (i = NAME_COUNT; i > 0u; i--) {
        int length = snprintf(name, sizeof(name), "ordered_%zu", i - 1u);
        CHECK(length > 0 && (size_t)length < sizeof(name));
        CHECK(tc_string_pool_intern(&pool_b, name, (size_t)length, &ok) != NULL);
    }
    CHECK(pool_a.count == NAME_COUNT && pool_b.count == NAME_COUNT);
    for (i = 0; i < NAME_COUNT; i++) {
        int length = snprintf(name, sizeof(name), "ordered_%zu", i);
        const char *a = tc_string_pool_intern(&pool_a, name, (size_t)length, &ok);
        const char *b = tc_string_pool_intern(&pool_b, name, (size_t)length, &ok);
        CHECK(ok && a != NULL && b != NULL);
        CHECK(a != NULL && b != NULL && strcmp(a, b) == 0);
    }
    CHECK(pool_a.count == NAME_COUNT && pool_b.count == NAME_COUNT);
    tc_arena_destroy(&arena_b);
    tc_arena_destroy(&arena_a);
}

static uint64_t test_name_hash(const char *bytes, size_t size) {
    uint64_t hash = UINT64_C(14695981039346656037);
    size_t i;
    for (i = 0; i < size; i++) {
        hash ^= (unsigned char)bytes[i];
        hash *= UINT64_C(1099511628211);
    }
    hash ^= hash >> 33;
    hash *= UINT64_C(0xff51afd7ed558ccd);
    hash ^= hash >> 33;
    hash *= UINT64_C(0xc4ceb9fe1a85ec53);
    hash ^= hash >> 33;
    return hash;
}

static void test_string_pool_bucket_collision(void) {
    TcArena arena;
    TcStringPool pool;
    char first[32] = {0};
    char second[32] = {0};
    char buckets[256][32] = {{0}};
    unsigned char seen[256] = {0};
    size_t i;
    int ok = 0;
    tc_arena_init(&arena, NULL);
    tc_string_pool_init(&pool, &arena);
    for (i = 0; i < 1024u; i++) {
        char name[32];
        int length = snprintf(name, sizeof(name), "collision_%zu", i);
        unsigned char bucket;
        CHECK(length > 0 && (size_t)length < sizeof(name));
        if (length <= 0 || (size_t)length >= sizeof(name)) {
            continue;
        }
        bucket = (unsigned char)(test_name_hash(name, (size_t)length) & 255u);
        if (seen[bucket] == 0u) {
            seen[bucket] = 1u;
            memcpy(buckets[bucket], name, (size_t)length + 1u);
        } else if (second[0] == '\0') {
            memcpy(first, buckets[bucket], strlen(buckets[bucket]) + 1u);
            memcpy(second, name, (size_t)length + 1u);
            break;
        }
    }
    CHECK(first[0] != '\0' && second[0] != '\0');
    CHECK(tc_string_pool_intern(&pool, first, strlen(first), &ok) != NULL);
    CHECK(ok);
    CHECK(tc_string_pool_intern(&pool, second, strlen(second), &ok) != NULL);
    CHECK(ok);
    CHECK(pool.count == 2u);
    CHECK(strcmp(tc_string_pool_intern(&pool, first, strlen(first), &ok), first) == 0);
    CHECK(strcmp(tc_string_pool_intern(&pool, second, strlen(second), &ok), second) == 0);
    CHECK(pool.count == 2u);
    tc_arena_destroy(&arena);
}

static void test_string_pool_oom_recovery(void) {
    enum { NAME_COUNT = 300 };
    FaultAllocator allocator;
    TcArena arena;
    TcStringPool pool;
    char name[32];
    size_t baseline;
    size_t fail_at;
    init_fault(&allocator);
    tc_arena_init_with_allocator(&arena, &allocator.allocator);
    tc_string_pool_init(&pool, &arena);
    for (size_t i = 0; i < NAME_COUNT; i++) {
        int length = snprintf(name, sizeof(name), "oom_pool_%zu", i);
        int ok = 0;
        CHECK(length > 0 && (size_t)length < sizeof(name));
        CHECK(tc_string_pool_intern(&pool, name, (size_t)length, &ok) != NULL);
        CHECK(ok);
    }
    baseline = allocator.calls;
    tc_arena_destroy(&arena);
    for (fail_at = 0; fail_at < baseline; fail_at++) {
        int saw_failure = 0;
        tc_arena_init_with_allocator(&arena, &allocator.allocator);
        tc_string_pool_init(&pool, &arena);
        allocator.calls = 0u;
        allocator.fail_at = fail_at;
        for (size_t i = 0; i < NAME_COUNT; i++) {
            int length = snprintf(name, sizeof(name), "oom_pool_%zu", i);
            int ok = 0;
            const char *value = tc_string_pool_intern(&pool, name,
                                                       (size_t)length, &ok);
            if (value == NULL) {
                CHECK(!ok && !saw_failure);
                saw_failure = 1;
                allocator.fail_at = SIZE_MAX;
                value = tc_string_pool_intern(&pool, name, (size_t)length, &ok);
            }
            CHECK(ok && value != NULL && strcmp(value, name) == 0);
        }
        CHECK(saw_failure && pool.count == NAME_COUNT);
        tc_arena_destroy(&arena);
        CHECK(allocator.live == 0u);
    }
    allocator.fail_at = SIZE_MAX;
}

static void test_container_oom_atomicity(void) {
    FaultAllocator allocator;
    TcArena small_arena;
    TcArena chunk_arena;
    TcArena pool_arena;
    IntSmallVec values;
    TcChunkVec chunks;
    TcStringPool pool;
    char name[32];
    void *filler;
    int value = 7;
    int ok = 0;
    size_t i;
    init_fault(&allocator);

    tc_arena_init_with_allocator(&small_arena, &allocator.allocator);
    CHECK(tc_small_vec_init(&values.vec, sizeof(value),
                            (unsigned char *)values.inline_storage, 4) == 0);
    values.vec.arena = &small_arena;
    for (i = 0; i < 4u; i++) {
        CHECK(tc_small_vec_push(&values.vec, &value, TC_SMALL_VEC_PARSE_ARGS) == 0);
    }
    allocator.fail_at = allocator.calls;
    CHECK(tc_small_vec_push(&values.vec, &value, TC_SMALL_VEC_PARSE_ARGS) == -1);
    CHECK(values.vec.count == 4u && values.vec.items == values.inline_storage);
    allocator.fail_at = SIZE_MAX;
    CHECK(tc_small_vec_push(&values.vec, &value, TC_SMALL_VEC_PARSE_ARGS) == 0);
    CHECK(values.vec.count == 5u);
    tc_arena_destroy(&small_arena);

    tc_arena_init_with_allocator(&chunk_arena, &allocator.allocator);
    CHECK(tc_chunk_vec_init(&chunks, &chunk_arena, sizeof(value)) == 0);
    CHECK(tc_chunk_vec_push(&chunks, &value, TC_CHUNK_VEC_PARSE_OTHER) == 0);
    for (i = 1; i < chunks.chunk_capacity; i++) {
        CHECK(tc_chunk_vec_push(&chunks, &value, TC_CHUNK_VEC_PARSE_OTHER) == 0);
    }
    filler = tc_arena_alloc(&chunk_arena,
                            64u * 1024u - 16u * 1024u - 16u);
    CHECK(filler != NULL);
    allocator.fail_at = allocator.calls;
    CHECK(tc_chunk_vec_push(&chunks, &value, TC_CHUNK_VEC_PARSE_OTHER) == -1);
    CHECK(chunks.count == chunks.chunk_capacity);
    allocator.fail_at = SIZE_MAX;
    CHECK(tc_chunk_vec_push(&chunks, &value, TC_CHUNK_VEC_PARSE_OTHER) == 0);
    CHECK(chunks.count == chunks.chunk_capacity + 1u);
    tc_arena_destroy(&chunk_arena);

    tc_arena_init_with_allocator(&pool_arena, &allocator.allocator);
    filler = tc_arena_alloc(&pool_arena, 60u * 1024u);
    CHECK(filler != NULL);
    tc_string_pool_init(&pool, &pool_arena);
    for (i = 0; i < 64u; i++) {
        int length = snprintf(name, sizeof(name), "oom_%zu", i);
        CHECK(tc_string_pool_intern(&pool, name, (size_t)length, &ok) != NULL);
    }
    allocator.fail_at = allocator.calls;
    CHECK(tc_string_pool_intern(&pool, "oom_new", 7, &ok) == NULL);
    CHECK(!ok && pool.count == 64u);
    allocator.fail_at = SIZE_MAX;
    CHECK(tc_string_pool_intern(&pool, "oom_new", 7, &ok) != NULL);
    CHECK(ok && pool.count == 65u);
    CHECK(strcmp(tc_string_pool_intern(&pool, "oom_0", 5, &ok), "oom_0") == 0);
    tc_arena_destroy(&pool_arena);
    CHECK(allocator.live == 0u);
}

static void test_chunk_vec_first_chunk_oom_atomicity(void) {
    FaultAllocator allocator;
    TcArena arena;
    TcChunkVec vec;
    unsigned char value[16384] = {7};
    void *filler;
    init_fault(&allocator);
    tc_arena_init_with_allocator(&arena, &allocator.allocator);
    CHECK(tc_chunk_vec_init(&vec, &arena, sizeof(value)) == 0);
    filler = tc_arena_alloc(&arena, 64u * 1024u - sizeof(value));
    CHECK(filler != NULL);
    allocator.fail_at = allocator.calls;
    CHECK(tc_chunk_vec_push(&vec, &value, TC_CHUNK_VEC_PARSE_OTHER) == -1);
    CHECK(vec.count == 0u && vec.capacity == 0u && vec.nchunks == 0u);
    CHECK(vec.chunks == NULL);
    allocator.fail_at = SIZE_MAX;
    CHECK(tc_chunk_vec_push(&vec, &value, TC_CHUNK_VEC_PARSE_OTHER) == 0);
    CHECK(vec.count == 1u && vec.nchunks == 1u);
    CHECK(((unsigned char *)tc_chunk_vec_at(&vec, 0u))[0] == value[0]);
    tc_arena_destroy(&arena);
    CHECK(allocator.live == 0u);
}

static void test_chunk_vec_oom_recovery(void) {
    enum { ITEM_COUNT = 257 };
    FaultAllocator allocator;
    TcArena arena;
    TcChunkVec vec;
    size_t baseline;
    size_t fail_at;
    init_fault(&allocator);
    tc_arena_init_with_allocator(&arena, &allocator.allocator);
    CHECK(tc_chunk_vec_init(&vec, &arena, sizeof(int)) == 0);
    for (size_t i = 0; i < ITEM_COUNT; i++) {
        int value = (int)i;
        CHECK(tc_chunk_vec_push(&vec, &value, TC_CHUNK_VEC_PARSE_OTHER) == 0);
    }
    baseline = allocator.calls;
    tc_arena_destroy(&arena);
    for (fail_at = 0; fail_at < baseline; fail_at++) {
        int *first = NULL;
        int saw_failure = 0;
        tc_arena_init_with_allocator(&arena, &allocator.allocator);
        CHECK(tc_chunk_vec_init(&vec, &arena, sizeof(int)) == 0);
        allocator.calls = 0u;
        allocator.fail_at = fail_at;
        for (size_t i = 0; i < ITEM_COUNT; i++) {
            int value = (int)i;
            if (tc_chunk_vec_push(&vec, &value, TC_CHUNK_VEC_PARSE_OTHER) != 0) {
                CHECK(!saw_failure && vec.count == i);
                saw_failure = 1;
                allocator.fail_at = SIZE_MAX;
                CHECK(tc_chunk_vec_push(&vec, &value, TC_CHUNK_VEC_PARSE_OTHER) == 0);
            }
            if (i == 0u) {
                first = (int *)tc_chunk_vec_at(&vec, 0u);
            }
        }
        CHECK(saw_failure && vec.count == ITEM_COUNT);
        CHECK(tc_chunk_vec_at(&vec, 0u) == first);
        for (size_t i = 0; i < ITEM_COUNT; i++) {
            int *value = (int *)tc_chunk_vec_at(&vec, i);
            CHECK(value != NULL && *value == (int)i);
        }
        tc_arena_destroy(&arena);
        CHECK(allocator.live == 0u);
    }
    allocator.fail_at = SIZE_MAX;
}

static void test_parse_oom_exhaustive(void) {
    static const char source[] =
        "#program\n"
        "var x: int32 = copy int32, 1\n"
        "unsafe then\n"
        "    _ = asm.aarch64 then\n"
        "    nop\n"
        "    end\n"
        "end\n";
    FaultAllocator allocator;
    TcParseModule *module;
    TcFrontendDiag diag;
    TcImplError impl;
    size_t baseline;
    size_t i;
    init_fault(&allocator);
    module = NULL;
    memset(&diag, 0, sizeof(diag));
    impl = TC_IMPL_OK;
    CHECK(tc_parse_source_with_allocator("oom.tc", (const uint8_t *)source,
                                         sizeof(source) - 1u, &allocator.allocator,
                                         &module, &diag, &impl) == 0);
    CHECK(module != NULL && impl == TC_IMPL_OK);
    baseline = allocator.calls;
    tc_parse_module_destroy(module);
    CHECK(allocator.live == 0u);
    for (i = 0; i < baseline; i++) {
        module = NULL;
        memset(&diag, 0, sizeof(diag));
        impl = TC_IMPL_OK;
        allocator.calls = 0u;
        allocator.fail_at = i;
        CHECK(tc_parse_source_with_allocator("oom.tc", (const uint8_t *)source,
                                             sizeof(source) - 1u, &allocator.allocator,
                                             &module, &diag, &impl) == -1);
        CHECK(module == NULL && impl == TC_IMPL_OOM);
        CHECK(allocator.live == 0u);
    }
    allocator.fail_at = SIZE_MAX;
}

static void test_parse_oom_exhaustive_large(void) {
    enum { VAR_COUNT = 600, SOURCE_CAPACITY = 65536 };
    char *source = (char *)malloc(SOURCE_CAPACITY);
    FaultAllocator allocator;
    TcParseModule *module;
    TcFrontendDiag diag;
    TcImplError impl;
    size_t used = 0u;
    size_t baseline;
    size_t i;
    CHECK(source != NULL);
    if (source == NULL) {
        return;
    }
#define APPEND_LINE(...)                                                       \
    do {                                                                       \
        int length = snprintf(source + used, SOURCE_CAPACITY - used,           \
                              __VA_ARGS__);                                  \
        CHECK(length > 0 && (size_t)length < SOURCE_CAPACITY - used);          \
        if (length <= 0 || (size_t)length >= SOURCE_CAPACITY - used) {          \
            free(source);                                                      \
            return;                                                            \
        }                                                                      \
        used += (size_t)length;                                                \
    } while (0)
    APPEND_LINE("#program\n");
    for (i = 0; i < VAR_COUNT; i++) {
        APPEND_LINE("var v%zu: int32 = copy int32, 0\n", i);
    }
    APPEND_LINE("_ = add int32, v0, v1, v2, v3, v4\n");
#undef APPEND_LINE
    init_fault(&allocator);
    module = NULL;
    memset(&diag, 0, sizeof(diag));
    impl = TC_IMPL_OK;
    CHECK(tc_parse_source_with_allocator("oom-large.tc", (const uint8_t *)source,
                                         used, &allocator.allocator, &module,
                                         &diag, &impl) == 0);
    CHECK(module != NULL && impl == TC_IMPL_OK);
    baseline = allocator.calls;
    tc_parse_module_destroy(module);
    CHECK(allocator.live == 0u);
    for (i = 0; i < baseline; i++) {
        module = NULL;
        memset(&diag, 0, sizeof(diag));
        impl = TC_IMPL_OK;
        allocator.calls = 0u;
        allocator.fail_at = i;
        CHECK(tc_parse_source_with_allocator("oom-large.tc", (const uint8_t *)source,
                                             used, &allocator.allocator, &module,
                                             &diag, &impl) == -1);
        CHECK(module == NULL && impl == TC_IMPL_OOM);
        CHECK(allocator.live == 0u);
    }
    allocator.fail_at = SIZE_MAX;
    free(source);
}

static void expect_assertion(void (*function)(void)) {
    pid_t child = fork();
    int status;
    CHECK(child >= 0);
    if (child == 0) {
        freopen("/dev/null", "w", stderr);
        function();
        _exit(0);
    }
    if (child > 0) {
        CHECK(waitpid(child, &status, 0) == child);
        CHECK(WIFSIGNALED(status) && WTERMSIG(status) == SIGABRT);
    }
}

static void wrong_arg_kind(void) {
    TcParseArg arg;
    memset(&arg, 0, sizeof(arg));
    arg.kind = TC_PARG_TYPE;
    (void)tc_parse_arg_value(&arg);
}

static void wrong_stmt_kind(void) {
    TcParseStmt stmt;
    memset(&stmt, 0, sizeof(stmt));
    stmt.kind = TC_STMT_LABEL;
    (void)tc_parse_stmt_instr(&stmt);
}

static void wrong_const_init_kind(void) {
    TcParseConstInit init;
    memset(&init, 0, sizeof(init));
    init.kind = TC_PCONST_VALUE;
    (void)tc_parse_const_init_op(&init);
}

static void wrong_member_kind(void) {
    TcMember member;
    memset(&member, 0, sizeof(member));
    member.kind = TC_MEM_IMPORT;
    (void)tc_member_func(&member);
}

static void test_union_guards(void) {
    expect_assertion(wrong_arg_kind);
    expect_assertion(wrong_stmt_kind);
    expect_assertion(wrong_const_init_kind);
    expect_assertion(wrong_member_kind);
    {
        TcParseStmt stmt;
        TcParseStmt copy;
        memset(&stmt, 0xa5, sizeof(stmt));
        stmt.kind = TC_STMT_UNSAFE_BEGIN;
        CHECK(tc_parse_stmt_is_kind_only(&stmt));
        copy = stmt;
        CHECK(copy.kind == TC_STMT_UNSAFE_BEGIN);
        CHECK(tc_parse_stmt_is_kind_only(&copy));
        stmt.kind = TC_STMT_UNSAFE_END;
        CHECK(tc_parse_stmt_is_kind_only(&stmt));
    }
}

static void test_asm_header_smallvec(void) {
    static const char source[] =
        "#program\n"
        "unsafe then\n"
        "    _ = asm.aarch64.volatile.memory.memory "
        "out(a: reg, b: reg, c: reg, d: reg, e: reg) "
        "in(a: reg) clobber(x9, cc, x10, x11, x12) out() in() then\n"
        "    nop\n"
        "    end\n"
        "end\n";
    TcParseModule *module = NULL;
    TcFrontendDiag diag;
    TcImplError impl = TC_IMPL_OK;
    CHECK(tc_parse_source("asm.tc", (const uint8_t *)source,
                          sizeof(source) - 1u, &module, &diag, &impl) == 0);
    CHECK(module != NULL);
    if (module != NULL) {
        const TcParseAsm *body = tc_parse_stmt_instr_const(&module->body[1])->asm_body;
        CHECK(body != NULL);
        if (body != NULL) {
            CHECK(body->effect_count == 3u);
            CHECK(body->clause_count == 5u);
            CHECK(body->operand_count == 6u);
            CHECK(body->clobber_count == 5u);
            CHECK(body->clause_empty[0] == 0);
            CHECK(body->clause_empty[1] == 0);
            CHECK(body->clause_empty[2] == 0);
            CHECK(body->clause_empty[3] == 1);
            CHECK(body->clause_empty[4] == 1);
            CHECK(strcmp(body->text, "    nop\n") == 0);
        }
        tc_parse_module_destroy(module);
    }
}

static void test_parse_lifetimes(void) {
    static const char source[] =
        "#program\n"
        "const K: int32 = 42\n"
        "const C: int32 = add int32, 1, 2\n"
        "var x: int32 = copy int32, K\n"
        "label L:\n"
        "unsafe then\n"
        "    _ = asm.aarch64 then\n"
        "    nop\n"
        "    end\n"
        "end\n";
    char *bytes = (char *)malloc(sizeof(source));
    PoisonAllocator allocator;
    TcParseModule *module = NULL;
    TcFrontendDiag diag;
    TcImplError impl = TC_IMPL_OK;
    CHECK(bytes != NULL);
    if (bytes == NULL) {
        return;
    }
    memcpy(bytes, source, sizeof(source));
    memset(&allocator, 0, sizeof(allocator));
    allocator.allocator.alloc = poison_alloc;
    allocator.allocator.realloc = poison_realloc;
    allocator.allocator.free = poison_free;
    allocator.allocator.ctx = &allocator;
    CHECK(tc_parse_source_with_allocator("lifetime.tc", (const uint8_t *)bytes,
                                         sizeof(source) - 1u, &allocator.allocator,
                                         &module, &diag, &impl) == 0);
    free(bytes);
    CHECK(module != NULL);
    if (module == NULL) {
        return;
    }
    CHECK(module->nbody == 7u);
    CHECK(strcmp(tc_parse_stmt_cnst_const(&module->body[0])->name, "K") == 0);
    CHECK(tc_parse_stmt_cnst_const(&module->body[0])->init.kind == TC_PCONST_VALUE);
    CHECK(tc_parse_stmt_cnst_const(&module->body[1])->init.kind == TC_PCONST_OP);
    CHECK(tc_parse_stmt_var_const(&module->body[2])->name != NULL);
    CHECK(strcmp(tc_parse_stmt_label_const(&module->body[3])->name, "L") == 0);
    CHECK(tc_parse_stmt_is_kind_only(&module->body[4]));
    CHECK(tc_parse_stmt_is_kind_only(&module->body[6]));
    {
        const TcParseAsm *body = tc_parse_stmt_instr_const(&module->body[5])->asm_body;
        CHECK(body != NULL);
        if (body != NULL) {
            CHECK(strcmp(body->text, "    nop\n") == 0);
            CHECK(body->line_count == 1u);
            CHECK(body->line_spans[0].span.file == module->path);
        }
    }
    tc_parse_module_destroy(module);
    CHECK(allocator.live == 0u);
}

static void test_parse_lifetimes_guarded(void) {
    pid_t child = fork();
    int status = 0;
    CHECK(child >= 0);
    if (child == 0) {
        alarm(30);
        test_parse_lifetimes();
        _exit(failures == 0 ? 0 : 1);
    }
    if (child > 0) {
        CHECK(waitpid(child, &status, 0) == child);
        CHECK(WIFEXITED(status) && WEXITSTATUS(status) == 0);
    }
}

static void test_token_chunks(void) {
    size_t count = 1000u;
    size_t size = count * 2u;
    char *source = (char *)malloc(size);
    TcArena arena;
    TcLexResult lex;
    size_t i;
    CHECK(source != NULL);
    if (source == NULL) {
        return;
    }
    for (i = 0; i < count; i++) {
        source[i * 2u] = 'x';
        source[i * 2u + 1u] = '\n';
    }
    tc_arena_init(&arena, NULL);
    CHECK(tc_lex("chunks.tc", (const uint8_t *)source, size, &arena, &lex) == 0);
    free(source);
    CHECK(lex.count == count * 2u + 1u);
    CHECK(lex.tokens.nchunks > 1u);
    for (i = 0; i < count; i++) {
        const TcToken *token = tc_lex_token_at(&lex, i * 2u);
        CHECK(token != NULL);
        if (token != NULL) {
            CHECK(token->kind == TC_TOK_IDENT);
            CHECK(strcmp(token->text, "x") == 0);
        }
    }
    CHECK(tc_lex_token_at(&lex, lex.count - 1u)->kind == TC_TOK_EOF);
    CHECK(tc_lex_token_at(&lex, lex.count) == NULL);
    tc_arena_destroy(&arena);
}

static void test_lexer_chunk_text_lifetimes(void) {
    enum { LINE_COUNT = 200 };
    char *source = (char *)malloc(LINE_COUNT * 16u);
    TcArena arena;
    TcLexResult lex;
    TcLexResult empty;
    TcLexResult invalid;
    const char *first_x = NULL;
    size_t offset = 0u;
    size_t i;
    CHECK(source != NULL);
    if (source == NULL) {
        return;
    }
    for (i = 0; i < LINE_COUNT; i++) {
        int length;
        if (i % 3u == 0u) {
            length = snprintf(source + offset, LINE_COUNT * 16u - offset,
                              "@fast\n");
        } else if (i % 3u == 1u) {
            length = snprintf(source + offset, LINE_COUNT * 16u - offset,
                              "x\n");
        } else {
            length = snprintf(source + offset, LINE_COUNT * 16u - offset,
                              "u%zu\n", i);
        }
        CHECK(length > 0);
        offset += (size_t)length;
    }
    tc_arena_init(&arena, NULL);
    CHECK(tc_lex("lifetime.tc", (const uint8_t *)source, offset,
                 &arena, &lex) == 0);
    free(source);
    CHECK(lex.count == LINE_COUNT * 2u + 1u);
    CHECK(lex.tokens.nchunks > 1u);
    for (i = 0; i < LINE_COUNT; i++) {
        const TcToken *token = tc_lex_token_at(&lex, i * 2u);
        CHECK(token != NULL);
        if (token == NULL) {
            continue;
        }
        if (i % 3u == 0u) {
            CHECK(token->kind == TC_TOK_ANNOTATION);
            CHECK(strcmp(token->text, "fast") == 0);
        } else if (i % 3u == 1u) {
            CHECK(token->kind == TC_TOK_IDENT);
            CHECK(strcmp(token->text, "x") == 0);
            if (first_x == NULL) {
                first_x = token->text;
            } else {
                CHECK(token->text == first_x);
            }
        } else {
            char expected[32];
            int length = snprintf(expected, sizeof(expected), "u%zu", i);
            CHECK(token->kind == TC_TOK_IDENT);
            CHECK(length > 0 && (size_t)length < sizeof(expected));
            CHECK(strcmp(token->text, expected) == 0);
        }
    }
    CHECK(tc_lex_token_at(&lex, 156u) != NULL);
    CHECK(tc_lex_token_at(&lex, 157u) != NULL);
    CHECK(tc_lex_token_at(&lex, 158u) != NULL);
    CHECK(tc_lex_token_at(&lex, lex.count) == NULL);
    CHECK(tc_lex_token_at(NULL, 0u) == NULL);
    CHECK(tc_lex("empty.tc", NULL, 0u, &arena, &empty) == 0);
    CHECK(empty.count == 1u);
    CHECK(tc_lex_token_at(&empty, 0u)->kind == TC_TOK_EOF);
    CHECK(tc_lex("invalid.tc", NULL, 1u, &arena, &invalid) == -1);
    tc_arena_destroy(&arena);
}

static void test_parse_smallvec_scopes(void) {
    static const char program[] =
        "#program\n"
        "a.b.c.d.e.f = copy int32, 1\n"
        "var x: int32 = copy int32, a.b.c.d.e.f\n";
    static const char library[] =
        "#lib\n"
        "public @many(1, 2, 3, 4, 5) func f(p: fnptr<int32, int32, int32, int32, int32, int32>) void then\n"
        "end\n";
    TcParseModule *module = NULL;
    TcFrontendDiag diag;
    TcImplError impl = TC_IMPL_OK;
    CHECK(tc_parse_source("scopes.tc", (const uint8_t *)program,
                          sizeof(program) - 1u, &module, &diag, &impl) == 0);
    CHECK(module != NULL && module->nbody == 2u);
    if (module != NULL && module->nbody == 2u) {
        const TcParseInstr *target = tc_parse_stmt_instr_const(&module->body[0]);
        const TcParseInstr *init = &tc_parse_stmt_var_const(&module->body[1])->init;
        CHECK(target->dst_nfields == 5u);
        CHECK(init->nargs == 2u);
        if (init->nargs == 2u) {
            const TcParseValue *value = tc_parse_arg_value_const(&init->args[1]);
            CHECK(value->kind == TC_PVAL_NAME && value->nfields == 5u);
        }
    }
    tc_parse_module_destroy(module);
    module = NULL;
    CHECK(tc_parse_source("scopes-lib.tc", (const uint8_t *)library,
                          sizeof(library) - 1u, &module, &diag, &impl) == 0);
    CHECK(module != NULL && module->nfuncs == 1u);
    if (module != NULL && module->nfuncs == 1u) {
        const TcParseFunc *function = &module->funcs[0];
        CHECK(function->nannotations == 1u);
        if (function->nannotations == 1u) {
            CHECK(function->annotations[0].nargs == 5u);
        }
        CHECK(function->nparams == 1u);
        if (function->nparams == 1u) {
            CHECK(function->params[0].type.kind == TC_PTYPE_FNPTR);
            CHECK(function->params[0].type.nparams == 5u);
        }
    }
    tc_parse_module_destroy(module);
}

static void test_parse_scratch_released_per_builder(void) {
    enum { FUNCTION_COUNT = 64, STATEMENT_COUNT = 128 };
    TrackingAllocator allocator;
    TcParseModule *module = NULL;
    TcFrontendDiag diag;
    TcImplError impl = TC_IMPL_OK;
    size_t capacity = 1024u * 1024u;
    char *source = (char *)malloc(capacity);
    size_t used = 0;
    size_t function;
    size_t statement;
    size_t retained_body_bytes;
    CHECK(source != NULL);
    if (source == NULL) {
        return;
    }
#define APPEND_LINE(...)                                                       \
    do {                                                                       \
        int length = snprintf(source + used, capacity - used, __VA_ARGS__);    \
        CHECK(length > 0 && (size_t)length < capacity - used);                  \
        if (length <= 0 || (size_t)length >= capacity - used) {                \
            free(source);                                                      \
            return;                                                            \
        }                                                                      \
        used += (size_t)length;                                                \
    } while (0)
    APPEND_LINE("#lib\n");
    for (function = 0; function < FUNCTION_COUNT; function++) {
        APPEND_LINE("public func f%zu() void then\n", function);
        for (statement = 0; statement < STATEMENT_COUNT; statement++) {
            APPEND_LINE("var v%zu: int32 = copy int32, 0\n", statement);
        }
        APPEND_LINE("end\n");
    }
#undef APPEND_LINE
    init_tracking(&allocator);
    CHECK(tc_parse_source_with_allocator("scratch.tc", (const uint8_t *)source,
                                         used, &allocator.allocator, &module,
                                         &diag, &impl) == 0);
    CHECK(module != NULL && impl == TC_IMPL_OK);
    free(source);
    if (module == NULL) {
        return;
    }
    CHECK(module->nfuncs == FUNCTION_COUNT);
    retained_body_bytes = FUNCTION_COUNT * STATEMENT_COUNT * sizeof(TcParseStmt);
    if (allocator.peak_bytes >= 23u * 1024u * 1024u ||
        allocator.peak_bytes >= retained_body_bytes * 9u) {
        printf("scratch peak=%zu retained=%zu\n", allocator.peak_bytes,
               retained_body_bytes);
    }
    CHECK(allocator.peak_bytes < 23u * 1024u * 1024u);
    CHECK(allocator.peak_bytes < retained_body_bytes * 9u);
    tc_parse_module_destroy(module);
    CHECK(allocator.live_bytes == 0u);
}

int main(int argc, char **argv) {
    if (argc == 2 && strcmp(argv[1], "parse-lifetimes") == 0) {
        test_parse_lifetimes_guarded();
    } else {
        test_arena_marks();
        test_arena_mark_preserves_older_blocks();
        test_arena_nested_marks_across_blocks();
        test_small_vec();
        test_chunk_vec();
        test_chunk_vec_exact_compact();
        test_chunk_vec_inline_spill();
        test_string_pool();
        test_string_pool_order_independence();
        test_string_pool_bucket_collision();
        test_string_pool_oom_recovery();
        test_container_overflow_boundaries();
        test_container_oom_atomicity();
        test_chunk_vec_first_chunk_oom_atomicity();
        test_chunk_vec_oom_recovery();
        test_parse_oom_exhaustive();
        test_parse_oom_exhaustive_large();
        test_union_guards();
        test_asm_header_smallvec();
        test_parse_lifetimes();
        test_token_chunks();
        test_lexer_chunk_text_lifetimes();
        test_parse_smallvec_scopes();
        test_parse_scratch_released_per_builder();
    }
    if (failures != 0) {
        printf("frontend-memory unit: %d failure(s) in %zu checks\n", failures, checks);
        return 1;
    }
    printf("frontend-memory unit: %zu checks passed\n", checks);
    return 0;
}
