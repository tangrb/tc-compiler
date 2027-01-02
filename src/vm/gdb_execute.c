/* TC 0.0.47 GDBstub support module: gdb_execute.c. */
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


static int preserve_input_token(TcGdbSession *session) {
    TcInput *input = &session->vm->input;
    size_t remaining = input->replay != NULL
                           ? input->replay_len - input->replay_pos
                           : 0u;
    size_t buffered = input->len - input->pos;
    size_t combined;
    size_t offset;
    char *replay;
    if (input->token_len > SIZE_MAX - remaining ||
        buffered > SIZE_MAX - input->token_len - remaining) {
        return 0;
    }
    combined = input->token_len + remaining + buffered;
    if (combined == 0u) {
        return 1;
    }
    replay = (char *)input->alloc->alloc(input->alloc->ctx, combined);
    if (replay == NULL) {
        return 0;
    }
    offset = input->token_len;
    if (input->token_len != 0u) {
        memcpy(replay, input->token, input->token_len);
    }
    if (remaining != 0u) {
        memcpy(replay + offset, input->replay + input->replay_pos, remaining);
        offset += remaining;
    }
    if (buffered != 0u) {
        memcpy(replay + offset, input->buffer + input->pos, buffered);
    }
    if (input->replay != NULL) {
        input->alloc->free(input->alloc->ctx, input->replay);
    }
    input->replay = replay;
    input->replay_cap = combined;
    input->replay_len = combined;
    input->replay_pos = 0u;
    input->pos = 0u;
    input->len = 0u;
    /* Replayed bytes were already counted before the debugger paused. */
    input->consumed -= (uint64_t)input->token_len;
    input->token_len = 0u;
    input->token[0] = '\0';
    input->token_committed = 0;
    return 1;
}

static int run_instruction(TcGdbSession *session, int single) {
    TcVmFlow flow;
    uint32_t frame_index = session->vm->debug_frame;
    session->state = TC_GDB_RUNNING;
    session->stop_reason_interrupt = 0;
    session->suppress_trap_reply = 0;
    flow = tc_vm_execute_resume(session->vm, frame_index, single);
    if (session->input_paused) {
        session->input_paused = 0;
        if (!preserve_input_token(session)) {
            tc_vm_impl(session->vm, TC_IMPL_OOM);
            session->state = TC_GDB_TERMINATED;
            session->exiting = 1;
            return -1;
        }
    }
    if (flow == TC_VM_FLOW_FAIL) {
        session->state = TC_GDB_TERMINATED;
        session->vm->debug_terminated = 1;
        if (session->vm->result->trapped) {
            session->vm->debug_pc = tc_vm_debug_pc(session->vm);
            session->vm->debug_frame = session->vm->nframes - 1u;
        }
        if (session->vm->stats != NULL) {
            session->vm->stats->trapped = session->vm->result->trapped;
            session->vm->stats->first_trap = session->vm->result->kind;
        }
        tc_vm_trace_footer(session->vm,
                           session->vm->result->trapped ? "trap" : "error");
        if (!session->vm->result->trapped) {
            if (session->vm->impl == TC_IMPL_OK) {
                tc_vm_impl(session->vm, TC_IMPL_INTERNAL);
            }
            session->exiting = 1;
            return -1;
        }
        return 2;
    }
    if (flow == TC_VM_FLOW_END || flow == TC_VM_FLOW_RETURN) {
        session->state = TC_GDB_TERMINATED;
        session->vm->debug_terminated = 1;
        session->vm->debug_pc = session->vm->debug_code_base +
                                (uint64_t)session->vm->debug_linemap->count * 4u;
        session->vm->debug_frame = UINT32_MAX;
        if (session->vm->stats != NULL) {
            session->vm->stats->trapped = 0;
        }
        tc_vm_trace_footer(session->vm, "ok");
        return 1;
    }
    session->state = TC_GDB_STOPPED;
    return 0;
}

static int continue_execution(TcGdbSession *session, int single, int step_over) {
    int result;
    if (session->detached || session->exiting) {
        return 0;
    }
    if (session->state == TC_GDB_TERMINATED) {
        return session->vm->result->trapped ? 2 : 1;
    }
    if (step_over && session->vm->debug_insns != 0u &&
        breakpoint_present(session, session->vm->debug_pc)) {
        session->skip_breakpoint = 1;
        session->skip_address = session->vm->debug_pc;
    }
    result = run_instruction(session, single);
    if (result != 0 || single) {
        return result;
    }
    if (!session->detached && !session->exiting &&
        session->state != TC_GDB_TERMINATED && session->vm->debug_stop == 0u) {
        return -1;
    }
    return 0;
}

