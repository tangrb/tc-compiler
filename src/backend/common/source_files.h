#ifndef TC_BACKEND_COMMON_SOURCE_FILES_H
#define TC_BACKEND_COMMON_SOURCE_FILES_H

#include <stddef.h>
#include <stdint.h>

#include "runtime/alloc.h"

/* Private AOT source-file identity table.  The ordered array is the sole
 * output-order authority; the hash only maps display-name bytes to indices.
 * File bytes must remain valid until the table is destroyed. */
typedef enum {
    TC_SOURCE_FILES_OK = 0,
    TC_SOURCE_FILES_OOM,
    TC_SOURCE_FILES_INTERNAL
} TcSourceFilesStatus;

typedef struct {
    const TcAllocator *alloc;
    const char **items;
    size_t count;
    size_t capacity;
    uint32_t *slots;
    size_t slot_capacity;
} TcSourceFiles;

void tc_source_files_init(TcSourceFiles *table, const TcAllocator *alloc);
void tc_source_files_destroy(TcSourceFiles *table);

/* Returns TC_SOURCE_FILES_OOM for allocation or capacity exhaustion.  A
 * failed growth leaves the previously published table unchanged. */
TcSourceFilesStatus tc_source_files_find_or_add(TcSourceFiles *table,
                                                const char *file,
                                                size_t *out_index);

const char *tc_source_files_at(const TcSourceFiles *table, size_t index);

#endif /* TC_BACKEND_COMMON_SOURCE_FILES_H */
