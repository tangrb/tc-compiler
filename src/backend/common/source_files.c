#include "backend/common/source_files.h"

#include <limits.h>
#include <string.h>

#include "frontend/name_hash.h"
#include "frontend/perf_stats.h"

#define TC_SOURCE_FILES_INITIAL_ITEMS 8u
#define TC_SOURCE_FILES_INITIAL_SLOTS 16u

static int checked_multiply(size_t left, size_t right, size_t *out) {
    if (right != 0u && left > SIZE_MAX / right) {
        return 0;
    }
    *out = left * right;
    return 1;
}

static int doubled_capacity(size_t capacity, size_t initial, size_t *out) {
    size_t next;
    if (capacity == 0u) {
        next = initial;
    } else {
        if (capacity > SIZE_MAX / 2u) {
            return 0;
        }
        next = capacity * 2u;
    }
    *out = next;
    return 1;
}

static size_t hash_slot(const char *file, size_t capacity) {
    return (size_t)(tc_frontend_name_hash(file) & (uint64_t)(capacity - 1u));
}

/* Returns 1 when inserted, 0 when the table has no empty slot, and -1 when
 * the ordered index cannot be represented by the slot sentinel scheme. */
static int insert_slot(uint32_t *slots, size_t capacity, const char *file,
                       size_t index) {
    size_t slot;
    size_t probes;
    if (index >= UINT32_MAX) {
        return -1;
    }
    slot = hash_slot(file, capacity);
    for (probes = 0u; probes < capacity; probes++) {
        if (slots[slot] == 0u) {
            slots[slot] = (uint32_t)(index + 1u);
            return 1;
        }
        slot = (slot + 1u) & (capacity - 1u);
    }
    return 0;
}

/* Returns 1 for a hit, 0 for a miss, and -1 for a corrupt table. */
static int find_slot(const TcSourceFiles *table, const char *file,
                     size_t *out_index) {
    size_t slot;
    size_t probes;
    if (table->slot_capacity == 0u) {
        return 0;
    }
    slot = hash_slot(file, table->slot_capacity);
    for (probes = 0u; probes < table->slot_capacity; probes++) {
        uint32_t value = table->slots[slot];
        size_t index;
        if (value == 0u) {
            return 0;
        }
        index = (size_t)(value - 1u);
        if (index >= table->count) {
            return -1;
        }
        if (table->items[index] == NULL) {
            return -1;
        }
        tc_perf_stats_probe(TC_PERF_SOURCE_FILE);
        tc_perf_stats_comparison(TC_PERF_SOURCE_FILE);
        if (strcmp(table->items[index], file) == 0) {
            *out_index = index;
            return 1;
        }
        slot = (slot + 1u) & (table->slot_capacity - 1u);
    }
    return -1;
}

void tc_source_files_init(TcSourceFiles *table, const TcAllocator *alloc) {
    if (table == NULL) {
        return;
    }
    memset(table, 0, sizeof(*table));
    table->alloc = alloc != NULL ? alloc : tc_allocator_libc();
}

void tc_source_files_destroy(TcSourceFiles *table) {
    const TcAllocator *alloc;
    if (table == NULL) {
        return;
    }
    alloc = table->alloc;
    if (alloc != NULL) {
        if (table->items != NULL) {
            alloc->free(alloc->ctx, (void *)table->items);
        }
        if (table->slots != NULL) {
            alloc->free(alloc->ctx, table->slots);
        }
    }
    memset(table, 0, sizeof(*table));
}

