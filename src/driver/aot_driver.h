/* TC 0.0.46 tc-aot backend driver (design §11).
 *
 * The static front end is shared with tc-vm.  After IR finalization this
 * driver emits target assembly and, on request, assembles and links it with
 * the freestanding AArch64 runtime.  Toolchain failures are implementation/
 * usage errors, never language diagnostics; an unsupported platform instance
 * is reported as "unavailable" and no artifact is published.
 */
#ifndef TC_DRIVER_AOT_DRIVER_H
#define TC_DRIVER_AOT_DRIVER_H

#include <stddef.h>
#include <sys/stat.h>

#include "driver/cli.h"
#include "frontend/conditional.h"
#include "frontend/sem.h"
#include "runtime/profile.h"

typedef struct TcAotOutputs TcAotOutputs;
typedef struct TcAotStdio TcAotStdio;

/* Run code generation for an accepted analysis.  Returns a process exit
 * status: 0 on success, 2 on usage errors, 70 on I/O, OOM, unavailable
 * platform instances or toolchains, and 71 on internal failures. */
int tc_aot_driver_run(const TcAnalysis *analysis,
                      const TcPlatformProfile *profile,
                      const TcCliOptions *options);
int tc_aot_driver_run_with_inputs(const TcAnalysis *analysis,
                                  const TcPlatformProfile *profile,
                                  const TcCliOptions *options,
                                  const char *const *extra_inputs,
                                  size_t nextra_inputs);

typedef struct {
    int fd;
    int created;
    int streaming;
    int staging_fd;
    char *staging_path;
    char *path;
    struct stat identity;
    struct stat staging_identity;
} TcAotOutput;

#define TC_AOT_OUTPUT_DUMP 0u
#define TC_AOT_OUTPUT_LINEMAP 1u
#define TC_AOT_OUTPUT_TRACE 2u
#define TC_AOT_OUTPUT_STATS 3u
#define TC_AOT_OUTPUT_GDB_ELF 4u
#define TC_AOT_OUTPUT_RESULT 5u
#define TC_AOT_OUTPUT_OPT_REPORT 6u
#define TC_AOT_OUTPUT_COUNT 7u

struct TcAotOutputs {
    TcAotOutput output[TC_AOT_OUTPUT_COUNT];
    char *resources[9];
    size_t resource_count;
    int resource_fd[9];
    struct stat resource_identity[9];
};

void tc_aot_outputs_init(TcAotOutputs *outputs);
TcImplError tc_aot_outputs_discard(TcAotOutputs *outputs);
TcImplError tc_aot_outputs_release(TcAotOutputs *outputs);
TcImplError tc_aot_outputs_release_observations(TcAotOutputs *outputs);
FILE *tc_aot_output_stage(TcAotOutput *output, int executable);
TcImplError tc_aot_output_commit(TcAotOutput *output);
TcImplError tc_aot_outputs_verify(const TcAotStdio *stdio,
                                  const TcAnalysis *analysis,
                                  const char *const *extra_inputs,
                                  size_t nextra_inputs,
                                  int aot,
                                  const TcAotOutputs *outputs);

typedef struct {
    int open;
    struct stat identity;
} TcAotStdioDescriptor;

typedef struct {
    const char *const *source_roots;
    const int *source_fds;
    size_t nsource_roots;
    const char *implicit_source_root;
    int implicit_source_fd;
    int implicit_source_first;
    TcImplError implicit_source_error;
    const char *stdlib_root;
    int stdlib_fd;
    const char *const *include_roots;
    const int *include_fds;
    size_t ninclude_roots;
    const TcConditionEnv *conditions;
} TcAotRoots;

struct TcAotStdio {
    TcAotStdioDescriptor descriptors[3];
    TcAotRoots roots;
};

int tc_aot_driver_run_with_stdio(const TcAotStdio *stdio,
                                 const TcAnalysis *analysis,
                                 const TcPlatformProfile *profile,
                                 const TcCliOptions *options,
                                 const char *const *extra_inputs,
                                 size_t nextra_inputs);
int tc_aot_driver_run_prepared(const TcAotStdio *stdio,
                               const TcAnalysis *analysis,
                               const TcPlatformProfile *profile,
                               const TcCliOptions *options,
                               const char *const *extra_inputs,
                               size_t nextra_inputs,
                               TcAotOutputs *outputs);
void tc_aot_stdio_capture(TcAotStdio *stdio);
void tc_aot_stdio_set_roots(TcAotStdio *stdio, const TcAotRoots *roots);
TcImplError tc_aot_driver_stderr_guard(const TcAotStdio *stdio,
                                       const TcAnalysis *analysis,
                                       TcAnalysisStatus analysis_status,
                                       const char *const *extra_inputs,
                                       size_t nextra_inputs,
                                       const char *source,
                                       const char *const *include_roots,
                                       size_t ninclude_roots);
TcImplError tc_aot_driver_guard_source(const TcAotStdio *stdio,
                                       const char *source,
                                       const char *const *include_roots,
                                       size_t ninclude_roots);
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
                                int create_output);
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
                                     TcAotOutputs *outputs);

#ifdef TC_FRONTEND_MEMORY_STATS
TcImplError tc_aot_mem_probe_preflight(const char *source,
                                       const char *const *include_roots,
                                       size_t ninclude_roots);
#endif

#endif /* TC_DRIVER_AOT_DRIVER_H */
