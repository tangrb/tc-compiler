/* TC 0.0.47 GDBstub support module: gdb_monitor.c. */
#if defined(__APPLE__)
#define _DARWIN_C_SOURCE
#else
#define _POSIX_C_SOURCE 200809L
#endif

#include "vm/gdb_internal.h"

#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <limits.h>
#include <netinet/in.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <sys/un.h>
#include <unistd.h>

#include "base/fd.h"
#include "diagnostic/diagnostic.h"
#include "ir/print.h"
#include "runtime/input.h"
#include "runtime/semantics.h"
#include "vm/debug_elf.h"
#include "vm/gdb_journal.h"
#include "vm/gdb_peer.h"
#include "vm/gdb_rsp.h"
#include "vm/internal.h"


int handle_regs_packet(TcGdbSession *session) {
    TcGdbText text = {0};
    monitor_registers(session, &text);
    if (text.failed) {
        text_dispose(&text);
        return fail_oom(session);
    }
    {
        int ok = send_packet(session, text.data, text.len);
        text_dispose(&text);
        return ok;
    }
}

static int monitor_print_ir(TcGdbSession *session, const TcInstr *instr,
                            TcGdbText *out) {
    TcIR view;
    TcUnit unit;
    TcBlock block;
    char *printed = NULL;
    size_t printed_len = 0u;
    FILE *stream = open_memstream(&printed, &printed_len);
    int found = 0;
    if (stream == NULL) {
        return 0;
    }
    memset(&view, 0, sizeof(view));
    memset(&unit, 0, sizeof(unit));
    memset(&block, 0, sizeof(block));
    block.instrs = (TcInstr *)instr;
    block.n = 1u;
    unit.blocks = &block;
    unit.nblocks = 1u;
    unit.func_id = TC_UNIT_TOP_LEVEL;
    view = *session->vm->ir;
    view.nfuncs = 0u;
    view.nconsts = 0u;
    view.nobjects = 0u;
    view.nstructs = 0u;
    view.units = &unit;
    view.nunits = 1u;
    if (tc_ir_print(&view, stream) == 0 && fflush(stream) == 0) {
        char *line = printed;
        while (line != NULL && *line != '\0') {
            char *end = strchr(line, '\n');
            size_t line_len = end != NULL ? (size_t)(end - line) + 1u
                                          : strlen(line);
            if (line_len > 6u && memcmp(line, "      ", 6u) == 0) {
                text_append(out, line + 6u, line_len - 6u);
                found = 1;
                break;
            }
            line = end != NULL ? end + 1 : NULL;
        }
    }
    fclose(stream);
    free(printed);
    return found && !out->failed;
}

static int vreg_definition_dominates(const TcVmFrame *frame, uint32_t vreg,
                                     uint32_t current_block,
                                     size_t current_pc, const TcVmObject *object) {
    const TcUnit *unit = frame->unit;
    size_t bi;
    size_t ii;
    int found = 0;
    if (object != NULL && !object->writable) {
        return 1;
    }
    for (bi = 0u; bi < unit->nblocks; bi++) {
        const TcBlock *block = &unit->blocks[bi];
        for (ii = 0u; ii < block->n; ii++) {
            const TcInstr *instr = &block->instrs[ii];
            uint32_t base = instr->dst.kind == TC_OP_VREG
                                ? instr->dst.vreg
                                : instr->dst.kind == TC_OP_FIELD
                                      ? instr->dst.field.base
                                      : UINT32_MAX;
            if (base != vreg) {
                continue;
            }
            found = 1;
            if (bi == current_block) {
                if (ii < current_pc) {
                    return 1;
                }
            } else {
                /* The definition dominates precisely when the current block
                 * cannot be reached without passing through its block. */
                uint8_t *seen = (uint8_t *)calloc(unit->nblocks, 1u);
                uint32_t *stack = (uint32_t *)malloc(unit->nblocks * sizeof(uint32_t));
                size_t top = 0u;
                int bypass = 0;
                if (seen == NULL || stack == NULL) {
                    free(seen);
                    free(stack);
                    return -1;
                }
                if (unit->entry == bi) {
                    free(seen);
                    free(stack);
                    return 1;
                }
                seen[unit->entry] = 1u;
                stack[top++] = unit->entry;
                while (top != 0u && !bypass) {
                    const TcBlock *at = &unit->blocks[stack[--top]];
                    size_t s;
                    for (s = 0u; s < at->nsucc; s++) {
                        uint32_t next = at->succs[s];
                        if (next >= unit->nblocks || next == bi) {
                            continue;
                        }
                        if (next == current_block) {
                            bypass = 1;
                            break;
                        }
                        if (!seen[next]) {
                            seen[next] = 1u;
                            stack[top++] = next;
                        }
                    }
                }
                free(seen);
                free(stack);
                if (!bypass) {
                    return 1;
                }
            }
        }
    }
    (void)found;
    return 0;
}

