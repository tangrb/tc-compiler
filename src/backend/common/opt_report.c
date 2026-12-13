#include "backend/common/opt_report.h"

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "base/version.h"
#include "backend/common/target_caps.h"

typedef struct {
    uint32_t id;
    const char *symbol;
} TcBeReason;

static const TcBeReason reasons[] = {
    {1, "FIELD_MIN_WIDTH"},
    {2, "FIELD_COMPACT"},
    {3, "FIELD_UNALIGNED_NATIVE"},
    {4, "FIELD_UNALIGNED_BYTES"},
    {5, "COPY_INLINE_1_16"},
    {6, "FRAME_NO_ESCAPE"},
    {7, "FRAME_INLINE_REGISTRY"},
    {8, "FRAME_HELPER_REGISTRY"},
    {9, "FRAME_POINTER_KEPT"},
    {10, "LEAF_NO_LR_SAVE"},
    {11, "SAVED_MASK_MINIMAL"},
    {12, "STATIC_BASE_OMITTED"},
    {13, "OUTGOING_BUDGET"},
    {14, "FP_HARDWARE_F32"},
    {15, "FP_HARDWARE_F64"},
    {16, "FP_STRICT_TRAP_ORACLE"},
    {17, "FP_MOD_HELPER"},
    {101, "TC_BE_OPT_FRAME_UNSAFE"},
    {102, "TC_BE_OPT_FP_UNSUPPORTED"},
    {103, "TC_BE_OPT_LOWERING_UNSUPPORTED"},
    {201, "TC_BE_OPT_FACT_MISMATCH"},
    {202, "TC_BE_OPT_LAYOUT_MISMATCH"},
    {203, "TC_BE_OPT_REPORT_INVALID"},
};

static int fail(const char **error, const char *message) {
    if (error != NULL) {
        *error = message;
    }
    return 1;
}

int tc_be_opt_collector_init(TcBeOptCollector *collector, const TcIR *ir,
                             const TcPlatformProfile *profile,
                             const char *optimization_level, int checked,
                             int debug) {
    size_t capacity;
    if (collector == NULL || ir == NULL || profile == NULL ||
        profile->target == NULL || profile->target->name == NULL ||
        optimization_level == NULL) {
        return 1;
    }
    memset(collector, 0, sizeof(*collector));
    capacity = ir->nunits != 0 ? ir->nunits : 1u;
    collector->functions = calloc(capacity, sizeof(*collector->functions));
    collector->reasons = calloc(capacity, sizeof(*collector->reasons));
    collector->symbols = calloc(capacity, sizeof(*collector->symbols));
    collector->saved_masks = calloc(capacity, sizeof(*collector->saved_masks));
    if (collector->functions == NULL || collector->reasons == NULL ||
        collector->symbols == NULL || collector->saved_masks == NULL) {
        tc_be_opt_collector_destroy(collector);
        return 1;
    }
    collector->ir = ir;
    collector->capacity = capacity;
    collector->report.schema = "tc-opt-report-v1";
    collector->report.toolchain_version = TC_TOOLCHAIN_VERSION;
    collector->report.language_version = TC_LANGUAGE_VERSION;
    collector->report.contract_version = TC_CONTRACT_VERSION;
    collector->report.profile = profile->target->name;
    collector->report.optimization_level = optimization_level;
    collector->report.checked = checked != 0;
    collector->report.debug = debug != 0;
    collector->report.functions = collector->functions;
    return 0;
}

void tc_be_opt_collector_destroy(TcBeOptCollector *collector) {
    if (collector == NULL) {
        return;
    }
    free(collector->functions);
    free(collector->reasons);
    free(collector->symbols);
    free(collector->saved_masks);
    memset(collector, 0, sizeof(*collector));
}

