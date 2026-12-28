#include "frontend/perf_stats.h"

#ifdef TC_FRONTEND_MEMORY_STATS

#include <inttypes.h>
#include <string.h>

static TcPerfStats tc_perf_stats;

static uint64_t add_saturating(uint64_t value, uint64_t amount) {
    if (value > UINT64_MAX - amount) {
        tc_perf_stats.saturated = 1;
        return UINT64_MAX;
    }
    return value + amount;
}

void tc_perf_stats_reset(void) {
    memset(&tc_perf_stats, 0, sizeof(tc_perf_stats));
}

const TcPerfStats *tc_perf_stats_snapshot(void) {
    return &tc_perf_stats;
}

void tc_perf_stats_lookup_call(TcPerfLookupKind kind) {
    if ((unsigned)kind < (unsigned)TC_PERF_LOOKUP_COUNT) {
        tc_perf_stats.lookup_calls[kind] =
            add_saturating(tc_perf_stats.lookup_calls[kind], 1);
    }
}

void tc_perf_stats_probe(TcPerfLookupKind kind) {
    if ((unsigned)kind < (unsigned)TC_PERF_LOOKUP_COUNT) {
        tc_perf_stats.probes[kind] = add_saturating(tc_perf_stats.probes[kind], 1);
    }
}

void tc_perf_stats_comparison(TcPerfLookupKind kind) {
    if ((unsigned)kind < (unsigned)TC_PERF_LOOKUP_COUNT) {
        tc_perf_stats.comparisons[kind] =
            add_saturating(tc_perf_stats.comparisons[kind], 1);
    }
}

void tc_perf_stats_direct_access(TcPerfLookupKind kind) {
    if ((unsigned)kind < (unsigned)TC_PERF_LOOKUP_COUNT) {
        tc_perf_stats.direct_accesses[kind] =
            add_saturating(tc_perf_stats.direct_accesses[kind], 1);
    }
}

void tc_perf_stats_index_insert(TcPerfIndexKind kind) {
    if ((unsigned)kind < (unsigned)TC_PERF_INDEX_COUNT) {
        tc_perf_stats.index_inserts[kind] =
            add_saturating(tc_perf_stats.index_inserts[kind], 1);
    }
}

void tc_perf_stats_index_growth(TcPerfIndexKind kind) {
    if ((unsigned)kind < (unsigned)TC_PERF_INDEX_COUNT) {
        tc_perf_stats.index_growths[kind] =
            add_saturating(tc_perf_stats.index_growths[kind], 1);
    }
}

void tc_perf_stats_index_rehash(TcPerfIndexKind kind, uint64_t occupied) {
    if ((unsigned)kind >= (unsigned)TC_PERF_INDEX_COUNT) {
        return;
    }
    tc_perf_stats.index_rehashes[kind] =
        add_saturating(tc_perf_stats.index_rehashes[kind], 1);
    if (occupied > UINT64_MAX / sizeof(uint32_t)) {
        tc_perf_stats.saturated = 1;
        tc_perf_stats.index_copied_bytes[kind] = UINT64_MAX;
        return;
    }
    tc_perf_stats.index_copied_bytes[kind] = add_saturating(
        tc_perf_stats.index_copied_bytes[kind], occupied * sizeof(uint32_t));
}

void tc_perf_stats_index_zero_slots(TcPerfIndexKind kind, uint64_t slots) {
    if ((unsigned)kind < (unsigned)TC_PERF_INDEX_COUNT) {
        tc_perf_stats.index_zero_slots[kind] =
            add_saturating(tc_perf_stats.index_zero_slots[kind], slots);
    }
}

void tc_perf_stats_index_alloc(TcPerfIndexKind kind, uint64_t bytes) {
    uint64_t combined = 0;
    size_t i;
    if ((unsigned)kind >= (unsigned)TC_PERF_INDEX_COUNT) {
        return;
    }
    tc_perf_stats.index_allocations[kind] =
        add_saturating(tc_perf_stats.index_allocations[kind], 1);
    tc_perf_stats.index_peak_bytes[kind] = add_saturating(
        tc_perf_stats.index_peak_bytes[kind], bytes);
    for (i = 0; i < (size_t)TC_PERF_INDEX_COUNT; i++) {
        combined = add_saturating(combined, tc_perf_stats.index_peak_bytes[i]);
    }
    if (combined > tc_perf_stats.combined_peak) {
        tc_perf_stats.combined_peak = combined;
    }
}

void tc_perf_stats_index_copy(TcPerfIndexKind kind, uint64_t bytes) {
    if ((unsigned)kind < (unsigned)TC_PERF_INDEX_COUNT) {
        tc_perf_stats.index_copied_bytes[kind] =
            add_saturating(tc_perf_stats.index_copied_bytes[kind], bytes);
    }
}