int send_terminated_reply(TcGdbSession *session) {
    char reply[32];
    snprintf(reply, sizeof(reply), "W%02x",
             (unsigned)(session->vm->result->trapped
                            ? session->profile->exit.trap_status
                            : session->profile->exit.normal_status) & 255u);
    return send_text(session, reply);
}

static int send_stop_reply(TcGdbSession *session, int execution_result) {
    char reply[64];
    if (!session->connected || session->detached) {
        return 1;
    }
    if (execution_result < 0) {
        return 1;
    }
    if (execution_result == 2) {
        return send_text(session, "T0bthread:1;");
    }
    if (execution_result == 1 || session->state == TC_GDB_TERMINATED) {
        snprintf(reply, sizeof(reply), "W%02x",
                 (unsigned)(session->vm->result->trapped
                                ? session->profile->exit.trap_status
                                : session->profile->exit.normal_status) & 255u);
        return send_text(session, reply);
    }
    if (session->stop_reason_interrupt) {
        return send_text(session, "T02thread:1;");
    }
    return send_text(session, "T05thread:1;");
}

int handle_execute(TcGdbSession *session, int single) {
    int result;
    session->monitor_mode = TC_GDB_MONITOR_NONE;
    session->monitor_have_target = 0;
    result = continue_execution(session, single, !single);
    return send_stop_reply(session, result);
}

int handle_breakpoint(TcGdbSession *session, int insert,
                             const uint8_t *data, size_t len) {
    uint64_t address;
    int index;
    int arch = arch_kind(session->profile);
    const uint8_t *comma = (const uint8_t *)memchr(data, ',', len);
    if (comma != NULL) {
        uint8_t kind;
        if ((size_t)(data + len - comma - 1) != 1u) {
            return send_error(session);
        }
        kind = comma[1];
        if (kind != (uint8_t)'4' &&
            !((arch == 1 || arch == 2) && kind == (uint8_t)'2')) {
            return send_error(session);
        }
        len = (size_t)(comma - data);
    }
    if (len > (session->vm->W == 32u ? 8u : 16u) ||
        !payload_hex(data, len, &address) || !valid_instruction_address(session, address)) {
        return send_error(session);
    }
    index = breakpoint_index(session, address);
    if (insert) {
        if (index >= 0) {
            return send_ok(session);
        }
        if (session->nbreakpoints >= 64u) {
            return send_error(session);
        }
        session->breakpoints[session->nbreakpoints++] = address;
    } else if (index >= 0) {
        session->breakpoints[index] = session->breakpoints[--session->nbreakpoints];
    }
    return send_ok(session);
}

int handle_thread_packet(TcGdbSession *session, const uint8_t *data,
                                size_t len) {
    if (memcmp(data, "H", 1u) == 0 && len > 1u) {
        if ((len == 4u && memcmp(data, "Hc-1", 4u) == 0) ||
            (len == 3u && (memcmp(data, "Hg0", 3u) == 0 ||
                           memcmp(data, "Hc1", 3u) == 0 ||
                           memcmp(data, "Hg1", 3u) == 0))) {
            return send_ok(session);
        }
        return send_error(session);
    }
    if (memcmp(data, "qC", 2u) == 0 && len == 2u) {
        return send_text(session, "QC1");
    }
    if (memcmp(data, "qfThreadInfo", 12u) == 0 && len == 12u) {
        if (!session->thread_listed) {
            session->thread_listed = 1;
            return send_text(session, "m1");
        }
        return send_text(session, "l");
    }
    if ((memcmp(data, "qsThreadInfo", 12u) == 0 && len == 12u) ||
        (memcmp(data, "qAttached", 9u) == 0 && len == 9u)) {
        return send_text(session, memcmp(data, "qAttached", 9u) == 0 ? "0" : "l");
    }
    return send_text(session, "");
}

int handle_vcont(TcGdbSession *session, const uint8_t *data, size_t len) {
    int single;
    if (len == 6u && memcmp(data, "vCont?", 6u) == 0) {
        return send_text(session, "vCont;s;c");
    }
    if (len < 7u || memcmp(data, "vCont;", 6u) != 0) {
        return send_text(session, "");
    }
    if (data[6] == 's') {
        single = 1;
    } else if (data[6] == 'c') {
        single = 0;
    } else {
        return send_text(session, "");
    }
    if (len == 9u && data[7] == ':' &&
        (data[8] == 's' || data[8] == 'c')) {
        return send_text(session, "");
    }
    if (len == 9u && data[7] == ':' &&
        hex_digit_value((char)data[8]) >= 0) {
        if (data[8] != '1') {
            return send_error(session);
        }
    } else if (len != 7u) {
        return send_text(session, "");
    }
    return handle_execute(session, single);
}