int tc_be_opt_collector_begin(TcBeOptCollector *collector, size_t unit_index,
                              TcBeFrameRegistry registry, int frame_pointer,
                              int leaf, uint64_t saved_mask,
                              uint64_t outgoing_bytes) {
    TcBeOptFunction *function;
    const TcUnit *unit;
    if (collector == NULL || unit_index >= collector->capacity ||
        unit_index >= collector->ir->nunits) {
        return 1;
    }
    unit = &collector->ir->units[unit_index];
    function = &collector->functions[unit_index];
    memset(function, 0, sizeof(*function));
    if (unit->func_id == TC_UNIT_TOP_LEVEL) {
        snprintf(collector->symbols[unit_index],
                 sizeof(collector->symbols[unit_index]), "tc_main");
        function->source_name = "<program>";
    } else {
        snprintf(collector->symbols[unit_index],
                 sizeof(collector->symbols[unit_index]), "tc_function_%u",
                 (unsigned)unit->func_id);
        function->source_name = unit->func_id < collector->ir->nfuncs
                                    ? collector->ir->funcs[unit->func_id].name
                                    : "<function>";
    }
    snprintf(collector->saved_masks[unit_index],
             sizeof(collector->saved_masks[unit_index]), "0x%llx",
             (unsigned long long)saved_mask);
    function->symbol = collector->symbols[unit_index];
    function->saved_mask = collector->saved_masks[unit_index];
    function->frame_registry = registry;
    function->frame_pointer = frame_pointer != 0;
    function->leaf = leaf != 0;
    function->outgoing_bytes = outgoing_bytes;
    function->reasons = collector->reasons[unit_index];
    collector->current = unit_index + 1u;
    collector->report.nfunctions = collector->current;
    return 0;
}

TcBeOptFunction *tc_be_opt_collector_current(TcBeOptCollector *collector) {
    if (collector == NULL || collector->current == 0) {
        return NULL;
    }
    return &collector->functions[collector->current - 1u];
}

void tc_be_opt_collector_reason(TcBeOptCollector *collector, uint32_t id) {
    TcBeOptFunction *function = tc_be_opt_collector_current(collector);
    size_t i;
    if (function == NULL || tc_be_opt_reason_symbol(id) == NULL) {
        return;
    }
    {
        uint32_t *items = collector->reasons[collector->current - 1u];
        for (i = 0; i < function->nreasons; i++) {
            if (items[i] == id) {
                return;
            }
        }
        if (function->nreasons >= TC_BE_OPT_MAX_REASONS) {
            return;
        }
        i = function->nreasons;
        while (i != 0 && items[i - 1u] > id) {
            items[i] = items[i - 1u];
            i--;
        }
        items[i] = id;
        function->nreasons++;
    }
}

static const TcType *instruction_source_type(const TcBeOptCollector *collector,
                                               const TcInstr *instr) {
    const TcOperand *operand;
    const TcUnit *unit;
    if (instr == NULL || instr->nargs == 0 || collector == NULL ||
        collector->current == 0) {
        return NULL;
    }
    operand = &instr->args[0].value;
    if (operand->kind == TC_OP_CONST) {
        return operand->konst.type;
    }
    if (operand->kind == TC_OP_VREG) {
        unit = &collector->ir->units[collector->current - 1u];
        if (operand->vreg < unit->nvregs) {
            return unit->vreg_types[operand->vreg];
        }
    }
    if (operand->kind == TC_OP_FIELD) {
        const TcType *type;
        size_t i;
        unit = &collector->ir->units[collector->current - 1u];
        if (operand->field.base >= unit->nvregs) {
            return NULL;
        }
        type = unit->vreg_types[operand->field.base];
        for (i = 0; i < operand->field.nfields; i++) {
            const TcStructDef *def;
            if (type == NULL || type->tag != TC_TY_STRUCT ||
                type->struct_.struct_id >= collector->ir->nstructs) {
                return NULL;
            }
            def = &collector->ir->structs[type->struct_.struct_id];
            if (operand->field.fields[i] >= def->nfields) {
                return NULL;
            }
            type = def->fields[operand->field.fields[i]].type;
        }
        return type;
    }
    return NULL;
}

