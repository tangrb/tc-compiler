/* TC 0.0.46 riscv32 emitter support module: riscv32_emit_unit.c. */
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
/* Parameter setup.                                                          */
/* ------------------------------------------------------------------------- */

/* Copy `size` bytes from the address in src_reg to s0+slot_offset using only
 * t registers, so incoming argument registers stay live. */
void riscv32_copy_from_pointer(TcRiscv32Emitter *emitter, unsigned src_reg,
                              uint64_t slot_offset, uint64_t size) {
    unsigned src = TC_RISCV32_TMP1;
    unsigned dst = TC_RISCV32_TMP0;
    unsigned byte = TC_RISCV32_VALUE0;
    unsigned count = TC_RISCV32_VALUE1;
    unsigned id = tc_riscv32_label(emitter);
    if (size == 0) {
        return;
    }
    /* Compute the destination first: add_constant may use TMP1 as a scratch
     * for a large slot offset, and TMP1 carries the source pointer below. */
    tc_riscv32_add_constant(emitter, dst, TC_RISCV32_LOCALS, slot_offset);
    tc_riscv32_write(emitter, "  mv %s, %s\n", tc_riscv32_reg_name(src),
                     tc_riscv32_reg_name(src_reg));
    tc_riscv32_move_immediate(emitter, count, (uint32_t)size);
    tc_riscv32_write(emitter, ".Lcopy_%u:\n", id);
    tc_riscv32_write(emitter, "  beq %s, zero, .Lcopy_done_%u\n",
                     tc_riscv32_reg_name(count), id);
    tc_riscv32_write(emitter, "  lbu %s, 0(%s)\n", tc_riscv32_reg_name(byte),
                     tc_riscv32_reg_name(src));
    tc_riscv32_write(emitter, "  sb %s, 0(%s)\n", tc_riscv32_reg_name(byte),
                     tc_riscv32_reg_name(dst));
    tc_riscv32_write(emitter, "  addi %s, %s, 1\n", tc_riscv32_reg_name(src),
                     tc_riscv32_reg_name(src));
    tc_riscv32_write(emitter, "  addi %s, %s, 1\n", tc_riscv32_reg_name(dst),
                     tc_riscv32_reg_name(dst));
    tc_riscv32_write(emitter, "  addi %s, %s, -1\n", tc_riscv32_reg_name(count),
                     tc_riscv32_reg_name(count));
    tc_riscv32_write(emitter, "  j .Lcopy_%u\n", id);
    tc_riscv32_write(emitter, ".Lcopy_done_%u:\n", id);
}

