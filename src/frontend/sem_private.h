#ifndef TC_FRONTEND_SEM_PRIVATE_H
#define TC_FRONTEND_SEM_PRIVATE_H

#include "frontend/sem_internal.h"

#include <limits.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef enum { TC_LOC_VAR = 0, TC_LOC_CONST, TC_LOC_PARAM } TcLocalKind;

typedef struct {
    const char *name;
    TcSpan span;
    TcLocalKind kind;
    const TcType *type;
    int visible_from;
    int type_failed;
} TcLocal;

typedef TcNameIndex SemLocalIndex;

typedef struct {
    TcAnalysis *an;
    uint32_t module_index;
    TcModuleSem *module;
    TcParseFunc *func;
    int is_program;
    int fast;
    int fn_unsafe;
    int fn_safe;
    int unsafe_context;
    int skip_safety;
    int const_context;
    int cfg_incomplete;
    const TcType *ret;
    TcLocal *locals;
    size_t nlocals;
    SemLocalIndex local_index;
    size_t *stmt_to_local;
    size_t stmt_cap;
    const char **labels;
    TcSpan *label_spans;
    size_t nlabels;
    TcNameIndex label_index;
    TcSpan mnemonic_span;
    int stmt_index;
    int module_const_init;
    size_t const_decl_index;
    int public_position;
    const char *declaring_name;
    TcEnumDef *enum_context;
    size_t enum_variant_index;
    int flow_ordered;
    size_t flow_node;
    uint32_t flow_order;
    uint32_t diag_unit;
    TcArena *scratch;
} Sem;

typedef struct {
    const TcType *type;
    int ok;
} TypeResult;

typedef struct {
    const TcType *type;
    int ok;
    int writable;
    int is_const;
    int is_param;
    const char *name;
    TcSpan span;
} Ref;

typedef enum {
    TC_CAT_INT = 0,
    TC_CAT_FLOAT,
    TC_CAT_BOOL,
    TC_CAT_PTR,
    TC_CAT_FNPTR,
    TC_CAT_STRUCT,
    TC_CAT_ENUM,
    TC_CAT_VOID,
    TC_CAT_INVALID
} TcTypeCat;

typedef struct {
    uint64_t bits;
    const TcType *type;
} TcConstInt;

typedef struct {
    int sign;
    int is_nan;
    int is_inf;
    int is_zero;
    int is_subnormal;
    int scale;
    uint64_t mantissa;
} TcFloatParts;

typedef struct {
    uint64_t hi;
    uint64_t lo;
} TcU128;

typedef struct {
    TcMember *members;
    size_t count;
    size_t cap;
} MemberVec;

typedef struct {
    const char **names;
    size_t *values;
    size_t cap;
    size_t count;
} SemNameMap;

typedef struct {
    TcAnalysis *analysis;
    TcNameIndex imports;
    TcNameIndex locals;
    const char **local_names;
    TcSpan *local_spans;
    size_t local_capacity;
    size_t nlocals;
} ImportConflictIndex;

typedef struct {
    int public_position;
    int in_struct_field;
    int self_allowed;
    uint32_t self_id;
} TypeCtx;

typedef struct {
    const char *name;
    size_t length;
    size_t offset;
} AsmLabelDef;

typedef struct {
    size_t nsucc;
    size_t npred;
    uint32_t *succs;
    uint32_t *preds;
    uint64_t *in;
    uint64_t *out;
} TcFlowNode;

typedef struct {
    TcFlowNode *nodes;
    size_t nnodes;
    uint32_t end;
    size_t *node_stmt;
    size_t *stmt_node;
    uint32_t *label_node;
    int *local_bit;
    int *stmt_bit;
    size_t nbits;
    size_t nwords;
    size_t bit_base;
    size_t block_bits;
    uint8_t *reachable;
} TcFlow;

