/* TC 0.0.46 IR finalization support module: irgen_lower.c. */
#include "frontend/irgen_internal.h"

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


/* ------------------------------------------------------------------------- */
/* Unit lowering.                                                            */
/* ------------------------------------------------------------------------- */


const char *ir_label_key(const void *context, size_t index) {
    const UnitBuild *unit = (const UnitBuild *)context;
    return unit->labels[index];
}

static void ir_local_index_grow(UnitBuild *u) {
    size_t cap = u->local_index.cap == 0 ? 16u : u->local_index.cap * 2u;
    uint32_t *slots;
    size_t i;
#ifdef TC_FRONTEND_MEMORY_STATS
    size_t occupied = 0;
#endif
    if (cap < u->local_index.cap || cap > SIZE_MAX / sizeof(uint32_t)) {
        u->an->impl = TC_IMPL_INTERNAL;
        longjmp(u->an->env, 1);
    }
    slots = (uint32_t *)ir_alloc(u->an, cap * sizeof(uint32_t));
    tc_perf_stats_index_growth(TC_PERF_INDEX_SEM_LOCAL);
    tc_perf_stats_index_zero_slots(TC_PERF_INDEX_SEM_LOCAL, cap);
    tc_perf_stats_index_alloc(TC_PERF_INDEX_SEM_LOCAL,
                              cap * sizeof(uint32_t));
    for (i = 0; i < u->local_index.cap; i++) {
        uint32_t value = u->local_index.slots[i];
        if (value != 0u) {
            size_t slot;
            if ((size_t)value > u->nlocals) {
                u->an->impl = TC_IMPL_INTERNAL;
                longjmp(u->an->env, 1);
            }
#ifdef TC_FRONTEND_MEMORY_STATS
            occupied++;
#endif
            slot = (size_t)(tc_frontend_name_hash(u->locals[value - 1u].name) &
                            (cap - 1u));
            while (slots[slot] != 0u) {
                slot = (slot + 1u) & (cap - 1u);
            }
            slots[slot] = value;
        }
    }
    tc_perf_stats_index_rehash(TC_PERF_INDEX_SEM_LOCAL, occupied);
    u->local_index.slots = slots;
    u->local_index.cap = cap;
}

void ir_local_index_insert(UnitBuild *u, size_t index) {
    size_t slot;
    if (index >= UINT32_MAX) {
        u->an->impl = TC_IMPL_INTERNAL;
        longjmp(u->an->env, 1);
    }
    tc_perf_stats_index_insert(TC_PERF_INDEX_SEM_LOCAL);
    if (u->local_index.cap == 0u ||
        u->local_index.count + 1u >
            u->local_index.cap - u->local_index.cap / 4u) {
        ir_local_index_grow(u);
    }
    slot = (size_t)(tc_frontend_name_hash(u->locals[index].name) &
                    (u->local_index.cap - 1u));
    while (u->local_index.slots[slot] != 0u) {
        size_t prior = (size_t)u->local_index.slots[slot] - 1u;
        if (prior >= u->nlocals) {
            u->an->impl = TC_IMPL_INTERNAL;
            longjmp(u->an->env, 1);
        }
        if (strcmp(u->locals[prior].name, u->locals[index].name) == 0) {
            return;
        }
        slot = (slot + 1u) & (u->local_index.cap - 1u);
    }
    u->local_index.slots[slot] = (uint32_t)(index + 1u);
    u->local_index.count++;
}

uint32_t alloc_vreg(UnitBuild *u, const TcType *type, uint32_t object) {
    uint32_t id;
    if (u->nvregs == u->capvregs) {
        size_t cap = u->capvregs == 0 ? 16u : u->capvregs * 2u;
        u->vreg_types = (const TcType **)grow_array(
            u->an, u->vreg_types, u->nvregs, cap, sizeof(const TcType *));
        u->vreg_objects = (uint32_t *)grow_array(
            u->an, u->vreg_objects, u->nvregs, cap, sizeof(uint32_t));
        u->capvregs = cap;
    }
    id = (uint32_t)u->nvregs;
    u->vreg_types[u->nvregs] = type;
    u->vreg_objects[u->nvregs] = object;
    u->nvregs++;
    return id;
}

