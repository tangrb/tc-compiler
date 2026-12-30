#define _POSIX_C_SOURCE 200809L

#include <stdio.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

#include "backend/common/frame_analysis.h"
#include "backend/common/opt_facts.h"
#include "backend/common/opt_report.h"
#include "backend/common/target_caps.h"
#include "ir/type.h"
#include "runtime/profile.h"

static unsigned checks;
static unsigned failures;

#define CHECK(condition) do { \
    checks++; \
    if (!(condition)) { \
        failures++; \
        fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition); \
    } \
} while (0)

static void test_target_caps(void) {
    TcPlatformProfile profile;
    TcBeTargetCaps caps;
    CHECK(tc_profile_init_aarch64_linux_user(&profile) == 1);
    CHECK(tc_be_target_caps(&profile, &caps) == 0);
    CHECK(caps.f32_native && caps.f64_native);
    CHECK(caps.f32_required && caps.f64_required);
    CHECK(caps.unaligned == TC_BE_UNALIGN_NATIVE);
    CHECK(caps.fp_registers == 8);
    CHECK(tc_profile_init_aarch64_baremetal(&profile) == 1);
    CHECK(tc_be_target_caps(&profile, &caps) == 0);
    CHECK(caps.f32_native && caps.f64_native);
    CHECK(tc_profile_init_arm32_baremetal(&profile) == 1);
    CHECK(tc_be_target_caps(&profile, &caps) == 0);
    CHECK(caps.f32_native && !caps.f64_native);
    CHECK(caps.f32_required && !caps.f64_required);
    CHECK(caps.unaligned == TC_BE_UNALIGN_SPLIT);
    CHECK(caps.fp_registers == 16);
    CHECK(tc_profile_init_riscv32_baremetal(&profile) == 1);
    CHECK(tc_be_target_caps(&profile, &caps) == 0);
    CHECK(caps.f32_native && caps.f64_native);
    CHECK(caps.f32_required && caps.f64_required);
    CHECK(caps.unaligned == TC_BE_UNALIGN_CHECK_BYTES);
    CHECK(caps.fp_registers == 32);
    CHECK(tc_be_target_caps(NULL, &caps) != 0);
}

static void test_opt_facts(void) {
    TcType i8 = {0}, i16 = {0}, i32 = {0}, i64 = {0}, usize = {0};
    TcType ptr = {0}, f32 = {0}, f64 = {0}, boolean = {0}, aggregate = {0};
    TcBeOptFacts facts;
    i8.tag = TC_TY_I8;
    i16.tag = TC_TY_I16;
    i32.tag = TC_TY_I32;
    i64.tag = TC_TY_I64;
    usize.tag = TC_TY_USIZE;
    ptr.tag = TC_TY_PTR;
    f32.tag = TC_TY_F32;
    f64.tag = TC_TY_F64;
    boolean.tag = TC_TY_BOOL;
    aggregate.tag = TC_TY_STRUCT;

    tc_be_opt_facts_scalar(&i8, 32, &facts);
    CHECK(facts.width == 1 && facts.address_source == TC_BE_ADDR_UNKNOWN);
    tc_be_opt_facts_scalar(&i16, 64, &facts);
    CHECK(facts.width == 2);
    tc_be_opt_facts_scalar(&i32, 32, &facts);
    CHECK(facts.width == 4);
    tc_be_opt_facts_scalar(&i64, 32, &facts);
    CHECK(facts.width == 8);
    tc_be_opt_facts_scalar(&usize, 32, &facts);
    CHECK(facts.width == 4);
    tc_be_opt_facts_scalar(&usize, 64, &facts);
    CHECK(facts.width == 8);
    tc_be_opt_facts_scalar(&ptr, 32, &facts);
    CHECK(facts.width == 4);
    tc_be_opt_facts_scalar(&ptr, 64, &facts);
    CHECK(facts.width == 8);
    tc_be_opt_facts_scalar(&f32, 32, &facts);
    CHECK(facts.width == 4);
    tc_be_opt_facts_scalar(&f64, 32, &facts);
    CHECK(facts.width == 8);
    tc_be_opt_facts_scalar(&boolean, 32, &facts);
    CHECK(facts.width == 1 && facts.bool_value);
    tc_be_opt_facts_scalar(&aggregate, 32, &facts);
    CHECK(facts.width == 0);

    tc_be_opt_facts_scalar(&i32, 32, &facts);
    facts.address_source = TC_BE_ADDR_DIRECT_FRAME;
    facts.bounds_proven = 1;
    facts.writable = 1;
    facts.region_permission = TC_BE_REGION_NORMAL;
    CHECK(tc_be_opt_facts_direct_access(&facts, 0));
    CHECK(tc_be_opt_facts_direct_access(&facts, 1));
    facts.writable = 0;
    CHECK(!tc_be_opt_facts_direct_access(&facts, 1));
    facts.writable = 1;
    facts.checked = 1;
    CHECK(!tc_be_opt_facts_direct_access(&facts, 0));
    facts.inline_shadow_check_available = 1;
    CHECK(tc_be_opt_facts_direct_access(&facts, 0));
    facts.volatile_access = 1;
    CHECK(!tc_be_opt_facts_direct_access(&facts, 0));
    facts.native_volatile_supported = 1;
    CHECK(tc_be_opt_facts_direct_access(&facts, 0));
    facts.address_source = TC_BE_ADDR_UNKNOWN;
    CHECK(!tc_be_opt_facts_direct_access(&facts, 0));
}

