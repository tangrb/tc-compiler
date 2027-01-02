/* TC 0.0.46 aarch64 emitter support module: a64_emit_unit.c. */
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
/* Unit emission.                                                            */
/* ------------------------------------------------------------------------- */

void a64_emit_epilogue(TcA64Emitter *emitter, size_t unit_index) {
    tc_a64_write(emitter, ".Lreturn_%zu:\n", unit_index);
    if (emitter->inline_registry) {
        tc_a64_write(emitter,
                     "  adrp x6, %s\n"
                     "  add x6, x6, :lo12:%s\n"
                     "  ldr x6, [x6]\n"
                     "  cbz x6, .Lframe_leave_done_%zu\n"
                     "  sub x6, x6, #1\n"
                     "  adrp x7, %s\n"
                     "  add x7, x7, :lo12:%s\n"
                     "  str x6, [x7]\n"
                     ".Lframe_leave_done_%zu:\n",
                     TC_RT_SYM_FRAME_TABLE, TC_RT_SYM_FRAME_TABLE, unit_index,
                     TC_RT_SYM_FRAME_TABLE, TC_RT_SYM_FRAME_TABLE, unit_index);
    } else if (emitter->registry_required) {
        tc_a64_emit_call0(emitter, TC_RT_SYM_FRAME_LEAVE);
    }
    if (emitter->unit_has_float) {
        tc_a64_load_bits(emitter, 19u, emitter->float_state_offset, 8u, 9u);
        tc_a64_write(emitter, "  msr fpcr, x9\n");
        tc_a64_load_bits(emitter, 19u, emitter->float_state_offset + 8u, 8u,
                         9u);
        tc_a64_write(emitter, "  msr fpsr, x9\n");
    }
    tc_a64_write(emitter, "  mov sp, x19\n"
                          "  sub sp, x29, #16\n");
    if (emitter->has_static_access) {
        tc_a64_write(emitter, "  ldp x19, x20, [sp], #16\n");
    } else {
        tc_a64_write(emitter, "  ldr x19, [sp], #16\n");
    }
    if (emitter->machine_leaf) {
        tc_a64_write(emitter, "  ldr x29, [sp], #16\n  ret\n");
    } else {
        tc_a64_write(emitter, "  ldp x29, x30, [sp], #16\n  ret\n");
    }
}

void a64_emit_frame_enter(TcA64Emitter *emitter, size_t unit_index) {
    if (!emitter->registry_required) {
        return;
    }
    tc_a64_write(emitter, "  adrp x0, .Lunit_objs_%zu\n"
                          "  add x0, x0, :lo12:.Lunit_objs_%zu\n",
                 unit_index, unit_index);
    tc_a64_move_immediate(emitter, 1u, emitter->frame_desc_count);
    tc_a64_write(emitter, "  mov x2, x19\n");
    tc_a64_move_immediate(emitter, 3u, emitter->frame_size);
    if (emitter->profile->checked_build) {
        tc_a64_add_constant(emitter, 4u, 19u, emitter->shadow_offset);
        tc_a64_move_immediate(emitter, 5u, emitter->shadow_size);
    } else {
        tc_a64_move_immediate(emitter, 4u, 0u);
        tc_a64_move_immediate(emitter, 5u, 0u);
    }
    if (!emitter->inline_registry) {
        tc_a64_emit_call0(emitter, TC_RT_SYM_FRAME_ENTER);
        return;
    }
    tc_a64_write(emitter,
                 "  adrp x6, %s\n"
                 "  add x6, x6, :lo12:%s\n"
                 "  ldr x7, [x6]\n"
                 "  cmp x7, #%llu\n"
                 "  b.hs .Lframe_enter_fallback_%zu\n"
                 "  add x9, x6, #%u\n"
                 "  mov x11, #%u\n"
                 "  madd x9, x7, x11, x9\n"
                 "  add x7, x7, #1\n"
                 "  str x7, [x6]\n"
                 "  stp x0, x1, [x9, #0]\n"
                 "  stp x2, x3, [x9, #16]\n"
                 "  stp x4, x5, [x9, #32]\n",
                 TC_RT_SYM_FRAME_TABLE, TC_RT_SYM_FRAME_TABLE,
                 (unsigned long long)(emitter->profile->depth_D + 1u), unit_index,
                 TC_RT_FRAME_TABLE_FRAMES_OFFSET, TC_RT_FRAME_BYTES);
    if (emitter->profile->checked_build) {
        tc_a64_write(emitter,
                     "  cbz x4, .Lframe_shadow_done_%zu\n"
                     "  mov x6, x4\n"
                     "  mov x7, x5\n"
                     ".Lframe_shadow_clear_%zu:\n"
                     "  strb w0, [x6], #1\n"
                     "  subs x7, x7, #1\n"
                     "  b.ne .Lframe_shadow_clear_%zu\n"
                     ".Lframe_shadow_done_%zu:\n",
                     unit_index, unit_index, unit_index, unit_index);
    }
    tc_a64_write(emitter,
                 "  b .Lframe_enter_done_%zu\n"
                 ".Lframe_enter_fallback_%zu:\n"
                 "  bl %s\n"
                 ".Lframe_enter_done_%zu:\n",
                 unit_index, unit_index, TC_RT_SYM_FRAME_ENTER, unit_index);
}

