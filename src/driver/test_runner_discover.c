/* TC 0.0.47 project test runner support module: test_runner_discover.c. */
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


int read_small_file(int fd, unsigned char **out, size_t *out_size,
                           uint64_t limit, TcTestRunner *runner,
                           int usage_on_limit) {
    struct stat st;
    struct stat after;
    unsigned char *bytes;
    size_t expected;
    size_t total = 0u;
    *out = NULL;
    *out_size = 0u;
    if (fstat(fd, &st) != 0) {
        return runner_fail(runner, TC_IMPL_IO, "cannot inspect input file");
    }
    if (!S_ISREG(st.st_mode) || st.st_size < 0) {
        return runner_fail(runner, TC_IMPL_IO, "input is not a regular file");
    }
    if ((uint64_t)st.st_size > limit) {
        return runner_fail(runner, usage_on_limit ? TC_IMPL_USAGE
                                                 : TC_IMPL_INTERNAL,
                           usage_on_limit ? "sidecar exceeds 4 KiB"
                                          : "source exceeds 4 MiB");
    }
    expected = (size_t)st.st_size;
    bytes = (unsigned char *)malloc(expected + 1u);
    if (bytes == NULL) {
        return runner_fail(runner, TC_IMPL_OOM, "out of memory");
    }
    while (total <= expected) {
        size_t want = total < expected ? expected - total : 1u;
        ssize_t got = read(fd, bytes + total, want);
        if (got < 0) {
            if (errno == EINTR) {
                continue;
            }
            free(bytes);
            return runner_fail(runner, TC_IMPL_IO, "cannot read input file");
        }
        if (got == 0) {
            break;
        }
        total += (size_t)got;
    }
    if (fstat(fd, &after) != 0) {
        free(bytes);
        return runner_fail(runner, TC_IMPL_IO, "cannot recheck input file");
    }
    if (total > expected || stat_changed(&st, &after, 1)) {
        free(bytes);
        return runner_fail(runner, total > expected && usage_on_limit
                                       ? TC_IMPL_USAGE : TC_IMPL_INTERNAL,
                           total > expected && usage_on_limit
                               ? "sidecar exceeds 4 KiB"
                               : "input changed while being read");
    }
    if (total != expected) {
        free(bytes);
        return runner_fail(runner, TC_IMPL_IO, "short input read");
    }
    bytes[expected] = 0u;
    *out = bytes;
    *out_size = expected;
    return 1;
}

static int detect_mode(const unsigned char *bytes, size_t size) {
    int mode = TC_ROOT_MODE_NONE;
    if (tc_module_detect_root_mode(bytes, size, &mode) != TC_IMPL_OK) {
        return TC_ROOT_MODE_NONE;
    }
    return mode;
}

static int name_selected(const TcTestRunner *runner, const char *name) {
    size_t i;
    if (runner->nfilters == 0u) {
        return 1;
    }
    for (i = 0u; i < runner->nfilters; i++) {
        if (strcmp(runner->filters[i], name) == 0) {
            return 1;
        }
    }
    return 0;
}