static void test_frame_analysis(void) {
    TcPlatformProfile profile;
    TcType i32 = {0};
    TcObject objects[2];
    const TcType *vreg_types[1];
    uint32_t vreg_objects[1];
    TcInstr call;
    TcBlock block;
    TcUnit unit;
    TcIR ir;
    TcBeFrameFacts facts;

    i32.tag = TC_TY_I32;
    memset(objects, 0, sizeof(objects));
    objects[0].id = 0u;
    objects[0].region = TC_REG_FRAME;
    objects[1].id = 1u;
    objects[1].region = TC_REG_STATIC;
    vreg_types[0] = &i32;
    vreg_objects[0] = 0u;
    memset(&call, 0, sizeof(call));
    call.op = TC_CALL;
    memset(&block, 0, sizeof(block));
    memset(&unit, 0, sizeof(unit));
    unit.func_id = TC_UNIT_TOP_LEVEL;
    unit.blocks = &block;
    unit.nblocks = 1u;
    unit.vreg_types = vreg_types;
    unit.nvregs = 1u;
    unit.vreg_objects = vreg_objects;
    unit.nvreg_objects = 1u;
    memset(&ir, 0, sizeof(ir));
    ir.objects = objects;
    ir.nobjects = 2u;

    CHECK(tc_profile_init_aarch64_baremetal(&profile) == 1);
    profile.checked_build = 1;
    tc_be_frame_analysis_unit(&profile, &ir, &unit, &facts);
    CHECK(facts.registry_required);
    CHECK(facts.checked_shadow_required);
    CHECK(!facts.frame_pointer_candidate);
    CHECK(!facts.static_base_required);

    profile.checked_build = 0;
    tc_be_frame_analysis_unit(&profile, &ir, &unit, &facts);
    CHECK(!facts.registry_required);
    CHECK(!facts.checked_shadow_required);
    CHECK(!facts.frame_pointer_candidate);
    CHECK(!facts.static_base_required);

    block.instrs = &call;
    block.n = 1u;
    tc_be_frame_analysis_unit(&profile, &ir, &unit, &facts);
    CHECK(facts.registry_required);
    CHECK(!facts.checked_shadow_required);
    CHECK(facts.frame_pointer_candidate);
    CHECK(!facts.static_base_required);

    block.n = 0u;
    objects[0].region = TC_REG_STATIC;
    tc_be_frame_analysis_unit(&profile, &ir, &unit, &facts);
    CHECK(!facts.registry_required);
    CHECK(!facts.checked_shadow_required);
    CHECK(!facts.frame_pointer_candidate);
    CHECK(facts.static_base_required);

    objects[0].region = TC_REG_FRAME;
    unit.nvreg_objects = 0u;
    profile.checked_build = 1;
    tc_be_frame_analysis_unit(&profile, &ir, &unit, &facts);
    CHECK(!facts.registry_required);
    CHECK(!facts.checked_shadow_required);

    tc_be_frame_analysis_unit(NULL, &ir, &unit, &facts);
    CHECK(facts.registry_required);
    CHECK(facts.checked_shadow_required);
    CHECK(facts.frame_pointer_candidate);
    tc_be_frame_analysis_unit(&profile, NULL, &unit, &facts);
    CHECK(facts.registry_required);
    CHECK(facts.checked_shadow_required);
    CHECK(facts.frame_pointer_candidate);
    tc_be_frame_analysis_unit(&profile, &ir, NULL, &facts);
    CHECK(facts.registry_required);
    CHECK(facts.checked_shadow_required);
    CHECK(facts.frame_pointer_candidate);

    unit.nvreg_objects = 1u;
    unit.vreg_objects = NULL;
    profile.checked_build = 0;
    tc_be_frame_analysis_unit(&profile, &ir, &unit, &facts);
    CHECK(facts.registry_required);
    CHECK(facts.frame_pointer_candidate);

    unit.vreg_objects = vreg_objects;
    ir.objects = NULL;
    tc_be_frame_analysis_unit(&profile, &ir, &unit, &facts);
    CHECK(facts.registry_required);
    CHECK(facts.frame_pointer_candidate);
}

