/* TC 0.0.47 GDBstub support module: gdb_packet.c. */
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


int handle_memory_read(TcGdbSession *session, const uint8_t *data,
                              size_t len) {
    uint64_t address;
    uint64_t size;
    TcRegionKind region;
    uint64_t offset;
    uint8_t *host;
    int ok;
    int oom;
    TcGdbText text = {0};
    uint64_t i;
    if (len == 0u) {
        return send_error(session);
    }
    {
        const uint8_t *comma = (const uint8_t *)memchr(data, ',', len);
        if (comma == NULL ||
            (size_t)(comma - data) > (session->vm->W == 32u ? 8u : 16u) ||
            (size_t)(data + len - comma - 1) > 16u ||
            !payload_hex(data, (size_t)(comma - data), &address) ||
            !payload_hex(comma + 1, (size_t)(data + len - comma - 1), &size)) {
            return send_error(session);
        }
    }
    if (session->vm->W == 32u && address > UINT32_MAX) {
        return send_error(session);
    }
    if (address >= session->vm->debug_code_base) {
        uint64_t code_size = (uint64_t)session->vm->debug_linemap->count * 4u;
        uint64_t displacement = address - session->vm->debug_code_base;
        if (displacement < code_size && size <= code_size - displacement) {
            if (size > (SIZE_MAX - 1u) / 2u ||
                !text_reserve(&text, (size_t)size * 2u)) {
                oom = text.failed;
                text_dispose(&text);
                return oom ? fail_oom(session) : send_error(session);
            }
            memset(text.data, '0', (size_t)size * 2u);
            text.len = (size_t)size * 2u;
            text.data[text.len] = 0u;
            ok = send_packet(session, text.data, text.len);
            text_dispose(&text);
            return ok;
        }
    }
    if (!memory_region(session, address, size, &region, &offset)) {
        return send_error(session);
    }
    host = memory_host(session, region, offset, size, &ok);
    if (!ok || size > (SIZE_MAX - 1u) / 2u ||
        !text_reserve(&text, (size_t)size * 2u)) {
        oom = text.failed;
        text_dispose(&text);
        return oom ? fail_oom(session) : send_error(session);
    }
    for (i = 0u; i < size; i++) {
        static const char digits[] = "0123456789abcdef";
        uint8_t byte = 0u;
        if (host != NULL) {
            byte = host[i];
        }
        text.data[text.len++] = digits[byte >> 4u];
        text.data[text.len++] = digits[byte & 15u];
    }
    if (region == TC_REG_HEAP && size != 0u) {
        uint8_t *bytes = (uint8_t *)malloc((size_t)size);
        if (bytes == NULL) {
            text_dispose(&text);
            return fail_oom(session);
        }
        memset(bytes, 0, (size_t)size);
        heap_read_overlay(session, address, bytes, (size_t)size);
        for (i = 0u; i < size; i++) {
            text.data[text.len - (size_t)size * 2u + i * 2u] =
                "0123456789abcdef"[bytes[i] >> 4u];
            text.data[text.len - (size_t)size * 2u + i * 2u + 1u] =
                "0123456789abcdef"[bytes[i] & 15u];
        }
        free(bytes);
    }
    text.data[text.len] = 0u;
    ok = send_packet(session, text.data, text.len);
    text_dispose(&text);
    return ok;
}

int handle_memory_write(TcGdbSession *session, const uint8_t *data,
                               size_t len) {
    const uint8_t *comma;
    const uint8_t *colon;
    uint64_t address;
    uint64_t size;
    TcRegionKind region;
    uint64_t offset;
    uint8_t *host;
    uint8_t *bytes = NULL;
    size_t bytes_len = 0u;
    size_t hex_len;
    int ok;
    if (!session->options->allow_write) {
        return send_error(session);
    }
    comma = (const uint8_t *)memchr(data, ',', len);
    if (comma == NULL) {
        return send_error(session);
    }
    colon = (const uint8_t *)memchr(comma + 1, ':', (size_t)(data + len - comma - 1));
    if (colon == NULL ||
        (size_t)(comma - data) > (session->vm->W == 32u ? 8u : 16u) ||
        (size_t)(colon - comma - 1) > 16u ||
        !payload_hex(data, (size_t)(comma - data), &address) ||
        !payload_hex(comma + 1, (size_t)(colon - comma - 1), &size) ||
        (session->vm->W == 32u && address > UINT32_MAX)) {
        return send_error(session);
    }
    hex_len = (size_t)(data + len - colon - 1);
    if (size > SIZE_MAX / 2u || hex_len != size * 2u) {
        return send_error(session);
    }
    if (size != 0u) {
        bytes = (uint8_t *)malloc((size_t)size);
        if (bytes == NULL) {
            return fail_oom(session);
        }
        if (tc_gdb_rsp_hex_decode((const char *)colon + 1, hex_len, bytes,
                                  (size_t)size, &bytes_len) != 0) {
            free(bytes);
            return send_error(session);
        }
    }
    if (!memory_region(session, address, size, &region, &offset) ||
        (region != TC_REG_FRAME && region != TC_REG_STATIC && region != TC_REG_HEAP)) {
        free(bytes);
        return send_error(session);
    }
    if (region == TC_REG_HEAP) {
        ok = heap_write(session, address, bytes, (size_t)size);
    } else {
        host = memory_host(session, region, offset, size, &ok);
        if (ok && host == NULL && size != 0u) {
            ok = 0;
        }
        if (ok) {
            if (host != NULL && size != 0u) {
                memcpy(host, bytes, (size_t)size);
            }
            mark_defined(session, region, offset, size);
        }
    }
    free(bytes);
    if (!ok && region == TC_REG_HEAP) {
        return fail_oom(session);
    }
    return ok ? send_ok(session) : send_error(session);
}

