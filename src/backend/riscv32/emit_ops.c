/* TC 0.0.46 RISC-V 32 per-instruction lowering (design §10.3).
 *
 * Control flow, calls, frame access, static addressing and result placement
 * are emitted natively.  Scalar arithmetic, comparisons, conversions,
 * floating point, memory/object checks, pointer helpers and I/O call the
 * shared runtime core, so the reference VM and the native target execute one
 * implementation of the standard's exact rules.  Values are read from and
 * written to stack slots; helpers preserve s0-s11, including the s0 locals
 * base and the s1 static base.
 */
#include "backend/riscv32/emit_internal.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "backend/common/asm_emit.h"
#include "backend/common/intrinsic_bits.h"
#include "ir/instr.h"
#include "ir/intrinsic.h"
#include "runtime/trap.h"

static int is_signed_narrow(const TcType *type) {
    return type != NULL && tc_type_is_signed_integer(type) &&
           tc_riscv32_type_width(type) < 32u;
}

static void store_word_sp(TcRiscv32Emitter *emitter, uint64_t offset,
                          unsigned reg) {
    if (offset <= 2047u) {
        tc_riscv32_write(emitter, "  sw %s, %llu(sp)\n", tc_riscv32_reg_name(reg),
                         (unsigned long long)offset);
        return;
    }
    {
        unsigned scratch = reg == TC_RISCV32_TMP0 ? TC_RISCV32_TMP1
                                                  : TC_RISCV32_TMP0;
        tc_riscv32_add_constant(emitter, scratch, TC_RISCV32_SP, offset);
        tc_riscv32_write(emitter, "  sw %s, 0(%s)\n", tc_riscv32_reg_name(reg),
                         tc_riscv32_reg_name(scratch));
    }
}

/* ------------------------------------------------------------------------- */
/* Scalar helpers.                                                           */
/* ------------------------------------------------------------------------- */

static void emit_int_binop(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    tc_riscv32_arg_immediate(emitter, 0u, (uint32_t)instr->op);
    tc_riscv32_arg_immediate(emitter, 1u, (uint32_t)instr->mode);
    tc_riscv32_arg_immediate(emitter, 2u, (uint32_t)instr->type->tag);
    tc_riscv32_arg_operand(emitter, 3u, &instr->args[0].value, 0);
    tc_riscv32_arg_operand(emitter, 4u, &instr->args[0].value, 1);
    tc_riscv32_arg_operand(emitter, 5u, &instr->args[1].value, 0);
    tc_riscv32_arg_operand(emitter, 6u, &instr->args[1].value, 1);
    tc_riscv32_arg_immediate(emitter, 7u, instr->span.line);
    tc_riscv32_arg_immediate(emitter, 8u, instr->span.column);
    tc_riscv32_arg_file(emitter, 9u, &instr->span);
    tc_riscv32_emit_call0(emitter, "tc_riscv32_int_binop");
    tc_riscv32_store_result64(emitter, instr, 10u, 11u);
}

static void emit_int_unop(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    tc_riscv32_arg_immediate(emitter, 0u, (uint32_t)instr->op);
    tc_riscv32_arg_immediate(emitter, 1u, (uint32_t)instr->mode);
    tc_riscv32_arg_immediate(emitter, 2u, (uint32_t)instr->type->tag);
    tc_riscv32_arg_operand(emitter, 3u, &instr->args[0].value, 0);
    tc_riscv32_arg_operand(emitter, 4u, &instr->args[0].value, 1);
    tc_riscv32_emit_call0(emitter, "tc_riscv32_int_unop");
    tc_riscv32_store_result64(emitter, instr, 10u, 11u);
}

static void emit_int_compare(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    tc_riscv32_arg_immediate(emitter, 0u, (uint32_t)instr->op);
    tc_riscv32_arg_immediate(emitter, 1u, (uint32_t)instr->type->tag);
    tc_riscv32_arg_operand(emitter, 2u, &instr->args[0].value, 0);
    tc_riscv32_arg_operand(emitter, 3u, &instr->args[0].value, 1);
    tc_riscv32_arg_operand(emitter, 4u, &instr->args[1].value, 0);
    tc_riscv32_arg_operand(emitter, 5u, &instr->args[1].value, 1);
    tc_riscv32_emit_call0(emitter, "tc_riscv32_int_compare");
    tc_riscv32_store_result64(emitter, instr, 10u, 11u);
}

static void riscv32_check_nan(TcRiscv32Emitter *emitter, unsigned lo,
                              unsigned hi, int is32, const char *fallback) {
    if (is32) {
        tc_riscv32_write(emitter,
                         "  srli t0, %s, 23\n"
                         "  andi t0, t0, 0xff\n"
                         "  li t1, 0xff\n"
                         "  bne t0, t1, 1f\n"
                         "  slli t0, %s, 9\n"
                         "  srli t0, t0, 9\n"
                         "  bnez t0, %s\n"
                         "1:\n", tc_riscv32_reg_name(lo),
                         tc_riscv32_reg_name(lo), fallback);
    } else {
        tc_riscv32_write(emitter,
                         "  srli t0, %s, 20\n"
                         "  andi t0, t0, 0x7ff\n"
                         "  li t1, 0x7ff\n"
                         "  bne t0, t1, 1f\n"
                         "  slli t0, %s, 12\n"
                         "  srli t0, t0, 12\n"
                         "  or t0, t0, %s\n"
                         "  bnez t0, %s\n"
                         "1:\n", tc_riscv32_reg_name(hi),
                         tc_riscv32_reg_name(hi), tc_riscv32_reg_name(lo),
                         fallback);
    }
}

static void riscv32_canonical_nan(TcRiscv32Emitter *emitter, int is32,
                                  unsigned id) {
    if (is32) {
        tc_riscv32_write(emitter,
                         "  srli t0, a0, 23\n"
                         "  andi t0, t0, 0xff\n"
                         "  li t1, 0xff\n"
                         "  bne t0, t1, .Lfloat_nan_done_%u\n"
                         "  slli t0, a0, 9\n"
                         "  srli t0, t0, 9\n"
                         "  beqz t0, .Lfloat_nan_done_%u\n"
                         "  li a0, 0x7fc00000\n"
                         ".Lfloat_nan_done_%u:\n", id, id, id);
    } else {
        tc_riscv32_write(emitter,
                         "  srli t0, a1, 20\n"
                         "  andi t0, t0, 0x7ff\n"
                         "  li t1, 0x7ff\n"
                         "  bne t0, t1, .Lfloat_nan_done_%u\n"
                         "  slli t0, a1, 12\n"
                         "  srli t0, t0, 12\n"
                         "  or t0, t0, a0\n"
                         "  beqz t0, .Lfloat_nan_done_%u\n"
                         "  li a0, 0\n  li a1, 0x7ff80000\n"
                         ".Lfloat_nan_done_%u:\n", id, id, id);
    }
}

static void riscv32_float_load_scratch(TcRiscv32Emitter *emitter,
                                       uint64_t offset, int is64,
                                       unsigned reg) {
    const char *mnemonic = is64 ? "fld" : "flw";
    if (offset <= 2047u) {
        tc_riscv32_write(emitter, "  %s fa%u, %llu(s0)\n", mnemonic, reg,
                         (unsigned long long)offset);
    } else {
        tc_riscv32_add_constant(emitter, TC_RISCV32_VALUE2,
                                TC_RISCV32_LOCALS, offset);
        tc_riscv32_write(emitter, "  %s fa%u, 0(%s)\n", mnemonic, reg,
                         tc_riscv32_reg_name(TC_RISCV32_VALUE2));
    }
}

static void riscv32_float_store_scratch(TcRiscv32Emitter *emitter,
                                        uint64_t offset, int is64,
                                        unsigned reg) {
    const char *mnemonic = is64 ? "fsd" : "fsw";
    if (offset <= 2047u) {
        tc_riscv32_write(emitter, "  %s fa%u, %llu(s0)\n", mnemonic, reg,
                         (unsigned long long)offset);
    } else {
        tc_riscv32_add_constant(emitter, TC_RISCV32_VALUE2,
                                TC_RISCV32_LOCALS, offset);
        tc_riscv32_write(emitter, "  %s fa%u, 0(%s)\n", mnemonic, reg,
                         tc_riscv32_reg_name(TC_RISCV32_VALUE2));
    }
}

static void riscv32_load_scratch32(TcRiscv32Emitter *emitter, uint64_t offset,
                                   unsigned reg) {
    if (offset <= 2047u) {
        tc_riscv32_write(emitter, "  lw %s, %llu(s0)\n",
                         tc_riscv32_reg_name(reg),
                         (unsigned long long)offset);
    } else {
        tc_riscv32_add_constant(emitter, TC_RISCV32_VALUE2,
                                TC_RISCV32_LOCALS, offset);
        tc_riscv32_write(emitter, "  lw %s, 0(%s)\n",
                         tc_riscv32_reg_name(reg),
                         tc_riscv32_reg_name(TC_RISCV32_VALUE2));
    }
}