static size_t grow_capacity(TcAnalysis *an, size_t capacity,
                            size_t element_size) {
    size_t next = capacity == 0 ? 8u : capacity;
    if (capacity != 0) {
        if (capacity > SIZE_MAX / 2u) {
            an->impl = TC_IMPL_INTERNAL;
            longjmp(an->env, 1);
        }
        next = capacity * 2u;
    }
    if (next > SIZE_MAX / element_size) {
        an->impl = TC_IMPL_INTERNAL;
        longjmp(an->env, 1);
    }
    return next;
}

TcBlock *new_block(UnitBuild *u) {
    TcBlock *block;
    if (u->nblocks >= UINT32_MAX) {
        u->an->impl = TC_IMPL_INTERNAL;
        longjmp(u->an->env, 1);
    }
    if (u->nblocks == u->capblocks) {
        size_t cap = grow_capacity(u->an, u->capblocks, sizeof(TcBlock));
        TcBlock *fresh = (TcBlock *)ir_alloc(u->an, cap * sizeof(TcBlock));
        size_t *fresh_caps =
            (size_t *)ir_alloc(u->an, cap * sizeof(*fresh_caps));
        if (u->nblocks != 0) {
            memcpy(fresh, u->blocks, u->nblocks * sizeof(TcBlock));
            memcpy(fresh_caps, u->instr_caps,
                   u->nblocks * sizeof(*fresh_caps));
#ifdef TC_FRONTEND_MEMORY_STATS
            tc_mem_stats_copy(u->nblocks * sizeof(TcBlock));
            tc_mem_stats_copy(u->nblocks * sizeof(*fresh_caps));
#endif
        }
        u->blocks = fresh;
        u->instr_caps = fresh_caps;
        u->capblocks = cap;
        u->capinstr_slots = cap;
    }
    block = &u->blocks[u->nblocks];
    memset(block, 0, sizeof(*block));
    block->id = (uint32_t)u->nblocks;
    u->nblocks++;
    return block;
}

TcBlock *block_at(UnitBuild *u, uint32_t id) {
    if (id >= u->nblocks) {
        return NULL;
    }
    return &u->blocks[id];
}

void append_instr(UnitBuild *u, uint32_t block_id,
                         const TcInstr *instr) {
    TcBlock *block = block_at(u, block_id);
    size_t capacity = u->instr_caps[block_id];
    if (block->n >= UINT32_MAX) {
        u->an->impl = TC_IMPL_INTERNAL;
        longjmp(u->an->env, 1);
    }
    if (block->n == capacity) {
        size_t next = grow_capacity(u->an, capacity, sizeof(TcInstr));
        TcInstr *fresh =
            (TcInstr *)ir_alloc(u->an, next * sizeof(TcInstr));
        if (block->n != 0) {
            memcpy(fresh, block->instrs, block->n * sizeof(TcInstr));
#ifdef TC_FRONTEND_MEMORY_STATS
            tc_mem_stats_copy(block->n * sizeof(TcInstr));
#endif
        }
        block->instrs = fresh;
        u->instr_caps[block_id] = next;
    }
    block->instrs[block->n++] = *instr;
}

static int lower_resolve_field_path(UnitBuild *u, const TcType *base,
                                    const char **names, size_t nfields,
                                    uint32_t **out_fields,
                                    const TcType **out_type) {
    const TcType *cur = base;
    uint32_t *fields = (uint32_t *)ir_alloc(
        u->an, (nfields == 0 ? 1u : nfields) * sizeof(uint32_t));
    size_t i;
    for (i = 0; i < nfields; i++) {
        TcStructDef *def = tc_sem_struct_for_type(u->an, cur);
        const TcField *field;
        if (def == NULL) {
            return 0;
        }
        field = tc_sem_find_field(u->an, def, names[i]);
        if (field == NULL) {
            return 0;
        }
        fields[i] = (uint32_t)(field - def->fields);
        cur = field->type;
        if (cur == NULL) {
            return 0;
        }
    }
    if (out_fields != NULL) {
        *out_fields = fields;
    }
    if (out_type != NULL) {
        *out_type = cur;
    }
    return 1;
}

