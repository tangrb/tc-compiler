/* Private AOT workspace lifecycle and identity-checked cleanup. */
#define _XOPEN_SOURCE 700
#define _POSIX_C_SOURCE 200809L
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#endif

#include "driver/aot_workspace.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "base/fd.h"

static int tc_aot_same_identity(const struct stat *left, const struct stat *right) {
    return left->st_dev == right->st_dev && left->st_ino == right->st_ino;
}

static TcImplError open_error(void) {
    return errno == ENOMEM ? TC_IMPL_OOM : TC_IMPL_IO;
}

static TcImplError remove_workspace(TcAotWorkspace *workspace) {
    struct stat current;
    if (workspace->parent_fd < 0 || workspace->leaf[0] == '\0') {
        return TC_IMPL_OK;
    }
    if (fstatat(workspace->parent_fd, workspace->leaf, &current,
                AT_SYMLINK_NOFOLLOW) != 0) {
        return open_error();
    }
    if (!S_ISDIR(current.st_mode) || !tc_aot_same_identity(&current, &workspace->identity)) {
        return TC_IMPL_IO;
    }
    if (unlinkat(workspace->parent_fd, workspace->leaf, AT_REMOVEDIR) != 0) {
        return open_error();
    }
    return TC_IMPL_OK;
}

