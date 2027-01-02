/* TC 0.0.46 arm32 emitter support module: arm32_emit_unit.c. */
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

/* ------------------------------------------------------------------------- */
/* Parameter setup.                                                          */
/* ------------------------------------------------------------------------- */

void arm32_emit_parameter_setup(TcArm32Emitter *emitter,
                                 const TcFunc *func) {
    TcArm32ArgPlan plan;
    const TcType **params = NULL;
    size_t nparams = func->sig.nparams;
    size_t i;
    if (nparams != 0) {
        params = (const TcType **)tc_allocator_calloc(emitter->alloc, nparams, sizeof(*params));
        if (params == NULL) {
            tc_arm32_oom(emitter, "out of memory");
            return;
        }
        for (i = 0; i < nparams; i++) {
            params[i] = func->sig.params[i].type;
        }
    }
    {
        TcArm32RetPlan ret_plan;
        tc_arm32_plan_return(emitter, func->sig.ret, &ret_plan);
        tc_arm32_plan_arguments(
            emitter, params, nparams,
            ret_plan.kind == TC_ARM32_RET_INDIRECT ? 1 : 0, &plan);
    }
    emitter->alloc->free(emitter->alloc->ctx, params);
    if (emitter->failed) {
        return;
    }
    for (i = 0; i < nparams; i++) {
        const TcType *type = func->sig.params[i].type;
        const TcArm32ArgSlot *loc = &plan.slots[i];
        uint64_t slot_offset = emitter->slots[i].offset;
        unsigned width = tc_arm32_type_width(type);
        int ok = 0;
        uint64_t size = tc_arm32_type_size(emitter->ir, type, &ok);
        if (!ok) {
            tc_arm32_error(emitter, "parameter %u has an incomplete type",
                           (unsigned)i);
            tc_arm32_free_argument_plan(&plan);
            return;
        }
        if (loc->struct_value) {
            unsigned k;
            for (k = 0; k < loc->reg_words; k++) {
                uint64_t offset = (uint64_t)k * 4u;
                uint64_t remaining = size - offset;
                unsigned bytes = remaining >= 4u ? 4u
                                                 : (unsigned)remaining;
                tc_arm32_store_bits(emitter, 9u, slot_offset + offset,
                                    bytes, loc->reg + k);
            }
            if (loc->stack_words != 0) {
                tc_arm32_add_constant(
                    emitter, TC_ARM32_TMP0, 9u,
                    emitter->incoming_stack_offset + loc->stack_offset);
                for (k = 0; k < loc->stack_words; k++) {
                    uint64_t source_offset = (uint64_t)k * 4u;
                    uint64_t destination_offset =
                        loc->stack_byte_offset + source_offset;
                    uint64_t remaining = size - destination_offset;
                    unsigned bytes;
                    if (remaining == 0 || remaining > size) {
                        break;
                    }
                    bytes = remaining >= 4u ? 4u : (unsigned)remaining;
                    /* store_bits uses the scratch registers, so recompute the
                     * incoming address for every stack word. */
                    tc_arm32_add_constant(
                        emitter, TC_ARM32_TMP0, 9u,
                        emitter->incoming_stack_offset +
                            loc->stack_offset + source_offset);
                    tc_arm32_write(emitter, "  ldr r%u, [r%u]\n",
                                   TC_ARM32_VALUE0, TC_ARM32_TMP0);
                    tc_arm32_store_bits(emitter, 9u,
                                        slot_offset + destination_offset,
                                        bytes, TC_ARM32_VALUE0);
                }
            }
            continue;
        }
        if (loc->kind == TC_ARM32_ARG_REG) {
            if (loc->is64) {
                tc_arm32_store_bits(emitter, 9u, slot_offset, 4u, loc->reg);
                tc_arm32_store_bits(emitter, 9u, slot_offset + 4u, 4u,
                                    loc->reg + 1u);
            } else {
                unsigned bytes = width == 0 ? 4u : width / 8u;
                tc_arm32_store_bits(emitter, 9u, slot_offset, bytes,
                                    loc->reg);
            }
            continue;
        }
        /* Stack argument: the incoming stack area starts at the caller's sp,
         * which is a fixed offset above the locals base. */
        tc_arm32_add_constant(emitter, TC_ARM32_TMP0, 9u,
                              emitter->incoming_stack_offset +
                                  loc->stack_offset);
        if (loc->is64) {
            tc_arm32_write(emitter, "  ldr r%u, [r%u]\n",
                           TC_ARM32_VALUE0, TC_ARM32_TMP0);
            tc_arm32_write(emitter, "  ldr r%u, [r%u, #4]\n",
                           TC_ARM32_VALUE1, TC_ARM32_TMP0);
            tc_arm32_store_bits(emitter, 9u, slot_offset, 4u,
                                TC_ARM32_VALUE0);
            tc_arm32_store_bits(emitter, 9u, slot_offset + 4u, 4u,
                                TC_ARM32_VALUE1);
        } else {
            tc_arm32_write(emitter, "  ldr r%u, [r%u]\n",
                           TC_ARM32_VALUE0, TC_ARM32_TMP0);
            {
                unsigned bytes = width == 0 ? 4u : width / 8u;
                tc_arm32_store_bits(emitter, 9u, slot_offset, bytes,
                                    TC_ARM32_VALUE0);
            }
        }
    }
    tc_arm32_free_argument_plan(&plan);
}

