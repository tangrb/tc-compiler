/* TC 0.0.47 project test runner support module: test_runner_worker.c. */
#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif

#include "driver/test_runner_internal.h"

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#include "base/fd.h"
#include "base/path.h"
#include "driver/cli.h"
#include "driver/profile_select.h"
#include "frontend/input.h"
#include "frontend/conditional.h"
#include "frontend/module.h"
#include "frontend/sem.h"
#include "project/manifest.h"
#include "runtime/io.h"
#include "vm/vm.h"


void destroy_runner(TcTestRunner *runner) {
    size_t i;
    if (runner->tests != NULL) {
        for (i = 0u; i < runner->ntests; i++) {
            free(runner->tests[i].name);
            free(runner->tests[i].logical);
            free(runner->tests[i].canonical);
            free(runner->tests[i].identity);
        }
    }
    free(runner->tests);
    free_names(runner->selected_names, runner->nselected_names);
    for (i = 0u; i < runner->nsources; i++) {
        free(runner->sources[i]);
        if (runner->source_fds[i] >= 0) {
            (void)close(runner->source_fds[i]);
        }
    }
    free(runner->sources);
    free(runner->source_fds);
    free(runner->implicit_source);
    if (runner->implicit_source_fd >= 0) {
        (void)close(runner->implicit_source_fd);
    }
    free(runner->stdlib_root);
    if (runner->stdlib_fd >= 0) {
        (void)close(runner->stdlib_fd);
    }
    for (i = 0u; i < runner->nincludes; i++) {
        free(runner->includes[i]);
        if (runner->include_fds[i] >= 0) {
            (void)close(runner->include_fds[i]);
        }
    }
    free(runner->includes);
    free(runner->include_fds);
    free(runner->identities);
    tc_path_context_destroy(runner->paths);
    tc_arena_destroy(&runner->condition_arena);
    tc_project_manifest_destroy(runner->manifest);
    if (runner->root_fd >= 0) {
        (void)close(runner->root_fd);
    }
    if (runner->tests_fd >= 0) {
        (void)close(runner->tests_fd);
    }
}

int print_runner_error(TcTestRunner *runner) {
    const char *symbol;
    const char *name;
    const char *message;
    int failed;
    if (runner->error == TC_IMPL_OK || runner->stderr_alias ||
        !runner->preflight_done) {
        return 1;
    }
    (void)verify_sidecars(runner, NULL, -1);
    if (runner->stderr_alias) {
        return 1;
    }
    symbol = tc_impl_error_symbol(runner->error);
    name = tc_impl_error_print_name(runner->error);
    message = tc_impl_error_message(runner->error);
    if (runner->error == TC_IMPL_OOM) {
        failed = tc_cli_write(stderr, "tc: %s: %s: %s\n", symbol, name,
                              message);
    } else if (runner->detail[0] != '\0') {
        failed = tc_cli_write(stderr, "tc: %s: %s: %s\n", symbol, message,
                              runner->detail);
    } else {
        failed = tc_cli_write(stderr, "tc: %s: %s\n", symbol, message);
    }
    return failed == 0 && tc_cli_flush(stderr) == 0;
}

static const char *stage_name(TcStage stage) {
    switch (stage) {
    case TC_STAGE_LEX: return "LEX";
    case TC_STAGE_SYN: return "SYN";
    case TC_STAGE_IMPORT: return "IMPORT";
    case TC_STAGE_SEM: return "SEM";
    case TC_STAGE_CT: return "CT";
    case TC_STAGE_RT: return "RT";
    default: return "?";
    }
}

static int worker_analysis_diag(const TcAnalysisDiag *diag) {
    const TcDiagInfo *info = tc_diag_info(diag->code);
    int failed = tc_cli_write(
        stderr, "%s:%u:%u: error[%s]: %s: %s\n",
        diag->span.file != NULL ? diag->span.file : "<source>",
        diag->span.line, diag->span.column, stage_name(diag->stage),
        info != NULL ? info->symbol : "TC_CE_SYNTAX",
        info != NULL ? info->print_name : "SyntaxError");
    if (failed == 0 && diag->has_related) {
        failed = tc_cli_write(stderr, "%s:%u:%u: note: related position\n",
                              diag->related.file != NULL
                                  ? diag->related.file : "<source>",
                              diag->related.line, diag->related.column);
    }
    if (failed != 0 || tc_cli_flush(stderr) != 0) {
        return 0;
    }
    return 1;
}