void tc_be_opt_collector_instruction(TcBeOptCollector *collector,
                                     const TcInstr *instr) {
    TcBeOptFunction *function = tc_be_opt_collector_current(collector);
    TcBeTargetCaps caps;
    const TcType *type = instr != NULL ? instr->type : NULL;
    const TcType *source;
    int native = 0;
    int required = 0;
    if (function == NULL || type == NULL ||
        (type->tag != TC_TY_F32 && type->tag != TC_TY_F64) ||
        tc_be_target_caps(collector->ir->profile, &caps) != 0) {
        return;
    }
    native = type->tag == TC_TY_F32 ? caps.f32_native : caps.f64_native;
    required = type->tag == TC_TY_F32 ? caps.f32_required : caps.f64_required;
    switch (instr->op) {
    case TC_ADD:
    case TC_SUB:
    case TC_MUL:
    case TC_DIV:
        if (native) {
            function->native_float_ops++;
            function->helper_fallbacks++;
            tc_be_opt_collector_reason(collector, type->tag == TC_TY_F32 ? 14u : 15u);
            if (instr->mode == TC_STRICT) {
                function->trap_fallbacks++;
                tc_be_opt_collector_reason(collector, 16u);
            }
        } else if (required) {
            function->software_arithmetic_ops++;
            function->helper_fallbacks++;
            tc_be_opt_collector_reason(collector, 102u);
        } else {
            tc_be_opt_collector_reason(collector, 102u);
        }
        break;
    case TC_MOD:
        function->helper_fallbacks++;
        tc_be_opt_collector_reason(collector, 17u);
        break;
    case TC_EQ:
    case TC_NE:
    case TC_LT:
    case TC_LE:
    case TC_GT:
    case TC_GE:
        if (native) {
            function->native_float_ops++;
            function->helper_fallbacks++;
            tc_be_opt_collector_reason(collector, type->tag == TC_TY_F32 ? 14u : 15u);
        } else if (required) {
            function->software_arithmetic_ops++;
            function->helper_fallbacks++;
            tc_be_opt_collector_reason(collector, 102u);
        } else {
            tc_be_opt_collector_reason(collector, 102u);
        }
        break;
    case TC_ABS:
    case TC_NEG:
        function->native_float_ops++;
        if (type->tag == TC_TY_F32 || caps.f64_native) {
            tc_be_opt_collector_reason(collector, type->tag == TC_TY_F32 ? 14u : 15u);
        }
        break;
    case TC_CAST:
        source = instruction_source_type(collector, instr);
        if (source != NULL &&
            (source->tag == TC_TY_F32 || source->tag == TC_TY_F64)) {
            int source_native = source->tag == TC_TY_F32 ? caps.f32_native
                                                         : caps.f64_native;
            if (source->tag == type->tag) {
                if (source_native) {
                    function->native_float_ops++;
                    tc_be_opt_collector_reason(collector,
                                               type->tag == TC_TY_F32 ? 14u : 15u);
                } else {
                    tc_be_opt_collector_reason(collector, 102u);
                }
            } else if (native && source_native) {
                function->native_float_ops++;
                function->helper_fallbacks++;
                tc_be_opt_collector_reason(collector,
                                           type->tag == TC_TY_F32 ? 14u : 15u);
            } else {
                tc_be_opt_collector_reason(collector, 102u);
            }
        }
        break;
    default:
        break;
    }
}

const char *tc_be_opt_reason_symbol(uint32_t id) {
    size_t i;
    for (i = 0; i < sizeof(reasons) / sizeof(reasons[0]); i++) {
        if (reasons[i].id == id) {
            return reasons[i].symbol;
        }
    }
    return NULL;
}

int tc_be_opt_reason_id(const char *symbol, uint32_t *out_id) {
    size_t i;
    if (symbol == NULL || out_id == NULL) {
        return 1;
    }
    for (i = 0; i < sizeof(reasons) / sizeof(reasons[0]); i++) {
        if (strcmp(symbol, reasons[i].symbol) == 0) {
            *out_id = reasons[i].id;
            return 0;
        }
    }
    return 1;
}

static int valid_profile(const char *profile) {
    return profile != NULL &&
        (strcmp(profile, "aarch64-linux-user") == 0 ||
         strcmp(profile, "aarch64-baremetal") == 0 ||
         strcmp(profile, "arm32-baremetal") == 0 ||
         strcmp(profile, "riscv32-baremetal") == 0);
}

static uint64_t allowed_saved_mask(const char *profile) {
    uint64_t mask = 0;
    if (strcmp(profile, "aarch64-linux-user") == 0 ||
        strcmp(profile, "aarch64-baremetal") == 0) {
        unsigned bit;
        for (bit = 19; bit <= 28; bit++) {
            mask |= UINT64_C(1) << bit;
        }
    } else if (strcmp(profile, "arm32-baremetal") == 0) {
        unsigned bit;
        for (bit = 4; bit <= 11; bit++) {
            mask |= UINT64_C(1) << bit;
        }
    } else {
        mask |= (UINT64_C(1) << 8) | (UINT64_C(1) << 9);
        mask |= ((UINT64_C(1) << 10) - 1u) << 18;
    }
    return mask;
}