/* ------------------------------------------------------------------------- */
/* Unit emission.                                                            */
/* ------------------------------------------------------------------------- */

unsigned arm32_mask_popcount(uint64_t mask) {
    unsigned count = 0;
    while (mask != 0) {
        count += (mask & 1u) != 0 ? 1u : 0u;
        mask >>= 1;
    }
    return count;
}

uint64_t arm32_saved_bytes(const TcArm32Emitter *emitter) {
    return (uint64_t)(arm32_mask_popcount(emitter->saved_mask) +
                      (emitter->machine_leaf ? 0u : 1u)) * 4u;
}

uint64_t arm32_frame_padding(const TcArm32Emitter *emitter) {
    uint64_t saved = arm32_saved_bytes(emitter);
    return (8u - (saved & 7u)) & 7u;
}

uint64_t arm32_frame_total(const TcArm32Emitter *emitter) {
    return arm32_frame_padding(emitter) + emitter->frame_size +
           emitter->outgoing_size;
}

void arm32_write_saved_list(TcArm32Emitter *emitter, int return_value) {
    uint64_t mask = emitter->saved_mask;
    unsigned reg;
    int first = 1;
    tc_arm32_write(emitter, "  %s {", return_value ? "pop" : "push");
    for (reg = 4u; reg <= 11u; reg++) {
        if ((mask & (UINT64_C(1) << reg)) != 0) {
            tc_arm32_write(emitter, "%sr%u", first ? "" : ", ", reg);
            first = 0;
        }
    }
    if (!emitter->machine_leaf) {
        tc_arm32_write(emitter, "%s%s", first ? "" : ", ",
                       return_value ? "pc" : "lr");
        first = 0;
    }
    (void)first;
    tc_arm32_write(emitter, "}\n");
}

void arm32_emit_epilogue(TcArm32Emitter *emitter, size_t unit_index) {
    uint64_t total = arm32_frame_total(emitter);
    tc_arm32_write(emitter, ".Lreturn_%zu:\n", unit_index);
    if (emitter->inline_registry) {
        tc_arm32_write(emitter,
                       "  ldr r4, =%s\n"
                       "  ldr r4, [r4]\n"
                       "  cmp r4, #0\n"
                       "  beq .Lframe_leave_done_%zu\n"
                       "  sub r4, r4, #1\n"
                       "  ldr r5, =%s\n"
                       "  str r4, [r5]\n"
                       ".Lframe_leave_done_%zu:\n",
                       TC_RT_SYM_FRAME_TABLE, unit_index,
                       TC_RT_SYM_FRAME_TABLE, unit_index);
    } else if (emitter->registry_required) {
        tc_arm32_write(emitter, "  push {r0, r1}\n");
        tc_arm32_emit_call0(emitter, TC_RT_SYM_FRAME_LEAVE);
        tc_arm32_write(emitter, "  pop {r0, r1}\n");
    }
    if (emitter->unit_has_float) {
        if (emitter->float_state_offset <= 4095u) {
            tc_arm32_write(emitter, "  ldr r12, [r9, #%llu]\n",
                           (unsigned long long)emitter->float_state_offset);
        } else {
            tc_arm32_add_constant(emitter, TC_ARM32_TMP1, 9u,
                                  emitter->float_state_offset);
            tc_arm32_write(emitter, "  ldr r12, [r%u]\n", TC_ARM32_TMP1);
        }
        tc_arm32_write(emitter, "  vmsr fpscr, r12\n");
    }
    tc_arm32_move_immediate(emitter, TC_ARM32_TMP0, (uint32_t)total);
    tc_arm32_write(emitter, "  add sp, sp, r%u\n", TC_ARM32_TMP0);
    arm32_write_saved_list(emitter, 1);
    if (emitter->machine_leaf) {
        tc_arm32_write(emitter, "  bx lr\n");
    }
}

