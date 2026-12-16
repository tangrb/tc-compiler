/* TC 0.0.50 private IR shapes for raw asm and runtime intrinsics.
 *
 * These types are contract-version-2 data.  They are not a public C ABI.
 * The parser consumes them in M1; backends consume them in M3.
 */
#ifndef TC_IR_ASM_H
#define TC_IR_ASM_H

#include <stddef.h>
#include <stdint.h>

#include "diagnostic/diagnostic.h"
#include "ir/operand.h"
#include "ir/span.h"
#include "ir/type.h"

typedef enum {
    TC_ASM_AARCH64 = 0,
    TC_ASM_ARM32 = 1,
    TC_ASM_RISCV32 = 2
} TcAsmTarget;

const char *tc_asm_target_name(TcAsmTarget target);
int tc_asm_target_parse(const char *name, TcAsmTarget *out);

typedef enum {
    TC_ASM_VOLATILE = 1u << 0,
    TC_ASM_MEMORY = 1u << 1
} TcAsmFlags;

typedef enum {
    TC_ASM_OPERAND_REG = 0,
    TC_ASM_OPERAND_IMM = 1
} TcAsmOperandClass;

typedef enum {
    TC_ASM_OPERAND_OUTPUT = 0,
    TC_ASM_OPERAND_INOUT = 1,
    TC_ASM_OPERAND_INPUT = 2
} TcAsmOperandDirection;

typedef enum {
    TC_INTR_RT_IO_READ_INT = 0,
    TC_INTR_RT_IO_READ_F32 = 1,
    TC_INTR_RT_IO_READ_F64 = 2,
    TC_INTR_RT_IO_WRITE_INT = 3,
    TC_INTR_RT_IO_WRITE_F32 = 4,
    TC_INTR_RT_IO_WRITE_F64 = 5,
    TC_INTR_RT_PLATFORM_EXIT = 6,
    TC_INTR_RT_PLATFORM_TRAP = 7,
    TC_INTR_RT_HEAP_ALLOC = 8,
    TC_INTR_RT_HEAP_FREE = 9,
    TC_INTRINSIC_ID_COUNT = 10
} TcIntrinsicId;

#define TC_ASM_NO_OBJECT UINT32_MAX

typedef struct {
    TcAsmOperandClass cls;
    TcAsmOperandDirection dir;
    TcOperand src;             /* input/inout source; TC_OP_DISCARD for pure output */
    const TcType *type;        /* reg operand value type; NULL for imm */
    const TcType *imm_type;    /* source type; non-NULL only for imm */
    uint64_t imm_value;        /* canonical 64-bit two's-complement bit pattern */
    uint32_t object_id;        /* output/inout object; TC_ASM_NO_OBJECT otherwise */
    TcSpan span;
} TcAsmOperand;

typedef struct {
    const char *name;
    uint32_t reg_id;           /* GPR number; UINT32_MAX for cc (non-GPR sentinel) */
    TcSpan span;
} TcAsmClobber;

typedef struct {
    const char *name;
    uint32_t symbol_suffix;    /* stable decimal suffix */
    uint32_t def_line;         /* raw line index; UINT32_MAX if undefined */
    uint32_t first_ref_line;   /* raw line index; UINT32_MAX if unused */
} TcAsmLabel;

TcImplError tc_asm_validate_labels(const TcAsmLabel *labels, size_t count,
                                   const TcAllocator *alloc);

typedef struct {
    TcSpan span;
    size_t text_offset;        /* byte offset into LF-normalized text */
} TcAsmLineSpan;

typedef enum {
    TC_INSTR_AUX_ASM = 0,
    TC_INSTR_AUX_INTRINSIC = 1
} TcInstrAuxKind;

typedef struct {
    TcInstrAuxKind kind;
    union {
        struct {
            TcAsmTarget target;
            uint32_t flags;
            const char *text;
            size_t text_size;
            TcAsmOperand *operands;
            size_t operand_count;
            uint32_t *output_objects;
            size_t output_object_count;
            TcAsmClobber *clobbers;
            size_t clobber_count;
            TcAsmLabel *labels;
            size_t label_count;
            TcAsmLineSpan *line_spans;
            size_t line_count;
        } asm_body;
        struct {
            TcIntrinsicId id;
        } intrinsic;
    } u;
} TcInstrAux;

#endif /* TC_IR_ASM_H */
