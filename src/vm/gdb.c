/* TC 0.0.47 GDBstub support module: gdb.c. */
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


volatile sig_atomic_t tc_gdb_host_interrupt;

static void host_interrupt(int signo) {
    (void)signo;
    tc_gdb_host_interrupt = 1;
}

int text_reserve(TcGdbText *text, size_t extra) {
    size_t needed;
    size_t cap;
    uint8_t *fresh;
    if (text->failed) {
        return 0;
    }
    if (extra > SIZE_MAX - text->len - 1u) {
        text->failed = 1;
        return 0;
    }
    needed = text->len + extra + 1u;
    if (needed <= text->cap) {
        return 1;
    }
    cap = text->cap != 0u ? text->cap : 256u;
    while (cap < needed) {
        if (cap > SIZE_MAX / 2u) {
            cap = needed;
            break;
        }
        cap *= 2u;
    }
    fresh = (uint8_t *)realloc(text->data, cap);
    if (fresh == NULL) {
        text->failed = 1;
        return 0;
    }
    text->data = fresh;
    text->cap = cap;
    return 1;
}

int text_append(TcGdbText *text, const void *bytes, size_t size) {
    if (!text_reserve(text, size)) {
        return 0;
    }
    if (size != 0u) {
        memcpy(text->data + text->len, bytes, size);
    }
    text->len += size;
    text->data[text->len] = 0u;
    return 1;
}

int text_puts(TcGdbText *text, const char *value) {
    return text_append(text, value, strlen(value));
}

int text_printf(TcGdbText *text, const char *format, ...) {
    va_list args;
    va_list copy;
    int count;
    int ok;
    va_start(args, format);
    va_copy(copy, args);
    count = vsnprintf(NULL, 0, format, copy);
    va_end(copy);
    ok = count >= 0 && text_reserve(text, (size_t)count);
    if (ok) {
        vsnprintf((char *)text->data + text->len, text->cap - text->len,
                  format, args);
        text->len += (size_t)count;
    }
    va_end(args);
    return ok;
}

void text_dispose(TcGdbText *text) {
    free(text->data);
    memset(text, 0, sizeof(*text));
}

void heap_patches_clear(TcGdbSession *session) {
    size_t i;
    for (i = 0u; i < session->nheap_patches; i++) {
        free(session->heap_patches[i].bytes);
    }
    free(session->heap_patches);
    session->heap_patches = NULL;
    session->nheap_patches = 0u;
    session->cap_heap_patches = 0u;
}

int heap_write(TcGdbSession *session, uint64_t address,
                      const uint8_t *bytes, size_t size) {
    TcGdbHeapPatch *fresh;
    uint8_t *copy;
    if (size == 0u) {
        return 1;
    }
    if (session->nheap_patches == session->cap_heap_patches) {
        size_t cap = session->cap_heap_patches == 0u ? 8u
                                                     : session->cap_heap_patches * 2u;
        if (cap < session->cap_heap_patches ||
            cap > SIZE_MAX / sizeof(*fresh)) {
            return 0;
        }
        fresh = (TcGdbHeapPatch *)realloc(session->heap_patches,
                                          cap * sizeof(*fresh));
        if (fresh == NULL) {
            return 0;
        }
        session->heap_patches = fresh;
        session->cap_heap_patches = cap;
    }
    copy = (uint8_t *)malloc(size);
    if (copy == NULL) {
        return 0;
    }
    memcpy(copy, bytes, size);
    session->heap_patches[session->nheap_patches].address = address;
    session->heap_patches[session->nheap_patches].size = size;
    session->heap_patches[session->nheap_patches].bytes = copy;
    session->nheap_patches++;
    return 1;
}

void heap_read_overlay(const TcGdbSession *session, uint64_t address,
                              uint8_t *bytes, size_t size) {
    size_t i;
    for (i = 0u; i < session->nheap_patches; i++) {
        const TcGdbHeapPatch *patch = &session->heap_patches[i];
        uint64_t patch_end = patch->address + (uint64_t)patch->size;
        uint64_t read_end = address + (uint64_t)size;
        uint64_t start = address > patch->address ? address : patch->address;
        uint64_t end = read_end < patch_end ? read_end : patch_end;
        if (start < end) {
            memcpy(bytes + (size_t)(start - address),
                   patch->bytes + (size_t)(start - patch->address),
                   (size_t)(end - start));
        }
    }
}

static int send_all(TcGdbSession *session, const uint8_t *bytes, size_t size) {
    size_t sent = 0u;
    while (sent < size) {
        ssize_t count = send(session->client, bytes + sent, size - sent, 0);
        if (count > 0) {
            sent += (size_t)count;
            continue;
        }
        if (count < 0 && errno == EINTR) {
            if (tc_gdb_host_interrupt) {
                session->exiting = 1;
            }
            continue;
        }
        session->connected = 0;
        session->closing = 1;
        return 0;
    }
    return 1;
}

static int send_ack(TcGdbSession *session, char value) {
    uint8_t byte = (uint8_t)value;
    if (session->no_ack) {
        return 1;
    }
    return send_all(session, &byte, 1u);
}

