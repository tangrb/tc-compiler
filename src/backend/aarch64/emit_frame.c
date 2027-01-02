/* TC 0.0.46 aarch64 emitter support module: emit_frame.c. */
#include "backend/aarch64/emit_internal.h"

#include <stdarg.h>
#include <stdlib.h>
#include <string.h>

#include "base/checked.h"
#include "backend/common/asm_emit.h"
#include "backend/common/debug_emit.h"
#include "backend/common/frame_analysis.h"
#include "backend/common/intrinsic_bits.h"
#include "backend/common/opt_facts.h"
#include "backend/common/rt_abi.h"
#include "backend/common/rt_frame_table.h"
#include "diagnostic/diagnostic.h"
#include "frontend/perf_stats.h"
#include "ir/intrinsic.h"
#include "runtime/trap.h"

/* ------------------------------------------------------------------------- */
/* Frame layout.                                                             */
/* ------------------------------------------------------------------------- */

int a64_unit_returns_indirect(TcA64RetPlan *plan) {
    return plan->kind == TC_A64_RET_INDIRECT;
}

int a64_checked_add(TcA64Emitter *emitter, uint64_t left, uint64_t right,
                           uint64_t *out) {
    if (!tc_checked_add_u64(left, right, out)) {
        tc_a64_error(emitter, "frame size overflow");
        return 0;
    }
    return 1;
}

int a64_checked_align(TcA64Emitter *emitter, uint64_t value,
                             uint64_t alignment, uint64_t *out) {
    if (!tc_checked_align_up_u64(value, alignment, out)) {
        tc_a64_error(emitter, "frame size overflow");
        return 0;
    }
    return 1;
}

int a64_reserve(TcA64Emitter *emitter, uint64_t *cursor,
                       uint64_t alignment, uint64_t size,
                       uint64_t *out_offset) {
    uint64_t offset;
    if (!a64_checked_align(emitter, *cursor, alignment, &offset)) {
        return 0;
    }
    if (out_offset != NULL) {
        *out_offset = offset;
    }
    return a64_checked_add(emitter, offset, size, cursor);
}