static void write_named_array(FILE *out, const char *const *names,
                              const uint64_t *values, size_t count) {
    size_t i;
    fputc('{', out);
    for (i = 0; i < count; i++) {
        fprintf(out, "%s\"%s\":%" PRIu64, i == 0 ? "" : ",", names[i], values[i]);
    }
    fputc('}', out);
}

static uint64_t sum_values(const uint64_t *values, size_t count);

static void write_named_array_with_total(FILE *out, const char *const *names,
                                         const uint64_t *values, size_t count) {
    size_t i;
    fputc('{', out);
    for (i = 0; i < count; i++) {
        fprintf(out, "%s\"%s\":%" PRIu64, i == 0 ? "" : ",", names[i], values[i]);
    }
    fprintf(out, ",\"total\":%" PRIu64 "}", sum_values(values, count));
}

static uint64_t sum_values(const uint64_t *values, size_t count) {
    uint64_t total = 0;
    size_t i;
    for (i = 0; i < count; i++) {
        total = add_saturating(total, values[i]);
    }
    return total;
}

void tc_perf_stats_write_json(FILE *out) {
    static const char *const lookup_names[] = {
        "member", "field", "local", "ct_local", "function", "ct_value",
        "static", "label", "source_file"
    };
    static const char *const index_names[] = {
        "sem_member", "sem_field", "sem_local", "ct_function", "ct_decl",
        "ct_local", "ir_function", "ir_static", "ir_label", "aot_source_file"
    };
    uint64_t allocations[TC_PERF_INDEX_COUNT];
    uint64_t copied[TC_PERF_INDEX_COUNT];
    uint64_t peak[TC_PERF_INDEX_COUNT];
    uint64_t inserts = 0;
    uint64_t growths = 0;
    uint64_t rehashes = 0;
    uint64_t zero_slots = 0;
    uint64_t total = 0;
    size_t i;
    for (i = 0; i < (size_t)TC_PERF_INDEX_COUNT; i++) {
        allocations[i] = tc_perf_stats.index_allocations[i];
        copied[i] = tc_perf_stats.index_copied_bytes[i];
        peak[i] = tc_perf_stats.index_peak_bytes[i];
        inserts = add_saturating(inserts, tc_perf_stats.index_inserts[i]);
        growths = add_saturating(growths, tc_perf_stats.index_growths[i]);
        rehashes = add_saturating(rehashes, tc_perf_stats.index_rehashes[i]);
        zero_slots = add_saturating(zero_slots, tc_perf_stats.index_zero_slots[i]);
    }
    for (i = 0; i < (size_t)TC_PERF_LOOKUP_COUNT; i++) {
        total = add_saturating(total, tc_perf_stats.probes[i]);
        total = add_saturating(total, tc_perf_stats.comparisons[i]);
        total = add_saturating(total, tc_perf_stats.direct_accesses[i]);
    }
    total = add_saturating(total, inserts);
    total = add_saturating(total, growths);
    total = add_saturating(total, rehashes);
    total = add_saturating(total, zero_slots);
    fputs("{\"lookup_calls\":", out);
    write_named_array(out, lookup_names, tc_perf_stats.lookup_calls,
                      (size_t)TC_PERF_LOOKUP_COUNT);
    fputs(",\"lookup_operations\":{", out);
    for (i = 0; i < (size_t)TC_PERF_LOOKUP_COUNT; i++) {
        fprintf(out,
                "%s\"%s_probes\":%" PRIu64 ",\"%s_comparisons\":%" PRIu64
                ",\"%s_direct_accesses\":%" PRIu64,
                i == 0 ? "" : ",", lookup_names[i], tc_perf_stats.probes[i],
                lookup_names[i], tc_perf_stats.comparisons[i], lookup_names[i],
                tc_perf_stats.direct_accesses[i]);
    }
    fprintf(out,
            ",\"index_inserts\":%" PRIu64 ",\"index_growths\":%" PRIu64
            ",\"index_rehashes\":%" PRIu64 ",\"index_zero_slots\":%" PRIu64
            ",\"total\":%" PRIu64 "}",
            inserts, growths, rehashes, zero_slots, total);
    fputs(",\"index_allocations\":", out);
    write_named_array_with_total(out, index_names, allocations,
                                 (size_t)TC_PERF_INDEX_COUNT);
    fputs(",\"index_copied_bytes\":", out);
    write_named_array_with_total(out, index_names, copied,
                                 (size_t)TC_PERF_INDEX_COUNT);
    fputs(",\"index_peak_bytes\":", out);
    fputc('{', out);
    for (i = 0; i < (size_t)TC_PERF_INDEX_COUNT; i++) {
        fprintf(out, "%s\"%s\":%" PRIu64, i == 0 ? "" : ",", index_names[i],
                peak[i]);
    }
    fprintf(out, ",\"combined_peak\":%" PRIu64 "}", tc_perf_stats.combined_peak);
    fprintf(out, ",\"saturated\":%s}",
            tc_perf_stats.saturated ? "true" : "false");
}

#endif