int handle_register_read(TcGdbSession *session, const uint8_t *data,
                                size_t len) {
    uint64_t regnum = 0u;
    int arch = arch_kind(session->profile);
    unsigned total = core_reg_count(arch) + 4u;
    if (!payload_hex(data, len, &regnum) || regnum >= total) {
        return send_error(session);
    }
    if (session->vm->W == 32u && arch != 0 && regnum == arch_pc_reg(arch) &&
        session->vm->debug_pc > UINT32_MAX) {
        return send_text(session, "xxxxxxxx");
    }
    if (regnum >= core_reg_count(arch)) {
        uint64_t value = 0u;
        char encoded[17];
        switch (regnum - core_reg_count(arch)) {
        case 0u: value = session->vm->debug_pc; break;
        case 1u:
            value = session->vm->debug_terminated && !session->vm->result->trapped
                        ? 0u
                        : (uint64_t)session->vm->depth;
            break;
        case 2u: value = current_frame_sp(session); break;
        default: value = session->vm->debug_insns; break;
        }
        encode_hex_le(value, 8u, encoded);
        return send_text(session, encoded);
    }
    if (regnum == arch_pc_reg(arch)) {
        char encoded[17];
        encode_hex_le(session->vm->debug_pc,
                      core_reg_bits(arch, (unsigned)regnum) / 8u, encoded);
        return send_text(session, encoded);
    }
    {
        char unavailable[17];
        unsigned width = core_reg_bits(arch, (unsigned)regnum) / 8u;
        memset(unavailable, 'x', width * 2u);
        unavailable[width * 2u] = '\0';
        return send_text(session, unavailable);
    }
}

int handle_register_write(TcGdbSession *session, const uint8_t *data,
                                 size_t len) {
    const uint8_t *equals;
    uint64_t regnum;
    uint64_t value;
    int arch = arch_kind(session->profile);
    unsigned pc_reg = arch_pc_reg(arch);
    unsigned width = core_reg_bits(arch, pc_reg) / 8u;
    const TcLineMapEntry *entry;
    TcVmFrame *frame;
    unsigned i;
    if (!session->options->allow_write || session->state == TC_GDB_TERMINATED) {
        return send_error(session);
    }
    equals = (const uint8_t *)memchr(data, '=', len);
    value = 0u;
    if (equals == NULL || !payload_hex(data, (size_t)(equals - data), &regnum) ||
        regnum != pc_reg || (size_t)(data + len - equals - 1) != width * 2u) {
        return send_error(session);
    }
    for (i = 0u; i < width; i++) {
        int high = hex_digit_value((char)equals[1u + i * 2u]);
        int low = hex_digit_value((char)equals[2u + i * 2u]);
        if (high < 0 || low < 0) {
            return send_error(session);
        }
        value |= (uint64_t)((unsigned)high * 16u + (unsigned)low) << (i * 8u);
    }
    if (!valid_instruction_address(session, value)) {
        return send_error(session);
    }
    if (session->vm->debug_frame >= session->vm->nframes) {
        return send_error(session);
    }
    entry = &session->vm->debug_linemap->entries[
        (value - session->vm->debug_code_base) / 4u];
    frame = &session->vm->frames[session->vm->debug_frame];
    if (!frame->valid || entry->func_id != frame->func_id) {
        return send_error(session);
    }
    frame->resume_block = entry->bb;
    frame->resume_pc = entry->insn;
    frame->has_resume = 1;
    frame->debug_counted = 0;
    session->vm->debug_pc = value;
    return send_ok(session);
}