void a64_emit_unit(TcA64Emitter *emitter, const TcUnit *unit,
                      size_t unit_index) {
    const TcFunc *func = NULL;
    const char *symbol;
    size_t b;
    size_t i;
    int ok = 0;
    (void)ok;

    if (!a64_build_layout(emitter, unit)) {
        a64_free_layout(emitter);
        return;
    }
    emitter->unit_index = unit_index;
    if (emitter->opt_collector != NULL) {
        if (tc_be_opt_collector_begin(
                emitter->opt_collector, unit_index,
                emitter->registry_required ? TC_BE_FRAME_INLINE : TC_BE_FRAME_OMITTED,
                emitter->frame_pointer, emitter->machine_leaf,
                emitter->saved_mask, emitter->max_outgoing) != 0) {
            tc_a64_oom(emitter, "out of memory");
            a64_free_layout(emitter);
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
        symbol = TC_AARCH64_TOP_LEVEL_SYMBOL;
    } else {
        if (unit->func_id >= emitter->ir->nfuncs) {
            tc_a64_error(emitter, "unit refers to invalid function %u",
                         (unsigned)unit->func_id);
            a64_free_layout(emitter);
            return;
        }
        func = &emitter->ir->funcs[unit->func_id];
        symbol = NULL;
    }
    if (symbol != NULL) {
        tc_a64_write(emitter, "\n  .section .text.tc_main,\"ax\",%%progbits\n  .p2align 2\n"
                              "  .globl %s\n"
                              "  .type %s, %%function\n"
                              "%s:\n",
                     symbol, symbol, symbol);
    } else {
        tc_a64_write(emitter, "\n  .section .text.tc_function_%u,\"ax\",%%progbits\n  .p2align 2\n"
                              "  .type tc_function_%u, %%function\n"
                              "tc_function_%u:\n",
                     (unsigned)unit->func_id, (unsigned)unit->func_id,
                         (unsigned)unit->func_id);
    }
    if (emitter->machine_leaf) {
        tc_a64_write(emitter, "  str x29, [sp, #-16]!\n  mov x29, sp\n");
    } else {
        tc_a64_write(emitter, "  stp x29, x30, [sp, #-16]!\n  mov x29, sp\n");
    }
    if (emitter->has_static_access) {
        tc_a64_write(emitter, "  stp x19, x20, [sp, #-16]!\n");
    } else {
        tc_a64_write(emitter, "  str x19, [sp, #-16]!\n");
    }
    if (emitter->frame_size != 0) {
        if (emitter->frame_size <= 4095u) {
            tc_a64_write(emitter, "  sub sp, sp, #%llu\n",
                         (unsigned long long)emitter->frame_size);
        } else {
            tc_a64_move_immediate(emitter, 16u, emitter->frame_size);
            tc_a64_write(emitter, "  sub sp, sp, x16\n");
        }
    }
    tc_a64_write(emitter, "  mov x19, sp\n");
    if (emitter->has_static_access) {
        tc_a64_write(emitter, "  adrp x20, %s\n"
                              "  add x20, x20, :lo12:%s\n",
                       TC_RT_SYM_STATIC_START, TC_RT_SYM_STATIC_START);
    }
    if (emitter->unit_has_float) {
        tc_a64_write(emitter, "  mrs x9, fpcr\n");
        tc_a64_store_bits(emitter, 19u, emitter->float_state_offset, 8u, 9u);
        tc_a64_write(emitter, "  mrs x9, fpsr\n");
        tc_a64_store_bits(emitter, 19u, emitter->float_state_offset + 8u, 8u,
                          9u);
        tc_a64_write(emitter, "  mov x9, #0\n  msr fpcr, x9\n  msr fpsr, x9\n");
    }
    if (emitter->sret_offset != 0) {
        tc_a64_store_bits(emitter, 19u, emitter->sret_offset, 8u, 8u);
    }
    if (func != NULL) {
        a64_emit_parameter_setup(emitter, func);
        if (emitter->failed) {
            a64_free_layout(emitter);
            return;
        }
    }
    if (unit->func_id == TC_UNIT_TOP_LEVEL) {
        tc_a64_emit_call0(emitter, TC_RT_SYM_PROGRAM_INIT);
    }
    a64_emit_frame_enter(emitter, unit_index);
    if (emitter->profile->checked_build && func != NULL) {
        size_t p;
        for (p = 0; p < func->sig.nparams; p++) {
            int okp = 0;
            uint64_t psize = tc_a64_type_size(emitter->ir,
                                              func->sig.params[p].type, &okp);
            if (!okp) {
                continue;
            }
            tc_a64_add_constant(emitter, 16u, 19u,
                                emitter->slots[p].offset);
            tc_a64_define_range(emitter, 16u, psize);
        }
    }
    {
        size_t instr_cursor = 0u;
        for (b = 0; b < unit->nblocks; b++) {
            tc_a64_write(emitter, ".L%zu_block%zu:\n", unit_index, b);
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
                        a64_free_layout(emitter);
                        return;
                    }
                }
                tc_be_opt_collector_instruction(
                    emitter->opt_collector, &unit->blocks[b].instrs[i]);
                tc_a64_emit_instruction(emitter, &unit->blocks[b].instrs[i]);
                if (emitter->failed) {
                    a64_free_layout(emitter);
                    return;
                }
            }
        }
    }
    a64_emit_epilogue(emitter, unit_index);
    if (func == NULL) {
        tc_a64_write(emitter, "\n  .size %s, .-%s\n",
                     TC_AARCH64_TOP_LEVEL_SYMBOL,
                     TC_AARCH64_TOP_LEVEL_SYMBOL);
    } else {
        tc_a64_write(emitter, "\n  .size tc_function_%u, .-tc_function_%u\n",
                     (unsigned)unit->func_id, (unsigned)unit->func_id);
    }
    a64_free_layout(emitter);
}