static int worker_impl_error(TcImplError impl, const char *detail) {
    const char *symbol = tc_impl_error_symbol(impl);
    const char *name = tc_impl_error_print_name(impl);
    const char *message = tc_impl_error_message(impl);
    int failed;
    if (impl == TC_IMPL_OOM) {
        failed = tc_cli_write(stderr, "tc: %s: %s: %s\n", symbol, name,
                              message);
    } else if (detail != NULL) {
        failed = tc_cli_write(stderr, "tc: %s: %s: %s\n", symbol, message,
                              detail);
    } else {
        failed = tc_cli_write(stderr, "tc: %s: %s\n", symbol, message);
    }
    return failed == 0 && tc_cli_flush(stderr) == 0;
}


static int worker_sink_write(void *ctx, const uint8_t *bytes, size_t size) {
    TcWorkerSink *sink = (TcWorkerSink *)ctx;
    return write_all_fd(sink->fd, bytes, size) ? 0 : -1;
}

static int worker_sink_flush(void *ctx) {
    (void)ctx;
    return 0;
}

static int worker_source_read(void *ctx, uint8_t *buf, size_t cap, size_t *n,
                              TcIoStatus *status) {
    TcWorkerSource *source = (TcWorkerSource *)ctx;
    ssize_t got;
    if (buf == NULL || n == NULL || status == NULL || cap == 0u) {
        return -1;
    }
    do {
        got = read(source->fd, buf, cap);
    } while (got < 0 && errno == EINTR);
    if (got < 0) {
        return -1;
    }
    *n = (size_t)got;
    *status = got == 0 ? TC_IO_EOF : TC_IO_OK;
    return 0;
}

static void worker_trap(void *ctx, TcErrorKind kind, int line) {
    (void)ctx;
    (void)kind;
    (void)line;
}

static int close_except(int *keep, size_t nkeep) {
    DIR *directory = opendir(
#ifdef __linux__
        "/proc/self/fd"
#else
        "/dev/fd"
#endif
    );
    struct dirent *entry;
    int directory_fd;
    int failed = 0;
    if (directory == NULL) {
        return 0;
    }
    directory_fd = dirfd(directory);
    errno = 0;
    while ((entry = readdir(directory)) != NULL) {
        char *end = NULL;
        long value = strtol(entry->d_name, &end, 10);
        size_t i;
        int preserved = 0;
        if (end == entry->d_name || *end != '\0' || value < 3) {
            errno = 0;
            continue;
        }
        if (value == directory_fd) {
            errno = 0;
            continue;
        }
        for (i = 0u; i < nkeep; i++) {
            if (value == keep[i]) {
                preserved = 1;
                break;
            }
        }
        if (!preserved && close((int)value) != 0 && errno != EBADF) {
            failed = 1;
        }
        errno = 0;
    }
    if (errno != 0 || closedir(directory) != 0) {
        failed = 1;
    }
    return !failed;
}

