/* TC 0.0.46 AArch64 subset lowering unit tests (design §10.3, test plan S7).
 *
 * The emitter is exercised directly on finalized IR.  These checks pin the
 * instruction selection shape, frame alignment, deterministic output, static
 * initializer emission, call-depth checks and explicit unsupported rejection.
 * No qemu or linker is required; end-to-end behavior is covered by the L5/L6
 * suites.
 */
/* mkdtemp/unlink require POSIX 2008 exposure. */
#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif

#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "backend/aarch64/emit.h"
#include "backend/arm32/emit.h"
#include "backend/riscv32/emit.h"
#include "backend/common/asm_audit.h"
#include "backend/common/asm_emit.h"
#include "backend/common/intrinsic_bits.h"
#include "backend/common/source_files.h"
#include "driver/aot_driver.h"
#include "driver/aot_workspace.h"
#include "frontend/sem.h"
#include "runtime/profile.h"
#include "vm/vm.h"

static int failures = 0;
static int checks = 0;

#define CHECK(cond)                                                            \
    do {                                                                       \
        checks++;                                                              \
        if (!(cond)) {                                                         \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);             \
            failures++;                                                        \
        }                                                                      \
    } while (0)

typedef struct {
    char dir[1024];
    char root[1536];
    char lib[1536];
} Fixture;

typedef struct {
    const TcAllocator *base;
    size_t fail_at;
    size_t calls;
    size_t live;
    int armed;
} SourceFileFailAllocator;

static int source_file_should_fail(SourceFileFailAllocator *allocator) {
    size_t call = allocator->calls++;
    return allocator->armed && call == allocator->fail_at;
}

static void *source_file_fail_alloc(void *ctx, size_t size) {
    SourceFileFailAllocator *allocator = (SourceFileFailAllocator *)ctx;
    void *memory;
    if (source_file_should_fail(allocator)) {
        return NULL;
    }
    memory = allocator->base->alloc(allocator->base->ctx, size);
    if (memory != NULL) {
        allocator->live++;
    }
    return memory;
}

static void *source_file_fail_realloc(void *ctx, void *ptr, size_t size) {
    SourceFileFailAllocator *allocator = (SourceFileFailAllocator *)ctx;
    void *memory;
    if (source_file_should_fail(allocator)) {
        return NULL;
    }
    memory = allocator->base->realloc(allocator->base->ctx, ptr, size);
    if (ptr == NULL && memory != NULL) {
        allocator->live++;
    }
    return memory;
}

static void source_file_fail_free(void *ctx, void *ptr) {
    SourceFileFailAllocator *allocator = (SourceFileFailAllocator *)ctx;
    if (ptr != NULL) {
        allocator->live--;
    }
    allocator->base->free(allocator->base->ctx, ptr);
}

static void source_file_fail_init(SourceFileFailAllocator *allocator,
                                  TcAllocator *wrapper) {
    memset(allocator, 0, sizeof(*allocator));
    allocator->base = tc_allocator_libc();
    wrapper->alloc = source_file_fail_alloc;
    wrapper->realloc = source_file_fail_realloc;
    wrapper->free = source_file_fail_free;
    wrapper->ctx = allocator;
}

static void arm_source_file_failure(SourceFileFailAllocator *allocator,
                                    size_t index) {
    allocator->fail_at = index;
    allocator->calls = 0u;
    allocator->armed = 1;
}

static void test_source_file_table(void) {
    static const char *const colliding[] = {
        "lib009.tc", "lib027.tc", "lib034.tc", "lib052.tc",
        "lib078.tc", "lib081.tc", "lib096.tc", "lib100.tc"
    };
    TcSourceFiles table;
    SourceFileFailAllocator allocator;
    TcAllocator wrapper;
    size_t index;
    size_t i;
    const char **saved_items;
    uint32_t *saved_slots;
    size_t saved_capacity;
    size_t saved_slot_capacity;
    char generated[300][32];
    char growth[13][32];
    char root_copy[16];

    tc_source_files_init(&table, tc_allocator_libc());
    CHECK(tc_source_files_find_or_add(&table, "root.tc", &index) ==
          TC_SOURCE_FILES_OK);
    CHECK(index == 0u);
    strcpy(root_copy, "root.tc");
    CHECK(tc_source_files_find_or_add(&table, "root.tc", &index) ==
          TC_SOURCE_FILES_OK);
    CHECK(index == 0u);
    CHECK(tc_source_files_find_or_add(&table, root_copy, &index) ==
          TC_SOURCE_FILES_OK);
    CHECK(index == 0u);
    CHECK(tc_source_files_find_or_add(&table, NULL, &index) ==
          TC_SOURCE_FILES_OK);
    CHECK(index == 1u);
    CHECK(strcmp(tc_source_files_at(&table, index), "<source>") == 0);
    for (i = 0u; i < sizeof(colliding) / sizeof(colliding[0]); i++) {
        CHECK(tc_source_files_find_or_add(&table, colliding[i], &index) ==
              TC_SOURCE_FILES_OK);
        CHECK(index == i + 2u);
    }
    for (i = 0u; i < 300u; i++) {
        snprintf(generated[i], sizeof(generated[i]), "file%03zu.tc", i);
        CHECK(tc_source_files_find_or_add(&table, generated[i], &index) ==
              TC_SOURCE_FILES_OK);
        CHECK(index == i + 10u);
    }
    CHECK(tc_source_files_find_or_add(&table, "a/root.tc", &index) ==
          TC_SOURCE_FILES_OK);
    CHECK(index == 310u);
    CHECK(tc_source_files_find_or_add(&table, "b/root.tc", &index) ==
          TC_SOURCE_FILES_OK);
    CHECK(index == 311u);
    CHECK(table.count == 312u);
    for (i = 0u; i < table.count; i++) {
        const char *item = tc_source_files_at(&table, i);
        CHECK(item != NULL);
        CHECK(tc_source_files_find_or_add(&table, item, &index) ==
              TC_SOURCE_FILES_OK);
        CHECK(index == i);
    }
    saved_items = table.items;
    table.items[0] = NULL;
    CHECK(tc_source_files_at(&table, 0u) == NULL);
    table.items[0] = saved_items[0];
    tc_source_files_destroy(&table);
    tc_source_files_destroy(&table);

    source_file_fail_init(&allocator, &wrapper);
    tc_source_files_init(&table, &wrapper);
    arm_source_file_failure(&allocator, 0u);
    CHECK(tc_source_files_find_or_add(&table, "first.tc", &index) ==
          TC_SOURCE_FILES_OOM);
    CHECK(table.count == 0u && table.items == NULL && table.slots == NULL);
    CHECK(allocator.live == 0u);
    arm_source_file_failure(&allocator, 1u);
    CHECK(tc_source_files_find_or_add(&table, "first.tc", &index) ==
          TC_SOURCE_FILES_OOM);
    CHECK(table.count == 0u && table.items == NULL && table.slots == NULL);
    CHECK(allocator.live == 0u);

    allocator.armed = 0;
    for (i = 0u; i < 8u; i++) {
        snprintf(growth[i], sizeof(growth[i]), "grow%02zu.tc", i);
        CHECK(tc_source_files_find_or_add(&table, growth[i], &index) ==
              TC_SOURCE_FILES_OK);
    }
    saved_items = table.items;
    saved_slots = table.slots;
    saved_capacity = table.capacity;
    saved_slot_capacity = table.slot_capacity;
    arm_source_file_failure(&allocator, 0u);
    CHECK(tc_source_files_find_or_add(&table, "grow08.tc", &index) ==
          TC_SOURCE_FILES_OOM);
    CHECK(table.count == 8u && table.items == saved_items &&
          table.slots == saved_slots && table.capacity == saved_capacity &&
          table.slot_capacity == saved_slot_capacity);

    allocator.armed = 0;
    for (i = 8u; i < 12u; i++) {
        snprintf(growth[i], sizeof(growth[i]), "grow%02zu.tc", i);
        CHECK(tc_source_files_find_or_add(&table, growth[i], &index) ==
              TC_SOURCE_FILES_OK);
    }
    saved_items = table.items;
    saved_slots = table.slots;
    saved_capacity = table.capacity;
    saved_slot_capacity = table.slot_capacity;
    arm_source_file_failure(&allocator, 0u);
    CHECK(tc_source_files_find_or_add(&table, "grow12.tc", &index) ==
          TC_SOURCE_FILES_OOM);
    CHECK(table.count == 12u && table.items == saved_items &&
          table.slots == saved_slots && table.capacity == saved_capacity &&
          table.slot_capacity == saved_slot_capacity);
    allocator.armed = 0;
    snprintf(growth[12], sizeof(growth[12]), "grow12.tc");
    CHECK(tc_source_files_find_or_add(&table, growth[12], &index) ==
          TC_SOURCE_FILES_OK);
    CHECK(index == 12u);
    CHECK(tc_source_files_find_or_add(&table, "grow00.tc", &index) ==
          TC_SOURCE_FILES_OK);
    CHECK(index == 0u);
    for (i = 0u; i < table.slot_capacity; i++) {
        table.slots[i] = UINT32_MAX;
    }
    CHECK(tc_source_files_find_or_add(&table, "grow00.tc", &index) ==
          TC_SOURCE_FILES_INTERNAL);
    tc_source_files_destroy(&table);
    CHECK(allocator.live == 0u);
}

