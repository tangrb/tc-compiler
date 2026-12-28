#include "frontend/perf_stats.h"

#include <inttypes.h>
#include <stdio.h>

#define CHECK(condition) do { \
    if (!(condition)) { \
        fprintf(stderr, "check failed at line %d: %s\n", __LINE__, #condition); \
        return 1; \
    } \
} while (0)

int main(void) {
    const TcPerfStats *stats;
    size_t i;

    tc_perf_stats_reset();
    for (i = 0; i < (size_t)TC_PERF_LOOKUP_COUNT; i++) {
        tc_perf_stats_lookup_call((TcPerfLookupKind)i);
        tc_perf_stats_probe((TcPerfLookupKind)i);
        tc_perf_stats_probe((TcPerfLookupKind)i);
        tc_perf_stats_comparison((TcPerfLookupKind)i);
        tc_perf_stats_direct_access((TcPerfLookupKind)i);
    }
    stats = tc_perf_stats_snapshot();
    for (i = 0; i < (size_t)TC_PERF_LOOKUP_COUNT; i++) {
        CHECK(stats->lookup_calls[i] == 1);
        CHECK(stats->probes[i] == 2);
        CHECK(stats->comparisons[i] == 1);
        CHECK(stats->direct_accesses[i] == 1);
    }

    tc_perf_stats_reset();
    tc_perf_stats_index_insert(TC_PERF_INDEX_SEM_MEMBER);
    tc_perf_stats_index_growth(TC_PERF_INDEX_SEM_MEMBER);
    tc_perf_stats_index_rehash(TC_PERF_INDEX_SEM_MEMBER, 3);
    tc_perf_stats_index_zero_slots(TC_PERF_INDEX_SEM_MEMBER, 16);
    tc_perf_stats_index_alloc(TC_PERF_INDEX_SEM_MEMBER, 64);
    tc_perf_stats_index_copy(TC_PERF_INDEX_SEM_MEMBER, 8);
    stats = tc_perf_stats_snapshot();
    CHECK(stats->index_inserts[TC_PERF_INDEX_SEM_MEMBER] == 1);
    CHECK(stats->index_growths[TC_PERF_INDEX_SEM_MEMBER] == 1);
    CHECK(stats->index_rehashes[TC_PERF_INDEX_SEM_MEMBER] == 1);
    CHECK(stats->index_zero_slots[TC_PERF_INDEX_SEM_MEMBER] == 16);
    CHECK(stats->index_allocations[TC_PERF_INDEX_SEM_MEMBER] == 1);
    CHECK(stats->index_copied_bytes[TC_PERF_INDEX_SEM_MEMBER] == 20);
    CHECK(stats->index_peak_bytes[TC_PERF_INDEX_SEM_MEMBER] == 64);
    CHECK(stats->combined_peak == 64);
    CHECK(stats->saturated == 0);

    tc_perf_stats_reset();
    tc_perf_stats_index_rehash(TC_PERF_INDEX_SEM_MEMBER, UINT64_MAX);
    stats = tc_perf_stats_snapshot();
    CHECK(stats->saturated == 1);
    CHECK(stats->index_copied_bytes[TC_PERF_INDEX_SEM_MEMBER] == UINT64_MAX);

    tc_perf_stats_reset();
    stats = tc_perf_stats_snapshot();
    CHECK(stats->saturated == 0);
    CHECK(stats->combined_peak == 0);
    puts("frontend performance stats: ok");
    return 0;
}
