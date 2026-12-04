#include "backend/common/rt_alloc.h"
#include "runtime/rt_memory.h"

#include <stdint.h>

int tc_allocator_is_valid(const TcAllocator *alloc) {
    return alloc != NULL && alloc->alloc != NULL && alloc->realloc != NULL &&
           alloc->free != NULL;
}

static size_t alloc_align(size_t value) {
    return (value + TC_RT_ALLOC_ALIGNMENT - 1u) &
           ~(TC_RT_ALLOC_ALIGNMENT - 1u);
}

static void *runtime_alloc(TcRtAllocBlock **head, unsigned char *arena,
                           size_t capacity, size_t size) {
    TcRtAllocBlock *block = *head;
    size_t need;
    if (capacity < TC_RT_ALLOC_HEADER_SIZE) {
        return NULL;
    }
    if (size > SIZE_MAX - (TC_RT_ALLOC_ALIGNMENT - 1u)) {
        return NULL;
    }
    need = alloc_align(size == 0 ? 1u : size);
    while (block != NULL) {
        if (block->free && block->size >= need) {
            if (block->size - need >=
                TC_RT_ALLOC_HEADER_SIZE + TC_RT_ALLOC_ALIGNMENT) {
                TcRtAllocBlock *rest = (TcRtAllocBlock *)(void *)
                    ((unsigned char *)block + TC_RT_ALLOC_HEADER_SIZE + need);
                rest->size = block->size - need - TC_RT_ALLOC_HEADER_SIZE;
                rest->free = 1;
                rest->next = block->next;
                block->next = rest;
                block->size = need;
            }
            block->free = 0;
            return (unsigned char *)block + TC_RT_ALLOC_HEADER_SIZE;
        }
        block = block->next;
    }
    if (*head == NULL) {
        *head = (TcRtAllocBlock *)(void *)arena;
        (*head)->size = capacity - TC_RT_ALLOC_HEADER_SIZE;
        (*head)->free = 1;
        (*head)->next = NULL;
        return runtime_alloc(head, arena, capacity, size);
    }
    return NULL;
}

static void runtime_free(void *ptr) {
    TcRtAllocBlock *block;
    if (ptr == NULL) {
        return;
    }
    block = (TcRtAllocBlock *)((unsigned char *)ptr - TC_RT_ALLOC_HEADER_SIZE);
    block->free = 1;
}

static void *runtime_realloc(TcRtAllocBlock **head, unsigned char *arena,
                             size_t capacity, void *ptr, size_t size) {
    TcRtAllocBlock *block;
    void *fresh;
    size_t copy;
    if (ptr == NULL) {
        return runtime_alloc(head, arena, capacity, size);
    }
    if (size == 0) {
        runtime_free(ptr);
        return NULL;
    }
    block = (TcRtAllocBlock *)((unsigned char *)ptr - TC_RT_ALLOC_HEADER_SIZE);
    if (block->size >= size) {
        return ptr;
    }
    fresh = runtime_alloc(head, arena, capacity, size);
    if (fresh == NULL) {
        return NULL;
    }
    copy = block->size < size ? block->size : size;
    tc_rt_memcpy(fresh, ptr, copy);
    runtime_free(ptr);
    return fresh;
}

typedef struct {
    unsigned char *arena;
    size_t capacity;
    TcRtAllocBlock **head;
} TcRtAllocCtx;

static void *alloc_ctx(void *ctx, size_t size) {
    TcRtAllocCtx *alloc = (TcRtAllocCtx *)ctx;
    return runtime_alloc(alloc->head, alloc->arena, alloc->capacity, size);
}

static void *realloc_ctx(void *ctx, void *ptr, size_t size) {
    TcRtAllocCtx *alloc = (TcRtAllocCtx *)ctx;
    return runtime_realloc(alloc->head, alloc->arena, alloc->capacity, ptr, size);
}

static void free_ctx(void *ctx, void *ptr) {
    (void)ctx;
    runtime_free(ptr);
}

const TcAllocator *tc_rt_arena_allocator(unsigned char *arena, size_t capacity,
                                          TcRtAllocBlock **head) {
    static TcRtAllocCtx int_ctx;
    static TcRtAllocCtx float_ctx;
    static const TcAllocator int_alloc = {alloc_ctx, realloc_ctx, free_ctx, &int_ctx};
    static const TcAllocator float_alloc = {alloc_ctx, realloc_ctx, free_ctx, &float_ctx};
    TcRtAllocCtx *ctx;
    if (arena == NULL || head == NULL || capacity < TC_RT_ALLOC_HEADER_SIZE ||
        (uintptr_t)arena % TC_RT_ALLOC_ALIGNMENT != 0) {
        return NULL;
    }
    ctx = capacity == 64u * 1024u ? &int_ctx : &float_ctx;
    ctx->arena = arena;
    ctx->capacity = capacity;
    ctx->head = head;
    return ctx == &int_ctx ? &int_alloc : &float_alloc;
}
