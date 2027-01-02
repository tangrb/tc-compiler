/* TC 0.0.47 project test runner support module: test_runner_fs.c. */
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



static TcImplError import_scan_parent(int fd, int search_fd, const char *name,
                                      int *out_parent_fd, TcTestRunner *runner) {
    struct stat st;
    struct stat opened_stat;
    struct stat directory_stat;
    char *directory = NULL;
    char *candidate = NULL;
    char *canonical = NULL;
    int parent_fd = -1;
    int status;
    TcImplError path_error;
    *out_parent_fd = -1;
    errno = 0;
    directory = fd_path(search_fd, &directory_stat);
    if (directory == NULL) {
        TcImplError error = errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
        (void)runner_fail(runner, error,
                          error == TC_IMPL_OOM ? "out of memory"
                                                : "cannot bind source parent");
        return error;
    }
    candidate = tc_path_join(directory, name);
    free(directory);
    if (candidate == NULL) {
        return runner_fail(runner, TC_IMPL_OOM, "out of memory");
    }
    path_error = tc_path_resolve(candidate, 0, &canonical, NULL);
    free(candidate);
    if (path_error != TC_IMPL_OK) {
        (void)runner_fail(runner, path_error,
                          path_error == TC_IMPL_OOM ? "out of memory"
                                                    : "cannot bind source parent");
        return path_error;
    }
    if (fstat(fd, &opened_stat) != 0 || stat(canonical, &st) != 0 ||
        !tc_test_same_identity(&opened_stat, &st)) {
        TcImplError error = errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
        free(canonical);
        (void)runner_fail(runner, error,
                          error == TC_IMPL_OOM ? "out of memory"
                                                : "cannot bind source parent");
        return error;
    }
    status = tc_module_bound_parent(fd, canonical, &parent_fd);
    free(canonical);
    if (status < 0) {
        TcImplError error = status == -1 ? TC_IMPL_OOM : TC_IMPL_IO;
        (void)runner_fail(runner, error,
                          error == TC_IMPL_OOM ? "out of memory"
                                                : "cannot bind source parent");
        return error;
    }
    if (status == 0) {
        (void)runner_fail(runner, TC_IMPL_INTERNAL,
                          "cannot verify source parent identity");
        return TC_IMPL_INTERNAL;
    }
    *out_parent_fd = parent_fd;
    return TC_IMPL_OK;
}

