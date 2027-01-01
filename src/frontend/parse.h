/* TC 0.0.46 SYN: EBNF parser and flat parse IR.
 *
 * Standard §14 and §4.2/§4.11.3.  The parser directly builds the flat TAC
 * shape (one source line = one op, no nested expressions, no AST).  Source
 * names and type syntax are retained for SEM, because:
 *   - the opcode arity/type/security table is SEM work (standard §6.15.1),
 *   - names are not resolved before SEM (standard §5.6),
 *   - struct type identity is a SEM/IMPORT fact (standard §3.9, §4.11.2).
 * The frozen final IR (`TcInstr`/`TcIR`, src/ir) is produced by SEM.
 *
 * Field paths are kept as `TcFieldRef`-shaped name vectors; named arguments
 * keep their names; every construct keeps a 1-based line/column span and an
 * end position (standard §12.5.1).
 */
#ifndef TC_FRONTEND_PARSE_H
#define TC_FRONTEND_PARSE_H

#include <assert.h>
#include <setjmp.h>
#include <stddef.h>
#include <stdint.h>

#include "base/assert.h"
#include "frontend/diag.h"
#include "frontend/input.h"
#include "frontend/lex.h"
#include "ir/asm.h"
#include "ir/type.h"

#define TC_FRONTEND_MAX_MODULE_COMPONENTS 256u

typedef enum {
    TC_PTYPE_SCALAR = 0,
    TC_PTYPE_VOID,
    TC_PTYPE_PTR,
    TC_PTYPE_FNPTR,
    TC_PTYPE_NAME /* struct name: base [ "." member ] */
} TcParseTypeKind;

typedef struct TcParseType {
    TcParseTypeKind kind;
    TcTypeTag scalar;
    struct TcParseType *pointee;
    struct TcParseType *ret;
    struct TcParseType **params;
    size_t nparams;
    const char *base;
    const char *member;
    const char **components;
    TcSpan *component_spans;
    size_t ncomponents;
    TcSpan span;        /* base token */
    TcSpan member_span; /* qualified member token, if member != NULL */
} TcParseType;

typedef enum {
    TC_PVAL_NAME = 0,
    TC_PVAL_INT,
    TC_PVAL_FLOAT,
    TC_PVAL_INF,
    TC_PVAL_BOOL,
    TC_PVAL_NULLPTR,
    TC_PVAL_NAN
} TcParseValueKind;

typedef struct {
    TcParseValueKind kind;
    TcSpan span;
    /* NAME: the frozen TcFieldRef shape, plus retained token spans. */
    const char *base;
    TcSpan base_span;
    const char **fields;
    TcSpan *field_spans;
    size_t nfields;
    /* INT */
    int int_negative;
    uint64_t int_magnitude;
    int int_unsigned_suffix;
    unsigned int_radix; /* 10 unless the source used 0x/0b/0o */
    /* FLOAT */
    int float_negative;
    uint64_t float_bits;
    unsigned float_width;
    /* BOOL / INF */
    int bool_value;
    int inf_negative;
} TcParseValue;

typedef enum { TC_PARG_VALUE = 0, TC_PARG_TYPE } TcParseArgKind;

typedef struct {
    TcParseArgKind kind;
    const char *name; /* named argument/field; NULL for positional */
    TcSpan span;
    union {
        TcParseValue value;
        TcParseType type;
    } as;
} TcParseArg;

typedef enum {
    TC_PASM_CLAUSE_OUT = 0,
    TC_PASM_CLAUSE_INOUT,
    TC_PASM_CLAUSE_IN,
    TC_PASM_CLAUSE_CLOBBER
} TcParseAsmClauseKind;

typedef struct {
    const char *name;
    TcSpan name_span;
    TcAsmOperandClass cls;
    TcSpan class_span;
    TcAsmOperandDirection dir;
    TcSpan dir_span;
    const char *class_name;
    int is_discard;
    TcParseValue value; /* input/imm value, or output storage path */
} TcParseAsmOperand;

typedef struct {
    const char *name;
    TcSpan span;
} TcParseAsmClobber;

typedef struct {
    const char *selector;
    TcSpan selector_span;
    uint32_t flags;
    TcSpan volatile_span;
    TcSpan memory_span;
    TcParseAsmClauseKind *clause_kinds;
    size_t clause_count;
    int *clause_empty;
    TcSpan *clause_spans;
    uint32_t *effect_flags;
    size_t effect_count;
    TcSpan *effect_spans;
    TcParseAsmOperand *operands;
    size_t operand_count;
    TcParseAsmClobber *clobbers;
    size_t clobber_count;
    const char *text;
    size_t text_size;
    TcAsmLineSpan *line_spans;
    size_t line_count;
    TcSpan span;
} TcParseAsm;