int handle_q_xfer(TcGdbSession *session, const uint8_t *data, size_t len) {
    char *xml = NULL;
    const char *annex = NULL;
    const uint8_t *last_separator = NULL;
    const uint8_t *middle_colon = NULL;
    uint64_t offset;
    uint64_t length;
    size_t xml_len;
    size_t take;
    char prefix;
    TcGdbText response = {0};
    int ok;
    for (size_t i = 0u; i < len; i++) {
        if (data[i] == (uint8_t)':' || data[i] == (uint8_t)',') {
            last_separator = &data[i];
        }
    }
    if (last_separator == NULL) {
        return send_error(session);
    }
    for (size_t i = 0u; i < (size_t)(last_separator - data); i++) {
        if (data[i] == (uint8_t)':') {
            middle_colon = &data[i];
        }
    }
    if (middle_colon == NULL ||
        !payload_hex(middle_colon + 1,
                     (size_t)(last_separator - middle_colon - 1), &offset) ||
        !payload_hex(last_separator + 1,
                     (size_t)(data + len - last_separator - 1), &length)) {
        return send_error(session);
    }
    if (len > 31u && memcmp(data, "qXfer:features:read:target.xml:", 31u) == 0) {
        size_t cap = 16384u;
        xml = (char *)malloc(cap);
        if (xml == NULL || tc_gdb_rsp_target_xml(session->profile, xml, cap) != 0) {
            free(xml);
            return fail_oom(session);
        }
        annex = "target.xml";
    } else if (len > 22u && memcmp(data, "qXfer:memory-map:read:", 22u) == 0) {
        size_t cap = 4096u;
        xml = (char *)malloc(cap);
        if (xml == NULL || tc_gdb_rsp_memory_map_xml(session->profile, xml, cap) != 0) {
            free(xml);
            return fail_oom(session);
        }
        annex = "memory-map";
    }
    (void)annex;
    if (xml == NULL) {
        return send_text(session, "");
    }
    xml_len = strlen(xml);
    if (offset > xml_len) {
        free(xml);
        return send_error(session);
    }
    if (length > TC_GDB_RSP_PACKET_SIZE - 1u) {
        length = TC_GDB_RSP_PACKET_SIZE - 1u;
    }
    take = xml_len - (size_t)offset;
    if (take > length) {
        take = (size_t)length;
    }
    prefix = (size_t)offset + take < xml_len ? 'm' : 'l';
    if (!text_append(&response, &prefix, 1u) ||
        !text_append(&response, xml + offset, take)) {
        text_dispose(&response);
        free(xml);
        return fail_oom(session);
    }
    ok = send_packet(session, response.data, response.len);
    text_dispose(&response);
    free(xml);
    return ok;
}

const char *entity_module(const TcGdbSession *session,
                                 const TcVmFrame *frame) {
    if (frame->func_id == TC_UNIT_TOP_LEVEL) {
        size_t bi;
        if (frame->unit != NULL) {
            for (bi = 0u; bi < frame->unit->nblocks; bi++) {
                if (frame->unit->blocks[bi].n != 0u) {
                    return frame->unit->blocks[bi].instrs[0].span.file != NULL
                               ? frame->unit->blocks[bi].instrs[0].span.file
                               : "-";
                }
            }
        }
        return "-";
    }
    return session->vm->ir->modules[
        session->vm->ir->funcs[frame->func_id].module].path;
}

int location_for_frame(TcGdbSession *session, const TcVmFrame *frame,
                              const TcInstr **out_instr, uint32_t *out_bb,
                              uint32_t *out_insn) {
    if (session->vm->result->trapped && frame == &session->vm->frames[session->vm->debug_frame] &&
        session->vm->current_instr != NULL) {
        *out_instr = session->vm->current_instr;
        *out_bb = session->vm->current_bb;
        *out_insn = session->vm->current_insn;
        return 1;
    }
    if (frame->has_resume && frame->resume_block < frame->unit->nblocks) {
        const TcBlock *block = &frame->unit->blocks[frame->resume_block];
        if (frame->resume_pc < block->n) {
            *out_instr = &block->instrs[frame->resume_pc];
            *out_bb = frame->resume_block;
            *out_insn = (uint32_t)frame->resume_pc;
            return 1;
        }
    }
    if (frame->unit->entry < frame->unit->nblocks &&
        frame->unit->blocks[frame->unit->entry].n != 0u) {
        *out_instr = &frame->unit->blocks[frame->unit->entry].instrs[0];
        *out_bb = frame->unit->entry;
        *out_insn = 0u;
        return 1;
    }
    return 0;
}