static void test_source_file_oom_growth(void) {
    char names[40][32];
    SourceFileFailAllocator allocator;
    TcAllocator wrapper;
    TcSourceFiles table;
    size_t baseline;
    size_t failure;
    size_t i;

    for (i = 0u; i < 40u; i++) {
        snprintf(names[i], sizeof(names[i]), "oom%02zu.tc", i);
    }
    source_file_fail_init(&allocator, &wrapper);
    tc_source_files_init(&table, &wrapper);
    for (i = 0u; i < 40u; i++) {
        size_t index;
        CHECK(tc_source_files_find_or_add(&table, names[i], &index) ==
              TC_SOURCE_FILES_OK);
    }
    baseline = allocator.calls;
    tc_source_files_destroy(&table);
    CHECK(allocator.live == 0u);
    CHECK(baseline != 0u);

    for (failure = 0u; failure < baseline; failure++) {
        size_t index;
        int saw_oom = 0;
        source_file_fail_init(&allocator, &wrapper);
        tc_source_files_init(&table, &wrapper);
        arm_source_file_failure(&allocator, failure);
        for (i = 0u; i < 40u; i++) {
            TcSourceFilesStatus status =
                tc_source_files_find_or_add(&table, names[i], &index);
            if (status == TC_SOURCE_FILES_OOM) {
                saw_oom = 1;
                break;
            }
            CHECK(status == TC_SOURCE_FILES_OK);
        }
        CHECK(saw_oom);
        allocator.armed = 0;
        CHECK(tc_source_files_find_or_add(&table, names[0], &index) ==
              TC_SOURCE_FILES_OK);
        tc_source_files_destroy(&table);
        CHECK(allocator.live == 0u);
    }
}

static int write_text(const char *path, const char *text) {
    FILE *file = fopen(path, "wb");
    size_t len = strlen(text);
    if (file == NULL) {
        return 0;
    }
    if (fwrite(text, 1, len, file) != len) {
        fclose(file);
        return 0;
    }
    return fclose(file) == 0;
}

static int make_fixture(Fixture *fixture, const char *root, const char *lib) {
    snprintf(fixture->dir, sizeof(fixture->dir), TC_TEST_TMP_ROOT "/tc-aot-XXXXXX");
    if (mkdtemp(fixture->dir) == NULL) {
        return 0;
    }
    snprintf(fixture->root, sizeof(fixture->root), "%s/root.tc",
             fixture->dir);
    snprintf(fixture->lib, sizeof(fixture->lib), "%s/lib.tc", fixture->dir);
    if (!write_text(fixture->root, root) || !write_text(fixture->lib, lib)) {
        return 0;
    }
    return 1;
}

static void free_fixture(Fixture *fixture) {
    unlink(fixture->root);
    unlink(fixture->lib);
    rmdir(fixture->dir);
}

static char *emit_fixture_ex(const Fixture *fixture, int checked,
                             int baremetal, size_t *out_len,
                             TcAArch64EmitStatus *out_status,
                             char *error_message,
                             size_t error_message_capacity) {
    TcPlatformProfile profile;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcImplError impl = TC_IMPL_OK;
    TcAnalysis *analysis;
    char *buffer = NULL;
    size_t length = 0;
    FILE *stream;

    if (baremetal ? !tc_profile_init_aarch64_baremetal(&profile)
                  : !tc_profile_init_aarch64_linux_user(&profile)) {
        return NULL;
    }
    profile.checked_build = checked ? 1 : 0;
    analysis = tc_analyze_with_profile(fixture->root, &profile,
                                       profile.addr_width, NULL, 0, &status,
                                       &diag, &impl);
    if (analysis == NULL || status != TC_ANALYSIS_OK) {
        if (analysis != NULL) {
            tc_analysis_destroy(analysis);
        }
        return NULL;
    }
    stream = open_memstream(&buffer, &length);
    if (stream == NULL) {
        tc_analysis_destroy(analysis);
        return NULL;
    }
    *out_status = tc_aarch64_emit_asm(
        stream, tc_analysis_ir(analysis), &profile, profile.target, NULL,
        error_message, error_message_capacity, NULL, NULL);
    fclose(stream);
    tc_analysis_destroy(analysis);
    *out_len = length;
    return buffer;
}

static char *emit_fixture(const Fixture *fixture, size_t *out_len,
                          TcAArch64EmitStatus *out_status,
                          char *error_message,
                          size_t error_message_capacity) {
    return emit_fixture_ex(fixture, 0, 0, out_len, out_status,
                           error_message, error_message_capacity);
}