TcSourceFilesStatus tc_source_files_find_or_add(TcSourceFiles *table,
                                                const char *file,
                                                size_t *out_index) {
    const char *name;
    const char **new_items = NULL;
    uint32_t *new_slots = NULL;
    size_t new_count;
    size_t item_capacity;
    size_t slot_capacity;
    size_t item_bytes = 0u;
    size_t slot_bytes = 0u;
    size_t copied_bytes = 0u;
    size_t index = 0u;
    size_t empty_slot = 0u;
    int found;
    int grow_items;
    int grow_slots;

    if (table == NULL || out_index == NULL || table->alloc == NULL ||
        !tc_allocator_is_valid(table->alloc)) {
        return TC_SOURCE_FILES_INTERNAL;
    }
    name = file != NULL ? file : "<source>";
    tc_perf_stats_lookup_call(TC_PERF_SOURCE_FILE);
    if (table->count > table->capacity ||
        (table->capacity != 0u && table->items == NULL) ||
        (table->slot_capacity != 0u && table->slots == NULL) ||
        (table->slot_capacity != 0u &&
         (table->slot_capacity & (table->slot_capacity - 1u)) != 0u)) {
        return TC_SOURCE_FILES_INTERNAL;
    }
    found = find_slot(table, name, &index);
    if (found < 0) {
        return TC_SOURCE_FILES_INTERNAL;
    }
    if (found != 0) {
        *out_index = index;
        return TC_SOURCE_FILES_OK;
    }
    if (table->count >= UINT32_MAX) {
        return TC_SOURCE_FILES_OOM;
    }
    new_count = table->count + 1u;
    item_capacity = table->capacity;
    slot_capacity = table->slot_capacity;
    grow_items = new_count > item_capacity;
    grow_slots = slot_capacity == 0u ||
                 new_count > slot_capacity - slot_capacity / 4u;
    if (grow_items) {
        if (!doubled_capacity(item_capacity, TC_SOURCE_FILES_INITIAL_ITEMS,
                              &item_capacity) ||
            !checked_multiply(item_capacity, sizeof(const char *), &item_bytes)) {
            return TC_SOURCE_FILES_OOM;
        }
    }
    if (grow_slots) {
        size_t candidate = TC_SOURCE_FILES_INITIAL_SLOTS;
        if (slot_capacity != 0u) {
            if (!doubled_capacity(slot_capacity, TC_SOURCE_FILES_INITIAL_SLOTS,
                                  &candidate)) {
                return TC_SOURCE_FILES_OOM;
            }
        }
        if (!checked_multiply(candidate, sizeof(uint32_t), &slot_bytes)) {
            return TC_SOURCE_FILES_OOM;
        }
        slot_capacity = candidate;
    }
    if (grow_items) {
        new_items = (const char **)table->alloc->alloc(table->alloc->ctx,
                                                       item_bytes);
        if (new_items == NULL) {
            return TC_SOURCE_FILES_OOM;
        }
    }
    if (grow_slots) {
        new_slots = (uint32_t *)table->alloc->alloc(table->alloc->ctx,
                                                    slot_bytes);
        if (new_slots == NULL) {
            if (new_items != NULL) {
                table->alloc->free(table->alloc->ctx, (void *)new_items);
            }
            return TC_SOURCE_FILES_OOM;
        }
        memset(new_slots, 0, slot_bytes);
    }

    if (grow_slots) {
        size_t i;
        for (i = 0u; i < table->count; i++) {
            if (table->items[i] == NULL) {
                if (new_items != NULL) {
                    table->alloc->free(table->alloc->ctx, (void *)new_items);
                }
                table->alloc->free(table->alloc->ctx, new_slots);
                return TC_SOURCE_FILES_INTERNAL;
            }
            if (insert_slot(new_slots, slot_capacity, table->items[i], i) != 1) {
                if (new_items != NULL) {
                    table->alloc->free(table->alloc->ctx, (void *)new_items);
                }
                table->alloc->free(table->alloc->ctx, new_slots);
                return TC_SOURCE_FILES_INTERNAL;
            }
        }
        if (insert_slot(new_slots, slot_capacity, name, table->count) != 1) {
            if (new_items != NULL) {
                table->alloc->free(table->alloc->ctx, (void *)new_items);
            }
            table->alloc->free(table->alloc->ctx, new_slots);
            return TC_SOURCE_FILES_INTERNAL;
        }
    } else {
        size_t slot = hash_slot(name, table->slot_capacity);
        size_t probes;
        int inserted = 0;
        for (probes = 0u; probes < table->slot_capacity; probes++) {
            if (table->slots[slot] == 0u) {
                inserted = 1;
                empty_slot = slot;
                break;
            }
            slot = (slot + 1u) & (table->slot_capacity - 1u);
        }
        if (!inserted) {
            if (new_items != NULL) {
                table->alloc->free(table->alloc->ctx, (void *)new_items);
            }
            return TC_SOURCE_FILES_INTERNAL;
        }
    }

    if (grow_items) {
        size_t i;
        for (i = 0u; i < table->count; i++) {
            new_items[i] = table->items[i];
        }
        new_items[table->count] = name;
        if (!checked_multiply(table->count, sizeof(const char *),
                              &copied_bytes)) {
            table->alloc->free(table->alloc->ctx, (void *)new_items);
            if (new_slots != NULL) {
                table->alloc->free(table->alloc->ctx, new_slots);
            }
            return TC_SOURCE_FILES_OOM;
        }
    } else {
        table->items[table->count] = name;
    }

    if (grow_items) {
        tc_perf_stats_index_alloc(TC_PERF_INDEX_AOT_SOURCE_FILE,
                                  (uint64_t)item_bytes);
        tc_perf_stats_index_copy(TC_PERF_INDEX_AOT_SOURCE_FILE,
                                 (uint64_t)copied_bytes);
    }
    if (grow_slots) {
        tc_perf_stats_index_alloc(TC_PERF_INDEX_AOT_SOURCE_FILE,
                                  (uint64_t)slot_bytes);
        tc_perf_stats_index_zero_slots(TC_PERF_INDEX_AOT_SOURCE_FILE,
                                       (uint64_t)slot_capacity);
        tc_perf_stats_index_rehash(TC_PERF_INDEX_AOT_SOURCE_FILE,
                                   (uint64_t)table->count);
    }
    if (grow_items || grow_slots) {
        tc_perf_stats_index_growth(TC_PERF_INDEX_AOT_SOURCE_FILE);
    }
    tc_perf_stats_index_insert(TC_PERF_INDEX_AOT_SOURCE_FILE);

    if (grow_items) {
        if (table->items != NULL) {
            table->alloc->free(table->alloc->ctx, (void *)table->items);
        }
        table->items = new_items;
        table->capacity = item_capacity;
    }
    if (grow_slots) {
        if (table->slots != NULL) {
            table->alloc->free(table->alloc->ctx, table->slots);
        }
        table->slots = new_slots;
        table->slot_capacity = slot_capacity;
    } else {
        table->slots[empty_slot] = (uint32_t)(table->count + 1u);
    }
    table->count = new_count;
    *out_index = table->count - 1u;
    return TC_SOURCE_FILES_OK;
}

const char *tc_source_files_at(const TcSourceFiles *table, size_t index) {
    if (table == NULL || index >= table->count || table->items == NULL) {
        return NULL;
    }
    return table->items[index];
}
