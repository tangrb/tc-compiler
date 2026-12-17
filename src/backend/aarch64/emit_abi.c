/* TC 0.0.46 AArch64 AAPCS64 argument and return classification (design
 * §10.2).  The backend is the only producer and consumer of these calls in a
 * 0.0.46 image (no C host library is exposed), but the classification follows
 * the AAPCS64 rules so the ABI stays checkable and portable:
 *
 *   - integer/pointer/function-pointer/bool arguments use x0-x7;
 *   - float32/float64 arguments use v0-v7;
 *   - a homogeneous float aggregate (1-4 members of one float type) uses one
 *     v register per member;
 *   - other composites of at most 16 bytes use consecutive x registers;
 *   - larger aggregates and exhausted register classes are passed by value on
 *     the stack, eight-byte aligned;
 *   - returns use x0/x1, v0-v3, or an x8 indirect result pointer.
 */
#include "backend/aarch64/emit_internal.h"

#include <stdlib.h>
#include <string.h>

#include "base/checked.h"

static int a64_plan_add(TcA64Emitter *emitter, uint64_t left, uint64_t right,
                        uint64_t *out) {
    if (!tc_checked_add_u64(left, right, out)) {
        tc_a64_error(emitter, "argument stack size overflow");
        return 0;
    }
    return 1;
}

static int a64_plan_align(TcA64Emitter *emitter, uint64_t value,
                          uint64_t alignment, uint64_t *out) {
    if (!tc_checked_align_up_u64(value, alignment, out)) {
        tc_a64_error(emitter, "argument stack size overflow");
        return 0;
    }
    return 1;
}

static int a64_plan_stack(TcA64Emitter *emitter, uint64_t *nsaa,
                          uint64_t size, uint64_t alignment,
                          uint64_t *out_offset) {
    uint64_t offset;
    uint64_t rounded;
    if (!a64_plan_align(emitter, *nsaa, alignment, &offset) ||
        !a64_plan_align(emitter, size, alignment, &rounded) ||
        !a64_plan_add(emitter, offset, rounded, nsaa)) {
        return 0;
    }
    *out_offset = offset;
    return 1;
}

/* Recursively flatten a struct into HFA members.  `base` is the member's
 * absolute offset in the aggregate and `cursor` is the end of the previously
 * flattened member, so gaps make the aggregate non-homogeneous. */
static int flatten_hfa(const TcIR *ir, const TcType *type, uint64_t base,
                       uint64_t *cursor, int *out_is32, unsigned *out_count) {
    const TcStructDef *def;
    size_t i;
    if (type->tag == TC_TY_F32 || type->tag == TC_TY_F64) {
        int is32 = type->tag == TC_TY_F32;
        if (base != *cursor) {
            return 0;
        }
        if (*out_count == 0) {
            *out_is32 = is32;
        } else if (*out_is32 != is32) {
            return 0;
        }
        if (*out_count >= 4) {
            return 0;
        }
        if (!tc_checked_add_u64(*cursor, is32 ? 4u : 8u, cursor)) {
            return 0;
        }
        (*out_count)++;
        return 1;
    }
    if (type->tag != TC_TY_STRUCT) {
        return 0;
    }
    def = tc_a64_struct_def(ir, type);
    if (def == NULL || def->nfields == 0) {
        return 0;
    }
    {
        uint64_t local = 0;
        for (i = 0; i < def->nfields; i++) {
            const TcField *field = &def->fields[i];
            int ok = 0;
            uint64_t field_size;
            uint64_t field_offset;
            if (field->offset != local || field->offset > UINT64_MAX - base) {
                return 0;
            }
            field_offset = base + field->offset;
            if (!flatten_hfa(ir, field->type, field_offset, cursor,
                             out_is32, out_count)) {
                return 0;
            }
            field_size = tc_a64_type_size(ir, field->type, &ok);
            if (!ok || field_size > UINT64_MAX - local) {
                return 0;
            }
            local += field_size;
        }
    }
    return 1;
}

int tc_a64_plan_hfa(const TcIR *ir, const TcType *type, int *out_is32,
                    unsigned *out_count) {
    uint64_t cursor = 0;
    unsigned count = 0;
    int is32 = 0;
    int ok = 0;
    uint64_t size;
    if (type == NULL || type->tag != TC_TY_STRUCT) {
        return 0;
    }
    if (!flatten_hfa(ir, type, 0, &cursor, &is32, &count)) {
        return 0;
    }
    size = tc_a64_type_size(ir, type, &ok);
    if (!ok || cursor != size) {
        return 0;
    }
    *out_is32 = is32;
    *out_count = count;
    return count >= 1 && count <= 4;
}