void riscv32_emit_parameter_setup(TcRiscv32Emitter *emitter,
                                 const TcFunc *func) {
    TcRiscv32ArgPlan plan;
    const TcType **params = NULL;
    size_t nparams = func->sig.nparams;
    size_t i;
    if (nparams != 0) {
        params = (const TcType **)tc_allocator_calloc(emitter->alloc, nparams, sizeof(*params));
        if (params == NULL) {
            tc_riscv32_oom(emitter, "out of memory");
            return;
        }
        for (i = 0; i < nparams; i++) {
            params[i] = func->sig.params[i].type;
        }
    }
    {
        TcRiscv32RetPlan ret_plan;
        tc_riscv32_plan_return(emitter, func->sig.ret, &ret_plan);
        tc_riscv32_plan_arguments(
            emitter, params, nparams,
            ret_plan.kind == TC_RISCV32_RET_INDIRECT ? 1 : 0, &plan);
    }
    emitter->alloc->free(emitter->alloc->ctx, params);
    if (emitter->failed) {
        return;
    }
    for (i = 0; i < nparams; i++) {
        const TcType *type = func->sig.params[i].type;
        const TcRiscv32ArgSlot *loc = &plan.slots[i];
        uint64_t slot_offset = emitter->slots[i].offset;
        unsigned width = tc_riscv32_type_width(type);
        int ok = 0;
        uint64_t size = tc_riscv32_type_size(emitter->ir, type, &ok);
        if (!ok) {
            tc_riscv32_error(emitter,
                             "parameter %u has an incomplete type",
                             (unsigned)i);
            tc_riscv32_free_argument_plan(&plan);
            return;
        }
        if (loc->by_reference) {
            unsigned source = TC_RISCV32_VALUE0;
            if (loc->kind == TC_RISCV32_ARG_REG) {
                tc_riscv32_write(emitter, "  mv %s, %s\n",
                                 tc_riscv32_reg_name(source),
                                 tc_riscv32_reg_name(10u + loc->reg));
            } else {
                tc_riscv32_add_constant(
                    emitter, source, TC_RISCV32_LOCALS,
                    emitter->incoming_stack_offset + loc->stack_offset);
                tc_riscv32_write(emitter, "  lw %s, 0(%s)\n",
                                 tc_riscv32_reg_name(source), tc_riscv32_reg_name(source));
            }
            riscv32_copy_from_pointer(emitter, source, slot_offset, size);
            continue;
        }
        if (loc->struct_value) {
            unsigned k;
            for (k = 0; k < loc->reg_words; k++) {
                uint64_t offset = (uint64_t)k * 4u;
                uint64_t remaining = size - offset;
                unsigned bytes = remaining >= 4u ? 4u
                                                 : (unsigned)remaining;
                tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                                      slot_offset + offset, bytes,
                                      10u + loc->reg + k);
            }
            if (loc->stack_words != 0) {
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
                    tc_riscv32_add_constant(
                        emitter, TC_RISCV32_TMP0, TC_RISCV32_LOCALS,
                        emitter->incoming_stack_offset +
                            loc->stack_offset + source_offset);
                    tc_riscv32_write(emitter, "  lw %s, 0(%s)\n",
                                     tc_riscv32_reg_name(TC_RISCV32_VALUE0),
                                     tc_riscv32_reg_name(TC_RISCV32_TMP0));
                    tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                                          slot_offset + destination_offset,
                                          bytes, TC_RISCV32_VALUE0);
                }
            }
            continue;
        }
        if (loc->kind == TC_RISCV32_ARG_REG) {
            if (loc->is64) {
                if (loc->split64) {
                    tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                                          slot_offset, 4u,
                                          10u + loc->reg);
                    tc_riscv32_add_constant(
                        emitter, TC_RISCV32_TMP0, TC_RISCV32_LOCALS,
                        emitter->incoming_stack_offset +
                            loc->stack_offset);
                    tc_riscv32_write(emitter, "  lw %s, 0(%s)\n",
                                     tc_riscv32_reg_name(TC_RISCV32_VALUE0),
                                     tc_riscv32_reg_name(TC_RISCV32_TMP0));
                    tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                                          slot_offset + 4u, 4u,
                                          TC_RISCV32_VALUE0);
                } else {
                    tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                                          slot_offset, 4u,
                                          10u + loc->reg);
                    tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                                          slot_offset + 4u, 4u,
                                          10u + loc->reg + 1u);
                }
            } else {
                unsigned bytes = width == 0 ? 4u : width / 8u;
                tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                                      slot_offset, bytes,
                                      10u + loc->reg);
            }
            continue;
        }
        tc_riscv32_add_constant(emitter, TC_RISCV32_TMP0,
                                TC_RISCV32_LOCALS,
                                emitter->incoming_stack_offset +
                                    loc->stack_offset);
        if (loc->is64) {
            tc_riscv32_write(emitter, "  lw %s, 0(%s)\n",
                             tc_riscv32_reg_name(TC_RISCV32_VALUE0),
                             tc_riscv32_reg_name(TC_RISCV32_TMP0));
            tc_riscv32_write(emitter, "  lw %s, 4(%s)\n",
                             tc_riscv32_reg_name(TC_RISCV32_VALUE1),
                             tc_riscv32_reg_name(TC_RISCV32_TMP0));
            tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS, slot_offset,
                                  4u, TC_RISCV32_VALUE0);
            tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                                  slot_offset + 4u, 4u,
                                  TC_RISCV32_VALUE1);
        } else {
            tc_riscv32_write(emitter, "  lw %s, 0(%s)\n",
                             tc_riscv32_reg_name(TC_RISCV32_VALUE0),
                             tc_riscv32_reg_name(TC_RISCV32_TMP0));
            {
                unsigned bytes = width == 0 ? 4u : width / 8u;
                tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                                      slot_offset, bytes,
                                      TC_RISCV32_VALUE0);
            }
        }
    }
    tc_riscv32_free_argument_plan(&plan);
}

