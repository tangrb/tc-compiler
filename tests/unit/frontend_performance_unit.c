#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif

#include "frontend/perf_stats.h"
#include "frontend/sem.h"

#include <inttypes.h>
#include <stdio.h>
#include <unistd.h>

#define CHECK(condition) do { \
    if (!(condition)) { \
        fprintf(stderr, "check failed at line %d: %s\n", __LINE__, #condition); \
        return 1; \
    } \
} while (0)

static int write_local_source(char *path, size_t path_size) {
    static const char *const prefix = TC_TEST_TMP_ROOT "/tc-local-index-XXXXXX";
    char source[8192];
    size_t used = 0u;
    size_t i;
    int fd;
    FILE *file;
    int length = snprintf(path, path_size, "%s", prefix);
    if (length < 0 || (size_t)length >= path_size) {
        return 0;
    }
    fd = mkstemp(path);
    if (fd < 0) {
        return 0;
    }
    file = fdopen(fd, "wb");
    if (file == NULL) {
        close(fd);
        unlink(path);
        return 0;
    }
    used += (size_t)snprintf(source + used, sizeof(source) - used,
                             "#program\n");
    for (i = 0; i < 32u; i++) {
        used += (size_t)snprintf(source + used, sizeof(source) - used,
                                 "var v%zu: int32 = copy int32, %zu\n", i, i);
    }
    used += (size_t)snprintf(source + used, sizeof(source) - used,
                             "_ = writeln int32, v31\n");
    if (used >= sizeof(source) || fwrite(source, 1, used, file) != used) {
        fclose(file);
        unlink(path);
        return 0;
    }
    if (fclose(file) != 0) {
        unlink(path);
        return 0;
    }
    return 1;
}

static int check_product_local_indexes(void) {
    char path[1024];
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcImplError impl = TC_IMPL_OK;
    TcAnalysis *an;
    const TcPerfStats *stats;
    uint64_t sem_calls;
    if (!write_local_source(path, sizeof(path))) {
        CHECK(0);
        return 1;
    }
    tc_perf_stats_reset();
    an = tc_analyze_sem_only(path, 64, NULL, 0, &status, &diag, &impl);
    CHECK(an != NULL);
    CHECK(status == TC_ANALYSIS_OK);
    CHECK(impl == TC_IMPL_OK);
    stats = tc_perf_stats_snapshot();
    sem_calls = stats->lookup_calls[TC_PERF_LOCAL];
    CHECK(sem_calls >= 33u);
    CHECK(stats->direct_accesses[TC_PERF_LOCAL] == 32u);
    CHECK(stats->probes[TC_PERF_LOCAL] > 0u);
    CHECK(stats->index_allocations[TC_PERF_INDEX_SEM_LOCAL] > 0u);
    CHECK(stats->saturated == 0);
    tc_analysis_destroy(an);

    tc_perf_stats_reset();
    an = tc_analyze(path, 64, NULL, 0, &status, &diag, &impl);
    CHECK(an != NULL);
    CHECK(status == TC_ANALYSIS_OK);
    CHECK(impl == TC_IMPL_OK);
    stats = tc_perf_stats_snapshot();
    CHECK(stats->lookup_calls[TC_PERF_LOCAL] > sem_calls);
    CHECK(stats->direct_accesses[TC_PERF_LOCAL] == 32u);
    CHECK(stats->index_inserts[TC_PERF_INDEX_SEM_LOCAL] == 64u);
    CHECK(stats->saturated == 0);
    tc_analysis_destroy(an);
    unlink(path);
    tc_perf_stats_reset();
    return 0;
}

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
    if (check_product_local_indexes() != 0) {
        return 1;
    }
    puts("frontend performance stats: ok");
    return 0;
}
