/* TC 0.0.49 optimization report DTO and contract (design §9).
 *
 * Host-only observation data.  This module is linked into tc_core and never
 * into a target runtime archive.
 */
#ifndef TC_BACKEND_COMMON_OPT_REPORT_H
#define TC_BACKEND_COMMON_OPT_REPORT_H

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

#include "ir/ir.h"

typedef enum {
    TC_BE_FRAME_OMITTED = 0,
    TC_BE_FRAME_INLINE,
    TC_BE_FRAME_HELPER
} TcBeFrameRegistry;

typedef struct {
    const char *symbol;
    const char *source_name;
    TcBeFrameRegistry frame_registry;
    int frame_pointer;
    int leaf;
    const char *saved_mask;
    uint64_t outgoing_bytes;
    uint64_t native_float_ops;
    uint64_t software_arithmetic_ops;
    uint64_t trap_fallbacks;
    uint64_t helper_fallbacks;
    const uint32_t *reasons;
    size_t nreasons;
} TcBeOptFunction;

#define TC_BE_OPT_MAX_REASONS 24u

typedef struct {
    const char *schema;
    const char *toolchain_version;
    const char *language_version;
    uint64_t contract_version;
    const char *profile;
    const char *optimization_level;
    int checked;
    int debug;
    const TcBeOptFunction *functions;
    size_t nfunctions;
} TcBeOptReport;

typedef struct {
    TcBeOptReport report;
    const TcIR *ir;
    TcBeOptFunction *functions;
    uint32_t (*reasons)[TC_BE_OPT_MAX_REASONS];
    char (*symbols)[32];
    char (*saved_masks)[32];
    size_t capacity;
    size_t current;
} TcBeOptCollector;

int tc_be_opt_collector_init(TcBeOptCollector *collector, const TcIR *ir,
                             const TcPlatformProfile *profile,
                             const char *optimization_level, int checked,
                             int debug);
void tc_be_opt_collector_destroy(TcBeOptCollector *collector);
int tc_be_opt_collector_begin(TcBeOptCollector *collector, size_t unit_index,
                              TcBeFrameRegistry registry, int frame_pointer,
                              int leaf, uint64_t saved_mask,
                              uint64_t outgoing_bytes);
TcBeOptFunction *tc_be_opt_collector_current(TcBeOptCollector *collector);
void tc_be_opt_collector_reason(TcBeOptCollector *collector, uint32_t id);
void tc_be_opt_collector_instruction(TcBeOptCollector *collector,
                                     const TcInstr *instr);

const char *tc_be_opt_reason_symbol(uint32_t id);
int tc_be_opt_reason_id(const char *symbol, uint32_t *out_id);

/* Returns 0 when valid, 1 otherwise; error receives a stable static string. */
int tc_be_opt_report_validate(const TcBeOptReport *report, const char **error);
/* Writes the fixed-order tc-opt-report-v1 JSON document.  Returns 0 on success. */
int tc_be_opt_report_write_json(FILE *stream, const TcBeOptReport *report);

#endif /* TC_BACKEND_COMMON_OPT_REPORT_H */