/* ------------------------------------------------------------------------- */
/* Unit emission.                                                            */
/* ------------------------------------------------------------------------- */

void riscv32_emit_epilogue(TcRiscv32Emitter *emitter, size_t unit_index) {
    uint64_t total = emitter->frame_total;
    uint64_t ret_save = emitter->scratch_offset;
    tc_riscv32_write(emitter, ".Lreturn_%zu:\n", unit_index);
    if (emitter->inline_registry) {
        tc_riscv32_write(emitter,
                         "  lui t0, %%hi(%s)\n"
                         "  addi t0, t0, %%lo(%s)\n"
                         "  lw t0, 0(t0)\n"
                         "  beq t0, zero, .Lframe_leave_done_%zu\n"
                         "  addi t0, t0, -1\n"
                         "  lui t1, %%hi(%s)\n"
                         "  addi t1, t1, %%lo(%s)\n"
                         "  sw t0, 0(t1)\n"
                         ".Lframe_leave_done_%zu:\n",
                         TC_RT_SYM_FRAME_TABLE, TC_RT_SYM_FRAME_TABLE, unit_index,
                         TC_RT_SYM_FRAME_TABLE, TC_RT_SYM_FRAME_TABLE, unit_index);
    } else if (emitter->registry_required) {
        tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS, ret_save, 4u, 10u);
        tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS, ret_save + 4u, 4u, 11u);
        tc_riscv32_write(emitter, "  call %s\n", TC_RT_SYM_FRAME_LEAVE);
        tc_riscv32_load_bits(emitter, TC_RISCV32_LOCALS, ret_save, 4u, 10u);
        tc_riscv32_load_bits(emitter, TC_RISCV32_LOCALS, ret_save + 4u, 4u, 11u);
    }
    if (emitter->unit_has_float) {
        /* Restore fcsr before mstatus so the fcsr write cannot dirty FS. */
        if (emitter->float_state_offset + 4u <= 2047u) {
            tc_riscv32_write(emitter,
                             "  lw t0, %llu(s0)\n"
                             "  csrw fcsr, t0\n"
                             "  lw t0, %llu(s0)\n"
                             "  csrw mstatus, t0\n",
                             (unsigned long long)emitter->float_state_offset,
                             (unsigned long long)(emitter->float_state_offset + 4u));
        } else {
            tc_riscv32_add_constant(emitter, TC_RISCV32_VALUE2,
                                    TC_RISCV32_LOCALS,
                                    emitter->float_state_offset);
            tc_riscv32_write(emitter,
                             "  lw t0, 0(%s)\n  csrw fcsr, t0\n",
                             tc_riscv32_reg_name(TC_RISCV32_VALUE2));
            tc_riscv32_add_constant(emitter, TC_RISCV32_VALUE2,
                                    TC_RISCV32_LOCALS,
                                    emitter->float_state_offset + 4u);
            tc_riscv32_write(emitter,
                             "  lw t0, 0(%s)\n  csrw mstatus, t0\n",
                             tc_riscv32_reg_name(TC_RISCV32_VALUE2));
        }
    }
    if (!emitter->machine_leaf) {
        tc_riscv32_write(emitter, "  lw ra, -8(s0)\n");
    }
    tc_riscv32_write(emitter, "  lw %s, -16(s0)\n",
                     tc_riscv32_reg_name(TC_RISCV32_TMP0));
    if (emitter->has_static_access) {
        tc_riscv32_write(emitter, "  lw s1, -12(s0)\n");
    }
    tc_riscv32_move_immediate(emitter, TC_RISCV32_TMP1, (uint32_t)total);
    tc_riscv32_write(emitter, "  add sp, sp, %s\n",
                     tc_riscv32_reg_name(TC_RISCV32_TMP1));
    tc_riscv32_write(emitter, "  mv s0, %s\n",
                     tc_riscv32_reg_name(TC_RISCV32_TMP0));
    tc_riscv32_write(emitter, "  ret\n");
}