/* ------------------------------------------------------------------------- */
/* Object descriptors and static data.                                       */
/* ------------------------------------------------------------------------- */

int a64_desc_push(TcA64Emitter *emitter, a64_TcA64DescList *list,
              TcRtObjectDesc desc) {
    if (list->count == list->capacity) {
        size_t capacity = list->capacity == 0 ? 16u : list->capacity * 2u;
        TcRtObjectDesc *items = (TcRtObjectDesc *)emitter->alloc->realloc(emitter->alloc->ctx,
            list->items, capacity * sizeof(*items));
        if (items == NULL) {
            return 0;
        }
        list->items = items;
        list->capacity = capacity;
    }
    list->items[list->count++] = desc;
    return 1;
}

int a64_add_field_descs(TcA64Emitter *emitter, a64_TcA64DescList *list,
                           uint64_t offset, const TcType *type, int writable) {
    const TcStructDef *def = tc_a64_struct_def(emitter->ir, type);
    size_t i;
    if (def == NULL) {
        return type == NULL || type->tag != TC_TY_STRUCT;
    }
    for (i = 0; i < def->nfields; i++) {
        const TcField *field = &def->fields[i];
        int ok = 0;
        uint64_t size = tc_a64_type_size(emitter->ir, field->type, &ok);
        TcRtObjectDesc desc;
        if (!ok) {
            tc_a64_error(emitter, "field %u has an incomplete type",
                         (unsigned)i);
            return 0;
        }
        desc.offset = offset + field->offset;
        desc.size = size;
        desc.type_id = tc_a64_type_id(emitter, field->type);
        desc.flags = writable ? TC_RT_OBJECT_WRITABLE : 0;
        if (!a64_desc_push(emitter, list, desc)) {
            tc_a64_oom(emitter, "out of memory while building descriptors");
            return 0;
        }
        if (!a64_add_field_descs(emitter, list, desc.offset, field->type,
                             writable)) {
            return 0;
        }
    }
    return 1;
}