static void emit_float_binop(TcRiscv32Emitter *emitter,
                             const TcInstr *instr) {
    if (instr->op != TC_MOD) {
        unsigned id = tc_riscv32_label(emitter);
        char fallback[64];
        int is32 = instr->type->tag == TC_TY_F32;
        const char *mnemonic = instr->op == TC_ADD ? "fadd" :
                               instr->op == TC_SUB ? "fsub" :
                               instr->op == TC_MUL ? "fmul" : "fdiv";
        snprintf(fallback, sizeof(fallback), ".Lfloat_fallback_%u", id);
        if (is32) {
            tc_riscv32_load_operand32(emitter, &instr->args[0].value, 13u);
            tc_riscv32_load_operand32(emitter, &instr->args[1].value, 15u);
            tc_riscv32_write(emitter, "  li a4, 0\n  li a6, 0\n");
        } else {
            tc_riscv32_load_operand64(emitter, &instr->args[0].value, 13u, 14u);
            tc_riscv32_load_operand64(emitter, &instr->args[1].value, 15u, 16u);
        }
        riscv32_check_nan(emitter, 13u, 14u, is32, fallback);
        riscv32_check_nan(emitter, 15u, 16u, is32, fallback);
        tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                              emitter->scratch_offset, 4u, 13u);
        tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                              emitter->scratch_offset + 4u, 4u, 14u);
        tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                              emitter->scratch_offset + 8u, 4u, 15u);
        tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                              emitter->scratch_offset + 12u, 4u, 16u);
        tc_riscv32_write(emitter, "  csrw fflags, zero\n");
        riscv32_float_load_scratch(emitter, emitter->scratch_offset, !is32,
                                   0u);
        riscv32_float_load_scratch(emitter, emitter->scratch_offset + 8u,
                                   !is32, 1u);
        tc_riscv32_write(emitter, "  %s.%c fa0, fa0, fa1\n", mnemonic,
                         is32 ? 's' : 'd');
        tc_riscv32_write(emitter, "  csrr t0, fflags\n  bnez t0, %s\n", fallback);
        if (is32) {
            tc_riscv32_write(emitter, "  fmv.x.w a0, fa0\n  li a1, 0\n");
        } else {
            riscv32_float_store_scratch(emitter, emitter->scratch_offset, 1,
                                        0u);
            riscv32_load_scratch32(emitter, emitter->scratch_offset, 10u);
            riscv32_load_scratch32(emitter, emitter->scratch_offset + 4u, 11u);
        }
        if (instr->mode == TC_IEEE) {
            riscv32_canonical_nan(emitter, is32, id);
        }
        tc_riscv32_write(emitter, "  j .Lfloat_done_%u\n%s:\n", id, fallback);
        tc_riscv32_arg_immediate(emitter, 0u, (uint32_t)instr->op);
        tc_riscv32_arg_immediate(emitter, 1u, (uint32_t)instr->mode);
        tc_riscv32_arg_immediate(emitter, 2u, (uint32_t)instr->type->tag);
        tc_riscv32_arg_immediate(emitter, 7u, instr->span.line);
        tc_riscv32_arg_immediate(emitter, 8u, instr->span.column);
        tc_riscv32_arg_file(emitter, 9u, &instr->span);
        tc_riscv32_emit_call0(
            emitter, instr->type->tag == TC_TY_F64 ? "tc_riscv32_float64_binop"
                                                   : "tc_riscv32_float32_binop");
        tc_riscv32_write(emitter, "  csrw fflags, zero\n.Lfloat_done_%u:\n", id);
        tc_riscv32_store_result64(emitter, instr, 10u, 11u);
        return;
    }
    tc_riscv32_arg_immediate(emitter, 0u, (uint32_t)instr->op);
    tc_riscv32_arg_immediate(emitter, 1u, (uint32_t)instr->mode);
    tc_riscv32_arg_immediate(emitter, 2u, (uint32_t)instr->type->tag);
    tc_riscv32_arg_operand(emitter, 3u, &instr->args[0].value, 0);
    tc_riscv32_arg_operand(emitter, 4u, &instr->args[0].value, 1);
    tc_riscv32_arg_operand(emitter, 5u, &instr->args[1].value, 0);
    tc_riscv32_arg_operand(emitter, 6u, &instr->args[1].value, 1);
    tc_riscv32_arg_immediate(emitter, 7u, instr->span.line);
    tc_riscv32_arg_immediate(emitter, 8u, instr->span.column);
    tc_riscv32_arg_file(emitter, 9u, &instr->span);
    tc_riscv32_emit_call0(
        emitter, instr->type->tag == TC_TY_F64 ? "tc_riscv32_float64_binop"
                                               : "tc_riscv32_float32_binop");
    tc_riscv32_store_result64(emitter, instr, 10u, 11u);
}

static void emit_float_unop(TcRiscv32Emitter *emitter,
                            const TcInstr *instr) {
    int is32 = instr->type->tag == TC_TY_F32;
    if (is32) {
        tc_riscv32_load_operand32(emitter, &instr->args[0].value, 10u);
        if (instr->op == TC_ABS) {
            tc_riscv32_write(emitter, "  slli t0, a0, 1\n  srli a0, t0, 1\n"
                                      "  li a1, 0\n");
        } else {
            tc_riscv32_write(emitter, "  li t0, 0x80000000\n  xor a0, a0, t0\n"
                                      "  li a1, 0\n");
        }
    } else {
        tc_riscv32_load_operand64(emitter, &instr->args[0].value, 10u, 11u);
        if (instr->op == TC_ABS) {
            tc_riscv32_write(emitter, "  slli t0, a1, 1\n  srli a1, t0, 1\n");
        } else {
            tc_riscv32_write(emitter, "  li t0, 0x80000000\n  xor a1, a1, t0\n");
        }
    }
    tc_riscv32_store_result64(emitter, instr, 10u, 11u);
}

static void emit_float_compare(TcRiscv32Emitter *emitter,
                               const TcInstr *instr) {
    unsigned id = tc_riscv32_label(emitter);
    char fallback[64];
    int is32 = instr->type->tag == TC_TY_F32;
    const char *mnemonic = instr->op == TC_EQ ? "feq" :
                           instr->op == TC_NE ? "feq" :
                           instr->op == TC_LT ? "flt" :
                           instr->op == TC_LE ? "fle" :
                           instr->op == TC_GT ? "flt" : "fle";
    snprintf(fallback, sizeof(fallback), ".Lfloat_cmp_fallback_%u", id);
    if (is32) {
        tc_riscv32_load_operand32(emitter, &instr->args[0].value, 12u);
        tc_riscv32_load_operand32(emitter, &instr->args[1].value, 14u);
        tc_riscv32_write(emitter, "  li a3, 0\n  li a5, 0\n");
    } else {
        tc_riscv32_load_operand64(emitter, &instr->args[0].value, 12u, 13u);
        tc_riscv32_load_operand64(emitter, &instr->args[1].value, 14u, 15u);
    }
    riscv32_check_nan(emitter, 12u, 13u, is32, fallback);
    riscv32_check_nan(emitter, 14u, 15u, is32, fallback);
    tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                          emitter->scratch_offset, 4u, 12u);
    tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                          emitter->scratch_offset + 4u, 4u, 13u);
    tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                          emitter->scratch_offset + 8u, 4u, 14u);
    tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                          emitter->scratch_offset + 12u, 4u, 15u);
    tc_riscv32_write(emitter, "  csrw fflags, zero\n");
    riscv32_float_load_scratch(emitter, emitter->scratch_offset, !is32, 0u);
    riscv32_float_load_scratch(emitter, emitter->scratch_offset + 8u, !is32,
                               1u);
    if (instr->op == TC_GT || instr->op == TC_GE) {
        tc_riscv32_write(emitter, "  %s.%c a0, fa1, fa0\n", mnemonic,
                         is32 ? 's' : 'd');
    } else {
        tc_riscv32_write(emitter, "  %s.%c a0, fa0, fa1\n", mnemonic,
                         is32 ? 's' : 'd');
    }
    tc_riscv32_write(emitter, "  csrr t0, fflags\n  bnez t0, %s\n", fallback);
    if (instr->op == TC_NE) {
        tc_riscv32_write(emitter, "  xori a0, a0, 1\n");
    }
    tc_riscv32_write(emitter, "  li a1, 0\n  j .Lfloat_cmp_done_%u\n%s:\n",
                     id, fallback);
    tc_riscv32_arg_immediate(emitter, 0u, (uint32_t)instr->op);
    tc_riscv32_arg_immediate(emitter, 1u, (uint32_t)instr->type->tag);
    tc_riscv32_emit_call0(
        emitter, instr->type->tag == TC_TY_F64 ? "tc_riscv32_float64_compare"
                                               : "tc_riscv32_float32_compare");
    tc_riscv32_write(emitter, "  csrw fflags, zero\n.Lfloat_cmp_done_%u:\n", id);
    tc_riscv32_store_result64(emitter, instr, 10u, 11u);
}

static const char *riscv32_cast_symbol(uint32_t source, uint32_t destination) {
    if (source == TC_TY_F64) {
        return destination == TC_TY_F32 ? "tc_riscv32_cast_float64_to_float32"
                                        : "tc_riscv32_cast_float64";
    }
    if (destination == TC_TY_F64) {
        return source == TC_TY_F32 ? "tc_riscv32_cast_float32_to_float64"
                                   : "tc_riscv32_cast_float64";
    }
    if (source == TC_TY_F32 || destination == TC_TY_F32) {
        return "tc_riscv32_cast_float32";
    }
    return "tc_riscv32_cast_int";
}

static void emit_cast(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    const TcType *source =
        tc_riscv32_value_type(emitter, &instr->args[0].value);
    if (source == NULL || instr->type == NULL) {
        tc_riscv32_error(emitter,
                         "cast without source or destination type");
        return;
    }
    if ((source->tag == TC_TY_F32 || source->tag == TC_TY_F64) &&
        (instr->type->tag == TC_TY_F32 || instr->type->tag == TC_TY_F64)) {
        unsigned id = tc_riscv32_label(emitter);
        char fallback[64];
        int is32 = instr->type->tag == TC_TY_F32;
        snprintf(fallback, sizeof(fallback), ".Lfloat_cast_fallback_%u", id);
        if (source->tag == instr->type->tag) {
            tc_riscv32_load_operand64(emitter, &instr->args[0].value, 10u, 11u);
        } else {
            tc_riscv32_load_operand64(emitter, &instr->args[0].value, 12u, 13u);
            riscv32_check_nan(emitter, 12u, 13u, source->tag == TC_TY_F32,
                              fallback);
            tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                                  emitter->scratch_offset, 4u, 12u);
            tc_riscv32_store_bits(emitter, TC_RISCV32_LOCALS,
                                  emitter->scratch_offset + 4u, 4u, 13u);
            tc_riscv32_write(emitter, "  csrw fflags, zero\n");
            riscv32_float_load_scratch(emitter, emitter->scratch_offset,
                                       source->tag == TC_TY_F64, 0u);
            tc_riscv32_write(emitter, "  %s fa0, fa0\n",
                             source->tag == TC_TY_F32 ? "fcvt.d.s"
                                                      : "fcvt.s.d");
            tc_riscv32_write(emitter, "  csrr t0, fflags\n  bnez t0, %s\n",
                             fallback);
            if (is32) {
                tc_riscv32_write(emitter, "  fmv.x.w a0, fa0\n  li a1, 0\n");
            } else {
                riscv32_float_store_scratch(emitter, emitter->scratch_offset,
                                            1, 0u);
                riscv32_load_scratch32(emitter, emitter->scratch_offset, 10u);
                riscv32_load_scratch32(emitter, emitter->scratch_offset + 4u,
                                       11u);
            }
            if (instr->mode == TC_IEEE) {
                riscv32_canonical_nan(emitter, is32, id);
            }
            tc_riscv32_write(emitter, "  j .Lfloat_cast_done_%u\n%s:\n",
                             id, fallback);
            tc_riscv32_arg_immediate(emitter, 0u, (uint32_t)source->tag);
            tc_riscv32_arg_immediate(emitter, 1u, (uint32_t)instr->type->tag);
            tc_riscv32_arg_operand(emitter, 2u, &instr->args[0].value, 0);
            tc_riscv32_arg_operand(emitter, 3u, &instr->args[0].value, 1);
            tc_riscv32_arg_immediate(emitter, 4u, instr->span.line);
            tc_riscv32_arg_immediate(emitter, 5u, instr->span.column);
            tc_riscv32_arg_file(emitter, 6u, &instr->span);
            tc_riscv32_emit_call0(emitter, riscv32_cast_symbol(
                (uint32_t)source->tag, (uint32_t)instr->type->tag));
            tc_riscv32_write(emitter, "  csrw fflags, zero\n"
                                      ".Lfloat_cast_done_%u:\n", id);
            tc_riscv32_store_result64(emitter, instr, 10u, 11u);
            return;
        }
        tc_riscv32_store_result64(emitter, instr, 10u, 11u);
        return;
    }
    tc_riscv32_arg_immediate(emitter, 0u, (uint32_t)source->tag);
    tc_riscv32_arg_immediate(emitter, 1u, (uint32_t)instr->type->tag);
    tc_riscv32_arg_operand(emitter, 2u, &instr->args[0].value, 0);
    tc_riscv32_arg_operand(emitter, 3u, &instr->args[0].value, 1);
    tc_riscv32_arg_immediate(emitter, 4u, instr->span.line);
    tc_riscv32_arg_immediate(emitter, 5u, instr->span.column);
    tc_riscv32_arg_file(emitter, 6u, &instr->span);
    tc_riscv32_emit_call0(emitter, riscv32_cast_symbol((uint32_t)source->tag,
                                               (uint32_t)instr->type->tag));
    tc_riscv32_store_result64(emitter, instr, 10u, 11u);
}