int monitor_vreg(TcGdbSession *session, const char *args, TcGdbText *out) {
    const TcVmFrame *frame;
    const char *raw = args;
    const char *colon;
    uint64_t number;
    size_t raw_len;
    size_t digits_len;
    const TcType *type;
    const TcVmObject *object = NULL;
    uint32_t vreg;
    if (session->state == TC_GDB_TERMINATED && !session->vm->result->trapped) {
        return 0;
    }
    if (!current_frame(session, &frame)) {
        return 0;
    }
    raw_len = strlen(raw);
    colon = strrchr(raw, ':');
    digits_len = colon != NULL ? strlen(colon + 1) : raw_len;
    if (!parse_decimal(colon != NULL ? colon + 1 : raw, digits_len, &number) ||
        number >= frame->unit->nvregs) {
        return 0;
    }
    vreg = (uint32_t)number;
    if (colon != NULL) {
        const char *selector = raw;
        size_t selector_len = (size_t)(colon - raw);
        if (frame->func_id == TC_UNIT_TOP_LEVEL) {
            if (selector_len != 5u || memcmp(selector, "<top>", 5u) != 0) {
                return 0;
            }
        } else {
            const char *split = strrchr(selector, ':');
            const TcFunc *func = &session->vm->ir->funcs[frame->func_id];
            const char *module = session->vm->ir->modules[func->module].path;
            if (split == NULL) {
                return 0;
            }
            {
                size_t module_len = (size_t)(split - selector);
                size_t func_len = selector_len - module_len - 1u;
                if (module_len != strlen(module) ||
                    memcmp(selector, module, module_len) != 0 ||
                    func_len != strlen(func->name) ||
                    memcmp(split + 1, func->name, func_len) != 0) {
                    return 0;
                }
            }
        }
    }
    type = frame->unit->vreg_types[vreg];
    if (type == NULL || type->tag == TC_TY_STRUCT || type->tag == TC_TY_VOID) {
        return 0;
    }
    if (frame->vreg_obj[vreg] != UINT32_MAX &&
        frame->vreg_obj[vreg] < session->vm->nobjects) {
        object = &session->vm->objects[frame->vreg_obj[vreg]];
    }
    {
        const TcInstr *instr;
        uint32_t bb;
        uint32_t insn;
        int dominates;
        if (!location_for_frame(session, frame, &instr, &bb, &insn)) {
            return 0;
        }
        dominates = vreg_definition_dominates(frame, vreg, bb, insn, object);
        if (dominates < 0) {
            fail_oom(session);
            return 0;
        }
        if (!dominates) {
            return 0;
        }
    }
    if (type->tag == TC_TY_PTR || type->tag == TC_TY_FNPTR) {
        uint64_t value = frame->regs[vreg].bits;
        if (value == 0u) {
            text_puts(out, "null\n");
            return 1;
        }
        {
            unsigned i;
            int found = 0;
            for (i = 0u; i < (unsigned)TC_REGION_COUNT; i++) {
                const TcRegionDesc *desc = &session->profile->region[i];
                if (value >= desc->base && value - desc->base < desc->size) {
                    text_printf(out, "%s+0x%" PRIx64 "\n", region_name((TcRegionKind)i),
                                value - desc->base);
                    found = 1;
                    break;
                }
            }
            if (!found) {
                text_printf(out, "0x%0*" PRIx64 "\n", session->vm->W == 32u ? 8 : 16,
                            value);
            }
        }
        return !out->failed;
    }
    {
        unsigned bits = tc_type_bits(type, session->vm->W);
        if (bits == 0u || bits > 64u) {
            return 0;
        }
        text_printf(out, "0x%0*" PRIx64 "\n", (int)(bits / 4u),
                    frame->regs[vreg].bits & tc_sem_mask(bits));
    }
    return !out->failed;
}

int monitor_ir_command(TcGdbSession *session, const char *args,
                              TcGdbText *out) {
    uint64_t address;
    if (*args == '\0') {
        if (session->state == TC_GDB_TERMINATED ||
            !valid_instruction_address(session, session->vm->debug_pc)) {
            return 0;
        }
        address = session->vm->debug_pc;
    } else {
        size_t len;
        if (args[0] != '0' || args[1] != 'x') {
            return 0;
        }
        len = strlen(args + 2);
        if (len == 0u || len > 16u) {
            return 0;
        }
        if (!parse_hex(args + 2, len, &address) ||
            (session->vm->W == 32u && address > UINT32_MAX) ||
            !valid_instruction_address(session, address)) {
            return 0;
        }
    }
    return monitor_print_ir(session,
        session->vm->debug_linemap->entries[
            (address - session->vm->debug_code_base) / 4u].instr, out);
}

