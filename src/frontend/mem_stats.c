#define _POSIX_C_SOURCE 200809L

#include "frontend/mem_stats.h"
#include "frontend/perf_stats.h"

#ifdef TC_FRONTEND_MEMORY_STATS

#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static TcMemStageStats tc_mem_stats[TC_MEM_STAGE_COUNT];
static TcMemVectorStats tc_mem_vectors[TC_MEM_VECTOR_COUNT];
static TcMemDiStats tc_mem_di;
static TcMemLifecycleStats tc_mem_lifecycle;
static uint64_t tc_mem_global_live;
static uint64_t tc_mem_global_peak_value;
static TcMemStage tc_mem_current_stage = TC_MEM_STAGE_PARSE;
static int tc_mem_stats_output_disabled;

static uint64_t add_saturating(uint64_t value, uint64_t amount) {
    if (value > UINT64_MAX - amount) {
        return UINT64_MAX;
    }
    return value + amount;
}

void tc_mem_stats_reset(void) {
    size_t i;
    tc_perf_stats_reset();
    for (i = 0; i < (size_t)TC_MEM_STAGE_COUNT; i++) {
        tc_mem_stats[i].requested = 0;
        tc_mem_stats[i].reserved = 0;
        tc_mem_stats[i].live = 0;
        tc_mem_stats[i].peak = 0;
        tc_mem_stats[i].copied = 0;
        tc_mem_stats[i].nallocations = 0;
        tc_mem_stats[i].suballocations = 0;
        tc_mem_stats[i].lines_scanned = 0;
    }
    tc_mem_current_stage = TC_MEM_STAGE_PARSE;
    for (i = 0; i < (size_t)TC_MEM_VECTOR_COUNT; i++) {
        tc_mem_vectors[i].count = 0;
        tc_mem_vectors[i].growths = 0;
        tc_mem_vectors[i].copied = 0;
        tc_mem_vectors[i].inline_hits = 0;
    }
    tc_mem_di.candidate_locals = 0;
    tc_mem_di.blocks = 0;
    tc_mem_di.pool_bytes = 0;
    tc_mem_di.linear_fast_path = 0;
    memset(tc_mem_lifecycle.released_bytes, 0,
           sizeof(tc_mem_lifecycle.released_bytes));
    tc_mem_lifecycle.parse_released_modules = 0;
    tc_mem_global_live = 0;
    tc_mem_global_peak_value = 0;
}

void tc_mem_stats_set_stage(TcMemStage stage) {
    if (stage >= TC_MEM_STAGE_LEX && stage < TC_MEM_STAGE_COUNT) {
        tc_mem_current_stage = stage;
    }
}

TcMemStage tc_mem_stats_stage(void) {
    return tc_mem_current_stage;
}

void tc_mem_stats_request(size_t size) {
    TcMemStageStats *stats = &tc_mem_stats[tc_mem_current_stage];
    stats->requested = add_saturating(stats->requested, (uint64_t)size);
    stats->suballocations = add_saturating(stats->suballocations, 1);
}

void tc_mem_stats_block_alloc(size_t payload, TcMemStage stage) {
    TcMemStageStats *stats = &tc_mem_stats[stage];
    stats->reserved = add_saturating(stats->reserved, (uint64_t)payload);
    stats->live = add_saturating(stats->live, (uint64_t)payload);
    stats->nallocations = add_saturating(stats->nallocations, 1);
    if (stats->live > stats->peak) {
        stats->peak = stats->live;
    }
    tc_mem_global_live = add_saturating(tc_mem_global_live, (uint64_t)payload);
    if (tc_mem_global_live > tc_mem_global_peak_value) {
        tc_mem_global_peak_value = tc_mem_global_live;
    }
}

void tc_mem_stats_block_free(size_t payload, TcMemStage stage) {
    TcMemStageStats *stats = &tc_mem_stats[stage];
    if ((uint64_t)payload > stats->live) {
        stats->live = 0;
        stats->reserved = 0;
    } else {
        stats->live -= (uint64_t)payload;
        stats->reserved -= (uint64_t)payload;
    }
    if ((uint64_t)payload > tc_mem_global_live) {
        tc_mem_global_live = 0;
    } else {
        tc_mem_global_live -= (uint64_t)payload;
    }
}

void tc_mem_stats_copy(size_t size) {
    TcMemStageStats *stats = &tc_mem_stats[tc_mem_current_stage];
    stats->copied = add_saturating(stats->copied, (uint64_t)size);
}

const TcMemStageStats *tc_mem_stats_snapshot(void) {
    return tc_mem_stats;
}

const TcMemVectorStats *tc_mem_vector_snapshot(void) {
    return tc_mem_vectors;
}

const TcMemDiStats *tc_mem_di_snapshot(void) {
    return &tc_mem_di;
}