static int scan_add_module(TcTestRunner *runner, int fd, int parent_fd,
                           int search_fd, const char *named,
                           size_t test_index,
                           TcImportScan **queue, size_t *count,
                           size_t *capacity, TcImportVisit **visited,
                           size_t *nvisited, size_t *visited_capacity) {
    struct stat st;
    struct stat parent_stat;
    size_t visited_index;
    if (parent_fd < 0) {
        TcImplError parent_error = import_scan_parent(fd, search_fd, named,
                                                      &parent_fd, runner);
        if (parent_error != TC_IMPL_OK) {
            (void)close(fd);
            return 0;
        }
    }
    if (fstat(fd, &st) != 0) {
        int error_number = errno;
        (void)close(fd);
        (void)close(parent_fd);
        return runner_fail(runner, error_number == ENOMEM ? TC_IMPL_OOM
                                                           : TC_IMPL_IO,
                           "cannot inspect import candidate");
    }
    if (!add_identity(runner, &st)) {
        (void)close(fd);
        (void)close(parent_fd);
        return 0;
    }
    if (!S_ISREG(st.st_mode) || st.st_size < 0 ||
        (uint64_t)st.st_size > TC_TEST_MAX_MAIN) {
        (void)close(fd);
        (void)close(parent_fd);
        return 1;
    }
    if (fstat(parent_fd, &parent_stat) != 0) {
        int error_number = errno;
        (void)close(fd);
        (void)close(parent_fd);
        return runner_fail(runner, error_number == ENOMEM ? TC_IMPL_OOM
                                                           : TC_IMPL_IO,
                           "cannot inspect import parent");
    }
    for (visited_index = 0u; visited_index < *nvisited; visited_index++) {
        if ((*visited)[visited_index].test_index == test_index &&
            tc_test_same_identity(&(*visited)[visited_index].stat, &st) &&
            tc_test_same_identity(&(*visited)[visited_index].parent_stat,
                          &parent_stat)) {
            (void)close(fd);
            (void)close(parent_fd);
            return 1;
        }
    }
    if (*nvisited == *visited_capacity) {
        size_t next = *visited_capacity == 0u ? 16u : *visited_capacity * 2u;
        TcImportVisit *fresh = (TcImportVisit *)realloc(
            *visited, next * sizeof(*fresh));
        if (fresh == NULL) {
            (void)close(fd);
            (void)close(parent_fd);
            return runner_fail(runner, TC_IMPL_OOM, "out of memory");
        }
        *visited = fresh;
        *visited_capacity = next;
    }
    (*visited)[*nvisited].stat = st;
    (*visited)[*nvisited].parent_stat = parent_stat;
    (*visited)[*nvisited].test_index = test_index;
    (*nvisited)++;
    if (*count == *capacity) {
        size_t next = *capacity == 0u ? 16u : *capacity * 2u;
        TcImportScan *fresh = (TcImportScan *)realloc(
            *queue, next * sizeof(*fresh));
        if (fresh == NULL) {
            (void)close(fd);
            (void)close(parent_fd);
            return runner_fail(runner, TC_IMPL_OOM, "out of memory");
        }
        *queue = fresh;
        *capacity = next;
    }
    (*queue)[*count].parent_fd = parent_fd;
    (*queue)[*count].file_fd = fd;
    (*queue)[*count].test_index = test_index;
    (*count)++;
    return 1;
}

static int scan_raw_line_ends(const unsigned char *bytes, size_t size) {
    size_t start = 0u;
    size_t end = size;
    while (start < end && (bytes[start] == ' ' || bytes[start] == '\t')) {
        start++;
    }
    while (end > start && (bytes[end - 1u] == ' ' || bytes[end - 1u] == '\t')) {
        end--;
    }
    return end - start == 3u && memcmp(bytes + start, "end", 3u) == 0;
}