int send_packet(TcGdbSession *session, const uint8_t *data, size_t len) {
    uint8_t *wire;
    size_t wire_len;
    int ok;
    if (!session->connected || session->client < 0) {
        return 0;
    }
    wire = (uint8_t *)malloc(len * 2u + 4u);
    if (wire == NULL) {
        session->fatal_oom = 1;
        return 0;
    }
    wire_len = tc_gdb_rsp_frame(data, len, wire, len * 2u + 4u);
    ok = wire_len != 0u && send_all(session, wire, wire_len);
    free(wire);
    return ok;
}

int send_text(TcGdbSession *session, const char *text) {
    return send_packet(session, (const uint8_t *)text, strlen(text));
}

int send_error(TcGdbSession *session) {
    return send_text(session, "E01");
}

int fail_oom(TcGdbSession *session) {
    session->fatal_oom = 1;
    session->exiting = 1;
    session->closing = 1;
    return 0;
}

int send_ok(TcGdbSession *session) {
    return send_text(session, "OK");
}

const char *region_name(TcRegionKind region) {
    static const char *const names[TC_REGION_COUNT] = {
        "frame", "static", "device", "code", "heap"
    };
    return (unsigned)region < TC_REGION_COUNT ? names[region] : "?";
}

int arch_kind(const TcPlatformProfile *profile) {
    const char *name = profile->target != NULL ? profile->target->name : "";
    if (strcmp(name, "arm32-baremetal") == 0) {
        return 1;
    }
    if (strcmp(name, "riscv32-baremetal") == 0) {
        return 2;
    }
    return 0;
}

unsigned core_reg_count(int arch) {
    return arch == 1 ? 17u : arch == 2 ? 33u : 34u;
}

unsigned arch_pc_reg(int arch) {
    return arch == 1 ? 15u : 32u;
}

unsigned tc_reg_base(int arch) {
    return core_reg_count(arch);
}

unsigned core_reg_bits(int arch, unsigned regnum) {
    return arch == 0 && regnum == 33u ? 32u : arch == 0 ? 64u : 32u;
}

int hex_digit_value(char ch) {
    if (ch >= '0' && ch <= '9') {
        return ch - '0';
    }
    if (ch >= 'a' && ch <= 'f') {
        return ch - 'a' + 10;
    }
    if (ch >= 'A' && ch <= 'F') {
        return ch - 'A' + 10;
    }
    return -1;
}

int parse_hex(const char *text, size_t len, uint64_t *out) {
    uint64_t value = 0u;
    size_t i;
    if (len == 0u) {
        return 0;
    }
    for (i = 0u; i < len; i++) {
        int digit = hex_digit_value(text[i]);
        if (digit < 0 || value > (UINT64_MAX - (uint64_t)digit) / 16u) {
            return 0;
        }
        value = value * 16u + (uint64_t)digit;
    }
    *out = value;
    return 1;
}

int parse_decimal(const char *text, size_t len, uint64_t *out) {
    uint64_t value = 0u;
    size_t i;
    if (len == 0u) {
        return 0;
    }
    for (i = 0u; i < len; i++) {
        unsigned digit;
        if (text[i] < '0' || text[i] > '9') {
            return 0;
        }
        digit = (unsigned)(text[i] - '0');
        if (value > (UINT64_MAX - digit) / 10u) {
            return 0;
        }
        value = value * 10u + digit;
    }
    *out = value;
    return 1;
}

int payload_hex(const uint8_t *data, size_t len, uint64_t *out) {
    size_t i;
    uint64_t value = 0u;
    if (len == 0u || len > 16u) {
        return 0;
    }
    for (i = 0u; i < len; i++) {
        int digit = hex_digit_value((char)data[i]);
        if (digit < 0 || value > (UINT64_MAX - (uint64_t)digit) / 16u) {
            return 0;
        }
        value = value * 16u + (uint64_t)digit;
    }
    *out = value;
    return 1;
}

void encode_hex_le(uint64_t value, unsigned width, char *out) {
    static const char digits[] = "0123456789abcdef";
    unsigned i;
    for (i = 0u; i < width; i++) {
        out[i * 2u] = digits[(value >> (i * 8u + 4u)) & 15u];
        out[i * 2u + 1u] = digits[(value >> (i * 8u)) & 15u];
    }
    out[width * 2u] = '\0';
}

int valid_instruction_address(const TcGdbSession *session, uint64_t address) {
    uint64_t count = (uint64_t)session->vm->debug_linemap->count;
    if (address < session->vm->debug_code_base ||
        (address - session->vm->debug_code_base) % 4u != 0u) {
        return 0;
    }
    return (address - session->vm->debug_code_base) / 4u < count;
}

int breakpoint_index(const TcGdbSession *session, uint64_t address) {
    size_t i;
    for (i = 0u; i < session->nbreakpoints; i++) {
        if (session->breakpoints[i] == address) {
            return (int)i;
        }
    }
    return -1;
}

int breakpoint_present(const TcGdbSession *session, uint64_t address) {
    return breakpoint_index(session, address) >= 0;
}