void arm32_emit_frame_enter(TcArm32Emitter *emitter, size_t unit_index) {
    char label[64];
    if (!emitter->registry_required) {
        return;
    }
    snprintf(label, sizeof(label), ".Lunit_objs_%zu", unit_index);
    tc_arm32_load_symbol(emitter, 0u, label);
    tc_arm32_move_immediate(emitter, 1u, (uint32_t)emitter->frame_desc_count);
    tc_arm32_write(emitter, "  mov r2, r9\n");
    tc_arm32_move_immediate(emitter, 3u, (uint32_t)emitter->frame_size);
    if (emitter->profile->checked_build) {
        tc_arm32_add_constant(emitter, TC_ARM32_TMP0, 9u,
                              emitter->shadow_offset);
        tc_arm32_write(emitter, "  str r%u, [sp, #0]\n", TC_ARM32_TMP0);
        tc_arm32_move_immediate(emitter, TC_ARM32_TMP0,
                                (uint32_t)emitter->shadow_size);
        tc_arm32_write(emitter, "  str r%u, [sp, #4]\n", TC_ARM32_TMP0);
    } else {
        tc_arm32_write(emitter, "  movs r%u, #0\n  str r%u, [sp, #0]\n"
                                "  str r%u, [sp, #4]\n",
                       TC_ARM32_TMP0, TC_ARM32_TMP0, TC_ARM32_TMP0);
    }
    if (!emitter->inline_registry) {
        tc_arm32_emit_call0(emitter, TC_RT_SYM_FRAME_ENTER);
        return;
    }
    tc_arm32_write(emitter,
                   "  ldr r4, =%s\n"
                   "  ldr r5, [r4]\n"
                   "  cmp r5, #%llu\n"
                   "  bhs .Lframe_enter_fallback_%zu\n"
                   "  add r6, r4, #%u\n"
                   "  lsl r7, r5, #4\n"
                   "  add r6, r6, r7\n"
                   "  lsl r7, r5, #5\n"
                   "  add r6, r6, r7\n"
                   "  cmp r3, #0\n"
                   "  bne 1f\n"
                   "  movs r3, #1\n"
                   "1:\n"
                   "  str r0, [r6, #0]\n"
                   "  str r1, [r6, #%u]\n"
                   "  str r2, [r6, #%u]\n"
                   "  str r3, [r6, #%u]\n"
                   "  ldr r7, [sp, #0]\n"
                   "  str r7, [r6, #%u]\n"
                   "  ldr r7, [sp, #4]\n"
                   "  str r7, [r6, #%u]\n"
                   "  add r5, r5, #1\n"
                   "  str r5, [r4]\n"
                   "  ldr r6, [sp, #0]\n"
                   "  cmp r6, #0\n"
                   "  beq .Lframe_shadow_done_%zu\n"
                   "  ldr r7, [sp, #4]\n"
                   "  movs r5, #0\n"
                   ".Lframe_shadow_clear_%zu:\n"
                   "  strb r5, [r6], #1\n"
                   "  subs r7, r7, #1\n"
                   "  bne .Lframe_shadow_clear_%zu\n"
                   ".Lframe_shadow_done_%zu:\n"
                   "  b .Lframe_enter_done_%zu\n"
                   ".Lframe_enter_fallback_%zu:\n"
                   "  bl %s\n"
                   ".Lframe_enter_done_%zu:\n",
                   TC_RT_SYM_FRAME_TABLE,
                   (unsigned long long)(emitter->profile->depth_D + 1u), unit_index,
                   TC_RT_FRAME_TABLE_FRAMES_OFFSET,
                   TC_RT_FRAME_COUNT_OFFSET, TC_RT_FRAME_BASE_OFFSET,
                   TC_RT_FRAME_SIZE_OFFSET, TC_RT_FRAME_SHADOW_OFFSET,
                   TC_RT_FRAME_SHADOW_SIZE_OFFSET, unit_index, unit_index,
                   unit_index, unit_index, unit_index, unit_index,
                   TC_RT_SYM_FRAME_ENTER, unit_index);
}

