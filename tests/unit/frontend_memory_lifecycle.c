#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

#include "frontend/sem.h"
#include "frontend/sem_internal.h"
#include "frontend/ct.h"
#include "ir/print.h"
#include "runtime/profile.h"

static int failures;

#define CHECK(condition)                                                        \
    do {                                                                        \
        if (!(condition)) {                                                     \
            fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition); \
            failures++;                                                         \
        }                                                                       \
    } while (0)

static int write_text(const char *path, const char *text) {
    FILE *file = fopen(path, "wb");
    size_t size = strlen(text);
    int ok = 0;
    if (file == NULL) {
        return 0;
    }
    if (fwrite(text, 1u, size, file) == size) {
        ok = fclose(file) == 0;
    } else {
        (void)fclose(file);
    }
    return ok;
}

static void check_lookup(TcAnalysis *analysis, const char *library) {
    const TcStructDef *structure = tc_analysis_find_struct(analysis, library, "S");
    const TcFuncSig *function = tc_analysis_find_func(analysis, library, "f");
    const char *member = tc_analysis_member_module(analysis, library, "K");
    CHECK(structure != NULL && structure->nfields == 1u);
    CHECK(function != NULL && function->ret != NULL);
    CHECK(member != NULL && strcmp(member, library) == 0);
    CHECK(tc_arena_contains(&analysis->arena, structure));
    CHECK(tc_arena_contains(&analysis->arena, function));
}

static void check_ir_ownership(TcAnalysis *analysis, const TcIR *ir) {
    size_t i;
    CHECK(tc_arena_contains(&analysis->ir_arena, ir));
    CHECK(tc_arena_contains(&analysis->ir_arena, ir->modules));
    CHECK(tc_arena_contains(&analysis->ir_arena, ir->structs));
    CHECK(tc_arena_contains(&analysis->ir_arena, ir->funcs));
    CHECK(tc_arena_contains(&analysis->ir_arena, ir->consts));
    CHECK(tc_arena_contains(&analysis->ir_arena, ir->objects));
    CHECK(tc_arena_contains(&analysis->ir_arena, ir->units));
    for (i = 0; i < ir->nmodules; i++) {
        CHECK(tc_arena_contains(&analysis->ir_arena, ir->modules[i].path));
    }
    for (i = 0; i < ir->nstructs; i++) {
        size_t f;
        CHECK(tc_arena_contains(&analysis->ir_arena, ir->structs[i].name));
        CHECK(tc_arena_contains(&analysis->ir_arena, ir->structs[i].fields));
        for (f = 0; f < ir->structs[i].nfields; f++) {
            CHECK(tc_arena_contains(&analysis->ir_arena,
                                    ir->structs[i].fields[f].name));
        }
    }
    for (i = 0; i < ir->nfuncs; i++) {
        size_t p;
        CHECK(tc_arena_contains(&analysis->ir_arena, ir->funcs[i].name));
        CHECK(tc_arena_contains(&analysis->ir_arena, ir->funcs[i].sig.params));
        CHECK(tc_arena_contains(&analysis->ir_arena, ir->funcs[i].body));
        for (p = 0; p < ir->funcs[i].sig.nparams; p++) {
            CHECK(tc_arena_contains(&analysis->ir_arena,
                                    ir->funcs[i].sig.params[p].name));
        }
    }
    for (i = 0; i < ir->nconsts; i++) {
        CHECK(tc_arena_contains(&analysis->ir_arena, ir->consts[i].name));
        if (ir->consts[i].init != NULL) {
            CHECK(tc_arena_contains(&analysis->ir_arena, ir->consts[i].init));
            CHECK(tc_arena_contains(&analysis->ir_arena,
                                    ir->consts[i].init->bytes));
        }
    }
    for (i = 0; i < ir->nobjects; i++) {
        if (ir->objects[i].init != NULL) {
            CHECK(tc_arena_contains(&analysis->ir_arena, ir->objects[i].init));
            CHECK(tc_arena_contains(&analysis->ir_arena,
                                    ir->objects[i].init->bytes));
        }
    }
    for (i = 0; i < ir->nunits; i++) {
        const TcUnit *unit = &ir->units[i];
        size_t b;
        CHECK(tc_arena_contains(&analysis->ir_arena, unit->blocks));
        CHECK(tc_arena_contains(&analysis->ir_arena, unit->vreg_types));
        CHECK(tc_arena_contains(&analysis->ir_arena, unit->vreg_objects));
        for (b = 0; b < unit->nblocks; b++) {
            const TcBlock *block = &unit->blocks[b];
            size_t k;
            CHECK(tc_arena_contains(&analysis->ir_arena, block->instrs));
            CHECK(tc_arena_contains(&analysis->ir_arena, block->succs));
            CHECK(tc_arena_contains(&analysis->ir_arena, block->preds));
            for (k = 0; k < block->n; k++) {
                const TcInstr *instr = &block->instrs[k];
                size_t a;
                CHECK(tc_arena_contains(&analysis->ir_arena, instr->args));
                CHECK(tc_arena_contains(&analysis->ir_arena,
                                        instr->switch_targets));
                if (instr->aux != NULL) {
                    CHECK(tc_arena_contains(&analysis->ir_arena, instr->aux));
                    if (instr->op == TC_ASM) {
                        const TcInstrAux *aux = instr->aux;
                        size_t a;
                        CHECK(tc_arena_contains(&analysis->ir_arena,
                                                aux->u.asm_body.text));
                        CHECK(tc_arena_contains(&analysis->ir_arena,
                                                aux->u.asm_body.operands));
                        CHECK(tc_arena_contains(&analysis->ir_arena,
                                                aux->u.asm_body.output_objects));
                        CHECK(tc_arena_contains(&analysis->ir_arena,
                                                aux->u.asm_body.clobbers));
                        CHECK(tc_arena_contains(&analysis->ir_arena,
                                                aux->u.asm_body.labels));
                        CHECK(tc_arena_contains(&analysis->ir_arena,
                                                aux->u.asm_body.line_spans));
                        for (a = 0; a < aux->u.asm_body.operand_count; a++) {
                            if (aux->u.asm_body.operands[a].src.kind ==
                                TC_OP_FIELD) {
                                CHECK(tc_arena_contains(
                                    &analysis->ir_arena,
                                    aux->u.asm_body.operands[a].src.field.fields));
                            }
                        }
                    }
                }
                for (a = 0; a < instr->nargs; a++) {
                    if (instr->args[a].name != NULL) {
                        CHECK(tc_arena_contains(&analysis->ir_arena,
                                                instr->args[a].name));
                    }
                    if (instr->args[a].value.kind == TC_OP_FIELD) {
                        CHECK(tc_arena_contains(
                            &analysis->ir_arena,
                            instr->args[a].value.field.fields));
                    }
                }
            }
        }
    }
}