void clear_breakpoints(TcGdbSession *session) {
    session->nbreakpoints = 0u;
    session->skip_breakpoint = 0;
    session->monitor_mode = TC_GDB_MONITOR_NONE;
    session->monitor_have_target = 0;
}

uint64_t current_frame_sp(const TcGdbSession *session) {
    const TcVm *vm = session->vm;
    if (vm->debug_frame < vm->nframes && vm->frames[vm->debug_frame].valid) {
        return vm->frames[vm->debug_frame].base -
               vm->profile->region[TC_REG_FRAME].base;
    }
    return 0u;
}

int current_frame(const TcGdbSession *session, const TcVmFrame **out) {
    const TcVm *vm = session->vm;
    if (vm->debug_frame >= vm->nframes) {
        return 0;
    }
    *out = &vm->frames[vm->debug_frame];
    return (*out)->valid;
}

static void append_register(TcGdbText *text, uint64_t value, unsigned width,
                            int unavailable) {
    char encoded[17];
    if (unavailable) {
        size_t i;
        for (i = 0u; i < width * 2u; i++) {
            if (!text_append(text, "x", 1u)) {
                return;
            }
        }
        return;
    }
    encode_hex_le(value, width, encoded);
    text_puts(text, encoded);
}

void monitor_registers(TcGdbSession *session, TcGdbText *text) {
    const TcVm *vm = session->vm;
    int arch = arch_kind(session->profile);
    unsigned cores = core_reg_count(arch);
    unsigned pc_reg = arch_pc_reg(arch);
    unsigned base = tc_reg_base(arch);
    unsigned i;
    for (i = 0u; i < cores; i++) {
        unsigned width = core_reg_bits(arch, i) / 8u;
        if (i == pc_reg) {
            int unavailable = vm->W == 32u && arch != 0 &&
                              vm->debug_pc > UINT32_MAX;
            append_register(text, vm->debug_pc, width, unavailable);
        } else {
            append_register(text, 0u, width, 1);
        }
    }
    append_register(text, vm->debug_pc, 8u, 0);
    append_register(text, vm->debug_terminated && !vm->result->trapped
                               ? 0u
                               : (uint64_t)vm->depth,
                    8u, 0);
    append_register(text, current_frame_sp(session), 8u, 0);
    append_register(text, vm->debug_insns, 8u, 0);
    (void)base;
}

int memory_region(const TcGdbSession *session, uint64_t address,
                         uint64_t size, TcRegionKind *out_region,
                         uint64_t *out_offset) {
    unsigned i;
    if (address >= session->vm->debug_code_base &&
        address - session->vm->debug_code_base <
            (uint64_t)session->vm->debug_linemap->count * 4u &&
        size <= (uint64_t)session->vm->debug_linemap->count * 4u -
                    (address - session->vm->debug_code_base)) {
        *out_region = TC_REGION_COUNT;
        *out_offset = address - session->vm->debug_code_base;
        return 1;
    }
    for (i = 0u; i < (unsigned)TC_REGION_COUNT; i++) {
        const TcRegionDesc *desc = &session->profile->region[i];
        if (address >= desc->base && address - desc->base <= desc->size &&
            size <= desc->size - (address - desc->base)) {
            *out_region = (TcRegionKind)i;
            *out_offset = address - desc->base;
            return 1;
        }
    }
    return 0;
}

uint8_t *memory_host(TcGdbSession *session, TcRegionKind region,
                            uint64_t offset, uint64_t size, int *ok) {
    TcVm *vm = session->vm;
    size_t i;
    *ok = 0;
    if (region == TC_REG_FRAME) {
        for (i = vm->nframes; i > 0u; i--) {
            TcVmFrame *frame = &vm->frames[i - 1u];
            uint64_t base = frame->base - session->profile->region[TC_REG_FRAME].base;
            if (frame->valid && offset >= base && offset - base <= frame->mem_size &&
                size <= frame->mem_size - (offset - base)) {
                *ok = 1;
                return frame->mem + (offset - base);
            }
        }
        if (offset <= session->profile->region[TC_REG_FRAME].size &&
            size <= session->profile->region[TC_REG_FRAME].size - offset) {
            *ok = 1;
            return NULL;
        }
        return NULL;
    }
    if (region == TC_REG_STATIC) {
        if (offset <= vm->static_size && size <= vm->static_size - offset) {
            *ok = 1;
            return size == 0u ? vm->static_mem : vm->static_mem + offset;
        }
        return NULL;
    }
    if (region == TC_REG_DEVICE) {
        if (offset <= vm->device_size && size <= vm->device_size - offset) {
            *ok = 1;
            return size == 0u ? vm->device_mem : vm->device_mem + offset;
        }
        return NULL;
    }
    if (region == TC_REG_CODE || region == TC_REG_HEAP) {
        *ok = 1;
        return NULL;
    }
    return NULL;
}