static void test_report(void) {
    static const uint32_t reasons[] = {1, 14};
    TcBeOptFunction function;
    TcBeOptFunction duplicate[2];
    TcBeOptReport report;
    TcBeOptCollector collector;
    TcPlatformProfile profile;
    TcIR ir;
    const char *error = NULL;
    uint32_t id = 0;
    FILE *stream;
    char buffer[4096];
    size_t size;

    CHECK(tc_be_opt_reason_id("FIELD_MIN_WIDTH", &id) == 0 && id == 1);
    CHECK(tc_be_opt_reason_id("FP_HARDWARE_F32", &id) == 0 && id == 14);
    CHECK(tc_be_opt_reason_id("TC_BE_OPT_REPORT_INVALID", &id) == 0 && id == 203);
    CHECK(tc_be_opt_reason_id("UNKNOWN", &id) != 0);
    CHECK(tc_be_opt_reason_symbol(17) != NULL);
    CHECK(strcmp(tc_be_opt_reason_symbol(17), "FP_MOD_HELPER") == 0);
    CHECK(tc_be_opt_reason_symbol(999) == NULL);

    memset(&ir, 0, sizeof(ir));
    memset(&profile, 0, sizeof(profile));
    CHECK(tc_be_opt_collector_init(&collector, &ir, &profile, "O2", 0, 0) != 0);

    memset(&function, 0, sizeof(function));
    function.symbol = "tc_main";
    function.source_name = "<program>";
    function.frame_registry = TC_BE_FRAME_OMITTED;
    function.leaf = 1;
    function.saved_mask = "0x0";
    function.reasons = reasons;
    function.nreasons = 2;
    memset(&report, 0, sizeof(report));
    report.schema = "tc-opt-report-v1";
    report.toolchain_version = "0.0.49";
    report.language_version = "0.0.46";
    report.contract_version = 1;
    report.profile = "aarch64-baremetal";
    report.optimization_level = "O2";
    report.functions = &function;
    report.nfunctions = 1;
    CHECK(tc_be_opt_report_validate(&report, &error) == 0);
    report.contract_version = 2;
    CHECK(tc_be_opt_report_validate(&report, &error) == 0);
    report.contract_version = 3;
    CHECK(tc_be_opt_report_validate(&report, &error) == 0);
    report.contract_version = 4;
    CHECK(tc_be_opt_report_validate(&report, &error) != 0);
    report.contract_version = 1;

    report.schema = "wrong";
    CHECK(tc_be_opt_report_validate(&report, &error) != 0);
    report.schema = "tc-opt-report-v1";
    function.saved_mask = "0x1";
    CHECK(tc_be_opt_report_validate(&report, &error) != 0);
    function.saved_mask = "0x0";
    duplicate[0] = function;
    duplicate[1] = function;
    report.functions = duplicate;
    report.nfunctions = 2;
    CHECK(tc_be_opt_report_validate(&report, &error) != 0);
    report.functions = &function;
    report.nfunctions = 1;

    {
        static const uint32_t bad_order[] = {14, 1};
        function.reasons = bad_order;
        CHECK(tc_be_opt_report_validate(&report, &error) != 0);
        function.reasons = reasons;
    }
    {
        static const uint32_t bad_reason[] = {999};
        function.reasons = bad_reason;
        function.nreasons = 1;
        CHECK(tc_be_opt_report_validate(&report, &error) != 0);
        function.reasons = reasons;
        function.nreasons = 2;
    }
    report.profile = "arm32-baremetal";
    {
        static const uint32_t f64_reason[] = {15};
        function.reasons = f64_reason;
        function.nreasons = 1;
        CHECK(tc_be_opt_report_validate(&report, &error) != 0);
        function.reasons = reasons;
        function.nreasons = 2;
    }
    report.profile = "aarch64-baremetal";

    stream = tmpfile();
    CHECK(stream != NULL);
    if (stream == NULL) {
        return;
    }
    CHECK(tc_be_opt_report_write_json(stream, &report) == 0);
    rewind(stream);
    size = fread(buffer, 1, sizeof(buffer) - 1, stream);
    buffer[size] = '\0';
    CHECK(strcmp(buffer,
        "{\n"
        "  \"schema\": \"tc-opt-report-v1\",\n"
        "  \"toolchain_version\": \"0.0.49\",\n"
        "  \"language_version\": \"0.0.46\",\n"
        "  \"contract_version\": 1,\n"
        "  \"profile\": \"aarch64-baremetal\",\n"
        "  \"optimization_level\": \"O2\",\n"
        "  \"checked\": false,\n"
        "  \"debug\": false,\n"
        "  \"functions\": [\n"
        "    {\n"
        "      \"symbol\": \"tc_main\",\n"
        "      \"source_name\": \"<program>\",\n"
        "      \"frame_registry\": \"omitted\",\n"
        "      \"frame_pointer\": false,\n"
        "      \"leaf\": true,\n"
        "      \"saved_mask\": \"0x0\",\n"
        "      \"outgoing_bytes\": 0,\n"
        "      \"native_float_ops\": 0,\n"
        "      \"software_arithmetic_ops\": 0,\n"
        "      \"trap_fallbacks\": 0,\n"
        "      \"helper_fallbacks\": 0,\n"
        "      \"reasons\": [\"FIELD_MIN_WIDTH\", \"FP_HARDWARE_F32\"]\n"
        "    }\n"
        "  ]\n"
        "}\n") == 0);
    fclose(stream);
}