static int scan_source_bytes(const unsigned char *bytes, size_t size,
                             const char *path, TcTestRunner *runner,
                             int parent_fd,
                             size_t test_index,
                             int *root_fds, size_t nroot_fds,
                             const char *const *source_paths,
                             const int *source_fds, size_t nsource_fds,
                             TcImportScan **queue,
                             size_t *count, size_t *capacity,
                             TcImportVisit **visited, size_t *nvisited,
                             size_t *visited_capacity) {
    TcArena arena;
    TcConditionalResult selected;
    TcLexResult lex;
    size_t i;
    size_t offset = 0u;
    int raw_asm = 0;
    int ok = 1;
    memset(&lex, 0, sizeof(lex));
    memset(&selected, 0, sizeof(selected));
    tc_arena_init(&arena, NULL);
    if (tc_conditional_select("", bytes, size, &runner->conditions, &arena,
                              &selected) != 0) {
        ok = runner_fail(runner,
                         selected.impl == TC_IMPL_OOM ? TC_IMPL_OOM
                                                      : TC_IMPL_INTERNAL,
                         selected.impl == TC_IMPL_OOM ? "out of memory"
                                                      : "conditional scan failed");
        goto done;
    }
    if (selected.has_diag) {
        memset(selected.active + selected.diag_offset, 1,
               size - selected.diag_offset);
    }
    while (offset < size) {
        size_t chunk_start = offset;
        size_t end = offset;
        size_t chunk_end;
        size_t content_end;
        int active = 0;
        for (;;) {
            while (end < size && bytes[end] != '\n' && bytes[end] != '\r') {
                end++;
            }
            if (end < size && end > chunk_start && bytes[end - 1u] == '\\') {
                if (bytes[end] == '\r' && end + 1u < size &&
                    bytes[end + 1u] == '\n') {
                    end += 2u;
                } else {
                    end++;
                }
                continue;
            }
            break;
        }
        content_end = end;
        chunk_end = end;
        if (end < size) {
            if (bytes[end] == '\r' && end + 1u < size &&
                bytes[end + 1u] == '\n') {
                chunk_end += 2u;
            } else {
                chunk_end++;
            }
        }
        if (raw_asm) {
            if (scan_raw_line_ends(bytes + chunk_start, content_end - chunk_start)) {
                raw_asm = 0;
            }
            offset = chunk_end;
            continue;
        }
        for (i = chunk_start; i < content_end; i++) {
            if (selected.active[i]) {
                active = 1;
                break;
            }
        }
        if (!active) {
            offset = chunk_end;
            continue;
        }
        memset(&lex, 0, sizeof(lex));
        (void)tc_lex("", bytes + chunk_start, chunk_end - chunk_start,
                     &arena, &lex);
        if (lex.impl == TC_IMPL_OOM) {
            ok = runner_fail(runner, TC_IMPL_OOM, "out of memory");
            goto done;
        }
    for (i = 0u; ok && i + 1u < lex.count; i++) {
            const TcToken *keyword = tc_lex_token_at(&lex, i);
            const TcToken *name = tc_lex_token_at(&lex, i + 1u);
            const char *components[TC_FRONTEND_MAX_MODULE_COMPONENTS];
            size_t ncomponents = 0u;
            size_t token_index = i + 1u;
            int valid = 1;
            if (keyword->kind != TC_TOK_IMPORT || name->kind != TC_TOK_IDENT) {
                continue;
            }
            while (token_index < lex.count) {
                const TcToken *component = tc_lex_token_at(&lex, token_index);
                if (component->kind != TC_TOK_IDENT ||
                    ncomponents >= TC_FRONTEND_MAX_MODULE_COMPONENTS) {
                    valid = 0;
                    break;
                }
                components[ncomponents++] = component->text;
                token_index++;
                if (token_index < lex.count &&
                    tc_lex_token_at(&lex, token_index)->kind == TC_TOK_DOT) {
                    token_index++;
                    continue;
                }
                break;
            }
            if (!valid || ncomponents == 0u) {
                continue;
            }
            if (ncomponents > 1u || strcmp(components[0], "std") == 0) {
                int resolved_fd = -1;
                int resolved_parent_fd = -1;
                const char *resolved = NULL;
                const char *resolved_identity = NULL;
                const char *failed_candidate = NULL;
                const char *package_path = NULL;
                int status;
                if (ncomponents > 1u && strcmp(components[0], "std") != 0 &&
                    runner->implicit_source_error != TC_IMPL_OK) {
                    ok = runner_fail(runner, runner->implicit_source_error,
                                     "invalid implicit source root");
                    break;
                }
                status = tc_module_resolve_dotted_at_fd(
                    &arena, parent_fd, path, components, ncomponents,
                    source_paths, source_fds, nsource_fds,
                    runner->implicit_source, runner->implicit_source_fd, 1,
                    runner->stdlib_root, runner->stdlib_fd, &resolved_fd,
                    &resolved, &resolved_identity, &failed_candidate,
                    &resolved_parent_fd, &package_path);
                if (status < 0) {
                    if (status == -2 && failed_candidate != NULL) {
                        int failed_fd = tc_fd_open(
                            failed_candidate, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
                        if (failed_fd >= 0) {
                            int failed_parent_fd = -1;
                            int parent_status = tc_module_bound_parent(
                                failed_fd, failed_candidate, &failed_parent_fd);
                            if (parent_status == 1) {
                                ok = scan_add_module(
                                    runner, failed_fd, failed_parent_fd, -1, NULL,
                                    test_index,
                                    queue, count, capacity, visited, nvisited,
                                    visited_capacity);
                            } else {
                                (void)close(failed_fd);
                                if (failed_parent_fd >= 0) {
                                    (void)close(failed_parent_fd);
                                }
                                ok = runner_fail(
                                    runner, parent_status == -1 ? TC_IMPL_OOM
                                                                 : TC_IMPL_IO,
                                    parent_status == -1 ? "out of memory"
                                                         : "cannot inspect import candidate");
                            }
                        } else if (errno != ENOENT && errno != ENOTDIR) {
                            ok = runner_fail(runner, errno == ENOMEM
                                                           ? TC_IMPL_OOM
                                                           : TC_IMPL_IO,
                                             "cannot inspect import candidate");
                        }
                    } else {
                        ok = runner_fail(runner, status == -1 ? TC_IMPL_OOM
                                                               : TC_IMPL_IO,
                                         status == -1 ? "out of memory"
                                                      : "cannot resolve import");
                    }
                    if (!ok) {
                        break;
                    }
                }
                if (status == 1) {
                    ok = scan_add_module(
                        runner, resolved_fd, resolved_parent_fd, -1, NULL,
                        test_index,
                        queue, count, capacity, visited, nvisited,
                        visited_capacity);
                }
            } else {
                char *named = (char *)malloc(name->text_len + 4u);
                size_t root;
                if (named == NULL) {
                    ok = runner_fail(runner, TC_IMPL_OOM, "out of memory");
                    break;
                }
                memcpy(named, name->text, name->text_len);
                memcpy(named + name->text_len, ".tc", 4u);
                for (root = 0u; ok && root <= nroot_fds; root++) {
                    int search_fd = root == 0u ? parent_fd : root_fds[root - 1u];
                    int fd;
                    if (search_fd < 0) {
                        continue;
                    }
                    fd = tc_fd_openat(search_fd, named,
                                      O_RDONLY | O_NONBLOCK | O_CLOEXEC);
                    if (fd < 0) {
                        int error_number = errno;
                        if (error_number != ENOENT && error_number != ENOTDIR) {
                            ok = runner_fail(runner,
                                             error_number == ENOMEM
                                                 ? TC_IMPL_OOM : TC_IMPL_IO,
                                             "cannot inspect import candidate");
                            break;
                        }
                        continue;
                    }
                    ok = scan_add_module(runner, fd, -1, search_fd, named,
                                         test_index,
                                         queue, count, capacity, visited,
                                         nvisited, visited_capacity);
                    if (ok) {
                        break;
                    }
                }
                free(named);
            }
        }
        if (!lex.has_diag) {
            int candidate = 0;
            for (i = 0u; i < lex.count; i++) {
                const TcToken *token = tc_lex_token_at(&lex, i);
                if (token->kind == TC_TOK_IDENT && token->text != NULL &&
                    strcmp(token->text, "asm") == 0 && i > 0u &&
                    i + 2u < lex.count &&
                    tc_lex_token_at(&lex, i - 1u)->kind == TC_TOK_EQ &&
                    tc_lex_token_at(&lex, i + 1u)->kind == TC_TOK_DOT &&
                    tc_lex_token_at(&lex, i + 2u)->kind == TC_TOK_IDENT) {
                    candidate = 1;
                }
                if (token->kind == TC_TOK_THEN && candidate) {
                    raw_asm = 1;
                    break;
                }
            }
        }
        offset = chunk_end;
    }
done:
    tc_arena_destroy(&arena);
    return ok;
}

static int read_scan_source(int fd, unsigned char **out, size_t *out_size) {
    struct stat st;
    unsigned char *bytes;
    size_t expected;
    size_t total = 0u;
    *out = NULL;
    *out_size = 0u;
    if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode) || st.st_size < 0 ||
        (uint64_t)st.st_size > TC_TEST_MAX_MAIN) {
        return 0;
    }
    expected = (size_t)st.st_size;
    bytes = (unsigned char *)malloc(expected + 1u);
    if (bytes == NULL) {
        return -1;
    }
    while (total < expected) {
        ssize_t got = pread(fd, bytes + total, expected - total, (off_t)total);
        if (got < 0 && errno == EINTR) {
            continue;
        }
        if (got <= 0) {
            free(bytes);
            return 0;
        }
        total += (size_t)got;
    }
    bytes[expected] = 0u;
    *out = bytes;
    *out_size = expected;
    return 1;
}

