/* TC 0.0.47 project test runner support module: test_runner_report.c. */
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


int make_capture(TcCapture *capture, int expected_fd,
                        TcTestRunner *runner) {
    char path[PATH_MAX];
    struct stat st;
    memset(capture, 0, sizeof(*capture));
    capture->expected_fd = expected_fd;
    capture->actual_fd = -1;
    if (fstat(expected_fd, &st) != 0 || st.st_size < 0) {
        return runner_fail(runner, TC_IMPL_IO, "cannot inspect stdout.bin");
    }
    capture->expected_size = (uint64_t)st.st_size;
    if (!private_temp_path(path)) {
        return runner_fail(runner, TC_IMPL_IO,
                           "temporary directory path is too long");
    }
    capture->actual_fd = tc_fd_relocate(mkstemp(path));
    if (capture->actual_fd < 0) {
        return runner_fail(runner, errno == ENOMEM ? TC_IMPL_OOM
                                                   : TC_IMPL_IO,
                           "cannot create stdout capture");
    }
    if (unlink(path) != 0 ||
        fcntl(capture->actual_fd, F_SETFD, FD_CLOEXEC) < 0) {
        (void)close(capture->actual_fd);
        capture->actual_fd = -1;
        return runner_fail(runner, TC_IMPL_IO, "cannot privatize stdout capture");
    }
    capture->stderr = (unsigned char *)malloc(TC_TEST_STDERR_KEEP);
    if (capture->stderr == NULL) {
        (void)close(capture->actual_fd);
        capture->actual_fd = -1;
        return runner_fail(runner, TC_IMPL_OOM, "out of memory");
    }
    return 1;
}

void destroy_capture(TcCapture *capture) {
    free(capture->stderr);
    capture->stderr = NULL;
    if (capture->actual_fd >= 0) {
        (void)close(capture->actual_fd);
    }
    capture->actual_fd = -1;
}

#define TC_TEST_STDOUT_RETAIN 32768u
#define TC_TEST_STDOUT_STORE (1024u * 1024u)

int capture_stdout(TcCapture *capture, const unsigned char *bytes,
                          size_t size) {
    size_t consumed = 0u;
    size_t writable = 0u;
    int retain = !capture->has_difference ||
                 capture->actual_size <=
                     capture->first_difference + TC_TEST_STDOUT_RETAIN;
    if (retain && capture->actual_stored < TC_TEST_STDOUT_STORE) {
        writable = size;
        if (writable > TC_TEST_STDOUT_STORE - capture->actual_stored) {
            writable = TC_TEST_STDOUT_STORE - capture->actual_stored;
        }
        if (writable != 0u &&
            !write_all_fd(capture->actual_fd, bytes, writable)) {
            return 0;
        }
        capture->actual_stored += (uint64_t)writable;
    }
    capture->actual_size += (uint64_t)size;
    if (!retain) {
        return 1;
    }
    while (consumed < size && !capture->has_difference) {
        unsigned char expected[TC_TEST_IO_CHUNK];
        size_t remaining = size - consumed;
        ssize_t got;
        size_t i;
        if (capture->compared >= capture->expected_size) {
            capture->first_difference = capture->compared;
            capture->has_difference = 1;
            capture->eof_difference = 1;
            break;
        }
        if (remaining > capture->expected_size - capture->compared) {
            remaining = (size_t)(capture->expected_size - capture->compared);
        }
        if (remaining > sizeof(expected)) {
            remaining = sizeof(expected);
        }
        do {
            got = pread(capture->expected_fd, expected, remaining,
                        (off_t)capture->compared);
        } while (got < 0 && errno == EINTR);
        if (got <= 0) {
            return 0;
        }
        for (i = 0u; i < (size_t)got; i++) {
            if (expected[i] != bytes[consumed + i]) {
                capture->first_difference = capture->compared + (uint64_t)i;
                capture->has_difference = 1;
                break;
            }
        }
        capture->compared += (uint64_t)got;
        consumed += (size_t)got;
    }
    return 1;
}

