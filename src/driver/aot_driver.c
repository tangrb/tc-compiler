/* TC 0.0.46 tc-aot backend driver (design §11).
 *
 * Pipeline: finalized TcIR -> AArch64 `.s` -> clang integrated assembler ->
 * lld (+ freestanding runtime archive) -> ELF.  The driver keeps the static
 * front end authoritative: it only runs after LEX/SYN/IMPORT/SEM/CT and IR
 * finalization succeeded, and it never reports a language diagnostic.
 */
/* fork/exec/execvp/waitpid are POSIX; Linux getauxval is an extension. */
#define _XOPEN_SOURCE 700
#define _POSIX_C_SOURCE 200809L
#if defined(__linux__)
#define _GNU_SOURCE
#elif defined(__APPLE__)
#define _DARWIN_C_SOURCE
#endif

#include "driver/aot_driver.h"
#include "driver/aot_workspace.h"

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#ifdef __linux__
#include <sys/auxv.h>
#endif
#include <sys/wait.h>
#include <unistd.h>

#ifdef __APPLE__
#include <mach-o/dyld.h>
#endif

#include "base/fd.h"
#include "backend/aarch64/emit.h"
#include "backend/arm32/emit.h"
#include "backend/common/asm_audit.h"
#include "backend/common/toolchain.h"
#include "backend/riscv32/emit.h"
#include "diagnostic/diagnostic.h"
#include "frontend/mem_stats.h"
#include "frontend/input.h"
#include "frontend/lex.h"
#include "frontend/module.h"
#include "ir/linemap.h"
#include "driver/observe.h"

#ifndef TC_AARCH64_RUNTIME_LIB
#define TC_AARCH64_RUNTIME_LIB ""
#endif
#ifndef TC_AARCH64_BAREMETAL_RUNTIME_LIB
#define TC_AARCH64_BAREMETAL_RUNTIME_LIB ""
#endif
#ifndef TC_ARM32_RUNTIME_LIB
#define TC_ARM32_RUNTIME_LIB ""
#endif
#ifndef TC_RISCV32_RUNTIME_LIB
#define TC_RISCV32_RUNTIME_LIB ""
#endif
#ifndef TC_AARCH64_LINKER_SCRIPT
#define TC_AARCH64_LINKER_SCRIPT ""
#endif
#ifndef TC_ARM32_LINKER_SCRIPT
#define TC_ARM32_LINKER_SCRIPT ""
#endif
#ifndef TC_RISCV32_LINKER_SCRIPT
#define TC_RISCV32_LINKER_SCRIPT ""
#endif
#ifndef TC_TARGET_ASSEMBLER
#define TC_TARGET_ASSEMBLER "clang"
#endif
#ifndef TC_TARGET_LINKER
#define TC_TARGET_LINKER "ld.lld"
#endif

/* One supported target/platform-instance binding (design §10.2/§11). */
typedef struct {
    const char *name;
    const char *default_runtime;
    const char *default_linker_script;
    const char *linker_emulation;
    int is_arm32;
    int is_riscv32;
    const char *const *assembler_flags;
    const char *const *linker_flags;
} TcTargetInstance;

static const char *const riscv32_assembler_flags[] = {
    "-march=rv32imafdc", "-mabi=ilp32", "-mno-relax", NULL
};
static const char *const riscv32_linker_flags[] = { "--no-relax", NULL };

static int select_instance(const TcPlatformProfile *profile,
                           TcTargetInstance *out) {
    const char *name = profile != NULL && profile->target != NULL
                           ? profile->target->name
                           : NULL;
    if (name == NULL) {
        return 0;
    }
    out->is_arm32 = 0;
    out->is_riscv32 = 0;
    out->assembler_flags = NULL;
    out->linker_flags = NULL;
    if (strcmp(name, "aarch64-linux-user") == 0) {
        out->name = name;
        out->default_runtime = TC_AARCH64_RUNTIME_LIB;
        out->default_linker_script = TC_AARCH64_LINKER_SCRIPT;
        out->linker_emulation = "aarch64elf";
        return 1;
    }
    if (strcmp(name, "aarch64-baremetal") == 0) {
        out->name = name;
        out->default_runtime = TC_AARCH64_BAREMETAL_RUNTIME_LIB;
        out->default_linker_script = TC_AARCH64_LINKER_SCRIPT;
        out->linker_emulation = "aarch64elf";
        return 1;
    }
    if (strcmp(name, "arm32-baremetal") == 0) {
        out->name = name;
        out->default_runtime = TC_ARM32_RUNTIME_LIB;
        out->default_linker_script = TC_ARM32_LINKER_SCRIPT;
        out->linker_emulation = "armelf";
        out->is_arm32 = 1;
        return 1;
    }
    if (strcmp(name, "riscv32-baremetal") == 0) {
        out->name = name;
        out->default_runtime = TC_RISCV32_RUNTIME_LIB;
        out->default_linker_script = TC_RISCV32_LINKER_SCRIPT;
        out->linker_emulation = "elf32lriscv";
        out->is_riscv32 = 1;
        out->assembler_flags = riscv32_assembler_flags;
        out->linker_flags = riscv32_linker_flags;
        return 1;
    }
    return 0;
}

static int report(TcImplError error, const char *detail) {
    int failed;
    if (error == TC_IMPL_OOM) {
        failed = tc_cli_write(stderr, "tc-aot: %s: %s: %s\n",
                              tc_impl_error_symbol(error),
                              tc_impl_error_print_name(error),
                              tc_impl_error_message(error));
    } else {
        failed = tc_cli_write(stderr, "tc-aot: %s: %s",
                              tc_impl_error_symbol(error),
                              tc_impl_error_message(error));
        if (failed == 0 && detail != NULL) {
            failed = tc_cli_write(stderr, ": %s", detail);
        }
        if (failed == 0) {
            failed = tc_cli_write(stderr, "\n");
        }
    }
    if (failed != 0 || tc_cli_flush(stderr) != 0) {
        return tc_impl_error_exit(TC_IMPL_IO);
    }
    return tc_impl_error_exit(error);
}

static int report_unavailable(const char *detail) {
    return report(TC_IMPL_UNAVAILABLE, detail);
}


static int run_tool(char *const argv[], const char *const *private_paths,
                    const int *inherited_fds, size_t inherited_count,
                    int input_fd, int output_fd) {
    pid_t pid;
    int status = 0;
    int descriptors[2];
    char captured[65537];
    size_t captured_size = 0u;
    size_t truncated = 0u;
    if (pipe(descriptors) != 0) {
        return -1;
    }
    descriptors[0] = tc_fd_relocate(descriptors[0]);
    if (descriptors[0] < 0) {
        close(descriptors[1]);
        return -1;
    }
    descriptors[1] = tc_fd_relocate(descriptors[1]);
    if (descriptors[1] < 0) {
        close(descriptors[0]);
        return -1;
    }
    pid = fork();
    if (pid < 0) {
        int error_number = errno;
        close(descriptors[0]);
        close(descriptors[1]);
        errno = error_number;
        return -1;
    }
    if (pid == 0) {
        close(descriptors[0]);
        if (dup2(descriptors[1], STDERR_FILENO) < 0) {
            _exit(127);
        }
        close(descriptors[1]);
        if ((input_fd >= 0 && dup2(input_fd, STDIN_FILENO) < 0) ||
            (output_fd >= 0 && dup2(output_fd, STDOUT_FILENO) < 0)) {
            _exit(127);
        }
        {
            size_t i;
            for (i = 0u; i < inherited_count; ++i) {
                int flags = fcntl(inherited_fds[i], F_GETFD);
                if (flags < 0 ||
                    fcntl(inherited_fds[i], F_SETFD, flags & ~FD_CLOEXEC) < 0) {
                    _exit(127);
                }
            }
        }
        execvp(argv[0], argv);
        static const char message[] = "tc-aot: cannot execute external tool\n";
        (void)write(STDERR_FILENO, message, sizeof(message) - 1u);
        _exit(127);
    }
    close(descriptors[1]);
    for (;;) {
        ssize_t count = read(descriptors[0], captured + captured_size,
                             sizeof(captured) - 1u - captured_size);
        if (count > 0) {
            captured_size += (size_t)count;
            if (captured_size == sizeof(captured) - 1u) {
                char discard[4096];
                do {
                    count = read(descriptors[0], discard, sizeof(discard));
                } while (count > 0 || (count < 0 && errno == EINTR));
                truncated = 1u;
                break;
            }
        } else if (count == 0) {
            break;
        } else if (errno != EINTR) {
            break;
        }
    }
    close(descriptors[0]);
    while (waitpid(pid, &status, 0) < 0) {
        if (errno != EINTR) {
            return -1;
        }
    }
    captured[captured_size] = '\0';
    if (private_paths != NULL) {
        size_t i;
        for (i = 0u; private_paths[i] != NULL; i++) {
            size_t length = strlen(private_paths[i]);
            char *match;
            while (length >= sizeof("<temporary>") - 1u &&
                   (match = strstr(captured, private_paths[i])) != NULL) {
                size_t suffix = strlen(match + length);
                memmove(match + sizeof("<temporary>") - 1u,
                        match + length, suffix + 1u);
                memcpy(match, "<temporary>", sizeof("<temporary>") - 1u);
                captured_size -= length - (sizeof("<temporary>") - 1u);
            }
        }
    }
    if ((captured_size != 0u &&
         tc_cli_write(stderr, "%s", captured) != 0) ||
        (truncated &&
         tc_cli_write(stderr, "tc-aot: external tool stderr truncated\n") != 0) ||
        tc_cli_flush(stderr) != 0) {
        return -1;
    }
    if (WIFEXITED(status)) {
        return WEXITSTATUS(status);
    }
    return -1;
}

static int same_identity(const struct stat *left, const struct stat *right) {
    return left->st_dev == right->st_dev && left->st_ino == right->st_ino;
}

/* A terminal can be opened as separate stdout/stderr streams that share a
 * device identity; that is not an input/output clobber.  Other character
 * devices (for example /dev/null) keep the stricter historical behavior. */
static int same_data_identity(int left_fd, int right_fd,
                              const struct stat *left,
                              const struct stat *right) {
    return same_identity(left, right) &&
           !(isatty(left_fd) && isatty(right_fd));
}

static TcImplError open_error(void) {
    return errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
}

static TcImplError resolve_output_path(const char *path, char **out);
static TcImplError prepare_output_resources(const TcCliOptions *options,
                                            TcAotOutputs *outputs);
static TcImplError open_aot_resource(const char *path, int *fd);


static TcImplError input_matches(const char *path, const struct stat *identity,
                                 const char *resolved_path, int *matches) {
    int fd = tc_fd_open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC, 0);
    struct stat st;
    TcImplError impl;
    *matches = 0;
    if (fd < 0) {
        if (errno != ENOENT && errno != ENOTDIR) {
            return open_error();
        }
    } else {
        if (fstat(fd, &st) != 0) {
            impl = open_error();
            close(fd);
            return impl;
        }
        *matches = same_identity(&st, identity);
        close(fd);
        if (*matches) {
            return TC_IMPL_OK;
        }
    }
    if (resolved_path != NULL) {
        char *canonical = NULL;
        impl = resolve_output_path(path, &canonical);
        if (impl != TC_IMPL_OK) {
            return impl;
        }
        *matches = strcmp(canonical, resolved_path) == 0;
        free(canonical);
    }
    return TC_IMPL_OK;
}

static TcImplError discard_output(TcAotOutput *output) {
    TcImplError impl = TC_IMPL_OK;
    if (output->staging_fd >= 0) {
        if (close(output->staging_fd) != 0) {
            impl = open_error();
        }
        output->staging_fd = -1;
    }
    if (output->staging_path != NULL) {
        struct stat st;
        if (lstat(output->staging_path, &st) == 0) {
            if (!same_identity(&st, &output->staging_identity) ||
                unlink(output->staging_path) != 0) {
                impl = TC_IMPL_IO;
            }
        } else if (errno != ENOENT) {
            impl = TC_IMPL_IO;
        }
        free(output->staging_path);
        output->staging_path = NULL;
    }
    if (output->fd >= 0) {
        if (close(output->fd) != 0) {
            impl = open_error();
        }
        output->fd = -1;
    }
    if (output->created) {
        struct stat st;
        if (lstat(output->path, &st) == 0) {
            if (same_identity(&st, &output->identity)) {
                if (unlink(output->path) != 0) {
                    impl = TC_IMPL_IO;
                }
            } else {
                impl = TC_IMPL_IO;
            }
        } else if (errno != ENOENT) {
            impl = TC_IMPL_IO;
        }
        output->created = 0;
    }
    free(output->path);
    output->path = NULL;
    return impl;
}

static int discard_output_or_report(TcAotOutput *output) {
    TcImplError impl = discard_output(output);
    return impl == TC_IMPL_OK ? 0 : report(impl, "cannot clean output reservation");
}

static TcImplError release_output_impl(TcAotOutput *output) {
    output->created = 0;
    return discard_output(output);
}

static int release_output(TcAotOutput *output) {
    TcImplError impl = release_output_impl(output);
    return impl == TC_IMPL_OK ? 0 : report(impl, "cannot clean output reservation");
}

static size_t input_count(const TcAnalysis *analysis, size_t nextra_inputs) {
    return tc_analysis_input_count(analysis) + nextra_inputs;
}

