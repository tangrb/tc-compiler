#ifndef TC_BACKEND_COMMON_ASM_EMIT_H
#define TC_BACKEND_COMMON_ASM_EMIT_H

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

#include "diagnostic/diagnostic.h"
#include "ir/asm.h"
#include "ir/instr.h"
#include "ir/ir.h"
#include "ir/linemap.h"

/* Allocate the lowest available GPR for every reg operand.  The caller owns
 * `operand_regs`; immediate operands receive UINT32_MAX. */
int tc_asm_allocate_registers(const TcInstrAux *aux, uint32_t *operand_regs,
                              char *error, size_t error_capacity);
int tc_asm_callee_saved_bytes(const TcInstrAux *aux, uint64_t *out_bytes);
int tc_asm_unit_callee_saved_bytes(const TcUnit *unit, uint64_t *out_bytes);

/* Emit the raw body with `%N` and `@@IDENT` replacement.  `replacements[i]` is
 * the target spelling for operand i. */
TcImplError tc_asm_emit_raw(FILE *out, const TcInstrAux *aux,
                            size_t unit_index, size_t instr_index,
                            const char *const *replacements,
                            const TcLineMap *linemap, const TcInstr *instr,
                            char *error, size_t error_capacity);

#endif