static void test_lowering_shapes(void) {
    Fixture fixture;
    TcAArch64EmitStatus status = TC_AARCH64_EMIT_INTERNAL;
    char error_message[256];
    size_t len = 0;
    char *text;
    if (!make_fixture(
            &fixture,
            "#program\n"
            "import lib\n"
            "var a: int32 = copy int32, 7\n"
            "var b: int32 = add int32, a, 5\n"
            "_ = writeln int32, b\n"
            "var c: int32 = div int32, b, 2\n"
            "var d: int32 = mod int32, b, 2\n"
            "var e: bool = lt int32, c, d\n"
            "_ = writeln bool, e\n"
            "var f: int32 = shl int32, 1, 3\n"
            "var g: int32 = call lib.f, f\n"
            "var h: usize = sizeof int32\n"
            "_ = writeln usize, h\n"
            "var i: int32 = copy int32, -1\n"
            "_ = switch i, l0, ld\n"
            "label l0:\n"
            "_ = br fin\n"
            "label ld:\n"
            "_ = br fin\n"
            "label fin:\n",
            "#lib\n"
            "public func f(x: int32) int32 then\n"
            "var r: int32 = add int32, x, 1\n"
            "_ = return r\n"
            "end\n")) {
        CHECK(0);
        return;
    }
    text = emit_fixture(&fixture, &len, &status, error_message,
                        sizeof(error_message));
    free_fixture(&fixture);
    CHECK(text != NULL);
    CHECK(status == TC_AARCH64_EMIT_OK);
    if (text == NULL) {
        return;
    }
    CHECK(len != 0);
    CHECK(strstr(text, "adds w11, w9, w10") != NULL);
    CHECK(strstr(text, "b.vs ") != NULL);
    CHECK(strstr(text, "sdiv x12, x9, x10") != NULL);
    CHECK(strstr(text, "msub x11, x10, x12, x9") != NULL);
    CHECK(strstr(text, "cbz x10, ") != NULL);
    CHECK(strstr(text, "tbnz x10, #63") != NULL);
    CHECK(strstr(text, "cset w11, lt") != NULL);
    CHECK(strstr(text, "bl tc_function_0") != NULL);
    CHECK(strstr(text, "__tc_call_depth") != NULL);
    CHECK(strstr(text, "stp x29, x30, [sp, #-16]!") != NULL);
    CHECK(strstr(text, "adrp x20, __tc_static_region") != NULL);
    CHECK(strstr(text, "movz x11, #0x4") != NULL);
    CHECK(strstr(text, "b.ne .Lswitch_next") != NULL);
    CHECK(strstr(text, "tc_main:") != NULL);
    free(text);
}

static void test_frame_alignment(void) {
    Fixture fixture;
    TcAArch64EmitStatus status = TC_AARCH64_EMIT_INTERNAL;
    char error_message[256];
    size_t len = 0;
    char *text;
    const char *cursor;
    int found = 0;
    if (!make_fixture(
            &fixture,
            "#program\nimport lib\nvar r: int64 = call lib.f, 1\n"
            "_ = writeln int64, r\n",
            "#lib\n"
            "public func f(x: int64) int64 then\n"
            "var a: bool = copy bool, true\n"
            "var b: int8 = copy int8, -1\n"
            "var c: int16 = copy int16, -2\n"
            "var d: int32 = copy int32, 3\n"
            "var y: int64 = call Self.g, x\n"
            "_ = return y\n"
            "end\n"
            "public func g(x: int64) int64 then\n"
            "_ = return x\n"
            "end\n")) {
        CHECK(0);
        return;
    }
    text = emit_fixture(&fixture, &len, &status, error_message,
                        sizeof(error_message));
    free_fixture(&fixture);
    CHECK(text != NULL);
    if (text == NULL) {
        return;
    }
    cursor = strstr(text, "sub sp, sp, #");
    while (cursor != NULL) {
        unsigned value = 0;
        if (sscanf(cursor, "sub sp, sp, #%u", &value) == 1) {
            CHECK(value % 16u == 0);
            found++;
        }
        cursor = strstr(cursor + 1, "sub sp, sp, #");
    }
    CHECK(found > 0);
    free(text);
}

static void test_profile_limits(void) {
    Fixture fixture;
    TcAArch64EmitStatus status = TC_AARCH64_EMIT_OK;
    char error_message[256];
    size_t len = 0;
    char *text;
    error_message[0] = '\0';
    if (!make_fixture(
            &fixture,
            "#program\n_ = writeln int32, 1\n",
            "#lib\n")) {
        CHECK(0);
        return;
    }
    text = emit_fixture_ex(&fixture, 0, 1, &len, &status, error_message,
                           sizeof(error_message));
    free_fixture(&fixture);
    CHECK(status == TC_AARCH64_EMIT_OK);
    if (text != NULL) {
        CHECK(strstr(text, "__tc_rt_device_policy:") != NULL);
        CHECK(strstr(text, "  .quad 3") != NULL);
        free(text);
    } else {
        CHECK(0);
    }
}

static void test_full_value_shapes(void) {
    Fixture fixture;
    TcAArch64EmitStatus status = TC_AARCH64_EMIT_INTERNAL;
    char error_message[256];
    size_t len = 0;
    char *text;
    if (!make_fixture(
            &fixture,
            "#program\n"
            "struct S then\n"
            "var a: int32\n"
            "var b: float64\n"
            "end\n"
            "var s: S = make S, 7, 2.5\n"
            "var p: ptr<S> = addr S, s\n"
            "var q: ptr<int32> = addr int32, s.a\n"
            "var n: usize = copy usize, 1\n"
            "var f: float64 = add float64, s.b, 1.0\n"
            "unsafe then\n"
            "var v: int32 = load int32, q\n"
            "_ = store int32, q, v\n"
            "var r: ptr<int32> = ptradd int32, q, n\n"
            "_ = memmove S, p, p, n\n"
            "end\n"
            "_ = writeln float64, f\n",
            "#lib\n")) {
        CHECK(0);
        return;
    }
    text = emit_fixture(&fixture, &len, &status, error_message,
                        sizeof(error_message));
    free_fixture(&fixture);
    CHECK(text != NULL);
    if (text != NULL) {
        CHECK(status == TC_AARCH64_EMIT_OK);
        CHECK(strstr(text, "bl tc_rt_float64_binop") != NULL);
        CHECK(strstr(text, "bl tc_rt_load") != NULL);
        CHECK(strstr(text, "bl tc_rt_store") != NULL);
        CHECK(strstr(text, "bl tc_rt_ptradd") != NULL);
        CHECK(strstr(text, "bl tc_rt_memmove") != NULL);
        CHECK(strstr(text, "bl tc_rt_frame_enter") == NULL);
        CHECK(strstr(text, "bl tc_rt_frame_leave") == NULL);
        CHECK(strstr(text, ".Lunit_objs_0:") != NULL);
        CHECK(strstr(text, "bl memset") != NULL);
        free(text);
    }
}

