#include "backend/common/runtime_internal.h"
#include "runtime/rt_memory.h"
#include "ir/instr.h"
#include "ir/type.h"
#include "ir/type_width.h"
#include "runtime/profile.h"
#include "runtime/format.h"
/* ------------------------------------------------------------------------- */
/* Freestanding allocator (runtime-private buffers only).                    */
/* ------------------------------------------------------------------------- */

typedef struct TcRtAllocBlock {
    size_t size;
    int free;
    struct TcRtAllocBlock *next;
} TcRtAllocBlock;

static _Alignas(16) unsigned char tc_alloc_arena[TC_RT_ALLOC_ARENA_SIZE];

static TcRtAllocBlock *tc_alloc_head = NULL;

static size_t alloc_align(size_t value) {
    return (value + 15u) & ~(size_t)15u;
}

static void *runtime_alloc(size_t size) {
    TcRtAllocBlock *block = tc_alloc_head;
    size_t need = alloc_align(size == 0 ? 1u : size);
    while (block != NULL) {
        if (block->free && block->size >= need) {
            if (block->size >= need + sizeof(TcRtAllocBlock) + 16u) {
                TcRtAllocBlock *rest =
                    (TcRtAllocBlock *)((unsigned char *)block +
                                        sizeof(TcRtAllocBlock) + need);
                rest->size = block->size - need - sizeof(TcRtAllocBlock);
                rest->free = 1;
                rest->next = block->next;
                block->next = rest;
                block->size = need;
            }
            block->free = 0;
            return (unsigned char *)block + sizeof(TcRtAllocBlock);
        }
        block = block->next;
    }
    if (tc_alloc_head == NULL) {
        tc_alloc_head = (TcRtAllocBlock *)(void *)tc_alloc_arena;
        tc_alloc_head->size = TC_RT_ALLOC_ARENA_SIZE - sizeof(TcRtAllocBlock);
        tc_alloc_head->free = 1;
        tc_alloc_head->next = NULL;
        return runtime_alloc(size);
    }
    return NULL;
}

static void runtime_free(void *ptr) {
    TcRtAllocBlock *block;
    if (ptr == NULL) {
        return;
    }
    block = (TcRtAllocBlock *)((unsigned char *)ptr -
                                sizeof(TcRtAllocBlock));
    block->free = 1;
}

static void *runtime_realloc(void *ptr, size_t size) {
    TcRtAllocBlock *block;
    void *fresh;
    size_t copy;
    if (ptr == NULL) {
        return runtime_alloc(size);
    }
    if (size == 0) {
        runtime_free(ptr);
        return NULL;
    }
    block = (TcRtAllocBlock *)((unsigned char *)ptr -
                                sizeof(TcRtAllocBlock));
    if (block->size >= size) {
        return ptr;
    }
    fresh = runtime_alloc(size);
    if (fresh == NULL) {
        return NULL;
    }
    copy = block->size < size ? block->size : size;
    tc_rt_memcpy(fresh, ptr, copy);
    runtime_free(ptr);
    return fresh;
}

static void *runtime_alloc_ctx(void *ctx, size_t size) {
    (void)ctx;
    return runtime_alloc(size);
}

static void *runtime_realloc_ctx(void *ctx, void *ptr, size_t size) {
    (void)ctx;
    return runtime_realloc(ptr, size);
}

static void runtime_free_ctx(void *ctx, void *ptr) {
    (void)ctx;
    runtime_free(ptr);
}

static const TcAllocator tc_runtime_allocator = {
    runtime_alloc_ctx, runtime_realloc_ctx, runtime_free_ctx, NULL
};

const TcAllocator *tc_allocator_libc(void) {
    return &tc_runtime_allocator;
}

