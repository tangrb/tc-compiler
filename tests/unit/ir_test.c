/* TC 0.0.46 IR finalization unit tests (design §3, §12.11-§12.13).
 *
 * These are L1 checks of the private analysis/IR interface.  They pin:
 *   - module/struct/function/const/object identity and module instance ids,
 *   - frozen type table binding and per-profile layout in TcObject,
 *   - flat IR operands: vreg/field index paths/const/label/func/struct,
 *     no source names, retained 1-based spans, named call/make arguments,
 *   - explicit CFG edges (br_if keeps both edges; unreachable blocks),
 *   - const inlining (no const object; aggregate const -> make at the use),
 *   - static and frame object tables, static initializer images,
 *   - the deterministic textual dump.
 *
 * Case ids are referenced by the traceability matrix.
 */
/* mkdtemp/unlink require POSIX 2008 exposure. */
#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "temp_file.h"

#include "frontend/sem.h"
#include "ir/intrinsic.h"
#include "ir/print.h"
#include "ir/structs.h"
#include "runtime/profile.h"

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

#define CHECK_EQ(a, b)                                                         \
    do {                                                                       \
        long long va_ = (long long)(a);                                        \
        long long vb_ = (long long)(b);                                        \
        checks++;                                                              \
        if (va_ != vb_) {                                                      \
            printf("FAIL %s:%d: %s == %s (%lld != %lld)\n", __FILE__, __LINE__, \
                   #a, #b, va_, vb_);                                          \
            failures++;                                                        \
        }                                                                      \
    } while (0)

static int write_text_file(const char *path, const char *text) {
    FILE *file = fopen(path, "wb");
    if (file == NULL) {
        return 0;
    }
    if (fwrite(text, 1, strlen(text), file) != strlen(text)) {
        fclose(file);
        return 0;
    }
    return fclose(file) == 0;
}

typedef struct {
    char dir[1024];
    char root[1536];
    char lib[1536];
} Fixture;

static int make_fixture(Fixture *fixture, const char *root_text,
                        const char *lib_text) {
    snprintf(fixture->dir, sizeof(fixture->dir), TC_TEST_TMP_ROOT "/tc-ir-XXXXXX");
    if (mkdtemp(fixture->dir) == NULL) {
        return 0;
    }
    snprintf(fixture->root, sizeof(fixture->root), "%s/root.tc",
             fixture->dir);
    snprintf(fixture->lib, sizeof(fixture->lib), "%s/lib.tc", fixture->dir);
    if (!write_text_file(fixture->root, root_text) ||
        !write_text_file(fixture->lib, lib_text)) {
        return 0;
    }
    return 1;
}

static void free_fixture(Fixture *fixture) {
    unlink(fixture->root);
    unlink(fixture->lib);
    rmdir(fixture->dir);
}

static TcAnalysis *analyze_fixture(const Fixture *fixture, unsigned width,
                                   TcAnalysisStatus *status,
                                   TcAnalysisDiag *diag) {
    TcImplError impl = TC_IMPL_OK;
    return tc_analyze(fixture->root, width, NULL, 0, status, diag, &impl);
}

typedef struct {
    TcAllocator allocator;
    size_t requested;
} CountingAllocator;

static void count_request(CountingAllocator *counter, size_t size) {
    if (size > SIZE_MAX - counter->requested) {
        counter->requested = SIZE_MAX;
    } else {
        counter->requested += size;
    }
}

static void *counting_alloc(void *ctx, size_t size) {
    CountingAllocator *counter = (CountingAllocator *)ctx;
    count_request(counter, size);
    return malloc(size);
}

static void *counting_realloc(void *ctx, void *ptr, size_t size) {
    CountingAllocator *counter = (CountingAllocator *)ctx;
    count_request(counter, size);
    return realloc(ptr, size);
}

static void counting_free(void *ctx, void *ptr) {
    (void)ctx;
    free(ptr);
}

static int write_linear_source(const char *path, size_t count) {
    FILE *file = fopen(path, "wb");
    size_t i;
    int ok = file != NULL;
    if (ok && fputs("#program\n", file) == EOF) {
        ok = 0;
    }
    for (i = 0; ok && i < count; i++) {
        if (fprintf(file, "_ = writeln int32, %zu\n", i) < 0) {
            ok = 0;
        }
    }
    if (file != NULL && fclose(file) != 0) {
        ok = 0;
    }
    return ok;
}

static const TcInstr *instr_at(const TcUnit *unit, size_t block, size_t index) {
    if (unit == NULL || block >= unit->nblocks ||
        index >= unit->blocks[block].n) {
        return NULL;
    }
    return &unit->blocks[block].instrs[index];
}

static const TcUnit *find_unit(const TcIR *ir, uint32_t func_id) {
    size_t i;
    for (i = 0; i < ir->nunits; i++) {
        if (ir->units[i].func_id == func_id) {
            return &ir->units[i];
        }
    }
    return NULL;
}

/* Structural invariants over one unit. */
static void validate_unit(const TcIR *ir, const TcUnit *unit) {
    size_t bi;
    for (bi = 0; bi < unit->nblocks; bi++) {
        const TcBlock *block = &unit->blocks[bi];
        size_t ii;
        CHECK(block->id == bi);
        for (ii = 0; ii < block->n; ii++) {
            const TcInstr *instr = &block->instrs[ii];
            size_t ai;
            CHECK(instr->span.line >= 1);
            CHECK(instr->span.column >= 1);
            CHECK(tc_instr_lhs_is_valid(instr));
            for (ai = 0; ai < instr->nargs; ai++) {
                const TcOperand *op = &instr->args[ai].value;
                if (op->kind == TC_OP_VREG) {
                    CHECK(op->vreg < unit->nvregs);
                } else if (op->kind == TC_OP_FIELD) {
                    const TcType *type;
                    size_t fi;
                    CHECK(op->field.base < unit->nvregs);
                    type = unit->vreg_types[op->field.base];
                    for (fi = 0; fi < op->field.nfields; fi++) {
                        TcStructDef *def =
                            type != NULL && type->tag == TC_TY_STRUCT &&
                                    type->struct_.struct_id < ir->nstructs
                                ? &ir->structs[type->struct_.struct_id]
                                : NULL;
                        CHECK(def != NULL);
                        if (def == NULL ||
                            op->field.fields[fi] >= def->nfields) {
                            break;
                        }
                        type = def->fields[op->field.fields[fi]].type;
                    }
                } else if (op->kind == TC_OP_CONST) {
                    CHECK(op->konst.type != NULL);
                    CHECK(tc_type_is_scalar(op->konst.type) ||
                          op->konst.type->tag == TC_TY_PTR);
                } else if (op->kind == TC_OP_LABEL) {
                    CHECK(op->label < unit->nblocks);
                } else if (op->kind == TC_OP_FUNC) {
                    CHECK(op->func < ir->nfuncs);
                } else {
                    CHECK(op->kind == TC_OP_STRUCT ||
                          op->kind == TC_OP_DISCARD);
                }
            }
            if (instr->op != TC_CALL && instr->op != TC_CALL_INDIRECT &&
                instr->op != TC_MAKE) {
                for (ai = 0; ai < instr->nargs; ai++) {
                    if (instr->op == TC_INTRINSIC && ai == 3u &&
                        instr->aux != NULL &&
                        instr->aux->kind == TC_INSTR_AUX_INTRINSIC &&
                        instr->aux->u.intrinsic.id ==
                            TC_INTR_RT_PLATFORM_TRAP) {
                        CHECK(instr->args[ai].name != NULL);
                    } else {
                        CHECK(instr->args[ai].name == NULL);
                    }
                }
            }
            for (ai = 0; ai < instr->ntargets; ai++) {
                CHECK(instr->switch_targets[ai] < unit->nblocks);
            }
        }
        for (ii = 0; ii < block->nsucc; ii++) {
            uint32_t target = block->succs[ii];
            size_t pi;
            int found = 0;
            CHECK(target < unit->nblocks);
            if (target >= unit->nblocks) {
                continue;
            }
            for (pi = 0; pi < unit->blocks[target].npred; pi++) {
                if (unit->blocks[target].preds[pi] == block->id) {
                    found = 1;
                }
            }
            CHECK(found);
        }
    }
}

static void test_ir_shape(void) {
    static const char *root =
        "#program\n"
        "import lib\n"
        "var g: int32 = copy int32, 3\n"
        "var s: lib.S = make lib.S, x: 4\n"
        "label L:\n"
        "_ = write int32, g\n"
        "_ = br_if true, L\n"
        "_ = write int32, s.x\n"
        "_ = write int32, lib.S2.x\n"
        "_ = write int32, lib.counter\n";
    static const char *lib =
        "#lib\n"
        "public struct S then\n"
        "    var x: int32\n"
        "end\n"
        "public const K: int32 = add int32, 1, 2\n"
        "public const S2: S = make S, x: 7\n"
        "public static var counter: int32 = 5\n"
        "public func f(a: int32) int32 then\n"
        "    var y: int32 = copy int32, 1\n"
        "    _ = write int32, y\n"
        "    _ = return Self.K\n"
        "end\n";
    Fixture fixture;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcAnalysis *an;
    const TcIR *ir;
    const TcUnit *top;
    const TcUnit *fun;
    if (!make_fixture(&fixture, root, lib)) {
        CHECK(0);
        return;
    }
    an = analyze_fixture(&fixture, 64, &status, &diag);
    free_fixture(&fixture);
    CHECK(an != NULL);
    if (an == NULL) {
        return;
    }
    CHECK(status == TC_ANALYSIS_OK);
    CHECK(tc_analysis_type_table_frozen(an));
    ir = tc_analysis_ir(an);
    CHECK(ir != NULL);
    if (ir == NULL) {
        tc_analysis_destroy(an);
        return;
    }
    CHECK(ir->types == tc_analysis_type_table(an));
    CHECK(ir->profile != NULL && ir->profile->addr_width == 64);

    /* Modules in module_order; instance key is the resolved path. */
    CHECK_EQ(ir->nmodules, 2);
    CHECK(strstr(ir->modules[0].path, "root.tc") != NULL);
    CHECK(strstr(ir->modules[1].path, "lib.tc") != NULL);
    CHECK_EQ(ir->modules[0].id, 0);
    CHECK_EQ(ir->modules[1].id, 1);

    /* Struct definitions with the frozen per-profile layout. */
    CHECK_EQ(ir->nstructs, 1);
    CHECK_EQ(ir->structs[0].module, 1);
    CHECK(strcmp(ir->structs[0].name, "S") == 0);
    CHECK_EQ(ir->structs[0].nfields, 1);
    CHECK(strcmp(ir->structs[0].fields[0].name, "x") == 0);
    CHECK_EQ(ir->structs[0].fields[0].offset, 0);
    CHECK_EQ(ir->structs[0].size, 4);

    /* Consts: successful module consts only, static var is an object. */
    CHECK_EQ(ir->nconsts, 2);
    CHECK_EQ(ir->consts[0].module, 1);
    CHECK(strcmp(ir->consts[0].name, "K") == 0);
    CHECK_EQ(ir->consts[0].bits, 3);
    CHECK(ir->consts[0].init == NULL);
    CHECK(strcmp(ir->consts[1].name, "S2") == 0);
    CHECK(ir->consts[1].init != NULL);
    CHECK_EQ(ir->consts[1].init->size, 4);
    CHECK_EQ(ir->consts[1].init->bytes[0], 7);
    CHECK_EQ(ir->consts[1].init->bytes[1], 0);

    /* Static objects first (program vars then lib static var), then frames. */
    CHECK_EQ(ir->nobjects, 5);
    CHECK_EQ(ir->objects[0].module, 0);
    CHECK_EQ(ir->objects[0].region, TC_REG_STATIC);
    CHECK_EQ(ir->objects[0].offset, 0);
    CHECK_EQ(ir->objects[0].size, 4);
    CHECK_EQ(ir->objects[1].offset, 8);
    CHECK_EQ(ir->objects[1].size, 4);
    CHECK_EQ(ir->objects[2].module, 1);
    CHECK_EQ(ir->objects[2].region, TC_REG_STATIC);
    CHECK_EQ(ir->objects[2].offset, 16);
    CHECK_EQ(ir->objects[2].lifetime, TC_LIFE_PROGRAM);
    CHECK(ir->objects[2].writable);
    CHECK(ir->objects[2].init != NULL);
    CHECK_EQ(ir->objects[2].init->bytes[0], 5);
    CHECK_EQ(ir->objects[3].region, TC_REG_FRAME);
    CHECK_EQ(ir->objects[3].lifetime, TC_LIFE_FRAME);
    CHECK_EQ(ir->objects[3].writable, 0); /* parameter */
    CHECK_EQ(ir->objects[4].writable, 1); /* local var */

    /* Functions carry their module instance, signature and body unit. */
    CHECK_EQ(ir->nfuncs, 1);
    CHECK_EQ(ir->funcs[0].module, 1);
    CHECK(strcmp(ir->funcs[0].name, "f") == 0);
    CHECK_EQ(ir->funcs[0].sig.nparams, 1);
    CHECK(tc_type_equal(ir->funcs[0].sig.ret,
                        tc_type_scalar((TcTypeTable *)ir->types, TC_TY_I32)));
    CHECK(ir->funcs[0].body != NULL);
    CHECK_EQ(ir->funcs[0].body->func_id, ir->funcs[0].id);

    CHECK_EQ(ir->nunits, 2);
    top = find_unit(ir, TC_UNIT_TOP_LEVEL);
    fun = find_unit(ir, ir->funcs[0].id);
    CHECK(top != NULL && fun != NULL);
    if (top == NULL || fun == NULL) {
        tc_analysis_destroy(an);
        return;
    }
    CHECK_EQ(top->nvregs, 9);
    CHECK_EQ(top->nvreg_objects, 9);
    CHECK(ir->objects[top->vreg_objects[6]].id == 2);
    validate_unit(ir, top);
    validate_unit(ir, fun);

    /* CFG: br_if keeps the true target and the false fallthrough. */
    CHECK_EQ(top->nblocks, 3);
    CHECK_EQ(top->blocks[0].nsucc, 1);
    CHECK_EQ(top->blocks[0].succs[0], 1);
    CHECK_EQ(top->blocks[1].nsucc, 2);
    CHECK_EQ(top->blocks[1].succs[0], 1);
    CHECK_EQ(top->blocks[1].succs[1], 2);
    CHECK_EQ(top->blocks[1].npred, 2);
    {
        const TcInstr *br_if = instr_at(top, 1, 3);
        CHECK(br_if != NULL && br_if->op == TC_BR_IF);
        if (br_if != NULL) {
            CHECK_EQ(br_if->nargs, 2);
            CHECK(br_if->args[0].value.kind == TC_OP_CONST);
            CHECK(br_if->args[0].value.konst.bits == 1);
            CHECK(br_if->args[1].value.kind == TC_OP_LABEL);
            CHECK_EQ(br_if->args[1].value.label, 1);
        }
    }
    {
        const TcInstr *field_bits = instr_at(top, 2, 0);
        const TcInstr *field_extend = instr_at(top, 2, 1);
        const TcInstr *field_write = instr_at(top, 2, 2);
        CHECK(field_bits != NULL && field_bits->op == TC_BITCAST &&
              field_bits->type != NULL && field_bits->type->tag == TC_TY_U32);
        CHECK(field_extend != NULL && field_extend->op == TC_CAST &&
              field_extend->type != NULL &&
              field_extend->type->tag == TC_TY_U64);
        CHECK(field_write != NULL && field_write->op == TC_INTRINSIC &&
              field_write->aux != NULL &&
              field_write->aux->u.intrinsic.id ==
                  TC_INTR_RT_IO_WRITE_INT);
        if (field_write != NULL) {
            CHECK_EQ(field_write->nargs, 3u);
            CHECK(field_write->args[2].value.kind == TC_OP_VREG);
            if (field_write->args[2].value.kind == TC_OP_VREG) {
                CHECK(field_write->args[2].value.vreg < top->nvregs);
                if (field_write->args[2].value.vreg < top->nvregs) {
                    CHECK(top->vreg_types[field_write->args[2].value.vreg] ==
                          tc_type_scalar((TcTypeTable *)ir->types, TC_TY_U64));
                }
            }
        }
    }
    {
        const TcInstr *const_write = instr_at(top, 2, 3);
        CHECK(const_write != NULL && const_write->op == TC_INTRINSIC &&
              const_write->aux != NULL &&
              const_write->aux->u.intrinsic.id ==
                  TC_INTR_RT_IO_WRITE_INT);
        if (const_write != NULL) {
            CHECK_EQ(const_write->nargs, 3u);
            CHECK(const_write->args[2].value.kind == TC_OP_CONST);
            CHECK(const_write->args[2].value.konst.type != NULL &&
                  const_write->args[2].value.konst.type->tag == TC_TY_U64);
            CHECK(const_write->args[2].value.konst.bits == 7);
        }
    }
    {
        const TcInstr *make = instr_at(top, 0, 1);
        CHECK(make != NULL && make->op == TC_MAKE);
        if (make != NULL) {
            CHECK(make->args[0].name != NULL);
            CHECK(strcmp(make->args[0].name, "x") == 0);
            CHECK(make->args[0].value.kind == TC_OP_CONST);
            CHECK(make->args[0].value.konst.bits == 4);
        }
    }
    {
        const TcInstr *ret = instr_at(fun, 0, 4);
        CHECK(ret != NULL && ret->op == TC_RETURN);
        if (ret != NULL) {
            CHECK(ret->args[0].value.kind == TC_OP_CONST);
            CHECK(ret->args[0].value.konst.bits == 3);
        }
    }
    tc_analysis_destroy(an);
}

static void test_ir_control_flow(void) {
    static const char *root =
        "#program\n"
        "_ = switch 1, L0, L1, LD\n"
        "label L0:\n"
        "_ = write int32, 10\n"
        "_ = br LD\n"
        "label L1:\n"
        "_ = write int32, 11\n"
        "label LD:\n"
        "_ = trap\n"
        "label DEAD:\n"
        "_ = write int32, 99\n";
    static const char *lib = "#lib\n";
    Fixture fixture;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcAnalysis *an;
    const TcIR *ir;
    const TcUnit *top;
    if (!make_fixture(&fixture, root, lib)) {
        CHECK(0);
        return;
    }
    an = analyze_fixture(&fixture, 64, &status, &diag);
    free_fixture(&fixture);
    CHECK(an != NULL);
    if (an == NULL) {
        return;
    }
    CHECK(status == TC_ANALYSIS_OK);
    ir = tc_analysis_ir(an);
    CHECK(ir != NULL);
    if (ir == NULL) {
        tc_analysis_destroy(an);
        return;
    }
    top = find_unit(ir, TC_UNIT_TOP_LEVEL);
    CHECK(top != NULL);
    if (top == NULL) {
        tc_analysis_destroy(an);
        return;
    }
    validate_unit(ir, top);
    CHECK_EQ(top->nblocks, 5);
    {
        const TcInstr *sw = instr_at(top, 0, 0);
        CHECK(sw != NULL && sw->op == TC_SWITCH);
        if (sw != NULL) {
            CHECK_EQ(sw->ntargets, 3);
            CHECK_EQ(sw->switch_targets[0], 1);
            CHECK_EQ(sw->switch_targets[1], 2);
            CHECK_EQ(sw->switch_targets[2], 3);
            CHECK_EQ(sw->nargs, 1);
            CHECK(sw->args[0].value.kind == TC_OP_CONST);
            CHECK_EQ(sw->args[0].value.konst.type->tag, TC_TY_I64);
        }
        CHECK_EQ(top->blocks[0].nsucc, 3);
    }
    CHECK_EQ(top->blocks[1].nsucc, 1);
    CHECK_EQ(top->blocks[1].succs[0], 3);
    CHECK_EQ(top->blocks[3].n, 1);
    CHECK_EQ(top->blocks[3].instrs[0].op, TC_INTRINSIC);
    CHECK(top->blocks[3].instrs[0].aux != NULL &&
          top->blocks[3].instrs[0].aux->u.intrinsic.id ==
              TC_INTR_RT_PLATFORM_TRAP);
    CHECK_EQ(top->blocks[3].nsucc, 0);
    /* Unreachable code is retained but has no predecessors. */
    CHECK_EQ(top->blocks[4].npred, 0);
    CHECK_EQ(top->blocks[4].n, 2);
    CHECK_EQ(top->blocks[4].instrs[0].op, TC_INTRINSIC);
    CHECK(top->blocks[4].instrs[0].aux != NULL &&
          top->blocks[4].instrs[0].aux->u.intrinsic.id ==
              TC_INTR_RT_IO_WRITE_INT);
    CHECK(top->blocks[4].instrs[1].aux != NULL &&
          top->blocks[4].instrs[1].aux->u.intrinsic.id ==
              TC_INTR_RT_PLATFORM_EXIT);
    tc_analysis_destroy(an);
}

static void test_ir_local_identity(void) {
    static const char *root =
        "#program\n"
        "import lib\n"
        "var first: int32 = copy int32, 1\n"
        "var second: int32 = add int32, first, 2\n"
        "_ = write int32, second\n";
    static const char *lib =
        "#lib\n"
        "public func f(p: int32) int32 then\n"
        "    var first: int32 = add int32, p, 1\n"
        "    var second: int32 = add int32, first, 2\n"
        "    _ = return second\n"
        "end\n";
    Fixture fixture;
    unsigned width;
    if (!make_fixture(&fixture, root, lib)) {
        CHECK(0);
        return;
    }
    for (width = 32u; width <= 64u; width += 32u) {
        TcAnalysisStatus status;
        TcAnalysisDiag diag;
        TcAnalysis *an = analyze_fixture(&fixture, width, &status, &diag);
        const TcIR *ir;
        const TcUnit *top;
        const TcUnit *fun;
        CHECK(an != NULL);
        if (an == NULL) {
            continue;
        }
        CHECK(status == TC_ANALYSIS_OK);
        ir = tc_analysis_ir(an);
        top = ir != NULL ? find_unit(ir, TC_UNIT_TOP_LEVEL) : NULL;
        fun = ir != NULL && ir->nfuncs == 1u ? find_unit(ir, ir->funcs[0].id)
                                            : NULL;
        CHECK(ir != NULL);
        CHECK(top != NULL);
        CHECK(fun != NULL);
        if (ir == NULL || top == NULL || fun == NULL) {
            tc_analysis_destroy(an);
            continue;
        }
        CHECK(top->nvregs >= 2u);
        CHECK_EQ(fun->nvregs, 3u);
        CHECK_EQ(ir->nobjects, 5u);
        if (top->nvregs >= 2u && ir->nobjects == 5u) {
            CHECK_EQ(top->vreg_objects[0], 0u);
            CHECK_EQ(top->vreg_objects[1], 1u);
            CHECK_EQ(ir->objects[0].region, TC_REG_STATIC);
            CHECK_EQ(ir->objects[1].region, TC_REG_STATIC);
        }
        if (fun->nvregs == 3u && ir->nobjects == 5u) {
            CHECK_EQ(fun->vreg_objects[0], 2u);
            CHECK_EQ(fun->vreg_objects[1], 3u);
            CHECK_EQ(fun->vreg_objects[2], 4u);
            CHECK_EQ(ir->objects[2].writable, 0);
            CHECK_EQ(ir->objects[3].writable, 1);
            CHECK_EQ(ir->objects[4].writable, 1);
        }
        {
            const TcInstr *second = instr_at(top, 0, 1);
            CHECK(second != NULL && second->op == TC_ADD);
            if (second != NULL && second->nargs == 2u) {
                CHECK_EQ(second->dst.vreg, 1u);
                CHECK_EQ(second->args[0].value.kind, TC_OP_VREG);
                CHECK_EQ(second->args[0].value.vreg, 0u);
            }
        }
        {
            const TcInstr *first = instr_at(fun, 0, 0);
            const TcInstr *second = instr_at(fun, 0, 1);
            const TcInstr *ret = instr_at(fun, 0, 2);
            CHECK(first != NULL && first->op == TC_ADD);
            CHECK(second != NULL && second->op == TC_ADD);
            CHECK(ret != NULL && ret->op == TC_RETURN);
            if (first != NULL && first->nargs == 2u) {
                CHECK_EQ(first->dst.vreg, 1u);
                CHECK_EQ(first->args[0].value.vreg, 0u);
            }
            if (second != NULL && second->nargs == 2u) {
                CHECK_EQ(second->dst.vreg, 2u);
                CHECK_EQ(second->args[0].value.vreg, 1u);
            }
            if (ret != NULL && ret->nargs == 1u) {
                CHECK_EQ(ret->args[0].value.kind, TC_OP_VREG);
                CHECK_EQ(ret->args[0].value.vreg, 2u);
            }
        }
        validate_unit(ir, top);
        validate_unit(ir, fun);
        tc_analysis_destroy(an);
    }
    free_fixture(&fixture);
}

static void test_top_level_conditional_exit(void) {
    static const char *root =
        "#program\n"
        "label loop:\n"
        "var c: bool = copy bool, false\n"
        "_ = br_if c, loop\n";
    static const char *lib = "#lib\n";
    Fixture fixture;
    unsigned width;
    if (!make_fixture(&fixture, root, lib)) {
        CHECK(0);
        return;
    }
    for (width = 32u; width <= 64u; width += 32u) {
        TcAnalysisStatus status;
        TcAnalysisDiag diag;
        TcAnalysis *an = analyze_fixture(&fixture, width, &status, &diag);
        const TcIR *ir;
        const TcUnit *top;
        const TcInstr *branch;
        const TcInstr *exit;
        CHECK(an != NULL);
        if (an == NULL) {
            continue;
        }
        CHECK(status == TC_ANALYSIS_OK);
        ir = tc_analysis_ir(an);
        top = ir != NULL ? find_unit(ir, TC_UNIT_TOP_LEVEL) : NULL;
        CHECK(top != NULL);
        if (top == NULL) {
            tc_analysis_destroy(an);
            continue;
        }
        validate_unit(ir, top);
        CHECK_EQ(top->nblocks, 2);
        branch = instr_at(top, 0, top->blocks[0].n == 0u ? 0u
                                                       : top->blocks[0].n - 1u);
        CHECK(branch != NULL && branch->op == TC_BR_IF);
        CHECK_EQ(top->blocks[0].nsucc, 2);
        CHECK_EQ(top->blocks[1].npred, 1);
        CHECK_EQ(top->blocks[1].nsucc, 0);
        exit = instr_at(top, 1, 0);
        CHECK(exit != NULL && exit->op == TC_INTRINSIC && exit->aux != NULL &&
              exit->aux->u.intrinsic.id == TC_INTR_RT_PLATFORM_EXIT);
        CHECK(exit != NULL && tc_instr_is_terminator(exit));
        tc_analysis_destroy(an);
    }
    free_fixture(&fixture);
}

/* A switch's successor list is unbounded: more than eight targets must still
 * produce a complete, unique CFG. */
static void test_ir_switch_successor_capacity(void) {
    static const char *root =
        "#program\n"
        "var k: int32 = copy int32, 5\n"
        "_ = switch k, L0, L1, L2, L3, L4, L5, L6, L7, L8, L9, L10, LD\n"
        "label L0:\n_ = br FIN\n"
        "label L1:\n_ = br FIN\n"
        "label L2:\n_ = br FIN\n"
        "label L3:\n_ = br FIN\n"
        "label L4:\n_ = br FIN\n"
        "label L5:\n_ = br FIN\n"
        "label L6:\n_ = br FIN\n"
        "label L7:\n_ = br FIN\n"
        "label L8:\n_ = br FIN\n"
        "label L9:\n_ = br FIN\n"
        "label L10:\n_ = br FIN\n"
        "label LD:\n_ = br FIN\n"
        "label FIN:\n_ = writeln int32, 0\n";
    static const char *lib = "#lib\n";
    Fixture fixture;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcAnalysis *an;
    const TcIR *ir;
    const TcUnit *top;
    if (!make_fixture(&fixture, root, lib)) {
        CHECK(0);
        return;
    }
    an = analyze_fixture(&fixture, 64, &status, &diag);
    free_fixture(&fixture);
    CHECK(an != NULL);
    if (an == NULL) {
        return;
    }
    CHECK(status == TC_ANALYSIS_OK);
    ir = tc_analysis_ir(an);
    CHECK(ir != NULL);
    if (ir == NULL) {
        tc_analysis_destroy(an);
        return;
    }
    top = find_unit(ir, TC_UNIT_TOP_LEVEL);
    CHECK(top != NULL);
    if (top != NULL) {
        const TcInstr *sw = NULL;
        size_t switch_block = 0;
        size_t bi;
        size_t i;
        for (bi = 0; bi < top->nblocks && sw == NULL; bi++) {
            for (i = 0; i < top->blocks[bi].n; i++) {
                if (top->blocks[bi].instrs[i].op == TC_SWITCH) {
                    sw = &top->blocks[bi].instrs[i];
                    switch_block = bi;
                    break;
                }
            }
        }
        CHECK(sw != NULL);
        if (sw != NULL) {
            CHECK_EQ(sw->ntargets, 12);
            CHECK_EQ(top->blocks[switch_block].nsucc, 12);
            for (i = 0; i < top->blocks[switch_block].nsucc; i++) {
                size_t j;
                for (j = i + 1u;
                     j < top->blocks[switch_block].nsucc; j++) {
                    CHECK(top->blocks[switch_block].succs[i] !=
                          top->blocks[switch_block].succs[j]);
                }
            }
        }
        validate_unit(ir, top);
    }
    tc_analysis_destroy(an);
}

static void test_ir_aggregate_const(void) {
    static const char *root =
        "#program\n"
        "import lib\n"
        "var c: lib.Inner = copy lib.Inner, lib.OI\n"
        "var o: lib.Outer = copy lib.Outer, lib.O\n";
    static const char *lib =
        "#lib\n"
        "public struct Inner then\n"
        "    var q: int32\n"
        "end\n"
        "public struct Outer then\n"
        "    var i: Inner\n"
        "    var s: int8 @padding(2)\n"
        "end\n"
        "public const OI: Inner = make Inner, q: 5\n"
        "public const O: Outer = make Outer, i: Self.OI, s: 3\n";
    Fixture fixture;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcAnalysis *an;
    const TcIR *ir;
    const TcUnit *top;
    if (!make_fixture(&fixture, root, lib)) {
        CHECK(0);
        return;
    }
    an = analyze_fixture(&fixture, 64, &status, &diag);
    free_fixture(&fixture);
    CHECK(an != NULL);
    if (an == NULL) {
        return;
    }
    CHECK(status == TC_ANALYSIS_OK);
    ir = tc_analysis_ir(an);
    CHECK(ir != NULL);
    if (ir == NULL) {
        tc_analysis_destroy(an);
        return;
    }
    CHECK_EQ(ir->nconsts, 2);
    CHECK(ir->consts[1].init != NULL);
    CHECK_EQ(ir->consts[1].init->size, 7);
    CHECK_EQ(ir->consts[1].init->bytes[0], 5);
    CHECK_EQ(ir->consts[1].init->bytes[4], 3);
    CHECK_EQ(ir->consts[1].init->bytes[5], 0);
    top = find_unit(ir, TC_UNIT_TOP_LEVEL);
    CHECK(top != NULL);
    if (top == NULL) {
        tc_analysis_destroy(an);
        return;
    }
    validate_unit(ir, top);
    /* Const has no object: two program vars only. */
    CHECK_EQ(ir->nobjects, 2);
    CHECK_EQ(top->nblocks, 1);
    /* copy Inner, OI -> make then copy. */
    CHECK_EQ(top->blocks[0].n, 6);
    {
        const TcInstr *make = instr_at(top, 0, 0);
        const TcInstr *copy = instr_at(top, 0, 1);
        CHECK(make != NULL && make->op == TC_MAKE);
        CHECK(copy != NULL && copy->op == TC_COPY);
        if (make != NULL && copy != NULL) {
            CHECK_EQ(make->type->tag, TC_TY_STRUCT);
            CHECK_EQ(make->nargs, 1);
            CHECK(make->args[0].value.kind == TC_OP_CONST);
            CHECK_EQ(make->args[0].value.konst.bits, 5);
            CHECK(copy->args[0].value.kind == TC_OP_VREG);
            CHECK_EQ(copy->args[0].value.vreg, make->dst.vreg);
        }
    }
    {
        const TcInstr *nested = instr_at(top, 0, 2);
        const TcInstr *outer = instr_at(top, 0, 3);
        const TcInstr *copy = instr_at(top, 0, 4);
        CHECK(nested != NULL && nested->op == TC_MAKE);
        CHECK(outer != NULL && outer->op == TC_MAKE);
        CHECK(copy != NULL && copy->op == TC_COPY);
        if (nested != NULL && outer != NULL && copy != NULL) {
            CHECK_EQ(outer->nargs, 2);
            CHECK(outer->args[0].value.kind == TC_OP_VREG);
            CHECK_EQ(outer->args[0].value.vreg, nested->dst.vreg);
            CHECK_EQ(outer->args[1].value.kind, TC_OP_CONST);
            CHECK_EQ(copy->args[0].value.vreg, outer->dst.vreg);
        }
    }
    {
        const TcInstr *copy_o = instr_at(top, 0, 4);
        CHECK(copy_o != NULL && copy_o->op == TC_COPY);
        if (copy_o != NULL) {
            CHECK(copy_o->dst.kind == TC_OP_VREG);
        }
    }
    tc_analysis_destroy(an);
}

static void test_ir_instruction_growth(void) {
    static const size_t count = 300u;
    char dir[] = TC_TEST_TMP_ROOT "/tc-ir-growth-XXXXXX";
    char path[1536];
    unsigned width;
    if (mkdtemp(dir) == NULL) {
        CHECK(0);
        return;
    }
    snprintf(path, sizeof(path), "%s/root.tc", dir);
    if (!write_linear_source(path, count)) {
        CHECK(0);
        unlink(path);
        rmdir(dir);
        return;
    }
    for (width = 32u; width <= 64u; width += 32u) {
        TcAnalysisStatus status = TC_ANALYSIS_OK;
        TcAnalysisDiag diag;
        TcImplError impl = TC_IMPL_OK;
        TcAnalysis *an = tc_analyze(path, width, NULL, 0, &status, &diag,
                                    &impl);
        CHECK(an != NULL);
        CHECK(status == TC_ANALYSIS_OK);
        CHECK(impl == TC_IMPL_OK);
        if (an != NULL && status == TC_ANALYSIS_OK) {
            const TcIR *ir = tc_analysis_ir(an);
            const TcUnit *top = ir != NULL ? find_unit(ir, TC_UNIT_TOP_LEVEL)
                                           : NULL;
            CHECK(ir != NULL);
            CHECK(top != NULL);
            if (top != NULL) {
                const TcBlock *block = &top->blocks[0];
                size_t i;
                validate_unit(ir, top);
                CHECK_EQ(top->nblocks, 1);
                CHECK_EQ(block->n, count + 1u);
                for (i = 0; i < count; i++) {
                    const TcInstr *instr = &block->instrs[i];
                    CHECK_EQ(instr->op, TC_INTRINSIC);
                    CHECK_EQ(instr->span.line, i + 2u);
                    CHECK(instr->aux != NULL &&
                          instr->aux->kind == TC_INSTR_AUX_INTRINSIC &&
                          instr->aux->u.intrinsic.id ==
                              TC_INTR_RT_IO_WRITE_INT);
                    CHECK_EQ(instr->nargs, 3u);
                    if (instr->nargs == 3u) {
                        CHECK_EQ(instr->args[0].value.kind, TC_OP_CONST);
                        CHECK_EQ(instr->args[0].value.konst.type->tag,
                                 TC_TY_U32);
                        CHECK_EQ(instr->args[0].value.konst.bits,
                                 (uint64_t)TC_TY_I32);
                        CHECK_EQ(instr->args[1].value.kind, TC_OP_CONST);
                        CHECK_EQ(instr->args[1].value.konst.bits, 1u);
                        CHECK_EQ(instr->args[2].value.kind, TC_OP_CONST);
                        CHECK(instr->args[2].value.konst.type != NULL &&
                              instr->args[2].value.konst.type->tag ==
                                  TC_TY_U64);
                        CHECK_EQ(instr->args[2].value.konst.bits, i);
                    }
                }
                {
                    const TcInstr *exit = &block->instrs[count];
                    CHECK_EQ(exit->op, TC_INTRINSIC);
                    CHECK(exit->aux != NULL &&
                          exit->aux->u.intrinsic.id ==
                              TC_INTR_RT_PLATFORM_EXIT);
                    CHECK(tc_instr_is_terminator(exit));
                }
            }
        }
        tc_analysis_destroy(an);
    }
    unlink(path);
    rmdir(dir);
}

static void test_ir_growth_allocation_scaling(void) {
    static const size_t small_count = 1000u;
    static const size_t large_count = 4000u;
    char dir[] = TC_TEST_TMP_ROOT "/tc-ir-growth-alloc-XXXXXX";
    char path[1536];
    size_t counts[2] = {small_count, large_count};
    size_t requested[2] = {0u, 0u};
    size_t i;
    if (mkdtemp(dir) == NULL) {
        CHECK(0);
        return;
    }
    snprintf(path, sizeof(path), "%s/root.tc", dir);
    for (i = 0; i < 2u; i++) {
        TcPlatformProfile profile;
        CountingAllocator counter;
        TcAnalysisStatus status = TC_ANALYSIS_OK;
        TcAnalysisDiag diag;
        TcImplError impl = TC_IMPL_OK;
        TcAnalysis *an;
        if (!write_linear_source(path, counts[i])) {
            CHECK(0);
            break;
        }
        CHECK(tc_profile_init_aarch64_linux_user(&profile));
        memset(&counter, 0, sizeof(counter));
        counter.allocator.alloc = counting_alloc;
        counter.allocator.realloc = counting_realloc;
        counter.allocator.free = counting_free;
        counter.allocator.ctx = &counter;
        profile.alloc = &counter.allocator;
        an = tc_analyze_with_profile(path, &profile, profile.addr_width, NULL,
                                     0, &status, &diag, &impl);
        CHECK(an != NULL);
        CHECK(status == TC_ANALYSIS_OK);
        CHECK(impl == TC_IMPL_OK);
        requested[i] = counter.requested;
        if (an != NULL && status == TC_ANALYSIS_OK) {
            const TcIR *ir = tc_analysis_ir(an);
            const TcUnit *top = ir != NULL ? find_unit(ir, TC_UNIT_TOP_LEVEL)
                                           : NULL;
            CHECK(top != NULL);
            if (top != NULL) {
                CHECK_EQ(top->nblocks, 1);
                CHECK_EQ(top->blocks[0].n, counts[i] + 1u);
            }
        }
        tc_analysis_destroy(an);
    }
    unlink(path);
    rmdir(dir);
    CHECK(requested[0] != 0u);
    if (requested[0] != 0u && requested[0] <= SIZE_MAX / 8u) {
        CHECK(requested[1] < requested[0] * 8u);
    } else {
        CHECK(0);
    }
}

static void test_ir_word_sizes(void) {
    static const char *root =
        "#program\n"
        "import lib\n"
        "var p: lib.P = make lib.P, n: 1, f: nullptr\n";
    static const char *lib =
        "#lib\n"
        "public struct P then\n"
        "    var n: usize\n"
        "    var f: fnptr<int32>\n"
        "end\n"
        "public const NI: usize = sizeof isize\n"
        "public const NP: usize = sizeof ptr<int8>\n"
        "public const NF: usize = sizeof fnptr<int32>\n"
        "public static var sp: ptr<int32> = nullptr\n";
    Fixture fixture;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcAnalysis *an32;
    TcAnalysis *an64;
    if (!make_fixture(&fixture, root, lib)) {
        CHECK(0);
        return;
    }
    an32 = analyze_fixture(&fixture, 32, &status, &diag);
    CHECK(an32 != NULL && status == TC_ANALYSIS_OK);
    if (an32 != NULL && status == TC_ANALYSIS_OK) {
        const TcIR *ir = tc_analysis_ir(an32);
        CHECK(ir != NULL);
        if (ir != NULL) {
            size_t i;
            CHECK(ir->profile != NULL && ir->profile->addr_width == 32);
            CHECK_EQ(ir->consts[0].bits, 4);
            CHECK_EQ(ir->consts[1].bits, 4);
            CHECK_EQ(ir->consts[2].bits, 4);
            /* struct P: usize(4) + fnptr(4) */
            for (i = 0; i < ir->nstructs; i++) {
                if (strcmp(ir->structs[i].name, "P") == 0) {
                    CHECK_EQ(ir->structs[i].size, 8);
                }
            }
            CHECK(ir->nobjects >= 2);
            CHECK_EQ(ir->objects[0].size, 8); /* program var p */
            CHECK_EQ(ir->objects[1].offset, 8); /* static var sp aligned */
            CHECK_EQ(ir->objects[1].size, 4);
        }
        tc_analysis_destroy(an32);
    }
    an64 = analyze_fixture(&fixture, 64, &status, &diag);
    CHECK(an64 != NULL && status == TC_ANALYSIS_OK);
    if (an64 != NULL && status == TC_ANALYSIS_OK) {
        const TcIR *ir = tc_analysis_ir(an64);
        CHECK(ir != NULL);
        if (ir != NULL) {
            size_t i;
            CHECK(ir->profile != NULL && ir->profile->addr_width == 64);
            CHECK_EQ(ir->consts[0].bits, 8);
            CHECK_EQ(ir->consts[1].bits, 8);
            CHECK_EQ(ir->consts[2].bits, 8);
            for (i = 0; i < ir->nstructs; i++) {
                if (strcmp(ir->structs[i].name, "P") == 0) {
                    CHECK_EQ(ir->structs[i].size, 16);
                }
            }
            CHECK(ir->nobjects >= 2);
            CHECK_EQ(ir->objects[0].size, 16);
            CHECK_EQ(ir->objects[1].offset, 16);
            CHECK_EQ(ir->objects[1].size, 8);
        }
        tc_analysis_destroy(an64);
    }
    free_fixture(&fixture);
}

static void test_ir_forms(void) {
    static const char *root =
        "#program\n"
        "import lib\n"
        "unsafe then\n"
        "    _ = call lib.forms\n"
        "end\n";
    static const char *lib =
        "#lib\n"
        "public struct S then\n"
        "    var f: int32\n"
        "end\n"
        "public static var gs: S = make S, f: 1\n"
        "public @fast func callee(@range(1,10) n: int32) int32 then\n"
        "    _ = return n\n"
        "end\n"
        "public @unsafe func forms() int32 then\n"
        "    var s: S = make S, f: 2\n"
        "    s.f = copy int32, 3\n"
        "    var p: ptr<int32> = addr int32, s.f\n"
        "    var q: ptr<int32> = addr int32, Self.gs.f\n"
        "    var fp: fnptr<int32, int32> = funcaddr Self.callee\n"
        "    var r: int32 = call Self.callee, n: 4\n"
        "    var t: int32 = call_indirect fp, 5\n"
        "    var n: usize = sizeof S\n"
        "    var ni: int32 = cast int32, n\n"
        "    unsafe then\n"
        "        _ = store int32, p, r\n"
        "    end\n"
        "    _ = write int32, t\n"
        "    _ = write int32, ni\n"
        "    _ = write int32, Self.gs.f\n"
        "    _ = return ni\n"
        "end\n";
    Fixture fixture;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcAnalysis *an;
    const TcIR *ir;
    const TcUnit *unit;
    uint32_t callee_id = UINT32_MAX;
    int seen_addr = 0;
    int seen_addr_static = 0;
    int seen_funcaddr = 0;
    int seen_call_named = 0;
    int seen_indirect = 0;
    int seen_sizeof = 0;
    int seen_field_assign = 0;
    if (!make_fixture(&fixture, root, lib)) {
        CHECK(0);
        return;
    }
    an = analyze_fixture(&fixture, 64, &status, &diag);
    free_fixture(&fixture);
    CHECK(an != NULL);
    if (an == NULL) {
        return;
    }
    CHECK(status == TC_ANALYSIS_OK);
    ir = tc_analysis_ir(an);
    CHECK(ir != NULL);
    if (ir == NULL) {
        tc_analysis_destroy(an);
        return;
    }
    {
        size_t i;
        for (i = 0; i < ir->nfuncs; i++) {
            if (strcmp(ir->funcs[i].name, "callee") == 0) {
                callee_id = ir->funcs[i].id;
            }
        }
    }
    CHECK(callee_id != UINT32_MAX);
    unit = find_unit(ir, callee_id == UINT32_MAX ? UINT32_MAX : 9999u);
    unit = NULL;
    {
        size_t i;
        for (i = 0; i < ir->nunits; i++) {
            if (ir->units[i].func_id != TC_UNIT_TOP_LEVEL &&
                strcmp(ir->funcs[ir->units[i].func_id].name, "forms") == 0) {
                unit = &ir->units[i];
            }
        }
    }
    CHECK(unit != NULL);
    if (unit == NULL) {
        tc_analysis_destroy(an);
        return;
    }
    validate_unit(ir, unit);
    {
        size_t bi;
        for (bi = 0; bi < unit->nblocks; bi++) {
            const TcBlock *block = &unit->blocks[bi];
            size_t ii;
            for (ii = 0; ii < block->n; ii++) {
                const TcInstr *instr = &block->instrs[ii];
                if (instr->op == TC_COPY && instr->dst.kind == TC_OP_FIELD) {
                    seen_field_assign++;
                    CHECK_EQ(instr->dst.field.nfields, 1);
                }
                if (instr->op == TC_ADDR) {
                    seen_addr++;
                    CHECK_EQ(instr->nargs, 1);
                    CHECK(instr->args[0].value.kind == TC_OP_FIELD);
                    if (instr->args[0].value.kind == TC_OP_FIELD &&
                        instr->args[0].value.field.base < unit->nvregs) {
                        uint32_t object = unit->vreg_objects
                            [instr->args[0].value.field.base];
                        if (object != UINT32_MAX && object < ir->nobjects &&
                            ir->objects[object].region == TC_REG_STATIC) {
                            seen_addr_static++;
                        }
                    }
                }
                if (instr->op == TC_FUNCADDR) {
                    seen_funcaddr++;
                    CHECK_EQ(instr->nargs, 1);
                    CHECK(instr->args[0].value.kind == TC_OP_FUNC);
                    CHECK_EQ(instr->args[0].value.func, callee_id);
                    CHECK(instr->type != NULL &&
                          instr->type->tag == TC_TY_FNPTR);
                }
                if (instr->op == TC_CALL) {
                    CHECK_EQ(instr->args[0].value.kind, TC_OP_FUNC);
                    if (instr->args[0].value.func == callee_id &&
                        instr->nargs == 2 && instr->args[1].name != NULL &&
                        strcmp(instr->args[1].name, "n") == 0) {
                        seen_call_named++;
                    }
                }
                if (instr->op == TC_CALL_INDIRECT) {
                    seen_indirect++;
                    CHECK (instr->args[0].value.kind == TC_OP_VREG);
                    CHECK(instr->args[0].value.vreg < unit->nvregs);
                    CHECK(instr->args[1].value.kind == TC_OP_CONST);
                }
                if (instr->op == TC_SIZEOF) {
                    seen_sizeof++;
                    CHECK_EQ(instr->nargs, 0);
                    CHECK(instr->type != NULL &&
                          instr->type->tag == TC_TY_STRUCT);
                }
            }
        }
    }
    CHECK(seen_field_assign >= 1);
    CHECK(seen_addr == 2);
    CHECK(seen_addr_static == 1);
    CHECK(seen_funcaddr == 1);
    CHECK(seen_call_named == 1);
    CHECK(seen_indirect == 1);
    CHECK(seen_sizeof == 1);
    tc_analysis_destroy(an);
}

static int write_named(const char *dir, const char *name, const char *text) {
    char path[512];
    snprintf(path, sizeof(path), "%s/%s.tc", dir, name);
    return write_text_file(path, text);
}

/* Static layout: import-DAG reverse topological order (importers first, ties
 * by module_order), then module source order (standard §13.3). */
static void test_ir_static_layout(void) {
    char dir[] = TC_TEST_TMP_ROOT "/tc-ir-layout-XXXXXX";
    char root[512];
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcAnalysis *an;
    TcImplError impl = TC_IMPL_OK;
    const TcIR *ir;
    if (mkdtemp(dir) == NULL) {
        CHECK(0);
        return;
    }
    snprintf(root, sizeof(root), "%s/root.tc", dir);
    write_text_file(root,
                    "#program\n"
                    "import a\n"
                    "import b\n"
                    "var g: int32 = copy int32, 0\n");
    write_named(dir, "a",
                "#lib\n"
                "import c\n"
                "public static var SA: int32 = 1\n");
    write_named(dir, "b",
                "#lib\n"
                "import c\n"
                "public static var SB: int32 = 2\n");
    write_named(dir, "c", "#lib\npublic static var SC: int32 = 3\n");
    an = tc_analyze(root, 64, NULL, 0, &status, &diag, &impl);
    {
        char path[512];
        const char *names[] = {"root", "a", "b", "c"};
        size_t i;
        for (i = 0; i < 4; i++) {
            snprintf(path, sizeof(path), "%s/%s.tc", dir, names[i]);
            unlink(path);
        }
    }
    rmdir(dir);
    CHECK(an != NULL);
    if (an == NULL) {
        return;
    }
    CHECK(status == TC_ANALYSIS_OK);
    ir = tc_analysis_ir(an);
    CHECK(ir != NULL);
    if (ir == NULL) {
        tc_analysis_destroy(an);
        return;
    }
    CHECK_EQ(ir->nmodules, 4);
    /* module_order is import DFS order: root, a, c, b. */
    CHECK(strstr(ir->modules[0].path, "root.tc") != NULL);
    CHECK(strstr(ir->modules[1].path, "a.tc") != NULL);
    CHECK(strstr(ir->modules[2].path, "c.tc") != NULL);
    CHECK(strstr(ir->modules[3].path, "b.tc") != NULL);
    /* Static objects: importers first (root, a, b), then c; one instance. */
    CHECK_EQ(ir->nobjects, 4);
    CHECK_EQ(ir->objects[0].module, 0);
    CHECK_EQ(ir->objects[0].offset, 0);
    CHECK_EQ(ir->objects[1].module, 1);
    CHECK_EQ(ir->objects[1].offset, 8);
    CHECK_EQ(ir->objects[2].module, 3);
    CHECK_EQ(ir->objects[2].offset, 16);
    CHECK_EQ(ir->objects[3].module, 2);
    CHECK_EQ(ir->objects[3].offset, 24);
    CHECK_EQ(ir->objects[3].init->bytes[0], 3);
    tc_analysis_destroy(an);
}

static char *print_to_string(const TcIR *ir) {
    static char buffer[65536];
    FILE *file = tc_test_tmpfile();
    size_t size;
    if (file == NULL) {
        return NULL;
    }
    if (tc_ir_print(ir, file) != 0) {
        fclose(file);
        return NULL;
    }
    fflush(file);
    rewind(file);
    size = fread(buffer, 1, sizeof(buffer) - 1u, file);
    fclose(file);
    buffer[size] = '\0';
    return buffer;
}

static void test_ir_print(void) {
    static const char *root =
        "#program\n"
        "var x: int32 = copy int32, 1\n";
    Fixture fixture;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcAnalysis *an;
    const TcIR *ir;
    char expected[8192];
    char *text;
    if (!make_fixture(&fixture, root, "#lib\n")) {
        CHECK(0);
        return;
    }
    an = analyze_fixture(&fixture, 64, &status, &diag);
    CHECK(an != NULL && status == TC_ANALYSIS_OK);
    if (an == NULL || status != TC_ANALYSIS_OK) {
        free_fixture(&fixture);
        return;
    }
    ir = tc_analysis_ir(an);
    CHECK(ir != NULL);
    text = ir != NULL ? print_to_string(ir) : NULL;
    CHECK(text != NULL);
    snprintf(expected, sizeof(expected),
             "tc-ir 0.0.50 profile=aarch64-linux-user w=64 endian=little\n"
             "modules:\n"
             "  m0 \"%s\"\n"
             "structs:\n"
             "consts:\n"
             "objects:\n"
             "  o0 m0 region=static offset=0 size=4 type=int32 "
             "lifetime=program writable=1 parent=- init=-\n"
             "funcs:\n"
             "units:\n"
             "  u0 func=top vregs=1\n"
             "    vreg_types=[%%0:int32]\n"
             "    vreg_objects=[%%0:o0]\n"
             "    b0 preds=[] succs=[]\n"
             "      %%0 = copy int32, const:int32:0x1 @2:16\n"
             "      _ = intrinsic.TC_INTR_RT_PLATFORM_EXIT void, const:uint32:0x0 @2:1\n",
             ir->modules[0].path);
    if (text == NULL || strcmp(text, expected) != 0) {
        printf("FAIL TC-UNIT-IR-0006: printed IR mismatch\n--- got ---\n%s"
               "--- expected ---\n%s",
               text != NULL ? text : "<null>", expected);
        failures++;
    }
    /* Printing is deterministic. */
    if (text != NULL) {
        char copy[65536];
        char *again;
        snprintf(copy, sizeof(copy), "%s", text);
        again = print_to_string(ir);
        CHECK(again != NULL);
        if (again != NULL) {
            CHECK(strcmp(copy, again) == 0);
        }
    }
    tc_analysis_destroy(an);
    free_fixture(&fixture);
}

static void test_ir_sem_only(void) {
    static const char *root = "#program\n";
    char dir[] = TC_TEST_TMP_ROOT "/tc-ir-sem-XXXXXX";
    char path[1536];
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcAnalysis *an;
    TcImplError impl = TC_IMPL_OK;
    if (mkdtemp(dir) == NULL) {
        CHECK(0);
        return;
    }
    snprintf(path, sizeof(path), "%s/root.tc", dir);
    write_text_file(path, root);
    an = tc_analyze_sem_only(path, 64, NULL, 0, &status, &diag, &impl);
    unlink(path);
    rmdir(dir);
    CHECK(an != NULL);
    if (an != NULL) {
        CHECK(status == TC_ANALYSIS_OK);
        CHECK(tc_analysis_ir(an) == NULL);
        tc_analysis_destroy(an);
    }
}


/* Multiple library functions: `units` grows while functions are built, so each
 * TcFunc.body pointer must still refer to the final unit array. */
static void test_ir_multi_function_bodies(void) {
    Fixture fixture;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcAnalysis *an;
    const TcIR *ir;
    size_t i;
    if (!make_fixture(&fixture,
                      "#program\n"
                      "import lib\n"
                      "var a: int32 = call lib.f0, 1\n"
                      "var b: int32 = call lib.f1, a\n"
                      "var c: int32 = call lib.f2, b\n",
                      "#lib\n"
                      "public func f0(x: int32) int32 then\n"
                      "var r: int32 = add int32, x, 1\n"
                      "_ = return r\n"
                      "end\n"
                      "public func f1(x: int32) int32 then\n"
                      "var r: int32 = add int32, x, 2\n"
                      "_ = return r\n"
                      "end\n"
                      "public func f2(x: int32) int32 then\n"
                      "var r: int32 = add int32, x, 3\n"
                      "_ = return r\n"
                      "end\n")) {
        CHECK(0);
        return;
    }
    an = analyze_fixture(&fixture, 64, &status, &diag);
    free_fixture(&fixture);
    CHECK(an != NULL);
    if (an == NULL) {
        return;
    }
    CHECK(status == TC_ANALYSIS_OK);
    ir = tc_analysis_ir(an);
    CHECK(ir != NULL);
    if (ir != NULL) {
        CHECK_EQ(ir->nfuncs, 3);
        for (i = 0; i < ir->nfuncs; i++) {
            const TcFunc *func = &ir->funcs[i];
            CHECK(func->body != NULL);
            if (func->body == NULL) {
                continue;
            }
            CHECK(func->body >= ir->units &&
                  func->body < ir->units + ir->nunits);
            CHECK_EQ(func->body->func_id, func->id);
        }
    }
    tc_analysis_destroy(an);
}


static void test_huge_padding_is_bounded(void) {
    Fixture fixture;
    TcAnalysisStatus status = TC_ANALYSIS_OK;
    TcAnalysisDiag diag;
    TcImplError impl = TC_IMPL_OK;
    TcAnalysis *an;
    static const char *const lib_text =
        "#lib\n"
        "public struct Huge then\n"
        "  var x: int64 @padding(18446744073709551592)\n"
        "end\n"
        "public const h: Huge = make Huge, 1\n";
    memset(&diag, 0, sizeof(diag));
    if (!make_fixture(&fixture, "#program\nimport lib\n", lib_text)) {
        printf("FAIL cannot create huge-padding fixture\n");
        failures++;
        return;
    }
    an = tc_analyze(fixture.root, 64, NULL, 0, &status, &diag, &impl);
    /* The layout itself is legal; materializing its value image is an
     * implementation limit.  It must fail cleanly instead of overflowing the
     * front-end arena. */
    CHECK(an == NULL || status != TC_ANALYSIS_OK);
    CHECK(an == NULL || impl != TC_IMPL_OK);
    tc_analysis_destroy(an);
    free_fixture(&fixture);
}

static void test_inline_asm_ir_contract(void) {
    TcTypeTable *types = tc_type_table_create(tc_allocator_libc());
    const TcType *i8;
    const TcType *i32;
    const TcType *u32;
    const TcType *u64;
    const TcType *void_type;
    TcInstrAux aux;
    TcAsmOperand operands[2];
    TcAsmLineSpan line;
    TcAsmClobber clobber;
    TcAsmLabel labels[2];
    uint32_t output_objects[2] = {0u, 0u};
    TcArg args[4];
    TcInstr instr;
    char name[64];
    CHECK(types != NULL);
    if (types == NULL) {
        return;
    }
    i8 = tc_type_scalar(types, TC_TY_I8);
    i32 = tc_type_scalar(types, TC_TY_I32);
    u32 = tc_type_scalar(types, TC_TY_U32);
    u64 = tc_type_scalar(types, TC_TY_U64);
    void_type = tc_type_scalar(types, TC_TY_VOID);
    CHECK(i8 != NULL && i32 != NULL && u32 != NULL && u64 != NULL &&
          void_type != NULL);
    memset(&aux, 0, sizeof(aux));
    memset(operands, 0, sizeof(operands));
    memset(&line, 0, sizeof(line));
    memset(&clobber, 0, sizeof(clobber));
    memset(labels, 0, sizeof(labels));
    memset(args, 0, sizeof(args));
    memset(&instr, 0, sizeof(instr));
    aux.kind = TC_INSTR_AUX_ASM;
    aux.u.asm_body.target = TC_ASM_AARCH64;
    aux.u.asm_body.text = "nop\n";
    aux.u.asm_body.text_size = 4u;
    aux.u.asm_body.operands = operands;
    aux.u.asm_body.operand_count = 2u;
    aux.u.asm_body.output_objects = output_objects;
    aux.u.asm_body.output_object_count = 1u;
    aux.u.asm_body.clobbers = &clobber;
    aux.u.asm_body.clobber_count = 1u;
    aux.u.asm_body.line_spans = &line;
    aux.u.asm_body.line_count = 1u;
    operands[0].cls = TC_ASM_OPERAND_REG;
    operands[0].dir = TC_ASM_OPERAND_OUTPUT;
    operands[0].src.kind = TC_OP_DISCARD;
    operands[0].type = i32;
    operands[0].object_id = 0u;
    operands[1].cls = TC_ASM_OPERAND_REG;
    operands[1].dir = TC_ASM_OPERAND_INPUT;
    operands[1].src.kind = TC_OP_VREG;
    operands[1].src.vreg = 0u;
    operands[1].type = i32;
    operands[1].object_id = TC_ASM_NO_OBJECT;
    clobber.name = "cc";
    clobber.reg_id = UINT32_MAX;
    line.span.file = "root.tc";
    line.span.line = 1u;
    line.span.column = 1u;
    line.text_offset = 0u;
    instr.op = TC_ASM;
    instr.type = void_type;
    instr.dst.kind = TC_OP_DISCARD;
    instr.aux = &aux;
    CHECK(tc_instr_validate(&instr));
    CHECK(strcmp(tc_ir_instr_name(&instr, name, sizeof(name)), "asm.aarch64") == 0);
    aux.u.asm_body.flags = 0x80000000u;
    CHECK(!tc_instr_validate_word_size(&instr, 64u));
    aux.u.asm_body.flags = 0u;
    operands[1].dir = TC_ASM_OPERAND_OUTPUT;
    operands[1].src.kind = TC_OP_DISCARD;
    operands[1].object_id = 0u;
    aux.u.asm_body.output_object_count = 2u;
    CHECK(!tc_instr_validate_word_size(&instr, 64u));
    operands[1].dir = TC_ASM_OPERAND_INPUT;
    operands[1].src.kind = TC_OP_VREG;
    operands[1].object_id = TC_ASM_NO_OBJECT;
    aux.u.asm_body.output_object_count = 1u;
    operands[1].cls = TC_ASM_OPERAND_IMM;
    operands[1].type = NULL;
    operands[1].imm_type = i8;
    operands[1].imm_value = 0x100u;
    operands[1].src.kind = TC_OP_DISCARD;
    CHECK(!tc_instr_validate_word_size(&instr, 64u));
    operands[1].imm_value = UINT64_MAX;
    CHECK(tc_instr_validate_word_size(&instr, 64u));
    operands[1].cls = TC_ASM_OPERAND_REG;
    operands[1].type = i32;
    operands[1].imm_type = NULL;
    operands[1].imm_value = 0u;
    operands[1].src.kind = TC_OP_VREG;
    labels[0].name = "L";
    labels[0].symbol_suffix = 1u;
    labels[0].def_line = 1u;
    labels[0].first_ref_line = UINT32_MAX;
    labels[1] = labels[0];
    aux.u.asm_body.labels = labels;
    aux.u.asm_body.label_count = 2u;
    CHECK(!tc_instr_validate_word_size(&instr, 64u));
    CHECK(tc_asm_validate_labels(labels, 2u, tc_allocator_libc()) ==
          TC_IMPL_INTERNAL);
    labels[1].name = "M";
    CHECK(!tc_instr_validate_word_size(&instr, 64u));
    CHECK(tc_asm_validate_labels(labels, 2u, tc_allocator_libc()) ==
          TC_IMPL_INTERNAL);
    labels[1].symbol_suffix = 2u;
    CHECK(tc_instr_validate_word_size(&instr, 64u));
    CHECK(tc_asm_validate_labels(labels, 2u, tc_allocator_libc()) ==
          TC_IMPL_OK);
    aux.u.asm_body.labels = NULL;
    aux.u.asm_body.label_count = 0u;
    aux.u.asm_body.output_object_count = 0u;
    CHECK(!tc_instr_validate(&instr));
    aux.u.asm_body.output_object_count = 1u;
    output_objects[0] = 1u;
    CHECK(!tc_instr_validate(&instr));
    output_objects[0] = 0u;
    operands[1].type = tc_type_scalar(types, TC_TY_BOOL);
    CHECK(!tc_instr_validate(&instr));
    operands[1].type = i32;
    clobber.name = "w9";
    clobber.reg_id = UINT32_MAX;
    CHECK(!tc_instr_validate(&instr));
    clobber.name = "cc";
    operands[1].dir = TC_ASM_OPERAND_INOUT;
    operands[1].src.kind = TC_OP_DISCARD;
    CHECK(!tc_instr_validate(&instr));
    operands[1].dir = TC_ASM_OPERAND_INPUT;
    operands[1].src.kind = TC_OP_VREG;
    clobber.name = NULL;
    CHECK(!tc_instr_validate(&instr));
    clobber.name = "cc";
    clobber.reg_id = 0u;
    CHECK(!tc_instr_validate(&instr));
    clobber.reg_id = UINT32_MAX;
    line.text_offset = 5u;
    CHECK(!tc_instr_validate(&instr));
    line.text_offset = 0u;
    instr.aux = NULL;
    CHECK(!tc_instr_validate(&instr));

    memset(&aux, 0, sizeof(aux));
    aux.kind = TC_INSTR_AUX_INTRINSIC;
    aux.u.intrinsic.id = TC_INTR_RT_IO_READ_INT;
    instr.op = TC_INTRINSIC;
    instr.type = u64;
    instr.dst.kind = TC_OP_VREG;
    instr.dst.vreg = 0u;
    instr.aux = &aux;
    instr.nargs = 1u;
    instr.args = args;
    args[0].value.kind = TC_OP_CONST;
    args[0].value.konst.type = u32;
    args[0].value.konst.bits = 0u;
    CHECK(tc_instr_validate(&instr));
    instr.dst.kind = TC_OP_FIELD;
    instr.dst.field.base = 0u;
    instr.dst.field.nfields = 1u;
    instr.dst.field.fields = NULL;
    CHECK(!tc_instr_validate(&instr));
    instr.dst.kind = TC_OP_VREG;
    instr.dst.vreg = 0u;
    CHECK(strcmp(tc_ir_instr_name(&instr, name, sizeof(name)),
                 "intrinsic.TC_INTR_RT_IO_READ_INT") == 0);
    args[0].value.konst.bits = (uint64_t)TC_TY_F32;
    CHECK(!tc_instr_validate(&instr));
    args[0].value.konst.bits = 0u;
    aux.u.intrinsic.id = (TcIntrinsicId)TC_INTRINSIC_ID_COUNT;
    CHECK(!tc_instr_validate(&instr));
    aux.u.intrinsic.id = TC_INTR_RT_IO_WRITE_INT;
    instr.type = void_type;
    instr.dst.kind = TC_OP_VREG;
    CHECK(!tc_instr_validate(&instr));
    instr.dst.kind = TC_OP_DISCARD;
    instr.nargs = 3u;
    args[0].value.konst.bits = (uint64_t)TC_TY_I32;
    args[1].value.kind = TC_OP_CONST;
    args[1].value.konst.type = u32;
    args[1].value.konst.bits = 1u;
    args[2].value.kind = TC_OP_CONST;
    args[2].value.konst.type = u64;
    args[2].value.konst.bits = 7u;
    CHECK(tc_instr_validate(&instr));
    CHECK(tc_intrinsic_bits_valid(TC_INTR_RT_IO_WRITE_INT, TC_TY_I8,
                                  0xffu, 32u));
    CHECK(!tc_intrinsic_bits_valid(TC_INTR_RT_IO_WRITE_INT, TC_TY_I8,
                                   0x100u, 32u));
    CHECK(tc_intrinsic_bits_valid(TC_INTR_RT_IO_WRITE_INT, TC_TY_USIZE,
                                  UINT64_C(0xffffffff), 32u));
    CHECK(!tc_intrinsic_bits_valid(TC_INTR_RT_IO_WRITE_INT, TC_TY_USIZE,
                                   UINT64_C(0x100000000), 32u));
    CHECK(tc_intrinsic_bits_valid(TC_INTR_RT_IO_WRITE_INT, TC_TY_USIZE,
                                  UINT64_MAX, 64u));
    CHECK(tc_intrinsic_bits_valid(TC_INTR_RT_IO_WRITE_INT, TC_TY_BOOL, 1u,
                                  64u));
    CHECK(!tc_intrinsic_bits_valid(TC_INTR_RT_IO_WRITE_INT, TC_TY_BOOL, 2u,
                                   64u));
    args[2].value.konst.type = i32;
    CHECK(!tc_instr_validate(&instr));
    args[2].value.konst.type = u64;
    args[2].value.kind = TC_OP_STRUCT;
    CHECK(!tc_instr_validate(&instr));
    args[2].value.kind = TC_OP_FIELD;
    args[2].value.field.base = 0u;
    args[2].value.field.nfields = 1u;
    args[2].value.field.fields = NULL;
    CHECK(!tc_instr_validate(&instr));
    args[2].value.kind = TC_OP_CONST;
    args[1].value.konst.bits = 2u;
    CHECK(!tc_instr_validate(&instr));
    args[1].value.konst.bits = 1u;
    aux.u.intrinsic.id = TC_INTR_RT_PLATFORM_EXIT;
    instr.nargs = 1u;
    args[0].value.konst.bits = 0u;
    CHECK(tc_instr_validate(&instr));
    CHECK(tc_instr_is_terminator(&instr));
    args[0].value.konst.bits = 1u;
    CHECK(!tc_instr_validate(&instr));
    args[0].value.konst.bits = 0u;
    {
        const TcType *ptr_u8;
        const TcType *ptr_i32;
        CHECK(tc_intrinsic_prepare_types(types) == TC_IMPL_OK);
        ptr_u8 = tc_type_ptr_find(types, tc_type_scalar(types, TC_TY_U8));
        ptr_i32 = tc_type_ptr(types, i32);
        CHECK(ptr_u8 != NULL && ptr_i32 != NULL);
        aux.u.intrinsic.id = TC_INTR_RT_PLATFORM_TRAP;
        instr.type = void_type;
        instr.dst.kind = TC_OP_DISCARD;
        instr.nargs = 4u;
        args[0].value.konst.bits = (uint64_t)TC_RE_TRAP;
        args[1].value.kind = TC_OP_CONST;
        args[1].value.konst.type = u32;
        args[1].value.konst.bits = 3u;
        args[2].value.kind = TC_OP_CONST;
        args[2].value.konst.type = u32;
        args[2].value.konst.bits = 5u;
        args[3].value.kind = TC_OP_CONST;
        args[3].value.konst.type = ptr_u8;
        args[3].value.konst.bits = 0u;
        args[3].name = "file.tc";
        CHECK(tc_instr_validate(&instr));
        {
            uint32_t code;
            for (code = (uint32_t)TC_RE_INTEGER_OVERFLOW;
                 code <= (uint32_t)TC_RE_TRAP; code++) {
                args[0].value.konst.bits = code;
                CHECK(tc_instr_validate(&instr));
            }
            args[0].value.konst.bits = (uint64_t)TC_RE_TRAP + 1u;
            CHECK(!tc_instr_validate(&instr));
            args[0].value.konst.bits = (uint64_t)TC_RE_INTEGER_OVERFLOW - 1u;
            CHECK(!tc_instr_validate(&instr));
            args[0].value.konst.bits = (uint64_t)TC_RE_TRAP;
        }
        args[3].value.konst.type = ptr_i32;
        CHECK(!tc_instr_validate(&instr));
        args[3].value.konst.type = ptr_u8;
        args[3].name = "";
        CHECK(!tc_instr_validate(&instr));
        args[3].name = "file.tc";
        args[0].value.konst.bits = 0u;
        CHECK(!tc_instr_validate(&instr));
    }
    aux.u.intrinsic.id = TC_INTR_RT_HEAP_ALLOC;
    instr.type = tc_type_scalar(types, TC_TY_USIZE);
    instr.dst.kind = TC_OP_VREG;
    instr.nargs = 2u;
    CHECK(!tc_instr_validate(&instr));
    aux.u.intrinsic.id = TC_INTR_RT_HEAP_FREE;
    instr.type = void_type;
    instr.dst.kind = TC_OP_DISCARD;
    instr.nargs = 1u;
    CHECK(!tc_instr_validate(&instr));
    tc_type_table_destroy(types);
}

int main(void) {
    test_ir_shape();
    test_ir_control_flow();
    test_ir_local_identity();
    test_top_level_conditional_exit();
    test_ir_switch_successor_capacity();
    test_ir_aggregate_const();
    test_ir_instruction_growth();
    test_ir_growth_allocation_scaling();
    test_ir_forms();
    test_ir_static_layout();
    test_ir_word_sizes();
    test_ir_print();
    test_ir_sem_only();
    test_ir_multi_function_bodies();
    test_inline_asm_ir_contract();
    test_huge_padding_is_bounded();
    if (failures != 0) {
        printf("ir.unit: %d failure(s), %d checks\n", failures, checks);
        return 1;
    }
    printf("ir.unit: %d checks passed\n", checks);
    return 0;
}
