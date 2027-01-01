/* TC 0.0.54 conditional compilation (standard §2.8).
 *
 * The selector runs before ordinary tokenization.  It validates the closed
 * condition environment, scans directive/raw-asm boundaries and produces an
 * arena-owned byte mask.  A set mask byte is eligible for ordinary LEX; a clear
 * byte is skipped while physical line numbering is preserved.
 */
#ifndef TC_FRONTEND_CONDITIONAL_H
#define TC_FRONTEND_CONDITIONAL_H

#include <stddef.h>
#include <stdint.h>

#include "frontend/diag.h"
#include "frontend/input.h"

#define TC_COND_MAX_NAMES 256u
#define TC_COND_MAX_NAME_BYTES 16384u
#define TC_COND_MAX_DEPTH 64u

typedef enum {
    TC_COND_STATIC = 0,
    TC_COND_VM,
    TC_COND_AOT
} TcConditionMode;

typedef enum {
    TC_COND_TARGET_NONE = 0,
    TC_COND_TARGET_AARCH64,
    TC_COND_TARGET_ARM32,
    TC_COND_TARGET_RISCV32
} TcConditionTarget;

typedef enum {
    TC_COND_PLATFORM_NONE = 0,
    TC_COND_PLATFORM_LINUX_USER,
    TC_COND_PLATFORM_BAREMETAL
} TcConditionPlatform;

typedef struct {
    const char *const *names; /* sorted, unique, borrowed */
    size_t nnames;
    unsigned word_size;       /* 32 or 64 */
    TcConditionMode mode;
    TcConditionTarget target;
    TcConditionPlatform platform;
    int checked;
} TcConditionEnv;

typedef struct {
    uint8_t *active; /* arena-owned, one byte per source byte */
    size_t size;
    TcFrontendDiag diag;
    size_t diag_offset;
    int has_diag;
    int defer_diag;
    int has_conditional;
    TcImplError impl;
} TcConditionalResult;

/* Validate the toolchain-facing IDENT shape for a caller condition name. */
int tc_condition_name_valid(const char *name);

/* Merge, validate, sort and deduplicate two caller-name sets.  Returns
 * TC_IMPL_OK, TC_IMPL_USAGE for an invalid/oversized set, or TC_IMPL_OOM. */
TcImplError tc_condition_set_merge(TcArena *arena,
                                   const char *const *left, size_t nleft,
                                   const char *const *right, size_t nright,
                                   const char ***out_names, size_t *out_count);

/* Select active source bytes for one module.  Returns 0 on success (including
 * a language diagnostic in result->diag), -1 on implementation failure. */
int tc_conditional_select(const char *file, const uint8_t *bytes, size_t size,
                          const TcConditionEnv *env, TcArena *arena,
                          TcConditionalResult *result);

#endif /* TC_FRONTEND_CONDITIONAL_H */