static void check_span_file_identity(const TcIR *ir) {
    size_t u;
    for (u = 0; u < ir->nunits; u++) {
        const TcUnit *unit = &ir->units[u];
        size_t b;
        for (b = 0; b < unit->nblocks; b++) {
            const TcBlock *block = &unit->blocks[b];
            size_t i;
            for (i = 0; i < block->n; i++) {
                const TcInstr *instr = &block->instrs[i];
                size_t v;
                if (instr->span.file == NULL) {
                    continue;
                }
                for (v = 0; v < ir->nunits; v++) {
                    const TcUnit *other = &ir->units[v];
                    size_t c;
                    for (c = 0; c < other->nblocks; c++) {
                        const TcBlock *other_block = &other->blocks[c];
                        size_t j;
                        for (j = 0; j < other_block->n; j++) {
                            const TcInstr *candidate = &other_block->instrs[j];
                            if (candidate->span.file != NULL &&
                                strcmp(candidate->span.file, instr->span.file) == 0) {
                                CHECK(candidate->span.file == instr->span.file);
                            }
                        }
                    }
                }
            }
        }
    }
}

static void check_diagnostic_cleanup(const char *root, int sem_only) {
    TcPlatformProfile profile;
    TcAnalysisStatus status = TC_ANALYSIS_IMPL;
    TcAnalysisDiag diag;
    TcImplError impl = TC_IMPL_OK;
    TcAnalysis *analysis;
    CHECK(tc_profile_init_aarch64_linux_user(&profile));
    analysis = sem_only
                   ? tc_analyze_sem_only(root, profile.addr_width, NULL, 0,
                                         &status, &diag, &impl)
                   : tc_analyze_with_profile(root, &profile,
                                             profile.addr_width, NULL, 0,
                                             &status, &diag, &impl);
    CHECK(analysis != NULL);
    if (analysis == NULL) {
        return;
    }
    CHECK(status == TC_ANALYSIS_DIAGNOSTIC);
    CHECK(impl == TC_IMPL_OK);
    CHECK(diag.code == TC_CE_DUPLICATE_MEMBER);
    CHECK(analysis->retained_published);
    CHECK(analysis->parse_released == sem_only);
    CHECK(analysis->sem_scratch.head == NULL);
    CHECK(analysis->function_scratch.head == NULL);
    CHECK((analysis->graph->modules[0].parse == NULL) == sem_only);
    CHECK((analysis->graph->modules[1].parse == NULL) == sem_only);
    CHECK(tc_analysis_ir(analysis) == NULL);
    tc_analysis_destroy(analysis);
}