void a64_emit_unit_descriptors(TcA64Emitter *emitter, const TcUnit *unit,
                                  size_t unit_index) {
    a64_TcA64DescList list;
    size_t v;
    memset(&list, 0, sizeof(list));
    for (v = 0; v < unit->nvregs; v++) {
        uint32_t object_id;
        const TcObject *object;
        TcRtObjectDesc desc;
        if (unit->vreg_objects == NULL || v >= unit->nvreg_objects) {
            continue;
        }
        object_id = unit->vreg_objects[v];
        if (object_id == UINT32_MAX || object_id >= emitter->ir->nobjects) {
            continue;
        }
        object = &emitter->ir->objects[object_id];
        if (object->region != TC_REG_FRAME) {
            continue;
        }
        {
            size_t earlier;
            int duplicate = 0;
            for (earlier = 0; earlier < v; earlier++) {
                if (v < unit->nvreg_objects &&
                    earlier < unit->nvreg_objects &&
                    unit->vreg_objects[earlier] == object_id) {
                    duplicate = 1;
                    break;
                }
            }
            if (duplicate) {
                continue;
            }
        }
        desc.offset = object->offset;
        desc.size = object->size;
        desc.type_id = tc_a64_type_id(emitter, object->type);
        desc.flags = object->writable ? TC_RT_OBJECT_WRITABLE : 0;
        if (!a64_desc_push(emitter, &list, desc)) {
            tc_a64_oom(emitter, "out of memory while building descriptors");
            break;
        }
        if (!a64_add_field_descs(emitter, &list, object->offset, object->type,
                             object->writable)) {
            break;
        }
    }
    tc_a64_write(emitter, "\n  .section .rodata.tc_unit_%zu,\"a\",%%progbits\n  .p2align 3\n"
                          ".Lunit_objs_%zu:\n",
                 unit_index, unit_index);
    if (list.count == 0) {
        tc_a64_write(emitter, "  .quad 0\n  .quad 0\n  .long 0\n  .long 0\n");
    } else {
        size_t i;
        for (i = 0; i < list.count; i++) {
            tc_a64_write(emitter,
                         "  .quad %llu\n  .quad %llu\n  .long %u\n  .long %u\n",
                         (unsigned long long)list.items[i].offset,
                         (unsigned long long)list.items[i].size,
                         (unsigned)list.items[i].type_id,
                         (unsigned)list.items[i].flags);
        }
    }
    emitter->alloc->free(emitter->alloc->ctx, list.items);
}

