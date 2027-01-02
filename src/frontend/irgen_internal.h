#ifndef TC_FRONTEND_IRGEN_INTERNAL_H
#define TC_FRONTEND_IRGEN_INTERNAL_H

#include "frontend/irgen.h"

#include <limits.h>
#include <stdlib.h>
#include <string.h>

#include "base/checked.h"
#include "frontend/ct.h"
#include "frontend/mem_stats.h"
#include "frontend/name_hash.h"
#include "frontend/name_index.h"
#include "frontend/perf_stats.h"
#include "ir/intrinsic.h"
#include "runtime/trap.h"

typedef struct {
    TcAnalysis *an;
    TcIR *ir;
    TcObject *objects;
    size_t nobjects;
    size_t capobjects;
    TcConst *consts;
    size_t nconsts;
    size_t capconsts;
    uint32_t **static_ids;
    uint32_t **func_ids;
    /* program top-level var object per body statement (SIZE_MAX = none). */
    uint32_t *prog_vars;
    size_t nprog_vars;
    TcUnit *units;
    size_t nunits;
    size_t capunits;
} IrBuild;
typedef struct {
    const char *name;
    const TcType *type;
    int is_param;
    int is_const;
    size_t stmt_index; /* SIZE_MAX for parameters */
    uint32_t vreg;
    uint32_t object;
} IrLocal;

typedef TcNameIndex IrLocalIndex;

typedef struct {
    IrBuild *b;
    TcAnalysis *an;
    TcIR *ir;
    TcUnit *unit;
    uint32_t module;
    size_t func_member; /* SIZE_MAX for the program body */
    const TcParseStmt *body;
    size_t nbody;
    const TcParseFunc *func;
    IrLocal *locals;
    size_t nlocals;
    IrLocalIndex local_index;
    const char **labels;
    size_t nlabels;
    TcNameIndex label_index;
    uint32_t *label_block;
    TcBlock *blocks;
    size_t nblocks;
    size_t capblocks;
    size_t *instr_caps;
    size_t capinstr_slots;
    uint32_t cur;
    int terminated;
    const TcType **vreg_types;
    uint32_t *vreg_objects;
    size_t nvregs;
    size_t capvregs;
    size_t cur_stmt;
    unsigned depth;
    uint32_t next_asm_label_suffix;
} UnitBuild;
typedef enum {
    IR_REF_LOCAL_VAR = 0,
    IR_REF_LOCAL_CONST,
    IR_REF_STATIC,
    IR_REF_CONST,
    IR_REF_FUNC,
    IR_REF_ENUM_VARIANT
} IrRefKind;

typedef struct {
    IrRefKind kind;
    const TcType *type;
    uint32_t base_vreg;
    uint32_t *fields;
    size_t nfields;
    const TcCtValue *ct;
    uint32_t func;
    uint64_t bits;
} IrRef;

void *ir_alloc(TcAnalysis *an, size_t size);
char *ir_strdup(TcAnalysis *an, const char *text);
char *ir_strndup(TcAnalysis *an, const char *text, size_t length);
void *grow_array(TcAnalysis *an, void *old, size_t old_count, size_t new_count, size_t element);
uint32_t add_object(IrBuild *b, TcObject object);
uint32_t static_object_for(const IrBuild *b, uint32_t module, size_t decl_index);
uint32_t func_id_for(const IrBuild *b, uint32_t module, const TcParseFunc *func);
TcUnit *add_unit(IrBuild *b);
int align_up(TcAnalysis *an, uint64_t value, uint64_t alignment, uint64_t *out);
const char *ir_label_key(const void *context, size_t index);
void ir_local_index_insert(UnitBuild *u, size_t index);
uint32_t alloc_vreg(UnitBuild *u, const TcType *type, uint32_t object);
TcBlock *new_block(UnitBuild *u);
TcBlock *block_at(UnitBuild *u, uint32_t id);
void append_instr(UnitBuild *u, uint32_t block_id, const TcInstr *instr);
IrLocal *find_local(UnitBuild *u, const char *name, size_t stmt_index);
int tc_irgen_probe_local_visibility(void);
int lower_resolve(UnitBuild *u, const TcParseValue *v, IrRef *out);
uint64_t literal_bits(const TcParseValue *v, unsigned width);
uint64_t canonical_imm_bits(TcAnalysis *an, const TcType *type, uint64_t bits);
int emit_const_make(UnitBuild *u, const TcCtValue *value, TcSpan span, uint32_t *out_vreg);
int lower_operand(UnitBuild *u, const TcParseValue *v, const TcType *expected, TcOperand *out);
int lower_target(UnitBuild *u, const TcParseInstr *instr, TcOperand *out);
int label_index_of(UnitBuild *u, const char *name);
int lower_label_operand(UnitBuild *u, const TcParseValue *v, TcOperand *out);
int lower_function_operand(UnitBuild *u, const TcParseValue *v, TcOperand *out);
const TcType *fnptr_type_of(UnitBuild *u, uint32_t func_id);
int lower_value_type(UnitBuild *u, const TcParseValue *v, const TcType **out);
int lower_source_operand(UnitBuild *u, const TcParseInstr *instr, const TcType *target, TcOperand *out);
int lower_asm_operand(UnitBuild *u, const TcParseAsmOperand *parse, TcAsmOperand *out);
int lower_asm_implicit_output(UnitBuild *u, const TcParseInstr *instr, const TcOperand *implicit_dst, TcAsmOperand *out);
uint32_t asm_clobber_reg_id(TcAsmTarget target, const char *name);
int lower_asm_labels(UnitBuild *u, const TcParseAsm *body, TcAsmLabel **out, size_t *out_count);
int lower_asm(UnitBuild *u, const TcParseInstr *instr, const TcOperand *implicit_dst, TcInstr *out);
int lower_runtime_intrinsic(UnitBuild *u, const TcParseInstr *instr, const TcType *source_type, const TcOperand *dst, TcInstr *out);
int append_platform_exit(UnitBuild *u, TcSpan span);
int build_units(IrBuild *b);
TcOperand freeze_operand(TcAnalysis *an, TcOperand source);
TcIR *freeze_ir(TcAnalysis *an, const TcIR *source);
int validate_final_ir(TcAnalysis *an, const TcIR *ir);
int tc_ir_build(TcAnalysis *an);

#endif /* TC_FRONTEND_IRGEN_INTERNAL_H */
