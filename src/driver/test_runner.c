/* TC 0.0.47 project test runner support module: test_runner.c. */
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


const char *const sidecar_names[4] = {
    "stdout.bin", "stdin.bin", "trap", "exit"
};

int tc_test_same_identity(const struct stat *a, const struct stat *b) {
    return a->st_dev == b->st_dev && a->st_ino == b->st_ino;
}

int private_temp_path(char path[PATH_MAX]) {
    const char *directory = getenv("TMPDIR");
    int length;
    if (directory == NULL || directory[0] == '\0') {
        directory = "/tmp";
    }
    length = snprintf(path, PATH_MAX, "%s/tc-test-XXXXXX", directory);
    return length >= 0 && (size_t)length < PATH_MAX;
}

int missing_errno(int error_number) {
    return error_number == ENOENT || error_number == ENOTDIR;
}

int write_all_fd(int fd, const void *data, size_t size) {
    const unsigned char *bytes = (const unsigned char *)data;
    while (size != 0u) {
        ssize_t wrote = write(fd, bytes, size);
        if (wrote < 0) {
            if (errno == EINTR) {
                continue;
            }
            return 0;
        }
        if (wrote == 0) {
            errno = EIO;
            return 0;
        }
        bytes += (size_t)wrote;
        size -= (size_t)wrote;
    }
    return 1;
}

int read_all_fd(int fd, void *data, size_t size) {
    unsigned char *bytes = (unsigned char *)data;
    while (size != 0u) {
        ssize_t got = read(fd, bytes, size);
        if (got < 0) {
            if (errno == EINTR) {
                continue;
            }
            return 0;
        }
        if (got == 0) {
            return 0;
        }
        bytes += (size_t)got;
        size -= (size_t)got;
    }
    return 1;
}

int stream_write(FILE *stream, const void *data, size_t size) {
    return size == 0u || fwrite(data, 1u, size, stream) == size;
}

uint64_t hash_bytes(uint64_t hash, const unsigned char *bytes,
                           size_t size) {
    size_t i;
    for (i = 0u; i < size; i++) {
        hash ^= (uint64_t)bytes[i];
        hash *= UINT64_C(1099511628211);
    }
    return hash;
}

int hash_fd(int fd, uint64_t limit, uint64_t *hash_out,
                   uint64_t *size_out) {
    unsigned char buffer[TC_TEST_IO_CHUNK];
    uint64_t hash = UINT64_C(1469598103934665603);
    uint64_t total = 0u;
    for (;;) {
        size_t want = sizeof(buffer);
        ssize_t got;
        if (limit != UINT64_MAX) {
            uint64_t remaining = limit - total;
            if (remaining < want) {
                want = (size_t)remaining + 1u;
            }
        }
        got = read(fd, buffer, want);
        if (got < 0) {
            if (errno == EINTR) {
                continue;
            }
            return 0;
        }
        if (got == 0) {
            break;
        }
        hash = hash_bytes(hash, buffer, (size_t)got);
        total += (uint64_t)got;
        if (limit != UINT64_MAX && total > limit) {
            errno = EFBIG;
            return 0;
        }
    }
    *size_out = total;
    *hash_out = hash;
    return 1;
}

TcFileGeneration file_generation(const struct stat *st) {
    TcFileGeneration generation;
#ifdef __APPLE__
    generation.value = (int64_t)st->st_gen;
    generation.nanoseconds = 0;
#else
    generation.value = (int64_t)st->st_mtim.tv_sec;
    generation.nanoseconds = (int64_t)st->st_mtim.tv_nsec;
#endif
    return generation;
}

int same_file_generation(TcFileGeneration a, TcFileGeneration b) {
    return a.value == b.value && a.nanoseconds == b.nanoseconds;
}

int stat_changed(const struct stat *before, const struct stat *after,
                        int check_generation) {
    if (!tc_test_same_identity(before, after) || before->st_size != after->st_size) {
        return 1;
    }
    return check_generation &&
           !same_file_generation(file_generation(before), file_generation(after));
}

char *fd_path(int fd, struct stat *expected) {
    char path[PATH_MAX];
    struct stat actual;
    if (expected == NULL || fstat(fd, &actual) != 0) {
        return NULL;
    }
#ifdef F_GETPATH
    if (fcntl(fd, F_GETPATH, path) == 0 && path[0] == '/' &&
        stat(path, expected) == 0 && tc_test_same_identity(expected, &actual)) {
        return strdup(path);
    }
#endif
#if defined(__linux__)
    {
        char link[64];
        ssize_t length;
        struct stat st;
        (void)snprintf(link, sizeof(link), "/proc/self/fd/%d", fd);
        length = readlink(link, path, sizeof(path) - 1u);
        if (length >= 0) {
            path[length] = '\0';
            if (path[0] == '/' && stat(path, &st) == 0 &&
                tc_test_same_identity(&st, &actual)) {
                *expected = actual;
                return strdup(path);
            }
        }
    }
#endif
    return NULL;
}

int dir_within(int dir_fd, int boundary_fd) {
    int current = tc_fd_relocate(dup(dir_fd));
    struct stat boundary;
    int result = 0;
    if (current < 0 || fstat(boundary_fd, &boundary) != 0) {
        if (current >= 0) {
            (void)close(current);
        }
        return 0;
    }
    for (;;) {
        struct stat st;
        int parent;
        if (fstat(current, &st) != 0) {
            break;
        }
        if (tc_test_same_identity(&st, &boundary)) {
            result = 1;
            break;
        }
        parent = tc_fd_openat(current, "..", O_RDONLY | O_DIRECTORY | O_CLOEXEC |
                                         O_NOFOLLOW);
        (void)close(current);
        current = -1;
        if (parent < 0) {
            break;
        }
        {
            struct stat parent_stat;
            if (fstat(parent, &parent_stat) != 0 ||
                tc_test_same_identity(&st, &parent_stat)) {
                (void)close(parent);
                break;
            }
        }
        current = parent;
    }
    if (current >= 0) {
        (void)close(current);
    }
    return result;
}