static void test_checked_shapes(void) {
    Fixture fixture;
    TcAArch64EmitStatus status = TC_AARCH64_EMIT_INTERNAL;
    char error_message[256];
    size_t len = 0;
    char *text;
    if (!make_fixture(
            &fixture,
            "#program\n"
            "var x: int32 = copy int32, 1\n"
            "var p: ptr<int32> = addr int32, x\n"
            "unsafe then\n"
            "var y: int32 = load int32, p\n"
            "_ = writeln int32, y\n"
            "end\n",
            "#lib\n")) {
        CHECK(0);
        return;
    }
    text = emit_fixture_ex(&fixture, 1, 0, &len, &status, error_message,
                           sizeof(error_message));
    free_fixture(&fixture);
    CHECK(text != NULL);
    if (text != NULL) {
        CHECK(status == TC_AARCH64_EMIT_OK);
        CHECK(strstr(text, "__tc_rt_checked:") != NULL);
        CHECK(strstr(text, "  .quad 1") != NULL);
        CHECK(strstr(text, "__tc_static_shadow:") != NULL);
        CHECK(strstr(text, "bl tc_rt_define") != NULL);
        free(text);
    }
}

static void test_hfa_and_indirect_return(void) {
    Fixture fixture;
    TcAArch64EmitStatus status = TC_AARCH64_EMIT_INTERNAL;
    char error_message[256];
    size_t len = 0;
    char *text;
    if (!make_fixture(
            &fixture,
            "#program\nimport lib\n"
            "var q: lib.Q = call lib.mk, 1.0f, 2.0f, 3.0f\n"
            "var b: lib.B = call lib.big, 4\n"
            "_ = writeln float32, q.a\n"
            "_ = writeln int64, b.c\n",
            "#lib\n"
            "public struct Q then\n"
            "var a: float32\n"
            "var b: float32\n"
            "var c: float32\n"
            "end\n"
            "public struct B then\n"
            "var a: int64\n"
            "var b: int64\n"
            "var c: int64\n"
            "end\n"
            "public func mk(a: float32, b: float32, c: float32) Q then\n"
            "var q: Q = make Q, a, b, c\n"
            "_ = return q\n"
            "end\n"
            "public func big(x: int64) B then\n"
            "var b: B = make B, x, 2, 3\n"
            "_ = return b\n"
            "end\n")) {
        CHECK(0);
        return;
    }
    text = emit_fixture(&fixture, &len, &status, error_message,
                        sizeof(error_message));
    free_fixture(&fixture);
    CHECK(text != NULL);
    if (text != NULL) {
        CHECK(status == TC_AARCH64_EMIT_OK);
        /* HFA return: the members leave in v0-v2. */
        CHECK(strstr(text, "fmov s0, w") != NULL);
        CHECK(strstr(text, "fmov s2, w") != NULL);
        /* Large return: the incoming x8 indirect pointer is saved and used. */
        CHECK(strstr(text, "str x8, [x19, #") != NULL);
        CHECK(strstr(text, "ldr x16, [x19, #") != NULL);
        free(text);
    }
}

static void test_static_initializer(void) {
    Fixture fixture;
    TcAArch64EmitStatus status = TC_AARCH64_EMIT_INTERNAL;
    char error_message[256];
    size_t len = 0;
    char *text;
    if (!make_fixture(
            &fixture,
            "#program\nimport lib\n_ = writeln int32, lib.V\n",
            "#lib\npublic static var V: int32 = 0x12345678\n")) {
        CHECK(0);
        return;
    }
    text = emit_fixture(&fixture, &len, &status, error_message,
                        sizeof(error_message));
    free_fixture(&fixture);
    CHECK(text != NULL);
    if (text != NULL) {
        CHECK(status == TC_AARCH64_EMIT_OK);
        CHECK(strstr(text, "__tc_static_region:") != NULL);
        CHECK(strstr(text, ".byte 0x78") != NULL);
        CHECK(strstr(text, ".byte 0x56") != NULL);
        CHECK(strstr(text, ".byte 0x34") != NULL);
        CHECK(strstr(text, ".byte 0x12") != NULL);
        free(text);
    }
}

static char *emit_arm32_fixture(const Fixture *fixture,
                                TcArm32EmitStatus *out_status,
                                char *error_message,
                                size_t error_message_capacity) {
    TcPlatformProfile profile;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcImplError impl = TC_IMPL_OK;
    TcAnalysis *analysis;
    char *buffer = NULL;
    size_t length = 0;
    FILE *stream;

    if (!tc_profile_init_arm32_baremetal(&profile)) {
        return NULL;
    }
    analysis = tc_analyze_with_profile(fixture->root, &profile,
                                       profile.addr_width, NULL, 0, &status,
                                       &diag, &impl);
    if (analysis == NULL || status != TC_ANALYSIS_OK) {
        if (analysis != NULL) {
            tc_analysis_destroy(analysis);
        }
        return NULL;
    }
    stream = open_memstream(&buffer, &length);
    if (stream == NULL) {
        tc_analysis_destroy(analysis);
        return NULL;
    }
    *out_status = tc_arm32_emit_asm(
        stream, tc_analysis_ir(analysis), &profile, profile.target, NULL,
        error_message, error_message_capacity, NULL, NULL);
    fclose(stream);
    tc_analysis_destroy(analysis);
    return buffer;
}

static void test_aarch64_composite_threshold(void) {
    Fixture fixture;
    TcAArch64EmitStatus status = TC_AARCH64_EMIT_INTERNAL;
    char error_message[256];
    size_t len = 0;
    char *text;
    if (!make_fixture(
            &fixture,
            "#program\nimport lib\n"
            "var p: lib.P = make lib.P, 1, 2\n"
            "var r: int64 = call lib.f, p\n"
            "_ = writeln int64, r\n",
            "#lib\n"
            "public struct P then\n"
            "var a: int64\n"
            "var b: int64\n"
            "end\n"
            "public func f(p: P) int64 then\n"
            "var r: int64 = add int64, p.a, p.b\n"
            "_ = return r\n"
            "end\n")) {
        CHECK(0);
        return;
    }
    text = emit_fixture(&fixture, &len, &status, error_message,
                        sizeof(error_message));
    free_fixture(&fixture);
    CHECK(text != NULL);
    CHECK(status == TC_AARCH64_EMIT_OK);
    if (text != NULL) {
        /* AAPCS64 passes a 16-byte composite in x0/x1, not by reference. */
        CHECK(strstr(text, "str x0, [x19, #0]") != NULL);
        CHECK(strstr(text, "str x1, [x19, #8]") != NULL);
        free(text);
    }
}

