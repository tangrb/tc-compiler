#ifndef TC_DRIVER_TEST_RUNNER_INTERNAL_H
#define TC_DRIVER_TEST_RUNNER_INTERNAL_H

#include "driver/test_runner.h"

#include <limits.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/stat.h>

#include "base/path.h"
#include "driver/cli.h"
#include "driver/profile_select.h"
#include "frontend/conditional.h"
#include "frontend/module.h"
#include "frontend/sem.h"
#include "project/manifest.h"
#include "runtime/io.h"
#include "vm/vm.h"

#define TC_TEST_MAGIC 0x54435452u
#define TC_TEST_PROTOCOL 1u
#define TC_TEST_MAX_MAIN (4u * 1024u * 1024u)
#define TC_TEST_MAX_TEXT (4u * 1024u)
#define TC_TEST_STDERR_KEEP (64u * 1024u)
#define TC_TEST_STDOUT_WINDOW (32u * 1024u)
#define TC_TEST_IO_CHUNK (64u * 1024u)

typedef TcTestResolveStatus TcResolveStatus;

#define TC_RESOLVE_FOUND TC_TEST_RESOLVE_FOUND
#define TC_RESOLVE_MISSING TC_TEST_RESOLVE_MISSING
#define TC_RESOLVE_USAGE TC_TEST_RESOLVE_USAGE
#define TC_RESOLVE_INVALID TC_TEST_RESOLVE_INVALID
#define TC_RESOLVE_IO TC_TEST_RESOLVE_IO
#define TC_RESOLVE_OOM TC_TEST_RESOLVE_OOM

typedef struct {
    int64_t value;
    int64_t nanoseconds;
} TcFileGeneration;

typedef struct {
    char *name;
    char *logical;
    char *canonical;
    char *identity;
    struct stat dir_stat;
    struct stat main_stat;
    uint64_t main_size;
    uint64_t main_hash;
    TcFileGeneration main_generation;
    int mode;
    int sidecar_state[4];
    struct stat sidecar_stat[4];
} TcTestCase;

typedef struct {
    struct stat stat;
    int valid;
} TcIdentity;

typedef struct {
    struct stat stat;
    struct stat parent_stat;
    size_t test_index;
} TcImportVisit;

typedef struct {
    TcProjectManifest *manifest;
    TcPathContext *paths;
    TcPlatformProfile profile;
    int root_fd;
    int tests_fd;
    char **sources;
    int *source_fds;
    size_t nsources;
    char *implicit_source;
    int implicit_source_fd;
    TcImplError implicit_source_error;
    char *stdlib_root;
    int stdlib_fd;
    char **includes;
    int *include_fds;
    size_t nincludes;
    TcTestCase *tests;
    size_t ntests;
    char **selected_names;
    size_t nselected_names;
    TcIdentity *identities;
    size_t nidentities;
    const char *const *filters;
    size_t nfilters;
    uint64_t timeout_seconds;
    const char *timeout_text;
    TcImplError error;
    char detail[TC_TEST_MAX_TEXT + 512u];
    int stderr_alias;
    int preflight_done;
    TcIdentity stdio_identity[3];
    const char *const *conditions_input;
    size_t nconditions_input;
    TcArena condition_arena;
    TcConditionEnv conditions;
} TcTestRunner;

typedef struct {
    int fd;
    uint64_t size;
    uint64_t hash;
    TcFileGeneration generation;
    struct stat stat;
} TcSnapshot;

typedef struct {
    uint32_t magic;
    uint32_t version;
    uint32_t status;
    int32_t impl;
    uint32_t trap;
    uint32_t exit_status;
} TcWorkerResult;

_Static_assert(sizeof(TcWorkerResult) == 24u, "worker result frame must be 24 bytes");

typedef struct {
    int expected_fd;
    int actual_fd;
    uint64_t expected_size;
    uint64_t actual_size;
    uint64_t actual_stored;
    uint64_t compared;
    uint64_t first_difference;
    int has_difference;
    int eof_difference;
    unsigned char *stderr;
    size_t stderr_size;
    uint64_t stderr_total;
} TcCapture;

typedef struct {
    int file_fd;
    int parent_fd;
    size_t test_index;
} TcImportScan;

typedef struct {
    int fd;
} TcWorkerSink;

typedef struct {
    int fd;
} TcWorkerSource;

