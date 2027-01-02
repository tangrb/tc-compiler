/* TC 0.0.46 riscv32 emitter support module: emit_frame.c. */
#include "backend/riscv32/emit_internal.h"

#include <stdarg.h>
#include <stdlib.h>
#include <string.h>

#include "base/checked.h"
#include "backend/common/asm_emit.h"
#include "backend/common/debug_emit.h"
#include "backend/common/frame_analysis.h"
#include "backend/common/intrinsic_bits.h"
#include "backend/common/opt_facts.h"
#include "backend/common/rt_frame_table.h"
#include "diagnostic/diagnostic.h"
#include "frontend/perf_stats.h"
#include "ir/intrinsic.h"
#include "runtime/trap.h"

/* ------------------------------------------------------------------------- */
/* Frame layout.                                                             */
/* ------------------------------------------------------------------------- */

const TcType *riscv32_value_type(TcRiscv32Emitter *emitter,
                                const TcOperand *operand) {
    return tc_riscv32_value_type(emitter, operand);
}

void tc_riscv32_function_signature(TcRiscv32Emitter *emitter,
                                   const TcInstr *instr,
                                   const TcType ***out_params,
                                   size_t *out_count,
                                   const TcType **out_ret) {
    *out_params = NULL;
    *out_count = 0;
    *out_ret = NULL;
    if (instr->op == TC_CALL) {
        uint32_t func_id;
        const TcFunc *callee;
        size_t i;
        if (instr->nargs < 1 || instr->args[0].value.kind != TC_OP_FUNC) {
            tc_riscv32_error(emitter,
                             "direct call without a function operand");
            return;
        }
        func_id = instr->args[0].value.func;
        if (func_id >= emitter->ir->nfuncs) {
            tc_riscv32_error(emitter, "direct call to an invalid function");
            return;
        }
        callee = &emitter->ir->funcs[func_id];
        *out_count = callee->sig.nparams;
        *out_ret = callee->sig.ret;
        if (*out_count != 0) {
            const TcType **params =
                (const TcType **)tc_allocator_calloc(emitter->alloc, *out_count, sizeof(**out_params));
            if (params == NULL) {
                tc_riscv32_oom(emitter, "out of memory");
                return;
            }
            for (i = 0; i < *out_count; i++) {
                params[i] = callee->sig.params[i].type;
            }
            *out_params = params;
        }
        return;
    }
    if (instr->op == TC_CALL_INDIRECT) {
        const TcType *signature;
        size_t i;
        if (instr->nargs < 1) {
            tc_riscv32_error(emitter,
                             "call_indirect without a function pointer");
            return;
        }
        signature = riscv32_value_type(emitter, &instr->args[0].value);
        if (signature == NULL || signature->tag != TC_TY_FNPTR) {
            tc_riscv32_error(emitter,
                             "call_indirect without a function pointer type");
            return;
        }
        *out_count = signature->fnptr.n;
        *out_ret = signature->fnptr.ret;
        if (*out_count != 0) {
            const TcType **params =
                (const TcType **)tc_allocator_calloc(emitter->alloc, *out_count, sizeof(**out_params));
            if (params == NULL) {
                tc_riscv32_oom(emitter, "out of memory");
                return;
            }
            for (i = 0; i < *out_count; i++) {
                params[i] = signature->fnptr.params[i];
            }
            *out_params = params;
        }
        return;
    }
    tc_riscv32_error(emitter, "instruction is not a call");
}

int riscv32_checked_add(TcRiscv32Emitter *emitter, uint64_t left,
                               uint64_t right, uint64_t *out) {
    if (!tc_checked_add_u64(left, right, out)) {
        tc_riscv32_error(emitter, "frame size overflow");
        return 0;
    }
    return 1;
}

int riscv32_checked_align(TcRiscv32Emitter *emitter, uint64_t value,
                                 uint64_t alignment, uint64_t *out) {
    if (!tc_checked_align_up_u64(value, alignment, out)) {
        tc_riscv32_error(emitter, "frame size overflow");
        return 0;
    }
    return 1;
}

int riscv32_reserve(TcRiscv32Emitter *emitter, uint64_t *cursor,
                           uint64_t alignment, uint64_t size,
                           uint64_t *out_offset) {
    uint64_t offset;
    if (!riscv32_checked_align(emitter, *cursor, alignment, &offset)) {
        return 0;
    }
    if (out_offset != NULL) {
        *out_offset = offset;
    }
    return riscv32_checked_add(emitter, offset, size, cursor);
}