typedef struct {
    TcOpcode op;
    TcOpMode mode;
    int has_suffix;
    TcSpan span;        /* mnemonic token, diagnostic anchor */
    TcSpan suffix_span; /* suffix token; unused when has_suffix == 0 */
    TcSpan end_span;    /* last token of the op_form */
    int dst_discard;
    const char *dst_base;
    TcSpan dst_base_span;
    const char **dst_fields;
    TcSpan *dst_field_spans;
    size_t dst_nfields;
    TcParseArg *args;
    size_t nargs;
    /* Explicit switch targets retained by the parser (standard §6.2.8/
     * design §3.2): targets 0..d-1 in source order, the last one is the
     * default.  Empty for non-switch instructions. */
    TcParseValue *switch_targets;
    size_t ntargets;
    const TcParseAsm *asm_body; /* non-NULL only for TC_ASM */
} TcParseInstr;

typedef enum { TC_PCONST_OP = 0, TC_PCONST_VALUE } TcParseConstInitKind;

typedef struct {
    TcParseConstInitKind kind;
    TcSpan span;
    union {
        TcParseInstr op;
        TcParseValue value;
    } as;
} TcParseConstInit;

typedef enum {
    TC_STMT_INSTR = 0,
    TC_STMT_VAR,
    TC_STMT_CONST,
    TC_STMT_LABEL,
    TC_STMT_UNSAFE_BEGIN,
    TC_STMT_UNSAFE_END
} TcStmtKind;

typedef struct {
    const char *name;
    TcSpan name_span;
    TcParseType type;
    TcParseInstr init;
} TcParseVarStmt;
typedef struct {
    const char *name;
    TcSpan name_span;
    TcParseType type;
    TcParseConstInit init;
} TcParseConstStmt;
typedef struct {
    const char *name;
    TcSpan name_span;
} TcParseLabelStmt;

typedef struct {
    TcStmtKind kind;
    TcSpan span;
    TcSpan end_span;
    unsigned unsafe_depth;
    union {
        TcParseInstr instr;
        TcParseVarStmt var;
        TcParseConstStmt cnst;
        TcParseLabelStmt label;
    } as;
} TcParseStmt;

typedef struct {
    const char *name;
    TcSpan name_span;
    const char **components;
    TcSpan *component_spans;
    size_t ncomponents;
    TcSpan span; /* import keyword */
    TcSpan final_span; /* final component, used by IMPORT diagnostics */
} TcParseImport;

typedef struct {
    TcSpan span; /* annotation token */
    const char *name;
    TcParseValue *args;
    size_t nargs;
} TcParseAnnotation;

typedef struct {
    const char *name;
    TcSpan name_span;
    TcSpan span; /* readonly|var */
    TcParseType type;
    int readonly;
    int has_padding;
    TcParseAnnotation padding;
} TcParseField;

typedef struct {
    const char *name;
    TcSpan name_span;
    TcSpan span; /* struct keyword */
    TcSpan end_span;
    int is_public;
    int has_visibility;
    TcSpan visibility_span;
    TcParseField *fields;
    size_t nfields;
} TcParseStruct;

typedef struct {
    const char *name;
    TcSpan name_span;
    int has_value;
    TcParseConstInit value;
} TcParseEnumVariant;

typedef struct {
    const char *name;
    TcSpan name_span;
    TcSpan span; /* enum keyword */
    TcSpan end_span;
    int is_public;
    int has_visibility;
    TcSpan visibility_span;
    TcParseType underlying;
    TcParseEnumVariant *variants;
    size_t nvariants;
} TcParseEnum;

typedef struct {
    const char *name;
    TcSpan name_span;
    TcParseAnnotation *annotations;
    size_t nannotations;
    TcParseType type;
} TcParseParam;

typedef struct {
    const char *name;
    TcSpan name_span;
    TcSpan span; /* func keyword */
    TcSpan end_span;
    int is_public;
    int has_visibility;
    TcSpan visibility_span;
    TcParseAnnotation *annotations;
    size_t nannotations;
    TcParseType ret;
    TcParseParam *params;
    size_t nparams;
    TcParseStmt *body;
    size_t nbody;
} TcParseFunc;

typedef struct {
    const char *name;
    TcSpan name_span;
    TcSpan span; /* const|static keyword */
    int is_static;
    int is_public;
    int has_visibility;
    TcSpan visibility_span;
    TcParseType type;
    TcParseConstInit init;
} TcParseConstDecl;

typedef struct {
    const char *path;
    int is_program;
    TcSpan pattern_span;
    TcParseImport *imports;
    size_t nimports;
    TcParseStruct *structs;
    size_t nstructs;
    TcParseEnum *enums;
    size_t nenums;
    TcParseConstDecl *consts; /* #lib const / static var region */
    size_t nconsts;
    TcParseFunc *funcs;
    size_t nfuncs;
    TcParseStmt *body; /* #program top-level statements */
    size_t nbody;
    TcArena arena;
    TcArena token_arena;
    TcStringPool strings;
    uint64_t selected_token_hash;
} TcParseModule;

