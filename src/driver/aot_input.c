/* TC 0.0.46 AOT driver support module: aot_input.c. */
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



void input_queue_destroy(TcInputQueue *queue) {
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

size_t input_queue_index(const TcInputQueue *queue, const char *path) {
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
    if (identity != NULL && tc_aot_same_identity(&st, identity)) {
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
            !tc_aot_same_identity(&st, &canonical_st)) {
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

TcImplError input_queue_add(TcInputQueue *queue, const char *path) {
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

TcImplError scan_imports_fd(int fd, const char *path,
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