IrLocal *find_local(UnitBuild *u, const char *name, size_t stmt_index) {
    size_t slot;
    tc_perf_stats_lookup_call(TC_PERF_LOCAL);
    if (u->local_index.cap == 0u) {
        return NULL;
    }
    slot = (size_t)(tc_frontend_name_hash(name) & (u->local_index.cap - 1u));
    while (u->local_index.slots[slot] != 0u) {
        size_t index;
        IrLocal *local;
        tc_perf_stats_probe(TC_PERF_LOCAL);
        index = (size_t)u->local_index.slots[slot] - 1u;
        if (index >= u->nlocals) {
            u->an->impl = TC_IMPL_INTERNAL;
            longjmp(u->an->env, 1);
        }
        local = &u->locals[index];
        if (strcmp(local->name, name) == 0) {
            tc_perf_stats_comparison(TC_PERF_LOCAL);
            if (local->is_param || local->stmt_index < stmt_index) {
                return local;
            }
            return NULL;
        }
        tc_perf_stats_comparison(TC_PERF_LOCAL);
        slot = (slot + 1u) & (u->local_index.cap - 1u);
    }
    return NULL;
}

#ifdef TC_FRONTEND_MEMORY_STATS
static const char *ir_visibility_probe_key(const void *context, size_t index) {
    const UnitBuild *unit = (const UnitBuild *)context;
    return unit->locals[index].name;
}

int tc_irgen_probe_local_visibility(void) {
    TcArena arena;
    UnitBuild unit;
    IrLocal local;
    int ok = 1;
    memset(&unit, 0, sizeof(unit));
    memset(&local, 0, sizeof(local));
    local.name = "probe";
    local.stmt_index = 0u;
    unit.locals = &local;
    unit.nlocals = 1u;
    tc_arena_init(&arena, NULL);
    if (tc_name_index_reserve(&arena, TC_PERF_INDEX_SEM_LOCAL,
                              &unit.local_index, 1u) != 1 ||
        tc_name_index_insert(&arena, TC_PERF_INDEX_SEM_LOCAL,
                             &unit.local_index, ir_visibility_probe_key,
                             &unit, 1u, 0u) != 1) {
        ok = 0;
    } else {
        ok = find_local(&unit, "probe", 0u) == NULL &&
             find_local(&unit, "probe", 1u) == &local;
    }
    tc_arena_destroy(&arena);
    return ok;
}
#endif


/* Resolve a value name path to its final SEM identity.  Like SEM, a bare name
 * first resolves a function/program local; then Self./import members. */