void capture_stderr(TcCapture *capture, const unsigned char *bytes,
                           size_t size) {
    size_t keep = size;
    capture->stderr_total += (uint64_t)size;
    if (keep > TC_TEST_STDERR_KEEP - capture->stderr_size) {
        keep = TC_TEST_STDERR_KEEP - capture->stderr_size;
    }
    if (keep != 0u) {
        memcpy(capture->stderr + capture->stderr_size, bytes, keep);
        capture->stderr_size += keep;
    }
}

uint64_t monotonic_ns(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) {
        return 0u;
    }
    return (uint64_t)ts.tv_sec * UINT64_C(1000000000) +
           (uint64_t)ts.tv_nsec;
}

uint64_t deadline_delta(uint64_t seconds) {
    uint64_t maximum = UINT64_MAX / UINT64_C(1000000000);
    return seconds > maximum ? UINT64_MAX
                             : seconds * UINT64_C(1000000000);
}

const char *trap_symbol(uint32_t code) {
    const TcDiagInfo *info;
    if (code == 0u) {
        return "none";
    }
    info = tc_diag_info((TcDiagCode)code);
    return info != NULL ? info->symbol : "none";
}

static int print_raw_section(FILE *stream, const char *label, int fd,
                             uint64_t start, uint64_t end,
                             uint64_t total) {
    unsigned char buffer[TC_TEST_IO_CHUNK];
    uint64_t at = start;
    if (tc_cli_write(stream, "%s", label) != 0) {
        return 0;
    }
    while (at < end) {
        size_t want = end - at > sizeof(buffer)
                          ? sizeof(buffer) : (size_t)(end - at);
        ssize_t got = pread(fd, buffer, want, (off_t)at);
        if (got <= 0) {
            return 0;
        }
        if (!stream_write(stream, buffer, (size_t)got)) {
            return 0;
        }
        at += (uint64_t)got;
    }
    if (tc_cli_write(stream, "\n") != 0) {
        return 0;
    }
    if (end < total &&
        tc_cli_write(stream, "... truncated: %llu bytes omitted\n",
                     (unsigned long long)(total - end)) != 0) {
        return 0;
    }
    return 1;
}

static void stdout_range(uint64_t length, uint64_t difference, int eof,
                         uint64_t *start, uint64_t *end) {
    if (eof) {
        *start = length > TC_TEST_STDOUT_WINDOW
                     ? length - TC_TEST_STDOUT_WINDOW : 0u;
        *end = length;
    } else {
        uint64_t before = difference > 16384u ? 16384u : difference;
        *start = difference - before;
        if (length > TC_TEST_STDOUT_WINDOW &&
            *start > length - TC_TEST_STDOUT_WINDOW) {
            *start = length - TC_TEST_STDOUT_WINDOW;
        }
        *end = *start + TC_TEST_STDOUT_WINDOW;
        if (*end > length) {
            *end = length;
        }
    }
}

