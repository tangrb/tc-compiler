/* TC 0.0.46 riscv32 emitter support module: emit_data.c. */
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
/* Object descriptors and static data.                                       */
/* ------------------------------------------------------------------------- */

int riscv32_desc_push(TcRiscv32Emitter *emitter, riscv32_TcRiscv32DescList *list,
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

int riscv32_add_field_descs(TcRiscv32Emitter *emitter,
                           riscv32_TcRiscv32DescList *list, uint64_t offset,
                           const TcType *type, int writable) {
    const TcStructDef *def = tc_riscv32_struct_def(emitter->ir, type);
    size_t i;
    if (def == NULL) {
        return type == NULL || type->tag != TC_TY_STRUCT;
    }
    for (i = 0; i < def->nfields; i++) {
        const TcField *field = &def->fields[i];
        int ok = 0;
        uint64_t size = tc_riscv32_type_size(emitter->ir, field->type, &ok);
        TcRtObjectDesc desc;
        if (!ok) {
            tc_riscv32_error(emitter, "field %u has an incomplete type",
                             (unsigned)i);
            return 0;
        }
        desc.offset = offset + field->offset;
        desc.size = size;
        desc.type_id = tc_riscv32_type_id(emitter, field->type);
        desc.flags = writable ? TC_RT_OBJECT_WRITABLE : 0;
        if (!riscv32_desc_push(emitter, list, desc)) {
            tc_riscv32_oom(emitter,
                           "out of memory while building descriptors");
            return 0;
        }
        if (!riscv32_add_field_descs(emitter, list, desc.offset, field->type,
                             writable)) {
            return 0;
        }
    }
    return 1;
}

void riscv32_emit_unit_descriptors(TcRiscv32Emitter *emitter,
                                  const TcUnit *unit, size_t unit_index) {
    riscv32_TcRiscv32DescList list;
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
                if (earlier < unit->nvreg_objects &&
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
        desc.type_id = tc_riscv32_type_id(emitter, object->type);
        desc.flags = object->writable ? TC_RT_OBJECT_WRITABLE : 0;
        if (!riscv32_desc_push(emitter, &list, desc)) {
            tc_riscv32_oom(emitter,
                           "out of memory while building descriptors");
            break;
        }
        if (!riscv32_add_field_descs(emitter, &list, object->offset, object->type,
                             object->writable)) {
            break;
        }
    }
    tc_riscv32_write(emitter, "\n  .section .rodata.tc_unit_%zu,\"a\",%%progbits\n  .p2align 3\n"
                              ".Lunit_objs_%zu:\n",
                     unit_index, unit_index);
    if (list.count == 0) {
        tc_riscv32_write(emitter,
                         "  .quad 0\n  .quad 0\n  .long 0\n  .long 0\n");
    } else {
        size_t i;
        for (i = 0; i < list.count; i++) {
            tc_riscv32_write(emitter,
                             "  .quad %llu\n  .quad %llu\n  .long %u\n"
                             "  .long %u\n",
                             (unsigned long long)list.items[i].offset,
                             (unsigned long long)list.items[i].size,
                             (unsigned)list.items[i].type_id,
                             (unsigned)list.items[i].flags);
        }
    }
    emitter->alloc->free(emitter->alloc->ctx, list.items);
}

int riscv32_emit_static_region(TcRiscv32Emitter *emitter) {
    uint64_t size = 0;
    uint8_t *bytes = NULL;
    size_t i;
    uint64_t pos;
    riscv32_TcRiscv32DescList list;
    for (i = 0; i < emitter->ir->nobjects; i++) {
        const TcObject *object = &emitter->ir->objects[i];
        if (object->region != TC_REG_STATIC) {
            continue;
        }
        if (object->offset > UINT64_MAX - object->size) {
            tc_riscv32_error(emitter, "static object offset overflows");
            return 0;
        }
        if (object->offset + object->size > size) {
            size = object->offset + object->size;
        }
    }
    if (size > (uint64_t)SIZE_MAX) {
        tc_riscv32_error(emitter, "static data is too large");
        return 0;
    }
    bytes = (uint8_t *)tc_allocator_calloc(emitter->alloc, (size_t)(size == 0 ? 1u : size), 1u);
    if (bytes == NULL) {
        tc_riscv32_oom(emitter,
                       "out of memory while building static data");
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
            tc_riscv32_error(emitter, "static object initializer overflows");
            return 0;
        }
        if (object->init->size != 0) {
            if (object->init->bytes == NULL) {
                emitter->alloc->free(emitter->alloc->ctx, bytes);
                tc_riscv32_error(emitter,
                                 "static initializer has no bytes");
                return 0;
            }
            memcpy(bytes + object->offset, object->init->bytes,
                   object->init->size);
        }
    }
    tc_riscv32_write(emitter, "\n  .data\n  .p2align 3\n"
                              "  .globl %s\n"
                              "  .type %s, @object\n%s:\n",
                     TC_RT_SYM_STATIC_START, TC_RT_SYM_STATIC_START,
                     TC_RT_SYM_STATIC_START);
    pos = 0;
    while (pos < size) {
        uint64_t run = 0;
        while (pos + run < size && bytes[pos + run] == 0) {
            run++;
        }
        if (run >= 8u) {
            tc_riscv32_write(emitter, "  .zero %llu\n",
                             (unsigned long long)run);
            pos += run;
            continue;
        }
        tc_riscv32_write(emitter, "  .byte 0x%02x\n", (unsigned)bytes[pos]);
        pos++;
    }
    if (size == 0) {
        tc_riscv32_write(emitter, "  .byte 0\n");
    }
    tc_riscv32_write(emitter, "  .globl %s\n%s:\n",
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
        desc.type_id = tc_riscv32_type_id(emitter, object->type);
        desc.flags = (object->writable ? TC_RT_OBJECT_WRITABLE : 0) |
                     (object->init != NULL ? TC_RT_OBJECT_HAS_INIT : 0);
        if (!riscv32_desc_push(emitter, &list, desc)) {
            tc_riscv32_oom(emitter, "out of memory");
            emitter->alloc->free(emitter->alloc->ctx, list.items);
            return 0;
        }
        if (!riscv32_add_field_descs(emitter, &list, object->offset, object->type,
                             object->writable)) {
            emitter->alloc->free(emitter->alloc->ctx, list.items);
            return 0;
        }
    }
    tc_riscv32_write(emitter, "  .section .rodata.tc_static_objects,\"a\",%%progbits\n  .p2align 3\n"
                              "  .globl %s\n%s:\n",
                     TC_RT_SYM_STATIC_OBJECTS, TC_RT_SYM_STATIC_OBJECTS);
    if (list.count == 0) {
        tc_riscv32_write(emitter,
                         "  .quad 0\n  .quad 0\n  .long 0\n  .long 0\n");
    } else {
        for (i = 0; i < list.count; i++) {
            tc_riscv32_write(emitter,
                             "  .quad %llu\n  .quad %llu\n  .long %u\n"
                             "  .long %u\n",
                             (unsigned long long)list.items[i].offset,
                             (unsigned long long)list.items[i].size,
                             (unsigned)list.items[i].type_id,
                             (unsigned)list.items[i].flags);
        }
    }
    tc_riscv32_write(emitter,
                     "  .p2align 3\n  .globl %s\n%s:\n  .quad %llu\n",
                     TC_RT_SYM_STATIC_OBJECT_COUNT,
                     TC_RT_SYM_STATIC_OBJECT_COUNT,
                     (unsigned long long)list.count);
    emitter->alloc->free(emitter->alloc->ctx, list.items);
    return 1;
}

