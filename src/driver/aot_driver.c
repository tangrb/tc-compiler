/* TC 0.0.46 AOT driver support module: aot_driver.c. */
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

int report(TcImplError error, const char *detail) {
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

int tc_aot_same_identity(const struct stat *left, const struct stat *right) {
    return left->st_dev == right->st_dev && left->st_ino == right->st_ino;
}

/* A terminal can be opened as separate stdout/stderr streams that share a
 * device identity; that is not an input/output clobber.  Other character
 * devices (for example /dev/null) keep the stricter historical behavior. */
static int same_data_identity(int left_fd, int right_fd,
                              const struct stat *left,
                              const struct stat *right) {
    return tc_aot_same_identity(left, right) &&
           !(isatty(left_fd) && isatty(right_fd));
}

TcImplError open_error(void) {
    return errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
}

TcImplError input_matches(const char *path, const struct stat *identity,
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
        *matches = tc_aot_same_identity(&st, identity);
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

TcImplError discard_output(TcAotOutput *output) {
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
            if (!tc_aot_same_identity(&st, &output->staging_identity) ||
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
            if (tc_aot_same_identity(&st, &output->identity)) {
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

int discard_output_or_report(TcAotOutput *output) {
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

size_t input_count(const TcAnalysis *analysis, size_t nextra_inputs) {
    return tc_analysis_input_count(analysis) + nextra_inputs;
}

const char *input_path(const TcAnalysis *analysis,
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

TcImplError check_stdio(const TcAotStdio *stdio,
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
