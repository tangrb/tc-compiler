#ifndef TC_DRIVER_TEST_RUNNER_H
#define TC_DRIVER_TEST_RUNNER_H

#include <stddef.h>
#include <stdint.h>
#include <sys/stat.h>

typedef enum {
    TC_TEST_RESOLVE_FOUND = 0,
    TC_TEST_RESOLVE_MISSING,
    TC_TEST_RESOLVE_USAGE,
    TC_TEST_RESOLVE_INVALID,
    TC_TEST_RESOLVE_IO,
    TC_TEST_RESOLVE_OOM
} TcTestResolveStatus;

#define TC_TEST_MAX_STREAM_BYTES (64u * 1024u * 1024u)

TcTestResolveStatus tc_test_runner_resolve_beneath(int anchor_fd,
                                                   int boundary_fd,
                                                   const char *path,
                                                   int *out_fd,
                                                   int *out_missing);
char *tc_test_runner_fd_path(int fd, struct stat *expected);

int tc_test_runner_run(const char *const *test_names, size_t ntest_names,
                       uint64_t timeout_seconds, const char *timeout_text,
                       const char *const *conditions, size_t nconditions);

#endif