static void test_abi_descriptor_match(void) {
    Fixture fixture;
    TcPlatformProfile profile;
    TcABIDesc abi;
    TcTargetDesc target;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcImplError impl = TC_IMPL_OK;
    TcAnalysis *analysis;
    TcAArch64EmitStatus emit_status = TC_AARCH64_EMIT_OK;
    char error_message[256];
    char *buffer = NULL;
    size_t length = 0;
    FILE *stream;

    CHECK(tc_abi_aapcs64.hfa == 1);
    CHECK(tc_abi_aapcs64.composite_max_bytes == 16u);
    CHECK(tc_abi_aapcs64.hfa_max_regs == 4u);
    CHECK(tc_abi_aapcs64.stack_align == 16u);
    CHECK(tc_abi_aapcs32_ilp32.hfa == 0);
    CHECK(tc_abi_aapcs32_ilp32.composite_max_bytes == 4u);
    CHECK(tc_abi_aapcs32_ilp32.stack_align == 8u);
    CHECK(tc_abi_aapcs32_ilp32.composite_return == TC_ABI_RET_INDIRECT);
    CHECK(tc_abi_aapcs32_ilp32.int64_pair == 1);
    CHECK(tc_abi_aapcs32_ilp32.float64_pair == 1);

    if (!make_fixture(&fixture,
                      "#program\nvar a: int32 = copy int32, 1\n"
                      "_ = writeln int32, a\n", "#lib\n")) {
        CHECK(0);
        return;
    }
    if (!tc_profile_init_aarch64_baremetal(&profile)) {
        free_fixture(&fixture);
        CHECK(0);
        return;
    }
    analysis = tc_analyze_with_profile(fixture.root, &profile,
                                       profile.addr_width, NULL, 0, &status,
                                       &diag, &impl);
    free_fixture(&fixture);
    if (analysis == NULL || status != TC_ANALYSIS_OK) {
        if (analysis != NULL) {
            tc_analysis_destroy(analysis);
        }
        CHECK(0);
        return;
    }
    abi = *profile.target->abi;
    abi.composite_max_bytes = 8u;
    target = *profile.target;
    target.abi = &abi;
    profile.target = &target;
    stream = open_memstream(&buffer, &length);
    if (stream == NULL) {
        tc_analysis_destroy(analysis);
        CHECK(0);
        return;
    }
    emit_status = tc_aarch64_emit_asm(
        stream, tc_analysis_ir(analysis), &profile, &target, NULL, error_message,
        sizeof(error_message), NULL, NULL);
    fclose(stream);
    tc_analysis_destroy(analysis);
    free(buffer);
    CHECK(emit_status == TC_AARCH64_EMIT_INTERNAL);
}

static void test_arm32_emitter(void) {
    Fixture fixture;
    TcArm32EmitStatus status = TC_ARM32_EMIT_INTERNAL;
    TcArm32EmitStatus status2 = TC_ARM32_EMIT_INTERNAL;
    char error_message[256];
    char *first;
    char *second;
    if (!make_fixture(
            &fixture,
            "#program\n"
            "import lib\n"
            "var p: lib.P = make lib.P, 1, 2\n"
            "var r: int32 = call lib.f, p, 3\n"
            "_ = writeln int32, r\n",
            "#lib\n"
            "public struct P then\n"
            "var x: int32\n"
            "var y: int32\n"
            "end\n"
            "public func f(p: P, n: int32) int32 then\n"
            "var a: int32 = add int32, p.y, n\n"
            "_ = return a\n"
            "end\n")) {
        CHECK(0);
        return;
    }
    first = emit_arm32_fixture(&fixture, &status, error_message,
                               sizeof(error_message));
    second = emit_arm32_fixture(&fixture, &status2, error_message,
                                sizeof(error_message));
    free_fixture(&fixture);
    CHECK(first != NULL && second != NULL);
    CHECK(status == TC_ARM32_EMIT_OK && status2 == TC_ARM32_EMIT_OK);
    if (first != NULL) {
        CHECK(strstr(first, ".cpu cortex-m7") != NULL);
        CHECK(strstr(first, "push {r7, r8, r9, r11, lr}") != NULL);
        CHECK(strstr(first, "bl tc_arm32_int_binop") != NULL);
        CHECK(strstr(first, "bl tc_rt_frame_enter") == NULL);
        CHECK(strstr(first, "bl tc_rt_write_int") != NULL);
        CHECK(strstr(first, "bl tc_function_0") != NULL);
        CHECK(strstr(first, "movw r") != NULL);
        CHECK(strstr(first, ", =") == NULL);
    }
    if (first != NULL && second != NULL) {
        CHECK(strcmp(first, second) == 0);
    }
    free(first);
    free(second);
}

static void test_arm32_add_identity(void) {
    Fixture fixture;
    TcArm32EmitStatus status = TC_ARM32_EMIT_INTERNAL;
    char error_message[256];
    char *text;
    const char *cursor;
    size_t helper_calls = 0u;
    if (!make_fixture(
            &fixture,
            "#program\n"
            "var a: int8 = copy int8, -7\n"
            "var b: int16 = copy int16, -300\n"
            "var c: int32 = copy int32, -70000\n"
            "var d: int64 = copy int64, -5000000000\n"
            "var e: uint32 = copy uint32, 7\n"
            "var a0: int8 = add int8, a, 0\n"
            "var b0: int16 = add int16, 0, b\n"
            "var c0: int32 = add int32, c, 0\n"
            "var d0: int64 = add int64, 0, d\n"
            "var e0: uint32 = add uint32, e, 0\n"
            "var non_identity: int32 = add int32, c, 1\n"
            "_ = writeln int8, a0\n"
            "_ = writeln int16, b0\n"
            "_ = writeln int32, c0\n"
            "_ = writeln int64, d0\n"
            "_ = writeln uint32, e0\n"
            "_ = writeln int32, non_identity\n",
            "#lib\n")) {
        CHECK(0);
        return;
    }
    text = emit_arm32_fixture(&fixture, &status, error_message,
                              sizeof(error_message));
    free_fixture(&fixture);
    CHECK(text != NULL);
    CHECK(status == TC_ARM32_EMIT_OK);
    if (text != NULL) {
        cursor = text;
        while ((cursor = strstr(cursor, "bl tc_arm32_int_binop")) != NULL) {
            helper_calls++;
            cursor += strlen("bl tc_arm32_int_binop");
        }
        CHECK(helper_calls == 1u);
        free(text);
    }
}

static void test_deterministic(void) {
    Fixture fixture;
    TcAArch64EmitStatus status1 = TC_AARCH64_EMIT_INTERNAL;
    TcAArch64EmitStatus status2 = TC_AARCH64_EMIT_INTERNAL;
    char error_message[256];
    size_t len1 = 0;
    size_t len2 = 0;
    char *first;
    char *second;
    if (!make_fixture(
            &fixture,
            "#program\nvar a: int32 = copy int32, 1\n"
            "var b: int32 = add int32, a, 2\n_ = writeln int32, b\n",
            "#lib\n")) {
        CHECK(0);
        return;
    }
    first = emit_fixture(&fixture, &len1, &status1, error_message,
                         sizeof(error_message));
    second = emit_fixture(&fixture, &len2, &status2, error_message,
                          sizeof(error_message));
    free_fixture(&fixture);
    CHECK(first != NULL && second != NULL);
    CHECK(status1 == TC_AARCH64_EMIT_OK && status2 == TC_AARCH64_EMIT_OK);
    CHECK(len1 == len2);
    if (first != NULL && second != NULL && len1 == len2) {
        CHECK(memcmp(first, second, len1) == 0);
    }
    free(first);
    free(second);
}