static int validate_one(TcTestRunner *runner, const char *name,
                        TcTestCase *test) {
    int dir_fd = -1;
    int main_fd = -1;
    int main_is_link = 0;
    int missing = 0;
    int direct_is_link = 0;
    int status;
    struct stat dir_stat;
    struct stat main_stat;
    struct stat main_entry;
    struct stat path_stat;
    unsigned char *bytes = NULL;
    size_t size = 0u;
    char *identity = NULL;
    char *canonical = NULL;
    TcResolveStatus resolved;
    memset(test, 0, sizeof(*test));
    test->name = strdup(name);
    test->logical = (char *)malloc(strlen(name) + 7u);
    if (test->name == NULL || test->logical == NULL) {
        return runner_fail(runner, TC_IMPL_OOM, "out of memory");
    }
    strcpy(test->logical, "tests/");
    strcat(test->logical, name);
    if (fstatat(runner->tests_fd, name, &dir_stat,
                AT_SYMLINK_NOFOLLOW) != 0) {
        if (missing_errno(errno)) {
            return 1;
        }
        return runner_fail(runner, errno == ENOMEM ? TC_IMPL_OOM
                                                   : TC_IMPL_IO,
                           "cannot inspect test entry");
    }
    direct_is_link = S_ISLNK(dir_stat.st_mode);
    if (!direct_is_link && !S_ISDIR(dir_stat.st_mode)) {
        return runner_fail(runner, TC_IMPL_USAGE,
                           "test entry is not a real directory");
    }
    resolved = resolve_beneath(runner->tests_fd, runner->tests_fd, name,
                               &dir_fd, &missing);
    if (resolved == TC_RESOLVE_OOM) {
        return runner_fail(runner, TC_IMPL_OOM, "out of memory");
    }
    if (resolved == TC_RESOLVE_USAGE) {
        return runner_fail(runner, TC_IMPL_USAGE,
                           "test directory escapes tests tree");
    }
    if (resolved == TC_RESOLVE_IO || resolved == TC_RESOLVE_INVALID) {
        return runner_fail(runner, TC_IMPL_IO, "cannot resolve test directory");
    }
    if (resolved == TC_RESOLVE_MISSING) {
        if (direct_is_link) {
            return runner_fail(runner, TC_IMPL_USAGE,
                               "dangling test directory");
        }
        return 1;
    }
    if (fstat(dir_fd, &dir_stat) != 0) {
        (void)close(dir_fd);
        return runner_fail(runner, TC_IMPL_IO, "cannot inspect test directory");
    }
    if (!S_ISDIR(dir_stat.st_mode)) {
        (void)close(dir_fd);
        return runner_fail(runner, TC_IMPL_USAGE,
                           "test entry is not a real directory");
    }
    if (fstatat(dir_fd, "main.tc", &main_entry, AT_SYMLINK_NOFOLLOW) == 0) {
        main_is_link = S_ISLNK(main_entry.st_mode);
    } else if (!missing_errno(errno)) {
        (void)close(dir_fd);
        return runner_fail(runner, TC_IMPL_IO, "cannot inspect main.tc");
    }
    resolved = resolve_beneath(dir_fd, dir_fd, "main.tc", &main_fd, &missing);
    if (resolved == TC_RESOLVE_OOM) {
        (void)close(dir_fd);
        return runner_fail(runner, TC_IMPL_OOM, "out of memory");
    }
    if (resolved == TC_RESOLVE_USAGE) {
        (void)close(dir_fd);
        return runner_fail(runner, TC_IMPL_USAGE,
                           "main.tc escapes its test directory");
    }
    if (resolved == TC_RESOLVE_IO || resolved == TC_RESOLVE_INVALID) {
        (void)close(dir_fd);
        return runner_fail(runner, TC_IMPL_IO, "cannot resolve main.tc");
    }
    if (resolved == TC_RESOLVE_MISSING) {
        (void)close(dir_fd);
        if (main_is_link) {
            return runner_fail(runner, TC_IMPL_IO, "cannot resolve main.tc");
        }
        return 1;
    }
    if (fstat(main_fd, &main_stat) != 0) {
        (void)close(main_fd);
        (void)close(dir_fd);
        return runner_fail(runner, TC_IMPL_IO, "cannot inspect main.tc");
    }
    if (!S_ISREG(main_stat.st_mode)) {
        (void)close(main_fd);
        (void)close(dir_fd);
        return runner_fail(runner, TC_IMPL_IO, "main.tc is not a regular file");
    }
    if (!read_small_file(main_fd, &bytes, &size, TC_TEST_MAX_MAIN, runner, 0)) {
        (void)close(main_fd);
        (void)close(dir_fd);
        return 0;
    }
    {
        int error_number = 0;
        if (lseek(main_fd, 0u, SEEK_SET) < 0) {
            error_number = errno;
        } else if (!hash_fd(main_fd, TC_TEST_MAX_MAIN, &test->main_hash,
                            &test->main_size)) {
            error_number = errno;
        }
        if (error_number != 0 || test->main_size != (uint64_t)size) {
            free(bytes);
            (void)close(main_fd);
            (void)close(dir_fd);
            return runner_fail(runner, error_number == EFBIG ? TC_IMPL_INTERNAL
                                                             : TC_IMPL_IO,
                               "cannot fingerprint main.tc");
        }
    }
    test->main_hash = hash_bytes(UINT64_C(1469598103934665603), bytes, size);
    test->main_generation = file_generation(&main_stat);
    test->mode = detect_mode(bytes, size);
    free(bytes);
    if (test->mode == 2) {
        (void)close(main_fd);
        (void)close(dir_fd);
        return runner_fail(runner, TC_IMPL_USAGE,
                           "root module must be #program");
    }
    canonical = fd_path(main_fd, &path_stat);
    if (canonical == NULL || !tc_test_same_identity(&path_stat, &main_stat)) {
        free(canonical);
        (void)close(main_fd);
        (void)close(dir_fd);
        return runner_fail(runner, TC_IMPL_IO,
                           "cannot determine main.tc referent path");
    }
    {
        int parent_fd = -1;
        int bound = tc_module_bound_parent(main_fd, canonical, &parent_fd);
        int within = bound > 0 && dir_within(parent_fd, dir_fd);
        if (parent_fd >= 0) {
            (void)close(parent_fd);
        }
        if (!within) {
            free(canonical);
            (void)close(main_fd);
            (void)close(dir_fd);
            return runner_fail(runner, bound < 0 ? TC_IMPL_OOM : TC_IMPL_IO,
                               "cannot bind main.tc referent directory");
        }
    }
    status = tc_module_bound_identity(main_fd, canonical, &identity);
    if (status <= 0) {
        free(canonical);
        (void)close(main_fd);
        (void)close(dir_fd);
        return runner_fail(runner, status < 0 ? TC_IMPL_OOM : TC_IMPL_IO,
                           "cannot bind main.tc identity");
    }
    test->canonical = canonical;
    test->identity = identity;
    test->dir_stat = dir_stat;
    test->main_stat = main_stat;
    if (!add_identity(runner, &dir_stat) || !add_identity(runner, &main_stat)) {
        (void)close(main_fd);
        (void)close(dir_fd);
        return 0;
    }
    (void)close(main_fd);
    (void)close(dir_fd);
    return 2;
}