int lower_resolve(UnitBuild *u, const TcParseValue *v, IrRef *out) {
    TcMemberRetained *member = NULL;
    uint32_t member_module = u->module;
    const char **fields = v->fields;
    size_t nfields = v->nfields;
    size_t consumed = 0;
    memset(out, 0, sizeof(*out));
    if (v->kind != TC_PVAL_NAME) {
        return 0;
    }
    if (strcmp(v->base, "Self") == 0) {
        if (nfields == 0) {
            return 0;
        }
        member = tc_sem_find_retained_member(&u->an->modules[member_module], fields[0]);
        consumed = 1;
    } else {
        TcMemberRetained *import = tc_sem_find_retained_import_prefix(
            &u->an->modules[u->module], v->base, fields, nfields, &consumed);
        if (import != NULL && consumed < nfields &&
            tc_member_retained_import_target(import) != TC_MODULE_NO_TARGET) {
            member_module = tc_member_retained_import_target(import);
            member = tc_sem_find_retained_member_in(u->an, member_module,
                                                    fields[consumed]);
            consumed++;
        }
    }
    if (member != NULL) {
        fields += consumed;
        nfields -= consumed;
        if (member->kind == TC_MEM_ENUM) {
            TcEnumDef *def = member->result.enumeration.edef;
            size_t i;
            if (nfields != 1u) {
                return 0;
            }
            for (i = 0; i < def->nvariants; i++) {
                if (strcmp(def->variants[i].name, fields[0]) == 0) {
                    out->kind = IR_REF_ENUM_VARIANT;
                    out->type = def->type;
                    out->bits = def->variants[i].bits;
                    return 1;
                }
            }
            return 0;
        }
        if (member->kind == TC_MEM_FUNC) {
            const TcParseFunc *func =
                &u->an->modules[member_module].info->parse->funcs[
                    member->parse_index];
            uint32_t id = func_id_for(u->b, member_module, func);
            if (id == UINT32_MAX) {
                return 0;
            }
            out->kind = IR_REF_FUNC;
            out->func = id;
            out->type = NULL;
            return 1;
        }
        if (member->kind == TC_MEM_CONST) {
            const TcCtValue *base = tc_ct_module_value_by_member(
                u->an, member_module, member);
            const TcCtValue *cur = base;
            size_t i;
            if (base == NULL) {
                return 0;
            }
            for (i = 0; i < nfields; i++) {
                TcStructDef *def;
                const TcField *field;
                size_t index;
                if (cur->kind != TC_CT_STRUCT) {
                    return 0;
                }
                def = tc_sem_struct_for_type(u->an, cur->type);
                if (def == NULL) {
                    return 0;
                }
                field = tc_sem_find_field(u->an, def, fields[i]);
                if (field == NULL) {
                    return 0;
                }
                index = (size_t)(field - def->fields);
                if (index >= cur->nfields || cur->fields[index] == NULL) {
                    return 0;
                }
                cur = cur->fields[index];
            }
            out->kind = IR_REF_CONST;
            out->type = cur->type;
            out->ct = cur;
            return 1;
        }
        if (member->kind == TC_MEM_STATIC) {
            uint32_t object = static_object_for(u->b, member_module,
                                                member->decl_index);
            uint32_t vreg;
            uint32_t *indices = NULL;
            const TcType *type = NULL;
            if (object == UINT32_MAX || tc_member_retained_type(member) == NULL) {
                return 0;
            }
            vreg = alloc_vreg(u, tc_member_retained_type(member), object);
            if (!lower_resolve_field_path(u, tc_member_retained_type(member), fields, nfields,
                                          &indices, &type)) {
                return 0;
            }
            out->kind = IR_REF_STATIC;
            out->base_vreg = vreg;
            out->fields = indices;
            out->nfields = nfields;
            out->type = type;
            return 1;
        }
        return 0;
    }
    {
        IrLocal *local = find_local(u, v->base, u->cur_stmt);
        uint32_t *indices = NULL;
        const TcType *type = NULL;
        if (local == NULL) {
            TcMemberRetained *member = tc_sem_find_retained_member_in(
                u->an, u->module, v->base);
            if (member != NULL && member->kind == TC_MEM_ENUM &&
                nfields == 1u) {
                TcEnumDef *def = member->result.enumeration.edef;
                size_t i;
                for (i = 0; i < def->nvariants; i++) {
                    if (strcmp(def->variants[i].name, fields[0]) == 0) {
                        out->kind = IR_REF_ENUM_VARIANT;
                        out->type = def->type;
                        out->bits = def->variants[i].bits;
                        return 1;
                    }
                }
            }
            return 0;
        }
        if (local->is_const) {
            const TcCtValue *base;
            const TcCtValue *cur;
            size_t i;
            base = tc_ct_local_value(u->an, u->module, u->func_member,
                                     local->stmt_index);
            if (base == NULL) {
                return 0;
            }
            cur = base;
            for (i = 0; i < nfields; i++) {
                TcStructDef *def;
                const TcField *field;
                size_t index;
                if (cur->kind != TC_CT_STRUCT) {
                    return 0;
                }
                def = tc_sem_struct_for_type(u->an, cur->type);
                if (def == NULL) {
                    return 0;
                }
                field = tc_sem_find_field(u->an, def, fields[i]);
                if (field == NULL) {
                    return 0;
                }
                index = (size_t)(field - def->fields);
                if (index >= cur->nfields || cur->fields[index] == NULL) {
                    return 0;
                }
                cur = cur->fields[index];
            }
            out->kind = IR_REF_LOCAL_CONST;
            out->type = cur->type;
            out->ct = cur;
            return 1;
        }
        if (!lower_resolve_field_path(u, local->type, fields, nfields,
                                      &indices, &type)) {
            return 0;
        }
        out->kind = IR_REF_LOCAL_VAR;
        out->base_vreg = local->vreg;
        out->fields = indices;
        out->nfields = nfields;
        out->type = type;
        return 1;
    }
    return 0;
}