static inline TcParseValue *tc_parse_arg_value(TcParseArg *arg) {
    assert(arg->kind == TC_PARG_VALUE);
    return &arg->as.value;
}
static inline const TcParseValue *tc_parse_arg_value_const(const TcParseArg *arg) {
    assert(arg->kind == TC_PARG_VALUE);
    return &arg->as.value;
}
static inline TcParseType *tc_parse_arg_type(TcParseArg *arg) {
    assert(arg->kind == TC_PARG_TYPE);
    return &arg->as.type;
}
static inline const TcParseType *tc_parse_arg_type_const(const TcParseArg *arg) {
    assert(arg->kind == TC_PARG_TYPE);
    return &arg->as.type;
}
static inline TcParseInstr *tc_parse_const_init_op(TcParseConstInit *init) {
    assert(init->kind == TC_PCONST_OP);
    return &init->as.op;
}
static inline const TcParseInstr *tc_parse_const_init_op_const(const TcParseConstInit *init) {
    assert(init->kind == TC_PCONST_OP);
    return &init->as.op;
}
static inline TcParseValue *tc_parse_const_init_value(TcParseConstInit *init) {
    assert(init->kind == TC_PCONST_VALUE);
    return &init->as.value;
}
static inline const TcParseValue *tc_parse_const_init_value_const(const TcParseConstInit *init) {
    assert(init->kind == TC_PCONST_VALUE);
    return &init->as.value;
}
static inline TcParseInstr *tc_parse_stmt_instr(TcParseStmt *stmt) {
    assert(stmt->kind == TC_STMT_INSTR);
    return &stmt->as.instr;
}
static inline const TcParseInstr *tc_parse_stmt_instr_const(const TcParseStmt *stmt) {
    assert(stmt->kind == TC_STMT_INSTR);
    return &stmt->as.instr;
}
static inline TcParseVarStmt *tc_parse_stmt_var(TcParseStmt *stmt) {
    assert(stmt->kind == TC_STMT_VAR);
    return &stmt->as.var;
}
static inline const TcParseVarStmt *tc_parse_stmt_var_const(const TcParseStmt *stmt) {
    assert(stmt->kind == TC_STMT_VAR);
    return &stmt->as.var;
}
static inline TcParseConstStmt *tc_parse_stmt_cnst(TcParseStmt *stmt) {
    assert(stmt->kind == TC_STMT_CONST);
    return &stmt->as.cnst;
}
static inline const TcParseConstStmt *tc_parse_stmt_cnst_const(const TcParseStmt *stmt) {
    assert(stmt->kind == TC_STMT_CONST);
    return &stmt->as.cnst;
}
static inline TcParseLabelStmt *tc_parse_stmt_label(TcParseStmt *stmt) {
    assert(stmt->kind == TC_STMT_LABEL);
    return &stmt->as.label;
}
static inline const TcParseLabelStmt *tc_parse_stmt_label_const(const TcParseStmt *stmt) {
    assert(stmt->kind == TC_STMT_LABEL);
    return &stmt->as.label;
}
static inline int tc_parse_stmt_is_kind_only(const TcParseStmt *stmt) {
    return stmt->kind == TC_STMT_UNSAFE_BEGIN || stmt->kind == TC_STMT_UNSAFE_END;
}

TC_STATIC_ASSERT(sizeof(TcParseArg) <= 184, parse_arg_size);
TC_STATIC_ASSERT(sizeof(TcParseConstInit) <= 224, parse_const_init_size);
TC_STATIC_ASSERT(sizeof(TcParseStmt) <= 568, parse_stmt_size);

/* Parse one source file (one module).  `path` is copied into the module arena.
 * Returns 0 on success with *out_module set, 0 with out_diag->code set on a
 * LEX/SYN language diagnostic (*out_module NULL), or -1 on implementation
 * failure (*out_impl set; out_diag may be unspecified). */
int tc_parse_source(const char *path, const uint8_t *bytes, size_t size,
                    TcParseModule **out_module, TcFrontendDiag *out_diag,
                    TcImplError *out_impl);
int tc_parse_source_with_allocator(const char *path, const uint8_t *bytes,
                                   size_t size, const TcAllocator *alloc,
                                   TcParseModule **out_module,
                                   TcFrontendDiag *out_diag,
                                   TcImplError *out_impl);
int tc_parse_source_conditional(const char *path, const uint8_t *bytes,
                                size_t size, const TcAllocator *alloc,
                                const TcConditionEnv *conditions,
                                TcParseModule **out_module,
                                TcFrontendDiag *out_diag,
                                TcImplError *out_impl);

void tc_parse_module_destroy(TcParseModule *module);

/* Name helpers used by tests and SEM. */
const char *tc_parse_type_name(const TcParseType *type);
const char *tc_parse_value_name(const TcParseValue *value);

#endif /* TC_FRONTEND_PARSE_H */
