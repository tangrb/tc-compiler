#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "driver/aot_driver.h"
#include "frontend/input.h"
#include "frontend/mem_stats.h"
#include "frontend/parse.h"
#include "frontend/sem.h"
#include "frontend/sem_internal.h"
#include "runtime/profile.h"

static void print_stage(const char *name, const TcMemStageStats *stats, int *first) {
    if (!*first) {
        printf(",");
    }
    *first = 0;
    printf("\"%s\":{\"requested\":%" PRIu64 ",\"reserved\":%" PRIu64
           ",\"live\":%" PRIu64 ",\"peak\":%" PRIu64 ",\"copied\":%" PRIu64
           ",\"nallocations\":%" PRIu64 "}",
           name, stats->requested, stats->reserved, stats->live, stats->peak,
           stats->copied, stats->nallocations);
}

static void print_vector(const char *name, const TcMemVectorStats *stats, int *first) {
    uint64_t chunks = stats->count == 0 ? 0u : stats->growths + 1u;
    if (!*first) {
        printf(",");
    }
    *first = 0;
    printf("\"%s\":{\"count\":%" PRIu64 ",\"chunks\":%" PRIu64
           ",\"growths\":%" PRIu64 ",\"copied_bytes\":%" PRIu64 "}",
           name, stats->count, chunks, stats->growths, stats->copied);
}

static void print_snapshot(void) {
    const TcMemStageStats *stages = tc_mem_stats_snapshot();
    const TcMemVectorStats *vectors = tc_mem_vector_snapshot();
    const TcMemDiStats *di = tc_mem_di_snapshot();
    const TcMemLifecycleStats *lifecycle = tc_mem_stats_lifecycle_snapshot();
    int first = 1;
    printf(",\"stages\":{");
    print_stage("lex", &stages[TC_MEM_STAGE_LEX], &first);
    print_stage("parse", &stages[TC_MEM_STAGE_PARSE], &first);
    print_stage("sem", &stages[TC_MEM_STAGE_SEM], &first);
    print_stage("ct", &stages[TC_MEM_STAGE_CT], &first);
    print_stage("ir_build", &stages[TC_MEM_STAGE_IR_BUILD], &first);
    print_stage("ir_frozen", &stages[TC_MEM_STAGE_IR_FROZEN], &first);
    printf("},\"driver_preflight\":{\"requested\":%" PRIu64 ",\"peak\":%" PRIu64
           ",\"lines_scanned\":%" PRIu64 ",\"nallocations\":%" PRIu64 "},",
           stages[TC_MEM_STAGE_DRIVER_PREFLIGHT].requested,
           stages[TC_MEM_STAGE_DRIVER_PREFLIGHT].peak,
           stages[TC_MEM_STAGE_DRIVER_PREFLIGHT].lines_scanned,
           stages[TC_MEM_STAGE_DRIVER_PREFLIGHT].nallocations);
    first = 1;
    printf("\"vectors\":{");
    print_vector("tokens", &vectors[TC_MEM_VECTOR_TOKENS], &first);
    print_vector("parse_body", &vectors[TC_MEM_VECTOR_PARSE_BODY], &first);
    print_vector("parse_other", &vectors[TC_MEM_VECTOR_PARSE_OTHER], &first);
    printf(",\"parse_args\":{\"count\":%" PRIu64 ",\"inline_hits\":%" PRIu64
            ",\"spills\":%" PRIu64 ",\"copied_bytes\":%" PRIu64 "}",
           vectors[TC_MEM_VECTOR_PARSE_ARGS].count,
            vectors[TC_MEM_VECTOR_PARSE_ARGS].inline_hits,
            vectors[TC_MEM_VECTOR_PARSE_ARGS].count -
                vectors[TC_MEM_VECTOR_PARSE_ARGS].inline_hits,
           vectors[TC_MEM_VECTOR_PARSE_ARGS].copied);
    printf("},\"sem_di\":{\"candidate_locals\":%" PRIu64 ",\"blocks\":%" PRIu64
           ",\"pool_bytes\":%" PRIu64 ",\"linear_fast_path\":%s}",
           di->candidate_locals, di->blocks, di->pool_bytes,
           di->linear_fast_path ? "true" : "false");
    printf(",\"struct_sizes\":{\"TcToken\":%zu,\"TcSpan\":%zu,"
           "\"TcParseValue\":%zu,\"TcParseType\":%zu,\"TcParseArg\":%zu,"
           "\"TcParseInstr\":%zu,\"TcParseConstInit\":%zu,"
           "\"TcParseStmt\":%zu,\"TcParseFunc\":%zu,\"TcType\":%zu,"
           "\"TcInstr\":%zu,\"TcDiagnostic\":%zu}",
           sizeof(TcToken), sizeof(TcSpan), sizeof(TcParseValue),
           sizeof(TcParseType), sizeof(TcParseArg), sizeof(TcParseInstr),
           sizeof(TcParseConstInit), sizeof(TcParseStmt), sizeof(TcParseFunc),
           sizeof(TcType), sizeof(TcInstr), sizeof(TcDiagnostic));
    printf(",\"lifecycle\":{\"sem_scratch_released_bytes\":%" PRIu64
           ",\"function_scratch_released_bytes\":%" PRIu64
           ",\"ct_released_bytes\":%" PRIu64
           ",\"ir_builder_released_bytes\":%" PRIu64
           ",\"parse_released_modules\":%" PRIu64 "}",
           lifecycle->released_bytes[TC_MEM_LIFECYCLE_SEM_SCRATCH],
           lifecycle->released_bytes[TC_MEM_LIFECYCLE_FUNCTION_SCRATCH],
           lifecycle->released_bytes[TC_MEM_LIFECYCLE_CT],
           lifecycle->released_bytes[TC_MEM_LIFECYCLE_IR_BUILDER],
           lifecycle->parse_released_modules);
}