static int compare_name_pointers(const void *a, const void *b) {
    return strcmp(*(const char *const *)a, *(const char *const *)b);
}

static int append_name(char ***names, size_t *count, size_t *capacity,
                       const char *name) {
    char *copy;
    if (*count == *capacity) {
        size_t next = *capacity == 0u ? 16u : *capacity * 2u;
        char **fresh = (char **)realloc(*names, next * sizeof(**names));
        if (fresh == NULL) {
            return 0;
        }
        *names = fresh;
        *capacity = next;
    }
    copy = strdup(name);
    if (copy == NULL) {
        return 0;
    }
    (*names)[(*count)++] = copy;
    return 1;
}

void free_names(char **names, size_t count) {
    size_t i;
    for (i = 0u; i < count; i++) {
        free(names[i]);
    }
    free(names);
}

int discover_tests(TcTestRunner *runner) {
    DIR *directory = NULL;
    struct dirent *entry;
    char **names = NULL;
    char **known_names = NULL;
    size_t count = 0u;
    size_t capacity = 0u;
    size_t known_count = 0u;
    size_t known_capacity = 0u;
    size_t i;
    int scan_fd = tc_fd_relocate(dup(runner->tests_fd));
    if (scan_fd < 0) {
        return runner_fail(runner, TC_IMPL_IO, "cannot duplicate tests fd");
    }
    directory = fdopendir(scan_fd);
    if (directory == NULL) {
        int error_number = errno;
        (void)close(scan_fd);
        return runner_fail(runner, error_number == ENOMEM ? TC_IMPL_OOM
                                                          : TC_IMPL_IO,
                           "cannot enumerate tests");
    }
    errno = 0;
    while ((entry = readdir(directory)) != NULL) {
        struct stat st;
        int known;
        if (strcmp(entry->d_name, ".") == 0 ||
            strcmp(entry->d_name, "..") == 0) {
            errno = 0;
            continue;
        }
        if (!tc_path_text_valid(entry->d_name)) {
            (void)closedir(directory);
            free_names(names, count);
            free_names(known_names, known_count);
            return runner_fail(runner, TC_IMPL_USAGE,
                               "test name is not valid UTF-8 text");
        }
        if (fstatat(runner->tests_fd, entry->d_name, &st,
                    AT_SYMLINK_NOFOLLOW) != 0) {
            int error_number = errno;
            (void)closedir(directory);
            free_names(names, count);
            free_names(known_names, known_count);
            return runner_fail(runner, error_number == ENOMEM ? TC_IMPL_OOM
                                                              : TC_IMPL_IO,
                               "cannot inspect test entry");
        }
        known = S_ISDIR(st.st_mode) || S_ISLNK(st.st_mode);
        if (known && !append_name(&known_names, &known_count, &known_capacity,
                                  entry->d_name)) {
            (void)closedir(directory);
            free_names(names, count);
            free_names(known_names, known_count);
            return runner_fail(runner, TC_IMPL_OOM, "out of memory");
        }
        if (name_selected(runner, entry->d_name) &&
            (runner->nfilters == 0u || known) &&
            !append_name(&names, &count, &capacity, entry->d_name)) {
            (void)closedir(directory);
            free_names(names, count);
            free_names(known_names, known_count);
            return runner_fail(runner, TC_IMPL_OOM, "out of memory");
        }
        errno = 0;
    }
    if (errno != 0) {
        int error_number = errno;
        (void)closedir(directory);
        free_names(names, count);
        free_names(known_names, known_count);
        return runner_fail(runner, error_number == ENOMEM ? TC_IMPL_OOM
                                                          : TC_IMPL_IO,
                           "cannot enumerate tests");
    }
    if (closedir(directory) != 0) {
        free_names(names, count);
        free_names(known_names, known_count);
        return runner_fail(runner, TC_IMPL_IO, "cannot close tests directory");
    }
    for (i = 0u; i < runner->nfilters; i++) {
        size_t j;
        int found = 0;
        if (!tc_path_text_valid(runner->filters[i])) {
            free_names(names, count);
            free_names(known_names, known_count);
            return runner_fail(runner, TC_IMPL_USAGE,
                               "test filter is not valid UTF-8 text");
        }
        for (j = 0u; j < known_count; j++) {
            if (strcmp(known_names[j], runner->filters[i]) == 0) {
                found = 1;
                break;
            }
        }
        if (!found) {
            free_names(names, count);
            free_names(known_names, known_count);
            return runner_fail(runner, TC_IMPL_USAGE, "unknown test name");
        }
    }
    free_names(known_names, known_count);
    if (count > 1u) {
        qsort(names, count, sizeof(*names), compare_name_pointers);
    }
    runner->tests = (TcTestCase *)calloc(count == 0u ? 1u : count,
                                         sizeof(*runner->tests));
    runner->selected_names = (char **)calloc(count == 0u ? 1u : count,
                                              sizeof(*runner->selected_names));
    if (runner->tests == NULL || runner->selected_names == NULL) {
        free(runner->tests);
        runner->tests = NULL;
        free_names(names, count);
        return runner_fail(runner, TC_IMPL_OOM, "out of memory");
    }
    for (i = 0u; i < count; i++) {
        runner->selected_names[runner->nselected_names] = strdup(names[i]);
        if (runner->selected_names[runner->nselected_names] == NULL) {
            size_t remaining;
            for (remaining = i; remaining < count; remaining++) {
                free(names[remaining]);
            }
            free(names);
            return runner_fail(runner, TC_IMPL_OOM, "out of memory");
        }
        runner->nselected_names++;
    }
    for (i = 0u; i < count; i++) {
        TcTestCase *current = &runner->tests[runner->ntests];
        int validated = validate_one(runner, names[i], current);
        free(names[i]);
        if (validated == 0) {
            size_t remaining;
            free(current->name);
            free(current->logical);
            free(current->canonical);
            free(current->identity);
            for (remaining = i + 1u; remaining < count; remaining++) {
                free(names[remaining]);
            }
            free(names);
            return 0;
        }
        if (validated == 2) {
            runner->ntests++;
        } else {
            free(current->name);
            free(current->logical);
        }
    }
    free(names);
    return 1;
}