static void test_inline_asm_backend_rejects_invalid_ir(void) {
    Fixture fixture;
    TcPlatformProfile profile;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcImplError impl = TC_IMPL_OK;
    TcAnalysis *analysis;
    TcIR *ir;
    TcAArch64EmitStatus emit_status;
    char error[256];
    char *buffer = NULL;
    size_t length = 0u;
    FILE *stream;
    if (!make_fixture(&fixture,
                      "#program\nvar x: int32 = copy int32, 7\nunsafe then\n"
                      "    var y: int32 = asm.aarch64 in(x: reg) then\n"
                      "        add %0, %1, #1\n    end\n"
                      "    _ = writeln int32, y\nend\n", "#lib\n") ||
        !tc_profile_init_aarch64_linux_user(&profile)) {
        if (fixture.dir[0] != '\0') {
            free_fixture(&fixture);
        }
        CHECK(0);
        return;
    }
    analysis = tc_analyze_with_profile(fixture.root, &profile, profile.addr_width,
                                       NULL, 0, &status, &diag, &impl);
    free_fixture(&fixture);
    CHECK(analysis != NULL && status == TC_ANALYSIS_OK);
    if (analysis == NULL || status != TC_ANALYSIS_OK) {
        if (analysis != NULL) {
            tc_analysis_destroy(analysis);
        }
        return;
    }
    ir = (TcIR *)tc_analysis_ir(analysis);
    CHECK(ir != NULL && ir->nunits == 1u && ir->units[0].nblocks == 1u);
    if (ir == NULL || ir->nunits == 0u || ir->units[0].nblocks == 0u) {
        tc_analysis_destroy(analysis);
        return;
    }
    {
        TcInstr *instr = NULL;
        size_t i;
        for (i = 0u; i < ir->units[0].blocks[0].n; i++) {
            if (ir->units[0].blocks[0].instrs[i].op == TC_ASM) {
                instr = &ir->units[0].blocks[0].instrs[i];
                break;
            }
        }
        CHECK(instr != NULL && instr->aux != NULL);
        if (instr == NULL || instr->aux == NULL) {
            tc_analysis_destroy(analysis);
            return;
        }
        ((TcInstrAux *)instr->aux)->u.asm_body.target = TC_ASM_ARM32;
        stream = open_memstream(&buffer, &length);
        CHECK(stream != NULL);
        if (stream != NULL) {
            emit_status = tc_aarch64_emit_asm(stream, ir, &profile, profile.target,
                                              NULL, error, sizeof(error), NULL, NULL);
            fclose(stream);
            CHECK(emit_status == TC_AARCH64_EMIT_INTERNAL);
            free(buffer);
            buffer = NULL;
        }
        instr->aux = NULL;
        stream = open_memstream(&buffer, &length);
        CHECK(stream != NULL);
        if (stream != NULL) {
            emit_status = tc_aarch64_emit_asm(stream, ir, &profile, profile.target,
                                              NULL, error, sizeof(error), NULL, NULL);
            fclose(stream);
            CHECK(emit_status == TC_AARCH64_EMIT_INTERNAL);
            free(buffer);
        }
    }
    tc_analysis_destroy(analysis);
}

typedef int (*IntrinsicProfileInit)(TcPlatformProfile *profile);

static int emit_intrinsic_fixture(unsigned backend, FILE *stream, const TcIR *ir,
                                  const TcPlatformProfile *profile,
                                  char *error, size_t error_capacity) {
    if (backend == 0u) {
        return (int)tc_aarch64_emit_asm(stream, ir, profile, profile->target,
                                        NULL, error, error_capacity, NULL, NULL);
    }
    if (backend == 1u) {
        return (int)tc_arm32_emit_asm(stream, ir, profile, profile->target,
                                      NULL, error, error_capacity, NULL, NULL);
    }
    return (int)tc_riscv32_emit_asm(stream, ir, profile, profile->target,
                                    NULL, error, error_capacity, NULL, NULL);
}

static int intrinsic_emit_internal(unsigned backend) {
    if (backend == 0u) {
        return (int)TC_AARCH64_EMIT_INTERNAL;
    }
    if (backend == 1u) {
        return (int)TC_ARM32_EMIT_INTERNAL;
    }
    return (int)TC_RISCV32_EMIT_INTERNAL;
}

