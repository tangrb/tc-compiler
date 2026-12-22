#ifndef TC_FRONTEND_MEM_STATS_H
#define TC_FRONTEND_MEM_STATS_H

#include <stddef.h>
#include <stdint.h>

#ifdef TC_FRONTEND_MEMORY_STATS

typedef enum {
    TC_MEM_STAGE_LEX = 0,
    TC_MEM_STAGE_PARSE,
    TC_MEM_STAGE_SEM,
    TC_MEM_STAGE_CT,
    TC_MEM_STAGE_IR_BUILD,
    TC_MEM_STAGE_IR_FROZEN,
    TC_MEM_STAGE_DRIVER_PREFLIGHT,
    TC_MEM_STAGE_COUNT
} TcMemStage;

typedef struct {
    uint64_t requested;
    uint64_t reserved;
    uint64_t live;
    uint64_t peak;
    uint64_t copied;
    uint64_t nallocations;
    uint64_t suballocations;
    uint64_t lines_scanned;
} TcMemStageStats;

typedef enum {
    TC_MEM_VECTOR_PARSE_OTHER = 0,
    TC_MEM_VECTOR_TOKENS,
    TC_MEM_VECTOR_PARSE_BODY,
    TC_MEM_VECTOR_PARSE_ARGS,
    TC_MEM_VECTOR_COUNT
} TcMemVectorKind;

typedef struct {
    uint64_t count;
    uint64_t growths;
    uint64_t copied;
    uint64_t inline_hits;
} TcMemVectorStats;

typedef struct {
    uint64_t candidate_locals;
    uint64_t blocks;
    uint64_t pool_bytes;
    int linear_fast_path;
} TcMemDiStats;

typedef enum {
    TC_MEM_LIFECYCLE_SEM_SCRATCH = 0,
    TC_MEM_LIFECYCLE_FUNCTION_SCRATCH,
    TC_MEM_LIFECYCLE_CT,
    TC_MEM_LIFECYCLE_IR_BUILDER,
    TC_MEM_LIFECYCLE_COUNT
} TcMemLifecycleKind;

typedef struct {
    uint64_t released_bytes[TC_MEM_LIFECYCLE_COUNT];
    uint64_t parse_released_modules;
} TcMemLifecycleStats;

void tc_mem_stats_reset(void);
void tc_mem_stats_set_stage(TcMemStage stage);
TcMemStage tc_mem_stats_stage(void);
void tc_mem_stats_request(size_t size);
void tc_mem_stats_block_alloc(size_t payload, TcMemStage stage);
void tc_mem_stats_block_free(size_t payload, TcMemStage stage);
void tc_mem_stats_copy(size_t size);
const TcMemStageStats *tc_mem_stats_snapshot(void);
const TcMemVectorStats *tc_mem_vector_snapshot(void);
const TcMemDiStats *tc_mem_di_snapshot(void);
const TcMemLifecycleStats *tc_mem_stats_lifecycle_snapshot(void);
void tc_mem_stats_lifecycle_release(TcMemLifecycleKind kind, uint64_t bytes);
void tc_mem_stats_lifecycle_parse_released(size_t modules);
uint64_t tc_mem_global_peak(void);
void tc_mem_stats_vector_push(TcMemVectorKind kind);
void tc_mem_stats_vector_inline_hit(void);
void tc_mem_stats_vector_growth(TcMemVectorKind kind, size_t copied);
void tc_mem_stats_di(size_t candidate_locals, size_t blocks, size_t pool_bytes,
                     int linear_fast_path);
void tc_mem_stats_preflight_line(void);
void tc_mem_stats_register_flush(void);
int tc_mem_stats_output_is_input(int fd);

#endif

#endif