void mark_defined(TcGdbSession *session, TcRegionKind region,
                         uint64_t offset, uint64_t size) {
    TcVm *vm = session->vm;
    uint8_t *shadow = NULL;
    uint64_t base = 0u;
    uint64_t span = 0u;
    size_t i;
    if (!vm->profile->checked_build) {
        return;
    }
    if (region == TC_REG_STATIC) {
        shadow = vm->static_defined;
        span = vm->static_size;
    } else if (region == TC_REG_FRAME) {
        for (i = vm->nframes; i > 0u; i--) {
            TcVmFrame *frame = &vm->frames[i - 1u];
            base = frame->base - session->profile->region[TC_REG_FRAME].base;
            if (frame->valid && offset >= base && offset - base <= frame->mem_size &&
                size <= frame->mem_size - (offset - base)) {
                shadow = frame->defined;
                span = frame->defined_size;
                offset -= base;
                break;
            }
        }
    }
    if (shadow == NULL) {
        return;
    }
    for (i = 0u; i < size; i++) {
        uint64_t bit = offset + i;
        if (bit < span) {
            shadow[bit >> 3u] |= (uint8_t)(1u << (bit & 7u));
        }
    }
}

static void close_client(TcGdbSession *session) {
    if (session->client >= 0) {
        close(session->client);
    }
    session->client = -1;
    session->connected = 0;
    session->rx_len = 0u;
    session->frame_len = 0u;
    session->frame_hash = SIZE_MAX;
    session->rx_escaped = 0;
    session->discarding = 0;
    session->no_ack = 0;
    session->extended = 0;
    session->bad_checksums = 0;
    session->thread_listed = 0;
    session->skip_breakpoint = 0;
    session->monitor_mode = TC_GDB_MONITOR_NONE;
    session->monitor_have_target = 0;
}

static int service_nonblocking(TcGdbSession *session) {
    for (;;) {
        ssize_t count;
        size_t pos = 0u;
        if (session->rx_len == 0u) {
            count = recv(session->client, session->rx, sizeof(session->rx),
                         MSG_DONTWAIT);
            if (count > 0) {
                session->rx_len = (size_t)count;
            }
        } else {
            count = (ssize_t)session->rx_len;
        }
        if (count > 0) {
            while (pos < (size_t)count && session->connected &&
                   !session->detached && !session->exiting) {
                uint8_t ch = session->rx[pos++];
                if (ch == 0x03u && !session->rx_escaped) {
                    if (session->state == TC_GDB_RUNNING) {
                        session->stop_reason_interrupt = 1;
                    }
                    continue;
                }
                if (session->discarding) {
                    if (ch == '$' && !session->rx_escaped) {
                        session->discarding = 0;
                        session->frame[0] = '$';
                        session->frame_len = 1u;
                        session->frame_hash = SIZE_MAX;
                        session->rx_escaped = 0;
                    } else {
                        session->rx_escaped = !session->rx_escaped && ch == '}';
                    }
                    continue;
                }
                if (session->frame_len == 0u) {
                    if (ch != '$') {
                        continue;
                    }
                    session->frame[0] = '$';
                    session->frame_len = 1u;
                    session->frame_hash = SIZE_MAX;
                    continue;
                }
                if (ch == '$' && !session->rx_escaped) {
                    session->frame[0] = '$';
                    session->frame_len = 1u;
                    session->frame_hash = SIZE_MAX;
                    session->rx_escaped = 0;
                    continue;
                }
                if (session->frame_len >= sizeof(session->frame)) {
                    session->discarding = 1;
                    session->frame_len = 0u;
                    session->rx_escaped = 0;
                    continue;
                }
                int escaped = session->rx_escaped;
                session->frame[session->frame_len++] = ch;
                if (escaped) {
                    session->rx_escaped = 0;
                } else if (ch == '}') {
                    session->rx_escaped = 1;
                }
                if (ch == '#' && !escaped &&
                    session->frame_hash == SIZE_MAX) {
                    session->frame_hash = session->frame_len - 2u;
                }
                if (session->frame_hash != SIZE_MAX &&
                    session->frame_len >= 3u &&
                    session->frame_len == session->frame_hash + 4u) {
                    TcGdbRspPacket packet;
                    TcGdbRspDecodeStatus status =
                        tc_gdb_rsp_decode(session->frame, session->frame_len, &packet);
                    if (status == TC_GDB_RSP_DECODE_OK) {
                        session->bad_checksums = 0;
                        if (!send_ack(session, '+')) {
                            return 0;
                        }
                        if (session->state != TC_GDB_RUNNING ||
                            (packet.len == 1u && packet.data[0] == 'k') ||
                            (packet.len == 5u && memcmp(packet.data, "vKill", 5u) == 0) ||
                            (packet.len == 1u && packet.data[0] == 'D' &&
                             !session->extended)) {
                            size_t pending = session->rx_len - pos;
                            if (pending != 0u) {
                                memmove(session->rx, session->rx + pos, pending);
                            }
                            session->rx_len = pending;
                            session->frame_len = 0u;
                            session->frame_hash = SIZE_MAX;
                            session->rx_escaped = 0;
                            (void)dispatch_packet(session, packet.data, packet.len);
                            return session->connected && !session->detached &&
                                       !session->exiting ? 1 : 0;
                        }
                    } else if (status == TC_GDB_RSP_DECODE_TOO_LONG) {
                        session->frame_len = 0u;
                        session->frame_hash = SIZE_MAX;
                        session->bad_checksums = 0;
                    } else {
                        session->bad_checksums++;
                        if (!send_ack(session, '-')) {
                            return 0;
                        }
                        if (session->bad_checksums >= 3) {
                            session->closing = 1;
                            session->connected = 0;
                        }
                    }
                    session->frame_len = 0u;
                    session->frame_hash = SIZE_MAX;
                    session->rx_escaped = 0;
                }
            }
            session->rx_len = 0u;
            continue;
        }
        if (count == 0) {
            session->connected = 0;
            session->closing = 1;
            if (session->state == TC_GDB_RUNNING) {
                session->stop_reason_interrupt = 1;
            }
            return 0;
        }
        if (errno == EINTR) {
            if (tc_gdb_host_interrupt) {
                session->exiting = 1;
                return 0;
            }
            continue;
        }
        if (errno == EAGAIN || errno == EWOULDBLOCK) {
            return 1;
        }
        session->connected = 0;
        session->closing = 1;
        if (session->state == TC_GDB_RUNNING) {
            session->stop_reason_interrupt = 1;
        }
        return 0;
    }
}