static char *prepend_components(const char *target, const char *remainder) {
    size_t a = strlen(target);
    size_t b = strlen(remainder);
    char *joined;
    if (a > SIZE_MAX - b - 2u) {
        return NULL;
    }
    joined = (char *)malloc(a + b + 2u);
    if (joined == NULL) {
        return NULL;
    }
    memcpy(joined, target, a);
    joined[a] = '/';
    memcpy(joined + a + 1u, remainder, b + 1u);
    return joined;
}

static TcResolveStatus resolve_error(int error_number) {
    if (error_number == ENOMEM) {
        return TC_RESOLVE_OOM;
    }
    if (error_number == ELOOP || error_number == ENOTDIR ||
        error_number == ENAMETOOLONG) {
        return TC_RESOLVE_INVALID;
    }
    return TC_RESOLVE_IO;
}

static TcResolveStatus resolve_path(int anchor_fd, int boundary_fd,
                                    const char *path, int *out_fd,
                                    int *out_missing) {
    int current = tc_fd_relocate(dup(anchor_fd));
    char *queue;
    unsigned links = 0u;
    TcResolveStatus result = TC_RESOLVE_IO;
    *out_fd = -1;
    *out_missing = 0;
    if (path[0] == '/') {
        if (boundary_fd >= 0) {
            if (current >= 0) {
                (void)close(current);
            }
            return TC_RESOLVE_USAGE;
        }
        (void)close(current);
        current = tc_fd_open("/", O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    }
    if (current < 0) {
        return resolve_error(errno);
    }
    queue = strdup(path);
    if (queue == NULL) {
        (void)close(current);
        return TC_RESOLVE_OOM;
    }
    while (queue[0] != '\0') {
        char *slash = strchr(queue, '/');
        char *remainder;
        char *component;
        struct stat st;
        if (slash != NULL) {
            *slash = '\0';
            remainder = slash + 1u;
        } else {
            remainder = queue + strlen(queue);
        }
        component = queue;
        if (component[0] == '\0' || strcmp(component, ".") == 0) {
            if (slash == NULL) {
                queue[0] = '\0';
                continue;
            }
            memmove(queue, remainder, strlen(remainder) + 1u);
            continue;
        }
        if (strcmp(component, "..") == 0) {
            int parent = tc_fd_openat(current, "..", O_RDONLY | O_DIRECTORY |
                                                 O_CLOEXEC | O_NOFOLLOW);
            if (parent < 0) {
                result = resolve_error(errno);
                goto done;
            }
            if (boundary_fd >= 0 && !dir_within(parent, boundary_fd)) {
                (void)close(parent);
                result = TC_RESOLVE_USAGE;
                goto done;
            }
            (void)close(current);
            current = parent;
        } else if (fstatat(current, component, &st, AT_SYMLINK_NOFOLLOW) != 0) {
            if (missing_errno(errno) &&
                !(boundary_fd < 0 && errno == ENOTDIR)) {
                *out_missing = 1;
                result = TC_RESOLVE_MISSING;
                goto done;
            }
            result = resolve_error(errno);
            goto done;
        } else if (S_ISLNK(st.st_mode)) {
            char target[PATH_MAX + 1u];
            ssize_t length = readlinkat(current, component, target,
                                        sizeof(target) - 1u);
            char *joined;
            if (length < 0) {
                result = resolve_error(errno);
                goto done;
            }
            target[length] = '\0';
            if (++links > 40u) {
                result = TC_RESOLVE_INVALID;
                goto done;
            }
            if (target[0] == '/') {
                if (boundary_fd >= 0) {
                    result = TC_RESOLVE_USAGE;
                    goto done;
                }
                (void)close(current);
                current = tc_fd_open("/", O_RDONLY | O_DIRECTORY | O_CLOEXEC |
                                         O_NOFOLLOW);
                if (current < 0) {
                    result = resolve_error(errno);
                    goto done;
                }
                {
                    char *absolute = prepend_components(target + 1, remainder);
                    if (absolute == NULL) {
                        result = TC_RESOLVE_OOM;
                        goto done;
                    }
                    free(queue);
                    queue = absolute;
                }
                continue;
            }
            joined = prepend_components(target, remainder);
            if (joined == NULL) {
                result = TC_RESOLVE_OOM;
                goto done;
            }
            free(queue);
            queue = joined;
            continue;
        } else if (remainder[0] != '\0') {
            int child = tc_fd_openat(current, component,
                               O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
            if (child < 0) {
                result = resolve_error(errno);
                goto done;
            }
            if (boundary_fd >= 0 && !dir_within(child, boundary_fd)) {
                (void)close(child);
                result = TC_RESOLVE_USAGE;
                goto done;
            }
            (void)close(current);
            current = child;
        } else {
            int fd = tc_fd_openat(current, component,
                            O_RDONLY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
            if (fd < 0) {
                if (errno == ELOOP) {
                    result = TC_RESOLVE_IO;
                } else if (missing_errno(errno) &&
                           !(boundary_fd < 0 && errno == ENOTDIR)) {
                    *out_missing = 1;
                    result = TC_RESOLVE_MISSING;
                } else {
                    result = resolve_error(errno);
                }
                goto done;
            }
            if (fstat(fd, &st) != 0) {
                int error_number = errno;
                (void)close(fd);
                result = resolve_error(error_number);
                goto done;
            }
            *out_fd = fd;
            result = TC_RESOLVE_FOUND;
            goto done;
        }
        if (slash == NULL) {
            queue[0] = '\0';
        } else {
            memmove(queue, remainder, strlen(remainder) + 1u);
        }
    }
    {
        struct stat st;
        if (fstat(current, &st) != 0) {
            result = resolve_error(errno);
        } else {
            *out_fd = current;
            current = -1;
            result = TC_RESOLVE_FOUND;
        }
    }

done:
    if (current >= 0) {
        (void)close(current);
    }
    free(queue);
    return result;
}

TcResolveStatus resolve_beneath(int anchor_fd, int boundary_fd,
                                       const char *path, int *out_fd,
                                       int *out_missing) {
    return resolve_path(anchor_fd, boundary_fd, path, out_fd, out_missing);
}

TcTestResolveStatus tc_test_runner_resolve_beneath(int anchor_fd,
                                                   int boundary_fd,
                                                   const char *path,
                                                   int *out_fd,
                                                   int *out_missing) {
    return resolve_path(anchor_fd, boundary_fd, path, out_fd, out_missing);
}

char *tc_test_runner_fd_path(int fd, struct stat *expected) {
    return fd_path(fd, expected);
}

int runner_fail(TcTestRunner *runner, TcImplError error,
                       const char *detail) {
    if (runner->error == TC_IMPL_OK) {
        runner->error = error;
        if (detail != NULL) {
            (void)snprintf(runner->detail, sizeof(runner->detail), "%s",
                           detail);
        }
    }
    return 0;
}

int add_identity(TcTestRunner *runner, const struct stat *st) {
    TcIdentity *fresh;
    size_t i;
    for (i = 0u; i < runner->nidentities; i++) {
        if (tc_test_same_identity(&runner->identities[i].stat, st)) {
            return 1;
        }
    }
    fresh = (TcIdentity *)realloc(
        runner->identities, (runner->nidentities + 1u) * sizeof(*fresh));
    if (fresh == NULL) {
        return runner_fail(runner, TC_IMPL_OOM, "out of memory");
    }
    runner->identities = fresh;
    fresh[runner->nidentities].stat = *st;
    fresh[runner->nidentities].valid = 1;
    runner->nidentities++;
    return 1;
}

static int identity_index(const TcTestRunner *runner, const struct stat *st) {
    size_t i;
    for (i = 0u; i < runner->nidentities; i++) {
        if (tc_test_same_identity(&runner->identities[i].stat, st)) {
            return (int)i;
        }
    }
    return -1;
}

int check_output_aliases(TcTestRunner *runner) {
    struct stat input;
    struct stat output0;
    struct stat output1;
    int valid_input;
    int valid0;
    int valid1;
    valid_input = runner->stdio_identity[STDIN_FILENO].valid;
    input = runner->stdio_identity[STDIN_FILENO].stat;
    valid0 = runner->stdio_identity[STDOUT_FILENO].valid;
    output0 = runner->stdio_identity[STDOUT_FILENO].stat;
    valid1 = runner->stdio_identity[STDERR_FILENO].valid;
    output1 = runner->stdio_identity[STDERR_FILENO].stat;
    if (valid_input && valid1 && tc_test_same_identity(&input, &output1) &&
        !(isatty(STDIN_FILENO) && isatty(STDERR_FILENO))) {
        runner->error = TC_IMPL_USAGE;
        runner->detail[0] = '\0';
        runner->stderr_alias = 1;
        return 0;
    }
    if (valid0 && identity_index(runner, &output0) >= 0) {
        runner->error = TC_IMPL_USAGE;
        runner->detail[0] = '\0';
        runner->stderr_alias = 1;
        return 0;
    }
    if (valid1 && identity_index(runner, &output1) >= 0) {
        runner->error = TC_IMPL_USAGE;
        runner->detail[0] = '\0';
        runner->stderr_alias = 1;
        return 0;
    }
    return 1;
}

int refresh_stdio_identity(TcTestRunner *runner) {
    int fd;
    for (fd = 0; fd < 3; fd++) {
        struct stat st;
        if (fstat(fd, &st) != 0) {
            return runner_fail(runner, TC_IMPL_IO,
                               "cannot inspect standard descriptor");
        }
        runner->stdio_identity[fd].stat = st;
        runner->stdio_identity[fd].valid = 1;
    }
    return check_output_aliases(runner);
}

static int discover_project(TcTestRunner *runner) {
    int current = tc_fd_open(".", O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    if (current < 0) {
        return runner_fail(runner, errno == ENOMEM ? TC_IMPL_OOM
                                                   : TC_IMPL_IO,
                           "cannot bind current directory");
    }
    for (;;) {
        struct stat root_stat;
        struct stat entry;
        struct stat manifest_stat;
        char *root = fd_path(current, &root_stat);
        TcProjectError error;
        int found;
        if (root == NULL) {
            (void)close(current);
            return runner_fail(runner, TC_IMPL_IO,
                               "cannot determine project directory");
        }
        found = fstatat(current, "tc.project", &entry,
                       AT_SYMLINK_NOFOLLOW) == 0;
        if (!found && !missing_errno(errno)) {
            int error_number = errno;
            free(root);
            (void)close(current);
            return runner_fail(runner, error_number == ENOMEM ? TC_IMPL_OOM
                                                              : TC_IMPL_IO,
                               "cannot search for tc.project");
        }
        if (found) {
            int manifest_fd = tc_fd_openat(current, "tc.project",
                                     O_RDONLY | O_NONBLOCK | O_CLOEXEC);
            int ok;
            if (manifest_fd < 0) {
                int error_number = errno;
                free(root);
                (void)close(current);
                return runner_fail(runner, error_number == ENOMEM ? TC_IMPL_OOM
                                                                  : TC_IMPL_IO,
                                   "cannot open tc.project");
            }
            ok = tc_project_manifest_load_fd(manifest_fd, root,
                                             &runner->manifest, &error);
            if (fstat(manifest_fd, &manifest_stat) != 0) {
                ok = 0;
                error.impl = TC_IMPL_IO;
                error.message = "cannot inspect tc.project";
            }
            if (close(manifest_fd) != 0 && ok) {
                ok = 0;
                error.impl = TC_IMPL_IO;
                error.message = "cannot close tc.project";
            }
            free(root);
            if (!ok) {
                (void)close(current);
                return runner_fail(runner, error.impl, error.message);
            }
            runner->root_fd = current;
            if (!add_identity(runner, &root_stat) ||
                !add_identity(runner, &manifest_stat)) {
                return 0;
            }
            return 1;
        }
        free(root);
        {
            int parent = tc_fd_openat(current, "..",
                                O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
            if (parent < 0) {
                int error_number = errno;
                (void)close(current);
                return runner_fail(runner, error_number == ENOMEM ? TC_IMPL_OOM
                                                                  : TC_IMPL_IO,
                                   "cannot search parent directory");
            }
            if (fstat(parent, &entry) != 0) {
                int error_number = errno;
                (void)close(parent);
                (void)close(current);
                return runner_fail(runner,
                                   error_number == ENOMEM ? TC_IMPL_OOM
                                                          : TC_IMPL_IO,
                                   "cannot inspect parent directory");
            }
            if (tc_test_same_identity(&root_stat, &entry)) {
                (void)close(parent);
                (void)close(current);
                return runner_fail(runner, TC_IMPL_USAGE,
                                   "project test requires tc.project");
            }
            (void)close(current);
            current = parent;
        }
    }
}

static int bind_root(TcTestRunner *runner, const char *include,
                        char **out_path, int *out_fd) {
    int fd = -1;
    int missing = 0;
    TcResolveStatus status = resolve_path(runner->root_fd, -1, include,
                                          &fd, &missing);
    *out_path = NULL;
    *out_fd = -1;
    if (status == TC_RESOLVE_OOM) {
        return runner_fail(runner, TC_IMPL_OOM, "out of memory");
    }
    if (status == TC_RESOLVE_USAGE || status == TC_RESOLVE_INVALID) {
        return runner_fail(runner, TC_IMPL_USAGE, "invalid include path");
    }
    if (status == TC_RESOLVE_IO) {
        return runner_fail(runner, TC_IMPL_IO, "cannot resolve include path");
    }
    if (status == TC_RESOLVE_MISSING) {
        char *lexical = tc_path_join(runner->manifest->root, include);
        TcImplError impl;
        int absent = 0;
        if (lexical == NULL) {
            return runner_fail(runner, TC_IMPL_OOM, "out of memory");
        }
        impl = tc_path_resolve(lexical, 1, out_path, &absent);
        free(lexical);
        if (impl != TC_IMPL_OK || !absent) {
            return runner_fail(runner, impl == TC_IMPL_OOM ? TC_IMPL_OOM
                                                          : TC_IMPL_USAGE,
                               impl == TC_IMPL_OOM ? "out of memory"
                                                   : "invalid include path");
        }
        return 1;
    }
    {
        struct stat st;
        if (fstat(fd, &st) != 0) {
            (void)close(fd);
            return runner_fail(runner, TC_IMPL_IO, "cannot inspect include root");
        }
        if (!S_ISDIR(st.st_mode)) {
            (void)close(fd);
            return runner_fail(runner, TC_IMPL_USAGE,
                               "include root is not a directory");
        }
        *out_path = fd_path(fd, &st);
        if (*out_path == NULL) {
            (void)close(fd);
            return runner_fail(runner, TC_IMPL_IO,
                               "cannot determine include root path");
        }
    }
    *out_fd = fd;
    return 1;
}

static int bind_implicit_source(TcTestRunner *runner) {
    if (bind_root(runner, "src", &runner->implicit_source,
                  &runner->implicit_source_fd)) {
        return 1;
    }
    if (runner->error == TC_IMPL_OOM) {
        return 0;
    }
    runner->implicit_source_error = runner->error;
    runner->error = TC_IMPL_OK;
    runner->detail[0] = '\0';
    return 1;
}

static int bind_stdlib(TcTestRunner *runner) {
    char *executable = NULL;
    char *directory = NULL;
    char *root = NULL;
    TcImplError impl = tc_path_executable(&executable);
    if (impl != TC_IMPL_OK) {
        if (impl == TC_IMPL_OOM) {
            return runner_fail(runner, TC_IMPL_OOM, "out of memory");
        }
        return 1;
    }
    impl = tc_path_directory(executable, &directory);
    free(executable);
    if (impl != TC_IMPL_OK) {
        return runner_fail(runner, impl == TC_IMPL_OOM ? TC_IMPL_OOM
                                                        : TC_IMPL_IO,
                           impl == TC_IMPL_OOM ? "out of memory"
                                               : "cannot locate stdlib");
    }
    root = tc_path_join(directory, "resources/stdlib");
    free(directory);
    if (root == NULL) {
        return runner_fail(runner, TC_IMPL_OOM, "out of memory");
    }
    if (!bind_root(runner, root, &runner->stdlib_root, &runner->stdlib_fd)) {
        free(root);
        return 0;
    }
    free(root);
    return 1;
}

static int prepare_runner(TcTestRunner *runner, const char *const *filters,
                          size_t nfilters, uint64_t timeout_seconds,
                          const char *timeout_text) {
    size_t i;
    int found;
    struct stat st;
    runner->filters = filters;
    runner->nfilters = nfilters;
    runner->timeout_seconds = timeout_seconds;
    runner->timeout_text = timeout_text;
    if (!discover_project(runner)) {
        return 0;
    }
    found = fstatat(runner->root_fd, "tests", &st, AT_SYMLINK_NOFOLLOW) == 0;
    if (found) {
        if (!S_ISDIR(st.st_mode)) {
            return runner_fail(runner, TC_IMPL_USAGE,
                               "tests must be a real directory");
        }
    } else if (!missing_errno(errno)) {
        return runner_fail(runner, errno == ENOMEM ? TC_IMPL_OOM
                                                   : TC_IMPL_IO,
                           "cannot inspect tests directory");
    }
    if (found) {
        struct stat opened;
        runner->tests_fd = tc_fd_openat(runner->root_fd, "tests",
                                  O_RDONLY | O_DIRECTORY | O_NONBLOCK |
                                      O_CLOEXEC | O_NOFOLLOW);
        if (runner->tests_fd < 0) {
            return runner_fail(runner, errno == ENOMEM ? TC_IMPL_OOM
                                                       : TC_IMPL_IO,
                               "cannot open tests directory");
        }
        if (fstat(runner->tests_fd, &opened) != 0 ||
            !tc_test_same_identity(&st, &opened) ||
            !add_identity(runner, &opened)) {
            return runner_fail(runner, TC_IMPL_IO,
                               "cannot inspect tests directory");
        }
    } else {
        runner->tests_fd = -1;
        if (nfilters != 0u) {
            return runner_fail(runner, TC_IMPL_USAGE,
                               "unknown test name");
        }
    }
    if (tc_path_context_create(runner->manifest->root, &runner->paths) !=
        TC_IMPL_OK) {
        return runner_fail(runner, TC_IMPL_OOM, "out of memory");
    }
    if (!tc_driver_select_profile(runner->manifest->profile, &runner->profile)) {
        return runner_fail(runner, TC_IMPL_USAGE,
                           "project profile is not executable");
    }
    {
        const char **names = NULL;
        size_t nnames = 0u;
        TcImplError impl = tc_condition_set_merge(
            &runner->condition_arena,
            (const char *const *)runner->manifest->conditions,
            runner->manifest->nconditions, runner->conditions_input,
            runner->nconditions_input, &names, &nnames);
        if (impl != TC_IMPL_OK) {
            return runner_fail(runner, impl,
                               impl == TC_IMPL_USAGE
                                   ? "invalid condition name set"
                                   : "out of memory");
        }
        runner->conditions.names = names;
        runner->conditions.nnames = nnames;
        runner->conditions.word_size = runner->profile.addr_width;
        runner->conditions.mode = TC_COND_VM;
        runner->conditions.target = TC_COND_TARGET_NONE;
        runner->conditions.platform = TC_COND_PLATFORM_NONE;
        runner->conditions.checked = runner->profile.checked_build;
    }
    if (runner->manifest->nsource_roots + runner->manifest->ninclude_roots +
            1u > TC_PROJECT_MAX_ROOTS) {
        return runner_fail(runner, TC_IMPL_USAGE, "too many roots");
    }
    runner->sources = (char **)calloc(
        runner->manifest->nsource_roots == 0u
            ? 1u : runner->manifest->nsource_roots,
        sizeof(*runner->sources));
    runner->source_fds = (int *)malloc(
        (runner->manifest->nsource_roots == 0u
             ? 1u : runner->manifest->nsource_roots) * sizeof(int));
    runner->includes = (char **)calloc(
        runner->manifest->ninclude_roots == 0u
            ? 1u : runner->manifest->ninclude_roots,
        sizeof(*runner->includes));
    runner->include_fds = (int *)malloc(
        (runner->manifest->ninclude_roots == 0u
             ? 1u : runner->manifest->ninclude_roots) * sizeof(int));
    if (runner->sources == NULL || runner->source_fds == NULL ||
        runner->includes == NULL || runner->include_fds == NULL) {
        return runner_fail(runner, TC_IMPL_OOM, "out of memory");
    }
    for (i = 0u; i < runner->manifest->nsource_roots; i++) {
        if (!bind_root(runner, runner->manifest->sources[i],
                       &runner->sources[runner->nsources],
                       &runner->source_fds[runner->nsources])) {
            return 0;
        }
        runner->nsources++;
    }
    for (i = 0u; i < runner->manifest->ninclude_roots; i++) {
        if (!bind_root(runner, runner->manifest->includes[i],
                          &runner->includes[runner->nincludes],
                          &runner->include_fds[runner->nincludes])) {
            return 0;
        }
        runner->nincludes++;
    }
    if (runner->manifest->version == 1 && !bind_implicit_source(runner)) {
        return 0;
    }
    if (!bind_stdlib(runner)) {
        return 0;
    }
    {
        int discovered = 1;
        if (runner->tests_fd >= 0) {
            discovered = discover_tests(runner);
        }
        if (!preflight_output_aliases(runner)) {
            return 0;
        }
        return discovered && check_output_aliases(runner);
    }
}

static int execute_test(TcTestRunner *runner, TcTestCase *test,
                        size_t *passed, size_t *failed_count) {
    TcSnapshot snapshots[4];
    int present[4] = {0, 0, 0, 0};
    TcSnapshot main_snapshot;
    TcCapture capture;
    unsigned expected_exit = 0u;
    int has_expected_trap = 0;
    char expected_trap[TC_TEST_MAX_TEXT + 1u];
    char **include_paths = NULL;
    int *include_fds = NULL;
    size_t ninclude_roots = 0u;
    char **source_paths = NULL;
    int *source_fds = NULL;
    size_t nsource_roots = 0u;
    int test_dir_fd = -1;
    int main_fd = -1;
    int parent_fd = -1;
    int stdout_pipe[2] = {-1, -1};
    int stderr_pipe[2] = {-1, -1};
    int result_pipe[2] = {-1, -1};
    pid_t pid = -1;
    int timed_out = 0;
    int worker_internal = 0;
    int worker_io = 0;
    int protocol_ok = 0;
    int worker_status = 0;
    int worker_reaped = 0;
    struct sigaction child_action;
    struct sigaction previous_child_action;
    int child_action_set = 0;
    TcWorkerResult result;
    uint64_t started = 0u;
    uint64_t deadline = UINT64_MAX;
    const char *reason = NULL;
    char worker_detail[sizeof(runner->detail)];
    char *timeout_reason = NULL;
    int compile_error = 0;
    int test_failed = 0;
    int i;
    memset(snapshots, 0, sizeof(snapshots));
    for (i = 0; i < 4; i++) {
        snapshots[i].fd = -1;
    }
    memset(&main_snapshot, 0, sizeof(main_snapshot));
    main_snapshot.fd = -1;
    memset(&capture, 0, sizeof(capture));
    capture.expected_fd = -1;
    capture.actual_fd = -1;
    memset(&result, 0, sizeof(result));
    worker_detail[0] = '\0';
    expected_trap[0] = '\0';
    if (!reopen_test(runner, test, &test_dir_fd, &main_fd, &parent_fd) ||
        !load_sidecars(runner, test, test_dir_fd, snapshots, present,
                       &expected_exit, &has_expected_trap, expected_trap,
                       sizeof(expected_trap)) ||
        !verify_sidecars(runner, test, test_dir_fd)) {
        goto cleanup;
    }
    if (!snapshot_from_fd(&main_snapshot, main_fd, TC_TEST_MAX_MAIN,
                          TC_IMPL_INTERNAL, runner)) {
        goto cleanup;
    }
    if (main_snapshot.size != test->main_size ||
        main_snapshot.hash != test->main_hash ||
        !same_file_generation(main_snapshot.generation, test->main_generation)) {
        runner_fail(runner, TC_IMPL_INTERNAL, "main.tc snapshot changed");
        goto cleanup;
    }
    if (!make_capture(&capture, snapshots[0].fd, runner) ||
        pipe(stdout_pipe) != 0 || pipe(stderr_pipe) != 0 ||
        pipe(result_pipe) != 0) {
        if (runner->error == TC_IMPL_OK) {
            runner_fail(runner, errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO,
                        "cannot create worker pipes");
        }
        goto cleanup;
    }
    ninclude_roots = runner->nincludes + 1u;
    include_paths = (char **)calloc(ninclude_roots, sizeof(*include_paths));
    include_fds = (int *)calloc(ninclude_roots, sizeof(*include_fds));
    if (include_paths == NULL || include_fds == NULL) {
        runner_fail(runner, TC_IMPL_OOM, "out of memory");
        goto cleanup;
    }
    {
        struct stat test_dir_stat;
        include_paths[0] = fd_path(test_dir_fd, &test_dir_stat);
        if (include_paths[0] == NULL) {
            runner_fail(runner, TC_IMPL_IO,
                        "cannot determine test include root");
            goto cleanup;
        }
        include_fds[0] = test_dir_fd;
        for (i = 0; (size_t)i < runner->nincludes; i++) {
            include_paths[(size_t)i + 1u] = runner->includes[i];
            include_fds[(size_t)i + 1u] = runner->include_fds[i];
        }
    }
    nsource_roots = runner->nsources + 1u;
    source_paths = (char **)calloc(nsource_roots, sizeof(*source_paths));
    source_fds = (int *)calloc(nsource_roots, sizeof(*source_fds));
    if (source_paths == NULL || source_fds == NULL) {
        runner_fail(runner, TC_IMPL_OOM, "out of memory");
        goto cleanup;
    }
    for (i = 0; (size_t)i < runner->nsources; i++) {
        source_paths[i] = runner->sources[i];
        source_fds[i] = runner->source_fds[i];
    }
    source_paths[runner->nsources] = include_paths[0];
    source_fds[runner->nsources] = test_dir_fd;
    if (runner->timeout_seconds != 0u) {
        started = monotonic_ns();
        if (started == 0u) {
            runner_fail(runner, TC_IMPL_IO, "cannot read monotonic clock");
            goto cleanup;
        }
        deadline = started > UINT64_MAX - deadline_delta(runner->timeout_seconds)
                       ? UINT64_MAX
                       : started + deadline_delta(runner->timeout_seconds);
    }
    memset(&child_action, 0, sizeof(child_action));
    child_action.sa_handler = SIG_DFL;
    (void)sigemptyset(&child_action.sa_mask);
    if (sigaction(SIGCHLD, &child_action, &previous_child_action) != 0) {
        runner_fail(runner, TC_IMPL_IO, "cannot configure worker reaping");
        goto cleanup;
    }
    child_action_set = 1;
    /* An ignored SIGCHLD disposition must stay displaced until waitpid. */
    pid = fork();
    if (pid < 0) {
        runner_fail(runner, errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO,
                    "cannot fork test worker");
        goto cleanup;
    }
    if (pid == 0) {
        child_action_set = 0;
        (void)close(stdout_pipe[0]);
        (void)close(stderr_pipe[0]);
        (void)close(result_pipe[0]);
        worker_main(runner, test, main_snapshot.fd, parent_fd, test_dir_fd,
                    snapshots[1].fd, stdout_pipe[1], stderr_pipe[1],
                    result_pipe[1], (const char *const *)include_paths,
                    include_fds, ninclude_roots,
                    (const char *const *)source_paths, source_fds,
                    nsource_roots, runner->implicit_source,
                     runner->implicit_source_fd,
                     runner->implicit_source_error, runner->stdlib_root,
                    runner->stdlib_fd);
    }
    (void)close(stdout_pipe[1]);
    stdout_pipe[1] = -1;
    (void)close(stderr_pipe[1]);
    stderr_pipe[1] = -1;
    (void)close(result_pipe[1]);
    result_pipe[1] = -1;
    {
        struct pollfd fds[2];
        int stdout_open = 1;
        int stderr_open = 1;
        int reaped = 0;
        fds[0].fd = stdout_pipe[0];
        fds[0].events = POLLIN;
        fds[0].revents = 0;
        fds[1].fd = stderr_pipe[0];
        fds[1].events = POLLIN;
        fds[1].revents = 0;
        while (stdout_open || stderr_open || !reaped) {
            int wait_status = 0;
            int poll_timeout = -1;
            int polled;
            pid_t waited;
            if (!reaped) {
                waited = waitpid(pid, &wait_status, WNOHANG);
                if (waited == pid) {
                    reaped = 1;
                    worker_reaped = 1;
                    worker_status = wait_status;
                } else if (waited < 0 && errno != EINTR) {
                    runner_fail(runner, TC_IMPL_INTERNAL,
                                "cannot reap test worker");
                    goto cleanup;
                }
            }
            if (!reaped && runner->timeout_seconds != 0u) {
                uint64_t now = monotonic_ns();
                if (now == 0u) {
                    runner_fail(runner, TC_IMPL_IO,
                                "cannot read monotonic clock");
                    goto cleanup;
                }
                if (deadline != UINT64_MAX &&
                    (now >= deadline || now - started >=
                        deadline_delta(runner->timeout_seconds))) {
                    if (kill(pid, SIGKILL) != 0 && errno != ESRCH) {
                        runner_fail(runner, TC_IMPL_INTERNAL,
                                    "cannot kill timed out worker");
                        goto cleanup;
                    }
                    timed_out = 1;
                }
            }
            if (stdout_open || stderr_open) {
                fds[0].fd = stdout_open ? stdout_pipe[0] : -1;
                fds[1].fd = stderr_open ? stderr_pipe[0] : -1;
                if (!reaped && runner->timeout_seconds != 0u &&
                    !timed_out && deadline != UINT64_MAX) {
                    uint64_t now = monotonic_ns();
                    uint64_t remaining;
                    uint64_t delta;
                    if (now == 0u) {
                        runner_fail(runner, TC_IMPL_IO,
                                    "cannot read monotonic clock");
                        goto cleanup;
                    }
                    delta = deadline_delta(runner->timeout_seconds);
                    if (now < started || delta == UINT64_MAX ||
                        now - started >= delta) {
                        remaining = 0u;
                    } else {
                        remaining = delta - (now - started);
                    }
                    poll_timeout = remaining > 100u
                                       ? 100 : (int)remaining;
                } else if (timed_out) {
                    poll_timeout = 100;
                }
                if (!stdout_open && !stderr_open && !reaped && poll_timeout < 0) {
                    poll_timeout = 10;
                }
                polled = poll(fds, 2, poll_timeout);
                if (polled < 0) {
                    if (errno == EINTR) {
                        continue;
                    }
                    runner_fail(runner, TC_IMPL_IO, "cannot poll worker pipes");
                    goto cleanup;
                }
                if (fds[0].revents != 0) {
                    unsigned char buffer[TC_TEST_IO_CHUNK];
                    ssize_t got = read(stdout_pipe[0], buffer,
                                       sizeof(buffer));
                    if (got > 0) {
                        if (!timed_out &&
                            !capture_stdout(&capture, buffer, (size_t)got)) {
                            runner_fail(runner, TC_IMPL_IO,
                                        "cannot capture worker stdout");
                            goto cleanup;
                        }
                    } else if (got == 0) {
                        stdout_open = 0;
                    } else if (errno != EINTR && errno != EAGAIN) {
                        runner_fail(runner, TC_IMPL_IO,
                                    "cannot read worker stdout");
                        goto cleanup;
                    }
                }
                if (fds[1].revents != 0) {
                    unsigned char buffer[TC_TEST_IO_CHUNK];
                    ssize_t got = read(stderr_pipe[0], buffer,
                                       sizeof(buffer));
                    if (got > 0) {
                        capture_stderr(&capture, buffer, (size_t)got);
                    } else if (got == 0) {
                        stderr_open = 0;
                    } else if (errno != EINTR && errno != EAGAIN) {
                        runner_fail(runner, TC_IMPL_IO,
                                    "cannot read worker stderr");
                        goto cleanup;
                    }
                }
            }
        }
        if (!reaped) {
            runner_fail(runner, TC_IMPL_INTERNAL, "cannot reap test worker");
            goto cleanup;
        }
        pid = -1;
    }
    if (timed_out) {
        reason = "timeout";
    } else {
        if (!read_worker_result(result_pipe[0], &result)) {
            (void)snprintf(worker_detail, sizeof(worker_detail),
                           "test worker result is incomplete or malformed "
                           "(wait status %#x)",
                           (unsigned int)worker_status);
            worker_internal = 1;
        } else if (!valid_worker_result(&result, &runner->profile)) {
            (void)snprintf(worker_detail, sizeof(worker_detail),
                           "test worker result is invalid (status %u, impl %u, "
                           "wait status %#x)",
                           (unsigned int)result.status, (unsigned int)result.impl,
                           (unsigned int)worker_status);
            worker_internal = 1;
        } else {
            protocol_ok = 1;
            if (!WIFEXITED(worker_status) || WEXITSTATUS(worker_status) != 0) {
                worker_internal = 1;
                if (WIFSIGNALED(worker_status)) {
                    (void)snprintf(worker_detail, sizeof(worker_detail),
                                   "test worker terminated by signal %d "
                                   "(wait status %#x)",
                                   WTERMSIG(worker_status),
                                   (unsigned int)worker_status);
                } else if (WIFEXITED(worker_status)) {
                    (void)snprintf(worker_detail, sizeof(worker_detail),
                                   "test worker exited with status %d "
                                   "(wait status %#x)",
                                   WEXITSTATUS(worker_status),
                                   (unsigned int)worker_status);
                } else {
                    (void)snprintf(worker_detail, sizeof(worker_detail),
                                   "test worker has invalid wait status %#x",
                                   (unsigned int)worker_status);
                }
            } else if (result.status == 3u) {
                worker_internal = 1;
                (void)snprintf(worker_detail, sizeof(worker_detail),
                               "test worker rejected a non-program root");
            } else if (result.status == 2u) {
                if (result.impl == TC_IMPL_OOM || result.impl == TC_IMPL_IO ||
                    result.impl == TC_IMPL_UNAVAILABLE) {
                    worker_io = 1;
                    runner_fail(runner, (TcImplError)result.impl,
                                "test worker environment failure");
                } else if (result.impl == TC_IMPL_INTERNAL) {
                    worker_internal = 1;
                    if (capture.stderr_size != 0u) {
                        size_t length = capture.stderr_size;
                        if (length >= sizeof(worker_detail)) {
                            length = sizeof(worker_detail) - 1u;
                        }
                        memcpy(worker_detail, capture.stderr, length);
                        worker_detail[length] = '\0';
                        while (length != 0u &&
                               (worker_detail[length - 1u] == '\n' ||
                                worker_detail[length - 1u] == '\r')) {
                            worker_detail[--length] = '\0';
                        }
                    }
                    if (worker_detail[0] == '\0') {
                        (void)snprintf(worker_detail, sizeof(worker_detail),
                                       "test worker failed internally (impl %u)",
                                       (unsigned int)result.impl);
                    }
                } else {
                    worker_internal = 1;
                    (void)snprintf(worker_detail, sizeof(worker_detail),
                                   "test worker result is invalid (status %u, "
                                   "impl %u, wait status %#x)",
                                   (unsigned int)result.status,
                                   (unsigned int)result.impl,
                                   (unsigned int)worker_status);
                }
            }
        }
        if (capture.expected_size != capture.actual_size &&
            !capture.has_difference) {
            capture.first_difference = capture.expected_size < capture.actual_size
                                           ? capture.expected_size
                                           : capture.actual_size;
            capture.has_difference = 1;
            capture.eof_difference = 1;
        }
    }
    if (worker_internal) {
        runner_fail(runner, TC_IMPL_INTERNAL,
                    worker_detail[0] != '\0' ? worker_detail
                                             : "test worker failed internally");
        goto cleanup;
    }
    if (worker_io) {
        goto cleanup;
    }
    if (timed_out) {
        test_failed = 1;
        if (runner->timeout_text != NULL) {
            size_t length = strlen(runner->timeout_text);
            if (length > SIZE_MAX - sizeof("timeout after s")) {
                runner_fail(runner, TC_IMPL_INTERNAL,
                            "timeout reason exceeds supported size");
                goto cleanup;
            }
            timeout_reason = (char *)malloc(length + sizeof("timeout after s"));
            if (timeout_reason == NULL) {
                runner_fail(runner, TC_IMPL_OOM, "out of memory");
                goto cleanup;
            }
            (void)snprintf(timeout_reason, length + sizeof("timeout after s"),
                           "timeout after %ss", runner->timeout_text);
            reason = timeout_reason;
        }
    } else if (protocol_ok && result.status == 1u) {
        compile_error = 1;
        test_failed = 1;
        reason = "compile error";
    } else if (protocol_ok &&
               ((has_expected_trap ? strcmp(expected_trap,
                                             trap_symbol(result.trap))
                                   : result.trap != 0u) != 0)) {
        (void)snprintf(runner->detail, sizeof(runner->detail),
                       "trap expected %s, got %s",
                       has_expected_trap ? expected_trap : "none",
                       trap_symbol(result.trap));
        reason = runner->detail;
        test_failed = 1;
    } else if (protocol_ok && result.exit_status != expected_exit) {
        (void)snprintf(runner->detail, sizeof(runner->detail),
                       "exit expected %u, got %u", expected_exit,
                       result.exit_status);
        reason = runner->detail;
        test_failed = 1;
    } else if (capture.has_difference) {
        reason = "stdout mismatch";
        test_failed = 1;
    }
    if (test_failed) {
        if (!report_write(runner, "FAIL %s: %s\n", test->logical, reason)) {
            runner_fail(runner, TC_IMPL_IO, "cannot write test report");
            goto cleanup;
        }
        if (!print_failure_detail(runner, test, reason, compile_error,
                                  timed_out, protocol_ok && !timed_out,
                                  expected_exit, has_expected_trap,
                                  expected_trap, &result, &capture)) {
            runner_fail(runner, TC_IMPL_IO, "cannot write failure detail");
            goto cleanup;
        }
        (*failed_count)++;
    } else {
        if (!report_write(runner, "ok   %s\n", test->logical)) {
            runner_fail(runner, TC_IMPL_IO, "cannot write test report");
            goto cleanup;
        }
        (*passed)++;
    }

cleanup:
    if (pid > 0 && !worker_reaped) {
        (void)kill(pid, SIGKILL);
        while (waitpid(pid, NULL, 0) < 0 && errno == EINTR) {
        }
    }
    if (child_action_set &&
        sigaction(SIGCHLD, &previous_child_action, NULL) != 0 &&
        runner->error == TC_IMPL_OK) {
        runner_fail(runner, TC_IMPL_IO, "cannot restore worker reaping");
    }
    for (i = 0; i < 2; i++) {
        if (stdout_pipe[i] >= 0) (void)close(stdout_pipe[i]);
        if (stderr_pipe[i] >= 0) (void)close(stderr_pipe[i]);
        if (result_pipe[i] >= 0) (void)close(result_pipe[i]);
    }
    if (main_fd >= 0) (void)close(main_fd);
    if (parent_fd >= 0) (void)close(parent_fd);
    if (test_dir_fd >= 0) (void)close(test_dir_fd);
    close_snapshot(&main_snapshot);
    for (i = 0; i < 4; i++) {
        close_snapshot(&snapshots[i]);
    }
    destroy_capture(&capture);
    if (include_paths != NULL) {
        free(include_paths[0]);
    }
    free(include_paths);
    free(include_fds);
    free(source_paths);
    free(source_fds);
    free(timeout_reason);
    return runner->error == TC_IMPL_OK;
}

static int ensure_standard_fds(TcTestRunner *runner) {
    int fd;
    for (fd = 0; fd < 3; fd++) {
        struct stat original;
        if (fstat(fd, &original) == 0) {
            runner->stdio_identity[fd].stat = original;
            runner->stdio_identity[fd].valid = 1;
            continue;
        }
        if (errno != EBADF) {
            return runner_fail(runner, TC_IMPL_IO,
                               "cannot inspect standard descriptor");
        }
        runner_fail(runner, TC_IMPL_IO,
                    "standard input/output/error was closed");
        return 0;
    }
    return 1;
}

int tc_test_runner_run(const char *const *test_names, size_t ntest_names,
                       uint64_t timeout_seconds, const char *timeout_text,
                       const char *const *conditions, size_t nconditions) {
    TcTestRunner runner;
    size_t passed = 0u;
    size_t failed = 0u;
    size_t i;
    int ok;
    (void)signal(SIGPIPE, SIG_IGN);
    memset(&runner, 0, sizeof(runner));
    runner.root_fd = -1;
    runner.tests_fd = -1;
    runner.implicit_source_fd = -1;
    runner.stdlib_fd = -1;
    runner.conditions_input = conditions;
    runner.nconditions_input = nconditions;
    tc_arena_init(&runner.condition_arena, NULL);
    ok = ensure_standard_fds(&runner);
    if (ok) {
        ok = prepare_runner(&runner, test_names, ntest_names, timeout_seconds,
                            timeout_text);
        if (!check_output_aliases(&runner)) {
            ok = 0;
        }
    }
    if (ok && runner.error == TC_IMPL_OK) {
        if (!report_write(&runner, "project \"%s\" (%s)\n",
                          runner.manifest->name, runner.manifest->profile)) {
            runner_fail(&runner, TC_IMPL_IO, "cannot write test header");
        } else if (runner.ntests == 0u) {
            if (!report_write(&runner, "0 tests\n")) {
                runner_fail(&runner, TC_IMPL_IO, "cannot write test summary");
            }
        } else {
            for (i = 0u; i < runner.ntests; i++) {
                if (!execute_test(&runner, &runner.tests[i], &passed, &failed)) {
                    break;
                }
            }
            if (runner.error == TC_IMPL_OK &&
                !report_write(&runner, "%zu passed, %zu failed\n", passed,
                              failed)) {
                runner_fail(&runner, TC_IMPL_IO, "cannot write test summary");
            }
        }
    }
    if (runner.error == TC_IMPL_OK && !check_output_aliases(&runner)) {
        ok = 0;
    }
    ok = ok && runner.error == TC_IMPL_OK;
    {
        int result = runner.error == TC_IMPL_OK
                         ? (failed == 0u ? TC_EXIT_OK : TC_EXIT_DIAGNOSTIC)
                         : tc_impl_error_exit(runner.error);
        if (!ok && !print_runner_error(&runner)) {
            result = tc_impl_error_exit(TC_IMPL_IO);
        }
        destroy_runner(&runner);
        if (fclose(stdout) != 0) {
            result = tc_impl_error_exit(TC_IMPL_IO);
        }
        if (fclose(stderr) != 0) {
            result = tc_impl_error_exit(TC_IMPL_IO);
        }
        return result;
    }
}
