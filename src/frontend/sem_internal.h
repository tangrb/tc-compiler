/* TC 0.0.46 frontend-internal analysis facts (standard §3-§5, §13).
 *
 * This header is private to `frontend/`: it is the analysis object and the
 * read-only facts that the CT evaluator and IR finalization consume after SEM
 * has accepted the program.  It is not a frozen contract and must not be
 * included outside `src/frontend/`.
 *
 * Ownership:
 *   - `sem*.c` owns the analysis object, member tables, type interning, layout,
 *     SEM diagnostics and the final freeze;
 *   - `ct.c` owns the CT evaluation table (`analysis->ct`) and const/env
 *     values;
 *   - `irgen*.c` owns the finalized `TcIR` (`analysis->ir`) built from the
 *     frozen type table, layout, CT results and the parse IR.
 */
#ifndef TC_FRONTEND_SEM_INTERNAL_H
#define TC_FRONTEND_SEM_INTERNAL_H

#include <setjmp.h>
#include <stddef.h>
#include <stdint.h>

#include "diagnostic/diagnostic.h"
#include "frontend/diag.h"
#include "frontend/module.h"
#include "frontend/name_index.h"
#include "frontend/parse.h"
#include "frontend/sem.h"
#include "ir/ir.h"
#include "ir/structs.h"
#include "ir/type.h"
#include "runtime/profile.h"

typedef enum {
    TC_MEM_STRUCT = 0,
    TC_MEM_ENUM,
    TC_MEM_CONST,
    TC_MEM_STATIC,
    TC_MEM_FUNC,
    TC_MEM_IMPORT
} TcMemberKind;

/* One declaration in a module namespace (standard §4.8). */
typedef struct TcMember {
    const char *name;
    TcSpan span; /* declaration name / import name */
    int is_public;
    TcMemberKind kind;
    union {
        TcParseStruct *structure;
        TcParseEnum *enumeration;
        TcParseConstDecl *value_decl;
        TcParseFunc *func;
        uint32_t import_target;
    } as;
    size_t decl_index; /* index in parse->consts for const/static */
    size_t parse_index; /* source array index for the corresponding declaration */
    union {
        struct {
            TcStructDef *sdef;
            const TcType *type;
        } structure;
        struct {
            TcEnumDef *edef;
            const TcType *type;
        } enumeration;
        const TcType *value_type;
    } result;
    TcFuncSig sig;
} TcMember;

/* Stable SEM facts published before CT/IR generation.  Parse pointers are
 * deliberately excluded; parse_index identifies the source declaration in the
 * still-live TcParseModule. */
typedef struct TcMemberRetained {
    const char *name;
    TcSpan span;
    int is_public;
    TcMemberKind kind;
    size_t decl_index;
    uint32_t import_target;
    const char **components;
    size_t ncomponents;
    union {
        struct {
            TcStructDef *sdef;
            const TcType *type;
        } structure;
        struct {
            TcEnumDef *edef;
            const TcType *type;
        } enumeration;
        const TcType *value_type;
    } result;
    TcFuncSig sig;
    size_t parse_index;
} TcMemberRetained;

static inline TcStructDef *tc_member_retained_sdef(TcMemberRetained *member) {
    assert(member->kind == TC_MEM_STRUCT);
    return member->result.structure.sdef;
}
static inline const TcStructDef *tc_member_retained_sdef_const(
    const TcMemberRetained *member) {
    assert(member->kind == TC_MEM_STRUCT);
    return member->result.structure.sdef;
}
static inline const TcType *tc_member_retained_type(
    const TcMemberRetained *member) {
    assert(member->kind != TC_MEM_IMPORT);
    if (member->kind == TC_MEM_STRUCT) {
        return member->result.structure.type;
    }
    if (member->kind == TC_MEM_ENUM) {
        return member->result.enumeration.type;
    }
    return member->result.value_type;
}
static inline uint32_t tc_member_retained_import_target(
    const TcMemberRetained *member) {
    assert(member->kind == TC_MEM_IMPORT);
    return member->import_target;
}

