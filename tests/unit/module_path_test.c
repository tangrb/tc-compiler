#define _XOPEN_SOURCE 700
#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif

#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "frontend/module.h"
#include "frontend/sem.h"
#include "project/manifest.h"
#include "runtime/profile.h"

static int failures;
static size_t checks;

#define CHECK(condition)                                                          \
    do {                                                                          \
        checks++;                                                                 \
        if (!(condition)) {                                                       \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition);          \
            failures++;                                                           \
        }                                                                         \
    } while (0)

#define CHECK_EQ(actual, expected)                                                \
    do {                                                                          \
        long long actual_value = (long long)(actual);                             \
        long long expected_value = (long long)(expected);                         \
        checks++;                                                                 \
        if (actual_value != expected_value) {                                     \
            printf("FAIL %s:%d: %s == %s (%lld != %lld)\n", __FILE__, __LINE__,   \
                   #actual, #expected, actual_value, expected_value);             \
            failures++;                                                           \
        }                                                                         \
    } while (0)

static int make_dir(const char *path) {
    struct stat st;
    if (mkdir(path, 0700) == 0) {
        return 1;
    }
    return errno == EEXIST && lstat(path, &st) == 0 && S_ISDIR(st.st_mode);
}

static int write_text(const char *path, const char *text) {
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0600);
    size_t size = strlen(text);
    size_t total = 0u;
    int ok = fd >= 0;
    while (ok && total < size) {
        ssize_t wrote = write(fd, text + total, size - total);
        if (wrote < 0) {
            if (errno == EINTR) {
                continue;
            }
            ok = 0;
        } else {
            total += (size_t)wrote;
        }
    }
    if (fd >= 0 && close(fd) != 0) {
        ok = 0;
    }
    return ok;
}

static char *join(const char *left, const char *right) {
    return tc_path_join(left, right);
}

static TcModuleRootSource root_source(const char *path, char **bound,
                                      char **identity, int *fd, int *parent) {
    TcModuleRootSource source;
    int status = tc_module_bind_root(path, fd, bound);
    CHECK_EQ(status, 1);
    if (status != 1) {
        memset(&source, 0, sizeof(source));
        source.fd = -1;
        source.parent_fd = -1;
        return source;
    }
    status = tc_module_bound_identity_parent(*fd, *bound, identity, parent);
    CHECK_EQ(status, 1);
    memset(&source, 0, sizeof(source));
    source.fd = *fd;
    source.parent_fd = *parent;
    source.path = *bound;
    source.identity = *identity;
    source.implicit_source_fd = -1;
    source.stdlib_fd = -1;
    return source;
}