void worker_main(TcTestRunner *runner, const TcTestCase *test,
                        int main_fd, int parent_fd, int test_dir_fd, int stdin_fd,
                        int stdout_fd, int stderr_fd, int result_fd,
                        const char *const *include_paths,
                         const int *include_fds, size_t ninclude_roots,
                         const char *const *source_paths,
                         const int *source_fds, size_t nsource_roots,
                         const char *implicit_source, int implicit_source_fd,
                          TcImplError implicit_source_error,
                         const char *stdlib_root, int stdlib_fd) {
    TcModuleRootSource source;
    TcAnalysis *analysis;
    TcAnalysisStatus status;
    TcAnalysisDiag diag;
    TcImplError impl = TC_IMPL_OK;
    TcWorkerResult result;
    TcIo io;
    TcIoSink sink;
    TcIoSrc src;
    TcTrapHandler trap;
    TcWorkerSink sink_ctx;
    TcWorkerSource source_ctx;
    TcVmResult vm_result;
    TcImplError vm_impl = TC_IMPL_OK;
    TcVmStatus vm_status;
    int keep[64];
    size_t nkeep = 0u;
    size_t i;
    memset(&result, 0, sizeof(result));
    result.magic = TC_TEST_MAGIC;
    result.version = TC_TEST_PROTOCOL;
    if (dup2(stdout_fd, STDOUT_FILENO) < 0 ||
        dup2(stderr_fd, STDERR_FILENO) < 0 ||
        dup2(stdin_fd, STDIN_FILENO) < 0 ||
        fchdir(runner->root_fd) != 0) {
        result.status = 2u;
        result.impl = TC_IMPL_IO;
        goto send;
    }
    keep[nkeep++] = runner->root_fd;
    keep[nkeep++] = parent_fd;
    keep[nkeep++] = test_dir_fd;
    keep[nkeep++] = main_fd;
    keep[nkeep++] = STDIN_FILENO;
    keep[nkeep++] = STDOUT_FILENO;
    keep[nkeep++] = STDERR_FILENO;
    keep[nkeep++] = result_fd;
    for (i = 0u; i < ninclude_roots; i++) {
        if (include_fds[i] >= 0) {
            keep[nkeep++] = include_fds[i];
        }
    }
    for (i = 0u; i < nsource_roots; i++) {
        if (source_fds[i] >= 0) {
            keep[nkeep++] = source_fds[i];
        }
    }
    if (implicit_source_fd >= 0) {
        keep[nkeep++] = implicit_source_fd;
    }
    if (stdlib_fd >= 0) {
        keep[nkeep++] = stdlib_fd;
    }
    if (!close_except(keep, nkeep)) {
        result.status = 2u;
        result.impl = TC_IMPL_IO;
        (void)worker_impl_error(TC_IMPL_IO, "cannot isolate worker descriptors");
        goto send;
    }
    memset(&source, 0, sizeof(source));
    source.fd = main_fd;
    source.parent_fd = parent_fd;
    source.path = test->canonical;
    source.identity = test->identity;
    source.include_fds = include_fds;
    source.ninclude_fds = ninclude_roots;
    source.source_roots = source_paths;
    source.source_fds = source_fds;
    source.nsource_roots = nsource_roots;
    source.implicit_source_root = implicit_source;
    source.implicit_source_fd = implicit_source_fd;
    source.implicit_source_first = 1;
    source.implicit_source_error = implicit_source_error;
    source.stdlib_root = stdlib_root;
    source.stdlib_fd = stdlib_fd;
    source.conditions = &runner->conditions;
    analysis = tc_analyze_source_mode(
        &source, &runner->profile, runner->profile.addr_width, include_paths,
        ninclude_roots, runner->paths, 0, &status, &diag, &impl);
    if (analysis == NULL) {
        result.status = 2u;
        result.impl = impl != TC_IMPL_OK ? impl : TC_IMPL_INTERNAL;
        (void)worker_impl_error(result.impl, test->canonical);
        goto send;
    }
    if (status == TC_ANALYSIS_IMPL) {
        const char *failure = tc_analysis_failure_path(analysis);
        result.status = 2u;
        result.impl = impl != TC_IMPL_OK ? impl : TC_IMPL_INTERNAL;
        (void)worker_impl_error(result.impl, failure);
        tc_analysis_destroy(analysis);
        goto send;
    }
    if (status == TC_ANALYSIS_ROOT_NOT_PROGRAM) {
        result.status = 3u;
        result.impl = TC_IMPL_INTERNAL;
        tc_analysis_destroy(analysis);
        goto send;
    }
    if (status == TC_ANALYSIS_DIAGNOSTIC) {
        result.status = 1u;
        (void)worker_analysis_diag(&diag);
        tc_analysis_destroy(analysis);
        goto send;
    }
    sink_ctx.fd = STDOUT_FILENO;
    source_ctx.fd = STDIN_FILENO;
    sink.write = worker_sink_write;
    sink.flush = worker_sink_flush;
    sink.ctx = &sink_ctx;
    src.read = worker_source_read;
    src.ctx = &source_ctx;
    trap.trap = worker_trap;
    trap.ctx = NULL;
    io.out = &sink;
    io.in = &src;
    runner->profile.io = &io;
    runner->profile.alloc = (TcAllocator *)tc_allocator_libc();
    runner->profile.trap = &trap;
    vm_status = tc_vm_run(tc_analysis_ir(analysis), &runner->profile, &vm_result,
                          &vm_impl);
    if (io.out != NULL && io.out->flush != NULL &&
        io.out->flush(io.out->ctx) != 0 && vm_status == TC_VM_STATUS_OK) {
        vm_status = TC_VM_STATUS_IMPL;
        vm_impl = TC_IMPL_IO;
    }
    if (vm_status == TC_VM_STATUS_OK) {
        result.status = 0u;
        result.exit_status = (uint32_t)runner->profile.exit.normal_status;
    } else if (vm_status == TC_VM_STATUS_TRAP) {
        const TcDiagInfo *info = tc_diag_info((TcDiagCode)vm_result.kind);
        result.status = 0u;
        result.trap = (uint32_t)vm_result.kind;
        result.exit_status = (uint32_t)runner->profile.exit.trap_status;
        (void)tc_cli_write(stderr, "%s:%u:%u: error[RT]: %s: %s\n",
                           vm_result.span.file != NULL
                               ? vm_result.span.file : "<source>",
                           vm_result.span.line, vm_result.span.column,
                           info != NULL ? info->symbol : "TC_RE_TRAP",
                           info != NULL ? info->print_name : "Trap");
        (void)tc_cli_flush(stderr);
    } else {
        result.status = 2u;
        result.impl = vm_impl != TC_IMPL_OK ? vm_impl : TC_IMPL_INTERNAL;
        (void)worker_impl_error(result.impl, NULL);
    }
    tc_analysis_destroy(analysis);

send:
    (void)write_all_fd(result_fd, &result, sizeof(result));
    _exit(0);
}