static int select_profile(const char *name, TcPlatformProfile *profile) {
    if (strcmp(name, "aarch64-linux-user") == 0) {
        return tc_profile_init_aarch64_linux_user(profile);
    }
    if (strcmp(name, "aarch64-baremetal") == 0) {
        return tc_profile_init_aarch64_baremetal(profile);
    }
    if (strcmp(name, "arm32-baremetal") == 0) {
        return tc_profile_init_arm32_baremetal(profile);
    }
    if (strcmp(name, "riscv32-baremetal") == 0) {
        return tc_profile_init_riscv32_baremetal(profile);
    }
    return 0;
}

static int run_lex(const char *source) {
    TcSourceBytes bytes;
    TcArena arena;
    TcLexResult lex;
    TcImplError impl;
    int result;
    memset(&lex, 0, sizeof(lex));
    impl = tc_source_read(source, &bytes);
    if (impl != TC_IMPL_OK) {
        printf("{\"status\":2,\"impl\":%d,\"has_diag\":false}\n", (int)impl);
        return 1;
    }
    tc_arena_init(&arena, NULL);
    tc_mem_stats_reset();
    result = tc_lex(source, bytes.bytes, bytes.size, &arena, &lex);
    printf("{\"status\":%d,\"impl\":%d,\"has_diag\":%s",
           result, (int)lex.impl, lex.has_diag ? "true" : "false");
    printf(",\"cli_arena_peak_bytes\":%" PRIu64, tc_mem_global_peak());
    print_snapshot();
    printf("}\n");
    tc_arena_destroy(&arena);
    tc_source_free(&bytes);
    return result != 0 || lex.has_diag;
}

static int run_parse(const char *source) {
    TcSourceBytes bytes;
    TcParseModule *module = NULL;
    TcFrontendDiag diag;
    TcImplError impl = TC_IMPL_OK;
    int result;
    memset(&diag, 0, sizeof(diag));
    impl = tc_source_read(source, &bytes);
    if (impl != TC_IMPL_OK) {
        printf("{\"status\":2,\"impl\":%d,\"has_diag\":false}\n", (int)impl);
        return 1;
    }
    tc_mem_stats_reset();
    result = tc_parse_source(source, bytes.bytes, bytes.size, &module, &diag, &impl);
    printf("{\"status\":%d,\"impl\":%d,\"has_diag\":%s",
           result, (int)impl, module == NULL ? "true" : "false");
    printf(",\"cli_arena_peak_bytes\":%" PRIu64, tc_mem_global_peak());
    print_snapshot();
    printf("}\n");
    tc_parse_module_destroy(module);
    tc_source_free(&bytes);
    return result != 0 || module == NULL;
}

static int run_analysis(const char *source, const char *profile_name, int full) {
    TcPlatformProfile profile;
    TcAnalysisStatus status = TC_ANALYSIS_IMPL;
    TcAnalysisDiag diag;
    TcImplError impl = TC_IMPL_OK;
    TcAnalysis *analysis;
    int result;
    memset(&diag, 0, sizeof(diag));
    if (!select_profile(profile_name, &profile)) {
        printf("{\"status\":2,\"impl\":2,\"has_diag\":false}\n");
        return 1;
    }
    tc_mem_stats_reset();
    if (full) {
        analysis = tc_analyze_with_profile(source, &profile, profile.addr_width,
                                           NULL, 0, &status, &diag, &impl);
    } else {
        analysis = tc_analyze_sem_only_with_paths_mode(
            source, &profile, profile.addr_width, NULL, 0, NULL, 0,
            &status, &diag, &impl);
    }
    result = analysis == NULL || status != TC_ANALYSIS_OK;
    printf("{\"status\":%d,\"impl\":%d,\"has_diag\":%s",
           (int)status, (int)impl,
           status == TC_ANALYSIS_DIAGNOSTIC ? "true" : "false");
    printf(",\"cli_arena_peak_bytes\":%" PRIu64, tc_mem_global_peak());
    print_snapshot();
    printf("}\n");
    tc_analysis_destroy(analysis);
    return result;
}