static int journal_write(void *ctx, const uint8_t *bytes, size_t size) {
    TcGdbSession *session = (TcGdbSession *)ctx;
    return tc_gdb_journal_write(session->journal, bytes, size) == 0 ? 0 : -1;
}

static int journal_flush(void *ctx) {
    (void)ctx;
    return 0;
}

static int gdb_stdin_read(void *ctx, uint8_t *buf, size_t cap, size_t *n,
                          TcIoStatus *status) {
    TcGdbSession *session = (TcGdbSession *)ctx;
    *n = 0u;
    *status = TC_IO_OK;
    for (;;) {
        struct pollfd fds[2];
        int ready;
        if (session->exiting || tc_gdb_host_interrupt) {
            session->exiting = 1;
            *status = TC_IO_ERROR;
            return -1;
        }
        if (session->client >= 0 && session->connected && !session->detached) {
            if (!service_nonblocking(session)) {
                if (session->exiting) {
                    *status = TC_IO_ERROR;
                    return -1;
                }
                session->input_paused = 1;
                *status = TC_IO_AGAIN;
                return 0;
            }
            if (session->stop_reason_interrupt) {
                session->vm->debug_stop |= TC_VM_DEBUG_INTERRUPT;
                session->input_paused = 1;
                *status = TC_IO_AGAIN;
                return 0;
            }
            if (session->detached) {
                session->input_paused = 1;
                *status = TC_IO_AGAIN;
                return 0;
            }
        }
        fds[0].fd = STDIN_FILENO;
        fds[0].events = POLLIN;
        fds[0].revents = 0;
        fds[1].fd = !session->detached && session->connected ? session->client : -1;
        fds[1].events = POLLIN;
        fds[1].revents = 0;
        ready = poll(fds, 2u, -1);
        if (ready < 0) {
            if (errno == EINTR) {
                if (tc_gdb_host_interrupt) {
                    session->exiting = 1;
                    *status = TC_IO_ERROR;
                    return -1;
                }
                continue;
            }
            *status = TC_IO_ERROR;
            return -1;
        }
        if (fds[1].revents != 0u) {
            if (!service_nonblocking(session)) {
                if (session->exiting) {
                    *status = TC_IO_ERROR;
                    return -1;
                }
                session->input_paused = 1;
                *status = TC_IO_AGAIN;
                return 0;
            }
            if (session->stop_reason_interrupt || session->closing ||
                session->detached) {
                session->vm->debug_stop |= TC_VM_DEBUG_INTERRUPT;
                session->input_paused = 1;
                *status = TC_IO_AGAIN;
                return 0;
            }
        }
        if (fds[0].revents != 0u) {
            ssize_t count = read(STDIN_FILENO, buf, cap);
            if (count > 0) {
                *n = (size_t)count;
                *status = TC_IO_OK;
                return 0;
            }
            if (count == 0) {
                *status = TC_IO_EOF;
                return 0;
            }
            if (errno != EINTR) {
                *status = TC_IO_ERROR;
                return -1;
            }
        }
    }
}