static int parse_saved_mask(const char *text, uint64_t *out_mask) {
    uint64_t value = 0;
    const unsigned char *cursor = (const unsigned char *)text;
    if (cursor == NULL || cursor[0] != '0' || cursor[1] != 'x') {
        return 1;
    }
    cursor += 2;
    if (*cursor == '\0') {
        return 1;
    }
    if (*cursor == '0') {
        cursor++;
        if (*cursor != '\0') {
            return 1;
        }
        *out_mask = 0;
        return 0;
    }
    while (*cursor != '\0') {
        unsigned digit;
        if (*cursor >= '0' && *cursor <= '9') {
            digit = (unsigned)(*cursor - '0');
        } else if (*cursor >= 'a' && *cursor <= 'f') {
            digit = (unsigned)(*cursor - 'a') + 10u;
        } else {
            return 1;
        }
        if (value > (UINT64_MAX - digit) / 16u) {
            return 1;
        }
        value = value * 16u + digit;
        cursor++;
    }
    *out_mask = value;
    return 0;
}

static int valid_symbol(const char *symbol) {
    const unsigned char *cursor;
    if (symbol == NULL) {
        return 0;
    }
    if (strcmp(symbol, "tc_main") == 0) {
        return 1;
    }
    if (strncmp(symbol, "tc_function_", 12) != 0) {
        return 0;
    }
    cursor = (const unsigned char *)symbol + 12;
    if (*cursor == '\0') {
        return 0;
    }
    while (*cursor != '\0') {
        if (*cursor < '0' || *cursor > '9') {
            return 0;
        }
        cursor++;
    }
    return 1;
}

int tc_be_opt_report_validate(const TcBeOptReport *report, const char **error) {
    size_t i;
    if (error != NULL) {
        *error = NULL;
    }
    if (report == NULL) {
        return fail(error, "report is null");
    }
    if (report->schema == NULL || strcmp(report->schema, "tc-opt-report-v1") != 0) {
        return fail(error, "invalid schema");
    }
    if (report->toolchain_version == NULL || report->toolchain_version[0] == '\0' ||
        report->language_version == NULL || report->language_version[0] == '\0') {
        return fail(error, "missing version identity");
    }
    if (report->contract_version != 1 && report->contract_version != 2) {
        return fail(error, "invalid contract version");
    }
    if (!valid_profile(report->profile)) {
        return fail(error, "invalid profile");
    }
    if (report->optimization_level == NULL ||
        (strcmp(report->optimization_level, "O0") != 0 &&
         strcmp(report->optimization_level, "O2") != 0)) {
        return fail(error, "invalid optimization level");
    }
    if (report->nfunctions != 0 && report->functions == NULL) {
        return fail(error, "functions array is null");
    }
    for (i = 0; i < report->nfunctions; i++) {
        const TcBeOptFunction *function = &report->functions[i];
        uint64_t saved_mask;
        size_t j;
        if (!valid_symbol(function->symbol)) {
            return fail(error, "invalid function symbol");
        }
        if (function->source_name == NULL || function->source_name[0] == '\0') {
            return fail(error, "invalid source name");
        }
        if (strcmp(function->symbol, "tc_main") == 0 &&
            strcmp(function->source_name, "<program>") != 0) {
            return fail(error, "top-level source name must be <program>");
        }
        if (function->frame_registry < TC_BE_FRAME_OMITTED ||
            function->frame_registry > TC_BE_FRAME_HELPER) {
            return fail(error, "invalid frame registry");
        }
        if (parse_saved_mask(function->saved_mask, &saved_mask) != 0) {
            return fail(error, "invalid saved mask encoding");
        }
        if ((saved_mask & ~allowed_saved_mask(report->profile)) != 0) {
            return fail(error, "saved mask exceeds profile register set");
        }
        if (function->nreasons != 0 && function->reasons == NULL) {
            return fail(error, "reasons array is null");
        }
        for (j = 0; j < function->nreasons; j++) {
            uint32_t id = function->reasons[j];
            if (tc_be_opt_reason_symbol(id) == NULL) {
                return fail(error, "unknown reason code");
            }
            if (j != 0 && id <= function->reasons[j - 1]) {
                return fail(error, "reasons are not strictly increasing");
            }
            if (strcmp(report->profile, "arm32-baremetal") == 0 && id == 15) {
                return fail(error, "ARM32 F64 hardware reason is forbidden");
            }
        }
        for (j = 0; j < i; j++) {
            if (strcmp(function->symbol, report->functions[j].symbol) == 0) {
                return fail(error, "duplicate function symbol");
            }
        }
    }
    return 0;
}

static int put(FILE *stream, const char *format, ...) {
    va_list args;
    int result;
    va_start(args, format);
    result = vfprintf(stream, format, args);
    va_end(args);
    return result < 0 ? 1 : 0;
}