void riscv32_emit_frame_enter(TcRiscv32Emitter *emitter, size_t unit_index) {
    char label[64];
    if (!emitter->registry_required) {
        return;
    }
    snprintf(label, sizeof(label), ".Lunit_objs_%zu", unit_index);
    tc_riscv32_load_symbol(emitter, 10u, label);
    tc_riscv32_move_immediate(emitter, 11u, (uint32_t)emitter->frame_desc_count);
    tc_riscv32_write(emitter, "  mv a2, s0\n");
    tc_riscv32_move_immediate(emitter, 13u, (uint32_t)emitter->frame_size);
    if (emitter->profile->checked_build) {
        tc_riscv32_add_constant(emitter, TC_RISCV32_TMP0,
                                TC_RISCV32_LOCALS, emitter->shadow_offset);
        tc_riscv32_write(emitter, "  mv a4, %s\n",
                         tc_riscv32_reg_name(TC_RISCV32_TMP0));
        tc_riscv32_move_immediate(emitter, 15u, (uint32_t)emitter->shadow_size);
    } else {
        tc_riscv32_write(emitter, "  li a4, 0\n  li a5, 0\n");
    }
    if (!emitter->inline_registry) {
        tc_riscv32_emit_call0(emitter, TC_RT_SYM_FRAME_ENTER);
        return;
    }
    tc_riscv32_write(emitter,
                     "  lui t0, %%hi(%s)\n"
                     "  addi t0, t0, %%lo(%s)\n"
                     "  lw t1, 0(t0)\n"
                     "  li t2, %llu\n"
                     "  bgeu t1, t2, .Lframe_enter_fallback_%zu\n"
                     "  addi t2, t0, %u\n"
                     "  slli t3, t1, 4\n"
                     "  add t2, t2, t3\n"
                     "  slli t3, t1, 5\n"
                     "  add t2, t2, t3\n"
                     "  sw a0, 0(t2)\n"
                     "  sw a1, %u(t2)\n"
                     "  sw a2, %u(t2)\n"
                     "  sw a3, %u(t2)\n"
                     "  sw a4, %u(t2)\n"
                     "  sw a5, %u(t2)\n"
                     "  addi t1, t1, 1\n"
                     "  sw t1, 0(t0)\n"
                     "  beq a4, zero, .Lframe_shadow_done_%zu\n"
                     "  mv t0, a4\n"
                     "  mv t1, a5\n"
                     ".Lframe_shadow_clear_%zu:\n"
                     "  sb zero, 0(t0)\n"
                     "  addi t0, t0, 1\n"
                     "  addi t1, t1, -1\n"
                     "  bnez t1, .Lframe_shadow_clear_%zu\n"
                     ".Lframe_shadow_done_%zu:\n"
                     "  j .Lframe_enter_done_%zu\n"
                     ".Lframe_enter_fallback_%zu:\n"
                     "  call %s\n"
                     ".Lframe_enter_done_%zu:\n",
                     TC_RT_SYM_FRAME_TABLE, TC_RT_SYM_FRAME_TABLE,
                     (unsigned long long)(emitter->profile->depth_D + 1u), unit_index,
                     TC_RT_FRAME_TABLE_FRAMES_OFFSET,
                     TC_RT_FRAME_COUNT_OFFSET, TC_RT_FRAME_BASE_OFFSET,
                     TC_RT_FRAME_SIZE_OFFSET, TC_RT_FRAME_SHADOW_OFFSET,
                     TC_RT_FRAME_SHADOW_SIZE_OFFSET, unit_index, unit_index,
                     unit_index, unit_index, unit_index, unit_index,
                     TC_RT_SYM_FRAME_ENTER, unit_index);
}