static unsigned debug_boundary(void *ctx, TcVm *vm, uint32_t frame_index,
                               uint64_t address) {
    TcGdbSession *session = (TcGdbSession *)ctx;
    unsigned flags = 0u;
    int skip_current = 0;
    (void)vm;
    if (session->detached || session->exiting) {
        return session->exiting ? TC_VM_DEBUG_DISCONNECT : 0u;
    }
    if (session->client >= 0 && session->connected && !session->closing) {
        (void)service_nonblocking(session);
    }
    if (session->detached) {
        return TC_VM_DEBUG_DISCONNECT;
    }
    if (session->exiting) {
        return TC_VM_DEBUG_DISCONNECT;
    }
    if (session->closing || !session->connected) {
        session->stop_reason_interrupt = 1;
        return TC_VM_DEBUG_INTERRUPT;
    }
    if (session->skip_breakpoint) {
        session->skip_breakpoint = 0;
        skip_current = address == session->skip_address;
    }
    if (session->stop_reason_interrupt) {
        flags |= TC_VM_DEBUG_INTERRUPT;
    }
    if (session->monitor_mode == TC_GDB_MONITOR_NEXT) {
        if (session->monitor_have_target &&
            frame_index == session->monitor_frame) {
            flags |= TC_VM_DEBUG_STOP;
        }
    } else if (session->monitor_mode == TC_GDB_MONITOR_FINISH) {
        if (frame_index < session->monitor_frame) {
            flags |= TC_VM_DEBUG_STOP;
        }
    }
    if (!vm->debug_single && !skip_current &&
        breakpoint_present(session, address)) {
        flags |= TC_VM_DEBUG_STOP;
    }
    if (flags != 0u) {
        session->stop_reason_interrupt =
            (flags & TC_VM_DEBUG_INTERRUPT) != 0u;
    }
    return flags;
}

static int accept_client(TcGdbSession *session) {
    while (!session->exiting) {
        if (tc_gdb_host_interrupt) {
            session->exiting = 1;
            return 0;
        }
        session->client = tc_fd_relocate(accept(session->listener, NULL, NULL));
        if (session->client >= 0) {
            if (!tc_gdb_peer_allowed(session->client)) {
                (void)close(session->client);
                session->client = -1;
                continue;
            }
            session->connected = 1;
            session->closing = 0;
            session->no_ack = 0;
            session->extended = 0;
            session->bad_checksums = 0;
            session->rx_len = 0u;
            session->frame_len = 0u;
            session->discarding = 0;
            return 1;
        }
        if (errno == EINTR) {
            if (tc_gdb_host_interrupt) {
                session->exiting = 1;
                return 0;
            }
            continue;
        }
        return 0;
    }
    return 0;
}

static int run_free(TcGdbSession *session) {
    TcVmFlow flow;
    const TcVmDebugHooks *saved_debug = session->vm->debug;
    uint32_t frame_index;
    session->detached = 1;
    if (session->state == TC_GDB_TERMINATED) {
        return 1;
    }
    frame_index = session->vm->debug_frame;
    session->vm->debug = NULL;
    session->vm->debug_single = 0;
    session->vm->debug_stop = 0u;
    flow = tc_vm_execute_resume(session->vm, frame_index, 0);
    session->vm->debug = saved_debug;
    session->state = TC_GDB_TERMINATED;
    session->vm->debug_terminated = 1;
    if (flow == TC_VM_FLOW_FAIL) {
        if (session->vm->result->trapped) {
            session->vm->debug_frame = session->vm->nframes - 1u;
            session->vm->debug_pc = tc_vm_debug_pc(session->vm);
        } else {
            session->exiting = 1;
            return 0;
        }
    } else {
        session->vm->debug_frame = UINT32_MAX;
        session->vm->debug_pc = session->vm->debug_code_base +
                                (uint64_t)session->vm->debug_linemap->count * 4u;
        if (session->vm->stats != NULL) {
            session->vm->stats->trapped = 0;
        }
    }
    tc_vm_trace_footer(session->vm,
                       session->vm->result->trapped ? "trap" : "ok");
    return 1;
}

static int open_listener(TcGdbSession *session, unsigned requested) {
#if defined(__APPLE__) || defined(__linux__)
    struct sockaddr_un address;
    const char *tmp = getenv("TMPDIR");
    int length;
    (void)requested;
    session->listener_unix = 1;
    if (tmp == NULL || *tmp == '\0') {
        tmp = "/tmp";
    }
    length = snprintf(session->socket_dir, sizeof(session->socket_dir),
                      "%s/tc-gdb-XXXXXX", tmp);
    if (length < 0 || (size_t)length + sizeof("/rsp.sock") >
                          sizeof(address.sun_path)) {
        tmp = "/tmp";
        length = snprintf(session->socket_dir, sizeof(session->socket_dir),
                          "%s/tc-gdb-XXXXXX", tmp);
    }
    if (length < 0 || (size_t)length >= sizeof(session->socket_dir) ||
        (size_t)length + sizeof("/rsp.sock") > sizeof(address.sun_path)) {
        session->listener_unix = 0;
        errno = ENAMETOOLONG;
        return 0;
    }
    if (mkdtemp(session->socket_dir) == NULL) {
        session->listener_unix = 0;
        return 0;
    }
    length = snprintf(session->socket_path, sizeof(session->socket_path),
                      "%s/rsp.sock", session->socket_dir);
    if (length < 0 || (size_t)length >= sizeof(session->socket_path)) {
        (void)rmdir(session->socket_dir);
        session->socket_dir[0] = '\0';
        session->listener_unix = 0;
        errno = ENAMETOOLONG;
        return 0;
    }
    session->listener = tc_fd_relocate(socket(AF_UNIX, SOCK_STREAM, 0));
    if (session->listener < 0) {
        (void)rmdir(session->socket_dir);
        session->socket_dir[0] = '\0';
        session->listener_unix = 0;
        return 0;
    }
    memset(&address, 0, sizeof(address));
    address.sun_family = AF_UNIX;
    memcpy(address.sun_path, session->socket_path,
           strlen(session->socket_path) + 1u);
    if (bind(session->listener, (struct sockaddr *)&address,
             sizeof(address)) != 0 ||
        listen(session->listener, 1) != 0) {
        (void)close(session->listener);
        session->listener = -1;
        (void)unlink(session->socket_path);
        (void)rmdir(session->socket_dir);
        session->socket_dir[0] = '\0';
        session->socket_path[0] = '\0';
        session->listener_unix = 0;
        return 0;
    }
    session->port = 0;
    return 1;
#else
    struct sockaddr_in address;
    socklen_t length = sizeof(address);
    int yes = 1;
    session->listener = tc_fd_relocate(socket(AF_INET, SOCK_STREAM, 0));
    if (session->listener < 0) {
        return 0;
    }
    (void)setsockopt(session->listener, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof(yes));
    memset(&address, 0, sizeof(address));
    address.sin_family = AF_INET;
    address.sin_port = htons((uint16_t)requested);
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (bind(session->listener, (struct sockaddr *)&address, sizeof(address)) != 0 ||
        listen(session->listener, 1) != 0 ||
        getsockname(session->listener, (struct sockaddr *)&address, &length) != 0) {
        close(session->listener);
        session->listener = -1;
        return 0;
    }
    session->port = ntohs(address.sin_port);
    return 1;
#endif
}

