#define _XOPEN_SOURCE 700
#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "base/fd.h"
#include "base/path.h"
#include "base/version.h"
#include "contract/contract.h"
#include "diagnostic/diagnostic.h"
#include "driver/aot_driver.h"
#include "driver/cli.h"
#include "driver/test_runner.h"
#include "frontend/conditional.h"
#include "project/init.h"
#include "project/manifest.h"

typedef enum {
    TC_PROJECT_NONE,
    TC_PROJECT_INIT,
    TC_PROJECT_TEST
} TcProjectOperation;

typedef struct {
    char **items;
    size_t count;
} TcPathList;

static TcAotStdio tc_stdio;
static const char *usage_init_name;

static TcImplError path_list_add(TcPathList *list, char *owned_path) {
    char **fresh;
    if (list->count == SIZE_MAX / sizeof(*fresh)) {
        free(owned_path);
        return TC_IMPL_OOM;
    }
    fresh = (char **)realloc(list->items,
                             (list->count + 1u) * sizeof(*fresh));
    if (fresh == NULL) {
        free(owned_path);
        return TC_IMPL_OOM;
    }
    list->items = fresh;
    list->items[list->count++] = owned_path;
    return TC_IMPL_OK;
}

static TcImplError path_list_join(TcPathList *list, const char *root,
                                  const char *relative) {
    char *path = tc_path_join(root, relative);
    if (path == NULL) {
        return TC_IMPL_OOM;
    }
    return path_list_add(list, path);
}

static void path_list_destroy(TcPathList *list) {
    size_t i;
    for (i = 0u; i < list->count; i++) {
        free(list->items[i]);
    }
    free(list->items);
    memset(list, 0, sizeof(*list));
}

static TcImplError collect_init_inputs(TcPathList *inputs) {
    static const char *const paths[] = {
        "tc.project",
        "src",
        "src/main.tc",
        "tests",
        "tests/smoke",
        "tests/smoke/main.tc",
        "tests/smoke/stdout.bin",
        ".gitignore",
        ".gitattributes"
    };
    char *root = realpath(".", NULL);
    TcImplError impl = TC_IMPL_OK;
    size_t i;
    if (root == NULL) {
        return errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
    }
    for (i = 0u; i < sizeof(paths) / sizeof(paths[0]); i++) {
        impl = path_list_join(inputs, root, paths[i]);
        if (impl != TC_IMPL_OK) {
            break;
        }
    }
    if (impl == TC_IMPL_OK && usage_init_name != NULL) {
        static const char *const target_paths[] = {
            "tc.project", "src", "src/main.tc", "tests", "tests/smoke",
            "tests/smoke/main.tc", "tests/smoke/stdout.bin", ".gitignore",
            ".gitattributes"
        };
        char *target = tc_path_join(root, usage_init_name);
        if (target == NULL) {
            impl = TC_IMPL_OOM;
        } else {
            impl = path_list_add(inputs, target);
        }
        for (i = 0u; impl == TC_IMPL_OK &&
                        i < sizeof(target_paths) / sizeof(target_paths[0]); i++) {
            impl = path_list_join(inputs, target, target_paths[i]);
        }
    }
    free(root);
    return impl;
}

static TcImplError collect_beneath_input(int dir_fd, const char *name,
                                         TcPathList *inputs, TcPathList *sources,
                                         int is_source) {
    int fd = -1;
    int missing = 0;
    int regular = 0;
    struct stat st;
    char *canonical;
    int path_error;
    TcTestResolveStatus status = tc_test_runner_resolve_beneath(
        dir_fd, dir_fd, name, &fd, &missing);
    TcImplError impl = TC_IMPL_OK;
    if (status == TC_TEST_RESOLVE_OOM) {
        return TC_IMPL_OOM;
    }
    if (status == TC_TEST_RESOLVE_IO) {
        return TC_IMPL_IO;
    }
    if (status != TC_TEST_RESOLVE_FOUND) {
        return TC_IMPL_OK;
    }
    if (fstat(fd, &st) != 0) {
        impl = errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
        (void)close(fd);
        return impl;
    }
    regular = S_ISREG(st.st_mode);
    canonical = tc_test_runner_fd_path(fd, &st);
    path_error = errno;
    if (close(fd) != 0 && impl == TC_IMPL_OK) {
        impl = errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
    }
    if (canonical == NULL) {
        return impl != TC_IMPL_OK ? impl
                                  : path_error == ENOMEM ? TC_IMPL_OOM
                                                         : TC_IMPL_IO;
    }
    if (is_source && !regular) {
        free(canonical);
        return TC_IMPL_OK;
    }
    impl = path_list_add(inputs, canonical);
    if (impl == TC_IMPL_OK && is_source) {
        char *copy = strdup(canonical);
        if (copy == NULL) {
            impl = TC_IMPL_OOM;
        } else {
            impl = path_list_add(sources, copy);
        }
    }
    return impl;
}

