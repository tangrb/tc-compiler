/* TC 0.0.46 arm32 emitter support module: emit_frame.c. */
#include "backend/arm32/emit_internal.h"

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

/* Frame layout.                                                             */
/* ------------------------------------------------------------------------- */

const TcType *arm32_value_type(TcArm32Emitter *emitter,
                                const TcOperand *operand) {
    return tc_arm32_value_type(emitter, operand);
}

void tc_arm32_function_signature(TcArm32Emitter *emitter,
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
            tc_arm32_error(emitter, "direct call without a function operand");
            return;
        }
        func_id = instr->args[0].value.func;
        if (func_id >= emitter->ir->nfuncs) {
            tc_arm32_error(emitter, "direct call to an invalid function");
            return;
        }
        callee = &emitter->ir->funcs[func_id];
        *out_count = callee->sig.nparams;
        *out_ret = callee->sig.ret;
        if (*out_count != 0) {
            const TcType **params =
                (const TcType **)tc_allocator_calloc(emitter->alloc, *out_count, sizeof(**out_params));
            if (params == NULL) {
                tc_arm32_oom(emitter, "out of memory");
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
            tc_arm32_error(emitter, "call_indirect without a function pointer");
            return;
        }
        signature = arm32_value_type(emitter, &instr->args[0].value);
        if (signature == NULL || signature->tag != TC_TY_FNPTR) {
            tc_arm32_error(emitter,
                           "call_indirect without a function pointer type");
            return;
        }
        *out_count = signature->fnptr.n;
        *out_ret = signature->fnptr.ret;
        if (*out_count != 0) {
            const TcType **params =
                (const TcType **)tc_allocator_calloc(emitter->alloc, *out_count, sizeof(**out_params));
            if (params == NULL) {
                tc_arm32_oom(emitter, "out of memory");
                return;
            }
            for (i = 0; i < *out_count; i++) {
                params[i] = signature->fnptr.params[i];
            }
            *out_params = params;
        }
        return;
    }
    tc_arm32_error(emitter, "instruction is not a call");
}

uint64_t arm32_unit_saved_mask(TcArm32Emitter *emitter,
                                      const TcUnit *unit) {
    const TcFunc *func = unit->func_id < emitter->ir->nfuncs
                             ? &emitter->ir->funcs[unit->func_id]
                             : NULL;
    uint64_t mask = UINT64_C(1) << 9;
    unsigned parameter_words = 0;
    size_t b;
    size_t i;
    if (emitter->has_static_access) {
        mask |= UINT64_C(1) << 10;
    }
    if (emitter->registry_required) {
        mask |= (UINT64_C(1) << 4) | (UINT64_C(1) << 5) |
                (UINT64_C(1) << 6) | (UINT64_C(1) << 7);
    }
    if (func != NULL) {
        for (i = 0; i < func->sig.nparams; i++) {
            const TcType *type = func->sig.params[i].type;
            if (type->tag == TC_TY_STRUCT) {
                parameter_words = 5u;
                break;
            }
            parameter_words += tc_arm32_type_width(type) > 32u ? 2u : 1u;
        }
        if (parameter_words > 4u) {
            mask |= (UINT64_C(1) << 7) | (UINT64_C(1) << 8) |
                    (UINT64_C(1) << 11);
        }
        if (func->sig.ret != NULL && func->sig.ret->tag == TC_TY_STRUCT) {
            mask |= UINT64_C(1) << 8;
        }
    }
    for (b = 0; b < unit->nblocks; b++) {
        const TcBlock *block = &unit->blocks[b];
        for (i = 0; i < block->n; i++) {
            const TcInstr *instr = &block->instrs[i];
            switch (instr->op) {
            case TC_ADD:
            case TC_SUB:
            case TC_MUL:
            case TC_DIV:
            case TC_MOD:
            case TC_SHL:
            case TC_SHR:
            case TC_AND:
            case TC_OR:
            case TC_XOR:
            case TC_NOT:
            case TC_EQ:
            case TC_NE:
            case TC_LT:
            case TC_LE:
            case TC_GT:
            case TC_GE:
                mask |= (UINT64_C(1) << 7) | (UINT64_C(1) << 8);
                if (instr->type != NULL && instr->type->tag == TC_TY_F32) {
                    if (instr->op == TC_EQ || instr->op == TC_NE ||
                        instr->op == TC_LT || instr->op == TC_LE ||
                        instr->op == TC_GT || instr->op == TC_GE) {
                        mask |= (UINT64_C(1) << 4) | (UINT64_C(1) << 5) |
                                (UINT64_C(1) << 11);
                    } else if (instr->op == TC_ADD || instr->op == TC_SUB ||
                               instr->op == TC_MUL || instr->op == TC_DIV) {
                        mask |= (UINT64_C(1) << 4) | (UINT64_C(1) << 5) |
                                (UINT64_C(1) << 6);
                    }
                }
                break;
            case TC_NEG:
            case TC_ABS:
                if (instr->type != NULL && !tc_type_is_float(instr->type)) {
                    mask |= (UINT64_C(1) << 7) | (UINT64_C(1) << 8);
                }
                break;
            case TC_CAST:
            case TC_LOAD:
            case TC_STORE:
            case TC_MEMMOVE:
            case TC_PTRADD:
            case TC_PTRSUB:
            case TC_PTRDIFF:
                mask |= (UINT64_C(1) << 7) | (UINT64_C(1) << 8);
                break;
            case TC_MAKE:
                mask |= (UINT64_C(1) << 8) | (UINT64_C(1) << 11);
                break;
            case TC_ASM:
                mask |= UINT64_C(1) << 11;
                break;
            case TC_CALL:
            case TC_CALL_INDIRECT:
                mask |= (UINT64_C(1) << 7) | (UINT64_C(1) << 8);
                if (instr->op == TC_CALL_INDIRECT) {
                    mask |= UINT64_C(1) << 11;
                } else if (instr->nargs != 0 &&
                           instr->args[0].value.kind == TC_OP_FUNC &&
                           instr->args[0].value.func < emitter->ir->nfuncs) {
                    const TcFunc *callee = &emitter->ir->funcs[instr->args[0].value.func];
                    size_t k;
                    for (k = 0; k < callee->sig.nparams; k++) {
                        if (callee->sig.params[k].type->tag == TC_TY_STRUCT) {
                            mask |= UINT64_C(1) << 11;
                            break;
                        }
                    }
                }
                break;
            default:
                break;
            }
        }
    }
    if (emitter->frame_size + 40u > 4095u ||
        emitter->outgoing_size > 4095u) {
        mask |= UINT64_C(1) << 11;
    }
    for (i = 0; i < emitter->slot_count; i++) {
        if (emitter->slots[i].offset > 4095u ||
            (emitter->slots[i].type != NULL &&
             tc_arm32_type_width(emitter->slots[i].type) == 24u)) {
            mask |= UINT64_C(1) << 11;
            break;
        }
    }
    return mask;
}