static int run_group_guarded(const char *group) {
    pid_t child = fork();
    int status = 0;
    if (child < 0) {
        return 1;
    }
    if (child == 0) {
        alarm(30);
        if (strcmp(group, "frame_analysis") == 0) {
            test_frame_analysis();
        } else {
            test_report();
        }
        _exit(failures == 0 ? 0 : 1);
    }
    if (waitpid(child, &status, 0) != child ||
        !WIFEXITED(status) || WEXITSTATUS(status) != 0) {
        fprintf(stderr, "backend.%s: guarded test failed\n", group);
        return 1;
    }
    return 0;
}

int main(int argc, char **argv) {
    int guarded = argc == 3 && strcmp(argv[2], "guarded") == 0;
    if (argc != 2 && !guarded) {
        fprintf(stderr, "usage: %s opt_facts|frame_analysis|report [guarded]\n",
                argv[0]);
        return 2;
    }
    if (strcmp(argv[1], "opt_facts") == 0) {
        test_target_caps();
        test_opt_facts();
    } else if (strcmp(argv[1], "frame_analysis") == 0) {
        if (guarded) {
            return run_group_guarded(argv[1]);
        }
        test_frame_analysis();
    } else if (strcmp(argv[1], "report") == 0) {
        if (guarded) {
            return run_group_guarded(argv[1]);
        }
        test_report();
    } else {
        fprintf(stderr, "unknown test group: %s\n", argv[1]);
        return 2;
    }
    printf("backend.%s: %u checks, %u failures\n", argv[1], checks, failures);
    return failures == 0 ? 0 : 1;
}