static TcImplError collect_test_inputs(TcPathList *inputs, TcPathList *sources,
                                       const char *tests) {
    static const char *const sidecars[] = {
        "stdout.bin", "stdin.bin", "trap", "exit"
    };
    struct stat st;
    DIR *directory;
    int tests_fd;
    int scan_fd;
    TcImplError impl = TC_IMPL_OK;
    size_t i;
    if (lstat(tests, &st) != 0) {
        return errno == ENOENT || errno == ENOTDIR
                   ? TC_IMPL_OK
                   : errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
    }
    if (!S_ISDIR(st.st_mode)) {
        return TC_IMPL_OK;
    }
    tests_fd = tc_fd_open(tests, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    if (tests_fd < 0) {
        return errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
    }
    scan_fd = tc_fd_relocate(dup(tests_fd));
    if (scan_fd < 0) {
        impl = errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
        (void)close(tests_fd);
        return impl;
    }
    directory = fdopendir(scan_fd);
    if (directory == NULL) {
        impl = errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
        (void)close(scan_fd);
        (void)close(tests_fd);
        return impl;
    }
    for (;;) {
        struct dirent *entry;
        int dir_fd = -1;
        int missing = 0;
        TcTestResolveStatus status;
        errno = 0;
        entry = readdir(directory);
        if (entry == NULL) {
            if (errno != 0) {
                impl = errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
            }
            break;
        }
        if (strcmp(entry->d_name, ".") == 0 ||
            strcmp(entry->d_name, "..") == 0) {
            continue;
        }
        status = tc_test_runner_resolve_beneath(
            tests_fd, tests_fd, entry->d_name, &dir_fd, &missing);
        if (status == TC_TEST_RESOLVE_OOM || status == TC_TEST_RESOLVE_IO) {
            impl = status == TC_TEST_RESOLVE_OOM ? TC_IMPL_OOM : TC_IMPL_IO;
            break;
        }
        if (status != TC_TEST_RESOLVE_FOUND) {
            continue;
        }
        if (fstat(dir_fd, &st) != 0) {
            impl = errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
            (void)close(dir_fd);
            break;
        }
        if (!S_ISDIR(st.st_mode)) {
            (void)close(dir_fd);
            continue;
        }
        for (i = 0u; impl == TC_IMPL_OK &&
                        i < sizeof(sidecars) / sizeof(sidecars[0]); i++) {
            impl = collect_beneath_input(dir_fd, sidecars[i], inputs, NULL, 0);
        }
        if (impl == TC_IMPL_OK) {
            impl = collect_beneath_input(dir_fd, "main.tc", inputs, sources, 1);
        }
        if (close(dir_fd) != 0 && impl == TC_IMPL_OK) {
            impl = errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
        }
        if (impl != TC_IMPL_OK) {
            break;
        }
    }
    if (closedir(directory) != 0 && impl == TC_IMPL_OK) {
        impl = errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
    }
    (void)close(tests_fd);
    return impl;
}

static TcImplError collect_project_inputs(TcPathList *inputs, TcPathList *sources,
                                          TcPathList *includes) {
    TcProjectManifest *manifest = NULL;
    TcProjectError error;
    TcImplError impl = TC_IMPL_OK;
    int found = tc_project_discover(".", &manifest, &error);
    size_t i;
    if (!found) {
        char *manifest_path = NULL;
        int located = tc_project_manifest_locate(".", &manifest_path, &error);
        if (located == 1) {
            impl = path_list_add(inputs, manifest_path);
        } else if (located < 0) {
            impl = error.impl;
        }
        return impl;
    }
    if (!manifest->manifest_present) {
        tc_project_manifest_destroy(manifest);
        return TC_IMPL_OK;
    }
    impl = path_list_join(inputs, manifest->root, "tc.project");
    if (impl == TC_IMPL_OK) {
        impl = path_list_join(sources, manifest->root, manifest->entry);
    }
    if (impl == TC_IMPL_OK) {
        impl = path_list_join(inputs, manifest->root, manifest->entry);
    }
    for (i = 0u; impl == TC_IMPL_OK && i < manifest->ninclude_roots; i++) {
        impl = path_list_join(includes, manifest->root, manifest->includes[i]);
    }
    if (impl == TC_IMPL_OK) {
        char *tests = tc_path_join(manifest->root, "tests");
        if (tests == NULL) {
            tc_project_manifest_destroy(manifest);
            return TC_IMPL_OOM;
        }
        impl = path_list_add(inputs, tests);
        if (impl == TC_IMPL_OK) {
            impl = collect_test_inputs(inputs, sources, tests);
        }
    }
    tc_project_manifest_destroy(manifest);
    return impl;
}

static TcImplError guard_usage_output(void) {
    TcPathList inputs = {0};
    TcPathList sources = {0};
    TcPathList includes = {0};
    TcImplError impl = collect_init_inputs(&inputs);
    size_t i;
    if (impl == TC_IMPL_OK) {
        impl = collect_project_inputs(&inputs, &sources, &includes);
    }
    if (impl == TC_IMPL_OK) {
        if (sources.count == 0u) {
            impl = tc_aot_driver_guard(
                &tc_stdio, NULL, TC_ANALYSIS_IMPL, NULL,
                (const char *const *)inputs.items, inputs.count,
                NULL, (const char *const *)includes.items, includes.count,
                0, 0);
        } else {
            impl = tc_aot_driver_guard(
                &tc_stdio, NULL, TC_ANALYSIS_IMPL, NULL,
                (const char *const *)inputs.items, inputs.count,
                NULL, (const char *const *)includes.items, includes.count,
                0, 0);
            for (i = 0u; impl == TC_IMPL_OK && i < sources.count; i++) {
                impl = tc_aot_driver_guard_source(
                    &tc_stdio, sources.items[i],
                    (const char *const *)includes.items, includes.count);
            }
        }
    }
    path_list_destroy(&includes);
    path_list_destroy(&sources);
    path_list_destroy(&inputs);
    return impl;
}

static int print_usage(FILE *stream) {
    return tc_cli_write(stream,
            "usage: tc --init-project [--] project_name\n"
            "       tc --test [--test-timeout=<seconds>] [--condition=<name>]... [--] [test_name...]\n"
            "       tc --help\n"
            "       tc --version\n");
}

static int usage_error(const char *detail) {
    int failed = 0;
    TcImplError guard = guard_usage_output();
    if (guard != TC_IMPL_OK) {
        /* A determined usage error stays 2; an unrelated host-I/O failure in
         * the output-safety scan must not replace it with 70. */
        return tc_impl_error_exit(guard == TC_IMPL_IO ? TC_IMPL_USAGE : guard);
    }
    if (detail != NULL) {
        failed = tc_cli_write(stderr, "tc: %s\n", detail);
    }
    if (failed == 0) {
        failed = print_usage(stderr);
    }
    if (failed != 0 || tc_cli_flush(stderr) != 0) {
        return tc_impl_error_exit(TC_IMPL_IO);
    }
    return tc_impl_error_exit(TC_IMPL_USAGE);
}

static int parse_timeout(const char *value, uint64_t *out_seconds) {
    uint64_t parsed = 0;
    const unsigned char *cursor = (const unsigned char *)value;
    if (*cursor == '\0') {
        return 0;
    }
    while (*cursor != '\0') {
        unsigned int digit;
        if (*cursor < (unsigned char)'0' || *cursor > (unsigned char)'9') {
            return 0;
        }
        digit = (unsigned int)(*cursor - (unsigned char)'0');
        if (parsed > (UINT64_MAX - digit) / 10u) {
            return 0;
        }
        parsed = parsed * 10u + digit;
        cursor++;
    }
    *out_seconds = parsed;
    return 1;
}

static int run(int argc, char **argv) {
    TcProjectOperation operation = TC_PROJECT_NONE;
    const char *project_name = NULL;
    const char *timeout_text = NULL;
    uint64_t timeout_seconds = 0;
    size_t ntest_names = 0;
    const char *conditions[TC_COND_MAX_NAMES];
    size_t nconditions = 0;
    int timeout_seen = 0;
    int terminated = 0;
    int i;

    if (argc < 2) {
        return usage_error("missing operation");
    }
    if (strcmp(argv[1], "--help") == 0) {
        if (argc != 2) {
            return usage_error("--help must be used alone");
        }
        {
            TcImplError guard = guard_usage_output();
            if (guard == TC_IMPL_IO && isatty(STDOUT_FILENO)) {
                /* A terminal cannot alias a project input; an unrelated
                 * unreadable test tree must not hide help/version. */
                guard = TC_IMPL_OK;
            }
            if (guard != TC_IMPL_OK) {
                return tc_impl_error_exit(guard);
            }
        }
        if (print_usage(stdout) != 0 || tc_cli_flush(stdout) != 0) {
            return tc_impl_error_exit(TC_IMPL_IO);
        }
        return TC_EXIT_OK;
    }
    if (strcmp(argv[1], "--version") == 0) {
        if (argc != 2) {
            return usage_error("--version must be used alone");
        }
        {
            TcImplError guard = guard_usage_output();
            if (guard == TC_IMPL_IO && isatty(STDOUT_FILENO)) {
                /* A terminal cannot alias a project input; an unrelated
                 * unreadable test tree must not hide help/version. */
                guard = TC_IMPL_OK;
            }
            if (guard != TC_IMPL_OK) {
                return tc_impl_error_exit(guard);
            }
        }
        if (tc_cli_write(stdout, "tc %s (language %s; project tool)\n",
                         TC_TOOLCHAIN_VERSION, TC_LANGUAGE_VERSION) != 0 ||
            tc_cli_flush(stdout) != 0) {
            return tc_impl_error_exit(TC_IMPL_IO);
        }
        return TC_EXIT_OK;
    }
    if (strcmp(argv[1], "--init-project") == 0) {
        operation = TC_PROJECT_INIT;
    } else if (strcmp(argv[1], "--test") == 0) {
        operation = TC_PROJECT_TEST;
    } else {
        return usage_error("operation must be the first argument");
    }

    for (i = 2; i < argc; i++) {
        char *arg = argv[i];
        if (!terminated && strcmp(arg, "--") == 0) {
            terminated = 1;
            continue;
        }
        if (!terminated && strcmp(arg, "--init-project") == 0) {
            return usage_error("--init-project cannot repeat or combine with --test");
        }
        if (!terminated && strcmp(arg, "--test") == 0) {
            return usage_error("--test cannot repeat or combine with --init-project");
        }
        if (!terminated && strcmp(arg, "--help") == 0) {
            return usage_error("--help must be used alone");
        }
        if (!terminated && strcmp(arg, "--version") == 0) {
            return usage_error("--version must be used alone");
        }
        if (!terminated &&
            strncmp(arg, "--test-timeout=", sizeof("--test-timeout=") - 1) == 0) {
            if (operation != TC_PROJECT_TEST) {
                return usage_error("--test-timeout requires --test");
            }
            if (timeout_seen) {
                return usage_error("--test-timeout cannot repeat");
            }
            if (!parse_timeout(arg + sizeof("--test-timeout=") - 1,
                               &timeout_seconds)) {
                return usage_error("--test-timeout requires nonnegative uint64 seconds");
            }
            timeout_seen = 1;
            timeout_text = arg + sizeof("--test-timeout=") - 1;
            continue;
        }
        if (!terminated &&
            strncmp(arg, "--condition=", sizeof("--condition=") - 1) == 0) {
            const char *value = arg + sizeof("--condition=") - 1;
            size_t index;
            if (operation != TC_PROJECT_TEST) {
                return usage_error("--condition requires --test");
            }
            for (index = 0u; index < nconditions; index++) {
                if (strcmp(conditions[index], value) == 0) {
                    break;
                }
            }
            if (index != nconditions) {
                continue;
            }
            if (nconditions >= TC_COND_MAX_NAMES) {
                return usage_error("too many conditions");
            }
            if (!tc_condition_name_valid(value)) {
                return usage_error("invalid condition name");
            }
            conditions[nconditions++] = value;
            continue;
        }
        if (!terminated && arg[0] == '-' && arg[1] != '\0') {
            return usage_error("unknown option");
        }
        if (operation == TC_PROJECT_INIT) {
            if (project_name != NULL) {
                return usage_error("--init-project accepts exactly one project name");
            }
            project_name = arg;
            usage_init_name = arg;
        } else {
            argv[2 + ntest_names++] = arg;
        }
    }
    if (operation == TC_PROJECT_INIT && project_name == NULL) {
        return usage_error("--init-project requires a project name");
    }
    if (operation == TC_PROJECT_INIT) {
        return tc_impl_error_exit(tc_project_init(project_name, stdout, stderr));
    }
    return tc_test_runner_run((const char *const *)(argv + 2), ntest_names,
                              timeout_seconds, timeout_text,
                              (const char *const *)conditions, nconditions);
}

int main(int argc, char **argv) {
    const char *violation;
    tc_cli_ignore_sigpipe();
    tc_aot_stdio_capture(&tc_stdio);
    violation = tc_contract_check();
    if (violation != NULL) {
        if (tc_cli_write(stderr, "tc: tc_error_internal: %s\n", violation) !=
                0 ||
            tc_cli_flush(stderr) != 0) {
            return tc_impl_error_exit(TC_IMPL_IO);
        }
        return tc_impl_error_exit(TC_IMPL_INTERNAL);
    }
    return run(argc, argv);
}