static void emit_trunc_bitcast(TcRiscv32Emitter *emitter,
                               const TcInstr *instr) {
    const TcType *source =
        tc_riscv32_value_type(emitter, &instr->args[0].value);
    if (source == NULL || instr->type == NULL) {
        tc_riscv32_error(emitter,
                         "conversion without source or destination");
        return;
    }
    if (instr->op == TC_BITCAST &&
        tc_riscv32_type_width(source) == tc_riscv32_type_width(instr->type) &&
        source->tag != TC_TY_BOOL && instr->type->tag != TC_TY_BOOL) {
        if (tc_riscv32_type_width(source) > 32u) {
            tc_riscv32_load_operand64(emitter, &instr->args[0].value, 10u, 11u);
        } else {
            tc_riscv32_load_operand32(emitter, &instr->args[0].value, 10u);
            tc_riscv32_write(emitter, "  li %s, 0\n",
                             tc_riscv32_reg_name(11u));
        }
        tc_riscv32_store_result64(emitter, instr, 10u, 11u);
        return;
    }
    if (instr->op == TC_TRUNC) {
        tc_riscv32_arg_immediate(emitter, 0u, (uint32_t)source->tag);
        tc_riscv32_arg_immediate(emitter, 1u, (uint32_t)instr->type->tag);
        tc_riscv32_arg_operand(emitter, 2u, &instr->args[0].value, 0);
        tc_riscv32_arg_operand(emitter, 3u, &instr->args[0].value, 1);
        tc_riscv32_emit_call0(emitter, "tc_riscv32_trunc");
    } else {
        tc_riscv32_arg_immediate(emitter, 0u, (uint32_t)instr->type->tag);
        tc_riscv32_arg_operand(emitter, 1u, &instr->args[0].value, 0);
        tc_riscv32_arg_operand(emitter, 2u, &instr->args[0].value, 1);
        tc_riscv32_emit_call0(emitter, "tc_riscv32_bitcast");
    }
    tc_riscv32_store_result64(emitter, instr, 10u, 11u);
}

/* ------------------------------------------------------------------------- */
/* Memory, pointers and functions.                                          */
/* ------------------------------------------------------------------------- */

static void emit_dst_address(TcRiscv32Emitter *emitter,
                             const TcInstr *instr, unsigned reg) {
    if (instr->dst.kind == TC_OP_DISCARD) {
        tc_riscv32_add_constant(emitter, reg, TC_RISCV32_LOCALS,
                                emitter->scratch_buffer_offset);
        return;
    }
    tc_riscv32_operand_address(emitter, &instr->dst, reg);
}

static void define_dst_range(TcRiscv32Emitter *emitter,
                             const TcInstr *instr, uint64_t size) {
    int tracked = 0;
    if (!emitter->profile->checked_build ||
        instr->dst.kind == TC_OP_DISCARD) {
        return;
    }
    if (instr->dst.kind == TC_OP_VREG &&
        tc_riscv32_slot_is_object(&emitter->slots[instr->dst.vreg])) {
        tracked = 1;
    } else if (instr->dst.kind == TC_OP_FIELD &&
               tc_riscv32_slot_is_object(
                   &emitter->slots[instr->dst.field.base])) {
        tracked = 1;
    }
    if (!tracked) {
        return;
    }
    tc_riscv32_operand_address(emitter, &instr->dst, TC_RISCV32_TMP0);
    tc_riscv32_define_range(emitter, TC_RISCV32_TMP0, size);
}

static void emit_load(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    int ok = 0;
    uint64_t size = tc_riscv32_type_size(emitter->ir, instr->type, &ok);
    uint32_t type_id = tc_riscv32_type_id(emitter, instr->type);
    uint32_t flags = instr->mode == TC_VOLATILE ? TC_RT_ACCESS_VOLATILE : 0;
    if (!ok) {
        tc_riscv32_error(emitter, "load of an incomplete type");
        return;
    }
    emit_dst_address(emitter, instr, 10u);
    tc_riscv32_arg_operand(emitter, 1u, &instr->args[0].value, 0);
    tc_riscv32_arg_immediate(emitter, 2u, (uint32_t)size);
    tc_riscv32_arg_immediate(emitter, 3u, flags);
    tc_riscv32_arg_immediate(emitter, 4u, type_id);
    tc_riscv32_arg_immediate(emitter, 5u, instr->span.line);
    tc_riscv32_arg_immediate(emitter, 6u, instr->span.column);
    tc_riscv32_arg_file(emitter, 7u, &instr->span);
    tc_riscv32_emit_call0(emitter, TC_RT_SYM_LOAD);
    if (instr->dst.kind != TC_OP_DISCARD && instr->type->tag == TC_TY_BOOL) {
        emit_dst_address(emitter, instr, TC_RISCV32_TMP0);
        tc_riscv32_write(emitter, "  lbu a0, 0(%s)\n",
                         tc_riscv32_reg_name(TC_RISCV32_TMP0));
        tc_riscv32_normalize_bool(emitter, 10u);
        tc_riscv32_write(emitter, "  sb a0, 0(%s)\n",
                         tc_riscv32_reg_name(TC_RISCV32_TMP0));
    }
    if (instr->dst.kind != TC_OP_DISCARD) {
        define_dst_range(emitter, instr, size);
    }
}

static void emit_store(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    int ok = 0;
    uint64_t size = tc_riscv32_type_size(emitter->ir, instr->type, &ok);
    uint32_t type_id = tc_riscv32_type_id(emitter, instr->type);
    uint32_t flags = instr->mode == TC_VOLATILE ? TC_RT_ACCESS_VOLATILE : 0;
    if (!ok) {
        tc_riscv32_error(emitter, "store of an incomplete type");
        return;
    }
    if (instr->type->tag == TC_TY_BOOL) {
        tc_riscv32_operand_address(emitter, &instr->args[1].value,
                                   TC_RISCV32_TMP0);
        tc_riscv32_write(emitter, "  lbu a0, 0(%s)\n",
                         tc_riscv32_reg_name(TC_RISCV32_TMP0));
        tc_riscv32_normalize_bool(emitter, 10u);
        tc_riscv32_add_constant(emitter, TC_RISCV32_TMP0,
                                TC_RISCV32_LOCALS,
                                emitter->scratch_offset);
        tc_riscv32_write(emitter, "  sb a0, 0(%s)\n",
                         tc_riscv32_reg_name(TC_RISCV32_TMP0));
        tc_riscv32_arg_reg(emitter, 1u, TC_RISCV32_TMP0);
        tc_riscv32_arg_operand(emitter, 0u, &instr->args[0].value, 0);
    } else {
        tc_riscv32_arg_operand(emitter, 0u, &instr->args[0].value, 0);
        tc_riscv32_arg_address(emitter, 1u, &instr->args[1].value);
    }
    tc_riscv32_arg_immediate(emitter, 2u, (uint32_t)size);
    tc_riscv32_arg_immediate(emitter, 3u, flags);
    tc_riscv32_arg_immediate(emitter, 4u, type_id);
    tc_riscv32_arg_immediate(emitter, 5u, instr->span.line);
    tc_riscv32_arg_immediate(emitter, 6u, instr->span.column);
    tc_riscv32_arg_file(emitter, 7u, &instr->span);
    tc_riscv32_emit_call0(emitter, TC_RT_SYM_STORE);
}

static void emit_memmove(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    int ok = 0;
    uint64_t element = tc_riscv32_type_size(emitter->ir, instr->type, &ok);
    uint32_t type_id = tc_riscv32_type_id(emitter, instr->type);
    if (!ok) {
        tc_riscv32_error(emitter, "memmove of an incomplete type");
        return;
    }
    tc_riscv32_arg_operand(emitter, 0u, &instr->args[0].value, 0);
    tc_riscv32_arg_operand(emitter, 1u, &instr->args[1].value, 0);
    tc_riscv32_arg_operand(emitter, 2u, &instr->args[2].value, 0);
    tc_riscv32_arg_immediate(emitter, 3u, (uint32_t)element);
    tc_riscv32_arg_immediate(emitter, 4u, type_id);
    tc_riscv32_arg_immediate(emitter, 5u, instr->span.line);
    tc_riscv32_arg_immediate(emitter, 6u, instr->span.column);
    tc_riscv32_arg_file(emitter, 7u, &instr->span);
    tc_riscv32_emit_call0(emitter, TC_RT_SYM_MEMMOVE);
}

static void emit_addr(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    tc_riscv32_operand_address(emitter, &instr->args[0].value, 10u);
    tc_riscv32_move_immediate(emitter, 11u, 0u);
    tc_riscv32_store_result64(emitter, instr, 10u, 11u);
}