static void test_intrinsic_backend_rejects_type_mismatch(void) {
    static const IntrinsicProfileInit initializers[] = {
        tc_profile_init_aarch64_linux_user,
        tc_profile_init_arm32_baremetal,
        tc_profile_init_riscv32_baremetal
    };
    unsigned backend;
    for (backend = 0u; backend < 3u; backend++) {
        Fixture fixture;
        TcPlatformProfile profile;
        TcAnalysisStatus status;
        TcAnalysisDiag diag;
        TcImplError impl = TC_IMPL_OK;
        TcAnalysis *analysis;
        TcIR *ir;
        TcInstr *instr = NULL;
        TcVmStatus vm_status;
        TcVmResult vm_result;
        TcImplError vm_impl = TC_IMPL_OK;
        char error[256];
        char *buffer = NULL;
        size_t length = 0u;
        size_t i;
        FILE *stream;
        if (!initializers[backend](&profile) ||
            !make_fixture(&fixture, "#program\n_ = writeln int32, 7\n", "#lib\n")) {
            if (fixture.dir[0] != '\0') {
                free_fixture(&fixture);
            }
            CHECK(0);
            continue;
        }
        analysis = tc_analyze_with_profile(fixture.root, &profile,
                                           profile.addr_width, NULL, 0,
                                           &status, &diag, &impl);
        free_fixture(&fixture);
        CHECK(analysis != NULL && status == TC_ANALYSIS_OK);
        if (analysis == NULL || status != TC_ANALYSIS_OK) {
            if (analysis != NULL) {
                tc_analysis_destroy(analysis);
            }
            continue;
        }
        ir = (TcIR *)tc_analysis_ir(analysis);
        CHECK(ir != NULL && ir->nunits == 1u && ir->units[0].nblocks == 1u);
        if (ir == NULL || ir->nunits == 0u || ir->units[0].nblocks == 0u) {
            tc_analysis_destroy(analysis);
            continue;
        }
        for (i = 0u; i < ir->units[0].blocks[0].n; i++) {
            TcInstr *candidate = &ir->units[0].blocks[0].instrs[i];
            if (candidate->op == TC_INTRINSIC && candidate->aux != NULL &&
                candidate->aux->u.intrinsic.id == TC_INTR_RT_IO_WRITE_INT) {
                instr = candidate;
                break;
            }
        }
        CHECK(instr != NULL && instr->nargs == 3u);
        if (instr == NULL || instr->nargs != 3u) {
            tc_analysis_destroy(analysis);
            continue;
        }
        CHECK(instr->args[2].value.kind == TC_OP_CONST);
        CHECK(instr->args[2].value.konst.type != NULL &&
              instr->args[2].value.konst.type->tag == TC_TY_U64);
        instr->args[2].value.konst.bits = UINT64_C(0x100000000);
        stream = open_memstream(&buffer, &length);
        CHECK(stream != NULL);
        if (stream != NULL) {
            CHECK(emit_intrinsic_fixture(backend, stream, ir, &profile, error,
                                         sizeof(error)) ==
                  intrinsic_emit_internal(backend));
            fclose(stream);
            free(buffer);
            buffer = NULL;
        }
        vm_status = tc_vm_run(ir, &profile, &vm_result, &vm_impl);
        CHECK(vm_status == TC_VM_STATUS_IMPL);
        CHECK(vm_impl == TC_IMPL_INTERNAL);
        instr->args[2].value.konst.bits = 7u;
        instr->args[2].value.konst.type = tc_type_scalar(ir->types, TC_TY_U32);
        stream = open_memstream(&buffer, &length);
        CHECK(stream != NULL);
        if (stream != NULL) {
            CHECK(emit_intrinsic_fixture(backend, stream, ir, &profile, error,
                                         sizeof(error)) ==
                  intrinsic_emit_internal(backend));
            fclose(stream);
            free(buffer);
            buffer = NULL;
        }
        vm_status = tc_vm_run(ir, &profile, &vm_result, &vm_impl);
        CHECK(vm_status == TC_VM_STATUS_IMPL);
        CHECK(vm_impl == TC_IMPL_INTERNAL);

        instr->args[2].value.konst.type = tc_type_scalar(ir->types, TC_TY_U64);
        ((TcInstrAux *)instr->aux)->u.intrinsic.id = TC_INTR_RT_HEAP_ALLOC;
        instr->type = tc_type_scalar(ir->types, TC_TY_USIZE);
        instr->dst.kind = TC_OP_DISCARD;
        instr->nargs = 2u;
        stream = open_memstream(&buffer, &length);
        CHECK(stream != NULL);
        if (stream != NULL) {
            CHECK(emit_intrinsic_fixture(backend, stream, ir, &profile, error,
                                         sizeof(error)) ==
                  intrinsic_emit_internal(backend));
            fclose(stream);
            free(buffer);
            buffer = NULL;
        }
        vm_status = tc_vm_run(ir, &profile, &vm_result, &vm_impl);
        CHECK(vm_status == TC_VM_STATUS_IMPL);
        CHECK(vm_impl == TC_IMPL_INTERNAL);

        ((TcInstrAux *)instr->aux)->u.intrinsic.id = TC_INTR_RT_HEAP_FREE;
        instr->type = tc_type_scalar(ir->types, TC_TY_VOID);
        instr->nargs = 1u;
        stream = open_memstream(&buffer, &length);
        CHECK(stream != NULL);
        if (stream != NULL) {
            CHECK(emit_intrinsic_fixture(backend, stream, ir, &profile, error,
                                         sizeof(error)) ==
                  intrinsic_emit_internal(backend));
            fclose(stream);
            free(buffer);
        }
        vm_status = tc_vm_run(ir, &profile, &vm_result, &vm_impl);
        CHECK(vm_status == TC_VM_STATUS_IMPL);
        CHECK(vm_impl == TC_IMPL_INTERNAL);
        tc_analysis_destroy(analysis);
    }
}

static void test_intrinsic_bits_fold(void) {
    Fixture fixture;
    TcPlatformProfile profile;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcImplError impl = TC_IMPL_OK;
    TcAnalysis *analysis;
    TcIR *ir;
    TcUnit *unit;
    TcInstr *conversion = NULL;
    TcInstr *write = NULL;
    TcInstr *exit = NULL;
    const TcOperand *source = NULL;
    size_t i;
    if (!tc_profile_init_aarch64_linux_user(&profile) ||
        !make_fixture(&fixture,
                      "#program\nvar x: int64 = copy int64, 7\n"
                      "_ = writeln int64, x\n",
                      "#lib\n")) {
        if (fixture.dir[0] != '\0') {
            free_fixture(&fixture);
        }
        CHECK(0);
        return;
    }
    analysis = tc_analyze_with_profile(fixture.root, &profile,
                                       profile.addr_width, NULL, 0,
                                       &status, &diag, &impl);
    free_fixture(&fixture);
    CHECK(analysis != NULL && status == TC_ANALYSIS_OK);
    if (analysis == NULL || status != TC_ANALYSIS_OK) {
        if (analysis != NULL) {
            tc_analysis_destroy(analysis);
        }
        return;
    }
    ir = (TcIR *)tc_analysis_ir(analysis);
    CHECK(ir != NULL && ir->nunits == 1u && ir->units[0].nblocks == 1u);
    if (ir == NULL || ir->nunits == 0u || ir->units[0].nblocks == 0u) {
        tc_analysis_destroy(analysis);
        return;
    }
    unit = &ir->units[0];
    for (i = 0u; i < unit->blocks[0].n; i++) {
        TcInstr *candidate = &unit->blocks[0].instrs[i];
        if (candidate->op == TC_BITCAST) {
            conversion = candidate;
        } else if (candidate->op == TC_INTRINSIC && candidate->aux != NULL &&
                   candidate->aux->u.intrinsic.id ==
                       TC_INTR_RT_IO_WRITE_INT) {
            write = candidate;
        } else if (candidate->op == TC_INTRINSIC && candidate->aux != NULL &&
                   candidate->aux->u.intrinsic.id ==
                       TC_INTR_RT_PLATFORM_EXIT) {
            exit = candidate;
        }
    }
    CHECK(conversion != NULL && write != NULL && exit != NULL);
    if (conversion == NULL || write == NULL || exit == NULL) {
        tc_analysis_destroy(analysis);
        return;
    }
    CHECK(tc_be_intrinsic_bits_fold_at(ir, unit, profile.addr_width, 0u,
                                       conversion - unit->blocks[0].instrs,
                                       &source));
    CHECK(source == &conversion->args[0].value);
    CHECK(tc_be_intrinsic_bits_folded_source_at(
              ir, unit, profile.addr_width, 0u,
              (size_t)(write - unit->blocks[0].instrs), &source));
    write->args[0].value.konst.bits = (uint64_t)TC_TY_I32;
    CHECK(!tc_be_intrinsic_bits_fold_at(ir, unit, profile.addr_width, 0u,
                                        conversion - unit->blocks[0].instrs,
                                        NULL));
    write->args[0].value.konst.bits = (uint64_t)TC_TY_I64;
    exit->args[0].value.kind = TC_OP_VREG;
    exit->args[0].value.vreg = conversion->dst.vreg;
    CHECK(!tc_be_intrinsic_bits_fold_at(ir, unit, profile.addr_width, 0u,
                                        conversion - unit->blocks[0].instrs,
                                        NULL));
    tc_analysis_destroy(analysis);
}