int preflight_output_aliases(TcTestRunner *runner) {
    TcImportScan *queue = NULL;
    size_t count = 0u;
    size_t capacity = 0u;
    size_t cursor = 0u;
    TcImportVisit *visited = NULL;
    size_t nvisited = 0u;
    size_t visited_capacity = 0u;
    size_t i;
    int ok = 1;
    for (i = 0u; i < runner->ntests; i++) {
        int dir_fd = -1;
        int main_fd = -1;
        int missing = 0;
        TcResolveStatus status = resolve_beneath(
            runner->tests_fd, runner->tests_fd, runner->tests[i].name,
            &dir_fd, &missing);
        if (status != TC_RESOLVE_FOUND) {
            TcImplError error = status == TC_RESOLVE_OOM ? TC_IMPL_OOM
                                 : status == TC_RESOLVE_IO ? TC_IMPL_IO
                                                          : TC_IMPL_INTERNAL;
            ok = runner_fail(runner, error,
                             status == TC_RESOLVE_MISSING
                                 ? "test directory changed before preflight"
                                 : "cannot resolve test directory");
            goto done;
        }
        {
            unsigned sidecar;
            for (sidecar = 0u; sidecar < 4u; sidecar++) {
                int fd = -1;
                struct stat st;
                status = resolve_beneath(dir_fd, dir_fd,
                                         sidecar_names[sidecar], &fd, &missing);
                if (status != TC_RESOLVE_FOUND && status != TC_RESOLVE_MISSING) {
                    if (status != TC_RESOLVE_INVALID && status != TC_RESOLVE_USAGE) {
                        TcImplError error = status == TC_RESOLVE_OOM
                                                ? TC_IMPL_OOM : TC_IMPL_IO;
                        (void)close(dir_fd);
                        ok = runner_fail(runner, error,
                                         error == TC_IMPL_OOM
                                             ? "out of memory"
                                             : "cannot resolve sidecar");
                        goto done;
                    }
                    continue;
                }
                if (status == TC_RESOLVE_FOUND && fstat(fd, &st) != 0) {
                    int error_number = errno;
                    (void)close(fd);
                    (void)close(dir_fd);
                    ok = runner_fail(runner, error_number == ENOMEM
                                                   ? TC_IMPL_OOM : TC_IMPL_IO,
                                     "cannot inspect sidecar");
                    goto done;
                }
                if (status == TC_RESOLVE_FOUND) {
                    runner->tests[i].sidecar_state[sidecar] = 2;
                    runner->tests[i].sidecar_stat[sidecar] = st;
                    if (!add_identity(runner, &st)) {
                        (void)close(fd);
                        (void)close(dir_fd);
                        ok = 0;
                        goto done;
                    }
                } else {
                    runner->tests[i].sidecar_state[sidecar] = 1;
                    memset(&runner->tests[i].sidecar_stat[sidecar], 0,
                           sizeof(runner->tests[i].sidecar_stat[sidecar]));
                }
                if (fd >= 0) {
                    (void)close(fd);
                }
            }
        }
        status = resolve_beneath(dir_fd, dir_fd, "main.tc", &main_fd, &missing);
        if (status != TC_RESOLVE_FOUND && status != TC_RESOLVE_MISSING) {
            if (status != TC_RESOLVE_INVALID && status != TC_RESOLVE_USAGE) {
                TcImplError error = status == TC_RESOLVE_OOM
                                        ? TC_IMPL_OOM : TC_IMPL_IO;
                (void)close(dir_fd);
                ok = runner_fail(runner, error,
                                 error == TC_IMPL_OOM ? "out of memory"
                                                       : "cannot resolve main.tc");
                goto done;
            }
            (void)close(dir_fd);
            continue;
        }
        if (status == TC_RESOLVE_FOUND) {
            struct stat st;
            if (fstat(main_fd, &st) != 0) {
                int error_number = errno;
                (void)close(main_fd);
                (void)close(dir_fd);
                ok = runner_fail(runner, error_number == ENOMEM
                                               ? TC_IMPL_OOM : TC_IMPL_IO,
                                 "cannot inspect main.tc");
                goto done;
            }
            if (S_ISREG(st.st_mode)) {
                if (!add_identity(runner, &st)) {
                    (void)close(main_fd);
                    (void)close(dir_fd);
                    ok = 0;
                    goto done;
                }
                if (count == capacity) {
                    size_t next = capacity == 0u ? 16u : capacity * 2u;
                    TcImportScan *fresh = (TcImportScan *)realloc(
                        queue, next * sizeof(*fresh));
                    if (fresh == NULL) {
                        (void)close(main_fd);
                        (void)close(dir_fd);
                        ok = runner_fail(runner, TC_IMPL_OOM,
                                         "out of memory");
                        goto done;
                    }
                    queue = fresh;
                    capacity = next;
                }
                queue[count].file_fd = main_fd;
                queue[count].test_index = i;
                TcImplError parent_error = import_scan_parent(
                    main_fd, dir_fd, "main.tc", &queue[count].parent_fd, runner);
                if (parent_error != TC_IMPL_OK) {
                    (void)close(main_fd);
                    (void)close(dir_fd);
                    ok = 0;
                    goto done;
                }
                count++;
            } else {
                (void)close(main_fd);
            }
        }
        (void)close(dir_fd);
    }
    while (cursor < count && ok) {
        unsigned char *bytes = NULL;
        size_t size = 0u;
        size_t test_index = queue[cursor].test_index;
        int parent_fd = queue[cursor].parent_fd;
        int status = read_scan_source(queue[cursor].file_fd, &bytes, &size);
        if (status < 0) {
            ok = runner_fail(runner, TC_IMPL_OOM, "out of memory");
        } else if (status > 0) {
            int dir_fd = -1;
            int missing = 0;
            char *test_path = NULL;
            int root_fds[TC_PROJECT_MAX_ROOTS + 1u];
            const char *source_paths[TC_PROJECT_MAX_ROOTS + 1u];
            int source_fds[TC_PROJECT_MAX_ROOTS + 1u];
            size_t nroot_fds = 0u;
            size_t nsource_fds = 0u;
            /* Match the selected worker's test directory and root order. */
            TcResolveStatus resolved = resolve_beneath(
                runner->tests_fd, runner->tests_fd, runner->tests[test_index].name,
                &dir_fd, &missing);
            if (resolved != TC_RESOLVE_FOUND) {
                TcImplError error = resolved == TC_RESOLVE_OOM ? TC_IMPL_OOM
                                     : resolved == TC_RESOLVE_IO ? TC_IMPL_IO
                                                                  : TC_IMPL_INTERNAL;
                ok = runner_fail(runner, error,
                                 resolved == TC_RESOLVE_MISSING
                                     ? "test directory changed before preflight"
                                     : "cannot resolve test directory");
            } else {
                struct stat test_stat;
                test_path = fd_path(dir_fd, &test_stat);
                if (test_path == NULL) {
                    ok = runner_fail(runner, errno == ENOMEM ? TC_IMPL_OOM
                                                              : TC_IMPL_IO,
                                     "cannot determine test source root");
                } else {
                    root_fds[nroot_fds++] = dir_fd;
                    for (i = 0u; i < runner->nincludes; i++) {
                        root_fds[nroot_fds++] = runner->include_fds[i];
                    }
                    for (i = 0u; i < runner->nsources; i++) {
                        source_paths[nsource_fds] = runner->sources[i];
                        source_fds[nsource_fds] = runner->source_fds[i];
                        nsource_fds++;
                    }
                    source_paths[nsource_fds] = test_path;
                    source_fds[nsource_fds] = dir_fd;
                    nsource_fds++;
                    ok = scan_source_bytes(
                        bytes, size, "", runner, parent_fd, test_index, root_fds,
                        nroot_fds, source_paths, source_fds, nsource_fds, &queue,
                        &count, &capacity, &visited, &nvisited,
                        &visited_capacity);
                }
            }
            free(test_path);
            if (dir_fd >= 0) {
                (void)close(dir_fd);
            }
        } else {
            ok = runner_fail(runner, TC_IMPL_INTERNAL,
                             "cannot read source for alias preflight");
        }
        free(bytes);
        (void)close(queue[cursor].file_fd);
        (void)close(queue[cursor].parent_fd);
        cursor++;
    }
    if (ok) {
        runner->preflight_done = 1;
        ok = check_output_aliases(runner);
    }
done:
    while (cursor < count) {
        (void)close(queue[cursor].file_fd);
        (void)close(queue[cursor].parent_fd);
        cursor++;
    }
    free(queue);
    free(visited);
    return ok;
}