static void check_sem_only(const char *root, const char *library) {
    TcAnalysisStatus status = TC_ANALYSIS_IMPL;
    TcAnalysisDiag diag;
    TcImplError impl = TC_IMPL_OK;
    TcAnalysis *analysis = tc_analyze_sem_only(root, 64, NULL, 0, &status,
                                               &diag, &impl);
    CHECK(analysis != NULL);
    if (analysis == NULL) {
        return;
    }
    CHECK(status == TC_ANALYSIS_OK);
    CHECK(impl == TC_IMPL_OK);
    CHECK(analysis->retained_published);
    CHECK(analysis->parse_released);
    CHECK(analysis->sem_scratch.head == NULL);
    CHECK(analysis->function_scratch.head == NULL);
    CHECK(analysis->graph->modules[0].parse == NULL);
    CHECK(analysis->graph->modules[1].parse == NULL);
    CHECK(tc_analysis_ir(analysis) == NULL);
    check_lookup(analysis, library);
    tc_analysis_destroy(analysis);
}

static void check_full_unguarded(const char *root, const char *library,
                                 const char *dump_path) {
    TcPlatformProfile profile;
    TcAnalysisStatus status = TC_ANALYSIS_IMPL;
    TcAnalysisDiag diag;
    TcImplError impl = TC_IMPL_OK;
    TcAnalysis *analysis;
    const TcIR *ir;
    FILE *dump;
    int found_image = 0;
    size_t i;
    CHECK(tc_profile_init_aarch64_linux_user(&profile));
    analysis = tc_analyze_with_profile(root, &profile, profile.addr_width,
                                       NULL, 0, &status, &diag, &impl);
    CHECK(analysis != NULL);
    if (analysis == NULL) {
        return;
    }
    CHECK(status == TC_ANALYSIS_OK);
    CHECK(impl == TC_IMPL_OK);
    CHECK(analysis->retained_published);
    CHECK(analysis->parse_released);
    CHECK(analysis->sem_scratch.head == NULL);
    CHECK(analysis->function_scratch.head == NULL);
    CHECK(analysis->ct_arena.head == NULL);
    CHECK(analysis->ir_builder.head == NULL);
    CHECK(analysis->ir_arena.head != NULL);
    CHECK(analysis->graph->modules[0].parse == NULL);
    CHECK(analysis->graph->modules[1].parse == NULL);
    check_lookup(analysis, library);
    ir = tc_analysis_ir(analysis);
    CHECK(ir != NULL);
    if (ir == NULL) {
        tc_analysis_destroy(analysis);
        return;
    }
    check_ir_ownership(analysis, ir);
    check_span_file_identity(ir);
    CHECK(ir->nfuncs == 2u && ir->funcs[0].body >= ir->units &&
          ir->funcs[0].body < ir->units + ir->nunits);
    for (i = 0; i < ir->nconsts; i++) {
        if (strcmp(ir->consts[i].name, "S0") == 0) {
            found_image = 1;
            CHECK(ir->consts[i].init != NULL);
            CHECK(ir->consts[i].init->size == 4u);
            CHECK(ir->consts[i].init->bytes[0] == 7u);
        }
    }
    CHECK(found_image);
    {
        const TcCtValue *value = tc_ct_module_value(analysis, 1, 1u);
        const TcCtValue *shared = tc_ct_module_value(analysis, 1, 2u);
        int image_ok = 0;
        const TcInitImage *image;
        CHECK(value != NULL);
        CHECK(shared == value);
        CHECK(tc_arena_contains(&analysis->arena, value));
        image = tc_ct_value_image(analysis, value, &image_ok);
        CHECK(image_ok && image != NULL);
        CHECK(tc_arena_contains(&analysis->arena, image));
        CHECK(tc_arena_contains(&analysis->arena, image->bytes));
    }
    dump = fopen(dump_path, "wb");
    CHECK(dump != NULL);
    if (dump != NULL) {
        CHECK(tc_ir_print(ir, dump) == 0);
        CHECK(fclose(dump) == 0);
    }
    tc_analysis_destroy(analysis);
}