static inline TcParseStruct *tc_member_struct(TcMember *member) {
    assert(member->kind == TC_MEM_STRUCT);
    return member->as.structure;
}
static inline const TcParseStruct *tc_member_struct_const(const TcMember *member) {
    assert(member->kind == TC_MEM_STRUCT);
    return member->as.structure;
}
static inline TcParseEnum *tc_member_enum(TcMember *member) {
    assert(member->kind == TC_MEM_ENUM);
    return member->as.enumeration;
}
static inline const TcParseEnum *tc_member_enum_const(const TcMember *member) {
    assert(member->kind == TC_MEM_ENUM);
    return member->as.enumeration;
}
static inline TcParseConstDecl *tc_member_value(TcMember *member) {
    assert(member->kind == TC_MEM_CONST || member->kind == TC_MEM_STATIC);
    return member->as.value_decl;
}
static inline const TcParseConstDecl *tc_member_value_const(const TcMember *member) {
    assert(member->kind == TC_MEM_CONST || member->kind == TC_MEM_STATIC);
    return member->as.value_decl;
}
static inline TcParseFunc *tc_member_func(TcMember *member) {
    assert(member->kind == TC_MEM_FUNC);
    return member->as.func;
}
static inline const TcParseFunc *tc_member_func_const(const TcMember *member) {
    assert(member->kind == TC_MEM_FUNC);
    return member->as.func;
}
static inline uint32_t tc_member_import_target(const TcMember *member) {
    assert(member->kind == TC_MEM_IMPORT);
    return member->as.import_target;
}
static inline TcStructDef *tc_member_sdef(TcMember *member) {
    assert(member->kind == TC_MEM_STRUCT);
    return member->result.structure.sdef;
}
static inline const TcStructDef *tc_member_sdef_const(const TcMember *member) {
    assert(member->kind == TC_MEM_STRUCT);
    return member->result.structure.sdef;
}
static inline TcEnumDef *tc_member_edef(TcMember *member) {
    assert(member->kind == TC_MEM_ENUM);
    return member->result.enumeration.edef;
}
static inline const TcEnumDef *tc_member_edef_const(const TcMember *member) {
    assert(member->kind == TC_MEM_ENUM);
    return member->result.enumeration.edef;
}
static inline const TcType *tc_member_type(const TcMember *member) {
    assert(member->kind != TC_MEM_IMPORT);
    if (member->kind == TC_MEM_STRUCT) {
        return member->result.structure.type;
    }
    if (member->kind == TC_MEM_ENUM) {
        return member->result.enumeration.type;
    }
    return member->result.value_type;
}
static inline void tc_member_set_type(TcMember *member, const TcType *type) {
    assert(member->kind != TC_MEM_STRUCT && member->kind != TC_MEM_ENUM &&
           member->kind != TC_MEM_IMPORT);
    member->result.value_type = type;
}

typedef struct {
    TcModuleInfo *info;
    TcAnalysis *analysis;
    uint32_t index;
    TcMember *members;
    size_t nmembers;
    TcNameIndex member_index;
    size_t *decl_to_member;
    TcMemberRetained *retained;
    size_t nretained;
    uint32_t *name_slots; /* retained index + 1; zero is empty */
    size_t name_cap;
    size_t name_count;
    TcMember *imports;
    size_t nimports;
    size_t *import_order;
    TcMemberRetained *retained_imports;
    size_t *retained_decl_to_member;
    uint32_t *parse_to_retained_func;
} TcModuleSem;

typedef struct {
    TcStructDef *def;
    uint32_t module;
    TcParseStruct *structure;
    int state; /* 0 unresolved, 1 resolving, 2 complete */
    uint64_t *paddings;
    TcNameIndex field_index;
} TcStructSlot;

typedef struct {
    TcEnumDef *def;
    TcParseEnum *enumeration;
} TcEnumSlot;