static void emit_ptr_arith(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    int ok = 0;
    uint64_t element = tc_riscv32_type_size(emitter->ir, instr->type, &ok);
    uint32_t type_id = tc_riscv32_type_id(emitter, instr->type);
    if (!ok) {
        tc_riscv32_error(emitter,
                         "pointer arithmetic on an incomplete type");
        return;
    }
    tc_riscv32_arg_operand(emitter, 0u, &instr->args[0].value, 0);
    tc_riscv32_arg_operand(emitter, 1u, &instr->args[1].value, 0);
    tc_riscv32_arg_immediate(emitter, 2u, (uint32_t)element);
    tc_riscv32_arg_immediate(emitter, 3u,
                             instr->op == TC_PTRADD ? 1u : 0u);
    tc_riscv32_arg_immediate(emitter, 4u, type_id);
    tc_riscv32_arg_immediate(emitter, 5u, instr->span.line);
    tc_riscv32_arg_immediate(emitter, 6u, instr->span.column);
    tc_riscv32_arg_file(emitter, 7u, &instr->span);
    tc_riscv32_emit_call0(emitter, TC_RT_SYM_PTRADD);
    tc_riscv32_store_result64(emitter, instr, 10u, 11u);
}

static void emit_ptrdiff(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    tc_riscv32_arg_operand(emitter, 0u, &instr->args[0].value, 0);
    tc_riscv32_arg_operand(emitter, 1u, &instr->args[1].value, 0);
    tc_riscv32_arg_immediate(emitter, 2u, instr->span.line);
    tc_riscv32_arg_immediate(emitter, 3u, instr->span.column);
    tc_riscv32_arg_file(emitter, 4u, &instr->span);
    tc_riscv32_emit_call0(emitter, TC_RT_SYM_PTRDIFF);
    tc_riscv32_store_result64(emitter, instr, 10u, 11u);
}

static void emit_value_compare(TcRiscv32Emitter *emitter,
                               const TcInstr *instr) {
    const char *branch;
    unsigned id = tc_riscv32_label(emitter);
    tc_riscv32_load_operand32(emitter, &instr->args[0].value, 10u);
    tc_riscv32_load_operand32(emitter, &instr->args[1].value, 11u);
    switch (instr->op) {
    case TC_PTREQ:
    case TC_FUNCEQ:
        branch = "beq";
        break;
    case TC_PTRNE:
    case TC_FUNCNE:
        branch = "bne";
        break;
    case TC_PTRLT:
        branch = "bltu";
        break;
    case TC_PTRLE:
        branch = "bgeu"; /* a1 >= a0  <=>  a0 <= a1 */
        break;
    case TC_PTRGT:
        branch = "bltu"; /* swap operands below */
        break;
    case TC_PTRGE:
        branch = "bgeu";
        break;
    default:
        tc_riscv32_error(emitter, "invalid pointer comparison");
        return;
    }
    tc_riscv32_write(emitter, "  li a2, 0\n");
    if (instr->op == TC_PTRLE) {
        tc_riscv32_write(emitter, "  bgeu a1, a0, .Lcmp_true_%u\n", id);
    } else if (instr->op == TC_PTRGT) {
        tc_riscv32_write(emitter, "  bltu a1, a0, .Lcmp_true_%u\n", id);
    } else {
        tc_riscv32_write(emitter, "  %s a0, a1, .Lcmp_true_%u\n", branch,
                         id);
    }
    tc_riscv32_write(emitter, "  j .Lcmp_done_%u\n"
                              ".Lcmp_true_%u:\n  li a2, 1\n"
                              ".Lcmp_done_%u:\n",
                     id, id, id);
    tc_riscv32_store_result64(emitter, instr, 12u, 0u);
}

static void emit_funcaddr(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    uint32_t func_id;
    if (instr->nargs < 1 || instr->args[0].value.kind != TC_OP_FUNC) {
        tc_riscv32_error(emitter, "funcaddr without a function operand");
        return;
    }
    func_id = instr->args[0].value.func;
    if (func_id >= emitter->ir->nfuncs) {
        tc_riscv32_error(emitter, "funcaddr of an invalid function");
        return;
    }
    {
        char symbol[64];
        snprintf(symbol, sizeof(symbol), "tc_function_%u",
                 (unsigned)func_id);
        tc_riscv32_load_symbol(emitter, 10u, symbol);
    }
    tc_riscv32_move_immediate(emitter, 11u, 0u);
    tc_riscv32_store_result64(emitter, instr, 10u, 11u);
}

/* ------------------------------------------------------------------------- */
/* Calls.                                                                    */
/* ------------------------------------------------------------------------- */

static void emit_depth_enter(TcRiscv32Emitter *emitter,
                             const TcSpan *span) {
    unsigned id = tc_riscv32_label(emitter);
    tc_riscv32_load_symbol(emitter, TC_RISCV32_TMP0,
                           TC_RT_SYM_CALL_DEPTH);
    tc_riscv32_write(emitter, "  lw %s, 0(%s)\n",
                     tc_riscv32_reg_name(TC_RISCV32_VALUE0),
                     tc_riscv32_reg_name(TC_RISCV32_TMP0));
    tc_riscv32_move_immediate(emitter, TC_RISCV32_VALUE1,
                              emitter->profile->depth_D);
    tc_riscv32_write(emitter, "  bltu %s, %s, .Ldepth_ok_%u\n",
                     tc_riscv32_reg_name(TC_RISCV32_VALUE0),
                     tc_riscv32_reg_name(TC_RISCV32_VALUE1), id);
    tc_riscv32_trap(emitter, span, TC_EK_STACK_OVERFLOW);
    tc_riscv32_write(emitter, ".Ldepth_ok_%u:\n"
                              "  addi %s, %s, 1\n"
                              "  sw %s, 0(%s)\n",
                     id, tc_riscv32_reg_name(TC_RISCV32_VALUE0),
                     tc_riscv32_reg_name(TC_RISCV32_VALUE0),
                     tc_riscv32_reg_name(TC_RISCV32_VALUE0),
                     tc_riscv32_reg_name(TC_RISCV32_TMP0));
}

static void emit_depth_leave(TcRiscv32Emitter *emitter) {
    tc_riscv32_load_symbol(emitter, TC_RISCV32_TMP0,
                           TC_RT_SYM_CALL_DEPTH);
    tc_riscv32_write(emitter, "  lw %s, 0(%s)\n"
                              "  addi %s, %s, -1\n"
                              "  sw %s, 0(%s)\n",
                     tc_riscv32_reg_name(TC_RISCV32_VALUE0),
                     tc_riscv32_reg_name(TC_RISCV32_TMP0),
                     tc_riscv32_reg_name(TC_RISCV32_VALUE0),
                     tc_riscv32_reg_name(TC_RISCV32_VALUE0),
                     tc_riscv32_reg_name(TC_RISCV32_VALUE0),
                     tc_riscv32_reg_name(TC_RISCV32_TMP0));
}

static void store_call_result(TcRiscv32Emitter *emitter,
                              const TcInstr *instr, const TcType *ret,
                              TcRiscv32RetPlan *plan) {
    int ok = 0;
    uint64_t size;
    if (ret == NULL || ret->tag == TC_TY_VOID) {
        return;
    }
    size = tc_riscv32_type_size(emitter->ir, ret, &ok);
    if (!ok) {
        return;
    }
    if (plan->kind == TC_RISCV32_RET_INDIRECT) {
        /* The callee wrote into the provided buffer. */
        if (emitter->profile->checked_build &&
            instr->dst.kind != TC_OP_DISCARD) {
            define_dst_range(emitter, instr, size);
        }
        return;
    }
    if (instr->dst.kind == TC_OP_DISCARD) {
        return;
    }
    if (ret->tag == TC_TY_STRUCT) {
        tc_riscv32_operand_address(emitter, &instr->dst, TC_RISCV32_TMP0);
        if (size <= 4u) {
            tc_riscv32_store_bits(emitter, TC_RISCV32_TMP0, 0,
                                  (unsigned)size, 10u);
        } else {
            tc_riscv32_store_bits(emitter, TC_RISCV32_TMP0, 0, 4u, 10u);
            tc_riscv32_store_bits(emitter, TC_RISCV32_TMP0, 4,
                                  (unsigned)(size - 4u), 11u);
        }
        if (emitter->profile->checked_build) {
            define_dst_range(emitter, instr, size);
        }
        return;
    }
    tc_riscv32_store_result64(emitter, instr, 10u, 11u);
}

