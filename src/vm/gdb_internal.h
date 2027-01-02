#ifndef TC_VM_GDB_INTERNAL_H
#define TC_VM_GDB_INTERNAL_H

#include "vm/gdb.h"

#include <limits.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>

#include "vm/gdb_journal.h"
#include "vm/gdb_rsp.h"
#include "vm/internal.h"

typedef enum {
    TC_GDB_STOPPED = 0,
    TC_GDB_RUNNING,
    TC_GDB_TERMINATED
} TcGdbState;

typedef enum {
    TC_GDB_MONITOR_NONE = 0,
    TC_GDB_MONITOR_NEXT,
    TC_GDB_MONITOR_FINISH
} TcGdbMonitorMode;

typedef struct {
    uint8_t *data;
    size_t len;
    size_t cap;
    int failed;
} TcGdbText;

typedef struct {
    uint64_t address;
    size_t size;
    uint8_t *bytes;
} TcGdbHeapPatch;

typedef struct TcGdbSession {
    TcVm *vm;
    const TcGdbOptions *options;
    const TcPlatformProfile *profile;
    TcPlatformProfile local_profile;
    TcIo local_io;
    TcIoSink local_out;
    TcIoSrc local_in;
    TcVmDebugHooks hooks;
    TcGdbJournal *journal;
    int listener;
    int client;
    int listener_unix;
    char socket_dir[PATH_MAX];
    char socket_path[PATH_MAX];
    int no_ack;
    int extended;
    int connected;
    int closing;
    int exiting;
    int detached;
    int fatal_io;
    int fatal_oom;
    int bad_checksums;
    int discarding;
    int stop_reason_interrupt;
    int suppress_trap_reply;
    int input_paused;
    int skip_breakpoint;
    uint64_t skip_address;
    uint64_t breakpoints[64];
    size_t nbreakpoints;
    TcGdbState state;
    TcGdbMonitorMode monitor_mode;
    uint32_t monitor_frame;
    int monitor_have_target;
    uint8_t rx[8192];
    size_t rx_len;
    TcGdbHeapPatch *heap_patches;
    size_t nheap_patches;
    size_t cap_heap_patches;
    uint8_t frame[TC_GDB_RSP_PACKET_SIZE * 2u + 8u];
    size_t frame_len;
    size_t frame_hash;
    int rx_escaped;
    int thread_listed;
    uint64_t port;
} TcGdbSession;

extern volatile sig_atomic_t tc_gdb_host_interrupt;

int text_reserve(TcGdbText *text, size_t extra);
int text_append(TcGdbText *text, const void *bytes, size_t size);
int text_puts(TcGdbText *text, const char *value);
int text_printf(TcGdbText *text, const char *format, ...);
void text_dispose(TcGdbText *text);
void heap_patches_clear(TcGdbSession *session);
int heap_write(TcGdbSession *session, uint64_t address, const uint8_t *bytes, size_t size);
void heap_read_overlay(const TcGdbSession *session, uint64_t address, uint8_t *bytes, size_t size);
int send_packet(TcGdbSession *session, const uint8_t *data, size_t len);
int send_text(TcGdbSession *session, const char *text);
int send_error(TcGdbSession *session);
int fail_oom(TcGdbSession *session);
int send_ok(TcGdbSession *session);
const char *region_name(TcRegionKind region);
int arch_kind(const TcPlatformProfile *profile);
unsigned core_reg_count(int arch);
unsigned arch_pc_reg(int arch);
unsigned tc_reg_base(int arch);
unsigned core_reg_bits(int arch, unsigned regnum);
int hex_digit_value(char ch);
int parse_hex(const char *text, size_t len, uint64_t *out);
int parse_decimal(const char *text, size_t len, uint64_t *out);
int payload_hex(const uint8_t *data, size_t len, uint64_t *out);
void encode_hex_le(uint64_t value, unsigned width, char *out);
int valid_instruction_address(const TcGdbSession *session, uint64_t address);
int breakpoint_index(const TcGdbSession *session, uint64_t address);
int breakpoint_present(const TcGdbSession *session, uint64_t address);
void clear_breakpoints(TcGdbSession *session);
uint64_t current_frame_sp(const TcGdbSession *session);
int current_frame(const TcGdbSession *session, const TcVmFrame **out);
void monitor_registers(TcGdbSession *session, TcGdbText *text);
int memory_region(const TcGdbSession *session, uint64_t address, uint64_t size, TcRegionKind *out_region, uint64_t *out_offset);
uint8_t *memory_host(TcGdbSession *session, TcRegionKind region, uint64_t offset, uint64_t size, int *ok);
void mark_defined(TcGdbSession *session, TcRegionKind region, uint64_t offset, uint64_t size);
int handle_memory_read(TcGdbSession *session, const uint8_t *data, size_t len);
int handle_memory_write(TcGdbSession *session, const uint8_t *data, size_t len);
int handle_register_read(TcGdbSession *session, const uint8_t *data, size_t len);
int handle_register_write(TcGdbSession *session, const uint8_t *data, size_t len);
int handle_q_xfer(TcGdbSession *session, const uint8_t *data, size_t len);
const char *entity_module(const TcGdbSession *session, const TcVmFrame *frame);
int location_for_frame(TcGdbSession *session, const TcVmFrame *frame, const TcInstr **out_instr, uint32_t *out_bb, uint32_t *out_insn);
int handle_regs_packet(TcGdbSession *session);
int monitor_vreg(TcGdbSession *session, const char *args, TcGdbText *out);
int monitor_ir_command(TcGdbSession *session, const char *args, TcGdbText *out);
int monitor_frames(TcGdbSession *session, TcGdbText *out);
int monitor_objects(TcGdbSession *session, TcGdbText *out);
int monitor_funcs(TcGdbSession *session, TcGdbText *out);
int monitor_regions(TcGdbSession *session, TcGdbText *out);
int monitor_stats(TcGdbSession *session, TcGdbText *out);
int monitor_trap(TcGdbSession *session, TcGdbText *out);
int send_monitor_text(TcGdbSession *session, const TcGdbText *text);
int send_terminated_reply(TcGdbSession *session);
int handle_execute(TcGdbSession *session, int single);
int handle_breakpoint(TcGdbSession *session, int insert, const uint8_t *data, size_t len);
int handle_thread_packet(TcGdbSession *session, const uint8_t *data, size_t len);
int handle_vcont(TcGdbSession *session, const uint8_t *data, size_t len);
int handle_monitor(TcGdbSession *session, const uint8_t *data, size_t len);
int dispatch_packet(TcGdbSession *session, const uint8_t *data, size_t len);
TcVmStatus tc_vm_run_gdb(const TcIR *ir, const TcPlatformProfile *profile, TcVmResult *out_result, TcImplError *out_impl, const TcVmObserver *observer, TcVmStats *out_stats, const TcLineMap *linemap, const TcGdbOptions *options);

#endif /* TC_VM_GDB_INTERNAL_H */