static int run_diag_order(const char *source, const char *profile_name) {
    TcPlatformProfile profile;
    TcAnalysisStatus status = TC_ANALYSIS_IMPL;
    TcAnalysisDiag diag;
    TcImplError impl = TC_IMPL_OK;
    TcAnalysis *analysis;
    size_t i;
    int first = 1;
    memset(&diag, 0, sizeof(diag));
    if (!select_profile(profile_name, &profile)) {
        printf("{\"status\":2,\"impl\":2,\"count\":0,\"diags\":[]}\n");
        return 1;
    }
    tc_mem_stats_reset();
    analysis = tc_analyze_sem_only_with_paths_mode(
        source, &profile, profile.addr_width, NULL, 0, NULL, 0,
        &status, &diag, &impl);
    printf("{\"status\":%d,\"impl\":%d,\"count\":%zu,\"diags\":[",
           (int)status, (int)impl,
           analysis == NULL ? 0u : tc_diag_buffer_count(analysis->diags));
    if (analysis != NULL) {
        for (i = 0; i < tc_diag_buffer_count(analysis->diags); i++) {
            const TcDiagnostic *item = tc_diag_buffer_at(analysis->diags, i);
            const TcDiagInfo *info = tc_diag_info(item->code);
            if (!first) {
                printf(",");
            }
            first = 0;
            printf("{\"sequence\":%" PRIu64 ",\"code\":\"%s\","
                   "\"line\":%u,\"col\":%u}",
                   item->sequence, info == NULL ? "UNKNOWN" : info->symbol,
                   item->primary.line, item->primary.column);
        }
    }
    printf("]}\n");
    tc_analysis_destroy(analysis);
    return analysis == NULL;
}

static int run_preflight(const char *source) {
    TcImplError impl;
    tc_mem_stats_reset();
    impl = tc_aot_mem_probe_preflight(source, NULL, 0);
    printf("{\"status\":%d,\"impl\":%d,\"has_diag\":false",
           impl == TC_IMPL_OK ? 0 : 2, (int)impl);
    printf(",\"cli_arena_peak_bytes\":%" PRIu64, tc_mem_global_peak());
    print_snapshot();
    printf("}\n");
    return impl != TC_IMPL_OK;
}

static int run_stage_restore(const char *source) {
    TcSourceBytes bytes;
    TcArena arena;
    TcLexResult lex;
    TcImplError impl;
    uint64_t driver_requested;
    uint64_t lex_requested;
    int result;
    memset(&lex, 0, sizeof(lex));
    tc_mem_stats_reset();
    impl = tc_aot_mem_probe_preflight(source, NULL, 0);
    if (impl != TC_IMPL_OK) {
        return 1;
    }
    driver_requested = tc_mem_stats_snapshot()[TC_MEM_STAGE_DRIVER_PREFLIGHT].requested;
    impl = tc_source_read(source, &bytes);
    if (impl != TC_IMPL_OK) {
        return 1;
    }
    tc_arena_init(&arena, NULL);
    result = tc_lex(source, bytes.bytes, bytes.size, &arena, &lex);
    lex_requested = tc_mem_stats_snapshot()[TC_MEM_STAGE_LEX].requested;
    printf("{\"status\":%d,\"impl\":%d,\"has_diag\":%s,"
           "\"driver_requested\":%" PRIu64 ",\"lex_requested\":%" PRIu64 "}\n",
           result, (int)lex.impl, lex.has_diag ? "true" : "false",
           driver_requested, lex_requested);
    tc_arena_destroy(&arena);
    tc_source_free(&bytes);
    return result != 0 || lex.has_diag || lex_requested == 0 ||
           tc_mem_stats_snapshot()[TC_MEM_STAGE_DRIVER_PREFLIGHT].requested !=
               driver_requested;
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: %s lex|parse|sem|full|diag-order|preflight|stage-restore source [profile]\n",
                argv[0]);
        return 2;
    }
    if (strcmp(argv[1], "lex") == 0) {
        return run_lex(argv[2]);
    }
    if (strcmp(argv[1], "parse") == 0) {
        return run_parse(argv[2]);
    }
    if (strcmp(argv[1], "sem") == 0) {
        return run_analysis(argv[2], argc > 3 ? argv[3] : "aarch64-linux-user", 0);
    }
    if (strcmp(argv[1], "full") == 0) {
        return run_analysis(argv[2], argc > 3 ? argv[3] : "aarch64-linux-user", 1);
    }
    if (strcmp(argv[1], "diag-order") == 0) {
        return run_diag_order(argv[2], argc > 3 ? argv[3] : "aarch64-linux-user");
    }
    if (strcmp(argv[1], "preflight") == 0) {
        return run_preflight(argv[2]);
    }
    if (strcmp(argv[1], "stage-restore") == 0) {
        return run_stage_restore(argv[2]);
    }
    fprintf(stderr, "unknown probe mode %s\n", argv[1]);
    return 2;
}