void tc_a64_plan_arguments(TcA64Emitter *emitter, const TcType **param_types,
                           size_t count, TcA64ArgPlan *out) {
    unsigned nsrn = 0;
    unsigned ngrn = 0;
    uint64_t nsaa = 0;
    size_t i;
    memset(out, 0, sizeof(*out));
    out->alloc = emitter->alloc;
    out->count = count;
    if (count != 0) {
        out->slots = (TcA64ArgSlot *)tc_allocator_calloc(emitter->alloc, count, sizeof(*out->slots));
        if (out->slots == NULL) {
            tc_a64_oom(emitter, "out of memory planning arguments");
            return;
        }
    }
    for (i = 0; i < count; i++) {
        const TcType *type = param_types[i];
        TcA64ArgSlot *slot = &out->slots[i];
        int ok = 0;
        uint64_t size = tc_a64_type_size(emitter->ir, type, &ok);
        int is32 = 0;
        unsigned hfa = 0;
        slot->size = size;
        if (!ok) {
            tc_a64_error(emitter, "argument %u has an incomplete type",
                         (unsigned)i);
            return;
        }
        if (tc_type_is_float(type)) {
            unsigned bytes = (unsigned)(size);
            if (nsrn < 8u) {
                slot->kind = TC_A64_LOC_VREG;
                slot->index = nsrn++;
                slot->size = bytes;
            } else {
                nsrn = 8u;
                if (!a64_plan_stack(emitter, &nsaa, bytes, 8u,
                                    &slot->stack_offset)) {
                    return;
                }
                slot->kind = TC_A64_LOC_STACK;
            }
            continue;
        }
        if (type->tag == TC_TY_STRUCT) {
            if (tc_a64_plan_hfa(emitter->ir, type, &is32, &hfa)) {
                if (nsrn + hfa <= 8u) {
                    slot->kind = TC_A64_LOC_VREG;
                    slot->index = nsrn;
                    slot->hfa = 1;
                    slot->hfa32 = is32;
                    slot->hfa_count = hfa;
                    nsrn += hfa;
                    continue;
                }
                nsrn = 8u;
                if (!a64_plan_stack(emitter, &nsaa, size, 8u,
                                    &slot->stack_offset)) {
                    return;
                }
                slot->kind = TC_A64_LOC_STACK;
                continue;
            }
            if (size <= 16u) {
                unsigned chunks = (unsigned)((size + 7u) / 8u);
                if (ngrn + chunks <= 8u) {
                    slot->kind = TC_A64_LOC_XREG;
                    slot->index = ngrn;
                    ngrn += chunks;
                    continue;
                }
                ngrn = 8u;
                if (!a64_plan_stack(emitter, &nsaa, size, 8u,
                                    &slot->stack_offset)) {
                    return;
                }
                slot->kind = TC_A64_LOC_STACK;
                continue;
            }
            /* AAPCS64 B.4: a composite larger than 16 bytes is replaced by
             * a pointer to a caller-made copy.  The pointer consumes one
             * general-purpose register (or an eight-byte stack slot when the
             * registers are exhausted); the copy lives in the outgoing area. */
            slot->indirect = 1;
            if (ngrn < 8u) {
                slot->kind = TC_A64_LOC_XREG;
                slot->index = ngrn++;
            } else {
                if (!a64_plan_stack(emitter, &nsaa, 8u, 8u,
                                    &slot->stack_offset)) {
                    return;
                }
                slot->kind = TC_A64_LOC_STACK;
            }
            continue;
        }
        if (ngrn < 8u) {
            slot->kind = TC_A64_LOC_XREG;
            slot->index = ngrn++;
        } else {
            if (!a64_plan_stack(emitter, &nsaa, size == 0 ? 8u : size, 8u,
                                &slot->stack_offset)) {
                return;
            }
            slot->kind = TC_A64_LOC_STACK;
        }
    }
    {
        uint64_t copies = nsaa;
        for (i = 0; i < count; i++) {
            TcA64ArgSlot *slot = &out->slots[i];
            if (!slot->indirect) {
                continue;
            }
            if (!a64_plan_stack(emitter, &copies, slot->size, 8u,
                                &slot->copy_offset)) {
                return;
            }
        }
        if (!a64_plan_align(emitter, copies, 16u, &out->stack_bytes)) {
            return;
        }
    }
}

void tc_a64_plan_return(TcA64Emitter *emitter, const TcType *ret,
                        TcA64RetPlan *out) {
    int ok = 0;
    uint64_t size;
    int is32 = 0;
    unsigned hfa = 0;
    memset(out, 0, sizeof(*out));
    if (ret == NULL || ret->tag == TC_TY_VOID) {
        out->kind = TC_A64_RET_VOID;
        return;
    }
    size = tc_a64_type_size(emitter->ir, ret, &ok);
    if (!ok) {
        tc_a64_error(emitter, "return type is incomplete");
        out->kind = TC_A64_RET_VOID;
        return;
    }
    if (tc_type_is_float(ret)) {
        out->kind = TC_A64_RET_VREGS;
        out->count = 1;
        return;
    }
    if (ret->tag != TC_TY_STRUCT) {
        out->kind = TC_A64_RET_XREGS;
        out->count = 1;
        return;
    }
    if (tc_a64_plan_hfa(emitter->ir, ret, &is32, &hfa)) {
        out->kind = TC_A64_RET_VREGS;
        out->count = hfa;
        out->hfa32 = is32;
        out->hfa_count = hfa;
        return;
    }
    if (size <= 16u) {
        out->kind = TC_A64_RET_XREGS;
        out->count = (unsigned)((size + 7u) / 8u);
        return;
    }
    out->kind = TC_A64_RET_INDIRECT;
    out->count = 1;
}

void tc_a64_free_argument_plan(TcA64ArgPlan *plan) {
    const TcAllocator *alloc;
    if (plan == NULL) {
        return;
    }
    alloc = plan->alloc != NULL ? plan->alloc : tc_allocator_libc();
    alloc->free(alloc->ctx, plan->slots);
    plan->slots = NULL;
    plan->alloc = NULL;
    plan->count = 0;
}