int a64_build_layout(TcA64Emitter *emitter, const TcUnit *unit) {
    uint64_t cursor = 0;
    uint64_t frame_objects = 0;
    uint64_t asm_save_size = 0;
    size_t v;
    size_t b;
    size_t i;
    emitter->unit = unit;
    if (!tc_asm_unit_callee_saved_bytes(unit, &asm_save_size)) {
        tc_a64_internal_error(emitter, "invalid asm clobber state");
        return 0;
    }
    emitter->slot_count = unit->nvregs;
    emitter->slots = (TcA64Slot *)tc_allocator_calloc(emitter->alloc, unit->nvregs == 0 ? 1u : unit->nvregs,
                                         sizeof(TcA64Slot));
    if (emitter->slots == NULL) {
        tc_a64_oom(emitter, "out of memory while laying out %u vregs",
                     (unsigned)unit->nvregs);
        return 0;
    }
    emitter->frame_object_end = 0;
    emitter->unit_has_read = 0;
    for (b = 0; b < unit->nblocks; b++) {
        for (i = 0; i < unit->blocks[b].n; i++) {
            const TcInstr *instr = &unit->blocks[b].instrs[i];
            if (instr->op == TC_READ ||
                (instr->op == TC_INTRINSIC && instr->aux != NULL &&
                 instr->aux->kind == TC_INSTR_AUX_INTRINSIC &&
                 (instr->aux->u.intrinsic.id == TC_INTR_RT_IO_READ_INT ||
                  instr->aux->u.intrinsic.id == TC_INTR_RT_IO_READ_F32 ||
                  instr->aux->u.intrinsic.id == TC_INTR_RT_IO_READ_F64))) {
                emitter->unit_has_read = 1;
            }
        }
    }
    for (v = 0; v < unit->nvregs; v++) {
        const TcType *type = unit->vreg_types[v];
        uint32_t object_id = UINT32_MAX;
        int ok = 0;
        uint64_t size;
        if (type == NULL) {
            tc_a64_error(emitter, "vreg %u has no type", (unsigned)v);
            return 0;
        }
        if (unit->vreg_objects != NULL && v < unit->nvreg_objects) {
            object_id = unit->vreg_objects[v];
        }
        if (object_id != UINT32_MAX) {
            const TcObject *object;
            if (object_id >= emitter->ir->nobjects) {
                tc_a64_error(emitter, "vreg %u refers to invalid object %u",
                             (unsigned)v, (unsigned)object_id);
                return 0;
            }
            object = &emitter->ir->objects[object_id];
            if (object->region == TC_REG_STATIC) {
                emitter->slots[v].kind = TC_A64_SLOT_STATIC;
            } else if (object->region == TC_REG_FRAME) {
                uint64_t end;
                emitter->slots[v].kind = TC_A64_SLOT_FRAME;
                if (!a64_checked_add(emitter, object->offset, object->size,
                                     &end)) {
                    return 0;
                }
                if (end > emitter->frame_object_end) {
                    emitter->frame_object_end = end;
                }
                frame_objects++;
            } else {
                tc_a64_error(emitter,
                             "vreg %u has unsupported object region %d",
                             (unsigned)v, (int)object->region);
                return 0;
            }
            emitter->slots[v].offset = object->offset;
            emitter->slots[v].size = object->size;
            emitter->slots[v].type = type;
            continue;
        }
        size = tc_a64_type_size(emitter->ir, type, &ok);
        if (!ok || size == 0) {
            tc_a64_error(emitter, "vreg %u has an incomplete type",
                         (unsigned)v);
            return 0;
        }
        emitter->slots[v].kind = TC_A64_SLOT_TEMP;
        emitter->slots[v].size = size;
        emitter->slots[v].type = type;
    }
    if (!a64_checked_align(emitter, emitter->frame_object_end, 8u, &cursor)) {
        return 0;
    }
    for (v = 0; v < unit->nvregs; v++) {
        if (emitter->slots[v].kind != TC_A64_SLOT_TEMP) {
            continue;
        }
        if (!a64_reserve(emitter, &cursor, 8u, emitter->slots[v].size,
                         &emitter->slots[v].offset)) {
            return 0;
        }
    }
    if (!a64_reserve(emitter, &cursor, 8u, 16u, &emitter->scratch_offset)) {
        return 0;
    }
    emitter->scratch_buffer_size = 0;
    emitter->scratch_buffer_offset = 0;
    for (b = 0; b < unit->nblocks; b++) {
        for (i = 0; i < unit->blocks[b].n; i++) {
            const TcInstr *instr = &unit->blocks[b].instrs[i];
            uint64_t needed = 0;
            int ok = 0;
            if (instr->dst.kind != TC_OP_DISCARD) {
                continue;
            }
            if (instr->op == TC_LOAD || instr->op == TC_MAKE) {
                needed = tc_a64_type_size(emitter->ir, instr->type, &ok);
                if (!ok) {
                    needed = 0;
                }
            } else if (instr->op == TC_CALL ||
                       instr->op == TC_CALL_INDIRECT) {
                const TcType *ret = NULL;
                TcA64RetPlan ret_plan;
                if (instr->op == TC_CALL && instr->nargs >= 1 &&
                    instr->args[0].value.kind == TC_OP_FUNC &&
                    instr->args[0].value.func < emitter->ir->nfuncs) {
                    ret = emitter->ir->funcs[instr->args[0].value.func].sig.ret;
                } else if (instr->op == TC_CALL_INDIRECT &&
                           instr->nargs >= 1) {
                    const TcType *signature =
                        tc_a64_value_type(emitter, &instr->args[0].value);
                    if (signature != NULL && signature->tag == TC_TY_FNPTR) {
                        ret = signature->fnptr.ret;
                    }
                }
                tc_a64_plan_return(emitter, ret, &ret_plan);
                if (ret_plan.kind == TC_A64_RET_INDIRECT) {
                    needed = tc_a64_type_size(emitter->ir, ret, &ok);
                    if (!ok) {
                        needed = 0;
                    }
                }
            }
            if (needed > emitter->scratch_buffer_size) {
                emitter->scratch_buffer_size = needed;
            }
        }
    }
    if (emitter->scratch_buffer_size != 0) {
        if (!a64_reserve(emitter, &cursor, 8u,
                         emitter->scratch_buffer_size,
                         &emitter->scratch_buffer_offset)) {
            return 0;
        }
    }
    emitter->sret_offset = 0;
    {
        TcA64RetPlan ret;
        const TcType *ret_type = NULL;
        if (unit->func_id != TC_UNIT_TOP_LEVEL &&
            unit->func_id < emitter->ir->nfuncs) {
            ret_type = emitter->ir->funcs[unit->func_id].sig.ret;
        }
        tc_a64_plan_return(emitter, ret_type, &ret);
        if (a64_unit_returns_indirect(&ret)) {
            if (!a64_reserve(emitter, &cursor, 8u, 8u,
                             &emitter->sret_offset)) {
                return 0;
            }
        }
    }
    emitter->read_scratch_offset = 0;
    if (emitter->unit_has_read) {
        if (!a64_reserve(emitter, &cursor, 8u, 8u,
                         &emitter->read_scratch_offset)) {
            return 0;
        }
    }
    emitter->unit_has_float = 0;
    for (b = 0; b < unit->nblocks; b++) {
        for (i = 0; i < unit->blocks[b].n; i++) {
            const TcInstr *instr = &unit->blocks[b].instrs[i];
            if ((instr->type != NULL &&
                 (instr->type->tag == TC_TY_F32 || instr->type->tag == TC_TY_F64)) ||
                ((instr->op == TC_CAST || instr->op == TC_TRUNC ||
                  instr->op == TC_BITCAST) && instr->nargs != 0 &&
                 tc_a64_value_type(emitter, &instr->args[0].value) != NULL &&
                 (tc_a64_value_type(emitter, &instr->args[0].value)->tag == TC_TY_F32 ||
                  tc_a64_value_type(emitter, &instr->args[0].value)->tag == TC_TY_F64))) {
                emitter->unit_has_float = 1;
            }
        }
    }
    emitter->float_state_offset = 0;
    if (emitter->unit_has_float) {
        if (!a64_reserve(emitter, &cursor, 8u, 16u,
                         &emitter->float_state_offset)) {
            return 0;
        }
    }
    emitter->shadow_offset = 0;
    emitter->shadow_size = 0;
    if (emitter->profile->checked_build) {
        uint64_t shadow_bits;
        if (!a64_checked_add(emitter, emitter->frame_object_end, 7u,
                             &shadow_bits)) {
            return 0;
        }
        emitter->shadow_size = shadow_bits / 8u;
        if (emitter->shadow_size == 0) {
            emitter->shadow_size = 1;
        }
        if (!a64_reserve(emitter, &cursor, 8u, emitter->shadow_size,
                         &emitter->shadow_offset)) {
            return 0;
        }
    }
    emitter->frame_desc_count = 0;
    for (v = 0; v < unit->nvregs; v++) {
        if (unit->vreg_objects == NULL || v >= unit->nvreg_objects ||
            unit->vreg_objects[v] == UINT32_MAX) {
            continue;
        }
        if (emitter->slots[v].kind != TC_A64_SLOT_FRAME) {
            continue;
        }
        {
            size_t earlier;
            int duplicate = 0;
            for (earlier = 0; earlier < v; earlier++) {
                if (unit->vreg_objects != NULL &&
                    earlier < unit->nvreg_objects &&
                    unit->vreg_objects[earlier] == unit->vreg_objects[v]) {
                    duplicate = 1;
                    break;
                }
            }
            if (duplicate) {
                continue;
            }
        }
        {
            /* Count the base object and all field sub-objects. */
            const TcType *type = emitter->slots[v].type;
            size_t pending = 0;
            size_t count = 0;
            const TcType **stack = NULL;
            size_t capacity = 0;
            (void)frame_objects;
            if (type != NULL && type->tag == TC_TY_STRUCT) {
                if (pending + 1u > capacity) {
                    capacity = 8u;
                    stack = (const TcType **)tc_allocator_calloc(emitter->alloc, capacity,
                                                    sizeof(*stack));
                    if (stack == NULL) {
                        tc_a64_oom(emitter, "out of memory");
                        return 0;
                    }
                }
                stack[pending++] = type;
                count = 1;
                while (pending != 0) {
                    const TcType *current = stack[--pending];
                    const TcStructDef *def =
                        tc_a64_struct_def(emitter->ir, current);
                    size_t k;
                    if (def == NULL) {
                        emitter->alloc->free(emitter->alloc->ctx, stack);
                        tc_a64_error(emitter, "invalid struct type");
                        return 0;
                    }
                    for (k = 0; k < def->nfields; k++) {
                        const TcType *field = def->fields[k].type;
                        count++;
                        if (field->tag == TC_TY_STRUCT) {
                            if (pending == capacity) {
                                const TcType **grown;
                                capacity *= 2u;
                                grown = (const TcType **)emitter->alloc->realloc(emitter->alloc->ctx,
                                    stack, capacity * sizeof(*stack));
                                if (grown == NULL) {
                                    emitter->alloc->free(emitter->alloc->ctx, stack);
                                    tc_a64_oom(emitter, "out of memory");
                                    return 0;
                                }
                                stack = grown;
                            }
                            stack[pending++] = field;
                        }
                    }
                }
                emitter->alloc->free(emitter->alloc->ctx, stack);
            } else {
                count = 1;
            }
            emitter->frame_desc_count += count;
        }
    }
    {
        TcBeFrameFacts facts;
        tc_be_frame_analysis_unit(emitter->profile, emitter->ir, unit, &facts);
        emitter->registry_required = facts.registry_required;
        emitter->inline_registry = facts.registry_required;
        emitter->has_static_access = facts.static_base_required;
        emitter->machine_leaf = !facts.registry_required &&
            tc_be_unit_machine_leaf(emitter->profile, emitter->ir, unit);
        emitter->frame_pointer = 1;
        emitter->saved_mask = UINT64_C(1) << 19;
        if (facts.static_base_required) {
            emitter->saved_mask |= UINT64_C(1) << 20;
        }
    }
    emitter->max_outgoing = 0;
    for (b = 0; b < unit->nblocks; b++) {
        for (i = 0; i < unit->blocks[b].n; i++) {
            const TcInstr *instr = &unit->blocks[b].instrs[i];
            if (instr->op == TC_CALL || instr->op == TC_CALL_INDIRECT) {
                TcA64ArgPlan plan;
                const TcType **params = NULL;
                size_t nparams = 0;
                size_t k;
                if (instr->op == TC_CALL) {
                    if (instr->nargs < 1 ||
                        instr->args[0].value.kind != TC_OP_FUNC ||
                        instr->args[0].value.func >= emitter->ir->nfuncs) {
                        tc_a64_error(emitter, "invalid direct call target");
                        return 0;
                    }
                    nparams = emitter->ir->funcs[instr->args[0].value.func]
                                  .sig.nparams;
                    if (nparams != 0) {
                        params = (const TcType **)tc_allocator_calloc(emitter->alloc, nparams,
                                                         sizeof(*params));
                        if (params == NULL) {
                            tc_a64_oom(emitter, "out of memory");
                            return 0;
                        }
                    }
                    for (k = 0; k < nparams; k++) {
                        params[k] = emitter->ir->funcs[instr->args[0].value.func]
                                        .sig.params[k].type;
                    }
                } else if (instr->op == TC_CALL_INDIRECT &&
                           instr->nargs >= 1) {
                    const TcType *signature =
                        tc_a64_value_type(emitter, &instr->args[0].value);
                    if (signature != NULL && signature->tag == TC_TY_FNPTR) {
                        nparams = signature->fnptr.n;
                        if (nparams != 0) {
                            params = (const TcType **)tc_allocator_calloc(emitter->alloc,
                                nparams, sizeof(*params));
                            if (params == NULL) {
                                tc_a64_oom(emitter, "out of memory");
                                return 0;
                            }
                        }
                        for (k = 0; k < nparams; k++) {
                            params[k] = signature->fnptr.params[k];
                        }
                    }
                }
                if (params != NULL || nparams == 0) {
                    tc_a64_plan_arguments(emitter, params, nparams, &plan);
                    if (emitter->failed) {
                        emitter->alloc->free(emitter->alloc->ctx, params);
                        return 0;
                    }
                    if (plan.stack_bytes > emitter->max_outgoing) {
                        emitter->max_outgoing = plan.stack_bytes;
                    }
                    tc_a64_free_argument_plan(&plan);
                }
                emitter->alloc->free(emitter->alloc->ctx, params);
            }
        }
    }
    if (!a64_checked_align(emitter, cursor, 16u, &cursor)) {
        return 0;
    }
    {
        uint64_t stack_limit = emitter->profile->stack_size;
        uint64_t depth = emitter->profile->depth_D != 0
                             ? emitter->profile->depth_D
                             : 1u;
        uint64_t worst;
        uint64_t total;
        if (stack_limit == 0) {
            stack_limit = emitter->profile->region[TC_REG_FRAME].size;
        }
        if (!a64_checked_add(emitter, cursor, emitter->max_outgoing,
                             &worst) ||
            !a64_checked_add(emitter, worst, asm_save_size, &worst)) {
            return 0;
        }
        total = worst;
        if (worst == 0) {
            worst = 16;
        }
        if (worst > stack_limit || (depth + 1u) > UINT64_MAX / worst ||
            worst * (depth + 1u) > stack_limit) {
            tc_a64_error(emitter,
                         "frame size %llu cannot satisfy the profile stack "
                         "budget",
                         (unsigned long long)cursor);
            return 0;
        }
        emitter->frame_size = cursor;
        if (total > emitter->frame_max) {
            emitter->frame_max = total;
        }
    }
    return 1;
}