void close_snapshot(TcSnapshot *snapshot) {
    if (snapshot->fd >= 0) {
        (void)close(snapshot->fd);
    }
    snapshot->fd = -1;
}

int bind_private_snapshot(const char *path, int writer_fd,
                                 int *readonly_fd) {
    struct stat writer_stat;
    struct stat readonly_stat;
    int fd = -1;
    if (fchmod(writer_fd, S_IRUSR) != 0 ||
        fcntl(writer_fd, F_SETFD, FD_CLOEXEC) < 0 ||
        fstat(writer_fd, &writer_stat) != 0) {
        return 0;
    }
#ifdef __linux__
    char fd_link[64];
    if (unlink(path) != 0) {
        return 0;
    }
    (void)snprintf(fd_link, sizeof(fd_link), "/proc/self/fd/%d", writer_fd);
    fd = tc_fd_open(fd_link, O_RDONLY | O_CLOEXEC);
#else
    fd = tc_fd_open(path, O_RDONLY | O_CLOEXEC);
    if (fd >= 0 && unlink(path) != 0) {
        int error_number = errno;
        (void)close(fd);
        errno = error_number;
        return 0;
    }
#endif
    if (fd < 0 || fstat(fd, &readonly_stat) != 0 ||
        !tc_test_same_identity(&readonly_stat, &writer_stat) ||
        (fcntl(fd, F_GETFL) & O_ACCMODE) != O_RDONLY) {
        int error_number = errno;
        if (fd >= 0) {
            (void)close(fd);
        }
#ifndef __linux__
        (void)unlink(path);
#endif
        errno = error_number;
        return 0;
    }
    *readonly_fd = fd;
    return 1;
}