/* ------------------------------------------------------------------------- */
/* Platform constants, source strings and shadow storage.                    */
/* ------------------------------------------------------------------------- */

void riscv32_emit_platform_constants(TcRiscv32Emitter *emitter) {
    tc_riscv32_write(
        emitter,
        "\n  .data\n  .p2align 3\n"
        "  .globl %s\n%s:\n  .quad %llu\n"
        "  .globl %s\n%s:\n  .quad %llu\n"
        "  .globl %s\n%s:\n  .quad %llu\n"
        "  .globl %s\n%s:\n  .quad %llu\n"
        "  .globl %s\n%s:\n  .quad %llu\n"
        "  .globl %s\n%s:\n  .quad %llu\n"
        "  .globl %s\n%s:\n  .quad %llu\n"
        "  .globl %s\n%s:\n  .quad %llu\n",
        TC_RT_SYM_DEVICE_BASE, TC_RT_SYM_DEVICE_BASE,
        (unsigned long long)emitter->profile->region[TC_REG_DEVICE].base,
        TC_RT_SYM_DEVICE_SIZE, TC_RT_SYM_DEVICE_SIZE,
        (unsigned long long)emitter->profile->region[TC_REG_DEVICE].size,
        TC_RT_SYM_DEVICE_POLICY, TC_RT_SYM_DEVICE_POLICY,
        (unsigned long long)emitter->profile->device,
        TC_RT_SYM_HEAP_BASE, TC_RT_SYM_HEAP_BASE,
        (unsigned long long)emitter->profile->region[TC_REG_HEAP].base,
        TC_RT_SYM_HEAP_SIZE, TC_RT_SYM_HEAP_SIZE,
        (unsigned long long)emitter->profile->region[TC_REG_HEAP].size,
        TC_RT_SYM_CHECKED, TC_RT_SYM_CHECKED,
        (unsigned long long)(emitter->profile->checked_build ? 1u : 0u),
        TC_RT_SYM_NORMAL_STATUS, TC_RT_SYM_NORMAL_STATUS,
        (unsigned long long)(emitter->profile->exit.normal_status),
        TC_RT_SYM_TRAP_STATUS, TC_RT_SYM_TRAP_STATUS,
        (unsigned long long)(emitter->profile->exit.trap_status));
}