uint64_t literal_bits(const TcParseValue *v, unsigned width) {
    uint64_t mask = width >= 64u ? ~(uint64_t)0
                                 : (UINT64_C(1) << width) - 1u;
    switch (v->kind) {
    case TC_PVAL_INT: {
        uint64_t bits = v->int_magnitude & mask;
        if (v->int_negative && bits != 0) {
            bits = (UINT64_C(0) - bits) & mask;
        }
        return bits;
    }
    case TC_PVAL_BOOL:
        return v->bool_value != 0 ? 1u : 0u;
    case TC_PVAL_FLOAT:
        return v->float_bits;
    case TC_PVAL_INF:
        if (width == 32) {
            return v->inf_negative ? UINT64_C(0xff800000)
                                   : UINT64_C(0x7f800000);
        }
        return v->inf_negative ? UINT64_C(0xfff0000000000000)
                               : UINT64_C(0x7ff0000000000000);
    case TC_PVAL_NAN:
        return width == 32 ? UINT64_C(0x7fc00000)
                           : UINT64_C(0x7ff8000000000000);
    case TC_PVAL_NULLPTR:
        return 0;
    default:
        return 0;
    }
}

uint64_t canonical_imm_bits(TcAnalysis *an, const TcType *type,
                                   uint64_t bits) {
    unsigned width = tc_sem_type_bits(an, type);
    if (width != 0u && width < 64u) {
        uint64_t mask = (UINT64_C(1) << width) - 1u;
        bits &= mask;
        if (tc_type_is_signed_integer(type) &&
            (bits & (UINT64_C(1) << (width - 1u))) != 0u) {
            bits |= ~mask;
        }
    }
    return bits;
}

static int emit_const_operand(UnitBuild *u, const TcCtValue *value,
                              TcSpan span, TcOperand *out) {
    if (value->kind == TC_CT_STRUCT) {
        uint32_t vreg = 0;
        if (!emit_const_make(u, value, span, &vreg)) {
            return 0;
        }
        memset(out, 0, sizeof(*out));
        out->kind = TC_OP_VREG;
        out->vreg = vreg;
        return 1;
    }
    memset(out, 0, sizeof(*out));
    out->kind = TC_OP_CONST;
    out->konst.bits = value->bits;
    out->konst.type = value->type;
    return 1;
}

int emit_const_make(UnitBuild *u, const TcCtValue *value, TcSpan span,
                           uint32_t *out_vreg) {
    TcStructDef *def = tc_sem_struct_for_type(u->an, value->type);
    TcInstr instr;
    TcArg *args;
    uint32_t vreg;
    size_t i;
    if (def == NULL || def->nfields != value->nfields || u->nblocks == 0) {
        return 0;
    }
    args = (TcArg *)ir_alloc(u->an, (def->nfields == 0 ? 1u : def->nfields) *
                                          sizeof(TcArg));
    memset(args, 0, (def->nfields == 0 ? 1u : def->nfields) * sizeof(TcArg));
    for (i = 0; i < def->nfields; i++) {
        const TcCtValue *field = value->fields[i];
        if (field == NULL) {
            return 0;
        }
        if (field->kind == TC_CT_STRUCT) {
            uint32_t nested = 0;
            if (!emit_const_make(u, field, span, &nested)) {
                return 0;
            }
            args[i].value.kind = TC_OP_VREG;
            args[i].value.vreg = nested;
        } else {
            args[i].value.kind = TC_OP_CONST;
            args[i].value.konst.bits = field->bits;
            args[i].value.konst.type = field->type;
        }
        args[i].name = NULL;
    }
    vreg = alloc_vreg(u, value->type, UINT32_MAX);
    memset(&instr, 0, sizeof(instr));
    instr.op = TC_MAKE;
    instr.mode = TC_STRICT;
    instr.type = value->type;
    instr.dst.kind = TC_OP_VREG;
    instr.dst.vreg = vreg;
    instr.args = args;
    instr.nargs = def->nfields;
    instr.span = span;
    append_instr(u, u->cur, &instr);
    *out_vreg = vreg;
    return 1;
}

int lower_operand(UnitBuild *u, const TcParseValue *v,
                         const TcType *expected, TcOperand *out) {
    unsigned width;
    if (v->kind != TC_PVAL_NAME) {
        width = tc_sem_type_bits(u->an, expected);
        memset(out, 0, sizeof(*out));
        out->kind = TC_OP_CONST;
        out->konst.bits = literal_bits(v, width);
        out->konst.type = expected;
        return 1;
    }
    {
        IrRef ref;
        if (!lower_resolve(u, v, &ref)) {
            return 0;
        }
        if (ref.kind == IR_REF_ENUM_VARIANT) {
            memset(out, 0, sizeof(*out));
            out->kind = TC_OP_CONST;
            out->konst.bits = ref.bits;
            out->konst.type = ref.type;
            return 1;
        }
        if (ref.kind == IR_REF_LOCAL_CONST || ref.kind == IR_REF_CONST) {
            return emit_const_operand(u, ref.ct, v->span, out);
        }
        if (ref.kind == IR_REF_FUNC) {
            return 0;
        }
        memset(out, 0, sizeof(*out));
        if (ref.nfields == 0) {
            out->kind = TC_OP_VREG;
            out->vreg = ref.base_vreg;
        } else {
            out->kind = TC_OP_FIELD;
            out->field.base = ref.base_vreg;
            out->field.fields = ref.fields;
            out->field.nfields = ref.nfields;
        }
        return 1;
    }
}