static int json_string(FILE *stream, const char *text) {
    const unsigned char *cursor = (const unsigned char *)text;
    if (fputc('"', stream) == EOF) {
        return 1;
    }
    while (*cursor != '\0') {
        switch (*cursor) {
        case '"':
            if (fputs("\\\"", stream) == EOF) return 1;
            break;
        case '\\':
            if (fputs("\\\\", stream) == EOF) return 1;
            break;
        case '\b':
            if (fputs("\\b", stream) == EOF) return 1;
            break;
        case '\f':
            if (fputs("\\f", stream) == EOF) return 1;
            break;
        case '\n':
            if (fputs("\\n", stream) == EOF) return 1;
            break;
        case '\r':
            if (fputs("\\r", stream) == EOF) return 1;
            break;
        case '\t':
            if (fputs("\\t", stream) == EOF) return 1;
            break;
        default:
            if (*cursor < 0x20u) {
                if (put(stream, "\\u%04x", (unsigned)*cursor) != 0) return 1;
            } else if (fputc(*cursor, stream) == EOF) {
                return 1;
            }
            break;
        }
        cursor++;
    }
    return fputc('"', stream) == EOF ? 1 : 0;
}

int tc_be_opt_report_write_json(FILE *stream, const TcBeOptReport *report) {
    const char *error = NULL;
    size_t i;
    if (stream == NULL || tc_be_opt_report_validate(report, &error) != 0) {
        return 1;
    }
    if (put(stream, "{\n  \"schema\": ") != 0 ||
        json_string(stream, report->schema) != 0 ||
        put(stream, ",\n  \"toolchain_version\": ") != 0 ||
        json_string(stream, report->toolchain_version) != 0 ||
        put(stream, ",\n  \"language_version\": ") != 0 ||
        json_string(stream, report->language_version) != 0 ||
        put(stream, ",\n  \"contract_version\": %llu,\n",
            (unsigned long long)report->contract_version) != 0 ||
        put(stream, "  \"profile\": ") != 0 ||
        json_string(stream, report->profile) != 0 ||
        put(stream, ",\n  \"optimization_level\": ") != 0 ||
        json_string(stream, report->optimization_level) != 0 ||
        put(stream, ",\n  \"checked\": %s,\n  \"debug\": %s,\n  \"functions\": [",
            report->checked ? "true" : "false",
            report->debug ? "true" : "false") != 0) {
        return 1;
    }
    for (i = 0; i < report->nfunctions; i++) {
        const TcBeOptFunction *function = &report->functions[i];
        size_t j;
        if (i != 0 && put(stream, ",") != 0) {
            return 1;
        }
        if (put(stream, "\n    {\n      \"symbol\": ") != 0 ||
            json_string(stream, function->symbol) != 0 ||
            put(stream, ",\n      \"source_name\": ") != 0 ||
            json_string(stream, function->source_name) != 0 ||
            put(stream, ",\n      \"frame_registry\": ") != 0 ||
            json_string(stream, function->frame_registry == TC_BE_FRAME_OMITTED
                                 ? "omitted"
                                 : function->frame_registry == TC_BE_FRAME_INLINE
                                       ? "inline"
                                       : "helper") != 0 ||
            put(stream, ",\n      \"frame_pointer\": %s,\n      \"leaf\": %s,\n",
                function->frame_pointer ? "true" : "false",
                function->leaf ? "true" : "false") != 0 ||
            put(stream, "      \"saved_mask\": ") != 0 ||
            json_string(stream, function->saved_mask) != 0 ||
            put(stream, ",\n      \"outgoing_bytes\": %llu,\n",
                (unsigned long long)function->outgoing_bytes) != 0 ||
            put(stream, "      \"native_float_ops\": %llu,\n",
                (unsigned long long)function->native_float_ops) != 0 ||
            put(stream, "      \"software_arithmetic_ops\": %llu,\n",
                (unsigned long long)function->software_arithmetic_ops) != 0 ||
            put(stream, "      \"trap_fallbacks\": %llu,\n",
                (unsigned long long)function->trap_fallbacks) != 0 ||
            put(stream, "      \"helper_fallbacks\": %llu,\n      \"reasons\": [",
                (unsigned long long)function->helper_fallbacks) != 0) {
            return 1;
        }
        for (j = 0; j < function->nreasons; j++) {
            if ((j != 0 && put(stream, ", ") != 0) ||
                json_string(stream, tc_be_opt_reason_symbol(function->reasons[j])) != 0) {
                return 1;
            }
        }
        if (put(stream, "]\n    }") != 0) {
            return 1;
        }
    }
    if (put(stream, "\n  ]\n}\n") != 0) {
        return 1;
    }
    return fflush(stream) == 0 ? 0 : 1;
}
