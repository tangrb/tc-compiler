#ifndef TC_DRIVER_AOT_WORKSPACE_H
#define TC_DRIVER_AOT_WORKSPACE_H

#include <limits.h>
#include <stddef.h>
#include <sys/stat.h>

#include "diagnostic/diagnostic.h"

typedef struct {
    int fd;
    int parent_fd;
    char path[PATH_MAX];
    char raw_path[PATH_MAX];
    char leaf[PATH_MAX];
    struct stat identity;
} TcAotWorkspace;

typedef struct {
    int fd;
    char path[PATH_MAX];
    const char *name;
    struct stat identity;
} TcAotTemp;

int tc_aot_workspace_make(TcAotWorkspace *workspace);
int tc_aot_temp_make(TcAotTemp *temporary, const TcAotWorkspace *workspace,
                     const char *name);
TcImplError tc_aot_temp_unlink(TcAotTemp *temporary,
                               const TcAotWorkspace *workspace, int keep);
TcImplError tc_aot_workspace_cleanup(TcAotWorkspace *workspace, int keep);
TcImplError tc_aot_temps_cleanup(TcAotTemp *assembly, TcAotTemp *object,
                                 TcAotTemp *image, TcAotWorkspace *workspace,
                                 int keep);
TcImplError tc_aot_temp_pair_unlink(TcAotTemp *first, TcAotTemp *second,
                                    const TcAotWorkspace *workspace, int keep);

#endif /* TC_DRIVER_AOT_WORKSPACE_H */