static int empty_snapshot(TcSnapshot *snapshot, TcTestRunner *runner) {
    char path[PATH_MAX];
    int fd;
    int readonly_fd = -1;
    if (!private_temp_path(path)) {
        return runner_fail(runner, TC_IMPL_IO,
                           "temporary directory path is too long");
    }
    fd = tc_fd_relocate(mkstemp(path));
    if (fd < 0) {
        return runner_fail(runner, errno == ENOMEM ? TC_IMPL_OOM
                                                   : TC_IMPL_IO,
                           "cannot create empty snapshot");
    }
    if (!bind_private_snapshot(path, fd, &readonly_fd)) {
        int error_number = errno;
        (void)close(fd);
        return runner_fail(runner, error_number == ENOMEM ? TC_IMPL_OOM
                                                          : TC_IMPL_IO,
                           "cannot bind empty snapshot");
    }
    if (close(fd) != 0) {
        (void)close(readonly_fd);
        return runner_fail(runner, TC_IMPL_IO, "cannot close empty snapshot");
    }
    memset(snapshot, 0, sizeof(*snapshot));
    snapshot->fd = readonly_fd;
    return 1;
}

static int sidecar_aliases_output(TcTestRunner *runner,
                                  const struct stat *sidecar) {
    if ((runner->stdio_identity[STDOUT_FILENO].valid &&
         tc_test_same_identity(sidecar, &runner->stdio_identity[STDOUT_FILENO].stat)) ||
        (runner->stdio_identity[STDERR_FILENO].valid &&
         tc_test_same_identity(sidecar, &runner->stdio_identity[STDERR_FILENO].stat))) {
        runner->error = TC_IMPL_USAGE;
        runner->detail[0] = '\0';
        runner->stderr_alias = 1;
        return 1;
    }
    return 0;
}