void arm32_emit_unit(TcArm32Emitter *emitter, const TcUnit *unit,
                      size_t unit_index) {
    const TcFunc *func = NULL;
    const char *symbol;
    size_t b;
    size_t i;
    if (!arm32_build_layout(emitter, unit)) {
        arm32_free_layout(emitter);
        return;
    }
    emitter->unit_index = unit_index;
    if (emitter->opt_collector != NULL) {
        if (tc_be_opt_collector_begin(
                emitter->opt_collector, unit_index,
                emitter->registry_required ? TC_BE_FRAME_INLINE : TC_BE_FRAME_OMITTED,
                emitter->frame_pointer, emitter->machine_leaf,
                emitter->saved_mask, emitter->outgoing_size) != 0) {
            tc_arm32_oom(emitter, "out of memory");
            arm32_free_layout(emitter);
            return;
        }
        tc_be_opt_collector_reason(emitter->opt_collector,
                                   emitter->registry_required ? 7u : 6u);
        tc_be_opt_collector_reason(emitter->opt_collector, 9u);
        if (emitter->machine_leaf) {
            tc_be_opt_collector_reason(emitter->opt_collector, 10u);
        }
        tc_be_opt_collector_reason(emitter->opt_collector, 11u);
        tc_be_opt_collector_reason(emitter->opt_collector, 13u);
        if (!emitter->has_static_access) {
            tc_be_opt_collector_reason(emitter->opt_collector, 12u);
        }
    }
    if (unit->func_id == TC_UNIT_TOP_LEVEL) {
        symbol = TC_ARM32_TOP_LEVEL_SYMBOL;
    } else {
        if (unit->func_id >= emitter->ir->nfuncs) {
            tc_arm32_error(emitter, "unit refers to invalid function %u",
                           (unsigned)unit->func_id);
            arm32_free_layout(emitter);
            return;
        }
        func = &emitter->ir->funcs[unit->func_id];
        symbol = NULL;
    }
    if (symbol != NULL) {
        tc_arm32_write(emitter, "\n  .section .text.tc_main,\"ax\",%%progbits\n  .p2align 2\n");
        tc_arm32_write(emitter,
                       "  .globl %s\n  .thumb_func\n"
                       "  .type %s, %%function\n%s:\n",
                       symbol, symbol, symbol);
    } else {
        tc_arm32_write(emitter, "\n  .section .text.tc_function_%u,\"ax\",%%progbits\n  .p2align 2\n",
                       (unsigned)unit->func_id);
        tc_arm32_write(emitter,
                       "  .thumb_func\n"
                       "  .type tc_function_%u, %%function\n"
                       "tc_function_%u:\n",
                       (unsigned)unit->func_id, (unsigned)unit->func_id);
    }
    arm32_write_saved_list(emitter, 0);
    tc_arm32_move_immediate(emitter, TC_ARM32_TMP0,
                            (uint32_t)arm32_frame_total(emitter));
    tc_arm32_write(emitter, "  sub sp, sp, r%u\n", TC_ARM32_TMP0);
    if (emitter->outgoing_size != 0) {
        tc_arm32_add_constant(emitter, 9u, 13u, emitter->outgoing_size);
    } else {
        tc_arm32_write(emitter, "  mov r9, sp\n");
    }
    if (emitter->has_static_access) {
        tc_arm32_load_symbol(emitter, 10u, TC_RT_SYM_STATIC_START);
    }
    if (emitter->unit_has_float) {
        if (emitter->float_state_offset <= 4095u) {
            tc_arm32_write(emitter,
                           "  vmrs r12, fpscr\n"
                           "  str r12, [r9, #%llu]\n",
                           (unsigned long long)emitter->float_state_offset);
        } else {
            tc_arm32_add_constant(emitter, TC_ARM32_TMP1, 9u,
                                  emitter->float_state_offset);
            tc_arm32_write(emitter,
                           "  vmrs r12, fpscr\n"
                           "  str r12, [r%u]\n",
                           TC_ARM32_TMP1);
        }
        tc_arm32_write(emitter, "  movs r12, #0\n  vmsr fpscr, r12\n");
    }
    if (emitter->sret_offset != 0) {
        tc_arm32_store_bits(emitter, 9u, emitter->sret_offset, 4u, 0u);
    }
    if (func != NULL) {
        arm32_emit_parameter_setup(emitter, func);
        if (emitter->failed) {
            arm32_free_layout(emitter);
            return;
        }
    }
    if (unit->func_id == TC_UNIT_TOP_LEVEL) {
        tc_arm32_emit_call0(emitter, TC_RT_SYM_PROGRAM_INIT);
    }
    arm32_emit_frame_enter(emitter, unit_index);
    if (emitter->profile->checked_build && func != NULL) {
        size_t p;
        for (p = 0; p < func->sig.nparams; p++) {
            int okp = 0;
            uint64_t psize =
                tc_arm32_type_size(emitter->ir, func->sig.params[p].type,
                                   &okp);
            if (!okp) {
                continue;
            }
            tc_arm32_add_constant(emitter, 0u, 9u,
                                  emitter->slots[p].offset);
            tc_arm32_define_range(emitter, 0u, psize);
        }
    }
    {
        size_t instr_cursor = 0u;
        for (b = 0; b < unit->nblocks; b++) {
            tc_arm32_write(emitter, ".L%zu_block%zu:\n", unit_index, b);
            for (i = 0; i < unit->blocks[b].n; i++) {
                emitter->instr_index = instr_cursor++;
                emitter->current_block = b;
                emitter->current_instr = i;
                if (tc_be_intrinsic_bits_fold_at(
                        emitter->ir, unit, emitter->profile->addr_width, b, i,
                        NULL)) {
                    tc_be_opt_collector_instruction(
                        emitter->opt_collector, &unit->blocks[b].instrs[i]);
                    continue;
                }
                if (emitter->linemap != NULL &&
                    unit->blocks[b].instrs[i].op != TC_ASM) {
                    TcImplError impl = tc_debug_emit_location(
                        emitter->out, emitter->linemap,
                        &unit->blocks[b].instrs[i]);
                    if (impl != TC_IMPL_OK) {
                        if (impl == TC_IMPL_IO) {
                            emitter->output_failed = 1;
                        } else {
                            emitter->internal_error = 1;
                        }
                        emitter->failed = 1;
                        arm32_free_layout(emitter);
                        return;
                    }
                }
                tc_be_opt_collector_instruction(
                    emitter->opt_collector, &unit->blocks[b].instrs[i]);
                tc_arm32_emit_instruction(emitter, &unit->blocks[b].instrs[i]);
                if (emitter->failed) {
                    arm32_free_layout(emitter);
                    return;
                }
            }
        }
    }
    arm32_emit_epilogue(emitter, unit_index);
    if (func == NULL) {
        tc_arm32_write(emitter, "\n  .size %s, .-%s\n",
                       TC_ARM32_TOP_LEVEL_SYMBOL,
                       TC_ARM32_TOP_LEVEL_SYMBOL);
    } else {
        tc_arm32_write(emitter, "\n  .size tc_function_%u, .-tc_function_%u\n",
                       (unsigned)unit->func_id, (unsigned)unit->func_id);
    }
    arm32_free_layout(emitter);
}
