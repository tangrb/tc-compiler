#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif

#include "backend/common/source_files.h"
#include "frontend/irgen.h"
#include "frontend/name_index.h"
#include "frontend/perf_stats.h"
#include "frontend/sem.h"

#include <inttypes.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <sys/stat.h>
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

static int write_m2_source(const char *directory, const char *name,
                           const char *source) {
    char path[1024];
    int length = snprintf(path, sizeof(path), "%s/%s", directory, name);
    FILE *file;
    size_t size = strlen(source);
    if (length < 0 || (size_t)length >= sizeof(path)) {
        return 0;
    }
    file = fopen(path, "wb");
    if (file == NULL) {
        return 0;
    }
    if (fwrite(source, 1, size, file) != size || fclose(file) != 0) {
        unlink(path);
        return 0;
    }
    return 1;
}

static int check_product_m2_indexes(void) {
    char directory[] = TC_TEST_TMP_ROOT "/tc-m2-index-XXXXXX";
    char root[1024];
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcImplError impl = TC_IMPL_OK;
    TcAnalysis *an;
    const TcPerfStats *stats;
    const TcIR *ir;
    const TcStructDef *pair;
    int length;
    if (mkdtemp(directory) == NULL) {
        CHECK(0);
        return 1;
    }
    CHECK(write_m2_source(
        directory, "lib.tc",
        "#lib\n"
        "public struct Pair then\n"
        "    readonly first: int32\n"
        "    var second: int32\n"
        "end\n"
        "public const BASE: int32 = 40\n"
        "public static var COUNTER: int32 = 2\n"
        "public func sum(a: int32, b: int32) int32 then\n"
        "    const local: int32 = add int32, Self.BASE, 2\n"
        "    _ = return local\n"
        "end\n"));
    CHECK(write_m2_source(
        directory, "root.tc",
        "#program\n"
        "import lib\n"
        "const ROOT: int32 = add int32, lib.BASE, 1\n"
        "const LOCAL: int32 = add int32, lib.BASE, 2\n"
        "var pair: lib.Pair = make lib.Pair, first: ROOT, second: lib.COUNTER\n"
        "var result: int32 = call lib.sum, pair.first, pair.second\n"
        "var flag: bool = copy bool, true\n"
        "_ = br_if flag, done\n"
        "_ = trap\n"
        "label done:\n"
        "_ = writeln int32, result\n"));
    length = snprintf(root, sizeof(root), "%s/root.tc", directory);
    CHECK(length > 0 && (size_t)length < sizeof(root));

    tc_perf_stats_reset();
    an = tc_analyze(root, 64, NULL, 0, &status, &diag, &impl);
    CHECK(an != NULL);
    CHECK(status == TC_ANALYSIS_OK);
    CHECK(impl == TC_IMPL_OK);
    stats = tc_perf_stats_snapshot();
    CHECK(stats->direct_accesses[TC_PERF_MEMBER] > 0u);
    CHECK(stats->probes[TC_PERF_FIELD] > 0u);
    CHECK(stats->direct_accesses[TC_PERF_FUNCTION] > 0u);
    CHECK(stats->direct_accesses[TC_PERF_CT_VALUE] > 0u);
    CHECK(stats->direct_accesses[TC_PERF_CT_LOCAL] > 0u);
    CHECK(stats->direct_accesses[TC_PERF_STATIC] > 0u);
    CHECK(stats->probes[TC_PERF_LABEL] > 0u);
    CHECK(stats->index_allocations[TC_PERF_INDEX_SEM_MEMBER] > 0u);
    CHECK(stats->index_allocations[TC_PERF_INDEX_SEM_FIELD] > 0u);
    CHECK(stats->index_allocations[TC_PERF_INDEX_CT_FUNCTION] > 0u);
    CHECK(stats->index_allocations[TC_PERF_INDEX_CT_DECL] > 0u);
    CHECK(stats->index_allocations[TC_PERF_INDEX_CT_LOCAL] > 0u);
    CHECK(stats->index_allocations[TC_PERF_INDEX_IR_FUNCTION] > 0u);
    CHECK(stats->index_allocations[TC_PERF_INDEX_IR_STATIC] > 0u);
    CHECK(stats->index_allocations[TC_PERF_INDEX_IR_LABEL] > 0u);
    CHECK(stats->saturated == 0);

    ir = tc_analysis_ir(an);
    CHECK(ir != NULL);
    CHECK(ir->nfuncs == 1u);
    pair = tc_analysis_find_struct(an, NULL, "Pair");
    CHECK(pair != NULL);
    CHECK(pair->nfields == 2u);
    CHECK(strcmp(pair->fields[0].name, "first") == 0);
    CHECK(strcmp(pair->fields[1].name, "second") == 0);
    tc_analysis_destroy(an);

    unlink(root);
    snprintf(root, sizeof(root), "%s/lib.tc", directory);
    unlink(root);
    rmdir(directory);
    tc_perf_stats_reset();
    return 0;
}