const char *sem_member_key(const void *context, size_t index);
const char *sem_field_key(const void *context, size_t index);
const char *sem_label_key(const void *context, size_t index);
void sem_index_status(TcAnalysis *an, int status);
void sem_find_status(TcAnalysis *an, int status);
int find_label_index(const Sem *s, const char *name);
void *an_alloc(TcAnalysis *an, size_t size);
void *sem_alloc(TcAnalysis *an, size_t size);
void *function_alloc(Sem *s, size_t size);
char *an_strdup(TcAnalysis *an, const char *text);
void sem_push_import_diag(TcAnalysis *an, const TcDiagnostic *diag);
void sem_diag(Sem *s, TcDiagCode code, TcSpan span, const TcSpan *related, TcDiagOrigin origin, TcDiagSite site, TcDiagPhase phase, uint32_t site_id);
void sem_diag_simple(Sem *s, TcDiagCode code, TcSpan span);
void sem_diag_related(Sem *s, TcDiagCode code, TcSpan span, TcSpan related);
int check_unsafe_operation(Sem *s, TcSpan span);
int check_call_safety(Sem *s, const TcMember *func, TcSpan span, uint32_t site_id);
void sem_diag_flow(Sem *s, TcDiagCode code, TcSpan span);
int check_indirect_call_safety(Sem *s, TcSpan span, uint32_t site_id);
int type_is_integer(const TcType *t);
int type_is_fixed_integer(const TcType *t);
int type_is_signed_integer(const TcType *t);
int type_is_float(const TcType *t);
int type_is_bool(const TcType *t);
int type_is_ptr(const TcType *t);
int type_is_fnptr(const TcType *t);
int type_is_enum(TcAnalysis *an, const TcType *t);
int type_is_struct(TcAnalysis *an, const TcType *t);
int type_is_void(const TcType *t);
int parse_func_has_annotation(const TcParseFunc *func, const char *name);
void parse_func_effects(const TcParseFunc *func, int *unsafe, int *fast, int *safe_);
uint64_t width_max(unsigned bits);
unsigned type_bits(const TcAnalysis *an, const TcType *t);
TcStructSlot *struct_slot(TcAnalysis *an, uint32_t id);
const TcField *find_struct_field(TcAnalysis *an, const TcStructDef *def, const char *name);
uint64_t type_size(TcAnalysis *an, const TcType *t, int *ok);
const TcField *tc_sem_find_field(TcAnalysis *an, const TcStructDef *def, const char *name);
unsigned tc_sem_type_bits(const TcAnalysis *an, const TcType *type);
uint64_t tc_sem_type_size(TcAnalysis *an, const TcType *type, int *ok);
int value_fits_signed(uint64_t magnitude, int negative, unsigned bits);
int value_fits_unsigned(uint64_t magnitude, int negative, unsigned bits);
TcMember *find_member(TcModuleSem *module, const char *name);
TcMember *find_member_in(TcAnalysis *an, uint32_t module, const char *name);
TcMember *tc_sem_find_member(TcModuleSem *module, const char *name);
TcMember *tc_sem_find_member_in(TcAnalysis *an, uint32_t module, const char *name);
TcMember *tc_sem_find_import_prefix(TcModuleSem *module, const char *base, const char *const *fields, size_t nfields, size_t *consumed);
TcMemberRetained *tc_sem_find_retained_import_prefix( TcModuleSem *module, const char *base, const char *const *fields, size_t nfields, size_t *consumed);
int sem_local_index_find_raw(const Sem *s, const char *name, size_t *out_value);
void sem_local_index_insert(Sem *s, size_t index);
int sem_name_map_find(const SemNameMap *map, const char *name, size_t *out_value);
void sem_name_map_insert(TcAnalysis *an, SemNameMap *map, const char *name, size_t value);
void build_members(TcAnalysis *an);
int tc_sem_publish_retained(TcAnalysis *an);
void tc_sem_release_scratch(TcAnalysis *an);
TcMemberRetained *find_retained_member_kind(TcModuleSem *module, const char *name, TcPerfLookupKind kind);
TcMemberRetained *find_retained_member(TcModuleSem *module, const char *name);
TcMemberRetained *tc_sem_retained_value_member(TcAnalysis *an, uint32_t module_index, size_t decl_index);
TcMemberRetained *tc_sem_retained_func_member(TcAnalysis *an, uint32_t module_index, size_t parse_index);
TcMemberRetained *tc_sem_find_retained_member(TcModuleSem *module, const char *name);
TcMemberRetained *tc_sem_find_retained_member_in(TcAnalysis *an, uint32_t module, const char *name);
void check_duplicate_members(TcAnalysis *an);
void check_import_name_conflicts(TcAnalysis *an);
TcLocal *lookup_local(Sem *s, const char *name);
size_t find_enum_variant(const TcEnumDef *def, const char *name);
Ref resolve_value(Sem *s, const TcParseValue *value);
Ref resolve_target(Sem *s, const TcParseInstr *instr);
const TcType *resolve_value_type(Sem *s, const TcParseType *type, int public_position);
void resolve_structs(TcAnalysis *an);
void resolve_enum_variants(TcAnalysis *an);
void resolve_enum_underlyings(TcAnalysis *an);
void resolve_signatures(TcAnalysis *an);
void resolve_module_value_types(TcAnalysis *an);
TcTypeCat type_cat(TcAnalysis *an, const TcType *t);
int check_literal_expected(Sem *s, const TcParseValue *v, const TcType *expected);
int check_value_expected(Sem *s, const TcParseValue *v, const TcType *expected, const TcType **out_type);
int check_arg_value(Sem *s, const TcParseArg *arg, const TcType *expected);
int check_operand(Sem *s, const TcParseArg *arg, const TcType *expected, const TcType **out_type);
const TcType *check_type_arg(Sem *s, const TcParseArg *arg);
const TcType *tc_sem_resolve_type_arg(TcAnalysis *an, uint32_t module_index, const TcParseArg *arg);
const TcType *function_pointer_type(TcAnalysis *an, const TcFuncSig *sig);
TcMember *resolve_function_arg(Sem *s, const TcParseArg *arg, TcSpan *name_span);
int literal_source_integer(Sem *s, const TcParseValue *v, const TcType **out_type, int *out_negative);
const TcType *check_cast(Sem *s, const TcParseInstr *instr);
const TcType *check_trunc(Sem *s, const TcParseInstr *instr);
const TcType *check_bitcast(Sem *s, const TcParseInstr *instr, int *unsafe_out);
const TcType *check_instr(Sem *s, const TcParseInstr *instr, const TcType *expected_result, int implicit_result);
void check_const_init(Sem *s, const TcParseConstInit *init, const TcType *expected);
void check_all_units(TcAnalysis *an);
void tc_sem_set_result_diag(TcAnalysis *an, TcDiagCode code, TcStage stage, const TcSpan *span);
TcAnalysis *tc_analyze_with_profile(const char *root_path, const TcPlatformProfile *profile, unsigned addr_width, const char *const *include_roots, size_t ninclude_roots, TcAnalysisStatus *out_status, TcAnalysisDiag *out_diag, TcImplError *out_impl);
TcAnalysis *tc_analyze_with_paths(const char *root_path, const TcPlatformProfile *profile, unsigned addr_width, const char *const *include_roots, size_t ninclude_roots, TcPathContext *paths, TcAnalysisStatus *out_status, TcAnalysisDiag *out_diag, TcImplError *out_impl);
TcAnalysis *tc_analyze_with_paths_mode(const char *root_path, const TcPlatformProfile *profile, unsigned addr_width, const char *const *include_roots, size_t ninclude_roots, TcPathContext *paths, int aot_mode, TcAnalysisStatus *out_status, TcAnalysisDiag *out_diag, TcImplError *out_impl);
TcAnalysis *tc_analyze_source(const TcModuleRootSource *source, const TcPlatformProfile *profile, unsigned addr_width, const char *const *include_roots, size_t ninclude_roots, TcPathContext *paths, TcAnalysisStatus *out_status, TcAnalysisDiag *out_diag, TcImplError *out_impl);
TcAnalysis *tc_analyze_source_mode(const TcModuleRootSource *source, const TcPlatformProfile *profile, unsigned addr_width, const char *const *include_roots, size_t ninclude_roots, TcPathContext *paths, int aot_mode, TcAnalysisStatus *out_status, TcAnalysisDiag *out_diag, TcImplError *out_impl);
TcAnalysis *tc_analyze(const char *root_path, unsigned addr_width, const char *const *include_roots, size_t ninclude_roots, TcAnalysisStatus *out_status, TcAnalysisDiag *out_diag, TcImplError *out_impl);
TcAnalysis *tc_analyze_sem_only(const char *root_path, unsigned addr_width, const char *const *include_roots, size_t ninclude_roots, TcAnalysisStatus *out_status, TcAnalysisDiag *out_diag, TcImplError *out_impl);
TcAnalysis *tc_analyze_sem_only_with_paths( const char *root_path, unsigned addr_width, const char *const *include_roots, size_t ninclude_roots, TcPathContext *paths, TcAnalysisStatus *out_status, TcAnalysisDiag *out_diag, TcImplError *out_impl);
TcAnalysis *tc_analyze_sem_only_with_paths_mode( const char *root_path, const TcPlatformProfile *profile, unsigned addr_width, const char *const *include_roots, size_t ninclude_roots, TcPathContext *paths, int aot_mode, TcAnalysisStatus *out_status, TcAnalysisDiag *out_diag, TcImplError *out_impl);
TcAnalysis *tc_analyze_sem_only_source_mode( const TcModuleRootSource *source, const TcPlatformProfile *profile, unsigned addr_width, const char *const *include_roots, size_t ninclude_roots, TcPathContext *paths, int aot_mode, TcAnalysisStatus *out_status, TcAnalysisDiag *out_diag, TcImplError *out_impl);
void tc_analysis_destroy(TcAnalysis *analysis);
const TcIR *tc_analysis_ir(const TcAnalysis *analysis);
const char *tc_analysis_failure_path(const TcAnalysis *analysis);
const TcTypeTable *tc_analysis_type_table(const TcAnalysis *analysis);
int tc_analysis_type_table_frozen(const TcAnalysis *analysis);
unsigned tc_analysis_addr_width(const TcAnalysis *analysis);
size_t tc_analysis_module_count(const TcAnalysis *analysis);
const char *tc_analysis_module_path(const TcAnalysis *analysis, size_t index);
size_t tc_analysis_input_count(const TcAnalysis *analysis);
const char *tc_analysis_input_path(const TcAnalysis *analysis, size_t index);
uint64_t tc_analysis_input_selected_hash(const TcAnalysis *analysis, size_t index);
const TcStructDef *tc_analysis_find_struct(const TcAnalysis *analysis, const char *module_path, const char *struct_name);
const TcEnumDef *tc_analysis_find_enum(const TcAnalysis *analysis, const char *module_path, const char *enum_name);
const TcFuncSig *tc_analysis_find_func(const TcAnalysis *analysis, const char *module_path, const char *func_name);
const char *tc_analysis_member_module(const TcAnalysis *analysis, const char *module_path, const char *member_name);
int annotation_name_in(const char *name, const char *const *names, size_t count);
uint64_t integer_literal_bits(const TcParseValue *v, unsigned bits);
const TcType *check_annotation_const(Sem *s, const TcParseValue *v, int require_integer, TcMember **out_member, uint32_t *out_module);
uint64_t const_mask(unsigned bits);
int64_t const_sign_extend_i64(uint64_t bits, unsigned width);
int const_is_negative(const TcAnalysis *an, const TcConstInt *value);
TcStructDef *struct_def_for_type(TcAnalysis *an, const TcType *type);
TcEnumDef *enum_def_for_type(TcAnalysis *an, const TcType *type);
TcStructDef *tc_sem_struct_for_type(TcAnalysis *an, const TcType *type);
TcEnumDef *tc_sem_enum_for_type(TcAnalysis *an, const TcType *type);
const TcEnumDef *tc_sem_enum_for_type_const(const TcAnalysis *an, const TcType *type);
TcEnumDef *tc_sem_find_enum(TcAnalysis *an, uint32_t module, const char *name);
int tc_sem_resolve_enum_path(TcAnalysis *an, uint32_t module_index, const TcParseValue *value, TcEnumDef **out_enum, size_t *out_variant);
int tc_sem_resolve_const_path(TcAnalysis *an, uint32_t module_index, const TcParseValue *v, TcMemberRetained **out_member, uint32_t *out_module, const char ***out_fields, size_t *out_nfields);
const TcType *infer_const_value_type(Sem *s, const TcParseValue *v);
int eval_const_decl_int(TcAnalysis *an, uint32_t module_index, TcMember *member, TcConstInt *out, unsigned depth);
void check_annotations(TcAnalysis *an);

#endif /* TC_FRONTEND_SEM_PRIVATE_H */