int verify_sidecars(TcTestRunner *runner, const TcTestCase *test,
                           int test_dir_fd) {
    size_t count = test != NULL ? 1u : runner->ntests;
    size_t i;
    if (!refresh_stdio_identity(runner)) {
        return 0;
    }
    for (i = 0u; i < count; i++) {
        const TcTestCase *current = test != NULL ? test : &runner->tests[i];
        int opened_dir = -1;
        int close_dir = 0;
        int missing = 0;
        struct stat dir_stat;
        TcResolveStatus status;
        unsigned sidecar;
        if (test_dir_fd < 0) {
            status = resolve_beneath(runner->tests_fd, runner->tests_fd,
                                     current->name, &opened_dir, &missing);
            if (status != TC_RESOLVE_FOUND) {
                return runner_fail(runner, status == TC_RESOLVE_OOM
                                               ? TC_IMPL_OOM : TC_IMPL_INTERNAL,
                                   "test directory identity changed");
            }
            test_dir_fd = opened_dir;
            close_dir = 1;
        }
        if (fstat(test_dir_fd, &dir_stat) != 0) {
            if (close_dir) {
                (void)close(opened_dir);
            }
            return runner_fail(runner, TC_IMPL_IO,
                               "cannot inspect test directory");
        }
        if (!tc_test_same_identity(&dir_stat, &current->dir_stat)) {
            if (close_dir) {
                (void)close(opened_dir);
            }
            return runner_fail(runner, TC_IMPL_INTERNAL,
                               "test directory identity changed");
        }
        for (sidecar = 0u; sidecar < 4u; sidecar++) {
            int fd = -1;
            struct stat st;
            int state = current->sidecar_state[sidecar];
            status = resolve_beneath(test_dir_fd, test_dir_fd,
                                     sidecar_names[sidecar], &fd, &missing);
            if (status == TC_RESOLVE_OOM || status == TC_RESOLVE_IO) {
                if (fd >= 0) {
                    (void)close(fd);
                }
                if (close_dir) {
                    (void)close(opened_dir);
                }
                return runner_fail(runner, status == TC_RESOLVE_OOM
                                               ? TC_IMPL_OOM : TC_IMPL_IO,
                                   "cannot recheck sidecar");
            }
            if (status == TC_RESOLVE_FOUND) {
                if (fstat(fd, &st) != 0) {
                    int error_number = errno;
                    (void)close(fd);
                    if (close_dir) {
                        (void)close(opened_dir);
                    }
                    return runner_fail(runner, error_number == ENOMEM
                                                   ? TC_IMPL_OOM : TC_IMPL_IO,
                                       "cannot inspect sidecar");
                }
                if (sidecar_aliases_output(runner, &st)) {
                    (void)close(fd);
                    if (close_dir) {
                        (void)close(opened_dir);
                    }
                    return 0;
                }
                if (state != 2 || !tc_test_same_identity(&st,
                                                 &current->sidecar_stat[sidecar])) {
                    (void)close(fd);
                    if (close_dir) {
                        (void)close(opened_dir);
                    }
                    return runner_fail(runner, TC_IMPL_INTERNAL,
                                       "sidecar identity changed");
                }
            } else if (state != 0 && state != 1) {
                if (fd >= 0) {
                    (void)close(fd);
                }
                if (close_dir) {
                    (void)close(opened_dir);
                }
                return runner_fail(runner, TC_IMPL_INTERNAL,
                                   "sidecar identity changed");
            }
            if (fd >= 0) {
                (void)close(fd);
            }
        }
        if (close_dir) {
            (void)close(opened_dir);
            test_dir_fd = -1;
        }
    }
    return check_output_aliases(runner);
}

static int open_sidecar(TcTestRunner *runner, const TcTestCase *test,
                        int test_dir_fd, unsigned index, TcSnapshot *snapshot,
                        struct stat *identity, int *present) {
    int fd = -1;
    int missing = 0;
    int direct_exists = 0;
    struct stat direct;
    TcResolveStatus status;
    memset(snapshot, 0, sizeof(*snapshot));
    snapshot->fd = -1;
    *present = 0;
    if (fstatat(test_dir_fd, sidecar_names[index], &direct,
                AT_SYMLINK_NOFOLLOW) == 0) {
        direct_exists = 1;
    } else if (!missing_errno(errno)) {
        return runner_fail(runner, TC_IMPL_IO, "cannot inspect sidecar");
    }
    status = resolve_beneath(test_dir_fd, test_dir_fd, sidecar_names[index],
                             &fd, &missing);
    if (status == TC_RESOLVE_OOM) {
        return runner_fail(runner, TC_IMPL_OOM, "out of memory");
    }
    if (status == TC_RESOLVE_USAGE) {
        return runner_fail(runner, TC_IMPL_USAGE,
                           "sidecar escapes its test directory");
    }
    if (status == TC_RESOLVE_IO || status == TC_RESOLVE_INVALID ||
        (status == TC_RESOLVE_MISSING && direct_exists)) {
        return runner_fail(runner, TC_IMPL_IO, "cannot resolve sidecar");
    }
    if (status == TC_RESOLVE_MISSING) {
        return 1;
    }
    if (fstat(fd, identity) != 0) {
        (void)close(fd);
        return runner_fail(runner, TC_IMPL_IO, "cannot inspect sidecar");
    }
    if (!S_ISREG(identity->st_mode)) {
        (void)close(fd);
        return runner_fail(runner, TC_IMPL_IO,
                           "sidecar is not a regular file");
    }
    if (sidecar_aliases_output(runner, identity)) {
        (void)close(fd);
        return 0;
    }
    if (test->sidecar_state[index] != 2 ||
        !tc_test_same_identity(identity, &test->sidecar_stat[index])) {
        (void)close(fd);
        return runner_fail(runner, TC_IMPL_INTERNAL,
                           "sidecar identity changed");
    }
    *present = 1;
    if (!add_identity(runner, identity)) {
        (void)close(fd);
        return 0;
    }
    if (!snapshot_from_fd(snapshot, fd,
                          index < 2u ? TC_TEST_MAX_STREAM_BYTES
                                     : TC_TEST_MAX_TEXT,
                          TC_IMPL_IO, runner)) {
        (void)close(fd);
        return 0;
    }
    if (close(fd) != 0) {
        return runner_fail(runner, TC_IMPL_IO, "cannot close sidecar");
    }
    return 1;
}

