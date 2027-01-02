/* TC 0.0.47 GDBstub support module: gdb_dispatch.c. */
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


int dispatch_packet(TcGdbSession *session, const uint8_t *data,
                           size_t len) {
    if (len == 0u) {
        return send_text(session, "");
    }
    if (len >= 10u && memcmp(data, "qSupported", 10u) == 0) {
        return send_text(session,
            "PacketSize=4000;vContSupported+;QStartNoAckMode+;"
            "qXfer:features:read+;qXfer:memory-map:read+");
    }
    if (len >= 15u && memcmp(data, "QStartNoAckMode", 15u) == 0) {
        int ok = send_ok(session);
        if (ok) {
            session->no_ack = 1;
        }
        return ok;
    }
    if (data[0] == '!' && len == 1u) {
        session->extended = 1;
        return send_ok(session);
    }
    if (data[0] == '?' && len == 1u) {
        char reply[32];
        if (session->state == TC_GDB_TERMINATED) {
            snprintf(reply, sizeof(reply), "W%02x",
                     (unsigned)(session->vm->result->trapped
                                    ? session->profile->exit.trap_status
                                    : session->profile->exit.normal_status) & 255u);
            return send_text(session, reply);
        }
        return send_text(session, session->stop_reason_interrupt
                                     ? "T02thread:1;"
                                     : "T05thread:1;");
    }
    if (data[0] == 'g' && len == 1u) {
        return handle_regs_packet(session);
    }
    if (data[0] == 'G') {
        return send_error(session);
    }
    if (data[0] == 'p' && len > 1u) {
        return handle_register_read(session, data + 1, len - 1u);
    }
    if (data[0] == 'P' && len > 1u) {
        return handle_register_write(session, data + 1, len - 1u);
    }
    if (data[0] == 'm' && len > 1u) {
        return handle_memory_read(session, data + 1, len - 1u);
    }
    if (data[0] == 'M' && len > 1u) {
        return handle_memory_write(session, data + 1, len - 1u);
    }
    if (data[0] == 'X') {
        return send_error(session);
    }
    if ((data[0] == 'Z' || data[0] == 'z') && len > 1u) {
        if ((data[1] == '0' || data[1] == '1') && len > 3u && data[2] == ',') {
            return handle_breakpoint(session, data[0] == 'Z', data + 3, len - 3u);
        }
        if (data[1] >= '2' && data[1] <= '4') {
            return send_error(session);
        }
        return send_error(session);
    }
    if ((data[0] == 's' && len == 1u) || (data[0] == 'S' && len == 3u) ||
        (data[0] == 'c' && len == 1u) || (data[0] == 'C' && len == 3u)) {
        if (session->state == TC_GDB_TERMINATED) {
            return send_terminated_reply(session);
        }
        return handle_execute(session, data[0] == 's' || data[0] == 'S');
    }
    if (memcmp(data, "vCont", 5u) == 0) {
        if (session->state == TC_GDB_TERMINATED && len > 6u) {
            return send_terminated_reply(session);
        }
        return handle_vcont(session, data, len);
    }
    if (memcmp(data, "qXfer:", 6u) == 0) {
        return handle_q_xfer(session, data, len);
    }
    if (memcmp(data, "qRcmd,", 6u) == 0) {
        return handle_monitor(session, data, len);
    }
    if (data[0] == 'H' || memcmp(data, "qC", 2u) == 0 ||
        memcmp(data, "qfThreadInfo", 11u) == 0 ||
        memcmp(data, "qsThreadInfo", 11u) == 0 ||
        memcmp(data, "qAttached", 9u) == 0) {
        return handle_thread_packet(session, data, len);
    }
    if (len == 3u && data[0] == 'R' &&
        hex_digit_value((char)data[1]) >= 0 &&
        hex_digit_value((char)data[2]) >= 0) {
        uint32_t top;
        if (!session->extended || tc_gdb_journal_failed(session->journal)) {
            return send_error(session);
        }
        if (!tc_vm_reset(session->vm) ||
            !tc_vm_debug_push_top(session->vm, &top)) {
            session->fatal_io = session->vm->impl == TC_IMPL_IO;
            session->fatal_oom = session->vm->impl == TC_IMPL_OOM;
            session->exiting = 1;
            session->closing = 1;
            return send_error(session);
        }
        session->vm->debug_frame = top;
        session->vm->current_unit = session->vm->frames[top].unit;
        session->vm->current_bb = 0u;
        session->vm->current_insn = 0u;
        if (session->vm->current_unit->nblocks != 0u &&
            session->vm->current_unit->blocks[0].n != 0u) {
            session->vm->current_instr =
                &session->vm->current_unit->blocks[0].instrs[0];
            session->vm->current_span = session->vm->current_instr->span;
        }
        session->state = TC_GDB_STOPPED;
        session->stop_reason_interrupt = 0;
        heap_patches_clear(session);
        session->monitor_mode = TC_GDB_MONITOR_NONE;
        session->monitor_have_target = 0;
        session->skip_breakpoint = 0;
        if (session->vm->stats != NULL) {
            session->vm->stats->region_peak[TC_REG_CODE] =
                ((uint64_t)session->vm->ir->nfuncs + 1u) * 16u;
            for (size_t i = 0u; i < session->vm->ir->nobjects; i++) {
                const TcObject *object = &session->vm->ir->objects[i];
                if (object->region == TC_REG_STATIC &&
                    object->offset + object->size >
                        session->vm->stats->region_peak[TC_REG_STATIC]) {
                    session->vm->stats->region_peak[TC_REG_STATIC] =
                        object->offset + object->size;
                }
            }
        }
        tc_vm_trace_header(session->vm);
        return 1;
    }
    if (data[0] == 'D' && len == 1u) {
        if (session->extended) {
            return session->state == TC_GDB_RUNNING ? 1 : send_error(session);
        }
        clear_breakpoints(session);
        if (session->state == TC_GDB_TERMINATED) {
            session->exiting = 1;
            session->closing = 1;
            return send_ok(session);
        }
        session->detached = 1;
        session->closing = 1;
        return send_ok(session);
    }
    if (data[0] == 'k' && len == 1u) {
        if (session->state != TC_GDB_TERMINATED) {
            return send_error(session);
        }
        session->exiting = 1;
        session->closing = 1;
        return 1;
    }
    if (memcmp(data, "vKill", 5u) == 0 && len == 5u) {
        if (session->state != TC_GDB_TERMINATED) {
            return send_error(session);
        }
        session->exiting = 1;
        session->closing = 1;
        return send_ok(session);
    }
    return send_text(session, "");
}