void a64_free_layout(TcA64Emitter *emitter) {
    emitter->alloc->free(emitter->alloc->ctx, emitter->slots);
    emitter->slots = NULL;
    emitter->slot_count = 0;
    emitter->unit = NULL;
}

/* ------------------------------------------------------------------------- */
/* Parameter setup.                                                          */
/* ------------------------------------------------------------------------- */

/* Store the low `remaining` bytes of a chunk register at [x19+offset]. */
void a64_emit_store_chunk(TcA64Emitter *emitter, uint64_t offset,
                             uint64_t remaining, unsigned reg) {
    if (remaining >= 8u) {
        tc_a64_store_bits(emitter, 19u, offset, 8u, reg);
        return;
    }
    tc_a64_write(emitter, "  mov x16, x%u\n", reg);
    if ((remaining & 4u) != 0) {
        tc_a64_store_bits(emitter, 19u, offset, 4u, 16u);
        tc_a64_write(emitter, "  lsr x16, x16, #32\n");
        offset += 4u;
    }
    if ((remaining & 2u) != 0) {
        tc_a64_store_bits(emitter, 19u, offset, 2u, 16u);
        tc_a64_write(emitter, "  lsr x16, x16, #16\n");
        offset += 2u;
    }
    if ((remaining & 1u) != 0) {
        tc_a64_store_bits(emitter, 19u, offset, 1u, 16u);
    }
}

