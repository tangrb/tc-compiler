/* TC 0.0.54 enum frontend, SEM, CT and IR vectors. */
#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "frontend/ct.h"
#include "frontend/parse.h"
#include "frontend/sem.h"
#include "frontend/sem_internal.h"
#include "ir/structs.h"
#include "ir/type.h"

static int failures;
static size_t checks;

#define CHECK(condition)                                                          \
    do {                                                                          \
        checks++;                                                                 \
        if (!(condition)) {                                                         \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition);          \
            failures++;                                                           \
        }                                                                         \
    } while (0)

#define CHECK_EQ(actual, expected)                                                \
    do {                                                                          \
        long long actual_value = (long long)(actual);                             \
        long long expected_value = (long long)(expected);                         \
        checks++;                                                                 \
        if (actual_value != expected_value) {                                     \
            printf("FAIL %s:%d: %s == %s (%lld != %lld)\n", __FILE__, __LINE__,   \
                   #actual, #expected, actual_value, expected_value);             \
            failures++;                                                           \
        }                                                                         \
    } while (0)

typedef struct {
    char dir[1024];
    char root[1536];
    char lib[1536];
} Fixture;

static int write_text(const char *path, const char *text) {
    FILE *file = fopen(path, "wb");
    int ok = file != NULL;
    if (ok && fwrite(text, 1, strlen(text), file) != strlen(text)) {
        ok = 0;
    }
    if (file != NULL && fclose(file) != 0) {
        ok = 0;
    }
    return ok;
}

static int make_fixture(Fixture *fixture, const char *root_text,
                        const char *lib_text) {
    snprintf(fixture->dir, sizeof(fixture->dir), TC_TEST_TMP_ROOT "/tc-enum-XXXXXX");
    if (mkdtemp(fixture->dir) == NULL) {
        return 0;
    }
    snprintf(fixture->root, sizeof(fixture->root), "%s/root.tc", fixture->dir);
    snprintf(fixture->lib, sizeof(fixture->lib), "%s/lib.tc", fixture->dir);
    return write_text(fixture->root, root_text) &&
           write_text(fixture->lib, lib_text != NULL ? lib_text : "#lib\n");
}

static void free_fixture(Fixture *fixture) {
    unlink(fixture->root);
    unlink(fixture->lib);
    rmdir(fixture->dir);
}

static TcAnalysis *analyze_fixture(const Fixture *fixture, unsigned width,
                                    int sem_only, TcAnalysisStatus *status,
                                    TcAnalysisDiag *diag) {
    TcImplError impl = TC_IMPL_OK;
    TcAnalysis *analysis;
    if (sem_only) {
        analysis = tc_analyze_sem_only(fixture->root, width, NULL, 0, status,
                                       diag, &impl);
    } else {
        analysis = tc_analyze(fixture->root, width, NULL, 0, status, diag, &impl);
    }
    CHECK(analysis != NULL);
    return analysis;
}

static void expect_diag_detail(const char *source, const char *lib_source,
                               TcDiagCode code, const char *label,
                               int check_position, TcStage stage,
                               uint32_t line, uint32_t column,
                               int check_related, uint32_t related_line,
                               uint32_t related_column) {
    Fixture fixture;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcAnalysis *analysis;
    if (!make_fixture(&fixture, source, lib_source)) {
        CHECK(0);
        return;
    }
    analysis = analyze_fixture(&fixture, 64, 0, &status, &diag);
    free_fixture(&fixture);
    CHECK(analysis != NULL);
    if (analysis == NULL) {
        return;
    }
    CHECK(status == TC_ANALYSIS_DIAGNOSTIC);
    CHECK(diag.code == code);
    if (check_position) {
        CHECK(diag.stage == stage);
        CHECK_EQ(diag.span.line, line);
        CHECK_EQ(diag.span.column, column);
    }
    if (check_related) {
        CHECK(diag.has_related);
        CHECK_EQ(diag.related.line, related_line);
        CHECK_EQ(diag.related.column, related_column);
    }
    if (status != TC_ANALYSIS_DIAGNOSTIC || diag.code != code) {
        printf("FAIL %s: status=%d code=%d\n", label, (int)status,
               (int)diag.code);
    }
    tc_analysis_destroy(analysis);
}

static void expect_diag(const char *source, const char *lib_source,
                        TcDiagCode code, const char *label) {
    expect_diag_detail(source, lib_source, code, label, 0, TC_STAGE_SEM, 0, 0,
                       0, 0, 0);
}

static void expect_diag_at(const char *source, const char *lib_source,
                           TcDiagCode code, const char *label, TcStage stage,
                           uint32_t line, uint32_t column, int check_related,
                           uint32_t related_line, uint32_t related_column) {
    expect_diag_detail(source, lib_source, code, label, 1, stage, line, column,
                       check_related, related_line, related_column);
}

static void test_frontend(void) {
    static const char source[] =
        "#program\n"
        "enum Color : uint8 then\n"
        "    Red = 0\n"
        "    Green\n"
        "    Blue = add uint8, 1, 2\n"
        "end\n";
    TcParseModule *module = NULL;
    TcFrontendDiag diag;
    TcImplError impl = TC_IMPL_OK;
    int rc = tc_parse_source("enum.tc", (const uint8_t *)source, strlen(source),
                             &module, &diag, &impl);
    CHECK_EQ(rc, 0);
    CHECK(module != NULL);
    if (module == NULL) {
        return;
    }
    CHECK_EQ(module->nenums, 1);
    CHECK_EQ(module->enums[0].nvariants, 3);
    CHECK_EQ(module->enums[0].underlying.kind, TC_PTYPE_SCALAR);
    CHECK_EQ(module->enums[0].underlying.scalar, TC_TY_U8);
    CHECK_EQ(module->enums[0].variants[0].has_value, 1);
    CHECK_EQ(module->enums[0].variants[1].has_value, 0);
    CHECK_EQ(module->enums[0].variants[2].value.kind, TC_PCONST_OP);
    CHECK_EQ(module->enums[0].variants[2].value.as.op.op, TC_ADD);
    tc_parse_module_destroy(module);
}

static void test_sem(void) {
    static const char source[] =
        "#program\n"
        "enum E : uint8 then\n"
        "    A\n"
        "end\n"
        "enum F : uint8 then\n"
        "    A\n"
        "end\n"
        "struct Box then\n"
        "    var e: E\n"
        "end\n";
    Fixture fixture;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcAnalysis *analysis;
    const TcEnumDef *e;
    const TcEnumDef *f;
    const TcStructDef *box;
    if (!make_fixture(&fixture, source, NULL)) {
        CHECK(0);
        return;
    }
    analysis = analyze_fixture(&fixture, 32, 1, &status, &diag);
    free_fixture(&fixture);
    CHECK(analysis != NULL);
    if (analysis == NULL) {
        return;
    }
    CHECK(status == TC_ANALYSIS_OK);
    e = tc_analysis_find_enum(analysis, NULL, "E");
    f = tc_analysis_find_enum(analysis, NULL, "F");
    box = tc_analysis_find_struct(analysis, NULL, "Box");
    CHECK(e != NULL && f != NULL && box != NULL);
    if (e != NULL && f != NULL && box != NULL) {
        CHECK(!tc_type_equal(e->type, f->type));
        CHECK(!tc_type_equal(e->type, e->underlying));
        CHECK_EQ(tc_sem_type_bits(analysis, e->type), 8);
        CHECK_EQ(tc_sem_type_size(analysis, e->type, &(int){0}), 1);
        CHECK(tc_type_equal(box->fields[0].type, e->type));
        CHECK_EQ(e->type->tag, TC_TY_STRUCT);
    }
    tc_analysis_destroy(analysis);

    expect_diag_at("#program\nenum E : uint8 then\nend\n", NULL,
                   TC_CE_EMPTY_ENUM, "empty enum", TC_STAGE_SEM, 2, 6, 0, 0,
                   0);
    expect_diag_at("#program\nenum E : uint8 then\n A\n A\nend\n", NULL,
                   TC_CE_DUPLICATE_ENUMERATOR, "duplicate enumerator",
                   TC_STAGE_SEM, 4, 2, 1, 3, 2);
    expect_diag_at("#program\nenum E : bool then\n A\nend\n", NULL,
                   TC_CE_ENUM_UNDERLYING_TYPE, "invalid underlying type",
                   TC_STAGE_SEM, 2, 10, 0, 0, 0);
    expect_diag("#program\nenum E : uint8 then\n A\nend\n"
                "var e: E = cast E, 1\n", NULL,
                TC_CE_TYPE_MISMATCH, "integer to enum");
    expect_diag("#program\nenum E : uint8 then\n A\nend\n"
                "var e: E = add E, E.A, E.A\n", NULL,
                TC_CE_TYPE_MISMATCH, "enum arithmetic");
    expect_diag("#program\nenum E : uint8 then\n A\nend\n"
                "var e: E = bitcast E, 1\n", NULL,
                TC_CE_TYPE_MISMATCH, "enum bitcast");
    expect_diag("#program\nenum E : uint8 then\n A\nend\n"
                "var e: E = copy E, A\n", NULL,
                TC_CE_UNDEFINED_NAME, "bare enumerator");
    expect_diag("#program\nenum E : uint8 then\n A\nend\n"
                "E.A = copy E, E.A\n", NULL,
                TC_CE_CONST_ASSIGNMENT, "enumerator assignment");
    expect_diag("#program\nenum E : uint8 then\n A\nend\n"
                "unsafe then\n var p: ptr<E> = addr E, E.A\nend\n", NULL,
                TC_CE_ADDR_OF_CONST, "enumerator address");
    expect_diag("#program\nimport lib\nvar e: lib.H = copy lib.H, lib.H.X\n",
                "#lib\nprivate enum H : uint8 then\n X\nend\n",
                TC_CE_PRIVATE_ACCESS, "private enumerator");
    expect_diag("#program\nimport lib\n",
                "#lib\nprivate enum H : uint8 then\n X\nend\n"
                "public func f() H then\n _ = return H.X\nend\n",
                TC_CE_PRIVATE_TYPE, "private enum in public signature");
}

static void test_ct(void) {
    static const char source[] =
        "#program\n"
        "enum E : int16 then\n"
        "    A = -2\n"
        "    B\n"
        "    C = add int16, E.B, 4\n"
        "end\n"
        "const K: E = E.C\n";
    Fixture fixture;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcAnalysis *analysis;
    const TcEnumDef *e;
    const TcCtValue *value;
    if (!make_fixture(&fixture, source, NULL)) {
        CHECK(0);
        return;
    }
    analysis = analyze_fixture(&fixture, 64, 0, &status, &diag);
    free_fixture(&fixture);
    CHECK(analysis != NULL);
    if (analysis == NULL) {
        return;
    }
    CHECK(status == TC_ANALYSIS_OK);
    e = tc_analysis_find_enum(analysis, NULL, "E");
    CHECK(e != NULL);
    if (e != NULL) {
        CHECK_EQ(e->nvariants, 3);
        CHECK_EQ((uint64_t)e->variants[0].bits, UINT64_C(0xfffe));
        CHECK_EQ((uint64_t)e->variants[1].bits, UINT64_C(0xffff));
        CHECK_EQ((uint64_t)e->variants[2].bits, UINT64_C(3));
    }
    value = tc_ct_local_value(analysis, 0, SIZE_MAX, 0);
    CHECK(value != NULL);
    if (value != NULL) {
        CHECK_EQ(value->kind, TC_CT_SCALAR);
        CHECK_EQ(value->bits, UINT64_C(3));
    }
    tc_analysis_destroy(analysis);

    expect_diag_at("#program\nenum E : uint8 then\n A = 1\n B = 1\nend\n",
                   NULL, TC_CE_ENUM_VALUE_RANGE, "duplicate enum value",
                   TC_STAGE_CT, 4, 2, 0, 0, 0);
    expect_diag_at("#program\nenum E : uint8 then\n A = 256\nend\n",
                   NULL, TC_CE_ENUM_VALUE_RANGE, "enum literal range",
                   TC_STAGE_CT, 3, 2, 0, 0, 0);
    expect_diag("#program\nenum E : uint8 then\n A = add uint8, 256, 0\nend\n",
                NULL, TC_CE_ENUM_VALUE_RANGE, "nested enum literal range");
    expect_diag_at("#program\nenum E : uint8 then\n A = 255\n B\nend\n",
                   NULL, TC_CE_ENUM_VALUE_RANGE,
                   "enum auto increment overflow", TC_STAGE_CT, 4, 2, 0, 0,
                   0);
    expect_diag_at("#program\nenum E : int8 then\n A = -1\n B\n C = 0\nend\n",
                    NULL, TC_CE_ENUM_VALUE_RANGE,
                    "signed auto increment wraps before duplicate check",
                    TC_STAGE_CT, 5, 2, 0, 0, 0);
    expect_diag("#program\nenum E : int8 then\n A = add int8, 127, 1\nend\n",
                NULL, TC_CE_CONST_OVERFLOW, "enum expression overflow");
    expect_diag("#program\nenum E : int8 then\n A = cast int8, 128\nend\n",
                NULL, TC_CE_CONST_CAST, "enum cast failure");
    expect_diag("#program\nenum E : uint8 then\n A = E.B\n B = 1\nend\n",
                NULL, TC_CE_UNDEFINED_NAME, "enum forward reference");
    expect_diag("#program\nimport lib\n",
                "#lib\npublic enum E : uint8 then\n A = Self.K\nend\n"
                "public const K: uint8 = 1\n",
                TC_CE_UNDEFINED_NAME, "later module const");
}

static void test_ir(void) {
    static const char source[] =
        "#program\n"
        "enum E : uint8 then\n"
        "    A = 7\n"
        "end\n"
        "struct Box then\n"
        "    var e: E\n"
        "end\n"
        "var b: Box = make Box, E.A\n"
        "var e: E = copy E, b.e\n"
        "var n: uint8 = cast uint8, e\n"
        "_ = writeln uint8, n\n";
    Fixture fixture;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcAnalysis *analysis;
    const TcIR *ir;
    const TcUnit *top;
    size_t i;
    if (!make_fixture(&fixture, source, NULL)) {
        CHECK(0);
        return;
    }
    analysis = analyze_fixture(&fixture, 64, 0, &status, &diag);
    free_fixture(&fixture);
    CHECK(analysis != NULL);
    if (analysis == NULL) {
        return;
    }
    CHECK(status == TC_ANALYSIS_OK);
    ir = tc_analysis_ir(analysis);
    CHECK(ir != NULL);
    if (ir == NULL) {
        tc_analysis_destroy(analysis);
        return;
    }
    CHECK_EQ(ir->nstructs, 1);
    CHECK_EQ(ir->structs[0].fields[0].type->tag, TC_TY_U8);
    top = NULL;
    for (i = 0; i < ir->nunits; i++) {
        if (ir->units[i].func_id == TC_UNIT_TOP_LEVEL) {
            top = &ir->units[i];
            break;
        }
    }
    CHECK(top != NULL);
    if (top != NULL) {
        size_t b;
        int saw_variant = 0;
        for (b = 0; b < top->nblocks; b++) {
            const TcBlock *block = &top->blocks[b];
            size_t k;
            for (k = 0; k < block->n; k++) {
                const TcInstr *instr = &block->instrs[k];
                size_t a;
                CHECK(instr->type == NULL || instr->type->tag != TC_TY_STRUCT ||
                      instr->type->struct_.struct_id < ir->nstructs);
                for (a = 0; a < instr->nargs; a++) {
                    const TcOperand *operand = &instr->args[a].value;
                    if (operand->kind == TC_OP_CONST) {
                        CHECK(operand->konst.type == NULL ||
                              operand->konst.type->tag != TC_TY_STRUCT ||
                              operand->konst.type->struct_.struct_id < ir->nstructs);
                        if (instr->op == TC_MAKE && operand->konst.bits == 7) {
                            saw_variant = 1;
                        }
                    }
                }
            }
        }
        CHECK(saw_variant);
    }
    for (i = 0; i < ir->nobjects; i++) {
        CHECK(ir->objects[i].type == NULL ||
              ir->objects[i].type->tag != TC_TY_STRUCT ||
              ir->objects[i].type->struct_.struct_id < ir->nstructs);
    }
    tc_analysis_destroy(analysis);
}

int main(int argc, char **argv) {
    if (argc != 2) {
        return 2;
    }
    if (strcmp(argv[1], "frontend") == 0) {
        test_frontend();
        test_sem();
    } else if (strcmp(argv[1], "sem") == 0) {
        test_sem();
    } else if (strcmp(argv[1], "ct") == 0) {
        test_ct();
    } else if (strcmp(argv[1], "ir") == 0) {
        test_ir();
    } else {
        return 2;
    }
    if (failures != 0) {
        printf("enum %s: %d failure(s), %zu checks\n", argv[1], failures,
               checks);
        return 1;
    }
    printf("enum %s: %zu checks passed\n", argv[1], checks);
    return 0;
}