static int strip_one_eol(const unsigned char *bytes, size_t *size) {
    if (*size != 0u && bytes[*size - 1u] == '\n') {
        (*size)--;
        if (*size != 0u && bytes[*size - 1u] == '\r') {
            (*size)--;
        }
    }
    return 1;
}

static int valid_trap(const unsigned char *bytes, size_t size) {
    size_t i;
    if (size <= 6u || memcmp(bytes, "TC_RE_", 6u) != 0) {
        return 0;
    }
    for (i = 6u; i < size; i++) {
        unsigned char c = bytes[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
              (c >= '0' && c <= '9') || c == '_')) {
            return 0;
        }
    }
    return 1;
}

static int parse_exit(const unsigned char *bytes, size_t size,
                      unsigned *out_value) {
    unsigned value = 0u;
    size_t i;
    if (size == 0u) {
        return 0;
    }
    for (i = 0u; i < size; i++) {
        if (bytes[i] < '0' || bytes[i] > '9') {
            return 0;
        }
        if (value > 25u) {
            return 0;
        }
        value = value * 10u + (unsigned)(bytes[i] - '0');
        if (value > 255u) {
            return 0;
        }
    }
    *out_value = value;
    return 1;
}

int load_sidecars(TcTestRunner *runner, TcTestCase *test,
                         int test_dir_fd, TcSnapshot snapshots[4],
                         int present[4], unsigned *expected_exit,
                         int *has_expected_trap, char *expected_trap,
                         size_t trap_cap) {
    unsigned i;
    unsigned explicit_exit = 0u;
    int has_explicit_exit = 0;
    memset(snapshots, 0, 4u * sizeof(*snapshots));
    for (i = 0u; i < 4u; i++) {
        struct stat identity;
        snapshots[i].fd = -1;
        if (!open_sidecar(runner, test, test_dir_fd, i, &snapshots[i],
                          &identity, &present[i])) {
            return 0;
        }
        if (!present[i]) {
            if (i < 2u && !empty_snapshot(&snapshots[i], runner)) {
                return 0;
            }
            continue;
        }
        if (i >= 2u) {
            unsigned char *bytes = NULL;
            size_t size = 0u;
            if (lseek(snapshots[i].fd, 0u, SEEK_SET) < 0 ||
                !read_small_file(snapshots[i].fd, &bytes, &size,
                                 TC_TEST_MAX_TEXT, runner, 1)) {
                return 0;
            }
            strip_one_eol(bytes, &size);
            if (i == 2u) {
                if (!valid_trap(bytes, size)) {
                    free(bytes);
                    return runner_fail(runner, TC_IMPL_USAGE,
                                       "invalid trap sidecar");
                }
                if (size + 1u > trap_cap) {
                    free(bytes);
                    return runner_fail(runner, TC_IMPL_INTERNAL,
                                       "trap sidecar buffer is too small");
                }
                memcpy(expected_trap, bytes, size);
                expected_trap[size] = '\0';
                *has_expected_trap = 1;
            } else if (!parse_exit(bytes, size, &explicit_exit)) {
                free(bytes);
                return runner_fail(runner, TC_IMPL_USAGE,
                                   "invalid exit sidecar");
            } else {
                has_explicit_exit = 1;
            }
            free(bytes);
        }
    }
    *expected_exit = has_explicit_exit
                         ? explicit_exit
                         : (*has_expected_trap
                                ? (unsigned)runner->profile.exit.trap_status
                                : 0u);
    return 1;
}

