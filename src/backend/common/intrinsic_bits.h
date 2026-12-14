#ifndef TC_BACKEND_COMMON_INTRINSIC_BITS_H
#define TC_BACKEND_COMMON_INTRINSIC_BITS_H

#include "ir/ir.h"

/* Fold a same-width bitcast temporary that is used only as the bits operand of
 * the immediately following write intrinsic.  The IR keeps the registry's
 * uint64 operand; target lowering reuses the original source operand. */
int tc_be_intrinsic_bits_fold_at(const TcIR *ir, const TcUnit *unit,
                                 unsigned word_size, size_t block,
                                 size_t index, const TcOperand **source);
int tc_be_intrinsic_bits_folded_source(const TcIR *ir, const TcUnit *unit,
                                       unsigned word_size,
                                       const TcInstr *write,
                                       const TcOperand **source);

#endif /* TC_BACKEND_COMMON_INTRINSIC_BITS_H */
