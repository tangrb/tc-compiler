#ifndef TC_FRONTEND_PERF_STATS_H
#define TC_FRONTEND_PERF_STATS_H

#include <stddef.h>
#include <stdint.h>

typedef enum {
    TC_PERF_MEMBER = 0,
    TC_PERF_FIELD,
    TC_PERF_LOCAL,
    TC_PERF_CT_LOCAL,
    TC_PERF_FUNCTION,
    TC_PERF_CT_VALUE,
    TC_PERF_STATIC,
    TC_PERF_LABEL,
    TC_PERF_SOURCE_FILE,
    TC_PERF_LOOKUP_COUNT
} TcPerfLookupKind;

typedef enum {
    TC_PERF_INDEX_SEM_MEMBER = 0,
    TC_PERF_INDEX_SEM_FIELD,
    TC_PERF_INDEX_SEM_LOCAL,
    TC_PERF_INDEX_CT_FUNCTION,
    TC_PERF_INDEX_CT_DECL,
    TC_PERF_INDEX_CT_LOCAL,
    TC_PERF_INDEX_IR_FUNCTION,
    TC_PERF_INDEX_IR_STATIC,
    TC_PERF_INDEX_IR_LABEL,
    TC_PERF_INDEX_AOT_SOURCE_FILE,
    TC_PERF_INDEX_COUNT
} TcPerfIndexKind;

#ifdef TC_FRONTEND_MEMORY_STATS

#include <stdio.h>

typedef struct {
    uint64_t lookup_calls[TC_PERF_LOOKUP_COUNT];
    uint64_t probes[TC_PERF_LOOKUP_COUNT];
    uint64_t comparisons[TC_PERF_LOOKUP_COUNT];
    uint64_t direct_accesses[TC_PERF_LOOKUP_COUNT];
    uint64_t index_inserts[TC_PERF_INDEX_COUNT];
    uint64_t index_growths[TC_PERF_INDEX_COUNT];
    uint64_t index_rehashes[TC_PERF_INDEX_COUNT];
    uint64_t index_zero_slots[TC_PERF_INDEX_COUNT];
    uint64_t index_allocations[TC_PERF_INDEX_COUNT];
    uint64_t index_copied_bytes[TC_PERF_INDEX_COUNT];
    uint64_t index_peak_bytes[TC_PERF_INDEX_COUNT];
    uint64_t combined_peak;
    int saturated;
} TcPerfStats;

void tc_perf_stats_reset(void);
const TcPerfStats *tc_perf_stats_snapshot(void);
void tc_perf_stats_lookup_call(TcPerfLookupKind kind);
void tc_perf_stats_probe(TcPerfLookupKind kind);
void tc_perf_stats_comparison(TcPerfLookupKind kind);
void tc_perf_stats_direct_access(TcPerfLookupKind kind);
void tc_perf_stats_index_insert(TcPerfIndexKind kind);
void tc_perf_stats_index_growth(TcPerfIndexKind kind);
void tc_perf_stats_index_rehash(TcPerfIndexKind kind, uint64_t occupied);
void tc_perf_stats_index_zero_slots(TcPerfIndexKind kind, uint64_t slots);
void tc_perf_stats_index_alloc(TcPerfIndexKind kind, uint64_t bytes);
void tc_perf_stats_index_copy(TcPerfIndexKind kind, uint64_t bytes);
void tc_perf_stats_write_json(FILE *out);

#else

#define tc_perf_stats_reset() ((void)0)
#define tc_perf_stats_lookup_call(kind) ((void)0)
#define tc_perf_stats_probe(kind) ((void)0)
#define tc_perf_stats_comparison(kind) ((void)0)
#define tc_perf_stats_direct_access(kind) ((void)0)
#define tc_perf_stats_index_insert(kind) ((void)0)
#define tc_perf_stats_index_growth(kind) ((void)0)
#define tc_perf_stats_index_rehash(kind, occupied) ((void)0)
#define tc_perf_stats_index_zero_slots(kind, slots) ((void)0)
#define tc_perf_stats_index_alloc(kind, bytes) ((void)0)
#define tc_perf_stats_index_copy(kind, bytes) ((void)0)

#endif

#endif