extern const char *const sidecar_names[4];

int tc_test_same_identity(const struct stat *a, const struct stat *b);
int private_temp_path(char path[PATH_MAX]);
int missing_errno(int error_number);
int write_all_fd(int fd, const void *data, size_t size);
int read_all_fd(int fd, void *data, size_t size);
int stream_write(FILE *stream, const void *data, size_t size);
uint64_t hash_bytes(uint64_t hash, const unsigned char *bytes, size_t size);
int hash_fd(int fd, uint64_t limit, uint64_t *hash_out, uint64_t *size_out);
TcFileGeneration file_generation(const struct stat *st);
int same_file_generation(TcFileGeneration a, TcFileGeneration b);
int stat_changed(const struct stat *before, const struct stat *after, int check_generation);
char *fd_path(int fd, struct stat *expected);
int dir_within(int dir_fd, int boundary_fd);
TcResolveStatus resolve_beneath(int anchor_fd, int boundary_fd, const char *path, int *out_fd, int *out_missing);
TcTestResolveStatus tc_test_runner_resolve_beneath(int anchor_fd, int boundary_fd, const char *path, int *out_fd, int *out_missing);
char *tc_test_runner_fd_path(int fd, struct stat *expected);
int runner_fail(TcTestRunner *runner, TcImplError error, const char *detail);
int add_identity(TcTestRunner *runner, const struct stat *st);
int check_output_aliases(TcTestRunner *runner);
int refresh_stdio_identity(TcTestRunner *runner);
int preflight_output_aliases(TcTestRunner *runner);
void close_snapshot(TcSnapshot *snapshot);
int bind_private_snapshot(const char *path, int writer_fd, int *readonly_fd);
int snapshot_from_fd(TcSnapshot *snapshot, int source_fd, uint64_t limit, TcImplError mutation_error, TcTestRunner *runner);
int read_small_file(int fd, unsigned char **out, size_t *out_size, uint64_t limit, TcTestRunner *runner, int usage_on_limit);
void free_names(char **names, size_t count);
int discover_tests(TcTestRunner *runner);
void destroy_runner(TcTestRunner *runner);
int print_runner_error(TcTestRunner *runner);
void worker_main(TcTestRunner *runner, const TcTestCase *test, int main_fd, int parent_fd, int test_dir_fd, int stdin_fd, int stdout_fd, int stderr_fd, int result_fd, const char *const *include_paths, const int *include_fds, size_t ninclude_roots, const char *const *source_paths, const int *source_fds, size_t nsource_roots, const char *implicit_source, int implicit_source_fd, TcImplError implicit_source_error, const char *stdlib_root, int stdlib_fd);
int verify_sidecars(TcTestRunner *runner, const TcTestCase *test, int test_dir_fd);
int load_sidecars(TcTestRunner *runner, TcTestCase *test, int test_dir_fd, TcSnapshot snapshots[4], int present[4], unsigned *expected_exit, int *has_expected_trap, char *expected_trap, size_t trap_cap);
int reopen_test(TcTestRunner *runner, const TcTestCase *test, int *test_dir_fd, int *main_fd, int *parent_fd);
int make_capture(TcCapture *capture, int expected_fd, TcTestRunner *runner);
void destroy_capture(TcCapture *capture);
int capture_stdout(TcCapture *capture, const unsigned char *bytes, size_t size);
void capture_stderr(TcCapture *capture, const unsigned char *bytes, size_t size);
uint64_t monotonic_ns(void);
uint64_t deadline_delta(uint64_t seconds);
const char *trap_symbol(uint32_t code);
int print_failure_detail(TcTestRunner *runner, const TcTestCase *test, const char *reason, int compile_error, int timeout, int has_result, unsigned expected_exit, int has_expected_trap, const char *expected_trap, const TcWorkerResult *result, const TcCapture *capture);
int valid_worker_result(const TcWorkerResult *result, const TcPlatformProfile *profile);
int read_worker_result(int fd, TcWorkerResult *result);
int report_write(TcTestRunner *runner, const char *format, ...);
int tc_test_runner_run(const char *const *test_names, size_t ntest_names, uint64_t timeout_seconds, const char *timeout_text, const char *const *conditions, size_t nconditions);

#endif /* TC_DRIVER_TEST_RUNNER_INTERNAL_H */