int handle_monitor(TcGdbSession *session, const uint8_t *data, size_t len) {
    uint8_t *decoded = NULL;
    size_t decoded_len = 0u;
    char *command = NULL;
    TcGdbText output = {0};
    int ok = 0;
    int result = 0;
    if (len < 6u || memcmp(data, "qRcmd,", 6u) != 0) {
        return send_error(session);
    }
    decoded = (uint8_t *)malloc(len / 2u + 1u);
    if (decoded == NULL) {
        return fail_oom(session);
    }
    if (tc_gdb_rsp_hex_decode((const char *)data + 6, len - 6u, decoded,
                              len / 2u, &decoded_len) != 0) {
        free(decoded);
        return send_error(session);
    }
    decoded[decoded_len] = 0u;
    command = (char *)decoded;
    if (strncmp(command, "monitor ", 8u) == 0) {
        command += 8;
    }
    if (strcmp(command, "regions") == 0) {
        ok = monitor_regions(session, &output);
    } else if (strcmp(command, "funcs") == 0) {
        ok = monitor_funcs(session, &output);
    } else if (strcmp(command, "objects") == 0) {
        ok = monitor_objects(session, &output);
    } else if (strcmp(command, "frames") == 0) {
        ok = monitor_frames(session, &output);
    } else if (strcmp(command, "stats") == 0) {
        ok = monitor_stats(session, &output);
    } else if (strcmp(command, "trap") == 0) {
        ok = monitor_trap(session, &output);
    } else if (strcmp(command, "help") == 0) {
        ok = text_puts(&output,
            "regions\nfuncs\nobjects\nframes\nnext\nfinish\nir [addr]\n"
            "vreg [selector:]N\nstats\ntrap\nhelp\n") != 0;
    } else if (strncmp(command, "ir", 2u) == 0 &&
               (command[2] == '\0' || command[2] == ' ')) {
        ok = monitor_ir_command(session, command[2] == ' ' ? command + 3 : "", &output);
    } else if (strncmp(command, "vreg", 4u) == 0 && command[4] == ' ') {
        ok = monitor_vreg(session, command + 5, &output);
    } else if (strcmp(command, "next") == 0 ||
               strcmp(command, "finish") == 0) {
        int finish = strcmp(command, "finish") == 0;
        if (session->state == TC_GDB_TERMINATED) {
            ok = text_puts(&output, "program is terminated\n") != 0;
        } else if (finish && session->vm->depth == 0u) {
            ok = 0;
        } else {
            uint32_t start_frame = session->vm->debug_frame;
            session->monitor_mode = finish ? TC_GDB_MONITOR_FINISH : TC_GDB_MONITOR_NEXT;
            session->monitor_frame = start_frame;
            session->monitor_have_target = 0;
            session->suppress_trap_reply = 1;
            if (breakpoint_present(session, session->vm->debug_pc)) {
                session->skip_breakpoint = 1;
                session->skip_address = session->vm->debug_pc;
            }
            result = run_instruction(session, 1);
            if (result == 0 && !session->stop_reason_interrupt &&
                session->state != TC_GDB_TERMINATED) {
                if (finish) {
                    if (session->vm->depth >= start_frame) {
                        result = continue_execution(session, 0, 0);
                    }
                } else if (session->vm->depth > start_frame) {
                    session->monitor_have_target = 1;
                    result = continue_execution(session, 0, 0);
                }
            }
            session->monitor_mode = TC_GDB_MONITOR_NONE;
            session->monitor_have_target = 0;
            ok = result < 0 ? 0 : 1;
        }
    } else {
        ok = text_puts(&output, "unknown monitor command; use monitor help\n") != 0;
        result = -1;
    }
    if (session->exiting) {
        free(decoded);
        text_dispose(&output);
        return 0;
    }
    if (output.failed) {
        free(decoded);
        text_dispose(&output);
        return fail_oom(session);
    }
    if (!ok) {
        result = -1;
    }
    if (!send_monitor_text(session, &output)) {
        ok = 0;
    } else {
        ok = result == -1 ? send_error(session) : send_ok(session);
    }
    free(decoded);
    text_dispose(&output);
    return ok;
}