static void check_full(const char *root, const char *library,
                       const char *dump_path) {
    pid_t child = fork();
    int status = 0;
    CHECK(child >= 0);
    if (child == 0) {
        alarm(30);
        check_full_unguarded(root, library, dump_path);
        _exit(failures == 0 ? 0 : 1);
    }
    if (child > 0) {
        CHECK(waitpid(child, &status, 0) == child);
        CHECK(WIFEXITED(status) && WEXITSTATUS(status) == 0);
    }
}

int main(void) {
    char directory[] = TC_TEST_TMP_ROOT "/tc-frontend-lifecycle-XXXXXX";
    char library[512];
    char root[512];
    char dump[512];
    char bad_library[512];
    char bad_root[512];
    if (mkdtemp(directory) == NULL) {
        perror("mkdtemp");
        return 1;
    }
    snprintf(library, sizeof(library), "%s/lib.tc", directory);
    snprintf(root, sizeof(root), "%s/root.tc", directory);
    snprintf(dump, sizeof(dump), "%s/ir.txt", directory);
    snprintf(bad_library, sizeof(bad_library), "%s/badlib.tc", directory);
    snprintf(bad_root, sizeof(bad_root), "%s/bad-root.tc", directory);
    if (!write_text(library,
                    "#lib\n"
                    "public struct S then\n"
                    "    var x: int32\n"
                    "end\n"
                    "public const K: int32 = add int32, 1, 2\n"
                    "public const S0: S = make S, 7\n"
                    "public const S1: S = Self.S0\n"
                    "public static var counter: int32 = 5\n"
                    "public func f(a: int32) int32 then\n"
                    "    var x: int32 = copy int32, a\n"
                    "    _ = return x\n"
                    "end\n"
                    "public func g() int32 then\n"
                    "    unsafe then\n"
                    "        var y: int32 = asm.aarch64 then\n"
                    "            mov %0, #1\n"
                    "        end\n"
                    "        _ = return y\n"
                    "    end\n"
                    "end\n") ||
        !write_text(root,
                    "#program\n"
                    "import lib\n"
                    "var y: int32 = copy int32, lib.K\n"
                    "_ = write int32, y\n"
                    "var bits: int64 = copy int64, 0\n"
                    "unsafe then\n"
                    "    var fp: fnptr<void> = bitcast fnptr<void>, bits\n"
                    "end\n")) {
        CHECK(0);
    } else {
        check_sem_only(root, library);
        check_full(root, library, dump);
    }
    if (write_text(bad_library,
                   "#lib\n"
                   "public const K: int32 = 1\n"
                   "public const K: int32 = 2\n") &&
        write_text(bad_root, "#program\nimport badlib\n")) {
        check_diagnostic_cleanup(bad_root, 0);
        check_diagnostic_cleanup(bad_root, 1);
    } else {
        CHECK(0);
    }
    (void)unlink(dump);
    (void)unlink(root);
    (void)unlink(library);
    (void)unlink(bad_root);
    (void)unlink(bad_library);
    (void)rmdir(directory);
    if (failures != 0) {
        fprintf(stderr, "frontend-memory lifecycle: %d failure(s)\n", failures);
        return 1;
    }
    puts("{\"schema\":\"tc-frontend-memory-lifecycle-v1\","
         "\"status\":\"passed\",\"sem_only\":{\"retained\":true,"
         "\"parse_released\":true,\"sem_scratch_released\":true,"
         "\"function_scratch_released\":true},\"full\":{\"ir_frozen\":true,"
         "\"ct_released\":true,\"ir_builder_released\":true,"
         "\"parse_released\":true,\"lookup_stable\":true}}");
    return 0;
}