int arm32_checked_add(TcArm32Emitter *emitter, uint64_t left,
                             uint64_t right, uint64_t *out) {
    if (!tc_checked_add_u64(left, right, out)) {
        tc_arm32_error(emitter, "frame size overflow");
        return 0;
    }
    return 1;
}

int arm32_checked_align(TcArm32Emitter *emitter, uint64_t value,
                               uint64_t alignment, uint64_t *out) {
    if (!tc_checked_align_up_u64(value, alignment, out)) {
        tc_arm32_error(emitter, "frame size overflow");
        return 0;
    }
    return 1;
}

int arm32_reserve(TcArm32Emitter *emitter, uint64_t *cursor,
                         uint64_t alignment, uint64_t size,
                         uint64_t *out_offset) {
    uint64_t offset;
    if (!arm32_checked_align(emitter, *cursor, alignment, &offset)) {
        return 0;
    }
    if (out_offset != NULL) {
        *out_offset = offset;
    }
    return arm32_checked_add(emitter, offset, size, cursor);
}

int arm32_build_layout(TcArm32Emitter *emitter, const TcUnit *unit) {
    uint64_t cursor = 0;
    uint64_t frame_objects = 0;
    uint64_t asm_save_size = 0;
    size_t v;
    size_t b;
    size_t i;
    emitter->unit = unit;
    if (!tc_asm_unit_callee_saved_bytes(unit, &asm_save_size)) {
        tc_arm32_internal_error(emitter, "invalid asm clobber state");
        return 0;
    }
    emitter->slot_count = unit->nvregs;
    emitter->slots = (TcArm32Slot *)tc_allocator_calloc(emitter->alloc, unit->nvregs == 0 ? 1u
                                                              : unit->nvregs,
                                           sizeof(TcArm32Slot));
    if (emitter->slots == NULL) {
        tc_arm32_oom(emitter, "out of memory while laying out %u vregs",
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
            tc_arm32_error(emitter, "vreg %u has no type", (unsigned)v);
            return 0;
        }
        if (unit->vreg_objects != NULL && v < unit->nvreg_objects) {
            object_id = unit->vreg_objects[v];
        }
        if (object_id != UINT32_MAX) {
            const TcObject *object;
            if (object_id >= emitter->ir->nobjects) {
                tc_arm32_error(emitter, "vreg %u refers to invalid object %u",
                               (unsigned)v, (unsigned)object_id);
                return 0;
            }
            object = &emitter->ir->objects[object_id];
            if (object->region == TC_REG_STATIC) {
                emitter->slots[v].kind = TC_ARM32_SLOT_STATIC;
            } else if (object->region == TC_REG_FRAME) {
                uint64_t end;
                emitter->slots[v].kind = TC_ARM32_SLOT_FRAME;
                if (!arm32_checked_add(emitter, object->offset, object->size,
                                       &end)) {
                    return 0;
                }
                if (end > emitter->frame_object_end) {
                    emitter->frame_object_end = end;
                }
                frame_objects++;
            } else {
                tc_arm32_error(emitter,
                               "vreg %u has unsupported object region %d",
                               (unsigned)v, (int)object->region);
                return 0;
            }
            emitter->slots[v].offset = object->offset;
            emitter->slots[v].size = object->size;
            emitter->slots[v].type = type;
            continue;
        }
        size = tc_arm32_type_size(emitter->ir, type, &ok);
        if (!ok || size == 0) {
            tc_arm32_error(emitter, "vreg %u has an incomplete type",
                           (unsigned)v);
            return 0;
        }
        emitter->slots[v].kind = TC_ARM32_SLOT_TEMP;
        emitter->slots[v].size = size;
        emitter->slots[v].type = type;
    }
    if (!arm32_checked_align(emitter, emitter->frame_object_end, 8u,
                             &cursor)) {
        return 0;
    }
    for (v = 0; v < unit->nvregs; v++) {
        if (emitter->slots[v].kind != TC_ARM32_SLOT_TEMP) {
            continue;
        }
        if (!arm32_reserve(emitter, &cursor, 8u, emitter->slots[v].size,
                           &emitter->slots[v].offset)) {
            return 0;
        }
    }
    if (!arm32_reserve(emitter, &cursor, 8u, 8u, &emitter->scratch_offset)) {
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
                needed = tc_arm32_type_size(emitter->ir, instr->type, &ok);
                if (!ok) {
                    needed = 0;
                }
            } else if (instr->op == TC_CALL ||
                       instr->op == TC_CALL_INDIRECT) {
                const TcType **params = NULL;
                size_t nparams = 0;
                const TcType *ret = NULL;
                TcArm32RetPlan ret_plan;
                tc_arm32_function_signature(emitter, instr, &params, &nparams, &ret);
                emitter->alloc->free(emitter->alloc->ctx, params);
                if (emitter->failed) {
                    return 0;
                }
                tc_arm32_plan_return(emitter, ret, &ret_plan);
                if (ret_plan.kind == TC_ARM32_RET_INDIRECT) {
                    needed = tc_arm32_type_size(emitter->ir, ret, &ok);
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
        if (!arm32_reserve(emitter, &cursor, 8u,
                           emitter->scratch_buffer_size,
                           &emitter->scratch_buffer_offset)) {
            return 0;
        }
    }
    emitter->sret_offset = 0;
    {
        TcArm32RetPlan ret;
        const TcType *ret_type = NULL;
        if (unit->func_id != TC_UNIT_TOP_LEVEL &&
            unit->func_id < emitter->ir->nfuncs) {
            ret_type = emitter->ir->funcs[unit->func_id].sig.ret;
        }
        tc_arm32_plan_return(emitter, ret_type, &ret);
        if (ret.kind == TC_ARM32_RET_INDIRECT) {
            if (!arm32_reserve(emitter, &cursor, 4u, 4u,
                               &emitter->sret_offset)) {
                return 0;
            }
        }
    }
    emitter->read_scratch_offset = 0;
    if (emitter->unit_has_read) {
        if (!arm32_reserve(emitter, &cursor, 8u, 8u,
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
                 tc_arm32_value_type(emitter, &instr->args[0].value) != NULL &&
                 (tc_arm32_value_type(emitter, &instr->args[0].value)->tag == TC_TY_F32 ||
                  tc_arm32_value_type(emitter, &instr->args[0].value)->tag == TC_TY_F64))) {
                emitter->unit_has_float = 1;
            }
        }
    }
    emitter->float_state_offset = 0;
    if (emitter->unit_has_float) {
        if (!arm32_reserve(emitter, &cursor, 4u, 4u,
                           &emitter->float_state_offset)) {
            return 0;
        }
    }
    emitter->shadow_offset = 0;
    emitter->shadow_size = 0;
    if (emitter->profile->checked_build) {
        uint64_t shadow_bits;
        if (!arm32_checked_add(emitter, emitter->frame_object_end, 7u,
                               &shadow_bits)) {
            return 0;
        }
        emitter->shadow_size = shadow_bits / 8u;
        if (emitter->shadow_size == 0) {
            emitter->shadow_size = 1;
        }
        if (!arm32_reserve(emitter, &cursor, 8u, emitter->shadow_size,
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
        if (emitter->slots[v].kind != TC_ARM32_SLOT_FRAME) {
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
            (void)frame_objects;
            if (type != NULL && type->tag == TC_TY_STRUCT) {
                if (pending + 1u > capacity) {
                    capacity = 8u;
                    stack = (const TcType **)tc_allocator_calloc(emitter->alloc, capacity,
                                                    sizeof(*stack));
                    if (stack == NULL) {
                        tc_arm32_oom(emitter, "out of memory");
                        return 0;
                    }
                }
                stack[pending++] = type;
                count = 1;
                while (pending != 0) {
                    const TcType *current = stack[--pending];
                    const TcStructDef *def =
                        tc_arm32_struct_def(emitter->ir, current);
                    size_t k;
                    if (def == NULL) {
                        emitter->alloc->free(emitter->alloc->ctx, stack);
                        tc_arm32_error(emitter, "invalid struct type");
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
                                    tc_arm32_oom(emitter, "out of memory");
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
    }
    /* Helper calls also use the outgoing area: load/store/memmove/ptradd pass
     * four words on the stack, the scalar wrappers up to six.  Reserve a
     * fixed 32-byte area so helper stack arguments never overlap locals even
     * when the unit makes no TC calls. */
    emitter->outgoing_size = emitter->machine_leaf ? 0u : 32u;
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
                TcArm32ArgPlan plan;
                TcArm32RetPlan ret_plan;
                tc_arm32_function_signature(emitter, instr, &params, &nparams, &ret);
                if (emitter->failed) {
                    emitter->alloc->free(emitter->alloc->ctx, params);
                    return 0;
                }
                tc_arm32_plan_return(emitter, ret, &ret_plan);
                tc_arm32_plan_arguments(
                    emitter, params, nparams,
                    ret_plan.kind == TC_ARM32_RET_INDIRECT ? 1 : 0, &plan);
                emitter->alloc->free(emitter->alloc->ctx, params);
                if (emitter->failed) {
                    tc_arm32_free_argument_plan(&plan);
                    return 0;
                }
                if (plan.outgoing_size > emitter->outgoing_size) {
                    emitter->outgoing_size = plan.outgoing_size;
                }
                tc_arm32_free_argument_plan(&plan);
            }
        }
    }
    if (!arm32_checked_align(emitter, cursor, 8u, &cursor)) {
        return 0;
    }
    {
        uint64_t stack_limit = emitter->profile->stack_size;
        uint64_t depth = emitter->profile->depth_D != 0
                             ? emitter->profile->depth_D
                             : 1u;
        uint64_t worst;
        if (stack_limit == 0) {
            stack_limit = emitter->profile->region[TC_REG_FRAME].size;
        }
        if (!arm32_checked_add(emitter, cursor, emitter->outgoing_size,
                               &worst) ||
            !arm32_checked_add(emitter, worst, asm_save_size, &worst)) {
            return 0;
        }
        if (worst == 0) {
            worst = 8;
        }
        if (worst > stack_limit || (depth + 1u) > UINT64_MAX / worst ||
            worst * (depth + 1u) > stack_limit) {
            tc_arm32_error(emitter,
                           "frame size %llu cannot satisfy the profile stack "
                           "budget",
                           (unsigned long long)cursor);
            return 0;
        }
    }
    emitter->frame_size = cursor;
    emitter->saved_mask = arm32_unit_saved_mask(emitter, unit);
    if (!arm32_checked_add(emitter, arm32_saved_bytes(emitter),
                           arm32_frame_padding(emitter),
                           &emitter->incoming_stack_offset) ||
        !arm32_checked_add(emitter, emitter->incoming_stack_offset,
                           emitter->frame_size,
                           &emitter->incoming_stack_offset)) {
        return 0;
    }
    {
        uint64_t total;
        if (!arm32_checked_add(emitter, arm32_saved_bytes(emitter),
                               arm32_frame_total(emitter), &total) ||
            !arm32_checked_add(emitter, total, asm_save_size, &total)) {
            return 0;
        }
        if (total > emitter->frame_max) {
            emitter->frame_max = total;
        }
    }
    return 1;
}

void arm32_free_layout(TcArm32Emitter *emitter) {
    emitter->alloc->free(emitter->alloc->ctx, emitter->slots);
    emitter->slots = NULL;
    emitter->slot_count = 0;
    emitter->unit = NULL;
}