static void emit_call(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    const TcType **params = NULL;
    size_t nparams = 0;
    const TcType *ret = NULL;
    TcRiscv32ArgPlan plan;
    TcRiscv32RetPlan ret_plan;
    size_t i;
    int indirect = instr->op == TC_CALL_INDIRECT;
    uint32_t func_id = 0;
    uint64_t *ref_offsets = NULL;
    tc_riscv32_function_signature(emitter, instr, &params, &nparams, &ret);
    if (emitter->failed) {
        emitter->alloc->free(emitter->alloc->ctx, params);
        return;
    }
    if (indirect) {
        if (instr->nargs - 1u != nparams) {
            tc_riscv32_error(emitter,
                             "call_indirect argument count mismatch");
            emitter->alloc->free(emitter->alloc->ctx, params);
            return;
        }
    } else {
        if (instr->nargs < 1 || instr->args[0].value.kind != TC_OP_FUNC) {
            tc_riscv32_error(emitter,
                             "direct call without a function operand");
            emitter->alloc->free(emitter->alloc->ctx, params);
            return;
        }
        func_id = instr->args[0].value.func;
        if (instr->nargs - 1u != nparams) {
            tc_riscv32_error(emitter, "call argument count mismatch");
            emitter->alloc->free(emitter->alloc->ctx, params);
            return;
        }
    }
    tc_riscv32_plan_return(emitter, ret, &ret_plan);
    tc_riscv32_plan_arguments(
        emitter, params, nparams,
        ret_plan.kind == TC_RISCV32_RET_INDIRECT ? 1 : 0, &plan);
    if (emitter->failed) {
        emitter->alloc->free(emitter->alloc->ctx, params);
        tc_riscv32_free_argument_plan(&plan);
        return;
    }
    if (nparams != 0) {
        ref_offsets = (uint64_t *)tc_allocator_calloc(emitter->alloc, nparams, sizeof(*ref_offsets));
        if (ref_offsets == NULL) {
            tc_riscv32_oom(emitter, "out of memory");
            emitter->alloc->free(emitter->alloc->ctx, params);
            tc_riscv32_free_argument_plan(&plan);
            return;
        }
    }
    /* Stack-resident portions and by-reference copies first: memcpy clobbers
     * a0-a2, so no register argument may be live yet. */
    {
        uint64_t ref_cursor = 0;
        for (i = 0; i < nparams; i++) {
            const TcRiscv32ArgSlot *loc = &plan.slots[i];
            const TcArg *arg = &instr->args[i + 1u];
            if (loc->by_reference) {
                ref_cursor = (ref_cursor + 7u) & ~UINT64_C(7);
                ref_offsets[i] = ref_cursor;
                tc_riscv32_add_constant(
                    emitter, 10u, TC_RISCV32_LOCALS,
                    emitter->call_area_offset + ref_cursor);
                tc_riscv32_operand_address(emitter, &arg->value, 11u);
                tc_riscv32_move_immediate(emitter, 12u,
                                          (uint32_t)loc->size);
                tc_riscv32_write(emitter, "  call memcpy\n");
                ref_cursor += (loc->size + 7u) & ~UINT64_C(7);
                continue;
            }
            if (loc->struct_value &&
                loc->kind == TC_RISCV32_ARG_STACK) {
                tc_riscv32_add_constant(emitter, 10u, TC_RISCV32_SP,
                                        loc->stack_offset);
                tc_riscv32_operand_address(emitter, &arg->value, 11u);
                tc_riscv32_move_immediate(emitter, 12u,
                                          (uint32_t)loc->size);
                tc_riscv32_write(emitter, "  call memcpy\n");
                continue;
            }
            if (loc->struct_value && loc->kind == TC_RISCV32_ARG_REG &&
                loc->stack_words != 0) {
                uint64_t bytes = loc->size - loc->stack_byte_offset;
                tc_riscv32_add_constant(emitter, 10u, TC_RISCV32_SP,
                                        loc->stack_offset);
                tc_riscv32_operand_address(emitter, &arg->value, 11u);
                tc_riscv32_add_constant(emitter, 11u, 11u,
                                        loc->stack_byte_offset);
                tc_riscv32_move_immediate(emitter, 12u, (uint32_t)bytes);
                tc_riscv32_write(emitter, "  call memcpy\n");
                continue;
            }
            if (loc->is64 && !loc->split64 &&
                loc->kind == TC_RISCV32_ARG_STACK) {
                tc_riscv32_load_operand64(emitter, &arg->value,
                                          TC_RISCV32_VALUE0,
                                          TC_RISCV32_VALUE1);
                store_word_sp(emitter, loc->stack_offset,
                              TC_RISCV32_VALUE0);
                store_word_sp(emitter, loc->stack_offset + 4u,
                              TC_RISCV32_VALUE1);
                continue;
            }
            if (!loc->is64 && !loc->struct_value &&
                loc->kind == TC_RISCV32_ARG_STACK) {
                tc_riscv32_load_operand32(emitter, &arg->value,
                                          TC_RISCV32_VALUE0);
                if (is_signed_narrow(params[i])) {
                    tc_riscv32_sign_extend_narrow(
                        emitter, TC_RISCV32_VALUE0, params[i]);
                }
                store_word_sp(emitter, loc->stack_offset,
                              TC_RISCV32_VALUE0);
                continue;
            }
        }
    }
    if (ret_plan.kind == TC_RISCV32_RET_INDIRECT) {
        if (instr->dst.kind == TC_OP_DISCARD) {
            tc_riscv32_add_constant(emitter, 10u, TC_RISCV32_LOCALS,
                                    emitter->scratch_buffer_offset);
        } else {
            tc_riscv32_operand_address(emitter, &instr->dst, 10u);
        }
    }
    /* Register arguments. */
    for (i = 0; i < nparams; i++) {
        const TcRiscv32ArgSlot *loc = &plan.slots[i];
        const TcArg *arg = &instr->args[i + 1u];
        unsigned reg = 10u + loc->reg;
        if (loc->by_reference) {
            tc_riscv32_add_constant(
                emitter, TC_RISCV32_TMP0, TC_RISCV32_LOCALS,
                emitter->call_area_offset + ref_offsets[i]);
            if (loc->kind == TC_RISCV32_ARG_REG) {
                tc_riscv32_write(emitter, "  mv %s, %s\n", tc_riscv32_reg_name(reg),
                                 tc_riscv32_reg_name(TC_RISCV32_TMP0));
            } else {
                store_word_sp(emitter, loc->stack_offset,
                              TC_RISCV32_TMP0);
            }
            continue;
        }
        if (loc->struct_value) {
            unsigned k;
            for (k = 0; k < loc->reg_words; k++) {
                uint64_t offset = (uint64_t)k * 4u;
                uint64_t remaining = loc->size - offset;
                unsigned bytes = remaining >= 4u ? 4u
                                                 : (unsigned)remaining;
                tc_riscv32_operand_address(emitter, &arg->value,
                                           TC_RISCV32_TMP0);
                if (offset != 0) {
                    tc_riscv32_add_constant(emitter, TC_RISCV32_TMP1,
                                            TC_RISCV32_TMP0, offset);
                } else {
                    tc_riscv32_write(emitter, "  mv %s, %s\n",
                                     tc_riscv32_reg_name(TC_RISCV32_TMP1),
                                     tc_riscv32_reg_name(TC_RISCV32_TMP0));
                }
                tc_riscv32_load_bits(emitter, TC_RISCV32_TMP1, 0, bytes,
                                     10u + loc->reg + k);
            }
            continue;
        }
        if (loc->kind != TC_RISCV32_ARG_REG) {
            continue;
        }
        if (loc->is64) {
            if (loc->split64) {
                /* Only a7 is available: load the low word there and pass the
                 * high word on the stack through a scratch register. */
                tc_riscv32_load_operand64(emitter, &arg->value, reg,
                                          TC_RISCV32_VALUE1);
                store_word_sp(emitter, loc->stack_offset,
                              TC_RISCV32_VALUE1);
            } else {
                tc_riscv32_load_operand64(emitter, &arg->value, reg,
                                          reg + 1u);
            }
        } else {
            tc_riscv32_load_operand32(emitter, &arg->value, reg);
            if (is_signed_narrow(params[i])) {
                tc_riscv32_sign_extend_narrow(emitter, reg, params[i]);
            }
        }
    }
    /* A null function pointer takes priority over call-depth overflow. */
    if (indirect) {
        unsigned id = tc_riscv32_label(emitter);
        tc_riscv32_load_operand32(emitter, &instr->args[0].value,
                                  TC_RISCV32_TMP1);
        tc_riscv32_write(emitter, "  bne %s, zero, .Lfp_ok_%u\n",
                         tc_riscv32_reg_name(TC_RISCV32_TMP1), id);
        tc_riscv32_trap(emitter, &instr->span,
                        TC_EK_NULL_FUNCTION_POINTER);
        tc_riscv32_write(emitter, ".Lfp_ok_%u:\n", id);
    }
    emit_depth_enter(emitter, &instr->span);
    if (indirect) {
        tc_riscv32_write(emitter, "  jalr ra, 0(%s)\n",
                         tc_riscv32_reg_name(TC_RISCV32_TMP1));
    } else {
        tc_riscv32_write(emitter, "  call tc_function_%u\n",
                         (unsigned)func_id);
    }
    emit_depth_leave(emitter);
    store_call_result(emitter, instr, ret, &ret_plan);
    emitter->alloc->free(emitter->alloc->ctx, ref_offsets);
    emitter->alloc->free(emitter->alloc->ctx, params);
    tc_riscv32_free_argument_plan(&plan);
}

/* ------------------------------------------------------------------------- */
/* Aggregates.                                                               */
/* ------------------------------------------------------------------------- */

static const TcField *make_field_for_arg(TcRiscv32Emitter *emitter,
                                         const TcStructDef *def,
                                         const TcArg *arg, size_t index) {
    if (arg->name == NULL) {
        if (index >= def->nfields) {
            return NULL;
        }
        return &def->fields[index];
    }
    {
        size_t i;
        for (i = 0; i < def->nfields; i++) {
            if (def->fields[i].name != NULL &&
                strcmp(def->fields[i].name, arg->name) == 0) {
                return &def->fields[i];
            }
        }
    }
    (void)emitter;
    return NULL;
}

static void emit_make(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    const TcStructDef *def =
        tc_riscv32_struct_def(emitter->ir, instr->type);
    int ok = 0;
    uint64_t size = tc_riscv32_type_size(emitter->ir, instr->type, &ok);
    size_t i;
    if (def == NULL || !ok) {
        tc_riscv32_error(emitter, "make of an incomplete struct type");
        return;
    }
    emit_dst_address(emitter, instr, 10u);
    tc_riscv32_write(emitter, "  li a1, 0\n");
    tc_riscv32_move_immediate(emitter, 12u, (uint32_t)size);
    tc_riscv32_write(emitter, "  call memset\n");
    for (i = 0; i < instr->nargs; i++) {
        const TcArg *arg = &instr->args[i];
        const TcField *field =
            make_field_for_arg(emitter, def, arg, i);
        const TcType *field_type;
        unsigned width;
        int field_ok = 0;
        uint64_t field_size;
        if (field == NULL) {
            tc_riscv32_error(emitter,
                             "make field does not match the struct");
            return;
        }
        field_type = field->type;
        width = tc_riscv32_type_width(field_type);
        field_size =
            tc_riscv32_type_size(emitter->ir, field_type, &field_ok);
        if (!field_ok) {
            tc_riscv32_error(emitter,
                             "make field has an incomplete type");
            return;
        }
        if (field_type->tag == TC_TY_STRUCT) {
            if (arg->value.kind == TC_OP_CONST) {
                tc_riscv32_error(emitter,
                                 "aggregate make field is a literal");
                return;
            }
            emit_dst_address(emitter, instr, 10u);
            if (field->offset != 0) {
                tc_riscv32_add_constant(emitter, 10u, 10u, field->offset);
            }
            tc_riscv32_operand_address(emitter, &arg->value, 11u);
            tc_riscv32_move_immediate(emitter, 12u,
                                      (uint32_t)field_size);
            tc_riscv32_write(emitter, "  call memcpy\n");
        } else {
            tc_riscv32_load_operand64(emitter, &arg->value,
                                      TC_RISCV32_VALUE0,
                                      TC_RISCV32_VALUE1);
            if (field_type->tag == TC_TY_BOOL) {
                tc_riscv32_normalize_bool(emitter, TC_RISCV32_VALUE0);
            } else if (width < 32u) {
                tc_riscv32_mask_register(emitter, TC_RISCV32_VALUE0,
                                         field_type);
            }
            emit_dst_address(emitter, instr, TC_RISCV32_TMP0);
            if (field->offset != 0) {
                tc_riscv32_add_constant(emitter, TC_RISCV32_TMP0,
                                        TC_RISCV32_TMP0, field->offset);
            }
            if (width > 32u) {
                tc_riscv32_store_bits(emitter, TC_RISCV32_TMP0, 0, 4u,
                                      TC_RISCV32_VALUE0);
                tc_riscv32_store_bits(emitter, TC_RISCV32_TMP0, 4, 4u,
                                      TC_RISCV32_VALUE1);
            } else {
                tc_riscv32_store_bits(
                    emitter, TC_RISCV32_TMP0, 0,
                    width >= 32u ? 4u : width / 8u,
                    TC_RISCV32_VALUE0);
            }
        }
    }
    if (emitter->profile->checked_build &&
        instr->dst.kind != TC_OP_DISCARD) {
        define_dst_range(emitter, instr, size);
    }
}