static TcImplError snapshot_limit_error(uint64_t limit) {
    return limit == TC_TEST_MAX_MAIN ? TC_IMPL_INTERNAL : TC_IMPL_USAGE;
}

static const char *snapshot_limit_message(uint64_t limit) {
    if (limit == TC_TEST_MAX_MAIN) {
        return "source exceeds 4 MiB";
    }
    if (limit == TC_TEST_MAX_STREAM_BYTES) {
        return "sidecar exceeds 64 MiB";
    }
    return "sidecar exceeds 4 KiB";
}

int snapshot_from_fd(TcSnapshot *snapshot, int source_fd,
                            uint64_t limit, TcImplError mutation_error,
                            TcTestRunner *runner) {
    char path[PATH_MAX];
    struct stat before;
    struct stat after;
    int fd = -1;
    int readonly_fd = -1;
    unsigned char buffer[TC_TEST_IO_CHUNK];
    uint64_t total = 0u;
    uint64_t hash = UINT64_C(1469598103934665603);
    memset(snapshot, 0, sizeof(*snapshot));
    snapshot->fd = -1;
    if (fstat(source_fd, &before) != 0) {
        return runner_fail(runner, TC_IMPL_IO, "cannot inspect input file");
    }
    if (!S_ISREG(before.st_mode) || before.st_size < 0) {
        return runner_fail(runner, TC_IMPL_IO, "input is not a regular file");
    }
    if (limit != UINT64_MAX && (uint64_t)before.st_size > limit) {
        return runner_fail(runner, snapshot_limit_error(limit),
                           snapshot_limit_message(limit));
    }
    if (!private_temp_path(path)) {
        return runner_fail(runner, TC_IMPL_IO,
                           "temporary directory path is too long");
    }
    fd = tc_fd_relocate(mkstemp(path));
    if (fd < 0) {
        return runner_fail(runner, errno == ENOMEM ? TC_IMPL_OOM
                                                   : TC_IMPL_IO,
                           "cannot create private snapshot");
    }
    if (!bind_private_snapshot(path, fd, &readonly_fd)) {
        int error_number = errno;
        (void)close(fd);
        return runner_fail(runner, error_number == ENOMEM ? TC_IMPL_OOM
                                                          : TC_IMPL_IO,
                           "cannot bind read-only snapshot");
    }
    for (;;) {
        size_t want = sizeof(buffer);
        ssize_t got;
        if (limit != UINT64_MAX && limit - total < want) {
            want = (size_t)(limit - total) + 1u;
        }
        if (total > (uint64_t)INT64_MAX) {
            (void)close(readonly_fd);
            (void)close(fd);
            return runner_fail(runner, TC_IMPL_IO,
                               "snapshot exceeds supported offset range");
        }
        got = pread(source_fd, buffer, want, (off_t)total);
        if (got < 0) {
            if (errno == EINTR) {
                continue;
            }
            (void)close(readonly_fd);
            (void)close(fd);
            return runner_fail(runner, TC_IMPL_IO, "cannot read input file");
        }
        if (got == 0) {
            break;
        }
        total += (uint64_t)got;
        if (limit != UINT64_MAX && total > limit) {
            (void)close(readonly_fd);
            (void)close(fd);
            return runner_fail(runner, snapshot_limit_error(limit),
                               snapshot_limit_message(limit));
        }
        hash = hash_bytes(hash, buffer, (size_t)got);
        if (!write_all_fd(fd, buffer, (size_t)got)) {
            (void)close(readonly_fd);
            (void)close(fd);
            return runner_fail(runner, TC_IMPL_IO,
                               "cannot write private snapshot");
        }
    }
    if (fstat(source_fd, &after) != 0 || stat_changed(&before, &after, 1) ||
        (uint64_t)after.st_size != total) {
        (void)close(readonly_fd);
        (void)close(fd);
        return runner_fail(runner, mutation_error,
                           "input changed while being snapshotted");
    }
    if (close(fd) != 0) {
        int error_number = errno;
        (void)close(readonly_fd);
        return runner_fail(runner, error_number == ENOMEM ? TC_IMPL_OOM
                                                          : TC_IMPL_IO,
                           "cannot close snapshot writer");
    }
    snapshot->fd = readonly_fd;
    snapshot->size = total;
    snapshot->hash = hash;
    snapshot->generation = file_generation(&after);
    snapshot->stat = after;
    return 1;
}
