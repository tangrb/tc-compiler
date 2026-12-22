/* TC 0.0.46 front-end arena (standard §1.7 step 1, front-end internal).
 *
 * One arena per module/analysis; blocks are allocated from the configured
 * allocator and released together.  The implementation is freestanding-safe so
 * the exact decimal converter can also be linked into the AArch64 runtime.
 */
#include "frontend/input.h"
#include "frontend/mem_stats.h"

#include "runtime/rt_memory.h"

struct TcArenaBlock {
    TcArenaBlock *next;
    size_t size;
    size_t used;
#ifdef TC_FRONTEND_MEMORY_STATS
    TcMemStage stage;
#endif
    /* payload follows the header, aligned to TC_ARENA_ALIGN */
    unsigned char align_pad;
};

#define TC_ARENA_BLOCK_SIZE 65536u
#define TC_ARENA_ALIGN ((size_t)_Alignof(max_align_t) > 16u ? (size_t)_Alignof(max_align_t) : 16u)

static size_t align_up(size_t value) {
    return (value + (TC_ARENA_ALIGN - 1u)) & ~(size_t)(TC_ARENA_ALIGN - 1u);
}

TcRtStatus tc_arena_init_with_allocator(TcArena *arena,
                                         const TcAllocator *alloc) {
    if (arena == NULL || !tc_allocator_is_valid(alloc)) {
        return TC_RT_INVALID_ARGUMENT;
    }
    arena->head = NULL;
    arena->alloc = alloc;
    arena->total = 0;
#ifndef TC_TARGET_RUNTIME
    arena->block_size = TC_ARENA_BLOCK_SIZE;
#endif
    return TC_RT_OK;
}

TcRtStatus tc_arena_init_compact(TcArena *arena, const TcAllocator *alloc) {
    TcRtStatus status = tc_arena_init_with_allocator(arena, alloc);
#ifndef TC_TARGET_RUNTIME
    if (status == TC_RT_OK) {
        arena->block_size = 4096u;
    }
#endif
    return status;
}

void tc_arena_init(TcArena *arena, const TcAllocator *alloc) {
    if (arena == NULL) {
        return;
    }
    if (tc_arena_init_with_allocator(arena,
                                    alloc != NULL ? alloc : tc_allocator_libc()) !=
        TC_RT_OK) {
        arena->head = NULL;
        arena->alloc = alloc != NULL ? alloc : tc_allocator_libc();
        arena->total = 0;
#ifndef TC_TARGET_RUNTIME
        arena->block_size = TC_ARENA_BLOCK_SIZE;
#endif
    }
}

void tc_arena_destroy(TcArena *arena) {
    TcArenaBlock *block;
    if (arena == NULL) {
        return;
    }
    block = arena->head;
    while (block != NULL) {
        TcArenaBlock *next = block->next;
#ifdef TC_FRONTEND_MEMORY_STATS
        tc_mem_stats_block_free(block->size, block->stage);
#endif
        arena->alloc->free(arena->alloc->ctx, block);
        block = next;
    }
    arena->head = NULL;
    arena->total = 0;
}

static TcArenaBlock *arena_new_block(TcArena *arena, size_t payload) {
    size_t size = align_up(sizeof(TcArenaBlock));
    size_t bytes;
    TcArenaBlock *block;
    /* The source-size and token-size limits are enforced at input/lexing.
     * Growable token/block arrays legitimately exceed any smaller per-block
     * cap, so only an actual allocation failure is OOM.  Sizes near SIZE_MAX
     * can arise from legal type layouts; reject them before the header
     * addition wraps. */
    if (payload > SIZE_MAX - size ||
        payload > SIZE_MAX - arena->total) {
        return NULL;
    }
    bytes = size + payload;
    block = (TcArenaBlock *)arena->alloc->alloc(arena->alloc->ctx, bytes);
    if (block == NULL) {
        return NULL;
    }
    block->next = NULL;
    block->size = payload;
    block->used = 0;
#ifdef TC_FRONTEND_MEMORY_STATS
    block->stage = tc_mem_stats_stage();
#endif
    arena->total += payload;
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_block_alloc(payload, block->stage);
#endif
    return block;
}