const TcMemLifecycleStats *tc_mem_stats_lifecycle_snapshot(void) {
    return &tc_mem_lifecycle;
}

void tc_mem_stats_lifecycle_release(TcMemLifecycleKind kind, uint64_t bytes) {
    if (kind >= TC_MEM_LIFECYCLE_SEM_SCRATCH &&
        kind < TC_MEM_LIFECYCLE_COUNT) {
        tc_mem_lifecycle.released_bytes[kind] =
            add_saturating(tc_mem_lifecycle.released_bytes[kind], bytes);
    }
}

void tc_mem_stats_lifecycle_parse_released(size_t modules) {
    tc_mem_lifecycle.parse_released_modules =
        add_saturating(tc_mem_lifecycle.parse_released_modules, (uint64_t)modules);
}

uint64_t tc_mem_global_peak(void) {
    return tc_mem_global_peak_value;
}

void tc_mem_stats_vector_push(TcMemVectorKind kind) {
    if ((unsigned)kind >= (unsigned)TC_MEM_VECTOR_COUNT) {
        return;
    }
    tc_mem_vectors[kind].count = add_saturating(tc_mem_vectors[kind].count, 1);
}

void tc_mem_stats_vector_inline_hit(void) {
    tc_mem_vectors[TC_MEM_VECTOR_PARSE_ARGS].inline_hits =
        add_saturating(tc_mem_vectors[TC_MEM_VECTOR_PARSE_ARGS].inline_hits, 1);
}

void tc_mem_stats_vector_growth(TcMemVectorKind kind, size_t copied) {
    if ((unsigned)kind >= (unsigned)TC_MEM_VECTOR_COUNT) {
        return;
    }
    tc_mem_vectors[kind].growths = add_saturating(tc_mem_vectors[kind].growths, 1);
    tc_mem_vectors[kind].copied = add_saturating(tc_mem_vectors[kind].copied,
                                                (uint64_t)copied);
}

void tc_mem_stats_di(size_t candidate_locals, size_t blocks, size_t pool_bytes,
                     int linear_fast_path) {
    tc_mem_di.candidate_locals = add_saturating(tc_mem_di.candidate_locals,
                                                (uint64_t)candidate_locals);
    tc_mem_di.blocks = add_saturating(tc_mem_di.blocks, (uint64_t)blocks);
    if ((uint64_t)pool_bytes > tc_mem_di.pool_bytes) {
        tc_mem_di.pool_bytes = (uint64_t)pool_bytes;
    }
    if (linear_fast_path) {
        tc_mem_di.linear_fast_path = 1;
    }
}

void tc_mem_stats_preflight_line(void) {
    TcMemStageStats *stats = &tc_mem_stats[TC_MEM_STAGE_DRIVER_PREFLIGHT];
    stats->lines_scanned = add_saturating(stats->lines_scanned, 1);
}

int tc_mem_stats_output_is_input(int fd) {
    const char *path = getenv("TC_FRONTEND_MEMORY_STATS_OUT");
    struct stat input;
    struct stat output;
    if (path == NULL || path[0] == '\0' || fd < 0 || fstat(fd, &input) != 0 ||
        stat(path, &output) != 0) {
        return 0;
    }
    if (S_ISREG(input.st_mode) && S_ISREG(output.st_mode) &&
        input.st_dev == output.st_dev && input.st_ino == output.st_ino) {
        tc_mem_stats_output_disabled = 1;
        return 1;
    }
    return 0;
}