void riscv32_emit_unit(TcRiscv32Emitter *emitter, const TcUnit *unit,
                      size_t unit_index) {
    const TcFunc *func = NULL;
    const char *symbol;
    size_t b;
    size_t i;
    if (!riscv32_build_layout(emitter, unit)) {
        riscv32_free_layout(emitter);
        return;
    }
    emitter->unit_index = unit_index;
    if (emitter->opt_collector != NULL) {
        if (tc_be_opt_collector_begin(
                emitter->opt_collector, unit_index,
                emitter->registry_required ? TC_BE_FRAME_INLINE : TC_BE_FRAME_OMITTED,
                emitter->frame_pointer, emitter->machine_leaf,
                emitter->saved_mask, emitter->outgoing_size) != 0) {
            tc_riscv32_oom(emitter, "out of memory");
            riscv32_free_layout(emitter);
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
        symbol = TC_RISCV32_TOP_LEVEL_SYMBOL;
    } else {
        if (unit->func_id >= emitter->ir->nfuncs) {
            tc_riscv32_error(emitter, "unit refers to invalid function %u",
                             (unsigned)unit->func_id);
            riscv32_free_layout(emitter);
            return;
        }
        func = &emitter->ir->funcs[unit->func_id];
        symbol = NULL;
    }
    if (symbol != NULL) {
        tc_riscv32_write(emitter, "\n  .section .text.tc_main,\"ax\",%%progbits\n  .p2align 2\n");
        tc_riscv32_write(emitter,
                         "  .globl %s\n"
                         "  .type %s, @function\n%s:\n",
                         symbol, symbol, symbol);
    } else {
        tc_riscv32_write(emitter, "\n  .section .text.tc_function_%u,\"ax\",%%progbits\n  .p2align 2\n",
                         (unsigned)unit->func_id);
        tc_riscv32_write(emitter,
                         "  .type tc_function_%u, @function\n"
                         "tc_function_%u:\n",
                         (unsigned)unit->func_id, (unsigned)unit->func_id);
    }
    tc_riscv32_move_immediate(emitter, TC_RISCV32_TMP0,
                              (uint32_t)emitter->frame_total);
    tc_riscv32_write(emitter, "  sub sp, sp, %s\n",
                     tc_riscv32_reg_name(TC_RISCV32_TMP0));
    tc_riscv32_write(emitter, "  sw s0, %llu(sp)\n",
                     (unsigned long long)emitter->outgoing_size);
    if (emitter->has_static_access) {
        tc_riscv32_write(emitter, "  sw s1, %llu(sp)\n",
                         (unsigned long long)(emitter->outgoing_size + 4u));
    }
    if (!emitter->machine_leaf) {
        tc_riscv32_write(emitter, "  sw ra, %llu(sp)\n",
                         (unsigned long long)(emitter->outgoing_size + 8u));
    }
    tc_riscv32_move_immediate(emitter, TC_RISCV32_TMP0,
                              (uint32_t)(emitter->outgoing_size +
                                         TC_RISCV32_SAVED_AREA));
    tc_riscv32_write(emitter, "  add s0, sp, %s\n",
                     tc_riscv32_reg_name(TC_RISCV32_TMP0));
    if (emitter->has_static_access) {
        tc_riscv32_load_symbol(emitter, TC_RISCV32_STATIC,
                               TC_RT_SYM_STATIC_START);
    }
    if (emitter->unit_has_float) {
        /* Save mstatus before the fcsr write marks FS dirty. */
        if (emitter->float_state_offset + 4u <= 2047u) {
            tc_riscv32_write(emitter,
                             "  csrr t1, mstatus\n"
                             "  sw t1, %llu(s0)\n"
                             "  csrrw t0, fcsr, zero\n"
                             "  sw t0, %llu(s0)\n",
                             (unsigned long long)(emitter->float_state_offset + 4u),
                             (unsigned long long)emitter->float_state_offset);
        } else {
            tc_riscv32_add_constant(emitter, TC_RISCV32_VALUE2,
                                    TC_RISCV32_LOCALS,
                                    emitter->float_state_offset + 4u);
            tc_riscv32_add_constant(emitter, TC_RISCV32_VALUE3,
                                    TC_RISCV32_LOCALS,
                                    emitter->float_state_offset);
            tc_riscv32_write(emitter,
                             "  csrr t1, mstatus\n"
                             "  sw t1, 0(%s)\n"
                             "  csrrw t0, fcsr, zero\n"
                             "  sw t0, 0(%s)\n",
                             tc_riscv32_reg_name(TC_RISCV32_VALUE2),
                             tc_riscv32_reg_name(TC_RISCV32_VALUE3));
        }
        tc_riscv32_write(emitter,
                         "  li t0, 0x6000\n"
                         "  or t1, t1, t0\n"
                         "  csrw mstatus, t1\n");
    }
    if (emitter->sret_offset != 0) {
        tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                              emitter->sret_offset, 4u, 10u);
    }
    if (func != NULL) {
        riscv32_emit_parameter_setup(emitter, func);
        if (emitter->failed) {
            riscv32_free_layout(emitter);
            return;
        }
    }
    if (unit->func_id == TC_UNIT_TOP_LEVEL) {
        tc_riscv32_emit_call0(emitter, TC_RT_SYM_PROGRAM_INIT);
    }
    riscv32_emit_frame_enter(emitter, unit_index);
    if (emitter->profile->checked_build && func != NULL) {
        size_t p;
        for (p = 0; p < func->sig.nparams; p++) {
            int okp = 0;
            uint64_t psize = tc_riscv32_type_size(
                emitter->ir, func->sig.params[p].type, &okp);
            if (!okp) {
                continue;
            }
            tc_riscv32_add_constant(emitter, 10u, TC_RISCV32_LOCALS,
                                    emitter->slots[p].offset);
            tc_riscv32_define_range(emitter, 10u, psize);
        }
    }
    {
        size_t instr_cursor = 0u;
        for (b = 0; b < unit->nblocks; b++) {
            tc_riscv32_write(emitter, ".L%zu_block%zu:\n", unit_index, b);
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
                        riscv32_free_layout(emitter);
                        return;
                    }
                }
                tc_be_opt_collector_instruction(
                    emitter->opt_collector, &unit->blocks[b].instrs[i]);
                tc_riscv32_emit_instruction(emitter,
                                            &unit->blocks[b].instrs[i]);
                if (emitter->failed) {
                    riscv32_free_layout(emitter);
                    return;
                }
            }
        }
    }
    riscv32_emit_epilogue(emitter, unit_index);
    if (func == NULL) {
        tc_riscv32_write(emitter, "\n  .size %s, .-%s\n",
                         TC_RISCV32_TOP_LEVEL_SYMBOL,
                         TC_RISCV32_TOP_LEVEL_SYMBOL);
    } else {
        tc_riscv32_write(emitter,
                         "\n  .size tc_function_%u, .-tc_function_%u\n",
                         (unsigned)unit->func_id,
                         (unsigned)unit->func_id);
    }
    riscv32_free_layout(emitter);
}