static size_t arena_block_payload(const TcArena *arena, size_t need) {
    size_t payload;
#ifndef TC_TARGET_RUNTIME
    payload = arena->block_size;
    if (arena->block_size == TC_ARENA_BLOCK_SIZE &&
        arena->total >= 1024u * 1024u) {
        payload = 1024u * 1024u;
    } else if (arena->block_size == TC_ARENA_BLOCK_SIZE &&
               arena->total >= 512u * 1024u) {
        payload = 512u * 1024u;
    } else if (arena->block_size == TC_ARENA_BLOCK_SIZE &&
               arena->total >= 256u * 1024u) {
        payload = 256u * 1024u;
    } else if (arena->block_size == TC_ARENA_BLOCK_SIZE &&
               arena->total >= 128u * 1024u) {
        payload = 128u * 1024u;
    } else if (arena->block_size != TC_ARENA_BLOCK_SIZE &&
               arena->total >= 1024u * 1024u) {
        payload = 1024u * 1024u;
    } else if (arena->block_size != TC_ARENA_BLOCK_SIZE &&
               arena->total >= 512u * 1024u) {
        payload = 512u * 1024u;
    } else if (arena->block_size != TC_ARENA_BLOCK_SIZE &&
               arena->total >= 256u * 1024u) {
        payload = 256u * 1024u;
    } else if (arena->block_size != TC_ARENA_BLOCK_SIZE &&
               arena->total >= 128u * 1024u) {
        payload = 128u * 1024u;
    } else if (arena->block_size != TC_ARENA_BLOCK_SIZE &&
               arena->total >= 64u * 1024u) {
        payload = 64u * 1024u;
    } else if (arena->block_size != TC_ARENA_BLOCK_SIZE &&
               arena->total >= 32u * 1024u) {
        payload = 32u * 1024u;
    } else if (arena->block_size != TC_ARENA_BLOCK_SIZE &&
               arena->total >= 16u * 1024u) {
        payload = 16u * 1024u;
    } else if (arena->block_size != TC_ARENA_BLOCK_SIZE &&
               arena->total >= 8u * 1024u) {
        payload = 8u * 1024u;
    }
#else
    (void)arena;
    payload = TC_ARENA_BLOCK_SIZE;
#endif
    return need > payload ? need : payload;
}

void *tc_arena_alloc(TcArena *arena, size_t size) {
    TcArenaBlock *block;
    size_t need;
    uint8_t *base;
    void *result;
    if (arena == NULL || size == 0 ||
        size > SIZE_MAX - (TC_ARENA_ALIGN - 1u)) {
        return NULL;
    }
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_request(size);
#endif
    need = align_up(size);
    block = arena->head;
    if (block == NULL || block->size - block->used < need) {
        TcArenaBlock *fresh = arena_new_block(arena, arena_block_payload(arena, need));
        if (fresh == NULL) {
            return NULL;
        }
        fresh->next = arena->head;
        arena->head = fresh;
        block = fresh;
    }
    base = (uint8_t *)block + align_up(sizeof(TcArenaBlock));
    result = base + block->used;
    block->used += need;
    return result;
}

void *tc_arena_alloc0(TcArena *arena, size_t size) {
    void *p = tc_arena_alloc(arena, size);
    if (p != NULL) {
        tc_rt_memset(p, 0, size);
    }
    return p;
}

int tc_arena_contains(const TcArena *arena, const void *pointer) {
    TcArenaBlock *block;
    if (arena == NULL || pointer == NULL) {
        return 0;
    }
    block = arena->head;
    while (block != NULL) {
        const unsigned char *base =
            (const unsigned char *)block + align_up(sizeof(TcArenaBlock));
        uintptr_t address = (uintptr_t)pointer;
        uintptr_t begin = (uintptr_t)base;
        if (address >= begin && address - begin < block->size) {
            return 1;
        }
        block = block->next;
    }
    return 0;
}

char *tc_arena_strndup(TcArena *arena, const char *bytes, size_t size) {
    char *copy;
    if (bytes == NULL) {
        return NULL;
    }
    if (size > TC_FRONTEND_MAX_TOKEN_BYTES) {
        return NULL;
    }
    copy = (char *)tc_arena_alloc(arena, size + 1u);
    if (copy == NULL) {
        return NULL;
    }
    if (size != 0) {
        tc_rt_memcpy(copy, bytes, size);
    }
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_copy(size);
#endif
    copy[size] = '\0';
    return copy;
}

char *tc_arena_strdup(TcArena *arena, const char *text) {
    if (text == NULL) {
        return NULL;
    }
    return tc_arena_strndup(arena, text, tc_rt_strlen(text));
}