int lower_target(UnitBuild *u, const TcParseInstr *instr,
                        TcOperand *out) {
    TcParseValue value;
    IrRef ref;
    memset(out, 0, sizeof(*out));
    if (instr->dst_discard || instr->dst_base == NULL) {
        out->kind = TC_OP_DISCARD;
        return 1;
    }
    memset(&value, 0, sizeof(value));
    value.kind = TC_PVAL_NAME;
    value.base = instr->dst_base;
    value.base_span = instr->dst_base_span;
    value.fields = instr->dst_fields;
    value.field_spans = instr->dst_field_spans;
    value.nfields = instr->dst_nfields;
    if (!lower_resolve(u, &value, &ref)) {
        return 0;
    }
    if (ref.kind == IR_REF_LOCAL_VAR || ref.kind == IR_REF_STATIC) {
        if (ref.nfields == 0) {
            out->kind = TC_OP_VREG;
            out->vreg = ref.base_vreg;
        } else {
            out->kind = TC_OP_FIELD;
            out->field.base = ref.base_vreg;
            out->field.fields = ref.fields;
            out->field.nfields = ref.nfields;
        }
        return 1;
    }
    return 0;
}

int label_index_of(UnitBuild *u, const char *name) {
    size_t index = 0;
    int found = tc_name_index_find_counted(
        TC_PERF_LABEL, &u->label_index, ir_label_key, u, u->nlabels, name,
        &index);
    if (found < 0) {
        u->an->impl = TC_IMPL_INTERNAL;
        longjmp(u->an->env, 1);
    }
    if (!found) {
        return -1;
    }
    if (index > (size_t)INT_MAX) {
        u->an->impl = TC_IMPL_INTERNAL;
        longjmp(u->an->env, 1);
    }
    return (int)index;
}

int lower_label_operand(UnitBuild *u, const TcParseValue *v,
                               TcOperand *out) {
    int index;
    if (v->kind != TC_PVAL_NAME || v->nfields != 0) {
        return 0;
    }
    index = label_index_of(u, v->base);
    if (index < 0) {
        return 0;
    }
    memset(out, 0, sizeof(*out));
    out->kind = TC_OP_LABEL;
    out->label = (uint32_t)index;
    return 1;
}

int lower_function_operand(UnitBuild *u, const TcParseValue *v,
                                  TcOperand *out) {
    IrRef ref;
    if (!lower_resolve(u, v, &ref) || ref.kind != IR_REF_FUNC) {
        return 0;
    }
    memset(out, 0, sizeof(*out));
    out->kind = TC_OP_FUNC;
    out->func = ref.func;
    return 1;
}

const TcType *fnptr_type_of(UnitBuild *u, uint32_t func_id) {
    const TcFunc *func = &u->ir->funcs[func_id];
    const TcType **params;
    size_t i;
    params = (const TcType **)ir_alloc(
        u->an, (func->sig.nparams == 0 ? 1u : func->sig.nparams) *
                    sizeof(const TcType *));
    for (i = 0; i < func->sig.nparams; i++) {
        params[i] = func->sig.params[i].type;
        if (params[i] == NULL) {
            return NULL;
        }
    }
    return tc_type_fnptr_find(u->an->types, func->sig.ret, params,
                              func->sig.nparams);
}

int lower_value_type(UnitBuild *u, const TcParseValue *v,
                            const TcType **out) {
    IrRef ref;
    if (v->kind != TC_PVAL_NAME) {
        return 0;
    }
    if (!lower_resolve(u, v, &ref)) {
        return 0;
    }
    if (ref.kind == IR_REF_FUNC) {
        return 0;
    }
    *out = ref.type;
    return 1;
}