static const char *input_path(const TcAnalysis *analysis,
                              const char *const *extra_inputs, size_t index) {
    size_t module_count = tc_analysis_input_count(analysis);
    return index < module_count ? tc_analysis_input_path(analysis, index)
                                : extra_inputs[index - module_count];
}

void tc_aot_stdio_capture(TcAotStdio *stdio) {
    size_t i;
    memset(stdio, 0, sizeof(*stdio));
    stdio->roots.implicit_source_fd = -1;
    stdio->roots.stdlib_fd = -1;
    for (i = 0u; i < 3u; i++) {
        stdio->descriptors[i].open =
            fstat((int)i, &stdio->descriptors[i].identity) == 0;
    }
}

void tc_aot_stdio_set_roots(TcAotStdio *stdio, const TcAotRoots *roots) {
    if (stdio == NULL) {
        return;
    }
    if (roots == NULL) {
        memset(&stdio->roots, 0, sizeof(stdio->roots));
        stdio->roots.implicit_source_fd = -1;
        stdio->roots.stdlib_fd = -1;
        return;
    }
    stdio->roots = *roots;
}

static TcImplError check_descriptor_inputs(const TcAotStdio *stdio,
                                           size_t descriptor,
                                           const TcAnalysis *analysis,
                                           const char *const *extra_inputs,
                                           size_t nextra_inputs) {
    size_t i;
    if (!stdio->descriptors[descriptor].open) {
        return TC_IMPL_OK;
    }
    for (i = 0u; i < input_count(analysis, nextra_inputs); i++) {
        const char *path = input_path(analysis, extra_inputs, i);
        int matches;
        TcImplError impl;
        if (path == NULL) {
            return TC_IMPL_INTERNAL;
        }
        impl = input_matches(path, &stdio->descriptors[descriptor].identity,
                             NULL, &matches);
        if (impl != TC_IMPL_OK) {
            return impl;
        }
        if (matches) {
            return TC_IMPL_USAGE;
        }
    }
    return TC_IMPL_OK;
}

static TcImplError check_stdio(const TcAotStdio *stdio,
                               const TcAnalysis *analysis,
                               const char *const *extra_inputs,
                               size_t nextra_inputs, int protect_stdout) {
    TcImplError impl;
    if (stdio->descriptors[0].open && stdio->descriptors[2].open &&
        same_data_identity(STDIN_FILENO, STDERR_FILENO,
                           &stdio->descriptors[0].identity,
                           &stdio->descriptors[2].identity)) {
        return TC_IMPL_USAGE;
    }
    impl = check_descriptor_inputs(stdio, 2u, analysis, extra_inputs,
                                   nextra_inputs);
    if (impl != TC_IMPL_OK) {
        return impl;
    }
    if (protect_stdout) {
        if (stdio->descriptors[1].open &&
            ((stdio->descriptors[0].open &&
              same_data_identity(STDIN_FILENO, STDOUT_FILENO,
                                 &stdio->descriptors[0].identity,
                                 &stdio->descriptors[1].identity)) ||
             (stdio->descriptors[2].open &&
              same_data_identity(STDERR_FILENO, STDOUT_FILENO,
                                 &stdio->descriptors[2].identity,
                                 &stdio->descriptors[1].identity)))) {
            return TC_IMPL_USAGE;
        }
        return check_descriptor_inputs(stdio, 1u, analysis, extra_inputs,
                                       nextra_inputs);
    }
    return TC_IMPL_OK;
}

typedef struct {
    char **paths;
    struct stat *identities;
    uint64_t *selected_hashes;
    size_t count;
    size_t capacity;
} TcInputQueue;

static void input_queue_destroy(TcInputQueue *queue) {
    size_t i;
    for (i = 0u; i < queue->count; i++) {
        free(queue->paths[i]);
    }
    free(queue->paths);
    free(queue->identities);
    free(queue->selected_hashes);
    memset(queue, 0, sizeof(*queue));
}

static int input_queue_seen(const TcInputQueue *queue, const char *canonical) {
    size_t i;
    for (i = 0u; i < queue->count; i++) {
        if (strcmp(queue->paths[i], canonical) == 0) {
            return 1;
        }
    }
    return 0;
}

static size_t input_queue_index(const TcInputQueue *queue, const char *path) {
    size_t i;
    for (i = 0u; i < queue->count; i++) {
        if (strcmp(queue->paths[i], path) == 0) {
            return i;
        }
    }
    return SIZE_MAX;
}

static TcImplError input_queue_add_mode(TcInputQueue *queue, const char *path,
                                        const struct stat *identity,
                                        const char *resolved_path, int *found) {
    int fd;
    struct stat st;
    char *canonical = NULL;
    TcImplError impl;
    char **fresh_paths;
    struct stat *fresh_identities;
    uint64_t *fresh_hashes;
    size_t capacity;

    if (path == NULL) {
        return TC_IMPL_OK;
    }
    if (found != NULL) {
        *found = 0;
    }
    fd = tc_fd_open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC, 0);
    if (fd < 0) {
        return errno == ENOENT || errno == ENOTDIR ? TC_IMPL_OK
                                                   : open_error();
    }
    if (fstat(fd, &st) != 0) {
        impl = open_error();
        close(fd);
        return impl;
    }
    if (!S_ISREG(st.st_mode)) {
        close(fd);
        return TC_IMPL_OK;
    }
    if (found != NULL) {
        *found = 1;
    }
    if (identity != NULL && same_identity(&st, identity)) {
        close(fd);
        return TC_IMPL_USAGE;
    }
    impl = tc_path_resolve(path, 0, &canonical, NULL);
    if (impl != TC_IMPL_OK) {
        close(fd);
        return impl;
    }
    if (resolved_path != NULL && strcmp(canonical, resolved_path) == 0) {
        free(canonical);
        close(fd);
        return TC_IMPL_USAGE;
    }
    {
        int check_fd = tc_fd_open(canonical, O_RDONLY | O_NONBLOCK | O_CLOEXEC, 0);
        struct stat canonical_st;
        if (check_fd < 0) {
            impl = open_error();
            free(canonical);
            close(fd);
            return impl;
        }
        if (fstat(check_fd, &canonical_st) != 0) {
            impl = open_error();
            close(check_fd);
            free(canonical);
            close(fd);
            return impl;
        }
        close(check_fd);
        if (!S_ISREG(canonical_st.st_mode) ||
            !same_identity(&st, &canonical_st)) {
            free(canonical);
            close(fd);
            return TC_IMPL_INTERNAL;
        }
    }
    if (input_queue_seen(queue, canonical)) {
        free(canonical);
        close(fd);
        return TC_IMPL_OK;
    }
    if (queue->count == queue->capacity) {
        capacity = queue->capacity == 0u ? 8u : queue->capacity * 2u;
        if (capacity < queue->capacity ||
            capacity > SIZE_MAX / sizeof(*fresh_paths) ||
            capacity > SIZE_MAX / sizeof(*fresh_identities) ||
            capacity > SIZE_MAX / sizeof(*fresh_hashes)) {
            free(canonical);
            close(fd);
            return TC_IMPL_OOM;
        }
        fresh_paths = (char **)realloc(queue->paths,
                                       capacity * sizeof(*fresh_paths));
        if (fresh_paths == NULL) {
            free(canonical);
            close(fd);
            return TC_IMPL_OOM;
        }
        queue->paths = fresh_paths;
        fresh_identities = (struct stat *)realloc(
            queue->identities, capacity * sizeof(*fresh_identities));
        if (fresh_identities == NULL) {
            free(canonical);
            close(fd);
            return TC_IMPL_OOM;
        }
        queue->identities = fresh_identities;
        fresh_hashes = (uint64_t *)realloc(
            queue->selected_hashes, capacity * sizeof(*fresh_hashes));
        if (fresh_hashes == NULL) {
            free(canonical);
            close(fd);
            return TC_IMPL_OOM;
        }
        queue->selected_hashes = fresh_hashes;
        queue->capacity = capacity;
    }
    queue->paths[queue->count] = canonical;
    queue->identities[queue->count] = st;
    queue->selected_hashes[queue->count] = 0u;
    close(fd);
    queue->count++;
    return TC_IMPL_OK;
}

static TcImplError input_queue_add(TcInputQueue *queue, const char *path) {
    return input_queue_add_mode(queue, path, NULL, NULL, NULL);
}

static TcImplError input_queue_add_checked(TcInputQueue *queue, const char *path,
                                           const struct stat *identity,
                                           const char *resolved_path, int *found) {
    return input_queue_add_mode(queue, path, identity, resolved_path, found);
}

static TcImplError scan_import_tokens(const TcLexResult *lexed, size_t import_index,
                                      TcArena *arena,
                                      int importer_parent_fd,
                                      const char *importer_path,
                                      const TcAotRoots *roots,
                                      const struct stat *identity,
                                      const char *output_path,
                                      TcInputQueue *queue) {
    TcImplError impl = TC_IMPL_OK;
    if (import_index + 1u < lexed->count &&
        tc_lex_token_at(lexed, import_index)->kind == TC_TOK_IMPORT &&
        tc_lex_token_at(lexed, import_index + 1u)->kind == TC_TOK_IDENT) {
        const char *components[TC_FRONTEND_MAX_MODULE_COMPONENTS];
        size_t ncomponents = 0u;
        size_t token_index = import_index + 1u;
        int valid = 1;
        while (token_index < lexed->count) {
            const TcToken *component = tc_lex_token_at(lexed, token_index);
            if (component->kind != TC_TOK_IDENT ||
                ncomponents >= TC_FRONTEND_MAX_MODULE_COMPONENTS) {
                valid = 0;
                break;
            }
            components[ncomponents++] = component->text;
            token_index++;
            if (token_index < lexed->count &&
                tc_lex_token_at(lexed, token_index)->kind == TC_TOK_DOT) {
                token_index++;
                continue;
            }
            break;
        }
        if (valid && ncomponents != 0u) {
            int resolved_fd = -1;
            int resolved_parent_fd = -1;
            const char *resolved = NULL;
            const char *resolved_identity = NULL;
            const char *failed_candidate = NULL;
            const char *package_path = NULL;
            int status;
            if (ncomponents > 1u || strcmp(components[0], "std") == 0) {
                if (ncomponents > 1u && strcmp(components[0], "std") != 0 &&
                    roots != NULL && roots->implicit_source_error != TC_IMPL_OK) {
                    return roots->implicit_source_error;
                }
                status = tc_module_resolve_dotted_at_fd(
                    arena, importer_parent_fd, importer_path, components,
                    ncomponents, roots != NULL ? roots->source_roots : NULL,
                    roots != NULL ? roots->source_fds : NULL,
                    roots != NULL ? roots->nsource_roots : 0u,
                    roots != NULL ? roots->implicit_source_root : NULL,
                    roots != NULL ? roots->implicit_source_fd : -1,
                    roots != NULL ? roots->implicit_source_first : 0,
                    roots != NULL ? roots->stdlib_root : NULL,
                    roots != NULL ? roots->stdlib_fd : -1, &resolved_fd,
                    &resolved, &resolved_identity, &failed_candidate,
                    &resolved_parent_fd, &package_path);
            } else {
                status = tc_module_resolve_import_at_fd(
                    arena, importer_parent_fd, importer_path, components[0],
                    roots != NULL ? roots->include_roots : NULL,
                    roots != NULL ? roots->include_fds : NULL,
                    roots != NULL ? roots->ninclude_roots : 0u, &resolved_fd,
                    &resolved, &resolved_identity, &failed_candidate,
                    &resolved_parent_fd);
            }
            if (status < 0) {
                if (status == -2 && failed_candidate != NULL) {
                    int found = 0;
                    impl = input_queue_add_checked(queue, failed_candidate,
                                                   identity, output_path,
                                                   &found);
                    if (impl != TC_IMPL_OK) {
                        return impl;
                    }
                } else {
                    return status == -1 ? TC_IMPL_OOM : TC_IMPL_IO;
                }
            }
            if (status == 1) {
                int found = 0;
                impl = input_queue_add_checked(queue, resolved, identity,
                                               output_path, &found);
            }
            if (resolved_fd >= 0) {
                (void)close(resolved_fd);
            }
            if (resolved_parent_fd >= 0) {
                (void)close(resolved_parent_fd);
            }
        }
    }
    return impl;
}

