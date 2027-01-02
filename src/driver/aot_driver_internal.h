#ifndef TC_DRIVER_AOT_DRIVER_INTERNAL_H
#define TC_DRIVER_AOT_DRIVER_INTERNAL_H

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
#include <sys/wait.h>
#include <unistd.h>

#include "base/fd.h"
#include "backend/aarch64/emit.h"
#include "backend/arm32/emit.h"
#include "backend/common/asm_audit.h"
#include "backend/common/toolchain.h"
#include "backend/riscv32/emit.h"
#include "diagnostic/diagnostic.h"
#include "driver/observe.h"
#include "frontend/input.h"
#include "frontend/lex.h"
#include "frontend/mem_stats.h"
#include "frontend/module.h"
#include "ir/linemap.h"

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
typedef struct {
    char **paths;
    struct stat *identities;
    uint64_t *selected_hashes;
    size_t count;
    size_t capacity;
} TcInputQueue;

int report(TcImplError error, const char *detail);
int tc_aot_same_identity(const struct stat *left, const struct stat *right);
TcImplError open_error(void);
TcImplError input_matches(const char *path, const struct stat *identity, const char *resolved_path, int *matches);
TcImplError discard_output(TcAotOutput *output);
int discard_output_or_report(TcAotOutput *output);
size_t input_count(const TcAnalysis *analysis, size_t nextra_inputs);
const char *input_path(const TcAnalysis *analysis, const char *const *extra_inputs, size_t index);
void tc_aot_stdio_capture(TcAotStdio *stdio);
void tc_aot_stdio_set_roots(TcAotStdio *stdio, const TcAotRoots *roots);
TcImplError check_stdio(const TcAotStdio *stdio, const TcAnalysis *analysis, const char *const *extra_inputs, size_t nextra_inputs, int protect_stdout);
void input_queue_destroy(TcInputQueue *queue);
size_t input_queue_index(const TcInputQueue *queue, const char *path);
TcImplError input_queue_add(TcInputQueue *queue, const char *path);
TcImplError scan_imports_fd(int fd, const char *path, const TcAotRoots *roots, const struct stat *identity, const char *output_path, TcInputQueue *queue);
TcImplError check_potential_inputs(const struct stat *identity, const char *resolved_path, const TcAnalysis *analysis, const char *source, const char *const *include_roots, size_t ninclude_roots, const TcAotRoots *roots, int follow_imports);
TcImplError tc_aot_mem_probe_preflight(const char *source, const char *const *include_roots, size_t ninclude_roots);
TcImplError resolve_output_path(const char *path, char **out);
FILE *tc_aot_output_stage(TcAotOutput *output, int executable);
TcImplError tc_aot_output_commit(TcAotOutput *output);
TcImplError preflight_one_output(const TcAotStdio *stdio, const TcAnalysis *analysis, TcAnalysisStatus analysis_status, const char *path, const char *const *extra_inputs, size_t nextra_inputs, const char *source, const char *const *include_roots, size_t ninclude_roots, TcAotOutput *output, int create_output, int allow_stdout);
TcImplError tc_aot_driver_stderr_guard(const TcAotStdio *stdio, const TcAnalysis *analysis, TcAnalysisStatus analysis_status, const char *const *extra_inputs, size_t nextra_inputs, const char *source, const char *const *include_roots, size_t ninclude_roots);
TcImplError tc_aot_driver_guard_source(const TcAotStdio *stdio, const char *source, const char *const *include_roots, size_t ninclude_roots);
TcImplError tc_aot_driver_guard(const TcAotStdio *stdio, const TcAnalysis *analysis, TcAnalysisStatus analysis_status, const TcCliOptions *options, const char *const *extra_inputs, size_t nextra_inputs, const char *source, const char *const *include_roots, size_t ninclude_roots, int aot, int create_output);
void tc_aot_outputs_init(TcAotOutputs *outputs);
TcImplError tc_aot_outputs_discard(TcAotOutputs *outputs);
TcImplError tc_aot_outputs_release(TcAotOutputs *outputs);
TcImplError tc_aot_outputs_release_observations(TcAotOutputs *outputs);
int outputs_alias(const TcAotOutput *left, const TcAotOutput *right);
TcImplError tc_aot_outputs_verify(const TcAotStdio *stdio, const TcAnalysis *analysis, const char *const *extra_inputs, size_t nextra_inputs, int aot, const TcAotOutputs *outputs);
TcImplError prescan_output_targets(const TcAotStdio *stdio, const TcAnalysis *analysis, TcAnalysisStatus analysis_status, const char *const *extra_inputs, size_t nextra_inputs, const char *source, const char *const *include_roots, size_t ninclude_roots, const char *const *paths, const int *enabled, TcAotOutputs *outputs);
TcImplError tc_aot_outputs_preflight(const TcAotStdio *stdio, const TcAnalysis *analysis, TcAnalysisStatus analysis_status, const TcCliOptions *options, const char *const *extra_inputs, size_t nextra_inputs, const char *source, const char *const *include_roots, size_t ninclude_roots, int aot, int create_result, TcAotOutputs *outputs);
int copy_file_to_output(int input_fd, TcAotOutput *output, int executable);
int emit_assembly_to(const TcIR *ir, const TcPlatformProfile *profile, const TcTargetInstance *instance, const TcLineMap *linemap, int output_fd, char *error_message, size_t error_capacity, int *is_unsupported, TcTargetStats *target_stats, TcBeOptCollector *opt_collector);
TcImplError prepare_output_resources(const TcCliOptions *options, TcAotOutputs *outputs);
int resource_argument(int fd, char *buffer, size_t capacity);
TcImplError selected_resource_fd(const TcCliOptions *options, const TcTargetInstance *instance, TcAotOutputs *outputs, int which, int *fd);
int report_temp_cleanup(TcAotOutput *output, TcImplError impl);
int finish_ir_stats(TcAotObserveStats *stats);
int publish_opt_report(TcBeOptCollector *collector, const TcCliOptions *options, TcAotOutputs *outputs);
int tc_aot_driver_run(const TcAnalysis *analysis, const TcPlatformProfile *profile, const TcCliOptions *options);
int tc_aot_driver_run_prepared(const TcAotStdio *stdio, const TcAnalysis *analysis, const TcPlatformProfile *profile, const TcCliOptions *options, const char *const *extra_inputs, size_t nextra_inputs, TcAotOutputs *outputs);
int tc_aot_driver_run_with_stdio(const TcAotStdio *stdio, const TcAnalysis *analysis, const TcPlatformProfile *profile, const TcCliOptions *options, const char *const *extra_inputs, size_t nextra_inputs);
int tc_aot_driver_run_with_inputs(const TcAnalysis *analysis, const TcPlatformProfile *profile, const TcCliOptions *options, const char *const *extra_inputs, size_t nextra_inputs);

#endif /* TC_DRIVER_AOT_DRIVER_INTERNAL_H */