int monitor_frames(TcGdbSession *session, TcGdbText *out) {
    size_t i;
    for (i = 0u; i < session->vm->nframes; i++) {
        const TcVmFrame *frame = &session->vm->frames[i];
        const TcInstr *instr;
        uint32_t bb;
        uint32_t insn;
        size_t index = 0u;
        if (!frame->valid) {
            continue;
        }
        if (!location_for_frame(session, frame, &instr, &bb, &insn) ||
            !tc_linemap_instr_index(session->vm->debug_linemap, instr, &index)) {
            return 0;
        }
        if (frame->func_id == TC_UNIT_TOP_LEVEL) {
            text_printf(out,
                "depth=%zu kind=unit module=%s func=<top> insn=%zu @%s:%u:%u\n",
                i, entity_module(session, frame), index, instr->span.file,
                instr->span.line, instr->span.column);
        } else {
            const TcFunc *func = &session->vm->ir->funcs[frame->func_id];
            text_printf(out,
                "depth=%zu kind=function module=%s func=%s insn=%zu @%s:%u:%u\n",
                i, session->vm->ir->modules[func->module].path, func->name,
                index, instr->span.file, instr->span.line, instr->span.column);
        }
    }
    return !out->failed;
}

int monitor_objects(TcGdbSession *session, TcGdbText *out) {
    size_t i;
    for (i = 0u; i < session->vm->nobjects; i++) {
        const TcVmObject *object = &session->vm->objects[i];
        const char *lifetime = "?";
        if (object->ir_object < session->vm->ir->nobjects) {
            const TcObject *source = &session->vm->ir->objects[object->ir_object];
            lifetime = source->lifetime == TC_LIFE_FRAME ? "frame"
                       : source->lifetime == TC_LIFE_PROGRAM ? "program"
                                                              : "host";
        }
        text_printf(out,
            "id=o%u region=%s offset=0x%" PRIx64 " size=%" PRIu64
            " lifetime=%s frame=%u\n",
            object->ir_object == UINT32_MAX ? (unsigned)i : object->ir_object,
            region_name(object->region),
            object->start - session->profile->region[object->region].base,
            object->size, lifetime,
            object->frame == UINT32_MAX ? 0u : object->frame);
    }
    return !out->failed;
}

int monitor_funcs(TcGdbSession *session, TcGdbText *out) {
    size_t i;
    for (i = 0u; i < session->vm->ir->nfuncs; i++) {
        const TcFunc *func = &session->vm->ir->funcs[i];
        const TcUnit *unit = func->body;
        size_t first = SIZE_MAX;
        size_t last = 0u;
        size_t bi;
        if (unit == NULL) {
            continue;
        }
        for (bi = 0u; bi < unit->nblocks; bi++) {
            size_t ii;
            for (ii = 0u; ii < unit->blocks[bi].n; ii++) {
                size_t index;
                if (!tc_linemap_instr_index(session->vm->debug_linemap,
                                            &unit->blocks[bi].instrs[ii], &index)) {
                    return 0;
                }
                if (first == SIZE_MAX || index < first) {
                    first = index;
                }
                if (index > last) {
                    last = index;
                }
            }
        }
        if (first != SIZE_MAX) {
            uint64_t funcaddr = tc_vm_func_address(session->vm, (uint32_t)i);
            text_printf(out,
                "module=%s func=%s funcaddr=%s+0x%" PRIx64
                " insns=[%zu,%zu] addr=[0x%" PRIx64 ",0x%" PRIx64 "]\n",
                session->vm->ir->modules[func->module].path, func->name,
                region_name(TC_REG_CODE),
                funcaddr - session->profile->region[TC_REG_CODE].base,
                first, last, session->vm->debug_code_base + first * 4u,
                session->vm->debug_code_base + last * 4u);
        }
    }
    return !out->failed;
}

int monitor_regions(TcGdbSession *session, TcGdbText *out) {
    static const TcRegionKind order[TC_REGION_COUNT] = {
        TC_REG_FRAME, TC_REG_STATIC, TC_REG_DEVICE, TC_REG_HEAP, TC_REG_CODE
    };
    size_t i;
    for (i = 0u; i < (unsigned)TC_REGION_COUNT; i++) {
        TcRegionKind region = order[i];
        uint64_t used = 0u;
        if (region == TC_REG_FRAME) {
            used = session->vm->frame_top;
        } else if (region == TC_REG_STATIC) {
            used = session->vm->static_size;
        }
        text_printf(out, "%s base=0x%" PRIx64 " size=0x%" PRIx64 " used=%" PRIu64 "\n",
                    region_name(region), session->profile->region[region].base,
                    session->profile->region[region].size, used);
    }
    return !out->failed;
}