static void check_package_and_first_match(void) {
    char directory[] = TC_TEST_TMP_ROOT "/tc-module-path-XXXXXX";
    char *root = NULL;
    char *first = NULL;
    char *second = NULL;
    char *a = NULL;
    char *b1 = NULL;
    char *b2 = NULL;
    char *c = NULL;
    char *bound = NULL;
    char *identity = NULL;
    int root_fd = -1;
    int parent_fd = -1;
    int first_fd = -1;
    int second_fd = -1;
    TcModuleRootSource source;
    TcModuleGraph *graph;
    CHECK(mkdtemp(directory) != NULL);
    root = join(directory, "root-main.tc");
    first = join(directory, "first");
    second = join(directory, "second");
    CHECK(root != NULL && first != NULL && second != NULL);
    CHECK(make_dir(first) && make_dir(second));
    a = join(first, "a");
    c = join(second, "a");
    CHECK(a != NULL && c != NULL && make_dir(a) && make_dir(c));
    b1 = join(a, "b.tc");
    b2 = join(c, "b.tc");
    CHECK(b1 != NULL && b2 != NULL);
    CHECK(write_text(b1, "#lib\npublic func f() int32 then\n_ = return 11\nend\n"));
    CHECK(write_text(b2, "#lib\npublic func f() int32 then\n_ = return 22\nend\n"));
    CHECK(write_text(root,
        "#program\nimport a.b\nvar x: int32 = call a.b.f\n_ = writeln int32, x\n"));
    first_fd = open(first, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    second_fd = open(second, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    CHECK(first_fd >= 0 && second_fd >= 0);
    {
        char *first_canonical = strdup(first);
        char *second_canonical = strdup(second);
        source = root_source(root, &bound, &identity, &root_fd, &parent_fd);
        source.source_roots = (const char *const[]){first_canonical, second_canonical};
        source.source_fds = (const int[]){first_fd, second_fd};
        source.nsource_roots = 2u;
        graph = tc_module_graph_load_source(&source, NULL, 0, NULL);
        CHECK(graph != NULL);
        CHECK(graph != NULL && graph->impl == TC_IMPL_OK);
        CHECK(graph != NULL && graph->nmodules == 2);
        CHECK(graph != NULL && graph->modules[0].package_path == NULL);
        CHECK(graph != NULL && graph->modules[1].package_path != NULL &&
              strcmp(graph->modules[1].package_path, "a.b") == 0);
        CHECK(graph != NULL && strcmp(graph->modules[1].path, b1) == 0);
        tc_module_graph_destroy(graph);
        free(first_canonical);
        free(second_canonical);
    }
    (void)close(root_fd);
    (void)close(parent_fd);
    (void)close(first_fd);
    (void)close(second_fd);
    (void)unlink(b1);
    (void)unlink(b2);
    (void)rmdir(a);
    (void)rmdir(c);
    (void)rmdir(first);
    (void)rmdir(second);
    (void)rmdir(directory);
    free(bound);
    free(identity);
    free(b1);
    free(b2);
    free(c);
    free(a);
    free(second);
    free(first);
    free(root);
}

static void check_stdlib_reserved_root(void) {
    char directory[] = TC_TEST_TMP_ROOT "/tc-module-stdlib-XXXXXX";
    char *root = NULL;
    char *user = NULL;
    char *user_std = NULL;
    char *user_probe = NULL;
    char *stdlib = NULL;
    char *stdlib_std = NULL;
    char *stdlib_probe = NULL;
    char *bound = NULL;
    char *identity = NULL;
    int root_fd = -1;
    int parent_fd = -1;
    int user_fd = -1;
    int stdlib_fd = -1;
    TcModuleRootSource source;
    TcModuleGraph *graph;
    CHECK(mkdtemp(directory) != NULL);
    root = join(directory, "root.tc");
    user = join(directory, "user");
    stdlib = join(directory, "stdlib");
    CHECK(root != NULL && user != NULL && stdlib != NULL);
    CHECK(make_dir(user) && make_dir(stdlib));
    user_std = join(user, "std");
    stdlib_std = join(stdlib, "std");
    CHECK(user_std != NULL && stdlib_std != NULL);
    CHECK(make_dir(user_std) && make_dir(stdlib_std));
    user_probe = join(user_std, "probe.tc");
    stdlib_probe = join(stdlib_std, "probe.tc");
    CHECK(user_probe != NULL && stdlib_probe != NULL);
    CHECK(write_text(user_probe,
        "#lib\npublic func f() int32 then\n_ = return 99\nend\n"));
    CHECK(write_text(stdlib_probe,
        "#lib\npublic func f() int32 then\n_ = return 77\nend\n"));
    CHECK(write_text(root,
        "#program\nimport std.probe\nvar x: int32 = call std.probe.f\n"
        "_ = writeln int32, x\n"));
    user_fd = open(user, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    stdlib_fd = open(stdlib, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    CHECK(user_fd >= 0 && stdlib_fd >= 0);
    source = root_source(root, &bound, &identity, &root_fd, &parent_fd);
    source.source_roots = (const char *const[]){user};
    source.source_fds = (const int[]){user_fd};
    source.nsource_roots = 1u;
    source.stdlib_root = stdlib;
    source.stdlib_fd = stdlib_fd;
    graph = tc_module_graph_load_source(&source, NULL, 0, NULL);
    CHECK(graph != NULL);
    CHECK(graph != NULL && graph->impl == TC_IMPL_OK);
    CHECK(graph != NULL && graph->nmodules == 2);
    CHECK(graph != NULL && graph->modules[1].package_path != NULL &&
          strcmp(graph->modules[1].package_path, "std.probe") == 0);
    CHECK(graph != NULL && strcmp(graph->modules[1].path, stdlib_probe) == 0);
    tc_module_graph_destroy(graph);
    (void)close(root_fd);
    (void)close(parent_fd);
    (void)close(user_fd);
    (void)close(stdlib_fd);
    (void)unlink(user_probe);
    (void)unlink(stdlib_probe);
    (void)unlink(root);
    (void)rmdir(user_std);
    (void)rmdir(stdlib_std);
    (void)rmdir(user);
    (void)rmdir(stdlib);
    (void)rmdir(directory);
    free(bound);
    free(identity);
    free(stdlib_probe);
    free(user_probe);
    free(stdlib_std);
    free(user_std);
    free(stdlib);
    free(user);
    free(root);
}

static void check_multiple_package_rejection(void) {
    char directory[] = TC_TEST_TMP_ROOT "/tc-module-multipath-XXXXXX";
    char *root = NULL;
    char *first = NULL;
    char *second = NULL;
    char *a = NULL;
    char *c = NULL;
    char *b1 = NULL;
    char *b2 = NULL;
    char *bound = NULL;
    char *identity = NULL;
    int root_fd = -1;
    int parent_fd = -1;
    int first_fd = -1;
    int second_fd = -1;
    TcModuleRootSource source;
    TcModuleGraph *graph;
    CHECK(mkdtemp(directory) != NULL);
    root = join(directory, "root.tc");
    first = join(directory, "first");
    second = join(directory, "second");
    CHECK(root != NULL && first != NULL && second != NULL);
    CHECK(make_dir(first) && make_dir(second));
    a = join(first, "a");
    c = join(second, "c");
    CHECK(a != NULL && c != NULL && make_dir(a) && make_dir(c));
    b1 = join(a, "b.tc");
    b2 = join(c, "b.tc");
    CHECK(b1 != NULL && b2 != NULL);
    CHECK(write_text(b1, "#lib\npublic const K: int32 = 1\n"));
    CHECK(symlink(b1, b2) == 0);
    CHECK(write_text(root, "#program\nimport a.b\nimport c.b\n"));
    first_fd = open(first, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    second_fd = open(second, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    CHECK(first_fd >= 0 && second_fd >= 0);
    source = root_source(root, &bound, &identity, &root_fd, &parent_fd);
    source.source_roots = (const char *const[]){first, second};
    source.source_fds = (const int[]){first_fd, second_fd};
    source.nsource_roots = 2u;
    graph = tc_module_graph_load_source(&source, NULL, 0, NULL);
    CHECK(graph != NULL);
    CHECK(graph != NULL && graph->impl == TC_IMPL_USAGE);
    tc_module_graph_destroy(graph);
    (void)close(root_fd);
    (void)close(parent_fd);
    (void)close(first_fd);
    (void)close(second_fd);
    (void)unlink(b2);
    (void)unlink(b1);
    (void)unlink(root);
    (void)rmdir(c);
    (void)rmdir(a);
    (void)rmdir(second);
    (void)rmdir(first);
    (void)rmdir(directory);
    free(bound);
    free(identity);
    free(b2);
    free(b1);
    free(c);
    free(a);
    free(second);
    free(first);
    free(root);
}

static void check_intermediate_symlink_escape(void) {
    char directory[] = TC_TEST_TMP_ROOT "/tc-module-escape-XXXXXX";
    char *root = NULL;
    char *source = NULL;
    char *outside = NULL;
    char *link = NULL;
    char *probe = NULL;
    char *bound = NULL;
    char *identity = NULL;
    int root_fd = -1;
    int parent_fd = -1;
    int source_fd = -1;
    TcModuleRootSource source_info;
    TcModuleGraph *graph;
    CHECK(mkdtemp(directory) != NULL);
    root = join(directory, "root.tc");
    source = join(directory, "src");
    outside = join(directory, "outside");
    CHECK(root != NULL && source != NULL && outside != NULL);
    CHECK(make_dir(source) && make_dir(outside));
    link = join(source, "a");
    probe = join(outside, "b.tc");
    CHECK(link != NULL && probe != NULL);
    CHECK(symlink(outside, link) == 0);
    CHECK(write_text(probe, "#lib\npublic const K: int32 = 1\n"));
    CHECK(write_text(root, "#program\nimport a.b\n"));
    source_fd = open(source, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    CHECK(source_fd >= 0);
    source_info = root_source(root, &bound, &identity, &root_fd, &parent_fd);
    source_info.source_roots = (const char *const[]){source};
    source_info.source_fds = (const int[]){source_fd};
    source_info.nsource_roots = 1u;
    graph = tc_module_graph_load_source(&source_info, NULL, 0, NULL);
    CHECK(graph != NULL);
    CHECK(graph != NULL && graph->impl == TC_IMPL_IO);
    tc_module_graph_destroy(graph);
    (void)close(root_fd);
    (void)close(parent_fd);
    (void)close(source_fd);
    (void)unlink(link);
    (void)unlink(probe);
    (void)unlink(root);
    (void)rmdir(outside);
    (void)rmdir(source);
    (void)rmdir(directory);
    free(bound);
    free(identity);
    free(probe);
    free(link);
    free(outside);
    free(source);
    free(root);
}

static void check_explicit_root_budget(void) {
    char directory[] = TC_TEST_TMP_ROOT "/tc-module-budget-XXXXXX";
    char *root = NULL;
    char *bound = NULL;
    char *identity = NULL;
    const char *sources[TC_PROJECT_MAX_ROOTS + 1u];
    int source_fds[TC_PROJECT_MAX_ROOTS + 1u];
    const char *includes[1] = {NULL};
    int include_fds[1] = {-1};
    int root_fd = -1;
    int parent_fd = -1;
    int directory_fd = -1;
    TcModuleRootSource source;
    TcModuleGraph *graph;
    size_t i;
    CHECK(mkdtemp(directory) != NULL);
    root = join(directory, "root.tc");
    CHECK(root != NULL);
    CHECK(write_text(root, "#program\n"));
    directory_fd = open(directory,
                        O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    CHECK(directory_fd >= 0);
    for (i = 0u; i <= TC_PROJECT_MAX_ROOTS; i++) {
        sources[i] = directory;
        source_fds[i] = directory_fd;
    }
    includes[0] = directory;
    include_fds[0] = directory_fd;
    source = root_source(root, &bound, &identity, &root_fd, &parent_fd);
    source.source_roots = sources;
    source.source_fds = source_fds;
    source.nsource_roots = TC_PROJECT_MAX_ROOTS;
    source.include_fds = include_fds;
    source.ninclude_fds = 1u;
    graph = tc_module_graph_load_source(&source, includes, 1u, NULL);
    CHECK(graph != NULL);
    CHECK(graph != NULL && graph->impl == TC_IMPL_USAGE);
    tc_module_graph_destroy(graph);
    source.nsource_roots = TC_PROJECT_MAX_ROOTS + 1u;
    source.include_fds = NULL;
    source.ninclude_fds = 0u;
    graph = tc_module_graph_load_source(&source, NULL, 0u, NULL);
    CHECK(graph != NULL);
    CHECK(graph != NULL && graph->impl == TC_IMPL_USAGE);
    tc_module_graph_destroy(graph);
    (void)close(root_fd);
    (void)close(parent_fd);
    (void)close(directory_fd);
    (void)unlink(root);
    (void)rmdir(directory);
    free(bound);
    free(identity);
    free(root);
}

int main(void) {
    check_package_and_first_match();
    check_stdlib_reserved_root();
    check_multiple_package_rejection();
    check_intermediate_symlink_escape();
    check_explicit_root_budget();
    if (failures != 0) {
        printf("frontend.module_path: %zu checks, %d failures\n", checks, failures);
        return 1;
    }
    printf("frontend.module_path: %zu checks passed\n", checks);
    return 0;
}