static void tc_mem_stats_flush(void) {
    static const char *stage_names[] = {
        "lex", "parse", "sem", "ct", "ir_build", "ir_frozen"
    };
    const char *path = getenv("TC_FRONTEND_MEMORY_STATS_OUT");
    const TcMemVectorStats *vectors = tc_mem_vector_snapshot();
    const TcMemDiStats *di = tc_mem_di_snapshot();
    FILE *out;
    char *temporary;
    size_t path_length;
    size_t template_length;
    int fd;
    int failed;
    size_t i;
    int first = 1;
    if (tc_mem_stats_output_disabled || path == NULL || path[0] == '\0') {
        return;
    }
    path_length = strlen(path);
    if (path[path_length - 1u] == '/' ||
        path_length > SIZE_MAX - sizeof(".tmp.XXXXXX")) {
        return;
    }
    template_length = path_length + sizeof(".tmp.XXXXXX");
    temporary = (char *)malloc(template_length);
    if (temporary == NULL) {
        return;
    }
    memcpy(temporary, path, path_length);
    memcpy(temporary + path_length, ".tmp.XXXXXX", sizeof(".tmp.XXXXXX"));
    fd = mkstemp(temporary);
    if (fd < 0) {
        free(temporary);
        return;
    }
    out = fdopen(fd, "w");
    if (out == NULL) {
        close(fd);
        unlink(temporary);
        free(temporary);
        return;
    }
    fprintf(out, "{\"stages\":{");
    for (i = 0; i < 6u; i++) {
        const TcMemStageStats *stats = &tc_mem_stats[i];
        fprintf(out, "%s\"%s\":{\"requested\":%" PRIu64
                ",\"reserved\":%" PRIu64 ",\"live\":%" PRIu64
                ",\"peak\":%" PRIu64 ",\"copied\":%" PRIu64
                ",\"nallocations\":%" PRIu64 "}",
                first ? "" : ",", stage_names[i], stats->requested,
                stats->reserved, stats->live, stats->peak, stats->copied,
                stats->nallocations);
        first = 0;
    }
    fprintf(out, "},\"driver_preflight\":{\"requested\":%" PRIu64
            ",\"peak\":%" PRIu64 ",\"lines_scanned\":%" PRIu64
            ",\"nallocations\":%" PRIu64 "},",
            tc_mem_stats[TC_MEM_STAGE_DRIVER_PREFLIGHT].requested,
            tc_mem_stats[TC_MEM_STAGE_DRIVER_PREFLIGHT].peak,
            tc_mem_stats[TC_MEM_STAGE_DRIVER_PREFLIGHT].lines_scanned,
            tc_mem_stats[TC_MEM_STAGE_DRIVER_PREFLIGHT].nallocations);
    fprintf(out, "\"vectors\":{\"tokens\":{\"count\":%" PRIu64
            ",\"chunks\":%" PRIu64 ",\"growths\":%" PRIu64
            ",\"copied_bytes\":%" PRIu64 "},",
            vectors[TC_MEM_VECTOR_TOKENS].count,
            vectors[TC_MEM_VECTOR_TOKENS].count == 0 ? 0u :
                vectors[TC_MEM_VECTOR_TOKENS].growths + 1u,
            vectors[TC_MEM_VECTOR_TOKENS].growths,
            vectors[TC_MEM_VECTOR_TOKENS].copied);
    fprintf(out, "\"parse_body\":{\"count\":%" PRIu64 ",\"chunks\":%" PRIu64
            ",\"growths\":%" PRIu64 ",\"copied_bytes\":%" PRIu64 "},",
            vectors[TC_MEM_VECTOR_PARSE_BODY].count,
            vectors[TC_MEM_VECTOR_PARSE_BODY].count == 0 ? 0u :
                vectors[TC_MEM_VECTOR_PARSE_BODY].growths + 1u,
            vectors[TC_MEM_VECTOR_PARSE_BODY].growths,
            vectors[TC_MEM_VECTOR_PARSE_BODY].copied);
    fprintf(out, "\"parse_other\":{\"count\":%" PRIu64 ",\"chunks\":%" PRIu64
            ",\"growths\":%" PRIu64 ",\"copied_bytes\":%" PRIu64 "},",
            vectors[TC_MEM_VECTOR_PARSE_OTHER].count,
            vectors[TC_MEM_VECTOR_PARSE_OTHER].count == 0 ? 0u :
                vectors[TC_MEM_VECTOR_PARSE_OTHER].growths + 1u,
            vectors[TC_MEM_VECTOR_PARSE_OTHER].growths,
            vectors[TC_MEM_VECTOR_PARSE_OTHER].copied);
    fprintf(out, "\"parse_args\":{\"count\":%" PRIu64
            ",\"inline_hits\":%" PRIu64 ",\"spills\":%" PRIu64
            ",\"copied_bytes\":%" PRIu64 "}},",
            vectors[TC_MEM_VECTOR_PARSE_ARGS].count,
            vectors[TC_MEM_VECTOR_PARSE_ARGS].inline_hits,
            vectors[TC_MEM_VECTOR_PARSE_ARGS].count -
                vectors[TC_MEM_VECTOR_PARSE_ARGS].inline_hits,
            vectors[TC_MEM_VECTOR_PARSE_ARGS].copied);
    fprintf(out, "\"sem_di\":{\"candidate_locals\":%" PRIu64
            ",\"blocks\":%" PRIu64 ",\"pool_bytes\":%" PRIu64
            ",\"linear_fast_path\":%s},\"cli_arena_peak_bytes\":%" PRIu64
            ",\"frontend_performance\":",
            di->candidate_locals, di->blocks, di->pool_bytes,
            di->linear_fast_path ? "true" : "false", tc_mem_global_peak());
    tc_perf_stats_write_json(out);
    fputs("}\n", out);
    failed = ferror(out) != 0;
    if (fclose(out) != 0) {
        failed = 1;
    }
    if (!failed && rename(temporary, path) == 0) {
        free(temporary);
        return;
    }
    unlink(temporary);
    free(temporary);
}

void tc_mem_stats_register_flush(void) {
    static int registered;
    if (!registered) {
        registered = 1;
        (void)atexit(tc_mem_stats_flush);
    }
}

#endif