int monitor_stats(TcGdbSession *session, TcGdbText *out) {
    typedef struct {
        char name[64];
        uint64_t count;
    } TcGdbOpCount;
    TcVmStats *stats = session->vm->stats;
    TcGdbOpCount *counts;
    size_t count = 0u;
    size_t i;
    if (stats == NULL) {
        return 0;
    }
    text_printf(out,
        "executed=%" PRIu64 "\ndepth_max=%" PRIu64 "\n"
        "region_peak.frame=%" PRIu64 "\nregion_peak.static=%" PRIu64 "\n"
        "region_peak.device=%" PRIu64 "\nregion_peak.heap=%" PRIu64 "\n"
        "region_peak.code=%" PRIu64 "\nallocations=%" PRIu64 "\nio_bytes=%" PRIu64 "\n",
        stats->executed, stats->depth_max, stats->region_peak[TC_REG_FRAME],
        stats->region_peak[TC_REG_STATIC], stats->region_peak[TC_REG_DEVICE],
        stats->region_peak[TC_REG_HEAP], stats->region_peak[TC_REG_CODE],
        stats->allocations, stats->io_bytes);
    if (stats->trapped) {
        const TcDiagInfo *info = tc_diag_info((TcDiagCode)stats->first_trap);
        text_printf(out, "first_trap=%s\n", info != NULL ? info->symbol : "TC_RE_TRAP");
    }
    counts = (TcGdbOpCount *)calloc((size_t)TC_VM_OP_SLOT_COUNT,
                                   sizeof(*counts));
    if (counts == NULL) {
        return fail_oom(session);
    }
    for (i = 0u; i < (size_t)TC_VM_OP_SLOT_COUNT; i++) {
        if (stats->op_counts[i] != 0u) {
            TcInstr instr;
            memset(&instr, 0, sizeof(instr));
            instr.op = (TcOpcode)(i / 6u);
            instr.mode = (TcOpMode)(i % 6u);
            (void)tc_ir_instr_name(&instr, counts[count].name,
                                   sizeof(counts[count].name));
            counts[count].count = stats->op_counts[i];
            count++;
        }
    }
    /* Sort the small fixed table directly by name. */
    for (i = 1u; i < count; i++) {
        TcGdbOpCount value = counts[i];
        size_t j = i;
        while (j != 0u && strcmp(counts[j - 1u].name, value.name) > 0) {
            counts[j] = counts[j - 1u];
            j--;
        }
        counts[j] = value;
    }
    for (i = 0u; i < count; i++) {
        text_printf(out, "op.%s=%" PRIu64 "\n", counts[i].name, counts[i].count);
    }
    free(counts);
    return !out->failed;
}

int monitor_trap(TcGdbSession *session, TcGdbText *out) {
    const TcVmResult *result = session->vm->result;
    const TcDiagInfo *info;
    char op[64];
    if (!result->trapped) {
        return 0;
    }
    info = tc_diag_info((TcDiagCode)result->kind);
    tc_ir_instr_name(&(TcInstr){.op = result->op}, op, sizeof(op));
    text_printf(out,
        "code=%s span=%s:%u:%u kind=trap module=%s func=%s bb=%u insn=%u op=%s depth=%u\n",
        info != NULL ? info->symbol : "TC_RE_IO",
        result->span.file != NULL ? result->span.file : "-",
        result->span.line, result->span.column,
        result->module != NULL ? result->module : "-",
        result->func != NULL ? result->func : "-",
        result->bb, result->insn, op, result->depth);
    return !out->failed;
}

int send_monitor_text(TcGdbSession *session, const TcGdbText *text) {
    size_t pos = 0u;
    while (pos < text->len) {
        size_t take = text->len - pos;
        TcGdbText packet = {0};
        int ok;
        if (take > (TC_GDB_RSP_PACKET_SIZE - 1u) / 2u) {
            take = (TC_GDB_RSP_PACKET_SIZE - 1u) / 2u;
        }
        if (!text_append(&packet, "O", 1u)) {
            text_dispose(&packet);
            return fail_oom(session);
        }
        {
            size_t i;
            static const char digits[] = "0123456789abcdef";
            if (!text_reserve(&packet, take * 2u)) {
                text_dispose(&packet);
                return fail_oom(session);
            }
            for (i = 0u; i < take; i++) {
                packet.data[packet.len++] = digits[text->data[pos + i] >> 4u];
                packet.data[packet.len++] = digits[text->data[pos + i] & 15u];
            }
            packet.data[packet.len] = 0u;
        }
        ok = send_packet(session, packet.data, packet.len);
        text_dispose(&packet);
        if (!ok) {
            return 0;
        }
        pos += take;
    }
    return 1;
}