static void test_aot_output_cleanup_error_domain(void) {
    TcAotOutputs outputs;
    int fd = open("/dev/null", O_RDONLY);
    CHECK(fd >= 0);
    if (fd < 0) {
        return;
    }
    CHECK(close(fd) == 0);
    tc_aot_outputs_init(&outputs);
    outputs.output[TC_AOT_OUTPUT_DUMP].staging_fd = fd;
    CHECK(tc_aot_outputs_release_observations(&outputs) == TC_IMPL_IO);
    tc_aot_outputs_discard(&outputs);
}

static void test_aot_workspace_identity_cleanup(void) {
    char root[1024];
    char moved[1200];
    char original[1200];
    char *old_tmp = getenv("TMPDIR");
    TcAotWorkspace workspace;
    struct stat st;
    if (old_tmp != NULL) {
        old_tmp = strdup(old_tmp);
        CHECK(old_tmp != NULL);
        if (old_tmp == NULL) {
            return;
        }
    }
    snprintf(root, sizeof(root), TC_TEST_TMP_ROOT "/tc-aot-workspace-XXXXXX");
    if (mkdtemp(root) == NULL) {
        free(old_tmp);
        return;
    }
    CHECK(access(root, F_OK) == 0);
    if (old_tmp != NULL) {
        CHECK(setenv("TMPDIR", root, 1) == 0);
    } else {
        CHECK(unsetenv("TMPDIR") == 0);
        CHECK(setenv("TMPDIR", root, 1) == 0);
    }
    CHECK(tc_aot_workspace_make(&workspace) == 0);
    if (workspace.fd >= 0) {
        CHECK(workspace.parent_fd >= 0);
        CHECK(fstat(workspace.fd, &st) == 0);
        CHECK(st.st_dev == workspace.identity.st_dev &&
              st.st_ino == workspace.identity.st_ino);
        snprintf(original, sizeof(original), "%s", workspace.raw_path);
        snprintf(moved, sizeof(moved), "%s.old", workspace.raw_path);
        CHECK(rename(workspace.raw_path, moved) == 0);
        CHECK(mkdir(workspace.raw_path, 0700) == 0);
        CHECK(tc_aot_workspace_cleanup(&workspace, 0) == TC_IMPL_IO);
        CHECK(lstat(original, &st) == 0 && S_ISDIR(st.st_mode));
        CHECK(stat(moved, &st) == 0 && S_ISDIR(st.st_mode));
        CHECK(rmdir(original) == 0);
        CHECK(rmdir(moved) == 0);
        CHECK(tc_aot_workspace_make(&workspace) == 0);
        if (workspace.fd >= 0) {
            snprintf(original, sizeof(original), "%s", workspace.raw_path);
            CHECK(tc_aot_workspace_cleanup(&workspace, 0) == TC_IMPL_OK);
            CHECK(access(original, F_OK) != 0);
            CHECK(tc_aot_workspace_cleanup(&workspace, 0) == TC_IMPL_OK);
        }
    }
    if (old_tmp != NULL) {
        CHECK(setenv("TMPDIR", old_tmp, 1) == 0);
    } else {
        CHECK(unsetenv("TMPDIR") == 0);
    }
    free(old_tmp);
    CHECK(rmdir(root) == 0);
}

static void test_inline_asm_audit_edges(void) {
    TcInstrAux aux;
    TcAsmClobber clobbers[10];
    TcInstr instr;
    TcBlock block;
    TcUnit unit;
    TcIR ir;
    uint64_t bytes = 0u;
    FILE *file;
    unsigned char truncated[16] = {0x7fu, 'E', 'L', 'F', 2u, 1u, 1u};
    char error[256];
    const char *bad_symbols[] = {"$d"};
    const char *duplicate_symbols[] = {"asm_test_root", "asm_test_root"};
    size_t i;
    memset(&aux, 0, sizeof(aux));
    memset(clobbers, 0, sizeof(clobbers));
    aux.kind = TC_INSTR_AUX_ASM;
    aux.u.asm_body.target = TC_ASM_AARCH64;
    aux.u.asm_body.clobbers = clobbers;
    aux.u.asm_body.clobber_count = 10u;
    for (i = 0u; i < 10u; i++) {
        clobbers[i].reg_id = (uint32_t)(19u + i);
    }
    CHECK(tc_asm_callee_saved_bytes(&aux, &bytes) && bytes == 160u);
    memset(&instr, 0, sizeof(instr));
    memset(&block, 0, sizeof(block));
    memset(&unit, 0, sizeof(unit));
    memset(&ir, 0, sizeof(ir));
    instr.op = TC_ASM;
    instr.aux = &aux;
    block.instrs = &instr;
    block.n = 1u;
    unit.blocks = &block;
    unit.nblocks = 1u;
    CHECK(tc_asm_unit_callee_saved_bytes(&unit, &bytes) && bytes == 160u);
    aux.u.asm_body.target = TC_ASM_ARM32;
    aux.u.asm_body.clobber_count = 2u;
    clobbers[0].reg_id = 4u;
    clobbers[1].reg_id = 10u;
    CHECK(tc_asm_callee_saved_bytes(&aux, &bytes) && bytes == 16u);
    aux.u.asm_body.target = TC_ASM_RISCV32;
    clobbers[0].reg_id = 18u;
    clobbers[1].reg_id = 27u;
    CHECK(tc_asm_callee_saved_bytes(&aux, &bytes) && bytes == 32u);
    CHECK(!tc_asm_callee_saved_bytes(NULL, &bytes));

    file = tmpfile();
    CHECK(file != NULL);
    if (file == NULL) {
        return;
    }
    CHECK(fwrite(truncated, 1u, sizeof(truncated), file) == sizeof(truncated));
    CHECK(fflush(file) == 0);
    CHECK(tc_asm_audit_object_fd(fileno(file), &ir, NULL, 0u, error,
                                sizeof(error)) == TC_IMPL_INTERNAL);
    CHECK(tc_asm_audit_object_fd(fileno(file), &ir, bad_symbols, 1u, error,
                                sizeof(error)) == TC_IMPL_INTERNAL);
    CHECK(tc_asm_audit_object_fd(fileno(file), &ir, duplicate_symbols, 2u,
                                error, sizeof(error)) == TC_IMPL_INTERNAL);
    CHECK(fclose(file) == 0);
}

int main(void) {
    test_source_file_table();
    test_source_file_oom_growth();
    test_lowering_shapes();
    test_frame_alignment();
    test_profile_limits();
    test_full_value_shapes();
    test_checked_shapes();
    test_hfa_and_indirect_return();
    test_aarch64_composite_threshold();
    test_static_initializer();
    test_abi_descriptor_match();
    test_arm32_emitter();
    test_arm32_add_identity();
    test_deterministic();
    test_inline_asm_backend_rejects_invalid_ir();
    test_intrinsic_backend_rejects_type_mismatch();
    test_intrinsic_bits_fold();
    test_aot_output_cleanup_error_domain();
    test_aot_workspace_identity_cleanup();
    test_inline_asm_audit_edges();
    if (failures != 0) {
        printf("aot.unit: %d failure(s), %d checks\n", failures, checks);
        return 1;
    }
    printf("aot.unit: %d checks passed\n", checks);
    return 0;
}