int reopen_test(TcTestRunner *runner, const TcTestCase *test,
                       int *test_dir_fd, int *main_fd, int *parent_fd) {
    int missing = 0;
    struct stat dir_stat;
    struct stat main_stat;
    TcResolveStatus status;
    *test_dir_fd = -1;
    *main_fd = -1;
    *parent_fd = -1;
    status = resolve_beneath(runner->tests_fd, runner->tests_fd, test->name,
                             test_dir_fd, &missing);
    if (status == TC_RESOLVE_OOM) {
        return runner_fail(runner, TC_IMPL_OOM, "out of memory");
    }
    if (status == TC_RESOLVE_IO || status == TC_RESOLVE_INVALID) {
        return runner_fail(runner, TC_IMPL_IO, "cannot reopen test directory");
    }
    if (status != TC_RESOLVE_FOUND) {
        return runner_fail(runner, TC_IMPL_INTERNAL,
                           "test directory identity changed");
    }
    if (fstat(*test_dir_fd, &dir_stat) != 0) {
        (void)close(*test_dir_fd);
        *test_dir_fd = -1;
        return runner_fail(runner, TC_IMPL_IO,
                           "cannot inspect reopened test directory");
    }
    if (!tc_test_same_identity(&dir_stat, &test->dir_stat)) {
        (void)close(*test_dir_fd);
        *test_dir_fd = -1;
        return runner_fail(runner, TC_IMPL_INTERNAL,
                           "test directory identity changed");
    }
    status = resolve_beneath(*test_dir_fd, *test_dir_fd, "main.tc", main_fd,
                             &missing);
    if (status == TC_RESOLVE_OOM) {
        (void)close(*test_dir_fd);
        *test_dir_fd = -1;
        return runner_fail(runner, TC_IMPL_OOM, "out of memory");
    }
    if (status == TC_RESOLVE_IO || status == TC_RESOLVE_INVALID) {
        (void)close(*test_dir_fd);
        *test_dir_fd = -1;
        return runner_fail(runner, TC_IMPL_IO, "cannot reopen main.tc");
    }
    if (status != TC_RESOLVE_FOUND) {
        (void)close(*test_dir_fd);
        *test_dir_fd = -1;
        return runner_fail(runner, TC_IMPL_INTERNAL,
                           "main.tc identity changed");
    }
    if (fstat(*main_fd, &main_stat) != 0) {
        (void)close(*main_fd);
        *main_fd = -1;
        (void)close(*test_dir_fd);
        *test_dir_fd = -1;
        return runner_fail(runner, TC_IMPL_IO, "cannot inspect reopened main.tc");
    }
    if (!tc_test_same_identity(&main_stat, &test->main_stat)) {
        (void)close(*main_fd);
        *main_fd = -1;
        (void)close(*test_dir_fd);
        *test_dir_fd = -1;
        return runner_fail(runner, TC_IMPL_INTERNAL,
                           "main.tc identity changed");
    }
    {
        uint64_t size = 0u;
        uint64_t hash;
        int hashed;
        int error_number = 0;
        if (lseek(*main_fd, 0u, SEEK_SET) < 0) {
            (void)close(*main_fd);
            *main_fd = -1;
            (void)close(*test_dir_fd);
            *test_dir_fd = -1;
            return runner_fail(runner, TC_IMPL_IO, "cannot recheck main.tc");
        }
        hashed = hash_fd(*main_fd, TC_TEST_MAX_MAIN, &hash, &size);
        if (!hashed) {
            error_number = errno;
        }
        if (!hashed) {
            (void)close(*main_fd);
            *main_fd = -1;
            (void)close(*test_dir_fd);
            *test_dir_fd = -1;
            return runner_fail(runner, error_number == EFBIG
                                         ? TC_IMPL_INTERNAL : TC_IMPL_IO,
                               "cannot fingerprint reopened main.tc");
        }
        if (size != test->main_size || hash != test->main_hash ||
            !same_file_generation(file_generation(&main_stat),
                                  test->main_generation)) {
            (void)close(*main_fd);
            *main_fd = -1;
            (void)close(*test_dir_fd);
            *test_dir_fd = -1;
            return runner_fail(runner, TC_IMPL_INTERNAL,
                               "main.tc content changed");
        }
    }
    {
        int status = tc_module_bound_parent(*main_fd, test->canonical, parent_fd);
        if (status <= 0) {
            (void)close(*main_fd);
            *main_fd = -1;
            (void)close(*test_dir_fd);
            *test_dir_fd = -1;
            return runner_fail(runner, status < 0
                                         ? (status == -1 ? TC_IMPL_OOM
                                                         : TC_IMPL_IO)
                                         : TC_IMPL_INTERNAL,
                               "cannot rebind main.tc parent directory");
        }
    }
    return 1;
}