static void emit_copy(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    const TcType *type = instr->type;
    int ok = 0;
    uint64_t size;
    if (type == NULL) {
        tc_riscv32_error(emitter, "copy without a type");
        return;
    }
    size = tc_riscv32_type_size(emitter->ir, type, &ok);
    if (!ok) {
        tc_riscv32_error(emitter, "copy of an incomplete type");
        return;
    }
    if (type->tag == TC_TY_STRUCT) {
        emit_dst_address(emitter, instr, 10u);
        tc_riscv32_operand_address(emitter, &instr->args[0].value, 11u);
        tc_riscv32_copy_bytes(emitter, 11u, 10u, size);
        if (emitter->profile->checked_build) {
            define_dst_range(emitter, instr, size);
        }
        return;
    }
    tc_riscv32_load_operand64(emitter, &instr->args[0].value, 10u, 11u);
    if (type->tag == TC_TY_BOOL) {
        tc_riscv32_normalize_bool(emitter, 10u);
    } else if (tc_riscv32_type_width(type) < 32u) {
        tc_riscv32_mask_register(emitter, 10u, type);
    }
    tc_riscv32_store_result64(emitter, instr, 10u, 11u);
}

/* ------------------------------------------------------------------------- */
/* Control flow, return and I/O.                                             */
/* ------------------------------------------------------------------------- */

static void emit_long_jump_target(TcRiscv32Emitter *emitter,
                                   const char *target) {
    unsigned id = tc_riscv32_label(emitter);
    tc_riscv32_write(emitter, ".Llong_%u:\n", id);
    tc_riscv32_write(emitter, "  auipc t0, %%pcrel_hi(%s)\n", target);
    tc_riscv32_write(emitter,
                     "  jalr x0, %%pcrel_lo(.Llong_%u)(t0)\n", id);
}

static void emit_long_jump_block(TcRiscv32Emitter *emitter,
                                 size_t unit_index, unsigned block) {
    char target[64];
    snprintf(target, sizeof(target), ".L%zu_block%u", unit_index, block);
    emit_long_jump_target(emitter, target);
}

static void emit_branch(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    if (instr->args[0].value.kind != TC_OP_LABEL ||
        instr->args[0].value.label >= emitter->unit->nblocks) {
        tc_riscv32_error(emitter, "invalid branch label");
        return;
    }
    emit_long_jump_block(emitter, emitter->unit_index,
                         instr->args[0].value.label);
}

static void emit_branch_if(TcRiscv32Emitter *emitter,
                           const TcInstr *instr) {
    if (instr->args[1].value.kind != TC_OP_LABEL ||
        instr->args[1].value.label >= emitter->unit->nblocks) {
        tc_riscv32_error(emitter,
                         "invalid conditional branch label");
        return;
    }
    tc_riscv32_load_operand32(emitter, &instr->args[0].value, 10u);
    {
        unsigned id = tc_riscv32_label(emitter);
        tc_riscv32_write(emitter, "  beq a0, zero, .Lbrif_skip_%u\n", id);
        emit_long_jump_block(emitter, emitter->unit_index,
                             instr->args[1].value.label);
        tc_riscv32_write(emitter, ".Lbrif_skip_%u:\n", id);
    }
}

static void emit_switch(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    const TcType *type =
        tc_riscv32_value_type(emitter, &instr->args[0].value);
    size_t ntargets = instr->ntargets;
    size_t i;
    unsigned id = tc_riscv32_label(emitter);
    unsigned width = tc_riscv32_type_width(type);
    size_t ndispatch;
    if (!tc_type_is_integer(type) || ntargets == 0) {
        tc_riscv32_error(emitter,
                         "switch requires an integer selector and default");
        return;
    }
    ndispatch = ntargets - 1u;
    tc_riscv32_load_operand64(emitter, &instr->args[0].value, 10u, 11u);
    if (width > 32u) {
        unsigned low = tc_riscv32_label(emitter);
        tc_riscv32_write(emitter,
                         "  beq a1, zero, .Lswitch_low_%u\n", low);
        emit_long_jump_block(emitter, emitter->unit_index,
                             instr->switch_targets[ntargets - 1u]);
        tc_riscv32_write(emitter, ".Lswitch_low_%u:\n", low);
    }
    if (ndispatch == 0) {
        emit_long_jump_block(emitter, emitter->unit_index,
                             instr->switch_targets[ntargets - 1u]);
    } else {
        unsigned in_range;
        tc_riscv32_move_immediate(emitter, 12u, (uint32_t)ndispatch);
        in_range = tc_riscv32_label(emitter);
        tc_riscv32_write(emitter,
                         "  bltu a0, a2, .Lswitch_inrange_%u\n",
                         in_range);
        emit_long_jump_block(emitter, emitter->unit_index,
                             instr->switch_targets[ntargets - 1u]);
        tc_riscv32_write(emitter, ".Lswitch_inrange_%u:\n", in_range);
        for (i = 0; i < ndispatch; i++) {
            unsigned next;
            tc_riscv32_move_immediate(emitter, 12u, (uint32_t)i);
            next = tc_riscv32_label(emitter);
            tc_riscv32_write(emitter,
                             "  bne a0, a2, .Lswitch_next_%u\n", next);
            emit_long_jump_block(emitter, emitter->unit_index,
                                 instr->switch_targets[i]);
            tc_riscv32_write(emitter, ".Lswitch_next_%u:\n", next);
        }
        emit_long_jump_block(emitter, emitter->unit_index,
                             instr->switch_targets[ntargets - 1u]);
    }
    tc_riscv32_write(emitter, ".Lswitch_default_%u:\n", id);
    emit_long_jump_block(emitter, emitter->unit_index,
                         instr->switch_targets[ntargets - 1u]);
    for (i = 0; i < ndispatch; i++) {
        tc_riscv32_write(emitter, ".Lswitch_case_%u_%zu:\n", id, i);
        emit_long_jump_block(emitter, emitter->unit_index,
                             instr->switch_targets[i]);
    }
}

static void emit_return(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    const TcType *ret = NULL;
    TcRiscv32RetPlan plan;
    if (emitter->unit->func_id != TC_UNIT_TOP_LEVEL &&
        emitter->unit->func_id < emitter->ir->nfuncs) {
        ret = emitter->ir->funcs[emitter->unit->func_id].sig.ret;
    }
    if (instr->nargs == 0) {
        char target[64];
        snprintf(target, sizeof(target), ".Lreturn_%zu",
                 emitter->unit_index);
        emit_long_jump_target(emitter, target);
        return;
    }
    if (ret == NULL || ret->tag == TC_TY_VOID) {
        tc_riscv32_error(emitter, "return value in a void unit");
        return;
    }
    tc_riscv32_plan_return(emitter, ret, &plan);
    {
        const TcOperand *value = &instr->args[0].value;
        int ok = 0;
        uint64_t size = tc_riscv32_type_size(emitter->ir, ret, &ok);
        if (!ok) {
            tc_riscv32_error(emitter,
                             "return of an incomplete type");
            return;
        }
        if (plan.kind == TC_RISCV32_RET_WORD &&
            ret->tag != TC_TY_STRUCT) {
            tc_riscv32_load_operand64(emitter, value, 10u, 11u);
            if (ret->tag == TC_TY_BOOL) {
                tc_riscv32_normalize_bool(emitter, 10u);
            } else if (tc_riscv32_type_width(ret) < 32u) {
                if (tc_type_is_signed_integer(ret)) {
                    tc_riscv32_sign_extend_narrow(emitter, 10u, ret);
                } else {
                    tc_riscv32_mask_register(emitter, 10u, ret);
                }
            }
        } else if (plan.kind == TC_RISCV32_RET_PAIR &&
                   ret->tag != TC_TY_STRUCT) {
            tc_riscv32_load_operand64(emitter, value, 10u, 11u);
        } else if (plan.kind == TC_RISCV32_RET_WORD) {
            tc_riscv32_operand_address(emitter, value, TC_RISCV32_TMP0);
            tc_riscv32_load_bits(emitter, TC_RISCV32_TMP0, 0,
                                 (unsigned)size, 10u);
        } else if (plan.kind == TC_RISCV32_RET_PAIR) {
            tc_riscv32_operand_address(emitter, value, TC_RISCV32_TMP0);
            tc_riscv32_load_bits(emitter, TC_RISCV32_TMP0, 0, 4u, 10u);
            tc_riscv32_load_bits(emitter, TC_RISCV32_TMP0, 4,
                                 (unsigned)(size - 4u), 11u);
        } else {
            /* Indirect result: copy through the saved hidden pointer; the
             * memcpy return value is that pointer. */
            tc_riscv32_load_bits(emitter, TC_RISCV32_LOCALS,
                                 emitter->sret_offset, 4u,
                                 TC_RISCV32_TMP0);
            tc_riscv32_operand_address(emitter, value, TC_RISCV32_TMP1);
            tc_riscv32_write(emitter, "  mv a0, %s\n",
                             tc_riscv32_reg_name(TC_RISCV32_TMP0));
            tc_riscv32_write(emitter, "  mv a1, %s\n",
                             tc_riscv32_reg_name(TC_RISCV32_TMP1));
            tc_riscv32_move_immediate(emitter, 12u, (uint32_t)size);
            tc_riscv32_write(emitter, "  call memcpy\n");
        }
    }
    {
        char target[64];
        snprintf(target, sizeof(target), ".Lreturn_%zu",
                 emitter->unit_index);
        emit_long_jump_target(emitter, target);
    }
}