int print_failure_detail(TcTestRunner *runner, const TcTestCase *test,
                                const char *reason, int compile_error,
                                int timeout, int has_result,
                                unsigned expected_exit, int has_expected_trap,
                                const char *expected_trap,
                                const TcWorkerResult *result,
                                const TcCapture *capture) {
    char line[1024];
    int failed;
    if (!verify_sidecars(runner, NULL, -1)) {
        return 0;
    }
    failed = tc_cli_write(stderr, "detail %s: %s\n", test->logical,
                              reason);
    if (failed == 0 && has_result && !compile_error) {
        const char *got_trap = trap_symbol(result->trap);
        failed = tc_cli_write(stderr,
                              "[result]\n"
                              "trap: expected %s, got %s\n"
                              "exit: expected %u, got %u\n",
                              has_expected_trap ? expected_trap : "none",
                              got_trap, expected_exit, result->exit_status);
    }
    if (failed == 0 && !compile_error && !timeout && capture != NULL &&
        capture->has_difference) {
        uint64_t want_start;
        uint64_t want_end;
        uint64_t got_start;
        uint64_t got_end;
        char label[128];
        stdout_range(capture->expected_size, capture->first_difference,
                     capture->eof_difference, &want_start, &want_end);
        stdout_range(capture->actual_size, capture->first_difference,
                     capture->eof_difference, &got_start, &got_end);
        (void)snprintf(line, sizeof(line),
                       "[stdout]\n"
                       "first difference at offset %llu, expected %llu bytes, "
                       "got %llu bytes\n",
                       (unsigned long long)capture->first_difference,
                       (unsigned long long)capture->expected_size,
                       (unsigned long long)capture->actual_size);
        failed = tc_cli_write(stderr, "%s", line);
        (void)snprintf(label, sizeof(label),
                       "--- expected stdout [%llu,%llu) ---\n",
                       (unsigned long long)want_start,
                       (unsigned long long)want_end);
        if (failed == 0) {
            failed = print_raw_section(stderr, label, capture->expected_fd,
                                       want_start, want_end,
                                       capture->expected_size) ? 0 : 1;
        }
        if (got_start >= capture->actual_stored &&
            capture->actual_size != 0u) {
            failed = tc_cli_write(stderr,
                                  "--- actual stdout unavailable: "
                                  "only the first %llu bytes were retained ---\n",
                                  (unsigned long long)capture->actual_stored);
        } else {
            if (got_end > capture->actual_stored) {
                got_end = capture->actual_stored;
            }
            (void)snprintf(label, sizeof(label),
                           "--- actual stdout [%llu,%llu) ---\n",
                           (unsigned long long)got_start,
                           (unsigned long long)got_end);
            if (failed == 0) {
                failed = print_raw_section(stderr, label, capture->actual_fd,
                                           got_start, got_end,
                                           capture->actual_size) ? 0 : 1;
            }
        }
    }
    if (failed == 0 && capture != NULL &&
        (capture->stderr_size != 0u || compile_error)) {
        char label[128];
        (void)snprintf(label, sizeof(label),
                       "[stderr]\n--- stderr [0,%zu) ---\n",
                       capture->stderr_size);
        failed = tc_cli_write(stderr, "%s", label);
        if (failed == 0 && capture->stderr_size != 0u &&
            !stream_write(stderr, capture->stderr, capture->stderr_size)) {
            failed = 1;
        }
        if (failed == 0 && tc_cli_write(stderr, "\n") != 0) {
            failed = 1;
        }
        if (failed == 0 && capture->stderr_total > capture->stderr_size &&
            tc_cli_write(stderr, "... truncated: %llu bytes omitted\n",
                         (unsigned long long)(capture->stderr_total -
                                              capture->stderr_size)) != 0) {
            failed = 1;
        }
    }
    (void)runner;
    return failed == 0 && tc_cli_flush(stderr) == 0;
}

int valid_worker_result(const TcWorkerResult *result,
                               const TcPlatformProfile *profile) {
    const TcDiagInfo *info;
    if (result->magic != TC_TEST_MAGIC ||
        result->version != TC_TEST_PROTOCOL || result->status > 3u) {
        return 0;
    }
    if (result->status == 0u) {
        if (result->impl != TC_IMPL_OK) {
            return 0;
        }
        if (result->trap == 0u) {
            return result->exit_status == 0u;
        }
        info = tc_diag_info((TcDiagCode)result->trap);
        return info != NULL && (info->report_stage & TC_STAGE_MASK_RT) != 0u &&
               result->exit_status == (uint32_t)profile->exit.trap_status;
    }
    if (result->trap != 0u || result->exit_status != 0u) {
        return 0;
    }
    if (result->status == 1u) {
        return result->impl == TC_IMPL_OK;
    }
    if (result->status == 2u) {
        return result->impl == TC_IMPL_OOM || result->impl == TC_IMPL_IO ||
               result->impl == TC_IMPL_UNAVAILABLE ||
               result->impl == TC_IMPL_INTERNAL;
    }
    return result->impl == TC_IMPL_INTERNAL;
}

int read_worker_result(int fd, TcWorkerResult *result) {
    unsigned char extra;
    ssize_t got;
    if (!read_all_fd(fd, result, sizeof(*result))) {
        return 0;
    }
    do {
        got = read(fd, &extra, 1u);
    } while (got < 0 && errno == EINTR);
    return got == 0;
}

int report_write(TcTestRunner *runner, const char *format, ...) {
    va_list args;
    int failed;
    if (!verify_sidecars(runner, NULL, -1)) {
        return 0;
    }
    va_start(args, format);
    failed = vfprintf(stdout, format, args);
    va_end(args);
    return failed >= 0 && tc_cli_flush(stdout) == 0;
}
