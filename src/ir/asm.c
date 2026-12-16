#include "ir/asm.h"

#include <string.h>

#include "runtime/alloc.h"

const char *tc_asm_target_name(TcAsmTarget target) {
    switch (target) {
    case TC_ASM_AARCH64:
        return "aarch64";
    case TC_ASM_ARM32:
        return "arm32";
    case TC_ASM_RISCV32:
        return "riscv32";
    default:
        return NULL;
    }
}

int tc_asm_target_parse(const char *name, TcAsmTarget *out) {
    if (name == NULL || out == NULL) {
        return 0;
    }
    if (strcmp(name, "aarch64") == 0) {
        *out = TC_ASM_AARCH64;
        return 1;
    }
    if (strcmp(name, "arm32") == 0) {
        *out = TC_ASM_ARM32;
        return 1;
    }
    if (strcmp(name, "riscv32") == 0) {
        *out = TC_ASM_RISCV32;
        return 1;
    }
    return 0;
}

static size_t asm_label_hash(const char *text) {
    size_t hash = (size_t)1469598103934665603ull;
    const unsigned char *cursor = (const unsigned char *)text;
    while (*cursor != 0u) {
        hash ^= *cursor++;
        hash *= (size_t)1099511628211ull;
    }
    return hash;
}

TcImplError tc_asm_validate_labels(const TcAsmLabel *labels, size_t count,
                                   const TcAllocator *alloc) {
    size_t capacity = 1u;
    size_t *name_slots;
    size_t *suffix_slots;
    size_t i;
    TcImplError impl = TC_IMPL_OK;
    if (count == 0u) {
        return TC_IMPL_OK;
    }
    if (labels == NULL || alloc == NULL || !tc_allocator_is_valid(alloc) ||
        count > SIZE_MAX / 2u) {
        return TC_IMPL_INTERNAL;
    }
    while (capacity < count * 2u) {
        if (capacity > SIZE_MAX / 2u) {
            return TC_IMPL_INTERNAL;
        }
        capacity *= 2u;
    }
    if (capacity > SIZE_MAX / sizeof(size_t)) {
        return TC_IMPL_INTERNAL;
    }
    name_slots = (size_t *)alloc->alloc(alloc->ctx, capacity * sizeof(size_t));
    suffix_slots = (size_t *)alloc->alloc(alloc->ctx, capacity * sizeof(size_t));
    if (name_slots == NULL || suffix_slots == NULL) {
        alloc->free(alloc->ctx, name_slots);
        alloc->free(alloc->ctx, suffix_slots);
        return TC_IMPL_OOM;
    }
    memset(name_slots, 0, capacity * sizeof(size_t));
    memset(suffix_slots, 0, capacity * sizeof(size_t));
    for (i = 0u; i < count; i++) {
        size_t slot;
        if (labels[i].name == NULL || labels[i].name[0] == '\0') {
            impl = TC_IMPL_INTERNAL;
            goto done;
        }
        slot = asm_label_hash(labels[i].name) & (capacity - 1u);
        while (name_slots[slot] != 0u) {
            const TcAsmLabel *prior = &labels[name_slots[slot] - 1u];
            if (strcmp(prior->name, labels[i].name) == 0) {
                impl = TC_IMPL_INTERNAL;
                goto done;
            }
            slot = (slot + 1u) & (capacity - 1u);
        }
        name_slots[slot] = i + 1u;
        slot = ((size_t)labels[i].symbol_suffix *
                (size_t)1099511628211ull) &
               (capacity - 1u);
        while (suffix_slots[slot] != 0u) {
            if (labels[suffix_slots[slot] - 1u].symbol_suffix ==
                labels[i].symbol_suffix) {
                impl = TC_IMPL_INTERNAL;
                goto done;
            }
            slot = (slot + 1u) & (capacity - 1u);
        }
        suffix_slots[slot] = i + 1u;
    }
done:
    alloc->free(alloc->ctx, name_slots);
    alloc->free(alloc->ctx, suffix_slots);
    return impl;
}