static void emit_read(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    unsigned id = tc_riscv32_label(emitter);
    unsigned width = tc_riscv32_type_width(instr->type);
    int ok = 0;
    uint64_t size = tc_riscv32_type_size(emitter->ir, instr->type, &ok);
    if (!ok) {
        tc_riscv32_error(emitter, "read of an incomplete type");
        return;
    }
    tc_riscv32_arg_immediate(emitter, 0u, (uint32_t)instr->type->tag);
    tc_riscv32_add_constant(emitter, 11u, TC_RISCV32_LOCALS,
                            emitter->read_scratch_offset);
    tc_riscv32_emit_call0(
        emitter, tc_rt_read_symbol((uint32_t)instr->type->tag));
    tc_riscv32_write(emitter, "  beq a0, zero, .Lio_ok_%u\n", id);
    tc_riscv32_trap(emitter, &instr->span, TC_EK_IO);
    tc_riscv32_write(emitter, ".Lio_ok_%u:\n", id);
    if (instr->dst.kind == TC_OP_DISCARD) {
        return;
    }
    if (width > 32u) {
        tc_riscv32_load_bits(emitter, TC_RISCV32_LOCALS,
                             emitter->read_scratch_offset, 4u, 10u);
        tc_riscv32_load_bits(emitter, TC_RISCV32_LOCALS,
                             emitter->read_scratch_offset + 4u, 4u, 11u);
    } else {
        tc_riscv32_load_bits(emitter, TC_RISCV32_LOCALS,
                             emitter->read_scratch_offset,
                             (unsigned)size, 10u);
        tc_riscv32_write(emitter, "  li a1, 0\n");
    }
    tc_riscv32_store_result64(emitter, instr, 10u, 11u);
}

static void emit_write(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    unsigned id = tc_riscv32_label(emitter);
    tc_riscv32_arg_immediate(emitter, 0u, (uint32_t)instr->type->tag);
    tc_riscv32_arg_immediate(emitter, 1u,
                             instr->op == TC_WRITELN ? 1u : 0u);
    tc_riscv32_load_operand64(emitter, &instr->args[0].value, 12u, 13u);
    tc_riscv32_emit_call0(
        emitter, tc_rt_write_symbol((uint32_t)instr->type->tag));
    tc_riscv32_write(emitter, "  beq a0, zero, .Lio_ok_%u\n", id);
    tc_riscv32_trap(emitter, &instr->span, TC_EK_IO);
    tc_riscv32_write(emitter, ".Lio_ok_%u:\n", id);
}

static const TcType *intrinsic_tag_type(TcRiscv32Emitter *emitter,
                                        const TcInstr *instr, uint32_t *tag) {
    if (instr->args[0].value.kind != TC_OP_CONST ||
        instr->args[0].value.konst.type == NULL ||
        instr->args[0].value.konst.type->tag != TC_TY_U32) {
        tc_riscv32_internal_error(emitter, "invalid intrinsic tag operand");
        return NULL;
    }
    *tag = (uint32_t)instr->args[0].value.konst.bits;
    return tc_type_scalar(emitter->ir->types, (TcTypeTag)*tag);
}

static int top_level_exit_is_last(const TcRiscv32Emitter *emitter,
                                  const TcInstr *instr) {
    const TcUnit *unit = emitter->unit;
    const TcBlock *last;
    if (unit == NULL || unit->func_id != TC_UNIT_TOP_LEVEL ||
        unit->nblocks == 0u) {
        return 0;
    }
    last = &unit->blocks[unit->nblocks - 1u];
    return last->n != 0u && instr == &last->instrs[last->n - 1u];
}

static void emit_intrinsic(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    const TcIntrinsicInfo *info;
    uint32_t tag;
    uint32_t code;
    const TcType *type;
    if (!tc_instr_validate(instr)) {
        tc_riscv32_internal_error(emitter, "invalid TC_INTRINSIC instruction");
        return;
    }
    info = tc_intrinsic_info(instr->aux->u.intrinsic.id);
    if (info == NULL || !info->available) {
        tc_riscv32_internal_error(emitter, "unavailable runtime intrinsic");
        return;
    }
    switch (instr->aux->u.intrinsic.id) {
    case TC_INTR_RT_IO_READ_INT:
    case TC_INTR_RT_IO_READ_F32:
    case TC_INTR_RT_IO_READ_F64: {
        TcInstr source = *instr;
        type = intrinsic_tag_type(emitter, instr, &tag);
        if (type == NULL ||
            (instr->dst.kind != TC_OP_DISCARD &&
             tc_riscv32_value_type(emitter, &instr->dst) != type)) {
            tc_riscv32_internal_error(emitter, "intrinsic read result type mismatch");
            return;
        }
        source.op = TC_READ;
        source.type = type;
        source.args = NULL;
        source.nargs = 0u;
        emit_read(emitter, &source);
        break;
    }
    case TC_INTR_RT_IO_WRITE_INT:
    case TC_INTR_RT_IO_WRITE_F32:
    case TC_INTR_RT_IO_WRITE_F64: {
        TcInstr source = *instr;
        TcArg value_args[1];
        const TcOperand *folded_source;
        type = intrinsic_tag_type(emitter, instr, &tag);
        if (type == NULL) {
            tc_riscv32_internal_error(emitter,
                                      "intrinsic write tag type mismatch");
            return;
        }
        if (tc_be_intrinsic_bits_folded_source_at(
                emitter->ir, emitter->unit, emitter->profile->addr_width,
                emitter->current_block, emitter->current_instr,
                &folded_source)) {
            value_args[0].value = *folded_source;
            value_args[0].name = NULL;
        } else {
            const TcType *bits_type =
                tc_type_scalar(emitter->ir->types, TC_TY_U64);
            if (bits_type == NULL ||
                tc_riscv32_value_type(emitter, &instr->args[2].value) != bits_type) {
                tc_riscv32_internal_error(emitter,
                                          "intrinsic write value type mismatch");
                return;
            }
            if (instr->args[2].value.kind == TC_OP_CONST &&
                !tc_intrinsic_bits_valid(instr->aux->u.intrinsic.id, tag,
                                         instr->args[2].value.konst.bits,
                                         emitter->profile->addr_width)) {
                tc_riscv32_internal_error(emitter,
                                          "intrinsic write bits are not zero-extended");
                return;
            }
            value_args[0] = instr->args[2];
        }
        code = (uint32_t)instr->args[1].value.konst.bits;
        source.op = code == 0u ? TC_WRITE : TC_WRITELN;
        source.type = type;
        source.args = value_args;
        source.nargs = 1u;
        emit_write(emitter, &source);
        break;
    }
    case TC_INTR_RT_PLATFORM_EXIT:
        if (emitter->unit->func_id == TC_UNIT_TOP_LEVEL) {
            if (!top_level_exit_is_last(emitter, instr)) {
                tc_riscv32_write(emitter, "  j .Lreturn_%zu\n", emitter->unit_index);
            }
        } else {
            tc_riscv32_move_immediate(emitter, 10u,
                                      (uint32_t)instr->args[0].value.konst.bits);
            tc_riscv32_write(emitter, "  call %s\n  ebreak\n", TC_RT_SYM_EXIT);
        }
        break;
    case TC_INTR_RT_PLATFORM_TRAP: {
        TcSpan span = {0};
        span.file = instr->args[3].name;
        span.line = (uint32_t)instr->args[1].value.konst.bits;
        span.column = (uint32_t)instr->args[2].value.konst.bits;
        span.invalid_byte_offset = TC_SPAN_NO_INVALID_BYTE;
        tc_riscv32_trap(emitter, &span,
                        (TcErrorKind)(uint32_t)instr->args[0].value.konst.bits);
        break;
    }
    default:
        tc_riscv32_internal_error(emitter, "unsupported runtime intrinsic");
        break;
    }
}

static void asm_imm_name(char *buffer, size_t capacity,
                         const TcAsmOperand *operand) {
    uint64_t value = operand->imm_value;
    if (tc_type_is_signed_integer(operand->imm_type) &&
        (value & (UINT64_C(1) << 63u)) != 0u) {
        snprintf(buffer, capacity, "-%llu",
                 (unsigned long long)(UINT64_C(0) - value));
    } else {
        snprintf(buffer, capacity, "%llu", (unsigned long long)value);
    }
}

static void asm_load_operand(TcRiscv32Emitter *emitter,
                             const TcAsmOperand *operand, unsigned reg) {
    if (operand->src.kind == TC_OP_CONST) {
        tc_riscv32_move_immediate(emitter, reg,
                                  (uint32_t)operand->src.konst.bits);
        return;
    }
    {
        int ok = 0;
        uint64_t size = tc_riscv32_type_size(emitter->ir, operand->type, &ok);
        uint64_t offset;
        unsigned base_reg;
        if (!ok) {
            tc_riscv32_error(emitter, "asm operand has an incomplete type");
            return;
        }
        tc_riscv32_operand_location(emitter, &operand->src, &base_reg, &offset);
        if (offset == 0u) {
            tc_riscv32_write(emitter, "  mv a0, %s\n",
                             tc_riscv32_reg_name(base_reg));
        } else if (offset <= 2047u) {
            tc_riscv32_write(emitter, "  addi a0, %s, %llu\n",
                             tc_riscv32_reg_name(base_reg),
                             (unsigned long long)offset);
        } else {
            tc_riscv32_move_immediate(emitter, 11u, (uint32_t)offset);
            tc_riscv32_write(emitter, "  add a0, %s, a1\n",
                             tc_riscv32_reg_name(base_reg));
        }
        if (offset % (unsigned)size == 0u) {
            tc_riscv32_load_bits_native(emitter, 10u, 0u, (unsigned)size, reg);
        } else {
            tc_riscv32_load_bytes_from_address(emitter, 10u, (unsigned)size,
                                               reg, 11u);
        }
    }
}