struct TcAnalysis {
    const TcAllocator *alloc;
    TcArena arena;
    TcArena sem_scratch;
    TcArena function_scratch;
    TcArena ct_arena;
    TcArena ir_builder;
    TcArena ir_arena;
    TcTypeTable *types;
    unsigned W;
    TcModuleGraph *graph;
    TcModuleSem *modules;
    size_t nmodules;
    TcStructSlot *structs;
    size_t nstructs;
    TcEnumSlot *enums;
    size_t nenums;
    size_t enum_base;
    TcDiagBuffer *diags;
    TcImplError impl;
    jmp_buf env;
    uint32_t next_site_id;
    int import_checked;
    TcAnalysisDiag result_diag;
    /* CT and IR stage state, owned by ct.c/irgen.c. */
    void *ct;
    TcIR *ir;
    TcPlatformProfile *profile; /* arena-owned copy bound to TcIR */
    int aot_mode;               /* frontend capability input for raw asm */
    int retained_published;
    int parse_released;
    int ct_released;
    uint32_t next_diag_unit;
    const char **freeze_file_keys;
    const char **freeze_file_values;
    size_t freeze_file_count;
    size_t freeze_file_cap;
};

/* --------------------------------------------------------------------- */
/* Read-only facts published by sem.c for the later frontend stages.      */
/* --------------------------------------------------------------------- */

TcMember *tc_sem_find_member(TcModuleSem *module, const char *name);
TcMember *tc_sem_find_member_in(TcAnalysis *an, uint32_t module,
                                const char *name);
TcMember *tc_sem_find_import_prefix(TcModuleSem *module, const char *base,
                                    const char *const *fields,
                                    size_t nfields, size_t *consumed);
TcMemberRetained *tc_sem_find_retained_import_prefix(
    TcModuleSem *module, const char *base, const char *const *fields,
    size_t nfields, size_t *consumed);
TcMemberRetained *tc_sem_find_retained_member(TcModuleSem *module,
                                              const char *name);
TcMemberRetained *tc_sem_find_retained_member_in(TcAnalysis *an,
                                                 uint32_t module,
                                                 const char *name);
TcMemberRetained *tc_sem_retained_value_member(TcAnalysis *an,
                                               uint32_t module,
                                               size_t decl_index);
TcMemberRetained *tc_sem_retained_func_member(TcAnalysis *an,
                                             uint32_t module,
                                             size_t parse_index);
int tc_sem_publish_retained(TcAnalysis *an);
void tc_sem_release_scratch(TcAnalysis *an);
const TcField *tc_sem_find_field(TcAnalysis *an, const TcStructDef *def,
                                 const char *name);
TcStructDef *tc_sem_struct_for_type(TcAnalysis *an, const TcType *type);
TcEnumDef *tc_sem_enum_for_type(TcAnalysis *an, const TcType *type);
const TcEnumDef *tc_sem_enum_for_type_const(const TcAnalysis *an,
                                            const TcType *type);
TcEnumDef *tc_sem_find_enum(TcAnalysis *an, uint32_t module, const char *name);
int tc_sem_resolve_enum_path(TcAnalysis *an, uint32_t module_index,
                             const TcParseValue *value, TcEnumDef **out_enum,
                             size_t *out_variant);
unsigned tc_sem_type_bits(const TcAnalysis *an, const TcType *type);
uint64_t tc_sem_type_size(TcAnalysis *an, const TcType *type, int *ok);

/* Resolve a const_expr value path to its const declaration plus the remaining
 * field names (standard §3.10/§4.10).  Returns 0 when the value is not a
 * const reference.  Name/visibility/forward-reference diagnostics are SEM's;
 * after a successful analysis this only identifies the target. */
int tc_sem_resolve_const_path(TcAnalysis *an, uint32_t module_index,
                               const TcParseValue *v,
                               TcMemberRetained **out_member,
                              uint32_t *out_module, const char ***out_fields,
                              size_t *out_nfields);
/* Resolve an opcode type argument after SEM.  NULL only on an internal
 * inconsistency (SEM already validated the argument). */
const TcType *tc_sem_resolve_type_arg(TcAnalysis *an, uint32_t module_index,
                                      const TcParseArg *arg);

/* Set the analysis result diagnostic.  Used by the CT stage (stage CT, no
 * related position).  `span->file` is copied into the analysis arena. */
void tc_sem_set_result_diag(TcAnalysis *an, TcDiagCode code, TcStage stage,
                            const TcSpan *span);

#endif /* TC_FRONTEND_SEM_INTERNAL_H */