static void close_listener(TcGdbSession *session) {
    if (session->listener >= 0) {
        (void)close(session->listener);
        session->listener = -1;
    }
#if defined(__APPLE__) || defined(__linux__)
    if (session->listener_unix) {
        (void)unlink(session->socket_path);
        (void)rmdir(session->socket_dir);
        session->socket_path[0] = '\0';
        session->socket_dir[0] = '\0';
        session->listener_unix = 0;
    }
#endif
}

static void init_stats(TcGdbSession *session, TcVmStats *stats) {
    size_t i;
    memset(stats, 0, sizeof(*stats));
    stats->region_peak[TC_REG_CODE] = ((uint64_t)session->vm->ir->nfuncs + 1u) * 16u;
    for (i = 0u; i < session->vm->ir->nobjects; i++) {
        const TcObject *object = &session->vm->ir->objects[i];
        if (object->region == TC_REG_STATIC &&
            object->offset + object->size > stats->region_peak[TC_REG_STATIC]) {
            stats->region_peak[TC_REG_STATIC] = object->offset + object->size;
        }
    }
}

TcVmStatus tc_vm_run_gdb(const TcIR *ir, const TcPlatformProfile *profile,
                         TcVmResult *out_result, TcImplError *out_impl,
                         const TcVmObserver *observer, TcVmStats *out_stats,
                         const TcLineMap *linemap,
                         const TcGdbOptions *options) {
    TcVm vm;
    TcGdbSession session;
    TcVmStatus status = TC_VM_STATUS_IMPL;
    uint32_t top_frame = 0u;
    uint64_t code_size;
    int initialized = 0;
    int listener_ready = 0;
    int completed = 0;

    memset(&vm, 0, sizeof(vm));
    memset(&session, 0, sizeof(session));
    session.listener = -1;
    session.client = -1;
    if (options == NULL || linemap == NULL) {
        if (out_impl != NULL) {
            *out_impl = TC_IMPL_INTERNAL;
        }
        return TC_VM_STATUS_IMPL;
    }
    if (!tc_vm_setup(&vm, ir, profile, out_result, out_impl)) {
        tc_vm_teardown(&vm);
        return TC_VM_STATUS_IMPL;
    }
    initialized = 1;
    session.vm = &vm;
    session.profile = profile;
    session.options = options;
    session.state = TC_GDB_STOPPED;
    vm.debug = &session.hooks;
    vm.debug_linemap = linemap;
    vm.debug_code_base = vm.W == 64u ? TC_DEBUG_CODE_BASE64 : TC_DEBUG_CODE_BASE32;
    if (tc_vm_debug_code_size(profile, linemap, &code_size) != TC_IMPL_OK) {
        tc_vm_impl(&vm, TC_IMPL_INTERNAL);
        goto done;
    }
    if (out_stats == NULL) {
        tc_vm_impl(&vm, TC_IMPL_INTERNAL);
        goto done;
    }
    vm.stats = out_stats;
    init_stats(&session, out_stats);
    if (observer != NULL) {
        vm.observer = observer;
        if (observer->trace != NULL && observer->linemap == NULL) {
            tc_vm_impl(&vm, TC_IMPL_INTERNAL);
            goto done;
        }
    }
    session.local_profile = *profile;
    session.local_io = *profile->io;
    session.local_out.write = journal_write;
    session.local_out.flush = journal_flush;
    session.local_out.ctx = &session;
    session.local_in.read = gdb_stdin_read;
    session.local_in.ctx = &session;
    session.local_io.out = &session.local_out;
    session.local_io.in = &session.local_in;
    session.local_profile.io = &session.local_io;
    session.profile = &session.local_profile;
    vm.profile = &session.local_profile;
    vm.input.src = &session.local_in;
    session.hooks.ctx = &session;
    session.hooks.boundary = debug_boundary;

    {
        struct sigaction action;
        struct sigaction ignore;
        memset(&action, 0, sizeof(action));
        memset(&ignore, 0, sizeof(ignore));
        action.sa_handler = host_interrupt;
        sigemptyset(&action.sa_mask);
        ignore.sa_handler = SIG_IGN;
        sigemptyset(&ignore.sa_mask);
        sigaction(SIGINT, &action, NULL);
        sigaction(SIGPIPE, &ignore, NULL);
    }

    if (options->stdout_journal == NULL) {
        vm.impl = TC_IMPL_IO;
        goto done;
    }
    {
        TcImplError error = tc_gdb_journal_open(&session.journal,
                                                 options->stdout_journal);
        if (error != TC_IMPL_OK) {
            vm.impl = error;
            goto done;
        }
    }
    if (!open_listener(&session, options->gdb_port)) {
        vm.impl = errno == EADDRINUSE ? TC_IMPL_IO : TC_IMPL_UNAVAILABLE;
        goto done;
    }
    listener_ready = 1;
#if defined(__APPLE__) || defined(__linux__)
    fprintf(stderr, "tc-vm: gdbstub on unix:%s\n", session.socket_path);
#else
    fprintf(stderr, "tc-vm: gdbstub on 127.0.0.1:%" PRIu64 "\n", session.port);
#endif
    if (fflush(stderr) != 0) {
        vm.impl = TC_IMPL_IO;
        goto done;
    }
    if (!tc_vm_debug_push_top(&vm, &top_frame)) {
        goto done;
    }
    vm.debug_pc = vm.debug_code_base;
    vm.debug_frame = top_frame;
    tc_vm_trace_header(&vm);

    while (!session.exiting) {
        int ordinary_terminated;
        if (!accept_client(&session)) {
            if (session.exiting) {
                break;
            }
            vm.impl = TC_IMPL_IO;
            goto done;
        }
        while (!session.exiting && session.connected && !session.detached) {
            if (!service_nonblocking(&session)) {
                break;
            }
            if (session.state == TC_GDB_RUNNING) {
                session.state = TC_GDB_STOPPED;
            }
            if (session.connected && session.client >= 0 && !session.detached &&
                session.rx_len == 0u) {
                struct pollfd pfd;
                pfd.fd = session.client;
                pfd.events = POLLIN;
                pfd.revents = 0;
                if (poll(&pfd, 1u, -1) < 0) {
                    if (errno == EINTR) {
                        if (tc_gdb_host_interrupt) {
                            session.exiting = 1;
                            break;
                        }
                        continue;
                    }
                    session.connected = 0;
                    break;
                }
                if (tc_gdb_host_interrupt) {
                    session.exiting = 1;
                    break;
                }
            }
        }
        ordinary_terminated = session.state == TC_GDB_TERMINATED && !session.extended;
        close_client(&session);
        if (session.detached) {
            if (!run_free(&session)) {
                goto done;
            }
            completed = 1;
            break;
        }
        if (ordinary_terminated) {
            /* An ordinary target-remote session owns process exit after
             * termination, including a client-side disconnect. */
            completed = 1;
            break;
        }
    }
    if (session.state != TC_GDB_TERMINATED && !completed && !session.exiting) {
        vm.impl = TC_IMPL_INTERNAL;
        goto done;
    }
    completed = 1;

done:
    if (session.state == TC_GDB_TERMINATED || session.exiting) {
        completed = 1;
    }
    if (vm.trace_started && !vm.debug_terminated && !vm.trace_failed &&
        vm.observer != NULL && vm.observer->trace != NULL) {
        /* An abandoned stopped session has no execution footer. */
    }
    if (session.fatal_oom) {
        vm.impl = TC_IMPL_OOM;
    } else if (vm.impl == TC_IMPL_OK && session.fatal_io) {
        vm.impl = TC_IMPL_IO;
    }
    if (vm.count_overflow) {
        vm.impl = TC_IMPL_INTERNAL;
    }
    if (vm.trace_failed && vm.impl == TC_IMPL_OK) {
        vm.impl = TC_IMPL_IO;
    }
    heap_patches_clear(&session);
    if (initialized) {
        tc_vm_teardown(&vm);
    }
    close_listener(&session);
    if (session.client >= 0) {
        close(session.client);
    }
    tc_gdb_journal_close(session.journal);
    if (vm.impl != TC_IMPL_OK || !completed) {
        status = TC_VM_STATUS_IMPL;
        if (out_impl != NULL && *out_impl == TC_IMPL_OK) {
            *out_impl = vm.impl != TC_IMPL_OK ? vm.impl : TC_IMPL_INTERNAL;
        }
    } else {
        status = vm.result->trapped ? TC_VM_STATUS_TRAP : TC_VM_STATUS_OK;
    }
    (void)listener_ready;
    return status;
}