int tc_aot_workspace_make(TcAotWorkspace *workspace) {
    const char *root = getenv("TMPDIR");
    char resolved_root[PATH_MAX];
    char parent_path[PATH_MAX];
    char *resolved;
    size_t resolved_length;
    int directory_fd;
    int parent_fd;
    int error_number;
    int length;
    char *slash;
    size_t leaf_length;
    workspace->fd = -1;
    workspace->parent_fd = -1;
    workspace->path[0] = '\0';
    workspace->raw_path[0] = '\0';
    workspace->leaf[0] = '\0';
    memset(&workspace->identity, 0, sizeof(workspace->identity));
    if (root == NULL || root[0] == '\0') {
        root = "/tmp";
    }
    length = snprintf(workspace->raw_path, sizeof(workspace->raw_path),
                      "%s/tc-aot-XXXXXX", root);
    if (length < 0 || (size_t)length >= sizeof(workspace->raw_path)) {
        workspace->raw_path[0] = '\0';
        errno = ENAMETOOLONG;
        return -1;
    }
    if (mkdtemp(workspace->raw_path) == NULL) {
        workspace->raw_path[0] = '\0';
        return -1;
    }
    directory_fd = tc_fd_open(workspace->raw_path,
                              O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (directory_fd < 0) {
        error_number = errno;
        (void)rmdir(workspace->raw_path);
        workspace->raw_path[0] = '\0';
        errno = error_number;
        return -1;
    }
    if (fstat(directory_fd, &workspace->identity) != 0) {
        error_number = errno;
        close(directory_fd);
        (void)rmdir(workspace->raw_path);
        workspace->raw_path[0] = '\0';
        errno = error_number;
        return -1;
    }
    if (!S_ISDIR(workspace->identity.st_mode)) {
        error_number = EINVAL;
        close(directory_fd);
        (void)rmdir(workspace->raw_path);
        workspace->raw_path[0] = '\0';
        errno = error_number;
        return -1;
    }
    slash = strrchr(workspace->raw_path, '/');
    if (slash == NULL) {
        error_number = EINVAL;
        close(directory_fd);
        (void)rmdir(workspace->raw_path);
        workspace->raw_path[0] = '\0';
        errno = error_number;
        return -1;
    }
    leaf_length = strlen(slash + 1u);
    if (leaf_length >= sizeof(workspace->leaf)) {
        error_number = ENAMETOOLONG;
        close(directory_fd);
        (void)rmdir(workspace->raw_path);
        workspace->raw_path[0] = '\0';
        errno = error_number;
        return -1;
    }
    memcpy(workspace->leaf, slash + 1u, leaf_length + 1u);
    if (slash == workspace->raw_path) {
        parent_path[0] = '/';
        parent_path[1] = '\0';
    } else {
        size_t parent_length = (size_t)(slash - workspace->raw_path);
        memcpy(parent_path, workspace->raw_path, parent_length);
        parent_path[parent_length] = '\0';
    }
    if (realpath(parent_path, resolved_root) == NULL) {
        error_number = errno;
        close(directory_fd);
        (void)rmdir(workspace->raw_path);
        workspace->raw_path[0] = '\0';
        workspace->leaf[0] = '\0';
        errno = error_number;
        return -1;
    }
    parent_fd = tc_fd_open(resolved_root,
                           O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (parent_fd < 0) {
        error_number = errno;
        close(directory_fd);
        (void)rmdir(workspace->raw_path);
        workspace->raw_path[0] = '\0';
        workspace->leaf[0] = '\0';
        errno = error_number;
        return -1;
    }
    workspace->parent_fd = parent_fd;
    resolved = realpath(workspace->raw_path, NULL);
    if (resolved == NULL) {
        error_number = errno;
        close(directory_fd);
        (void)remove_workspace(workspace);
        close(workspace->parent_fd);
        workspace->parent_fd = -1;
        workspace->raw_path[0] = '\0';
        workspace->leaf[0] = '\0';
        errno = error_number;
        return -1;
    }
    resolved_length = strlen(resolved);
    if (resolved_length >= sizeof(workspace->path)) {
        free(resolved);
        close(directory_fd);
        (void)remove_workspace(workspace);
        close(workspace->parent_fd);
        workspace->parent_fd = -1;
        workspace->raw_path[0] = '\0';
        workspace->leaf[0] = '\0';
        errno = ENAMETOOLONG;
        return -1;
    }
    memcpy(workspace->path, resolved, resolved_length + 1u);
    free(resolved);
    workspace->fd = directory_fd;
    return 0;
}

int tc_aot_temp_make(TcAotTemp *temporary, const TcAotWorkspace *workspace,
                     const char *name) {
    int file_descriptor;
    int length;
    temporary->fd = -1;
    temporary->path[0] = '\0';
    temporary->name = NULL;
    if (workspace->fd < 0 || name == NULL || name[0] == '\0' ||
        strchr(name, '/') != NULL) {
        errno = EINVAL;
        return -1;
    }
    length = snprintf(temporary->path, sizeof(temporary->path), "%s/%s",
                      workspace->path, name);
    if (length < 0 || (size_t)length >= sizeof(temporary->path)) {
        temporary->path[0] = '\0';
        errno = ENAMETOOLONG;
        return -1;
    }
    file_descriptor = tc_fd_openat(workspace->fd, name,
                                   O_RDWR | O_CREAT | O_EXCL | O_NOFOLLOW |
                                       O_CLOEXEC,
                                   0600);
    if (file_descriptor < 0) {
        return -1;
    }
    if (fstat(file_descriptor, &temporary->identity) != 0) {
        int error_number = errno;
        close(file_descriptor);
        (void)unlinkat(workspace->fd, name, 0);
        errno = error_number;
        return -1;
    }
    temporary->fd = file_descriptor;
    temporary->name = name;
    return 0;
}

TcImplError tc_aot_temp_unlink(TcAotTemp *temporary,
                               const TcAotWorkspace *workspace, int keep) {
    struct stat current;
    if (keep || temporary->name == NULL) {
        return TC_IMPL_OK;
    }
    if (fstatat(workspace->fd, temporary->name, &current,
                AT_SYMLINK_NOFOLLOW) != 0) {
        return errno == ENOENT ? TC_IMPL_OK : open_error();
    }
    if (!tc_aot_same_identity(&current, &temporary->identity)) {
        /* The workspace is private; remove only the replaced directory entry. */
        if (unlinkat(workspace->fd, temporary->name, 0) != 0 &&
            errno != ENOENT) {
            return open_error();
        }
        temporary->path[0] = '\0';
        temporary->name = NULL;
        return TC_IMPL_OK;
    }
    if (unlinkat(workspace->fd, temporary->name, 0) != 0) {
        return TC_IMPL_IO;
    }
    temporary->path[0] = '\0';
    temporary->name = NULL;
    return TC_IMPL_OK;
}

static TcImplError cleanup_temp(TcAotTemp *temporary,
                                const TcAotWorkspace *workspace, int keep) {
    TcImplError impl = TC_IMPL_OK;
    if (temporary->fd >= 0) {
        if (close(temporary->fd) != 0) {
            impl = open_error();
        }
        temporary->fd = -1;
    }
    {
        TcImplError removed = tc_aot_temp_unlink(temporary, workspace, keep);
        if (impl == TC_IMPL_OK) {
            impl = removed;
        }
    }
    temporary->path[0] = '\0';
    temporary->name = NULL;
    return impl;
}

TcImplError tc_aot_workspace_cleanup(TcAotWorkspace *workspace, int keep) {
    TcImplError impl = TC_IMPL_OK;
    if (workspace->fd >= 0) {
        struct stat current;
        if (fstat(workspace->fd, &current) != 0) {
            impl = open_error();
        } else if (!tc_aot_same_identity(&current, &workspace->identity)) {
            impl = TC_IMPL_IO;
        }
        if (close(workspace->fd) != 0) {
            if (impl == TC_IMPL_OK) {
                impl = open_error();
            }
        }
        workspace->fd = -1;
    }
    if (!keep) {
        TcImplError removed = remove_workspace(workspace);
        if (impl == TC_IMPL_OK) {
            impl = removed;
        }
    }
    if (workspace->parent_fd >= 0) {
        if (close(workspace->parent_fd) != 0 && impl == TC_IMPL_OK) {
            impl = open_error();
        }
        workspace->parent_fd = -1;
    }
    workspace->path[0] = '\0';
    workspace->raw_path[0] = '\0';
    workspace->leaf[0] = '\0';
    return impl;
}

TcImplError tc_aot_temps_cleanup(TcAotTemp *assembly, TcAotTemp *object,
                                     TcAotTemp *image,
                                     TcAotWorkspace *workspace, int keep) {
    TcImplError impl = TC_IMPL_OK;
    TcImplError next;
    next = cleanup_temp(assembly, workspace, keep);
    if (impl == TC_IMPL_OK) {
        impl = next;
    }
    next = cleanup_temp(object, workspace, keep);
    if (impl == TC_IMPL_OK) {
        impl = next;
    }
    next = cleanup_temp(image, workspace, keep);
    if (impl == TC_IMPL_OK) {
        impl = next;
    }
    next = tc_aot_workspace_cleanup(workspace, keep);
    if (impl == TC_IMPL_OK) {
        impl = next;
    }
    return impl;
}

TcImplError tc_aot_temp_pair_unlink(TcAotTemp *first, TcAotTemp *second,
                                    const TcAotWorkspace *workspace, int keep) {
    TcImplError impl = tc_aot_temp_unlink(first, workspace, keep);
    TcImplError second_impl = tc_aot_temp_unlink(second, workspace, keep);
    return impl == TC_IMPL_OK ? second_impl : impl;
}
