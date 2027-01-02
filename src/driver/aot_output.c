/* TC 0.0.46 AOT driver support module: aot_output.c. */
#define _XOPEN_SOURCE 700
#define _POSIX_C_SOURCE 200809L
#if defined(__APPLE__)
#define _DARWIN_C_SOURCE
#endif

#include "driver/aot_driver_internal.h"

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


TcImplError check_potential_inputs(const struct stat *identity,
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
        if (tc_aot_same_identity(&st, identity) ||
            !tc_aot_same_identity(&st, &queue.identities[i])) {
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
        tc_aot_same_identity(identity, &stdio->descriptors[0].identity)) {
        return TC_IMPL_USAGE;
    }
    if (stdio->descriptors[2].open &&
        tc_aot_same_identity(identity, &stdio->descriptors[2].identity)) {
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
    *matches = tc_aot_same_identity(identity, &stdio->descriptors[1].identity);
    return TC_IMPL_OK;
}

TcImplError resolve_output_path(const char *path, char **out) {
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
            if (!tc_aot_same_identity(&target_stat, &resolved_stat)) {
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
        !tc_aot_same_identity(&current, &output->identity) || !S_ISREG(current.st_mode)) {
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
        !tc_aot_same_identity(&staged, &output->staging_identity)) {
        return TC_IMPL_IO;
    }
    if (fstat(output->fd, &reserved) != 0 ||
        !tc_aot_same_identity(&reserved, &output->identity) ||
        lstat(output->staging_path, &current_staging) != 0 ||
        !tc_aot_same_identity(&current_staging, &staged) ||
        lstat(output->path, &target) != 0 ||
        !tc_aot_same_identity(&target, &output->identity)) {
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

TcImplError preflight_one_output(const TcAotStdio *stdio,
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
               tc_aot_same_identity(&path_stat, &stdio->descriptors[1].identity)) {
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
        if (!tc_aot_same_identity(&opened, &stdio->descriptors[1].identity)) {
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
            (exists && !tc_aot_same_identity(&output->identity, &path_stat))) {
            impl = discard_output(output);
            return impl != TC_IMPL_OK ? impl : TC_IMPL_IO;
        }
    }
    impl = check_output_identity(stdio, analysis, analysis_status, extra_inputs,
                                 nextra_inputs, source, include_roots,
                                 ninclude_roots, &output->identity, output->path);
    if (impl == TC_IMPL_OK && !allow_stdout && stdio->descriptors[1].open &&
        tc_aot_same_identity(&output->identity, &stdio->descriptors[1].identity)) {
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

int outputs_alias(const TcAotOutput *left, const TcAotOutput *right) {
    if (left->path == NULL || right->path == NULL) {
        return left->path == NULL && right->path == NULL;
    }
    if (left->fd >= 0 && right->fd >= 0) {
        return tc_aot_same_identity(&left->identity, &right->identity);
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
                tc_aot_same_identity(&outputs->resource_identity[i],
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
            !tc_aot_same_identity(&current, &output->identity) ||
            (!S_ISREG(current.st_mode) &&
             !(i == TC_AOT_OUTPUT_RESULT && stdio->descriptors[1].open &&
               tc_aot_same_identity(&current, &stdio->descriptors[1].identity)))) {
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
                           tc_aot_same_identity(&outputs->resource_identity[j],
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

TcImplError prescan_output_targets(const TcAotStdio *stdio,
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
                tc_aot_same_identity(&st, &stdio->descriptors[1].identity)) {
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
                           tc_aot_same_identity(&outputs->resource_identity[j], &st));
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
                 (exists && prior_exists && tc_aot_same_identity(&st, &prior_st)))) {
                return TC_IMPL_USAGE;
            }
        }
    }
    return TC_IMPL_OK;
}