void riscv32_emit_static_shadow(TcRiscv32Emitter *emitter) {
    uint64_t size = 1;
    size_t i;
    for (i = 0; i < emitter->ir->nobjects; i++) {
        const TcObject *object = &emitter->ir->objects[i];
        if (object->region != TC_REG_STATIC) {
            continue;
        }
        if (object->offset + object->size > size) {
            size = object->offset + object->size;
        }
    }
    size = (size + 7u) / 8u;
    tc_riscv32_write(emitter,
                     "\n  .bss\n  .p2align 3\n"
                     "  .globl %s\n%s:\n  .zero %llu\n",
                     TC_RT_SYM_STATIC_SHADOW, TC_RT_SYM_STATIC_SHADOW,
                     (unsigned long long)size);
}

void riscv32_emit_source_file_strings(TcRiscv32Emitter *emitter) {
    size_t i;
    if (emitter->source_files.count == 0) {
        return;
    }
    tc_riscv32_write(emitter, "\n  .section .rodata.tc_source_files,\"a\",%%progbits\n");
    for (i = 0; i < emitter->source_files.count; i++) {
        const char *p = tc_source_files_at(&emitter->source_files, i);
        if (p == NULL) {
            tc_riscv32_internal_error(emitter, "invalid source-file table");
            return;
        }
        tc_riscv32_write(emitter, ".Lsource_file_%zu:\n  .asciz \"", i);
        while (*p != '\0') {
            unsigned char c = (unsigned char)*p++;
            if (c == '"' || c == '\\') {
                tc_riscv32_write(emitter, "\\%c", c);
            } else if (c >= 0x20 && c < 0x7f) {
                tc_riscv32_write(emitter, "%c", c);
            } else {
                tc_riscv32_write(emitter, "\\%03o", (unsigned)c);
            }
        }
        tc_riscv32_write(emitter, "\"\n");
    }
}