static int aot_raw_line_ends(const uint8_t *bytes, size_t size) {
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

static TcImplError scan_imports_fallback(const uint8_t *bytes, size_t size,
                                         TcArena *arena, int importer_parent_fd,
                                         const char *importer_path,
                                         const TcAotRoots *roots,
                                         const struct stat *identity,
                                         const char *output_path,
                                         TcInputQueue *queue) {
    size_t offset = 0u;
    int raw_asm = 0;
    while (offset < size) {
        size_t chunk_start = offset;
        size_t end = offset;
        size_t chunk_end;
        size_t content_end;
        TcLexResult lexed;
        size_t i;
        TcImplError impl = TC_IMPL_OK;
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
            if (aot_raw_line_ends(bytes + chunk_start, content_end - chunk_start)) {
                raw_asm = 0;
            }
            offset = chunk_end;
            continue;
        }
        memset(&lexed, 0, sizeof(lexed));
        if (tc_lex("", bytes + chunk_start, chunk_end - chunk_start,
                   arena, &lexed) != 0) {
            return lexed.impl != TC_IMPL_OK ? lexed.impl : TC_IMPL_INTERNAL;
        }
        for (i = 0u; i + 1u < lexed.count; i++) {
            const TcToken *token = tc_lex_token_at(&lexed, i);
            if (token->kind == TC_TOK_IMPORT &&
                (i == 0u || tc_lex_token_at(&lexed, i - 1u)->kind == TC_TOK_NL)) {
                impl = scan_import_tokens(&lexed, i, arena, importer_parent_fd,
                                          importer_path, roots, identity,
                                          output_path, queue);
                if (impl != TC_IMPL_OK) {
                    return impl;
                }
            }
        }
        if (!lexed.has_diag) {
            int candidate = 0;
            for (i = 0u; i < lexed.count; i++) {
                const TcToken *token = tc_lex_token_at(&lexed, i);
                if (token->kind == TC_TOK_IDENT && token->text != NULL &&
                    strcmp(token->text, "asm") == 0 && i > 0u &&
                    i + 2u < lexed.count &&
                    tc_lex_token_at(&lexed, i - 1u)->kind == TC_TOK_EQ &&
                    tc_lex_token_at(&lexed, i + 1u)->kind == TC_TOK_DOT &&
                    tc_lex_token_at(&lexed, i + 2u)->kind == TC_TOK_IDENT) {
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
    return TC_IMPL_OK;
}

static TcImplError scan_imports_fd(int fd, const char *path,
                                   const TcAotRoots *roots,
                                   const struct stat *identity,
                                   const char *output_path,
                                   TcInputQueue *queue) {
    TcSourceBytes source;
    TcArena arena;
    TcLexResult lexed;
    TcStringPool strings;
    int parent_fd = -1;
    size_t i;
    TcImplError impl;
    memset(&source, 0, sizeof(source));
    memset(&lexed, 0, sizeof(lexed));
    tc_arena_init(&arena, NULL);
    {
        int status = tc_module_bound_parent(fd, path, &parent_fd);
        if (status < 0) {
            (void)close(fd);
            tc_arena_destroy(&arena);
            return TC_IMPL_OOM;
        }
        if (status != 1) {
            (void)close(fd);
            tc_arena_destroy(&arena);
            return TC_IMPL_IO;
        }
    }
    impl = tc_source_read_fd(fd, &source);
    if (impl == TC_IMPL_INTERNAL) {
        if (parent_fd >= 0) {
            (void)close(parent_fd);
        }
        tc_arena_destroy(&arena);
        return TC_IMPL_OK;
    }
    if (impl != TC_IMPL_OK) {
        if (parent_fd >= 0) {
            (void)close(parent_fd);
        }
        tc_arena_destroy(&arena);
        return impl;
    }
#ifdef TC_FRONTEND_MEMORY_STATS
    {
        size_t line;
        for (line = 0u; line < source.size; line++) {
            if (source.bytes[line] == '\n' || source.bytes[line] == '\r') {
                tc_mem_stats_preflight_line();
            }
        }
    }
#endif
    tc_string_pool_init(&strings, &arena);
    if (tc_lex_intern_conditional(path, source.bytes, source.size, &arena,
                                  &strings,
                                  roots != NULL ? roots->conditions : NULL,
                                  &lexed) != 0 || lexed.has_diag) {
        if (lexed.impl == TC_IMPL_OOM) {
            impl = TC_IMPL_OOM;
            goto done;
        }
        tc_arena_destroy(&arena);
        tc_arena_init(&arena, NULL);
        impl = scan_imports_fallback(source.bytes, source.size, &arena,
                                     parent_fd, path, roots, identity,
                                     output_path, queue);
        goto done;
    }
    {
        size_t index = input_queue_index(queue, path);
        if (index == SIZE_MAX) {
            impl = TC_IMPL_INTERNAL;
            goto done;
        }
        queue->selected_hashes[index] = lexed.selected_token_hash;
    }
    for (i = 0u; i + 1u < lexed.count; i++) {
        const TcToken *token = tc_lex_token_at(&lexed, i);
        if (token->kind == TC_TOK_IMPORT &&
            (i == 0u || tc_lex_token_at(&lexed, i - 1u)->kind == TC_TOK_NL)) {
            impl = scan_import_tokens(&lexed, i, &arena, parent_fd, path,
                                      roots, identity, output_path, queue);
            if (impl != TC_IMPL_OK) {
                break;
            }
        }
    }
done:
    if (parent_fd >= 0) {
        (void)close(parent_fd);
    }
    tc_source_free(&source);
    tc_arena_destroy(&arena);
    return impl;
}

static TcImplError check_potential_inputs(const struct stat *identity,
                                          const char *resolved_path,
                                          const TcAnalysis *analysis,
                                          const char *source,
                                          const char *const *include_roots,
                                          size_t ninclude_roots,
                                          const TcAotRoots *roots,
                                          int follow_imports) {
    TcInputQueue queue;
    TcAotRoots effective_roots;
    size_t i;
    TcImplError impl = TC_IMPL_OK;
#ifdef TC_FRONTEND_MEMORY_STATS
    TcMemStage previous_stage = tc_mem_stats_stage();
    tc_mem_stats_set_stage(TC_MEM_STAGE_DRIVER_PREFLIGHT);
#endif
    if (roots == NULL ||
        (roots->nsource_roots == 0u && roots->ninclude_roots == 0u &&
         roots->implicit_source_root == NULL && roots->stdlib_root == NULL)) {
        memset(&effective_roots, 0, sizeof(effective_roots));
        effective_roots.implicit_source_fd = -1;
        effective_roots.stdlib_fd = -1;
        effective_roots.include_roots = include_roots;
        effective_roots.ninclude_roots = ninclude_roots;
        roots = &effective_roots;
    }
    memset(&queue, 0, sizeof(queue));
    impl = input_queue_add(&queue, source);
    if (impl == TC_IMPL_OK) {
        for (i = 0u; i < tc_analysis_input_count(analysis); i++) {
            impl = input_queue_add(&queue,
                                   tc_analysis_input_path(analysis, i));
            if (impl != TC_IMPL_OK) {
                break;
            }
        }
    }
    for (i = 0u; impl == TC_IMPL_OK && i < queue.count; i++) {
        struct stat st;
        int input_fd = tc_fd_open(queue.paths[i],
                                  O_RDONLY | O_NONBLOCK | O_CLOEXEC, 0);
        if (input_fd < 0) {
            impl = open_error();
            break;
        }
        if (fstat(input_fd, &st) != 0) {
            impl = open_error();
            close(input_fd);
            break;
        }
        if (same_identity(&st, identity) ||
            !same_identity(&st, &queue.identities[i])) {
            close(input_fd);
            impl = TC_IMPL_USAGE;
            break;
        }
        if (follow_imports) {
            impl = scan_imports_fd(input_fd, queue.paths[i], roots, identity,
                                   resolved_path, &queue);
        } else {
            close(input_fd);
        }
    }
    if (impl == TC_IMPL_OK && analysis != NULL && follow_imports) {
        for (i = 0u; i < tc_analysis_input_count(analysis); i++) {
            const char *path = tc_analysis_input_path(analysis, i);
            size_t index = path == NULL ? SIZE_MAX : input_queue_index(&queue, path);
            uint64_t expected = tc_analysis_input_selected_hash(analysis, i);
            if (expected == 0u) {
                continue;
            }
            if (index == SIZE_MAX ||
                queue.selected_hashes[index] != expected) {
                impl = TC_IMPL_INTERNAL;
                break;
            }
        }
    }
    input_queue_destroy(&queue);
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_set_stage(previous_stage);
#endif
    return impl;
}

#ifdef TC_FRONTEND_MEMORY_STATS
TcImplError tc_aot_mem_probe_preflight(const char *source,
                                       const char *const *include_roots,
                                       size_t ninclude_roots) {
    struct stat identity;
    if (source == NULL) {
        return TC_IMPL_IO;
    }
    memset(&identity, 0, sizeof(identity));
    return check_potential_inputs(&identity, NULL, NULL, source, include_roots,
                                  ninclude_roots, NULL, 1);
}
#endif

static TcImplError check_output_identity(const TcAotStdio *stdio,
                                         const TcAnalysis *analysis,
                                         TcAnalysisStatus analysis_status,
                                         const char *const *extra_inputs,
                                         size_t nextra_inputs,
                                         const char *source,
                                         const char *const *include_roots,
                                         size_t ninclude_roots,
                                         const struct stat *identity,
                                         const char *resolved_path) {
    TcImplError impl;
    size_t i;
    if (stdio->descriptors[0].open &&
        same_identity(identity, &stdio->descriptors[0].identity)) {
        return TC_IMPL_USAGE;
    }
    if (stdio->descriptors[2].open &&
        same_identity(identity, &stdio->descriptors[2].identity)) {
        return TC_IMPL_USAGE;
    }
    if (source != NULL) {
        int matches;
        impl = input_matches(source, identity, resolved_path, &matches);
        if (impl != TC_IMPL_OK) {
            return impl;
        }
        if (matches) {
            return TC_IMPL_USAGE;
        }
    }
    for (i = 0u; i < input_count(analysis, nextra_inputs); i++) {
        const char *path = input_path(analysis, extra_inputs, i);
        int matches;
        if (path == NULL) {
            return TC_IMPL_INTERNAL;
        }
        impl = input_matches(path, identity, resolved_path, &matches);
        if (impl != TC_IMPL_OK) {
            return impl;
        }
        if (matches) {
            return TC_IMPL_USAGE;
        }
    }
    if (analysis_status != TC_ANALYSIS_OK) {
        impl = check_potential_inputs(identity, resolved_path, analysis, source,
                                      include_roots, ninclude_roots,
                                      &stdio->roots, 1);
        if (impl != TC_IMPL_OK) {
            return impl;
        }
    }
    return TC_IMPL_OK;
}

static int stdout_alias_path(const char *path) {
    return strcmp(path, "/dev/stdout") == 0 || strcmp(path, "/dev/fd/1") == 0;
}

/* Descriptor aliases can report synthetic stat identities on macOS. */
static TcImplError stdout_alias_identity(const TcAotStdio *stdio,
                                         const char *path, struct stat *identity,
                                         int *matches) {
    int fd;
    *matches = 0;
    if (!stdio->descriptors[1].open) {
        return TC_IMPL_IO;
    }
    fd = tc_fd_open(path, O_WRONLY | O_NONBLOCK | O_CLOEXEC, 0);
    if (fd < 0) {
        return open_error();
    }
    if (fstat(fd, identity) != 0) {
        TcImplError impl = open_error();
        close(fd);
        return impl;
    }
    close(fd);
    *matches = same_identity(identity, &stdio->descriptors[1].identity);
    return TC_IMPL_OK;
}

static TcImplError resolve_output_path(const char *path, char **out) {
    char *absolute = NULL;
    char *target = NULL;
    char *resolved = NULL;
    size_t links = 0u;
    int missing = 0;
    TcImplError impl;
    *out = NULL;
    impl = tc_path_absolute(path, &absolute);
    if (impl != TC_IMPL_OK) {
        return impl;
    }
    if (stdout_alias_path(absolute)) {
        *out = absolute;
        return TC_IMPL_OK;
    }
    {
        struct stat target_stat;
        struct stat resolved_stat;
        if (stat(absolute, &target_stat) == 0) {
            if (!S_ISREG(target_stat.st_mode)) {
                *out = absolute;
                return TC_IMPL_OK;
            }
            resolved = realpath(absolute, NULL);
            if (resolved == NULL) {
                free(absolute);
                return errno == ENOMEM ? TC_IMPL_OOM
                       : errno == ELOOP ? TC_IMPL_USAGE : TC_IMPL_IO;
            }
            if (stat(resolved, &resolved_stat) != 0) {
                free(resolved);
                free(absolute);
                return TC_IMPL_IO;
            }
            if (!same_identity(&target_stat, &resolved_stat)) {
                free(resolved);
                free(absolute);
                return TC_IMPL_IO;
            }
            free(absolute);
            *out = resolved;
            return TC_IMPL_OK;
        }
    }
    for (;;) {
        struct stat st;
        ssize_t length;
        size_t capacity = 256u;
        if (lstat(absolute, &st) != 0) {
            if (errno == ELOOP || errno == ENAMETOOLONG) {
                free(absolute);
                return TC_IMPL_USAGE;
            }
            if (errno != ENOENT && errno != ENOTDIR) {
                impl = errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
                free(absolute);
                return impl;
            }
            break;
        }
        if (!S_ISLNK(st.st_mode)) {
            break;
        }
        if (++links > 40u) {
            free(absolute);
            return TC_IMPL_USAGE;
        }
        for (;;) {
            target = (char *)malloc(capacity + 1u);
            if (target == NULL) {
                free(absolute);
                return TC_IMPL_OOM;
            }
            length = readlink(absolute, target, capacity);
            if (length < 0) {
                free(target);
                free(absolute);
                return open_error();
            }
            if ((size_t)length < capacity) {
                target[length] = '\0';
                break;
            }
            free(target);
            if (capacity > SIZE_MAX / 2u - 1u) {
                free(absolute);
                return TC_IMPL_OOM;
            }
            capacity *= 2u;
        }
        if (target[0] == '/') {
            free(absolute);
            absolute = target;
        } else {
            char *directory = NULL;
            char *joined;
            impl = tc_path_directory(absolute, &directory);
            if (impl != TC_IMPL_OK) {
                free(target);
                free(absolute);
                return impl;
            }
            joined = tc_path_join(directory, target);
            free(directory);
            free(target);
            free(absolute);
            if (joined == NULL) {
                return TC_IMPL_OOM;
            }
            absolute = joined;
        }
        target = NULL;
    }
    impl = tc_path_resolve(absolute, 0, &resolved, &missing);
    free(absolute);
    if (impl != TC_IMPL_OK) {
        return impl;
    }
    (void)missing;
    *out = resolved;
    return TC_IMPL_OK;
}

static int open_output_fd(const char *path, int flags, int created,
                          TcAotOutput *output) {
    int fd = tc_fd_open(path, flags, 0666);
    int error_number;
    if (fd < 0) {
        return -1;
    }
    output->created = created;
    if (fstat(fd, &output->identity) != 0) {
        struct stat st;
        error_number = errno;
        if (created && lstat(path, &st) == 0) {
            output->identity = st;
        }
        close(fd);
        errno = error_number;
        return -1;
    }
    output->fd = tc_fd_relocate(fd);
    return output->fd;
}

FILE *tc_aot_output_stage(TcAotOutput *output, int executable) {
    struct stat current;
    char *temporary;
    int fd;
    mode_t mode;
    if (output == NULL || output->path == NULL || output->streaming ||
        output->staging_fd >= 0 || output->fd < 0 ||
        fstat(output->fd, &current) != 0 ||
        !same_identity(&current, &output->identity) || !S_ISREG(current.st_mode)) {
        return NULL;
    }
    {
        const char *slash = strrchr(output->path, '/');
        size_t directory_length = slash != NULL
                                      ? (size_t)(slash - output->path) + 1u
                                      : 0u;
        static const char suffix[] = ".tc-tmp-XXXXXX";
        if (directory_length > SIZE_MAX - sizeof(suffix) - 1u) {
            return NULL;
        }
        temporary = (char *)malloc(directory_length + sizeof(suffix) + 1u);
        if (temporary == NULL) {
            return NULL;
        }
        if (directory_length != 0u) {
            memcpy(temporary, output->path, directory_length);
        } else {
            temporary[directory_length++] = '.';
        }
        memcpy(temporary + directory_length, suffix, sizeof(suffix));
    }
    fd = tc_fd_relocate(mkstemp(temporary));
    if (fd < 0) {
        free(temporary);
        return NULL;
    }
    mode = (mode_t)(current.st_mode & 0777);
    if (executable) {
        /* Add execute permission where the corresponding read bit survived
         * the creation umask; do not widen a private artifact. */
        if ((mode & 0400) != 0) {
            mode |= 0100;
        }
        if ((mode & 0040) != 0) {
            mode |= 0010;
        }
        if ((mode & 0004) != 0) {
            mode |= 0001;
        }
    }
    if (fchmod(fd, mode) != 0) {
        int error_number = errno;
        close(fd);
        unlink(temporary);
        free(temporary);
        errno = error_number;
        return NULL;
    }
    if (fstat(fd, &output->staging_identity) != 0) {
        int error_number = errno;
        close(fd);
        unlink(temporary);
        free(temporary);
        errno = error_number;
        return NULL;
    }
    output->staging_fd = fd;
    output->staging_path = temporary;
    return fdopen(fd, "wb");
}

TcImplError tc_aot_output_commit(TcAotOutput *output) {
    struct stat staged;
    struct stat target;
    struct stat current_staging;
    struct stat reserved;
    if (output == NULL || output->staging_path == NULL || output->fd < 0 ||
        lstat(output->staging_path, &staged) != 0 ||
        !S_ISREG(staged.st_mode) ||
        !same_identity(&staged, &output->staging_identity)) {
        return TC_IMPL_IO;
    }
    if (fstat(output->fd, &reserved) != 0 ||
        !same_identity(&reserved, &output->identity) ||
        lstat(output->staging_path, &current_staging) != 0 ||
        !same_identity(&current_staging, &staged) ||
        lstat(output->path, &target) != 0 ||
        !same_identity(&target, &output->identity)) {
        return TC_IMPL_IO;
    }
    if (close(output->fd) != 0) {
        output->fd = -1;
        return TC_IMPL_IO;
    }
    output->fd = -1;
    if (rename(output->staging_path, output->path) != 0) {
        return TC_IMPL_IO;
    }
    free(output->staging_path);
    output->staging_path = NULL;
    output->created = 0;
    output->streaming = 0;
    return TC_IMPL_OK;
}

static TcImplError preflight_one_output(const TcAotStdio *stdio,
                                        const TcAnalysis *analysis,
                                        TcAnalysisStatus analysis_status,
                                        const char *path,
                                        const char *const *extra_inputs,
                                        size_t nextra_inputs,
                                        const char *source,
                                        const char *const *include_roots,
                                        size_t ninclude_roots,
                                        TcAotOutput *output, int create_output,
                                        int allow_stdout) {
    struct stat path_stat;
    struct stat opened;
    int exists;
    int stdout_alias = 0;
    TcImplError impl;
    /* Prescan owns output->path. */
    output->fd = -1;
    output->staging_fd = -1;
    output->streaming = 0;
    output->created = 0;
    memset(&output->identity, 0, sizeof(output->identity));
    if (analysis_status != TC_ANALYSIS_OK && stdio->descriptors[2].open) {
        impl = check_potential_inputs(&stdio->descriptors[2].identity, NULL,
                                      analysis, source, include_roots,
                                      ninclude_roots, &stdio->roots, 1);
        if (impl != TC_IMPL_OK) {
            return impl;
        }
    }
    if (path == NULL) {
        if (!allow_stdout) {
            return TC_IMPL_OK;
        }
        return check_output_identity(stdio, analysis, analysis_status,
                                     extra_inputs, nextra_inputs, source,
                                     include_roots, ninclude_roots,
                                     &stdio->descriptors[1].identity, NULL);
    }
    if (output->path == NULL) {
        impl = resolve_output_path(path, &output->path);
        if (impl != TC_IMPL_OK) {
            return impl;
        }
    }
    if (allow_stdout && stdout_alias_path(output->path)) {
        int matches;
        impl = stdout_alias_identity(stdio, output->path, &path_stat, &matches);
        if (impl != TC_IMPL_OK) {
            return impl;
        }
        if (!matches) {
            return TC_IMPL_USAGE;
        }
        exists = 1;
    } else {
        exists = stat(output->path, &path_stat) == 0;
    }
    if (!exists) {
        if (errno == ELOOP) {
            return TC_IMPL_USAGE;
        }
        if (errno != ENOENT && errno != ENOTDIR) {
            return open_error();
        }
        if (!create_output) {
            return TC_IMPL_OK;
        }
    } else if (allow_stdout && stdio->descriptors[1].open &&
               !S_ISDIR(path_stat.st_mode) && !S_ISSOCK(path_stat.st_mode) &&
               same_identity(&path_stat, &stdio->descriptors[1].identity)) {
        output->fd = fcntl(STDOUT_FILENO, F_DUPFD_CLOEXEC,
                           STDERR_FILENO + 1);
        if (output->fd < 0) {
            return TC_IMPL_IO;
        }
        if (fstat(output->fd, &opened) != 0) {
            TcImplError cleanup = discard_output(output);
            return cleanup != TC_IMPL_OK ? cleanup : TC_IMPL_IO;
        }
        output->identity = opened;
        output->streaming = 1;
        stdout_alias = 1;
    } else if (!S_ISREG(path_stat.st_mode)) {
        if (S_ISDIR(path_stat.st_mode) || S_ISSOCK(path_stat.st_mode) ||
            !allow_stdout || !stdio->descriptors[1].open) {
            return TC_IMPL_USAGE;
        }
        if (open_output_fd(output->path,
                           O_WRONLY | O_NONBLOCK | O_CLOEXEC, 0,
                           output) < 0) {
            return errno == ENXIO ? TC_IMPL_USAGE : open_error();
        }
        if (fstat(output->fd, &opened) != 0) {
            TcImplError cleanup = discard_output(output);
            return cleanup != TC_IMPL_OK ? cleanup : TC_IMPL_IO;
        }
        if (!same_identity(&opened, &stdio->descriptors[1].identity)) {
            TcImplError cleanup = discard_output(output);
            return cleanup != TC_IMPL_OK ? cleanup : TC_IMPL_USAGE;
        }
        output->identity = opened;
        output->streaming = 1;
        stdout_alias = 1;
    }
    if (!stdout_alias) {
        int flags = O_WRONLY | O_NONBLOCK | O_CLOEXEC;
        if (!exists && create_output) {
            flags |= O_CREAT | O_EXCL | O_NOFOLLOW;
        }
        if (open_output_fd(output->path, flags, !exists && create_output,
                           output) < 0 && create_output && !exists &&
            errno == EEXIST) {
            exists = stat(output->path, &path_stat) == 0;
            if (!exists || !S_ISREG(path_stat.st_mode)) {
                return exists ? TC_IMPL_USAGE
                              : (errno == ELOOP ? TC_IMPL_USAGE : open_error());
            }
            if (open_output_fd(output->path,
                               O_WRONLY | O_NONBLOCK | O_CLOEXEC, 0, output) < 0) {
                return open_error();
            }
        }
        if (output->fd < 0) {
            if (!exists && create_output && output->created) {
                impl = discard_output(output);
                return impl != TC_IMPL_OK ? impl : open_error();
            }
            return exists || create_output ? open_error() : TC_IMPL_OK;
        }
        if (!S_ISREG(output->identity.st_mode) ||
            (exists && !same_identity(&output->identity, &path_stat))) {
            impl = discard_output(output);
            return impl != TC_IMPL_OK ? impl : TC_IMPL_IO;
        }
    }
    impl = check_output_identity(stdio, analysis, analysis_status, extra_inputs,
                                 nextra_inputs, source, include_roots,
                                 ninclude_roots, &output->identity, output->path);
    if (impl == TC_IMPL_OK && !allow_stdout && stdio->descriptors[1].open &&
        same_identity(&output->identity, &stdio->descriptors[1].identity)) {
        impl = TC_IMPL_USAGE;
    }
    if (impl != TC_IMPL_OK) {
        TcImplError cleanup = discard_output(output);
        return cleanup != TC_IMPL_OK ? cleanup : impl;
    }
    if (!create_output) {
        return discard_output(output);
    }
    return TC_IMPL_OK;
}

TcImplError tc_aot_driver_stderr_guard(const TcAotStdio *stdio,
                                       const TcAnalysis *analysis,
                                       TcAnalysisStatus analysis_status,
                                       const char *const *extra_inputs,
                                       size_t nextra_inputs,
                                       const char *source,
                                       const char *const *include_roots,
                                       size_t ninclude_roots) {
    TcImplError impl = check_stdio(stdio, analysis, extra_inputs, nextra_inputs,
                                   0);
    if (impl != TC_IMPL_OK || analysis_status == TC_ANALYSIS_OK ||
        !stdio->descriptors[2].open) {
        return impl;
    }
    return check_potential_inputs(&stdio->descriptors[2].identity, NULL, analysis,
                                  source, include_roots, ninclude_roots,
                                  &stdio->roots, 1);
}

TcImplError tc_aot_driver_guard_source(const TcAotStdio *stdio,
                                       const char *source,
                                       const char *const *include_roots,
                                       size_t ninclude_roots) {
    size_t descriptor;
    if (stdio == NULL || source == NULL) {
        return TC_IMPL_OK;
    }
    for (descriptor = 1u; descriptor <= 2u; descriptor++) {
        if (stdio->descriptors[descriptor].open) {
            TcImplError impl = check_potential_inputs(
                &stdio->descriptors[descriptor].identity, NULL, NULL, source,
                include_roots, ninclude_roots, &stdio->roots, 1);
            if (impl != TC_IMPL_OK) {
                return impl;
            }
        }
    }
    return TC_IMPL_OK;
}

TcImplError tc_aot_driver_guard(const TcAotStdio *stdio,
                                const TcAnalysis *analysis,
                                TcAnalysisStatus analysis_status,
                                const TcCliOptions *options,
                                const char *const *extra_inputs,
                                size_t nextra_inputs,
                                const char *source,
                                const char *const *include_roots,
                                size_t ninclude_roots,
                                int aot,
                                int create_output) {
    if (!aot) {
        TcImplError impl = check_stdio(stdio, analysis, extra_inputs,
                                       nextra_inputs, 1);
        size_t descriptor;
        if (impl != TC_IMPL_OK || analysis_status == TC_ANALYSIS_OK) {
            return impl;
        }
        for (descriptor = 1u; descriptor <= 2u; descriptor++) {
            if (stdio->descriptors[descriptor].open) {
                impl = check_potential_inputs(
                    &stdio->descriptors[descriptor].identity, NULL, analysis,
                    source, include_roots, ninclude_roots, &stdio->roots, 1);
                if (impl != TC_IMPL_OK) {
                    return impl;
                }
            }
        }
        return TC_IMPL_OK;
    }
    {
        TcAotOutput output = {0};
        TcImplError impl;
        TcImplError cleanup;
        output.fd = -1;
        output.staging_fd = -1;
        impl = check_stdio(stdio, analysis, extra_inputs, nextra_inputs, 0);
        if (impl == TC_IMPL_OK) {
            impl = preflight_one_output(
                stdio, analysis, analysis_status, options->output, extra_inputs,
                nextra_inputs, source, include_roots, ninclude_roots, &output,
                create_output, 1);
        }
        cleanup = discard_output(&output);
        return cleanup != TC_IMPL_OK ? cleanup : impl;
    }
}

void tc_aot_outputs_init(TcAotOutputs *outputs) {
    size_t i;
    if (outputs == NULL) {
        return;
    }
    memset(outputs, 0, sizeof(*outputs));
    for (i = 0u; i < TC_AOT_OUTPUT_COUNT; i++) {
        outputs->output[i].fd = -1;
        outputs->output[i].staging_fd = -1;
    }
    for (i = 0u; i < sizeof(outputs->resource_fd) /
                      sizeof(outputs->resource_fd[0]); i++) {
        outputs->resource_fd[i] = -1;
    }
}

TcImplError tc_aot_outputs_discard(TcAotOutputs *outputs) {
    TcImplError first = TC_IMPL_OK;
    size_t i;
    if (outputs == NULL) {
        return TC_IMPL_OK;
    }
    for (i = 0u; i < TC_AOT_OUTPUT_COUNT; i++) {
        TcImplError impl = discard_output(&outputs->output[i]);
        if (first == TC_IMPL_OK && impl != TC_IMPL_OK) {
            first = impl;
        }
    }
    for (i = 0u; i < outputs->resource_count; i++) {
        free(outputs->resources[i]);
        outputs->resources[i] = NULL;
    }
    outputs->resource_count = 0u;
    for (i = 0u; i < sizeof(outputs->resource_fd) /
                      sizeof(outputs->resource_fd[0]); i++) {
        if (outputs->resource_fd[i] >= 0 && close(outputs->resource_fd[i]) != 0 &&
            first == TC_IMPL_OK) {
            first = open_error();
        }
        outputs->resource_fd[i] = -1;
    }
    return first;
}

TcImplError tc_aot_outputs_release(TcAotOutputs *outputs) {
    size_t i;
    if (outputs == NULL) {
        return TC_IMPL_OK;
    }
    for (i = 0u; i < TC_AOT_OUTPUT_COUNT; i++) {
        outputs->output[i].created = 0;
    }
    return tc_aot_outputs_discard(outputs);
}

TcImplError tc_aot_outputs_release_observations(TcAotOutputs *outputs) {
    size_t i;
    TcImplError impl = TC_IMPL_OK;
    if (outputs == NULL) {
        return TC_IMPL_OK;
    }
    for (i = TC_AOT_OUTPUT_DUMP; i <= TC_AOT_OUTPUT_GDB_ELF; i++) {
        TcAotOutput *output = &outputs->output[i];
        TcImplError current = discard_output(output);
        if (impl == TC_IMPL_OK && current != TC_IMPL_OK) {
            impl = current;
        }
    }
    return impl;
}

static int outputs_alias(const TcAotOutput *left, const TcAotOutput *right) {
    if (left->path == NULL || right->path == NULL) {
        return left->path == NULL && right->path == NULL;
    }
    if (left->fd >= 0 && right->fd >= 0) {
        return same_identity(&left->identity, &right->identity);
    }
    return strcmp(left->path, right->path) == 0;
}

TcImplError tc_aot_outputs_verify(const TcAotStdio *stdio,
                                  const TcAnalysis *analysis,
                                  const char *const *extra_inputs,
                                  size_t nextra_inputs,
                                  int aot,
                                  const TcAotOutputs *outputs) {
    TcImplError impl;
    size_t i;
    if (stdio == NULL || analysis == NULL || outputs == NULL ||
        (nextra_inputs != 0u && extra_inputs == NULL)) {
        return TC_IMPL_INTERNAL;
    }
    impl = check_stdio(stdio, analysis, extra_inputs, nextra_inputs, !aot);
    if (impl != TC_IMPL_OK) {
        return impl;
    }
    for (i = 0u; i < outputs->resource_count; i++) {
        size_t descriptor;
        for (descriptor = 0u; descriptor < 3u; descriptor++) {
            int matches;
            if (!stdio->descriptors[descriptor].open) {
                continue;
            }
            if (outputs->resource_fd[i] >= 0 &&
                same_identity(&outputs->resource_identity[i],
                              &stdio->descriptors[descriptor].identity)) {
                return TC_IMPL_USAGE;
            }
            impl = input_matches(outputs->resources[i],
                                 &stdio->descriptors[descriptor].identity,
                                 NULL, &matches);
            if (impl != TC_IMPL_OK || matches) {
                return impl != TC_IMPL_OK ? impl : TC_IMPL_USAGE;
            }
        }
    }
    for (i = 0u; i < TC_AOT_OUTPUT_COUNT; i++) {
        const TcAotOutput *output = &outputs->output[i];
        struct stat current;
        size_t j;
        if (output->path == NULL) {
            continue;
        }
        if (output->fd < 0 || fstat(output->fd, &current) != 0 ||
            !same_identity(&current, &output->identity) ||
            (!S_ISREG(current.st_mode) &&
             !(i == TC_AOT_OUTPUT_RESULT && stdio->descriptors[1].open &&
               same_identity(&current, &stdio->descriptors[1].identity)))) {
            return TC_IMPL_IO;
        }
        impl = check_output_identity(stdio, analysis, TC_ANALYSIS_OK,
                                     extra_inputs, nextra_inputs, NULL, NULL, 0u,
                                     &output->identity, output->path);
        if (impl != TC_IMPL_OK) {
            return impl;
        }
        for (j = 0u; j < outputs->resource_count; j++) {
            int matches = strcmp(outputs->resources[j], output->path) == 0 ||
                          (outputs->resource_fd[j] >= 0 &&
                           same_identity(&outputs->resource_identity[j],
                                         &output->identity));
            if (matches) {
                return TC_IMPL_USAGE;
            }
        }
        for (j = 0u; j < i; j++) {
            if (outputs_alias(output, &outputs->output[j])) {
                return TC_IMPL_USAGE;
            }
        }
    }
    return TC_IMPL_OK;
}

static TcImplError prescan_output_targets(const TcAotStdio *stdio,
                                          const TcAnalysis *analysis,
                                          TcAnalysisStatus analysis_status,
                                          const char *const *extra_inputs,
                                          size_t nextra_inputs,
                                          const char *source,
                                          const char *const *include_roots,
                                          size_t ninclude_roots,
                                          const char *const *paths,
                                          const int *enabled,
                                          TcAotOutputs *outputs) {
    size_t i;
    for (i = 0u; i < TC_AOT_OUTPUT_COUNT; i++) {
        TcAotOutput *output = &outputs->output[i];
        struct stat st;
        int exists;
        TcImplError impl;
        size_t j;
        if (!enabled[i] || paths[i] == NULL) {
            continue;
        }
        impl = resolve_output_path(paths[i], &output->path);
        if (impl != TC_IMPL_OK) {
            return impl;
        }
        if (i == TC_AOT_OUTPUT_RESULT && stdout_alias_path(output->path)) {
            int matches;
            impl = stdout_alias_identity(stdio, output->path, &st, &matches);
            if (impl != TC_IMPL_OK) {
                return impl;
            }
            if (!matches) {
                return TC_IMPL_USAGE;
            }
            exists = 1;
        } else {
            exists = stat(output->path, &st) == 0;
        }
        if (!exists) {
            if (errno != ENOENT && errno != ENOTDIR) {
                return errno == ELOOP ? TC_IMPL_USAGE : open_error();
            }
            memset(&output->identity, 0, sizeof(output->identity));
        } else {
            output->identity = st;
            if (!S_ISREG(st.st_mode) &&
                !(i == TC_AOT_OUTPUT_RESULT && stdio->descriptors[1].open &&
                  !S_ISDIR(st.st_mode) && !S_ISSOCK(st.st_mode))) {
                return TC_IMPL_USAGE;
            }
            if (i != TC_AOT_OUTPUT_RESULT && stdio->descriptors[1].open &&
                same_identity(&st, &stdio->descriptors[1].identity)) {
                return TC_IMPL_USAGE;
            }
        }
        impl = check_output_identity(stdio, analysis, analysis_status,
                                     extra_inputs, nextra_inputs, source,
                                     include_roots, ninclude_roots,
                                     &output->identity, output->path);
        if (impl != TC_IMPL_OK) {
            return impl;
        }
        for (j = 0u; j < outputs->resource_count; j++) {
            int matches = strcmp(outputs->resources[j], output->path) == 0 ||
                          (outputs->resource_fd[j] >= 0 && exists &&
                           same_identity(&outputs->resource_identity[j], &st));
            if (matches) {
                return TC_IMPL_USAGE;
            }
        }
        for (j = 0u; j < i; j++) {
            const TcAotOutput *prior = &outputs->output[j];
            struct stat prior_st;
            int prior_exists = prior->path != NULL &&
                               stat(prior->path, &prior_st) == 0;
            if (prior->path != NULL &&
                (strcmp(output->path, prior->path) == 0 ||
                 (exists && prior_exists && same_identity(&st, &prior_st)))) {
                return TC_IMPL_USAGE;
            }
        }
    }
    return TC_IMPL_OK;
}

TcImplError tc_aot_outputs_preflight(const TcAotStdio *stdio,
                                     const TcAnalysis *analysis,
                                     TcAnalysisStatus analysis_status,
                                     const TcCliOptions *options,
                                     const char *const *extra_inputs,
                                     size_t nextra_inputs,
                                     const char *source,
                                     const char *const *include_roots,
                                     size_t ninclude_roots,
                                     int aot, int create_result,
                                     TcAotOutputs *outputs) {
    static const size_t slots[] = {
        TC_AOT_OUTPUT_DUMP, TC_AOT_OUTPUT_LINEMAP, TC_AOT_OUTPUT_TRACE,
        TC_AOT_OUTPUT_STATS, TC_AOT_OUTPUT_GDB_ELF, TC_AOT_OUTPUT_RESULT,
        TC_AOT_OUTPUT_OPT_REPORT
    };
    const char *paths[TC_AOT_OUTPUT_COUNT] = { NULL, NULL, NULL,
                                               NULL, NULL, NULL, NULL };
    int enabled[TC_AOT_OUTPUT_COUNT] = { 0, 0, 0, 0, 0, 0, 0 };
    TcImplError impl = TC_IMPL_OK;
    size_t i;
    if (stdio == NULL || options == NULL || outputs == NULL ||
        (nextra_inputs != 0u && extra_inputs == NULL)) {
        return TC_IMPL_INTERNAL;
    }
    tc_aot_outputs_init(outputs);
    if (aot && create_result && options->emit_kind != NULL &&
        (strcmp(options->emit_kind, "elf") == 0 ||
         strcmp(options->emit_kind, "flat") == 0)) {
        impl = prepare_output_resources(options, outputs);
        if (impl != TC_IMPL_OK) {
            TcImplError cleanup = tc_aot_outputs_discard(outputs);
            return cleanup != TC_IMPL_OK ? cleanup : impl;
        }
    }
    impl = check_stdio(stdio, analysis, extra_inputs, nextra_inputs,
                       !aot || (create_result &&
                                (options->output == NULL ||
                                 options->output[0] == '\0')));
    if (impl != TC_IMPL_OK) {
        TcImplError cleanup = tc_aot_outputs_discard(outputs);
        return cleanup != TC_IMPL_OK ? cleanup : impl;
    }
    if (analysis_status != TC_ANALYSIS_OK && stdio->descriptors[2].open) {
        impl = check_potential_inputs(&stdio->descriptors[2].identity, NULL,
                                      analysis, source, include_roots,
                                      ninclude_roots, &stdio->roots,
                                      !options->syntax_only);
        if (impl != TC_IMPL_OK) {
            TcImplError cleanup = tc_aot_outputs_discard(outputs);
            return cleanup != TC_IMPL_OK ? cleanup : impl;
        }
    }
    if (options->dump_ir_seen) {
        paths[TC_AOT_OUTPUT_DUMP] = options->dump_ir[0] != '\0'
                                       ? options->dump_ir : NULL;
        enabled[TC_AOT_OUTPUT_DUMP] = 1;
    }
    if (options->dump_linemap_seen) {
        paths[TC_AOT_OUTPUT_LINEMAP] = options->dump_linemap[0] != '\0'
                                          ? options->dump_linemap : NULL;
        enabled[TC_AOT_OUTPUT_LINEMAP] = 1;
    }
    if (options->trace_seen) {
        paths[TC_AOT_OUTPUT_TRACE] = options->trace_out;
        enabled[TC_AOT_OUTPUT_TRACE] = 1;
    }
    if (options->stats) {
        paths[TC_AOT_OUTPUT_STATS] = options->stats_out;
        enabled[TC_AOT_OUTPUT_STATS] = 1;
    }
    if (options->gdb_elf_out_seen) {
        paths[TC_AOT_OUTPUT_GDB_ELF] = options->gdb_elf_out;
        enabled[TC_AOT_OUTPUT_GDB_ELF] = 1;
    }
    if (options->opt_report_seen) {
        paths[TC_AOT_OUTPUT_OPT_REPORT] = options->opt_report[0] != '\0'
                                               ? options->opt_report : NULL;
        enabled[TC_AOT_OUTPUT_OPT_REPORT] = 1;
    }
    if (aot) {
        paths[TC_AOT_OUTPUT_RESULT] = options->output;
        enabled[TC_AOT_OUTPUT_RESULT] = 1;
    }
    impl = prescan_output_targets(stdio, analysis, analysis_status, extra_inputs,
                                  nextra_inputs, source, include_roots,
                                  ninclude_roots, paths, enabled, outputs);
    if (impl != TC_IMPL_OK) {
        TcImplError cleanup = tc_aot_outputs_discard(outputs);
        return cleanup != TC_IMPL_OK ? cleanup : impl;
    }
    for (i = 0u; i < sizeof(slots) / sizeof(slots[0]); i++) {
        size_t slot = slots[i];
        TcAotOutput *output = &outputs->output[slot];
        size_t j;
        if (!enabled[slot]) {
            continue;
        }
        impl = preflight_one_output(
            stdio, analysis, analysis_status, paths[slot], extra_inputs,
            nextra_inputs, source, include_roots, ninclude_roots, output,
            paths[slot] != NULL || (slot == TC_AOT_OUTPUT_RESULT && create_result),
            slot == TC_AOT_OUTPUT_RESULT);
        if (impl != TC_IMPL_OK) {
            TcImplError cleanup = tc_aot_outputs_discard(outputs);
            return cleanup != TC_IMPL_OK ? cleanup : impl;
        }
        if (paths[slot] != NULL) {
            for (j = 0u; j < slot; j++) {
                if (enabled[j] && paths[j] != NULL &&
                    outputs_alias(output, &outputs->output[j])) {
                    TcImplError cleanup = tc_aot_outputs_discard(outputs);
                    return cleanup != TC_IMPL_OK ? cleanup : TC_IMPL_USAGE;
                }
            }
        }
    }
    return TC_IMPL_OK;
}

static int copy_file_to_output(int input_fd, TcAotOutput *output,
                               int executable) {
    FILE *input_file = fdopen(input_fd, "rb");
    FILE *output_file;
    char buffer[8192];
    size_t bytes_read;
    struct stat current;
    int staged = output->path != NULL && !output->streaming;
    if (input_file == NULL) {
        close(input_fd);
        return -1;
    }
    if (fstat(input_fd, &current) != 0 || !S_ISREG(current.st_mode) ||
        lseek(input_fd, 0, SEEK_SET) < 0) {
        fclose(input_file);
        return -1;
    }
    if (staged) {
        output_file = tc_aot_output_stage(output, executable);
        if (output_file == NULL) {
            fclose(input_file);
            return -1;
        }
    } else {
        if (output->path != NULL) {
            if (output->fd < 0 || fstat(output->fd, &current) != 0 ||
                !same_identity(&current, &output->identity)) {
                fclose(input_file);
                return -1;
            }
        }
        output_file = output->path == NULL ? stdout : fdopen(output->fd, "wb");
        if (output_file == NULL) {
            fclose(input_file);
            return -1;
        }
        if (output->path != NULL) {
            output->fd = -1;
        }
    }
    while ((bytes_read = fread(buffer, 1, sizeof(buffer), input_file)) != 0) {
        if (fwrite(buffer, 1, bytes_read, output_file) != bytes_read) {
            fclose(input_file);
            fclose(output_file);
            if (staged) {
                output->staging_fd = -1;
            }
            return -1;
        }
    }
    if (ferror(input_file)) {
        fclose(input_file);
        fclose(output_file);
        if (staged) {
            output->staging_fd = -1;
        }
        return -1;
    }
    fclose(input_file);
    if (staged && (fflush(output_file) != 0 || fsync(fileno(output_file)) != 0)) {
        fclose(output_file);
        output->staging_fd = -1;
        return -1;
    }
    if (fclose(output_file) != 0) {
        if (staged) {
            output->staging_fd = -1;
        }
        return -1;
    }
    if (staged) {
        output->staging_fd = -1;
    }
    return staged ? tc_aot_output_commit(output) == TC_IMPL_OK ? 0 : -1 : 0;
}

static int emit_assembly_to(const TcIR *ir,
                            const TcPlatformProfile *profile,
                            const TcTargetInstance *instance,
                            const TcLineMap *linemap,
                            int output_fd, char *error_message,
                            size_t error_capacity, int *is_unsupported,
                            TcTargetStats *target_stats,
                            TcBeOptCollector *opt_collector) {
    FILE *output_file;
    int unsupported = 0;
    const char *io_detail = output_fd >= 0
                                ? "temporary assembly file"
                                : "cannot write assembly to stdout";
    int io_error = 0;
    int oom_error = 0;
    int ok = 0;
    *is_unsupported = 0;
    if (output_fd >= 0) {
        int duplicated = tc_fd_relocate(dup(output_fd));
        output_file = duplicated < 0 ? NULL : fdopen(duplicated, "wb");
        if (output_file == NULL && duplicated >= 0) {
            close(duplicated);
        }
    } else {
        output_file = stdout;
    }
    if (output_file == NULL) {
        return report(TC_IMPL_IO, io_detail);
    }
    if (instance->is_arm32) {
        TcArm32EmitStatus status =
            tc_arm32_emit_asm(output_file, ir, profile, profile->target, linemap,
                              error_message, error_capacity, target_stats, opt_collector);
        unsupported = status == TC_ARM32_EMIT_UNSUPPORTED;
        io_error = status == TC_ARM32_EMIT_IO;
        oom_error = status == TC_ARM32_EMIT_OOM;
        ok = status == TC_ARM32_EMIT_OK;
    } else if (instance->is_riscv32) {
        TcRiscv32EmitStatus status =
            tc_riscv32_emit_asm(output_file, ir, profile, profile->target, linemap,
                                error_message, error_capacity, target_stats, opt_collector);
        unsupported = status == TC_RISCV32_EMIT_UNSUPPORTED;
        io_error = status == TC_RISCV32_EMIT_IO;
        oom_error = status == TC_RISCV32_EMIT_OOM;
        ok = status == TC_RISCV32_EMIT_OK;
    } else {
        TcAArch64EmitStatus status =
            tc_aarch64_emit_asm(output_file, ir, profile, profile->target, linemap,
                                error_message, error_capacity, target_stats, opt_collector);
        unsupported = status == TC_AARCH64_EMIT_UNSUPPORTED;
        io_error = status == TC_AARCH64_EMIT_IO;
        oom_error = status == TC_AARCH64_EMIT_OOM;
        ok = status == TC_AARCH64_EMIT_OK;
    }
    if (output_file != stdout && fclose(output_file) != 0) {
        return report(TC_IMPL_IO, io_detail);
    }
    if (output_file == stdout && tc_cli_flush(stdout) != 0) {
        return report(TC_IMPL_IO, "cannot write assembly to stdout");
    }
    if (unsupported) {
        *is_unsupported = 1;
        return tc_impl_error_exit(TC_IMPL_UNAVAILABLE);
    }
    if (io_error) {
        return report(TC_IMPL_IO,
                      error_message[0] != '\0' ? error_message : NULL);
    }
    if (oom_error) {
        return report(TC_IMPL_OOM, NULL);
    }
    if (!ok) {
        return report(TC_IMPL_INTERNAL,
                      error_message[0] != '\0' ? error_message : NULL);
    }
    return 0;
}

/* Resolve a packaged resource from the actual executable, not the invocation
 * directory or a compiled-in build path.  Symlinked launchers therefore use
 * the resources beside the real tc-aot binary. */
static TcImplError executable_path(char **out) {
    char *path = NULL;
#ifdef __APPLE__
    uint32_t capacity = 0u;
    if (_NSGetExecutablePath(NULL, &capacity) == 0 || capacity == 0u) {
        return TC_IMPL_UNAVAILABLE;
    }
    path = (char *)malloc((size_t)capacity);
    if (path == NULL) {
        return TC_IMPL_OOM;
    }
    if (_NSGetExecutablePath(path, &capacity) != 0) {
        free(path);
        return TC_IMPL_UNAVAILABLE;
    }
#else
    size_t capacity = 256u;
    for (;;) {
        ssize_t length;
        char *fresh = (char *)realloc(path, capacity + 1u);
        if (fresh == NULL) {
            free(path);
            return TC_IMPL_OOM;
        }
        path = fresh;
        length = readlink("/proc/self/exe", path, capacity);
        if (length < 0) {
            int error = errno;
#ifdef __linux__
            if (error == ENOENT || error == EACCES) {
                const char *execfn = (const char *)getauxval(AT_EXECFN);
                char *fallback = execfn != NULL ? realpath(execfn, NULL) : NULL;
                if (fallback != NULL) {
                    free(path);
                    *out = fallback;
                    return TC_IMPL_OK;
                }
            }
#endif
            free(path);
            return error == ENOMEM ? TC_IMPL_OOM : TC_IMPL_UNAVAILABLE;
        }
        if ((size_t)length < capacity) {
            path[length] = '\0';
            break;
        }
        if (capacity > ((size_t)-1) / 2u - 1u) {
            free(path);
            return TC_IMPL_OOM;
        }
        capacity *= 2u;
    }
#endif
    {
        char *resolved = realpath(path, NULL);
        int error = errno;
        free(path);
        if (resolved == NULL) {
            return error == ENOMEM ? TC_IMPL_OOM : TC_IMPL_UNAVAILABLE;
        }
        path = resolved;
    }
    *out = path;
    return TC_IMPL_OK;
}

static TcImplError resolve_aot_resource(const char *explicit_path,
                                        const char *relative_path,
                                        char **out) {
    char *executable = NULL;
    char *directory = NULL;
    char *resource = NULL;
    TcImplError impl;
    *out = NULL;
    if (explicit_path != NULL) {
        *out = strdup(explicit_path);
        return *out != NULL ? TC_IMPL_OK : TC_IMPL_OOM;
    }
    if (relative_path == NULL || relative_path[0] == '\0' ||
        relative_path[0] == '/') {
        return TC_IMPL_INTERNAL;
    }
    impl = executable_path(&executable);
    if (impl != TC_IMPL_OK) {
        return impl;
    }
    impl = tc_path_directory(executable, &directory);
    free(executable);
    if (impl != TC_IMPL_OK) {
        return impl;
    }
    resource = tc_path_join(directory, relative_path);
    free(directory);
    if (resource == NULL) {
        return TC_IMPL_OOM;
    }
    *out = resource;
    return TC_IMPL_OK;
}

static TcImplError open_aot_resource(const char *path, int *fd) {
    struct stat st;
    int opened = tc_fd_open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC, 0);
    *fd = -1;
    if (opened < 0) {
        return errno == ENOENT || errno == ENOTDIR ? TC_IMPL_UNAVAILABLE
                                                   : open_error();
    }
    if (fstat(opened, &st) != 0) {
        TcImplError impl = open_error();
        close(opened);
        return impl;
    }
    if (!S_ISREG(st.st_mode)) {
        close(opened);
        return TC_IMPL_UNAVAILABLE;
    }
    *fd = opened;
    return TC_IMPL_OK;
}

static TcImplError add_output_resource(const char *path, TcAotOutputs *outputs) {
    char *resolved = NULL;
    TcImplError impl = resolve_output_path(path, &resolved);
    size_t i;
    if (impl != TC_IMPL_OK) {
        return impl;
    }
    for (i = 0u; i < outputs->resource_count; i++) {
        if (strcmp(outputs->resources[i], resolved) == 0) {
            free(resolved);
            return TC_IMPL_OK;
        }
    }
    if (outputs->resource_count == sizeof(outputs->resources) /
                                  sizeof(outputs->resources[0])) {
        free(resolved);
        return TC_IMPL_INTERNAL;
    }
    outputs->resources[outputs->resource_count++] = resolved;
    return TC_IMPL_OK;
}

static TcImplError prepare_output_resources(const TcCliOptions *options,
                                            TcAotOutputs *outputs) {
    static const char *const defaults[] = {
        TC_AARCH64_RUNTIME_LIB, TC_AARCH64_BAREMETAL_RUNTIME_LIB,
        TC_ARM32_RUNTIME_LIB, TC_RISCV32_RUNTIME_LIB,
        TC_AARCH64_LINKER_SCRIPT, TC_ARM32_LINKER_SCRIPT,
        TC_RISCV32_LINKER_SCRIPT
    };
    size_t i;
    TcImplError impl;
    for (i = 0u; i < sizeof(defaults) / sizeof(defaults[0]); i++) {
        char *resolved = NULL;
        int fd = -1;
        if (defaults[i][0] == '\0') {
            return TC_IMPL_INTERNAL;
        }
        impl = resolve_aot_resource(NULL, defaults[i], &resolved);
        if (impl != TC_IMPL_OK) {
            return impl;
        }
        impl = open_aot_resource(resolved, &fd);
        if (impl == TC_IMPL_OK) {
            size_t before = outputs->resource_count;
            impl = add_output_resource(resolved, outputs);
            if (impl == TC_IMPL_OK && outputs->resource_count != before) {
                outputs->resource_fd[outputs->resource_count - 1u] = fd;
                (void)fstat(fd, &outputs->resource_identity[outputs->resource_count - 1u]);
                fd = -1;
            }
        } else if (impl == TC_IMPL_UNAVAILABLE || impl == TC_IMPL_IO) {
            /* An unrelated default resource may be unreadable or absent; only
             * the selected profile's resources must be available. */
            impl = TC_IMPL_OK;
        }
        if (fd >= 0) {
            close(fd);
        }
        free(resolved);
        if (impl != TC_IMPL_OK) {
            return impl;
        }
    }
    for (i = 0u; i < 2u; i++) {
        const char *path = i == 0u ? options->runtime_path
                                   : options->linker_script;
        char *resolved = NULL;
        int fd = -1;
        size_t before;
        if (path == NULL) {
            continue;
        }
        impl = open_aot_resource(path, &fd);
        if (impl != TC_IMPL_OK) {
            return impl;
        }
        impl = resolve_output_path(path, &resolved);
        if (impl != TC_IMPL_OK) {
            close(fd);
            return impl;
        }
        before = outputs->resource_count;
        impl = add_output_resource(resolved, outputs);
        free(resolved);
        if (impl != TC_IMPL_OK) {
            close(fd);
            return impl;
        }
        if (outputs->resource_count != before) {
            outputs->resource_fd[outputs->resource_count - 1u] = fd;
            (void)fstat(fd, &outputs->resource_identity[outputs->resource_count - 1u]);
        } else {
            close(fd);
        }
    }
    return TC_IMPL_OK;
}

static int find_output_resource(const TcAotOutputs *outputs, const char *path) {
    size_t i;
    for (i = 0u; i < outputs->resource_count; i++) {
        if (strcmp(outputs->resources[i], path) == 0) {
            return (int)i;
        }
    }
    return -1;
}

static int resource_argument(int fd, char *buffer, size_t capacity) {
    const char *directory =
        access("/dev/fd", F_OK) == 0 ? "/dev/fd" : "/proc/self/fd";
    int length = snprintf(buffer, capacity, "%s/%d", directory, fd);
    return length > 0 && (size_t)length < capacity;
}

static TcImplError selected_resource_fd(const TcCliOptions *options,
                                        const TcTargetInstance *instance,
                                        TcAotOutputs *outputs, int which,
                                        int *fd) {
    char *resource = NULL;
    char *canonical = NULL;
    TcImplError impl = resolve_aot_resource(
        which == 0 ? options->runtime_path : options->linker_script,
        which == 0 ? instance->default_runtime : instance->default_linker_script,
        &resource);
    int index;
    *fd = -1;
    if (impl != TC_IMPL_OK) {
        return impl;
    }
    impl = resolve_output_path(resource, &canonical);
    free(resource);
    if (impl != TC_IMPL_OK) {
        return impl == TC_IMPL_IO ? TC_IMPL_UNAVAILABLE : impl;
    }
    index = find_output_resource(outputs, canonical);
    free(canonical);
    if (index < 0 || outputs->resource_fd[index] < 0) {
        return TC_IMPL_UNAVAILABLE;
    }
    *fd = outputs->resource_fd[index];
    return TC_IMPL_OK;
}

static int report_temp_cleanup(TcAotOutput *output, TcImplError impl) {
    if (discard_output_or_report(output) != 0) {
        return TC_EXIT_UNAVAILABLE;
    }
    return report(impl, "cannot clean temporary file");
}

static int finish_ir_stats(TcAotObserveStats *stats) {
    TcImplError impl = tc_observe_stats_finish_aot(stats, NULL);
    return impl == TC_IMPL_OK ? 0 : report(impl, "cannot finish statistics");
}

static int publish_opt_report(TcBeOptCollector *collector,
                              const TcCliOptions *options,
                              TcAotOutputs *outputs) {
    TcAotOutput *output;
    FILE *stream;
    const char *error = NULL;
    int failed = 0;
    if (collector == NULL || options == NULL || outputs == NULL ||
        !options->opt_report_seen) {
        return 0;
    }
    if (tc_be_opt_report_validate(&collector->report, &error) != 0) {
        return report(TC_IMPL_INTERNAL, error);
    }
    if (options->opt_report[0] == '\0') {
        if (tc_be_opt_report_write_json(stderr, &collector->report) != 0 ||
            tc_cli_flush(stderr) != 0) {
            return report(TC_IMPL_IO, "cannot write optimization report");
        }
        return 0;
    }
    output = &outputs->output[TC_AOT_OUTPUT_OPT_REPORT];
    stream = tc_aot_output_stage(output, 0);
    if (stream == NULL) {
        return report(TC_IMPL_IO, "cannot stage optimization report");
    }
    if (tc_be_opt_report_write_json(stream, &collector->report) != 0 ||
        fflush(stream) != 0 || fsync(fileno(stream)) != 0) {
        failed = 1;
    }
    if (fclose(stream) != 0) {
        failed = 1;
    }
    output->staging_fd = -1;
    if (failed) {
        (void)discard_output(output);
        return report(TC_IMPL_IO, "cannot write optimization report");
    }
    if (tc_aot_output_commit(output) != TC_IMPL_OK) {
        (void)discard_output(output);
        return report(TC_IMPL_IO, "cannot publish optimization report");
    }
    return 0;
}

static int run_aot(const TcAnalysis *analysis,
                   const TcPlatformProfile *profile,
                   const TcCliOptions *options,
                   const TcLineMap *linemap,
                   TcAotOutputs *outputs,
                   TcAotObserveStats *observe_stats,
                   TcBeOptCollector *opt_collector) {
    const TcIR *ir;
    char error_message[512];
    TcAotWorkspace workspace = {.fd = -1, .parent_fd = -1};
    TcAotTemp assembly = {-1, {0}, NULL, {0}};
    TcAotTemp object = {-1, {0}, NULL, {0}};
    TcAotTemp image = {-1, {0}, NULL, {0}};
    const char *private_paths[6];
    int is_unsupported = 0;
    int exit_status;
    int keep_temporaries;
    const char *emit_kind;
    const char *assembler;
    const char *linker;
    const char *target_triple;
    TcTargetInstance instance;
    TcAotOutput *output;
    TcTargetStats target_stats;
    TcImplError cleanup_impl;

    if (analysis == NULL || profile == NULL || options == NULL ||
        outputs == NULL || observe_stats == NULL) {
        return report(TC_IMPL_INTERNAL, "missing AOT driver argument");
    }
    output = &outputs->output[TC_AOT_OUTPUT_RESULT];
    memset(&target_stats, 0, sizeof(target_stats));
    if (!select_instance(profile, &instance)) {
        if (discard_output_or_report(output) != 0) {
            return TC_EXIT_UNAVAILABLE;
        }
        {
            int stats_status = finish_ir_stats(observe_stats);
            if (stats_status != 0) {
                return stats_status;
            }
        }
        return report_unavailable(
            "no backend/toolchain is bound to the selected target descriptor");
    }
    ir = tc_analysis_ir(analysis);
    if (ir == NULL) {
        int stats_status;
        (void)discard_output(output);
        stats_status = finish_ir_stats(observe_stats);
        return stats_status != 0
                   ? stats_status
                   : report(TC_IMPL_INTERNAL, "analysis has no finalized IR");
    }
    emit_kind = options->emit_kind != NULL ? options->emit_kind : "asm";
    if (strcmp(emit_kind, "asm") != 0 && strcmp(emit_kind, "obj") != 0 &&
        strcmp(emit_kind, "elf") != 0 && strcmp(emit_kind, "flat") != 0) {
        (void)discard_output(output);
        {
            int stats_status = finish_ir_stats(observe_stats);
            if (stats_status != 0) {
                return stats_status;
            }
        }
        return report(TC_IMPL_USAGE, "unknown --emit value");
    }
    assembler = options->assembler != NULL
                    ? options->assembler
                    : TC_TARGET_ASSEMBLER;
    linker = options->linker != NULL ? options->linker : TC_TARGET_LINKER;
    target_triple = tc_aot_target_triple(profile->target);
    if (target_triple == NULL) {
        int stats_status;
        (void)discard_output(output);
        stats_status = finish_ir_stats(observe_stats);
        return stats_status != 0
                   ? stats_status
                   : report_unavailable(
                         "no toolchain mapping for the selected target descriptor");
    }
    keep_temporaries = options->keep_temps;
    error_message[0] = '\0';

    if (strcmp(emit_kind, "asm") == 0 && options->output == NULL) {
        int unsupported = 0;
        int status = emit_assembly_to(ir, profile, &instance, linemap, -1,
                                      error_message, sizeof(error_message),
                                      &unsupported,
                                      options->stats ? &target_stats : NULL,
                                    opt_collector);
        if (status != 0) {
            int stats_status = finish_ir_stats(observe_stats);
            if (stats_status != 0) {
                return stats_status;
            }
            if (unsupported) {
                return report_unavailable(
                    error_message[0] != '\0' ? error_message : NULL);
            }
            return status;
        }
        {
            int stats_status = tc_observe_stats_finish_aot(
                observe_stats, options->stats ? &target_stats : NULL);
            if (stats_status != 0) {
                return report(stats_status, "cannot finish statistics");
            }
        }
        return 0;
    }

    if (options->output == NULL) {
        int stats_status = finish_ir_stats(observe_stats);
        return stats_status != 0
                   ? stats_status
                   : report(TC_IMPL_USAGE,
                            "--output is required for --emit=obj/elf/flat");
    }
    if (tc_aot_workspace_make(&workspace) != 0) {
        if (discard_output_or_report(output) != 0) {
            return TC_EXIT_UNAVAILABLE;
        }
        {
            int stats_status = finish_ir_stats(observe_stats);
            if (stats_status != 0) {
                return stats_status;
            }
        }
        return report(TC_IMPL_IO, "cannot create temporary workspace");
    }
    if (tc_aot_temp_make(&assembly, &workspace, "assembly.s") != 0) {
        (void)tc_aot_workspace_cleanup(&workspace, 0);
        if (discard_output_or_report(output) != 0) {
            return TC_EXIT_UNAVAILABLE;
        }
        {
            int stats_status = finish_ir_stats(observe_stats);
            if (stats_status != 0) {
                return stats_status;
            }
        }
        return report(TC_IMPL_IO, "cannot create temporary assembly file");
    }
    exit_status = emit_assembly_to(ir, profile, &instance, linemap, assembly.fd,
                                   error_message, sizeof(error_message),
                                   &is_unsupported,
                                   options->stats ? &target_stats : NULL,
                                   opt_collector);
    if (exit_status != 0) {
        int stats_status;
        (void)tc_aot_temps_cleanup(&assembly, &object, &image, &workspace,
                                keep_temporaries);
        if (discard_output_or_report(output) != 0) {
            return TC_EXIT_UNAVAILABLE;
        }
        stats_status = finish_ir_stats(observe_stats);
        if (stats_status != 0) {
            return stats_status;
        }
        if (is_unsupported) {
            return report_unavailable(
                error_message[0] != '\0' ? error_message : NULL);
        }
        return exit_status;
    }
    {
        int stats_status = tc_observe_stats_finish_aot(
            observe_stats, options->stats ? &target_stats : NULL);
        if (stats_status != 0) {
            (void)tc_aot_temps_cleanup(&assembly, &object, &image, &workspace,
                                    keep_temporaries);
            if (discard_output_or_report(output) != 0) {
                return TC_EXIT_UNAVAILABLE;
            }
            return report(stats_status, "cannot finish statistics");
        }
    }
    if (strcmp(emit_kind, "asm") == 0) {
        cleanup_impl = tc_aot_temp_unlink(&assembly, &workspace, keep_temporaries);
        if (cleanup_impl != TC_IMPL_OK) {
            (void)tc_aot_temps_cleanup(&assembly, &object, &image, &workspace,
                                    keep_temporaries);
            return report_temp_cleanup(output, cleanup_impl);
        }
        cleanup_impl = tc_aot_workspace_cleanup(&workspace, keep_temporaries);
        if (cleanup_impl != TC_IMPL_OK) {
            (void)close(assembly.fd);
            assembly.fd = -1;
            return report_temp_cleanup(output, cleanup_impl);
        }
        if (copy_file_to_output(assembly.fd, output, 0) != 0) {
            assembly.fd = -1;
            if (discard_output_or_report(output) != 0) {
                return TC_EXIT_UNAVAILABLE;
            }
            return report(TC_IMPL_IO, "cannot publish output");
        }
        assembly.fd = -1;
        if (release_output(output) != 0) {
            return TC_EXIT_UNAVAILABLE;
        }
        return 0;
    }

    if (tc_aot_temp_make(&object, &workspace, "object.o") != 0) {
        (void)tc_aot_temps_cleanup(&assembly, &object, &image, &workspace,
                                keep_temporaries);
        if (discard_output_or_report(output) != 0) {
            return TC_EXIT_UNAVAILABLE;
        }
        return report(TC_IMPL_IO, "cannot create temporary object file");
    }
    private_paths[0] = workspace.raw_path;
    private_paths[1] = workspace.path;
    private_paths[2] = assembly.path;
    private_paths[3] = object.path;
    private_paths[4] = image.path;
    private_paths[5] = NULL;
    {
        char *argv[20];
        size_t argument_count = 0;
        const char *const *flag;
        int status;
        argv[argument_count++] = (char *)assembler;
        argv[argument_count++] = "-target";
        argv[argument_count++] = (char *)target_triple;
        for (flag = instance.assembler_flags;
             flag != NULL && *flag != NULL; ++flag) {
            argv[argument_count++] = (char *)*flag;
        }
        argv[argument_count++] = "-c";
        if (options->debug) {
            argv[argument_count++] = "-gdwarf-4";
            argv[argument_count++] = "-fdebug-compilation-dir=.";
        }
        argv[argument_count++] = "-x";
        argv[argument_count++] = "assembler";
        argv[argument_count++] = "-";
        argv[argument_count++] = "-o";
        argv[argument_count++] = "-";
        argv[argument_count] = NULL;
        if (lseek(assembly.fd, 0, SEEK_SET) < 0) {
            status = -1;
        } else {
            status = run_tool(argv, private_paths, NULL, 0u,
                              assembly.fd, object.fd);
        }
        if (status != 0) {
            (void)tc_aot_temps_cleanup(&assembly, &object, &image, &workspace,
                                    keep_temporaries);
            if (discard_output_or_report(output) != 0) {
                return TC_EXIT_UNAVAILABLE;
            }
            return report(TC_IMPL_UNAVAILABLE,
                          "clang could not assemble the emitted .s");
        }
        {
            TcImplError audit = tc_asm_audit_object_fd(
                object.fd, ir, options->asm_external_symbols,
                options->nasm_external_symbols, error_message,
                sizeof(error_message));
            if (audit != TC_IMPL_OK) {
                (void)tc_aot_temps_cleanup(&assembly, &object, &image,
                                           &workspace, keep_temporaries);
                if (discard_output_or_report(output) != 0) {
                    return TC_EXIT_UNAVAILABLE;
                }
                return report(audit, error_message);
            }
        }
    }
    cleanup_impl = tc_aot_temp_pair_unlink(&assembly, &object, &workspace,
                                    keep_temporaries);
    if (cleanup_impl != TC_IMPL_OK) {
        (void)tc_aot_temps_cleanup(&assembly, &object, &image, &workspace,
                                keep_temporaries);
        return report_temp_cleanup(output, cleanup_impl);
    }
    if (close(assembly.fd) != 0) {
        cleanup_impl = open_error();
        assembly.fd = -1;
        (void)tc_aot_temps_cleanup(&assembly, &object, &image, &workspace,
                                keep_temporaries);
        return report_temp_cleanup(output, cleanup_impl);
    }
    assembly.fd = -1;
    if (strcmp(emit_kind, "obj") == 0) {
        cleanup_impl = tc_aot_workspace_cleanup(&workspace, keep_temporaries);
        if (cleanup_impl != TC_IMPL_OK) {
            (void)close(object.fd);
            object.fd = -1;
            return report_temp_cleanup(output, cleanup_impl);
        }
        if (copy_file_to_output(object.fd, output, 0) != 0) {
            object.fd = -1;
            if (discard_output_or_report(output) != 0) {
                return TC_EXIT_UNAVAILABLE;
            }
            return report(TC_IMPL_IO, "cannot publish output");
        }
        object.fd = -1;
        if (release_output(output) != 0) {
            return TC_EXIT_UNAVAILABLE;
        }
        return 0;
    }

    {
        int runtime_fd = -1;
        int script_fd = -1;
        char runtime_argument[64];
        char script_argument[64];
        char object_argument[64];
        char *argv[24];
        size_t argument_index = 0;
        const char *const *flag;
        TcImplError impl;
        int status;
        int flat = strcmp(emit_kind, "flat") == 0;
        int inherited_fds[3];
        impl = selected_resource_fd(options, &instance, outputs, 0, &runtime_fd);
        if (impl != TC_IMPL_OK) {
            (void)tc_aot_temps_cleanup(&assembly, &object, &image, &workspace,
                                    keep_temporaries);
            if (discard_output_or_report(output) != 0) {
                return TC_EXIT_UNAVAILABLE;
            }
            return report_unavailable("target runtime archive is unavailable");
        }
        impl = selected_resource_fd(options, &instance, outputs, 1, &script_fd);
        if (impl != TC_IMPL_OK) {
            (void)tc_aot_temps_cleanup(&assembly, &object, &image, &workspace,
                                    keep_temporaries);
            if (discard_output_or_report(output) != 0) {
                return TC_EXIT_UNAVAILABLE;
            }
            return report_unavailable("target linker script is unavailable");
        }
        inherited_fds[0] = script_fd;
        inherited_fds[1] = object.fd;
        inherited_fds[2] = runtime_fd;
        if (!resource_argument(runtime_fd, runtime_argument,
                               sizeof(runtime_argument)) ||
            !resource_argument(script_fd, script_argument,
                               sizeof(script_argument)) ||
            !resource_argument(object.fd, object_argument,
                               sizeof(object_argument))) {
            (void)tc_aot_temps_cleanup(&assembly, &object, &image, &workspace,
                                    keep_temporaries);
            if (discard_output_or_report(output) != 0) {
                return TC_EXIT_UNAVAILABLE;
            }
            return report(TC_IMPL_INTERNAL, "cannot address linker inputs");
        }
        if (tc_aot_temp_make(&image, &workspace, flat ? "image.bin" : "image.elf") != 0) {
            (void)tc_aot_temps_cleanup(&assembly, &object, &image, &workspace,
                                    keep_temporaries);
            if (discard_output_or_report(output) != 0) {
                return TC_EXIT_UNAVAILABLE;
            }
            return report(TC_IMPL_IO, "cannot create temporary image file");
        }
        argv[argument_index++] = (char *)linker;
        argv[argument_index++] = "-m";
        argv[argument_index++] = (char *)instance.linker_emulation;
        argv[argument_index++] = "-static";
        argv[argument_index++] = "-nostdlib";
        for (flag = instance.linker_flags;
             flag != NULL && *flag != NULL; ++flag) {
            argv[argument_index++] = (char *)*flag;
        }
        /* Standard §3.13.3: distinct function entry addresses; never fold
         * identical code or merge entries. */
        argv[argument_index++] = "--icf=none";
        argv[argument_index++] = "--gc-sections";
        argv[argument_index++] = "-z";
        argv[argument_index++] = "max-page-size=4096";
        if (flat) {
            argv[argument_index++] = "--oformat=binary";
        }
        argv[argument_index++] = "-T";
        argv[argument_index++] = script_argument;
        argv[argument_index++] = "-o";
        argv[argument_index++] = "-";
        argv[argument_index++] = object_argument;
        argv[argument_index++] = runtime_argument;
        argv[argument_index] = NULL;
        status = run_tool(argv, private_paths, inherited_fds, 3u, -1, image.fd);
        if (status != 0) {
            (void)tc_aot_temps_cleanup(&assembly, &object, &image, &workspace,
                                    keep_temporaries);
            if (discard_output_or_report(output) != 0) {
                return TC_EXIT_UNAVAILABLE;
            }
            return report(TC_IMPL_UNAVAILABLE,
                          "ld.lld could not link the target image");
        }
        if (close(object.fd) != 0) {
            cleanup_impl = open_error();
            object.fd = -1;
            (void)tc_aot_temps_cleanup(&assembly, &object, &image, &workspace,
                                    keep_temporaries);
            return report_temp_cleanup(output, cleanup_impl);
        }
        object.fd = -1;
        cleanup_impl = tc_aot_temp_unlink(&image, &workspace, keep_temporaries);
        if (cleanup_impl != TC_IMPL_OK) {
            (void)tc_aot_temps_cleanup(&assembly, &object, &image, &workspace,
                                    keep_temporaries);
            return report_temp_cleanup(output, cleanup_impl);
        }
        cleanup_impl = tc_aot_workspace_cleanup(&workspace, keep_temporaries);
        if (cleanup_impl != TC_IMPL_OK) {
            (void)close(image.fd);
            image.fd = -1;
            return report_temp_cleanup(output, cleanup_impl);
        }
        if (copy_file_to_output(image.fd, output, !flat) != 0) {
            image.fd = -1;
            if (discard_output_or_report(output) != 0) {
                return TC_EXIT_UNAVAILABLE;
            }
            return report(TC_IMPL_IO, "cannot publish output");
        }
        image.fd = -1;
    }
    if (release_output(output) != 0) {
        return TC_EXIT_UNAVAILABLE;
    }
    return 0;
}

int tc_aot_driver_run(const TcAnalysis *analysis,
                      const TcPlatformProfile *profile,
                      const TcCliOptions *options) {
    return tc_aot_driver_run_with_inputs(analysis, profile, options, NULL, 0u);
}

int tc_aot_driver_run_prepared(const TcAotStdio *stdio,
                               const TcAnalysis *analysis,
                               const TcPlatformProfile *profile,
                               const TcCliOptions *options,
                               const char *const *extra_inputs,
                               size_t nextra_inputs,
                               TcAotOutputs *outputs) {
    TcLineMap *linemap = NULL;
    TcAotObserveStats observe_stats;
    TcBeOptCollector opt_collector;
    int have_opt_collector = 0;
    TcImplError impl;
    int result;
    if (stdio == NULL || analysis == NULL || profile == NULL || options == NULL ||
        outputs == NULL || (nextra_inputs != 0u && extra_inputs == NULL)) {
        return report(TC_IMPL_INTERNAL, "missing AOT driver argument");
    }
    impl = tc_aot_outputs_verify(stdio, analysis, extra_inputs, nextra_inputs, 1,
                                 outputs);
    if (impl != TC_IMPL_OK) {
        return impl == TC_IMPL_USAGE ? TC_EXIT_USAGE
                                    : tc_impl_error_exit(impl);
    }
    if (options->dump_ir_seen) {
        impl = tc_observe_dump_ir(tc_analysis_ir(analysis), outputs);
        if (impl != TC_IMPL_OK) {
            return tc_impl_error_exit(impl);
        }
    }
    if (options->debug || options->dump_linemap_seen) {
        impl = tc_linemap_build(tc_analysis_ir(analysis), &linemap);
        if (impl != TC_IMPL_OK) {
            return tc_impl_error_exit(impl);
        }
    }
    if (options->dump_linemap_seen) {
        impl = tc_observe_dump_linemap(linemap, outputs, 0, 0u);
        if (impl != TC_IMPL_OK) {
            tc_linemap_destroy(linemap);
            return tc_impl_error_exit(impl);
        }
    }
    impl = tc_observe_stats_begin_ir(tc_analysis_ir(analysis), profile, options,
                                     outputs, &observe_stats);
    if (impl != TC_IMPL_OK) {
        tc_linemap_destroy(linemap);
        return tc_impl_error_exit(impl);
    }
    if (options->static_only) {
        impl = tc_observe_stats_finish_aot(&observe_stats, NULL);
        if (impl == TC_IMPL_OK) {
            impl = tc_aot_outputs_release_observations(outputs);
        }
        tc_linemap_destroy(linemap);
        return tc_impl_error_exit(impl);
    }
    if (options->opt_report_seen) {
        if (tc_be_opt_collector_init(&opt_collector, tc_analysis_ir(analysis),
                                     profile,
                                     options->opt == TC_OPT_O2 ? "O2" : "O0",
                                     options->checked, options->debug) != 0) {
            tc_linemap_destroy(linemap);
            return report(TC_IMPL_OOM, NULL);
        }
        have_opt_collector = 1;
    }
    result = run_aot(analysis, profile, options, linemap, outputs,
                     &observe_stats, have_opt_collector ? &opt_collector : NULL);
    if (observe_stats.stream.file != NULL) {
        TcImplError stats_impl = tc_observe_stats_finish_aot(&observe_stats, NULL);
        if (stats_impl != TC_IMPL_OK) {
            result = report(stats_impl, "cannot finish statistics");
        }
    }
    if (result == TC_EXIT_OK && have_opt_collector) {
        result = publish_opt_report(&opt_collector, options, outputs);
    }
    if (have_opt_collector) {
        tc_be_opt_collector_destroy(&opt_collector);
    }
    impl = tc_aot_outputs_release_observations(outputs);
    if (impl != TC_IMPL_OK) {
        result = report(impl, "cannot release observation outputs");
    }
    tc_linemap_destroy(linemap);
    return result;
}

int tc_aot_driver_run_with_stdio(const TcAotStdio *stdio,
                                 const TcAnalysis *analysis,
                                 const TcPlatformProfile *profile,
                                 const TcCliOptions *options,
                                 const char *const *extra_inputs,
                                 size_t nextra_inputs) {
    TcAotOutputs outputs;
    TcImplError impl;
    int result;
    if (analysis == NULL || profile == NULL || options == NULL || stdio == NULL ||
        (nextra_inputs != 0u && extra_inputs == NULL)) {
        return report(TC_IMPL_INTERNAL, "missing AOT driver argument");
    }
    impl = tc_aot_outputs_preflight(stdio, analysis, TC_ANALYSIS_OK, options,
                                    extra_inputs, nextra_inputs, NULL, NULL, 0u,
                                    1, !options->static_only, &outputs);
    if (impl != TC_IMPL_OK) {
        return impl == TC_IMPL_USAGE ? TC_EXIT_USAGE
                                    : report(impl, "cannot preflight output target");
    }
    result = tc_aot_driver_run_prepared(stdio, analysis, profile, options,
                                        extra_inputs, nextra_inputs, &outputs);
    impl = result == TC_EXIT_OK ? tc_aot_outputs_release(&outputs)
                                : tc_aot_outputs_discard(&outputs);
    return impl == TC_IMPL_OK ? result : report(impl, "cannot release output");
}

int tc_aot_driver_run_with_inputs(const TcAnalysis *analysis,
                                  const TcPlatformProfile *profile,
                                  const TcCliOptions *options,
                                  const char *const *extra_inputs,
                                  size_t nextra_inputs) {
    TcAotStdio stdio;
    tc_aot_stdio_capture(&stdio);
    return tc_aot_driver_run_with_stdio(&stdio, analysis, profile, options,
                                        extra_inputs, nextra_inputs);
}