void a64_emit_parameter_setup(TcA64Emitter *emitter, const TcFunc *func) {
    TcA64ArgPlan plan;
    const TcType **params = NULL;
    size_t nparams = func->sig.nparams;
    size_t i;
    if (nparams != 0) {
        params = (const TcType **)tc_allocator_calloc(emitter->alloc, nparams, sizeof(*params));
        if (params == NULL) {
            tc_a64_oom(emitter, "out of memory");
            return;
        }
        for (i = 0; i < nparams; i++) {
            params[i] = func->sig.params[i].type;
        }
    }
    tc_a64_plan_arguments(emitter, params, nparams, &plan);
    emitter->alloc->free(emitter->alloc->ctx, params);
    if (emitter->failed) {
        return;
    }
    for (i = 0; i < nparams; i++) {
        const TcType *type = func->sig.params[i].type;
        const TcA64ArgSlot *loc = &plan.slots[i];
        uint64_t slot_offset = emitter->slots[i].offset;
        int ok = 0;
        uint64_t size = tc_a64_type_size(emitter->ir, type, &ok);
        if (!ok) {
            tc_a64_error(emitter, "parameter %u has an incomplete type",
                         (unsigned)i);
            tc_a64_free_argument_plan(&plan);
            return;
        }
        if (loc->indirect) {
            if (loc->kind == TC_A64_LOC_XREG) {
                tc_a64_write(emitter, "  mov x17, x%u\n", loc->index);
            } else {
                tc_a64_add_constant(emitter, 17u, 29u,
                                    16u + loc->stack_offset);
                tc_a64_write(emitter, "  ldr x17, [x17]\n");
            }
            tc_a64_add_constant(emitter, 16u, 19u, slot_offset);
            tc_a64_copy_bytes(emitter, size);
            continue;
        }
        if (loc->kind == TC_A64_LOC_XREG) {
            if (type->tag == TC_TY_STRUCT) {
                uint64_t written = 0;
                unsigned chunk = loc->index;
                while (written < size) {
                    a64_emit_store_chunk(emitter, slot_offset + written,
                                     size - written, chunk);
                    written += 8u;
                    chunk++;
                }
            } else if (type->tag == TC_TY_BOOL) {
                tc_a64_write(emitter, "  cmp w%u, #0\n  cset w%u, ne\n",
                             loc->index, loc->index);
                tc_a64_store_bits(emitter, 19u, slot_offset, 1u, loc->index);
            } else {
                tc_a64_store_bits(emitter, 19u, slot_offset,
                                  (unsigned)(size), loc->index);
            }
        } else if (loc->kind == TC_A64_LOC_VREG) {
            if (loc->hfa) {
                unsigned k;
                unsigned elem = loc->hfa32 ? 4u : 8u;
                for (k = 0; k < loc->hfa_count; k++) {
                    if (loc->hfa32) {
                        tc_a64_write(emitter, "  fmov w16, s%u\n",
                                     loc->index + k);
                    } else {
                        tc_a64_write(emitter, "  fmov x16, d%u\n",
                                     loc->index + k);
                    }
                    tc_a64_store_bits(emitter, 19u,
                                      slot_offset + (uint64_t)k * elem, elem,
                                      16u);
                }
            } else {
                if (size == 4u) {
                    tc_a64_write(emitter, "  fmov w16, s%u\n", loc->index);
                } else {
                    tc_a64_write(emitter, "  fmov x16, d%u\n", loc->index);
                }
                tc_a64_store_bits(emitter, 19u, slot_offset, (unsigned)size,
                                  16u);
            }
        } else {
            tc_a64_add_constant(emitter, 17u, 29u, 16u + loc->stack_offset);
            tc_a64_add_constant(emitter, 16u, 19u, slot_offset);
            tc_a64_copy_bytes(emitter, size);
        }
    }
    tc_a64_free_argument_plan(&plan);
}