/* Total bytes of by-reference composite arguments for one call. */
uint64_t riscv32_call_ref_copy_size(TcRiscv32Emitter *emitter,
                                   const TcType **params, size_t count) {
    uint64_t total = 0;
    size_t i;
    for (i = 0; i < count; ++i) {
        int ok = 0;
        uint64_t size;
        uint64_t offset;
        uint64_t rounded;
        if (params[i] == NULL || params[i]->tag != TC_TY_STRUCT) {
            continue;
        }
        size = tc_riscv32_type_size(emitter->ir, params[i], &ok);
        if (ok && size > 8u) {
            if (!riscv32_checked_align(emitter, total, 8u, &offset) ||
                !riscv32_checked_align(emitter, size, 8u, &rounded) ||
                !riscv32_checked_add(emitter, offset, rounded, &total)) {
                return 0;
            }
        }
    }
    return total;
}

int riscv32_build_layout(TcRiscv32Emitter *emitter, const TcUnit *unit) {
    uint64_t cursor = 0;
    uint64_t asm_save_size = 0;
    size_t v;
    size_t b;
    size_t i;
    emitter->unit = unit;
    if (!tc_asm_unit_callee_saved_bytes(unit, &asm_save_size)) {
        tc_riscv32_internal_error(emitter, "invalid asm clobber state");
        return 0;
    }
    emitter->slot_count = unit->nvregs;
    emitter->slots = (TcRiscv32Slot *)tc_allocator_calloc(emitter->alloc,
        unit->nvregs == 0 ? 1u : unit->nvregs, sizeof(TcRiscv32Slot));
    if (emitter->slots == NULL) {
        tc_riscv32_oom(emitter,
                       "out of memory while laying out %u vregs",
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
            tc_riscv32_error(emitter, "vreg %u has no type", (unsigned)v);
            return 0;
        }
        if (unit->vreg_objects != NULL && v < unit->nvreg_objects) {
            object_id = unit->vreg_objects[v];
        }
        if (object_id != UINT32_MAX) {
            const TcObject *object;
            if (object_id >= emitter->ir->nobjects) {
                tc_riscv32_error(emitter,
                                 "vreg %u refers to invalid object %u",
                                 (unsigned)v, (unsigned)object_id);
                return 0;
            }
            object = &emitter->ir->objects[object_id];
            if (object->region == TC_REG_STATIC) {
                emitter->slots[v].kind = TC_RISCV32_SLOT_STATIC;
            } else if (object->region == TC_REG_FRAME) {
                uint64_t end;
                emitter->slots[v].kind = TC_RISCV32_SLOT_FRAME;
                if (!riscv32_checked_add(emitter, object->offset,
                                          object->size, &end)) {
                    return 0;
                }
                if (end > emitter->frame_object_end) {
                    emitter->frame_object_end = end;
                }
            } else {
                tc_riscv32_error(emitter,
                                 "vreg %u has unsupported object region %d",
                                 (unsigned)v, (int)object->region);
                return 0;
            }
            emitter->slots[v].offset = object->offset;
            emitter->slots[v].size = object->size;
            emitter->slots[v].type = type;
            continue;
        }
        size = tc_riscv32_type_size(emitter->ir, type, &ok);
        if (!ok || size == 0) {
            tc_riscv32_error(emitter, "vreg %u has an incomplete type",
                             (unsigned)v);
            return 0;
        }
        emitter->slots[v].kind = TC_RISCV32_SLOT_TEMP;
        emitter->slots[v].size = size;
        emitter->slots[v].type = type;
    }
    if (!riscv32_checked_align(emitter, emitter->frame_object_end, 8u,
                               &cursor)) {
        return 0;
    }
    for (v = 0; v < unit->nvregs; v++) {
        if (emitter->slots[v].kind != TC_RISCV32_SLOT_TEMP) {
            continue;
        }
        if (!riscv32_reserve(emitter, &cursor, 8u, emitter->slots[v].size,
                             &emitter->slots[v].offset)) {
            return 0;
        }
    }
    if (!riscv32_reserve(emitter, &cursor, 8u, 8u,
                         &emitter->scratch_offset)) {
        return 0;
    }
    emitter->scratch_buffer_size = 0;
    emitter->scratch_buffer_offset = 0;
    emitter->call_area_size = 0;
    for (b = 0; b < unit->nblocks; b++) {
        for (i = 0; i < unit->blocks[b].n; i++) {
            const TcInstr *instr = &unit->blocks[b].instrs[i];
            uint64_t needed = 0;
            int ok = 0;
            if (instr->dst.kind == TC_OP_DISCARD) {
                /* Every discarded result is written to a reserved slot so it
                 * can never alias a live object. */
                needed = 8u;
                if (instr->op == TC_LOAD || instr->op == TC_MAKE ||
                    instr->op == TC_COPY) {
                    uint64_t size =
                        tc_riscv32_type_size(emitter->ir, instr->type, &ok);
                    if (ok && size > needed) {
                        needed = size;
                    }
                } else if (instr->op == TC_CALL ||
                           instr->op == TC_CALL_INDIRECT) {
                    const TcType **params = NULL;
                    size_t nparams = 0;
                    const TcType *ret = NULL;
                    TcRiscv32RetPlan ret_plan;
                    tc_riscv32_function_signature(emitter, instr, &params,
                                                  &nparams, &ret);
                    emitter->alloc->free(emitter->alloc->ctx, params);
                    if (emitter->failed) {
                        return 0;
                    }
                    tc_riscv32_plan_return(emitter, ret, &ret_plan);
                    if (ret_plan.kind == TC_RISCV32_RET_INDIRECT) {
                        uint64_t size = tc_riscv32_type_size(
                            emitter->ir, ret, &ok);
                        if (ok && size > needed) {
                            needed = size;
                        }
                    }
                }
            }
            if (needed > emitter->scratch_buffer_size) {
                emitter->scratch_buffer_size = needed;
            }
        }
    }
    if (emitter->scratch_buffer_size != 0) {
        if (!riscv32_reserve(emitter, &cursor, 8u,
                             emitter->scratch_buffer_size,
                             &emitter->scratch_buffer_offset)) {
            return 0;
        }
    }
    emitter->call_area_offset = 0;
    for (b = 0; b < unit->nblocks; b++) {
        for (i = 0; i < unit->blocks[b].n; i++) {
            const TcInstr *instr = &unit->blocks[b].instrs[i];
            uint64_t needed;
            if (instr->op != TC_CALL && instr->op != TC_CALL_INDIRECT) {
                continue;
            }
            {
                const TcType **params = NULL;
                size_t nparams = 0;
                const TcType *ret = NULL;
                tc_riscv32_function_signature(emitter, instr, &params,
                                              &nparams, &ret);
                if (emitter->failed) {
                    emitter->alloc->free(emitter->alloc->ctx, params);
                    return 0;
                }
                needed = riscv32_call_ref_copy_size(emitter, params, nparams);
                emitter->alloc->free(emitter->alloc->ctx, params);
                if (emitter->failed) {
                    return 0;
                }
            }
            if (needed > emitter->call_area_size) {
                emitter->call_area_size = needed;
            }
        }
    }
    if (emitter->call_area_size != 0) {
        if (!riscv32_reserve(emitter, &cursor, 8u, emitter->call_area_size,
                             &emitter->call_area_offset)) {
            return 0;
        }
    }
    emitter->sret_offset = 0;
    {
        TcRiscv32RetPlan ret;
        const TcType *ret_type = NULL;
        if (unit->func_id != TC_UNIT_TOP_LEVEL &&
            unit->func_id < emitter->ir->nfuncs) {
            ret_type = emitter->ir->funcs[unit->func_id].sig.ret;
        }
        tc_riscv32_plan_return(emitter, ret_type, &ret);
        if (ret.kind == TC_RISCV32_RET_INDIRECT) {
            if (!riscv32_reserve(emitter, &cursor, 4u, 4u,
                                 &emitter->sret_offset)) {
                return 0;
            }
        }
    }
    emitter->read_scratch_offset = 0;
    if (emitter->unit_has_read) {
        if (!riscv32_reserve(emitter, &cursor, 8u, 8u,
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
                 tc_riscv32_value_type(emitter, &instr->args[0].value) != NULL &&
                 (tc_riscv32_value_type(emitter, &instr->args[0].value)->tag == TC_TY_F32 ||
                  tc_riscv32_value_type(emitter, &instr->args[0].value)->tag == TC_TY_F64))) {
                emitter->unit_has_float = 1;
            }
        }
    }
    emitter->float_state_offset = 0;
    if (emitter->unit_has_float) {
        if (!riscv32_reserve(emitter, &cursor, 4u, 8u,
                             &emitter->float_state_offset)) {
            return 0;
        }
    }
    emitter->shadow_offset = 0;
    emitter->shadow_size = 0;
    if (emitter->profile->checked_build) {
        uint64_t shadow_bits;
        if (!riscv32_checked_add(emitter, emitter->frame_object_end, 7u,
                                 &shadow_bits)) {
            return 0;
        }
        emitter->shadow_size = shadow_bits / 8u;
        if (emitter->shadow_size == 0) {
            emitter->shadow_size = 1;
        }
        if (!riscv32_reserve(emitter, &cursor, 8u, emitter->shadow_size,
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
        if (emitter->slots[v].kind != TC_RISCV32_SLOT_FRAME) {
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
            const TcType *type = emitter->slots[v].type;
            size_t pending = 0;
            size_t count = 0;
            const TcType **stack = NULL;
            size_t capacity = 0;
            if (type != NULL && type->tag == TC_TY_STRUCT) {
                if (pending + 1u > capacity) {
                    capacity = 8u;
                    stack = (const TcType **)tc_allocator_calloc(emitter->alloc, capacity,
                                                    sizeof(*stack));
                    if (stack == NULL) {
                        tc_riscv32_oom(emitter, "out of memory");
                        return 0;
                    }
                }
                stack[pending++] = type;
                count = 1;
                while (pending != 0) {
                    const TcType *current = stack[--pending];
                    const TcStructDef *def =
                        tc_riscv32_struct_def(emitter->ir, current);
                    size_t k;
                    if (def == NULL) {
                        emitter->alloc->free(emitter->alloc->ctx, stack);
                        tc_riscv32_error(emitter, "invalid struct type");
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
                                    tc_riscv32_oom(emitter, "out of memory");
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
        emitter->saved_mask = UINT64_C(1) << 8;
        if (facts.static_base_required) {
            emitter->saved_mask |= UINT64_C(1) << 9;
        }
    }
    emitter->outgoing_size = emitter->machine_leaf ? 0u : 16u;
    for (b = 0; b < unit->nblocks; b++) {
        for (i = 0; i < unit->blocks[b].n; i++) {
            const TcInstr *instr = &unit->blocks[b].instrs[i];
            if (instr->op != TC_CALL && instr->op != TC_CALL_INDIRECT) {
                continue;
            }
            {
                const TcType **params = NULL;
                size_t nparams = 0;
                const TcType *ret = NULL;
                TcRiscv32ArgPlan plan;
                TcRiscv32RetPlan ret_plan;
                tc_riscv32_function_signature(emitter, instr, &params,
                                              &nparams, &ret);
                if (emitter->failed) {
                    emitter->alloc->free(emitter->alloc->ctx, params);
                    return 0;
                }
                tc_riscv32_plan_return(emitter, ret, &ret_plan);
                tc_riscv32_plan_arguments(
                    emitter, params, nparams,
                    ret_plan.kind == TC_RISCV32_RET_INDIRECT ? 1 : 0, &plan);
                emitter->alloc->free(emitter->alloc->ctx, params);
                if (emitter->failed) {
                    tc_riscv32_free_argument_plan(&plan);
                    return 0;
                }
                if (plan.outgoing_size > emitter->outgoing_size) {
                    emitter->outgoing_size = plan.outgoing_size;
                }
                tc_riscv32_free_argument_plan(&plan);
            }
        }
    }
    if (!riscv32_checked_align(emitter, emitter->outgoing_size, 16u,
                               &emitter->outgoing_size) ||
        !riscv32_checked_align(emitter, cursor, 8u, &cursor)) {
        return 0;
    }
    emitter->frame_size = cursor;
    {
        uint64_t total;
        if (!riscv32_checked_add(emitter, TC_RISCV32_SAVED_AREA,
                                 emitter->frame_size, &total) ||
            !riscv32_checked_add(emitter, total, emitter->outgoing_size,
                                 &total) ||
            !riscv32_checked_align(emitter, total, 16u,
                                   &emitter->frame_total)) {
            return 0;
        }
    }
    if (emitter->frame_total <
        emitter->outgoing_size + TC_RISCV32_SAVED_AREA) {
        tc_riscv32_error(emitter, "frame size overflow");
        return 0;
    }
    emitter->incoming_stack_offset =
        emitter->frame_total - emitter->outgoing_size -
        TC_RISCV32_SAVED_AREA;
    {
        uint64_t stack_limit = emitter->profile->stack_size;
        uint64_t depth = emitter->profile->depth_D != 0
                             ? emitter->profile->depth_D
                             : 1u;
        uint64_t worst;
        if (!riscv32_checked_add(emitter, emitter->frame_total, asm_save_size,
                                 &worst)) {
            return 0;
        }
        if (worst > emitter->frame_max) {
            emitter->frame_max = worst;
        }
        if (stack_limit == 0) {
            stack_limit = emitter->profile->region[TC_REG_FRAME].size;
        }
        if (worst == 0) {
            worst = 16;
        }
        if (worst > stack_limit || (depth + 1u) > UINT64_MAX / worst ||
            worst * (depth + 1u) > stack_limit) {
            tc_riscv32_error(
                emitter,
                "frame size %llu cannot satisfy the profile stack budget",
                (unsigned long long)emitter->frame_total);
            return 0;
        }
    }
    return 1;
}

void riscv32_free_layout(TcRiscv32Emitter *emitter) {
    emitter->alloc->free(emitter->alloc->ctx, emitter->slots);
    emitter->slots = NULL;
    emitter->slot_count = 0;
    emitter->unit = NULL;
}