static int check_duplicate_member_first(void) {
    char directory[] = TC_TEST_TMP_ROOT "/tc-duplicate-member-XXXXXX";
    char root[1024];
    char library_path[1024];
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcImplError impl = TC_IMPL_OK;
    TcAnalysis *an;
    const TcFuncSig *signature;
    const char *module_path = NULL;
    size_t i;
    if (mkdtemp(directory) == NULL) {
        CHECK(0);
        return 1;
    }
    CHECK(write_m2_source(
        directory, "lib.tc",
        "#lib\n"
        "public func f() int32 then\n"
        "_ = return 1\n"
        "end\n"
        "public func f() int64 then\n"
        "_ = return 2\n"
        "end\n"));
    CHECK(write_m2_source(directory, "root.tc", "#program\nimport lib\n"));
    CHECK(snprintf(root, sizeof(root), "%s/root.tc", directory) > 0);
    CHECK(snprintf(library_path, sizeof(library_path), "%s/lib.tc", directory) > 0);
    an = tc_analyze_sem_only(root, 64, NULL, 0, &status, &diag, &impl);
    CHECK(an != NULL);
    CHECK(status == TC_ANALYSIS_DIAGNOSTIC);
    CHECK(diag.code == TC_CE_DUPLICATE_MEMBER);
    for (i = 0; i < tc_analysis_module_count(an); i++) {
        const char *path = tc_analysis_module_path(an, i);
        if (path != NULL && strcmp(path, library_path) == 0) {
            module_path = path;
            break;
        }
    }
    CHECK(module_path != NULL);
    signature = tc_analysis_find_func(an, module_path, "f");
    CHECK(signature != NULL && signature->ret != NULL);
    CHECK(signature->ret->tag == TC_TY_I32);
    tc_analysis_destroy(an);
    unlink(root);
    unlink(library_path);
    rmdir(directory);
    return 0;
}

static int check_source_file_index(void) {
    TcSourceFiles table;
    char names[257][32];
    const TcPerfStats *stats;
    size_t index;
    size_t i;

    tc_perf_stats_reset();
    tc_source_files_init(&table, tc_allocator_libc());
    for (i = 0u; i < 257u; i++) {
        snprintf(names[i], sizeof(names[i]), "source%03zu.tc", i);
        CHECK(tc_source_files_find_or_add(&table, names[i], &index) ==
              TC_SOURCE_FILES_OK);
        CHECK(index == i);
        CHECK(strcmp(tc_source_files_at(&table, index), names[i]) == 0);
    }
    CHECK(tc_source_files_find_or_add(&table, names[0], &index) ==
          TC_SOURCE_FILES_OK);
    CHECK(index == 0u);
    CHECK(tc_source_files_find_or_add(&table, NULL, &index) ==
          TC_SOURCE_FILES_OK);
    CHECK(index == 257u);
    CHECK(strcmp(tc_source_files_at(&table, index), "<source>") == 0);
    stats = tc_perf_stats_snapshot();
    CHECK(stats->lookup_calls[TC_PERF_SOURCE_FILE] == 259u);
    CHECK(stats->index_inserts[TC_PERF_INDEX_AOT_SOURCE_FILE] == 258u);
    CHECK(stats->index_allocations[TC_PERF_INDEX_AOT_SOURCE_FILE] > 0u);
    CHECK(stats->saturated == 0);
    tc_source_files_destroy(&table);
    tc_perf_stats_reset();
    return 0;
}

static const char *growth_name_key(const void *context, size_t index) {
    return ((const char *const *)context)[index];
}

static int check_name_index_growth_probes(void) {
    TcArena arena;
    TcNameIndex index;
    const char *names[49];
    char storage[49][8];
    size_t value = 0;
    size_t i;
    const TcPerfStats *stats;
    for (i = 0; i < 49u; i++) {
        int length = snprintf(storage[i], sizeof(storage[i]), "a%zu", i);
        CHECK(length > 0 && (size_t)length < sizeof(storage[i]));
        names[i] = storage[i];
    }
    memset(&index, 0, sizeof(index));
    tc_arena_init(&arena, NULL);
    tc_perf_stats_reset();
    for (i = 0; i < 49u; i++) {
        CHECK(tc_name_index_insert(&arena, TC_PERF_INDEX_SEM_MEMBER, &index,
                                   growth_name_key, names, 49u, i) == 1);
    }
    tc_perf_stats_reset();
    CHECK(tc_name_index_find_counted(TC_PERF_MEMBER, &index, growth_name_key,
                                     names, 49u, names[0], &value) == 1);
    CHECK(value == 0u);
    stats = tc_perf_stats_snapshot();
    CHECK(stats->probes[TC_PERF_MEMBER] == 1u);
    CHECK(stats->comparisons[TC_PERF_MEMBER] == 1u);
    tc_arena_destroy(&arena);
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
    if (check_product_m2_indexes() != 0) {
        return 1;
    }
    if (check_duplicate_member_first() != 0) {
        return 1;
    }
    if (check_source_file_index() != 0) {
        return 1;
    }
    if (check_name_index_growth_probes() != 0) {
        return 1;
    }
    CHECK(tc_irgen_probe_local_visibility());
    puts("frontend performance stats: ok");
    return 0;
}
