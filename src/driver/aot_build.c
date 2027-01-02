/* TC 0.0.46 AOT driver support module: aot_build.c. */
#define _XOPEN_SOURCE 700
#define _POSIX_C_SOURCE 200809L
#if defined(__linux__)
#define _GNU_SOURCE
#elif defined(__APPLE__)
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

int copy_file_to_output(int input_fd, TcAotOutput *output,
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
                !tc_aot_same_identity(&current, &output->identity)) {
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

int emit_assembly_to(const TcIR *ir,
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

TcImplError prepare_output_resources(const TcCliOptions *options,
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

int resource_argument(int fd, char *buffer, size_t capacity) {
    const char *directory =
        access("/dev/fd", F_OK) == 0 ? "/dev/fd" : "/proc/self/fd";
    int length = snprintf(buffer, capacity, "%s/%d", directory, fd);
    return length > 0 && (size_t)length < capacity;
}

TcImplError selected_resource_fd(const TcCliOptions *options,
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

int report_temp_cleanup(TcAotOutput *output, TcImplError impl) {
    if (discard_output_or_report(output) != 0) {
        return TC_EXIT_UNAVAILABLE;
    }
    return report(impl, "cannot clean temporary file");
}

int finish_ir_stats(TcAotObserveStats *stats) {
    TcImplError impl = tc_observe_stats_finish_aot(stats, NULL);
    return impl == TC_IMPL_OK ? 0 : report(impl, "cannot finish statistics");
}

int publish_opt_report(TcBeOptCollector *collector,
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