int a64_emit_static_region(TcA64Emitter *emitter) {
    uint64_t size = 0;
    uint8_t *bytes = NULL;
    size_t i;
    uint64_t pos;
    a64_TcA64DescList list;
    for (i = 0; i < emitter->ir->nobjects; i++) {
        const TcObject *object = &emitter->ir->objects[i];
        if (object->region != TC_REG_STATIC) {
            continue;
        }
        if (object->offset > UINT64_MAX - object->size) {
            tc_a64_error(emitter, "static object offset overflows");
            return 0;
        }
        if (object->offset + object->size > size) {
            size = object->offset + object->size;
        }
    }
    if (size > (uint64_t)SIZE_MAX) {
        tc_a64_error(emitter, "static data is too large");
        return 0;
    }
    bytes = (uint8_t *)tc_allocator_calloc(emitter->alloc, (size_t)(size == 0 ? 1u : size), 1u);
    if (bytes == NULL) {
        tc_a64_oom(emitter, "out of memory while building static data");
        return 0;
    }
    for (i = 0; i < emitter->ir->nobjects; i++) {
        const TcObject *object = &emitter->ir->objects[i];
        if (object->region != TC_REG_STATIC || object->init == NULL) {
            continue;
        }
        if (object->init->size > object->size ||
            object->init->size > size - object->offset) {
            emitter->alloc->free(emitter->alloc->ctx, bytes);
            tc_a64_error(emitter, "static object initializer overflows");
            return 0;
        }
        if (object->init->size != 0) {
            if (object->init->bytes == NULL) {
                emitter->alloc->free(emitter->alloc->ctx, bytes);
                tc_a64_error(emitter, "static initializer has no bytes");
                return 0;
            }
            memcpy(bytes + object->offset, object->init->bytes,
                   object->init->size);
        }
    }
    tc_a64_write(emitter, "\n  .data\n  .p2align 3\n"
                          "  .globl %s\n"
                          "  .type %s, %%object\n"
                          "%s:\n",
                 TC_RT_SYM_STATIC_START, TC_RT_SYM_STATIC_START,
                 TC_RT_SYM_STATIC_START);
    pos = 0;
    while (pos < size) {
        uint64_t run = 0;
        while (pos + run < size && bytes[pos + run] == 0) {
            run++;
        }
        if (run >= 8u) {
            tc_a64_write(emitter, "  .zero %llu\n", (unsigned long long)run);
            pos += run;
            continue;
        }
        tc_a64_write(emitter, "  .byte 0x%02x\n", (unsigned)bytes[pos]);
        pos++;
    }
    if (size == 0) {
        tc_a64_write(emitter, "  .byte 0\n");
    }
    tc_a64_write(emitter, "  .globl %s\n%s:\n",
                 TC_RT_SYM_STATIC_END, TC_RT_SYM_STATIC_END);
    emitter->alloc->free(emitter->alloc->ctx, bytes);
    memset(&list, 0, sizeof(list));
    for (i = 0; i < emitter->ir->nobjects; i++) {
        const TcObject *object = &emitter->ir->objects[i];
        TcRtObjectDesc desc;
        if (object->region != TC_REG_STATIC) {
            continue;
        }
        desc.offset = object->offset;
        desc.size = object->size;
        desc.type_id = tc_a64_type_id(emitter, object->type);
        desc.flags = (object->writable ? TC_RT_OBJECT_WRITABLE : 0) |
                     (object->init != NULL ? TC_RT_OBJECT_HAS_INIT : 0);
        if (!a64_desc_push(emitter, &list, desc)) {
            tc_a64_oom(emitter, "out of memory");
            emitter->alloc->free(emitter->alloc->ctx, list.items);
            return 0;
        }
        if (!a64_add_field_descs(emitter, &list, object->offset, object->type,
                             object->writable)) {
            emitter->alloc->free(emitter->alloc->ctx, list.items);
            return 0;
        }
    }
    tc_a64_write(emitter, "  .section .rodata.tc_static_objects,\"a\",%%progbits\n  .p2align 3\n"
                          "  .globl %s\n%s:\n",
                 TC_RT_SYM_STATIC_OBJECTS, TC_RT_SYM_STATIC_OBJECTS);
    if (list.count == 0) {
        tc_a64_write(emitter, "  .quad 0\n  .quad 0\n  .long 0\n  .long 0\n");
    } else {
        for (i = 0; i < list.count; i++) {
            tc_a64_write(emitter,
                         "  .quad %llu\n  .quad %llu\n  .long %u\n  .long %u\n",
                         (unsigned long long)list.items[i].offset,
                         (unsigned long long)list.items[i].size,
                         (unsigned)list.items[i].type_id,
                         (unsigned)list.items[i].flags);
        }
    }
    tc_a64_write(emitter, "  .p2align 3\n  .globl %s\n%s:\n  .quad %llu\n",
                 TC_RT_SYM_STATIC_OBJECT_COUNT,
                 TC_RT_SYM_STATIC_OBJECT_COUNT,
                 (unsigned long long)list.count);
    emitter->alloc->free(emitter->alloc->ctx, list.items);
    return 1;
}