static void asm_store_object(TcRiscv32Emitter *emitter, uint32_t object_id,
                             unsigned reg, const TcType *type) {
    const TcObject *object;
    unsigned base;
    int ok = 0;
    uint64_t size;
    if (object_id >= emitter->ir->nobjects) {
        tc_riscv32_error(emitter, "asm output object is out of range");
        return;
    }
    object = &emitter->ir->objects[object_id];
    if (object->region == TC_REG_FRAME) {
        base = TC_RISCV32_LOCALS;
    } else if (object->region == TC_REG_STATIC) {
        base = TC_RISCV32_STATIC;
    } else {
        tc_riscv32_error(emitter, "asm output object has an invalid region");
        return;
    }
    size = tc_riscv32_type_size(emitter->ir, type, &ok);
    if (!ok) {
        tc_riscv32_error(emitter, "asm output has an incomplete type");
        return;
    }
    if (object->offset == 0u) {
        tc_riscv32_write(emitter, "  mv a0, %s\n",
                         tc_riscv32_reg_name(base));
    } else if (object->offset <= 2047u) {
        tc_riscv32_write(emitter, "  addi a0, %s, %llu\n",
                         tc_riscv32_reg_name(base),
                         (unsigned long long)object->offset);
    } else {
        tc_riscv32_move_immediate(emitter, 11u, (uint32_t)object->offset);
        tc_riscv32_write(emitter, "  add a0, %s, a1\n",
                         tc_riscv32_reg_name(base));
    }
    if (object->offset % (unsigned)size == 0u) {
        tc_riscv32_store_bits_native(emitter, 10u, 0u, (unsigned)size, reg);
    } else {
        tc_riscv32_store_bytes_to_address(emitter, 10u, (unsigned)size,
                                          reg, 11u);
    }
}

static void emit_asm(TcRiscv32Emitter *emitter, const TcInstr *instr) {
    const TcInstrAux *aux = instr->aux;
    size_t count = 0u;
    uint32_t *regs = NULL;
    char **replacements = NULL;
    unsigned *saved = NULL;
    size_t saved_count = 0u;
    size_t i;
    char error[160];
    if (aux == NULL || aux->kind != TC_INSTR_AUX_ASM ||
        aux->u.asm_body.target != TC_ASM_RISCV32) {
        tc_riscv32_internal_error(emitter, "invalid TC_ASM instruction");
        return;
    }
    count = aux->u.asm_body.operand_count;
    if (!tc_instr_validate_word_size(instr, emitter->profile->addr_width)) {
        tc_riscv32_internal_error(emitter, "invalid TC_ASM instruction");
        return;
    }
    {
        TcImplError label_impl = tc_asm_validate_labels(
            aux->u.asm_body.labels, aux->u.asm_body.label_count, emitter->alloc);
        if (label_impl != TC_IMPL_OK) {
            if (label_impl == TC_IMPL_OOM) {
                tc_riscv32_oom(emitter, "out of memory");
            } else {
                tc_riscv32_internal_error(emitter, "invalid TC_ASM labels");
            }
            return;
        }
    }
    if (count != 0u) {
        regs = (uint32_t *)emitter->alloc->alloc(
            emitter->alloc->ctx, count * sizeof(uint32_t));
        replacements = (char **)emitter->alloc->alloc(
            emitter->alloc->ctx, count * sizeof(char *));
        if (regs == NULL || replacements == NULL) {
            tc_riscv32_oom(emitter, "out of memory");
            goto done;
        }
    }
    if (!tc_asm_allocate_registers(aux, regs, error, sizeof(error))) {
        tc_riscv32_internal_error(emitter, "%s", error);
        goto done;
    }
    for (i = 0u; i < count; i++) {
        replacements[i] = (char *)emitter->alloc->alloc(
            emitter->alloc->ctx, 64u);
        if (replacements[i] == NULL) {
            tc_riscv32_oom(emitter, "out of memory");
            goto done;
        }
        if (aux->u.asm_body.operands[i].cls == TC_ASM_OPERAND_REG) {
            snprintf(replacements[i], 64u, "%s",
                     tc_riscv32_reg_name(regs[i]));
        } else {
            asm_imm_name(replacements[i], 64u,
                         &aux->u.asm_body.operands[i]);
        }
    }
    if (aux->u.asm_body.clobber_count != 0u) {
        saved = (unsigned *)emitter->alloc->alloc(
            emitter->alloc->ctx,
            aux->u.asm_body.clobber_count * sizeof(unsigned));
        if (saved == NULL) {
            tc_riscv32_oom(emitter, "out of memory");
            goto done;
        }
    }
    for (i = 0u; i < aux->u.asm_body.clobber_count; i++) {
        unsigned reg = aux->u.asm_body.clobbers[i].reg_id;
        if (reg >= 18u && reg <= 27u) {
            tc_riscv32_write(emitter,
                             "  addi sp, sp, -16\n  sw %s, 0(sp)\n",
                             tc_riscv32_reg_name(reg));
            saved[saved_count++] = reg;
        }
    }
    for (i = 0u; i < count; i++) {
        const TcAsmOperand *operand = &aux->u.asm_body.operands[i];
        if (operand->dir == TC_ASM_OPERAND_OUTPUT) {
            tc_riscv32_write(emitter, "  li %s, 0\n", replacements[i]);
        } else if (operand->cls == TC_ASM_OPERAND_REG) {
            asm_load_operand(emitter, operand, regs[i]);
        }
    }
    {
        TcImplError impl = tc_asm_emit_raw(
            emitter->out, aux, emitter->unit_index, emitter->instr_index,
            (const char *const *)replacements, emitter->linemap, instr,
            error, sizeof(error));
        if (impl != TC_IMPL_OK) {
            if (impl == TC_IMPL_IO) {
                emitter->output_failed = 1;
            } else {
                emitter->internal_error = 1;
            }
            emitter->failed = 1;
            goto done;
        }
    }
    for (i = 0u; i < count; i++) {
        const TcAsmOperand *operand = &aux->u.asm_body.operands[i];
        if (operand->dir == TC_ASM_OPERAND_OUTPUT ||
            operand->dir == TC_ASM_OPERAND_INOUT) {
            asm_store_object(emitter, operand->object_id, regs[i],
                             operand->type);
        }
    }
    while (saved_count != 0u) {
        unsigned reg = saved[--saved_count];
        tc_riscv32_write(emitter, "  lw %s, 0(sp)\n  addi sp, sp, 16\n",
                         tc_riscv32_reg_name(reg));
    }

done:
    if (replacements != NULL) {
        for (i = 0u; i < count; i++) {
            emitter->alloc->free(emitter->alloc->ctx, replacements[i]);
        }
    }
    emitter->alloc->free(emitter->alloc->ctx, replacements);
    emitter->alloc->free(emitter->alloc->ctx, regs);
    emitter->alloc->free(emitter->alloc->ctx, saved);
}

/* ------------------------------------------------------------------------- */
/* Dispatch.                                                                 */
/* ------------------------------------------------------------------------- */

void tc_riscv32_emit_instruction(TcRiscv32Emitter *emitter,
                                 const TcInstr *instr) {
    const TcType *type;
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
        type = instr->type;
        if (type == NULL) {
            tc_riscv32_error(emitter, "arithmetic without a type");
            break;
        }
        if (tc_type_is_float(type)) {
            emit_float_binop(emitter, instr);
        } else {
            emit_int_binop(emitter, instr);
        }
        break;
    case TC_NEG:
    case TC_ABS:
        type = instr->type;
        if (type == NULL) {
            tc_riscv32_error(emitter,
                             "unary arithmetic without a type");
            break;
        }
        if (tc_type_is_float(type)) {
            emit_float_unop(emitter, instr);
        } else {
            emit_int_unop(emitter, instr);
        }
        break;
    case TC_NOT:
        emit_int_unop(emitter, instr);
        break;
    case TC_EQ:
    case TC_NE:
    case TC_LT:
    case TC_LE:
    case TC_GT:
    case TC_GE:
        type = instr->type;
        if (type == NULL) {
            tc_riscv32_error(emitter, "comparison without a type");
            break;
        }
        if (tc_type_is_float(type)) {
            emit_float_compare(emitter, instr);
        } else {
            emit_int_compare(emitter, instr);
        }
        break;
    case TC_CAST:
        emit_cast(emitter, instr);
        break;
    case TC_TRUNC:
    case TC_BITCAST:
        emit_trunc_bitcast(emitter, instr);
        break;
    case TC_LOAD:
        emit_load(emitter, instr);
        break;
    case TC_STORE:
        emit_store(emitter, instr);
        break;
    case TC_MEMMOVE:
        emit_memmove(emitter, instr);
        break;
    case TC_ADDR:
        emit_addr(emitter, instr);
        break;
    case TC_PTRADD:
    case TC_PTRSUB:
        emit_ptr_arith(emitter, instr);
        break;
    case TC_PTRDIFF:
        emit_ptrdiff(emitter, instr);
        break;
    case TC_PTREQ:
    case TC_PTRNE:
    case TC_PTRLT:
    case TC_PTRLE:
    case TC_PTRGT:
    case TC_PTRGE:
    case TC_FUNCEQ:
    case TC_FUNCNE:
        emit_value_compare(emitter, instr);
        break;
    case TC_SIZEOF: {
        int ok = 0;
        uint64_t size =
            tc_riscv32_type_size(emitter->ir, instr->type, &ok);
        if (!ok) {
            tc_riscv32_error(emitter,
                             "sizeof of an incomplete type");
            break;
        }
        tc_riscv32_move_immediate(emitter, 10u, (uint32_t)size);
        tc_riscv32_move_immediate(emitter, 11u, 0u);
        tc_riscv32_store_result64(emitter, instr, 10u, 11u);
        break;
    }
    case TC_FUNCADDR:
        emit_funcaddr(emitter, instr);
        break;
    case TC_CALL:
    case TC_CALL_INDIRECT:
        emit_call(emitter, instr);
        break;
    case TC_MAKE:
        emit_make(emitter, instr);
        break;
    case TC_COPY:
        emit_copy(emitter, instr);
        break;
    case TC_BR:
        emit_branch(emitter, instr);
        break;
    case TC_BR_IF:
        emit_branch_if(emitter, instr);
        break;
    case TC_SWITCH:
        emit_switch(emitter, instr);
        break;
    case TC_RETURN:
        emit_return(emitter, instr);
        break;
    case TC_TRAP:
        tc_riscv32_trap(emitter, &instr->span, TC_EK_TRAP);
        break;
    case TC_READ:
        emit_read(emitter, instr);
        break;
    case TC_WRITE:
    case TC_WRITELN:
        emit_write(emitter, instr);
        break;
    case TC_ASM:
        emit_asm(emitter, instr);
        break;
    case TC_INTRINSIC:
        emit_intrinsic(emitter, instr);
        break;
    default:
        tc_riscv32_error(emitter, "unsupported opcode %d", (int)instr->op);
        break;
    }
}
