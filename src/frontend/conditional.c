/* TC 0.0.54 conditional compilation (standard §2.8). */
#include "frontend/conditional.h"

#include <stdlib.h>
#include <string.h>

typedef struct {
    int parent_active;
    int any_selected;
    int active;
    int else_seen;
    TcSpan if_span;
    size_t if_offset;
} TcCondFrame;

typedef enum {
    TC_COND_BLOCK_FUNC = 0,
    TC_COND_BLOCK_STRUCT,
    TC_COND_BLOCK_ENUM,
    TC_COND_BLOCK_UNSAFE
} TcCondBlockKind;

typedef struct {
    const uint8_t *bytes;
    size_t size;
    const char *file;
    const TcConditionEnv *env;
    TcArena *arena;
    TcConditionalResult *out;
    TcCondFrame stack[TC_COND_MAX_DEPTH];
    size_t depth;
    TcCondBlockKind blocks[TC_FRONTEND_MAX_NESTING];
    size_t nblocks;
    int pending_block;
    int continuation;
    int asm_header_pending;
    int raw_skip;
    int raw_skip_active;
} TcCondScanner;

static int is_digit(uint8_t c) {
    return c >= '0' && c <= '9';
}

static int is_letter(uint8_t c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
}

static int is_ident_char(uint8_t c) {
    return is_letter(c) || is_digit(c) || c == '_';
}

static int is_ident_start(uint8_t c) {
    return is_letter(c) || c == '_';
}

int tc_condition_name_valid(const char *name) {
    size_t i;
    size_t len;
    if (name == NULL) {
        return 0;
    }
    len = strlen(name);
    if (len == 0u || len > TC_COND_MAX_NAME_BYTES ||
        (len >= 3u && memcmp(name, "TC_", 3u) == 0)) {
        return 0;
    }
    if (!is_ident_start((uint8_t)name[0]) ||
        (name[0] == '_' && (len == 1u || !is_ident_char((uint8_t)name[1])))) {
        return 0;
    }
    for (i = 1u; i < len; i++) {
        if (!is_ident_char((uint8_t)name[i])) {
            return 0;
        }
    }
    return 1;
}

static int compare_condition_names(const void *left, const void *right) {
    const char *const *a = (const char *const *)left;
    const char *const *b = (const char *const *)right;
    return strcmp(*a, *b);
}

TcImplError tc_condition_set_merge(TcArena *arena,
                                   const char *const *left, size_t nleft,
                                   const char *const *right, size_t nright,
                                   const char ***out_names, size_t *out_count) {
    const char **names;
    size_t count = 0u;
    size_t i;
    size_t total;
    if (arena == NULL || out_names == NULL || out_count == NULL ||
        (nleft != 0u && left == NULL) || (nright != 0u && right == NULL) ||
        nleft > SIZE_MAX - nright) {
        return TC_IMPL_USAGE;
    }
    *out_names = NULL;
    *out_count = 0u;
    total = nleft + nright;
    if (total == 0u) {
        return TC_IMPL_OK;
    }
    if (total > SIZE_MAX / sizeof(*names)) {
        return TC_IMPL_OOM;
    }
    names = (const char **)tc_arena_alloc(arena, total * sizeof(*names));
    if (names == NULL) {
        return TC_IMPL_OOM;
    }
    for (i = 0u; i < nleft; i++) {
        if (!tc_condition_name_valid(left[i])) {
            return TC_IMPL_USAGE;
        }
        names[count++] = left[i];
    }
    for (i = 0u; i < nright; i++) {
        if (!tc_condition_name_valid(right[i])) {
            return TC_IMPL_USAGE;
        }
        names[count++] = right[i];
    }
    qsort(names, count, sizeof(*names), compare_condition_names);
    for (i = 1u; i < count; i++) {
        if (strcmp(names[i - 1u], names[i]) == 0) {
            size_t j;
            for (j = i + 1u; j < count; j++) {
                names[j - 1u] = names[j];
            }
            count--;
            i--;
        }
    }
    if (count > TC_COND_MAX_NAMES) {
        return TC_IMPL_USAGE;
    }
    *out_names = names;
    *out_count = count;
    return TC_IMPL_OK;
}

static void cond_diag(TcCondScanner *scanner, TcDiagCode code, TcStage stage,
                      uint32_t line, uint32_t column, size_t valid_prefix,
                      size_t invalid_offset, size_t source_offset) {
    TcFrontendDiag *diag = &scanner->out->diag;
    memset(diag, 0, sizeof(*diag));
    diag->code = code;
    diag->stage = stage;
    diag->span.file = scanner->file;
    diag->span.line = line;
    diag->span.column = column;
    diag->span.valid_prefix_bytes = valid_prefix;
    diag->span.invalid_byte_offset = invalid_offset;
    scanner->out->diag_offset = source_offset;
    scanner->out->has_diag = 1;
    scanner->out->defer_diag = 1;
    scanner->out->impl = TC_IMPL_OK;
}

static int cond_utf8_fail(TcCondScanner *scanner, uint32_t line, uint32_t column,
                          size_t prefix, size_t invalid_offset) {
    cond_diag(scanner, TC_CE_SYNTAX, TC_STAGE_LEX, line,
              column + (uint32_t)prefix, invalid_offset, invalid_offset,
              invalid_offset);
    scanner->out->defer_diag = 0;
    return -1;
}

static int validate_utf8(TcCondScanner *scanner) {
    size_t offset = 0u;
    uint32_t line = 1u;
    uint32_t column = 1u;
    if (scanner->size >= 3u && scanner->bytes[0] == 0xefu &&
        scanner->bytes[1] == 0xbbu && scanner->bytes[2] == 0xbfu) {
        cond_diag(scanner, TC_CE_SYNTAX, TC_STAGE_LEX, 1u, 1u, 0u,
                  TC_SPAN_NO_INVALID_BYTE, 0u);
        scanner->out->defer_diag = 0;
        return -1;
    }
    while (offset < scanner->size) {
        uint8_t lead = scanner->bytes[offset];
        if (lead == 0u) {
            cond_diag(scanner, TC_CE_SYNTAX, TC_STAGE_LEX, line, column, 0u,
                      TC_SPAN_NO_INVALID_BYTE, offset);
            scanner->out->defer_diag = 0;
            return -1;
        }
        if (lead < 0x80u) {
            offset++;
            if (lead == '\n' || lead == '\r') {
                if (lead == '\r' && offset < scanner->size &&
                    scanner->bytes[offset] == '\n') {
                    offset++;
                }
                line++;
                column = 1u;
            } else {
                column++;
            }
            continue;
        }
        {
            size_t need;
            size_t i;
            uint32_t value;
            if (lead >= 0xc2u && lead <= 0xdfu) {
                need = 1u;
                value = lead & 0x1fu;
            } else if (lead >= 0xe0u && lead <= 0xefu) {
                need = 2u;
                value = lead & 0x0fu;
            } else if (lead >= 0xf0u && lead <= 0xf4u) {
                need = 3u;
                value = lead & 0x07u;
            } else {
                return cond_utf8_fail(scanner, line, column, 0u, offset);
            }
            for (i = 1u; i <= need; i++) {
                uint8_t cont;
                if (offset + i >= scanner->size) {
                    return cond_utf8_fail(scanner, line, column, i, offset + i);
                }
                cont = scanner->bytes[offset + i];
                if (cont < 0x80u || cont > 0xbfu) {
                    return cond_utf8_fail(scanner, line, column, i, offset + i);
                }
                if (i == 1u) {
                    if ((lead == 0xe0u && cont < 0xa0u) ||
                        (lead == 0xedu && cont > 0x9fu) ||
                        (lead == 0xf0u && cont < 0x90u) ||
                        (lead == 0xf4u && cont > 0x8fu)) {
                        return cond_utf8_fail(scanner, line, column, i, offset + i);
                    }
                }
                value = (value << 6) | (uint32_t)(cont & 0x3fu);
            }
            (void)value;
            offset += need + 1u;
            column++;
        }
    }
    return 0;
}

static int env_contains(const TcConditionEnv *env, const char *name,
                        size_t length) {
    size_t lo = 0u;
    size_t hi = env->nnames;
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2u;
        const char *candidate = env->names[mid];
        size_t candidate_len = strlen(candidate);
        size_t common = length < candidate_len ? length : candidate_len;
        int cmp = memcmp(name, candidate, common);
        if (cmp == 0) {
            cmp = length < candidate_len ? -1 : (length > candidate_len ? 1 : 0);
        }
        if (cmp == 0) {
            return 1;
        }
        if (cmp < 0) {
            hi = mid;
        } else {
            lo = mid + 1u;
        }
    }
#define ENV_WORD(text) (length == sizeof(text) - 1u && memcmp(name, text, length) == 0)
    if (ENV_WORD("TC_W32")) {
        return env->word_size == 32u;
    }
    if (ENV_WORD("TC_W64")) {
        return env->word_size == 64u;
    }
    if (ENV_WORD("TC_STATIC")) {
        return env->mode == TC_COND_STATIC;
    }
    if (ENV_WORD("TC_VM")) {
        return env->mode == TC_COND_VM;
    }
    if (ENV_WORD("TC_AOT")) {
        return env->mode == TC_COND_AOT;
    }
    if (ENV_WORD("TC_AARCH64")) {
        return env->target == TC_COND_TARGET_AARCH64;
    }
    if (ENV_WORD("TC_ARM32")) {
        return env->target == TC_COND_TARGET_ARM32;
    }
    if (ENV_WORD("TC_RISCV32")) {
        return env->target == TC_COND_TARGET_RISCV32;
    }
    if (ENV_WORD("TC_LINUX_USER")) {
        return env->platform == TC_COND_PLATFORM_LINUX_USER;
    }
    if (ENV_WORD("TC_BAREMETAL")) {
        return env->platform == TC_COND_PLATFORM_BAREMETAL;
    }
    if (ENV_WORD("TC_CHECKED")) {
        return env->checked != 0;
    }
    if (ENV_WORD("TC_UNCHECKED")) {
        return env->checked == 0;
    }
#undef ENV_WORD
    return 0;
}

typedef enum {
    TC_COND_WORD_NAME = 0,
    TC_COND_WORD_TRUE,
    TC_COND_WORD_FALSE,
    TC_COND_WORD_NOT,
    TC_COND_WORD_AND,
    TC_COND_WORD_OR,
    TC_COND_WORD_DEFINED,
    TC_COND_WORD_THEN,
    TC_COND_WORD_KEYWORD
} TcCondWordKind;

static TcCondWordKind cond_word_kind(const uint8_t *bytes, size_t start,
                                     size_t length) {
    static const char *const keywords[] = {
        "var", "const", "struct", "enum", "func", "import", "public",
        "private", "readonly", "static", "label", "end", "unsafe", "void",
        "bool", "int8", "uint8", "int16", "uint16", "int32", "uint32",
        "int64", "uint64", "isize", "usize", "float32", "float64", "ptr",
        "fnptr", "nullptr", "inf", "nan", "Self",
        "add", "sub", "mul", "div", "mod", "neg", "abs", "shl", "shr",
        "xor", "eq", "ne", "lt", "le", "gt", "ge", "cast", "trunc",
        "bitcast", "copy", "load", "store", "memmove", "addr", "ptradd",
        "ptrsub", "ptrdiff", "ptreq", "ptrne", "ptrlt", "ptrle", "ptrgt",
        "ptrge", "funcaddr", "funceq", "funcne", "call", "call_indirect",
        "make", "sizeof", "br", "br_if", "switch", "return", "trap", "read",
        "write", "writeln"
    };
    size_t i;
#define WORD(text) (length == sizeof(text) - 1u && memcmp(bytes + start, text, length) == 0)
    if (WORD("true")) {
        return TC_COND_WORD_TRUE;
    }
    if (WORD("false")) {
        return TC_COND_WORD_FALSE;
    }
    if (WORD("not")) {
        return TC_COND_WORD_NOT;
    }
    if (WORD("and")) {
        return TC_COND_WORD_AND;
    }
    if (WORD("or")) {
        return TC_COND_WORD_OR;
    }
    if (WORD("defined")) {
        return TC_COND_WORD_DEFINED;
    }
    if (WORD("then")) {
        return TC_COND_WORD_THEN;
    }
    for (i = 0u; i < sizeof(keywords) / sizeof(keywords[0]); i++) {
        size_t keyword_length = strlen(keywords[i]);
        if (length == keyword_length &&
            memcmp(bytes + start, keywords[i], length) == 0) {
            return TC_COND_WORD_KEYWORD;
        }
    }
#undef WORD
    return TC_COND_WORD_NAME;
}

static uint32_t offset_column(const TcCondScanner *scanner, size_t line_start,
                              size_t offset) {
    size_t i = line_start;
    uint32_t column = 1u;
    while (i < offset) {
        uint8_t c = scanner->bytes[i];
        if (c < 0x80u || c >= 0xc0u) {
            column++;
        }
        i++;
    }
    return column;
}

typedef struct {
    TcCondScanner *scanner;
    size_t pos;
    size_t end;
    size_t line_start;
    uint32_t line;
    int depth;
    int evaluated;
    int value;
    int empty;
    int syntax_error;
    size_t syntax_offset;
    int depth_error;
    size_t depth_offset;
    int unknown_error;
    size_t unknown_offset;
    int impl_error;
} TcCondExpr;

static void expr_skip_space(TcCondExpr *expr) {
    while (expr->pos < expr->end &&
           (expr->scanner->bytes[expr->pos] == ' ' ||
            expr->scanner->bytes[expr->pos] == '\t')) {
        expr->pos++;
    }
}

static int expr_read_word(TcCondExpr *expr, size_t *start, size_t *length,
                          TcCondWordKind *kind) {
    size_t pos;
    expr_skip_space(expr);
    pos = expr->pos;
    if (pos >= expr->end || !is_ident_start(expr->scanner->bytes[pos])) {
        return 0;
    }
    if (expr->scanner->bytes[pos] == '_' &&
        (pos + 1u >= expr->end || !is_ident_char(expr->scanner->bytes[pos + 1u]))) {
        return 0;
    }
    *start = pos;
    pos++;
    while (pos < expr->end && is_ident_char(expr->scanner->bytes[pos])) {
        pos++;
    }
    *length = pos - *start;
    if (*length > TC_FRONTEND_MAX_TOKEN_BYTES) {
        expr->impl_error = 1;
        expr->scanner->out->impl = TC_IMPL_INTERNAL;
        return 0;
    }
    *kind = cond_word_kind(expr->scanner->bytes, *start, *length);
    expr->pos = pos;
    return 1;
}

static int expr_peek_word(TcCondExpr *expr, size_t *start, size_t *length,
                          TcCondWordKind *kind) {
    size_t saved = expr->pos;
    int ok = expr_read_word(expr, start, length, kind);
    expr->pos = saved;
    return ok;
}

static void expr_syntax(TcCondExpr *expr, size_t offset) {
    if (!expr->syntax_error) {
        expr->syntax_error = 1;
        expr->syntax_offset = offset;
    }
}

static void expr_nest(TcCondExpr *expr, size_t offset) {
    expr->depth++;
    if ((unsigned)expr->depth > TC_COND_MAX_DEPTH && !expr->depth_error) {
        expr->depth_error = 1;
        expr->depth_offset = offset;
    }
}

static int expr_parse_or(TcCondExpr *expr);

static int expr_parse_atom(TcCondExpr *expr) {
    size_t start;
    size_t length;
    TcCondWordKind kind;
    expr_skip_space(expr);
    if (expr->pos >= expr->end) {
        expr_syntax(expr, expr->pos);
        return 0;
    }
    if (expr->scanner->bytes[expr->pos] == '(') {
        size_t open = expr->pos++;
        expr_nest(expr, open);
        if (expr->depth_error) {
            return 0;
        }
        if (!expr_parse_or(expr)) {
            return 0;
        }
        expr_skip_space(expr);
        if (expr->pos >= expr->end || expr->scanner->bytes[expr->pos] != ')') {
            expr_syntax(expr, expr->pos);
            return 0;
        }
        expr->pos++;
        expr->depth--;
        return 1;
    }
    if (!expr_read_word(expr, &start, &length, &kind)) {
        expr_syntax(expr, expr->pos);
        return 0;
    }
    if (kind == TC_COND_WORD_THEN) {
        expr->empty = 1;
        expr->pos = start;
        return 1;
    }
    expr->empty = 0;
    if (kind == TC_COND_WORD_TRUE || kind == TC_COND_WORD_FALSE) {
        expr->value = kind == TC_COND_WORD_TRUE;
        return 1;
    }
    if (kind == TC_COND_WORD_DEFINED) {
        expr_skip_space(expr);
        if (expr->pos < expr->end && expr->scanner->bytes[expr->pos] == '(') {
            size_t name_start;
            size_t name_length;
            TcCondWordKind name_kind;
            expr->pos++;
            name_start = expr->pos;
            if (!expr_read_word(expr, &name_start, &name_length, &name_kind) ||
                name_kind != TC_COND_WORD_NAME) {
                expr_syntax(expr, name_start);
                return 0;
            }
            expr_skip_space(expr);
            if (expr->pos >= expr->end || expr->scanner->bytes[expr->pos] != ')') {
                expr_syntax(expr, expr->pos);
                return 0;
            }
            expr->pos++;
            expr->value = env_contains(
                expr->scanner->env,
                (const char *)expr->scanner->bytes + name_start, name_length);
            return 1;
        }
    }
    if (kind == TC_COND_WORD_NOT || kind == TC_COND_WORD_AND ||
        kind == TC_COND_WORD_OR || kind == TC_COND_WORD_DEFINED ||
        kind == TC_COND_WORD_KEYWORD) {
        expr_syntax(expr, start);
        return 0;
    }
    expr->value = env_contains(expr->scanner->env,
                               (const char *)expr->scanner->bytes + start, length);
    if (expr->evaluated && !expr->value && !expr->unknown_error) {
        expr->unknown_error = 1;
        expr->unknown_offset = start;
    }
    return 1;
}

static int expr_parse_unary(TcCondExpr *expr) {
    size_t start;
    size_t length;
    TcCondWordKind kind;
    expr_skip_space(expr);
    if (expr_peek_word(expr, &start, &length, &kind) &&
        kind == TC_COND_WORD_NOT) {
        (void)expr_read_word(expr, &start, &length, &kind);
        expr_nest(expr, start);
        if (expr->depth_error) {
            return 0;
        }
        if (!expr_parse_unary(expr)) {
            return 0;
        }
        expr->value = !expr->value;
        expr->depth--;
        return 1;
    }
    return expr_parse_atom(expr);
}

static int expr_parse_and(TcCondExpr *expr) {
    int left;
    if (!expr_parse_unary(expr)) {
        return 0;
    }
    left = expr->value != 0;
    for (;;) {
        size_t start;
        size_t length;
        TcCondWordKind kind;
        expr_skip_space(expr);
        if (!expr_peek_word(expr, &start, &length, &kind) ||
            kind != TC_COND_WORD_AND) {
            return 1;
        }
        (void)expr_read_word(expr, &start, &length, &kind);
        if (!expr_parse_unary(expr)) {
            return 0;
        }
        expr->value = left && expr->value;
        left = expr->value != 0;
    }
}

static int expr_parse_or(TcCondExpr *expr) {
    int left;
    if (!expr_parse_and(expr)) {
        return 0;
    }
    left = expr->value != 0;
    for (;;) {
        size_t start;
        size_t length;
        TcCondWordKind kind;
        expr_skip_space(expr);
        if (!expr_peek_word(expr, &start, &length, &kind) ||
            kind != TC_COND_WORD_OR) {
            return 1;
        }
        (void)expr_read_word(expr, &start, &length, &kind);
        if (!expr_parse_and(expr)) {
            return 0;
        }
        expr->value = left || expr->value;
        left = expr->value != 0;
    }
}

typedef struct {
    size_t start;
    size_t end;
    size_t next;
    uint32_t line;
} TcCondLine;

static TcCondLine cond_next_line(const TcCondScanner *scanner, size_t start,
                                 uint32_t line) {
    TcCondLine result;
    size_t end = start;
    result.start = start;
    result.line = line;
    while (end < scanner->size && scanner->bytes[end] != '\n' &&
           scanner->bytes[end] != '\r') {
        end++;
    }
    result.end = end;
    result.next = end;
    if (result.next < scanner->size) {
        if (scanner->bytes[result.next] == '\r' &&
            result.next + 1u < scanner->size &&
            scanner->bytes[result.next + 1u] == '\n') {
            result.next += 2u;
        } else {
            result.next++;
        }
    }
    return result;
}

static size_t cond_comment_start(const TcCondScanner *scanner, size_t start,
                                 size_t end) {
    size_t i;
    for (i = start; i + 2u < end; i++) {
        if (scanner->bytes[i] == '/' && scanner->bytes[i + 1u] == '/' &&
            scanner->bytes[i + 2u] == '/') {
            return i;
        }
    }
    return end;
}

static void cond_mark_line(TcCondScanner *scanner, const TcCondLine *line,
                           int active) {
    size_t i;
    if (active) {
        memset(scanner->out->active + line->start, 1, line->end - line->start);
    }
    for (i = line->end; i < line->next; i++) {
        scanner->out->active[i] = 1u;
    }
}

static int cond_current_active(const TcCondScanner *scanner) {
    return scanner->depth == 0u || scanner->stack[scanner->depth - 1u].active;
}

static int cond_is_raw_end(const TcCondScanner *scanner, const TcCondLine *line) {
    size_t start = line->start;
    size_t end = line->end;
    while (start < end && (scanner->bytes[start] == ' ' ||
                           scanner->bytes[start] == '\t')) {
        start++;
    }
    while (end > start && (scanner->bytes[end - 1u] == ' ' ||
                           scanner->bytes[end - 1u] == '\t')) {
        end--;
    }
    return end - start == 3u && memcmp(scanner->bytes + start, "end", 3u) == 0;
}

static size_t cond_content_end(const TcCondScanner *scanner,
                               const TcCondLine *line) {
    size_t end = cond_comment_start(scanner, line->start, line->end);
    while (end > line->start &&
           (scanner->bytes[end - 1u] == ' ' ||
            scanner->bytes[end - 1u] == '\t')) {
        end--;
    }
    return end;
}

static int cond_line_has_continuation(const TcCondScanner *scanner,
                                      const TcCondLine *line) {
    size_t end = cond_comment_start(scanner, line->start, line->end);
    return end == line->end && end > line->start &&
           scanner->bytes[end - 1u] == '\\';
}

static int cond_line_ends_then(const TcCondScanner *scanner,
                               const TcCondLine *line) {
    size_t end = cond_content_end(scanner, line);
    static const char then[] = "then";
    return end - line->start >= sizeof(then) - 1u &&
           memcmp(scanner->bytes + end - (sizeof(then) - 1u), then,
                  sizeof(then) - 1u) == 0 &&
           (end - (sizeof(then) - 1u) == line->start ||
            !is_ident_char(scanner->bytes[end - sizeof(then)]));
}

static int cond_line_is_end(const TcCondScanner *scanner,
                            const TcCondLine *line) {
    size_t start = line->start;
    size_t end = cond_content_end(scanner, line);
    while (start < end && (scanner->bytes[start] == ' ' ||
                           scanner->bytes[start] == '\t')) {
        start++;
    }
    return end - start == 3u &&
           memcmp(scanner->bytes + start, "end", 3u) == 0;
}

static int cond_line_asm_candidate(const TcCondScanner *scanner,
                                   const TcCondLine *line) {
    size_t pos = line->start;
    size_t end = cond_comment_start(scanner, line->start, line->end);
    int previous_eq = 0;
    int saw_asm = 0;
    while (pos < end) {
        uint8_t c = scanner->bytes[pos];
        if (c == ' ' || c == '\t') {
            pos++;
            continue;
        }
        if (c == '=') {
            previous_eq = 1;
            pos++;
            continue;
        }
        if (is_ident_start(c)) {
            size_t start = pos++;
            size_t length;
            while (pos < end && is_ident_char(scanner->bytes[pos])) {
                pos++;
            }
            length = pos - start;
            if (previous_eq && length == 3u &&
                memcmp(scanner->bytes + start, "asm", 3u) == 0) {
                size_t selector = pos;
                if (selector < end && scanner->bytes[selector] == '.') {
                    selector++;
                    if (selector < end &&
                        is_ident_start(scanner->bytes[selector])) {
                        saw_asm = 1;
                    }
                }
            }
            previous_eq = 0;
            continue;
        }
        previous_eq = 0;
        pos++;
    }
    return saw_asm;
}

static int cond_is_asm_header(const TcCondScanner *scanner,
                              const TcCondLine *line) {
    return cond_line_asm_candidate(scanner, line) &&
           cond_line_ends_then(scanner, line);
}

static int cond_line_block_keyword(const TcCondScanner *scanner,
                                   const TcCondLine *line, TcCondBlockKind *kind) {
    size_t pos = line->start;
    size_t end = cond_comment_start(scanner, line->start, line->end);
    int saw_func = 0;
    int saw_struct = 0;
    int saw_enum = 0;
    int saw_unsafe = 0;
    while (pos < end) {
        uint8_t c = scanner->bytes[pos];
        if (is_ident_start(c)) {
            size_t start = pos++;
            size_t length;
            while (pos < end && is_ident_char(scanner->bytes[pos])) {
                pos++;
            }
            length = pos - start;
            if (length == 4u && memcmp(scanner->bytes + start, "func", 4u) == 0) {
                saw_func = 1;
            } else if (length == 6u &&
                       memcmp(scanner->bytes + start, "struct", 6u) == 0) {
                saw_struct = 1;
            } else if (length == 4u &&
                       memcmp(scanner->bytes + start, "enum", 4u) == 0) {
                saw_enum = 1;
            } else if (length == 6u &&
                       memcmp(scanner->bytes + start, "unsafe", 6u) == 0 &&
                       (start == line->start || scanner->bytes[start - 1u] != '@')) {
                saw_unsafe = 1;
            }
            continue;
        }
        pos++;
    }
    if (saw_func) {
        *kind = TC_COND_BLOCK_FUNC;
    } else if (saw_struct) {
        *kind = TC_COND_BLOCK_STRUCT;
    } else if (saw_enum) {
        *kind = TC_COND_BLOCK_ENUM;
    } else if (saw_unsafe) {
        *kind = TC_COND_BLOCK_UNSAFE;
    } else {
        return 0;
    }
    return 1;
}

static void cond_push_block(TcCondScanner *scanner, TcCondBlockKind kind) {
    if (scanner->nblocks >= sizeof(scanner->blocks) / sizeof(scanner->blocks[0])) {
        scanner->out->impl = TC_IMPL_INTERNAL;
        return;
    }
    scanner->blocks[scanner->nblocks++] = kind;
}

static int cond_update_blocks(TcCondScanner *scanner, const TcCondLine *line,
                              int active) {
    int asm_header = 0;
    if (!active) {
        scanner->continuation = 0;
        scanner->pending_block = -1;
        scanner->asm_header_pending = 0;
        return 0;
    }
    if (scanner->pending_block >= 0) {
        if (cond_line_ends_then(scanner, line)) {
            cond_push_block(scanner, (TcCondBlockKind)scanner->pending_block);
        }
        scanner->pending_block = -1;
    }
    if (scanner->asm_header_pending) {
        asm_header = cond_line_ends_then(scanner, line);
        scanner->asm_header_pending = 0;
    }
    if (cond_line_is_end(scanner, line)) {
        if (scanner->nblocks != 0u) {
            scanner->nblocks--;
        }
    } else {
        TcCondBlockKind kind;
        if (cond_line_block_keyword(scanner, line, &kind)) {
            if (cond_line_ends_then(scanner, line)) {
                cond_push_block(scanner, kind);
            } else if (cond_line_has_continuation(scanner, line)) {
                scanner->pending_block = (int)kind;
            }
        } else if (cond_line_asm_candidate(scanner, line) &&
                   !cond_line_ends_then(scanner, line) &&
                   cond_line_has_continuation(scanner, line)) {
            scanner->asm_header_pending = 1;
        }
    }
    scanner->continuation = cond_line_has_continuation(scanner, line);
    return asm_header;
}

typedef enum {
    TC_COND_DIR_NONE = 0,
    TC_COND_DIR_IF,
    TC_COND_DIR_ELSE_IF,
    TC_COND_DIR_ELSE,
    TC_COND_DIR_END,
    TC_COND_DIR_PATTERN
} TcCondDirective;

static TcCondDirective cond_directive_token_at(const TcCondScanner *scanner,
                                               size_t pos, size_t end,
                                               size_t *keyword_end) {
    if (pos >= end || scanner->bytes[pos] != '#') {
        return TC_COND_DIR_NONE;
    }
#define DIRECTIVE(text, kind) \
    if (end - pos >= sizeof(text) - 1u && \
        memcmp(scanner->bytes + pos, text, sizeof(text) - 1u) == 0 && \
        (pos + sizeof(text) - 1u == end || \
         !is_ident_char(scanner->bytes[pos + sizeof(text) - 1u]))) { \
        *keyword_end = pos + sizeof(text) - 1u; \
        return kind; \
    }
    DIRECTIVE("#else-if", TC_COND_DIR_ELSE_IF)
    DIRECTIVE("#if", TC_COND_DIR_IF)
    DIRECTIVE("#else", TC_COND_DIR_ELSE)
    DIRECTIVE("#end", TC_COND_DIR_END)
    DIRECTIVE("#program", TC_COND_DIR_PATTERN)
    DIRECTIVE("#lib", TC_COND_DIR_PATTERN)
#undef DIRECTIVE
    return TC_COND_DIR_NONE;
}

static TcCondDirective cond_directive_at(const TcCondScanner *scanner,
                                         const TcCondLine *line,
                                         size_t *keyword_end) {
    size_t pos = line->start;
    while (pos < line->end && (scanner->bytes[pos] == ' ' ||
                               scanner->bytes[pos] == '\t')) {
        pos++;
    }
    if (pos >= line->end || scanner->bytes[pos] != '#') {
        return TC_COND_DIR_NONE;
    }
    return cond_directive_token_at(scanner, pos, line->end, keyword_end);
}

static int cond_parse_expression(TcCondScanner *scanner, size_t line_start,
                                 size_t line_end, size_t expression_start,
                                 uint32_t line_number, int evaluated,
                                 int *value) {
    size_t end = cond_comment_start(scanner, expression_start, line_end);
    size_t trimmed = end;
    TcCondExpr expr;
    memset(&expr, 0, sizeof(expr));
    while (trimmed > expression_start &&
           (scanner->bytes[trimmed - 1u] == ' ' ||
            scanner->bytes[trimmed - 1u] == '\t')) {
        trimmed--;
    }
    if (trimmed > expression_start && scanner->bytes[trimmed - 1u] == '\\') {
        cond_diag(scanner, TC_CE_COND_DIRECTIVE, TC_STAGE_SYN, line_number,
                  offset_column(scanner, line_start, trimmed - 1u), 0u,
                  TC_SPAN_NO_INVALID_BYTE, trimmed - 1u);
        return -1;
    }
    expr.scanner = scanner;
    expr.pos = expression_start;
    expr.end = trimmed;
    expr.line_start = line_start;
    expr.line = line_number;
    expr.evaluated = evaluated;
    (void)expr_parse_or(&expr);
    expr_skip_space(&expr);
    if (expr.impl_error) {
        return -1;
    }
    if (expr.empty) {
        expr_syntax(&expr, expr.pos);
    }
    if (expr.pos < expr.end) {
        size_t start;
        size_t length;
        TcCondWordKind kind;
        if (expr_peek_word(&expr, &start, &length, &kind) &&
            kind == TC_COND_WORD_THEN) {
            (void)expr_read_word(&expr, &start, &length, &kind);
            expr_skip_space(&expr);
            if (expr.pos < expr.end) {
                cond_diag(scanner, TC_CE_COND_DIRECTIVE, TC_STAGE_SYN,
                          line_number, offset_column(scanner, line_start, expr.pos),
                          0u, TC_SPAN_NO_INVALID_BYTE, expr.pos);
                return -1;
            }
        } else {
            expr_syntax(&expr, expr.pos);
        }
    } else {
        expr_syntax(&expr, expr.end);
    }
    if (expr.depth_error) {
        cond_diag(scanner, TC_CE_COND_DEPTH, TC_STAGE_SYN, line_number,
                  offset_column(scanner, line_start, expr.depth_offset), 0u,
                  TC_SPAN_NO_INVALID_BYTE, expr.depth_offset);
        return -1;
    }
    if (expr.syntax_error) {
        cond_diag(scanner, TC_CE_COND_EXPRESSION, TC_STAGE_SYN, line_number,
                  offset_column(scanner, line_start, expr.syntax_offset), 0u,
                  TC_SPAN_NO_INVALID_BYTE, expr.syntax_offset);
        return -1;
    }
    if (expr.unknown_error) {
        cond_diag(scanner, TC_CE_COND_UNKNOWN_NAME, TC_STAGE_SYN, line_number,
                  offset_column(scanner, line_start, expr.unknown_offset), 0u,
                  TC_SPAN_NO_INVALID_BYTE, expr.unknown_offset);
        return -1;
    }
    *value = expr.value != 0;
    return 0;
}

static int cond_plain_tail(TcCondScanner *scanner, size_t line_start,
                           size_t line_end, size_t start, uint32_t line_number) {
    size_t end = cond_comment_start(scanner, start, line_end);
    while (start < end && (scanner->bytes[start] == ' ' ||
                           scanner->bytes[start] == '\t')) {
        start++;
    }
    if (start < end) {
        cond_diag(scanner, TC_CE_COND_DIRECTIVE, TC_STAGE_SYN, line_number,
                  offset_column(scanner, line_start, start), 0u,
                  TC_SPAN_NO_INVALID_BYTE, start);
        return -1;
    }
    return 0;
}

static size_t cond_misplaced_directive_offset(const TcCondScanner *scanner,
                                              const TcCondLine *line) {
    size_t pos = line->start;
    size_t end = cond_comment_start(scanner, line->start, line->end);
    while (pos < end) {
        size_t keyword_end;
        TcCondDirective kind;
        if (scanner->bytes[pos] != '#') {
            pos++;
            continue;
        }
        kind = cond_directive_token_at(scanner, pos, end, &keyword_end);
        if (kind != TC_COND_DIR_NONE && kind != TC_COND_DIR_PATTERN &&
            pos != line->start) {
            return pos;
        }
        pos++;
    }
    return SIZE_MAX;
}

static size_t cond_inactive_charset_offset(const TcCondScanner *scanner,
                                           const TcCondLine *line) {
    size_t i;
    size_t end = cond_comment_start(scanner, line->start, line->end);
    for (i = line->start; i < end; i++) {
        uint8_t c = scanner->bytes[i];
        int allowed = is_letter(c) || is_digit(c) || c == ' ' || c == '\t' ||
                      c == '_' || c == '+' || c == '-' || c == '#' ||
                      c == '=' || c == ':' || c == ',' || c == '(' ||
                      c == ')' || c == '<' || c == '>' || c == '.' ||
                      c == '@' || c == '\\' || c == '/';
        if (!allowed) {
            return i;
        }
    }
    return SIZE_MAX;
}

static int cond_may_have_directive(const uint8_t *bytes, size_t size) {
    size_t i;
    for (i = 0u; i < size; i++) {
        if (bytes[i] != '#') {
            continue;
        }
#define MAYBE(text)                                                              \
        (size - i >= sizeof(text) - 1u &&                                         \
         memcmp(bytes + i, text, sizeof(text) - 1u) == 0 &&                        \
         (i + sizeof(text) - 1u == size ||                                       \
          !is_ident_char(bytes[i + sizeof(text) - 1u])))
        if (MAYBE("#if") || MAYBE("#else-if") || MAYBE("#else") || MAYBE("#end")) {
            return 1;
        }
#undef MAYBE
    }
    return 0;
}

int tc_conditional_select(const char *file, const uint8_t *bytes, size_t size,
                           const TcConditionEnv *env, TcArena *arena,
                           TcConditionalResult *result) {
    TcCondScanner scanner;
    size_t offset = 0u;
    uint32_t line_number = 1u;
    if (file == NULL || arena == NULL || result == NULL || env == NULL ||
        (bytes == NULL && size != 0u) || env->nnames > TC_COND_MAX_NAMES ||
        (env->nnames != 0u && env->names == NULL) ||
        (env->word_size != 32u && env->word_size != 64u) ||
        env->mode < TC_COND_STATIC || env->mode > TC_COND_AOT ||
        env->target < TC_COND_TARGET_NONE || env->target > TC_COND_TARGET_RISCV32 ||
        env->platform < TC_COND_PLATFORM_NONE ||
        env->platform > TC_COND_PLATFORM_BAREMETAL) {
        return -1;
    }
    memset(result, 0, sizeof(*result));
    result->impl = TC_IMPL_OK;
    result->active = (uint8_t *)tc_arena_alloc0(arena, size == 0u ? 1u : size);
    if (result->active == NULL) {
        result->impl = TC_IMPL_OOM;
        return -1;
    }
    result->size = size;
    memset(&scanner, 0, sizeof(scanner));
    scanner.bytes = bytes;
    scanner.size = size;
    scanner.file = file;
    scanner.env = env;
    scanner.arena = arena;
    scanner.out = result;
    scanner.pending_block = -1;
    if (!cond_may_have_directive(bytes, size)) {
        memset(result->active, 1, size);
        return 0;
    }
    result->has_conditional = 1;
    if (validate_utf8(&scanner) != 0) {
        return 0;
    }
    while (offset < size) {
        TcCondLine line = cond_next_line(&scanner, offset, line_number);
        size_t first = line.start;
        while (first < line.end && (bytes[first] == ' ' || bytes[first] == '\t')) {
            first++;
        }
        if (scanner.raw_skip) {
            if (cond_is_raw_end(&scanner, &line)) {
                scanner.raw_skip = 0;
            }
            cond_mark_line(&scanner, &line, scanner.raw_skip_active);
            offset = line.next;
            line_number++;
            continue;
        }
        if (first == line.end ||
            (bytes[first] == '/' && first + 2u < line.end &&
             bytes[first + 1u] == '/' && bytes[first + 2u] == '/')) {
            cond_mark_line(&scanner, &line, cond_current_active(&scanner));
            scanner.continuation = 0;
            scanner.pending_block = -1;
            scanner.asm_header_pending = 0;
            offset = line.next;
            line_number++;
            continue;
        }
        {
            size_t keyword_end = first;
            TcCondDirective directive = cond_directive_at(&scanner, &line,
                                                          &keyword_end);
            if (directive == TC_COND_DIR_PATTERN) {
                if (scanner.depth != 0u) {
                    cond_diag(&scanner, TC_CE_COND_DIRECTIVE, TC_STAGE_SYN,
                              line.line, offset_column(&scanner, line.start, first),
                              0u, TC_SPAN_NO_INVALID_BYTE, first);
                    return 0;
                }
                cond_mark_line(&scanner, &line, 1);
                offset = line.next;
                line_number++;
                continue;
            }
            if (directive != TC_COND_DIR_NONE) {
                int active = cond_current_active(&scanner);
                if (scanner.continuation || scanner.pending_block >= 0 ||
                    (scanner.nblocks != 0u &&
                     (scanner.blocks[scanner.nblocks - 1u] == TC_COND_BLOCK_STRUCT ||
                      scanner.blocks[scanner.nblocks - 1u] == TC_COND_BLOCK_ENUM))) {
                    cond_diag(&scanner, TC_CE_COND_DIRECTIVE, TC_STAGE_SYN,
                              line.line, offset_column(&scanner, line.start, first),
                              0u, TC_SPAN_NO_INVALID_BYTE, first);
                    return 0;
                }
                cond_mark_line(&scanner, &line, 0);
                if (directive == TC_COND_DIR_IF) {
                    int value = 0;
                    if (scanner.depth >= TC_COND_MAX_DEPTH) {
                        cond_diag(&scanner, TC_CE_COND_DEPTH, TC_STAGE_SYN,
                                  line.line, offset_column(&scanner, line.start, first),
                                  0u, TC_SPAN_NO_INVALID_BYTE, first);
                        return 0;
                    }
                    if (cond_parse_expression(&scanner, line.start, line.end,
                                              keyword_end, line.line, active,
                                              &value) != 0) {
                        return scanner.out->impl == TC_IMPL_OK ? 0 : -1;
                    }
                    scanner.stack[scanner.depth].parent_active = active;
                    scanner.stack[scanner.depth].any_selected = active && value;
                    scanner.stack[scanner.depth].active = active && value;
                    scanner.stack[scanner.depth].else_seen = 0;
                    scanner.stack[scanner.depth].if_span.file = file;
                    scanner.stack[scanner.depth].if_span.line = line.line;
                    scanner.stack[scanner.depth].if_span.column =
                        offset_column(&scanner, line.start, first);
                    scanner.stack[scanner.depth].if_offset = first;
                    scanner.depth++;
                } else if (directive == TC_COND_DIR_ELSE_IF) {
                    TcCondFrame *frame;
                    int value = 0;
                    int evaluate;
                    if (scanner.depth == 0u) {
                        cond_diag(&scanner, TC_CE_COND_DIRECTIVE, TC_STAGE_SYN,
                                  line.line, offset_column(&scanner, line.start, first),
                                  0u, TC_SPAN_NO_INVALID_BYTE, first);
                        return 0;
                    }
                    frame = &scanner.stack[scanner.depth - 1u];
                    if (frame->else_seen) {
                        cond_diag(&scanner, TC_CE_COND_DIRECTIVE, TC_STAGE_SYN,
                                  line.line, offset_column(&scanner, line.start, first),
                                  0u, TC_SPAN_NO_INVALID_BYTE, first);
                        return 0;
                    }
                    evaluate = frame->parent_active && !frame->any_selected;
                    if (cond_parse_expression(&scanner, line.start, line.end,
                                              keyword_end, line.line, evaluate,
                                              &value) != 0) {
                        return scanner.out->impl == TC_IMPL_OK ? 0 : -1;
                    }
                    if (evaluate && value) {
                        frame->any_selected = 1;
                    }
                    frame->active = evaluate && value;
                } else if (directive == TC_COND_DIR_ELSE) {
                    TcCondFrame *frame;
                    if (scanner.depth == 0u ||
                        scanner.stack[scanner.depth - 1u].else_seen ||
                        cond_plain_tail(&scanner, line.start, line.end,
                                        keyword_end, line.line) != 0) {
                        if (!result->has_diag) {
                            cond_diag(&scanner, TC_CE_COND_DIRECTIVE,
                                      TC_STAGE_SYN, line.line,
                                      offset_column(&scanner, line.start, first), 0u,
                                      TC_SPAN_NO_INVALID_BYTE, first);
                        }
                        return 0;
                    }
                    frame = &scanner.stack[scanner.depth - 1u];
                    frame->else_seen = 1;
                    if (frame->parent_active && !frame->any_selected) {
                        frame->any_selected = 1;
                        frame->active = 1;
                    } else {
                        frame->active = 0;
                    }
                } else {
                    if (scanner.depth == 0u ||
                        cond_plain_tail(&scanner, line.start, line.end,
                                        keyword_end, line.line) != 0) {
                        if (!result->has_diag) {
                            cond_diag(&scanner, TC_CE_COND_DIRECTIVE,
                                      TC_STAGE_SYN, line.line,
                                      offset_column(&scanner, line.start, first), 0u,
                                      TC_SPAN_NO_INVALID_BYTE, first);
                        }
                        return 0;
                    }
                    scanner.depth--;
                }
                scanner.continuation = 0;
                scanner.pending_block = -1;
                scanner.asm_header_pending = 0;
                offset = line.next;
                line_number++;
                continue;
            }
        }
        {
            int active = cond_current_active(&scanner);
            int asm_header = cond_is_asm_header(&scanner, &line) ||
                             (scanner.asm_header_pending &&
                              cond_line_ends_then(&scanner, &line));
            if (asm_header) {
                scanner.continuation = 0;
                scanner.pending_block = -1;
                scanner.asm_header_pending = 0;
            } else {
                (void)cond_update_blocks(&scanner, &line, active);
                if (scanner.out->impl != TC_IMPL_OK) {
                    return -1;
                }
            }
            {
                size_t misplaced = cond_misplaced_directive_offset(&scanner, &line);
                size_t charset = active ? SIZE_MAX
                                        : cond_inactive_charset_offset(&scanner, &line);
                if (misplaced != SIZE_MAX || charset != SIZE_MAX) {
                    size_t at = misplaced == SIZE_MAX ? charset
                              : charset == SIZE_MAX ? misplaced
                              : misplaced < charset ? misplaced : charset;
                    if (at == charset) {
                        cond_diag(&scanner, TC_CE_SYNTAX, TC_STAGE_LEX, line.line,
                                  offset_column(&scanner, line.start, at), 0u,
                                  TC_SPAN_NO_INVALID_BYTE, at);
                    } else {
                        cond_diag(&scanner, TC_CE_COND_DIRECTIVE, TC_STAGE_SYN,
                                  line.line, offset_column(&scanner, line.start, at),
                                  0u, TC_SPAN_NO_INVALID_BYTE, at);
                    }
                    return 0;
                }
            }
            cond_mark_line(&scanner, &line, active);
            if (asm_header) {
                scanner.raw_skip = 1;
                scanner.raw_skip_active = active;
            }
        }
        offset = line.next;
        line_number++;
    }
    if (scanner.depth != 0u) {
        TcSpan span = scanner.stack[0].if_span;
        cond_diag(&scanner, TC_CE_COND_DIRECTIVE, TC_STAGE_SYN, span.line,
                  span.column, 0u, TC_SPAN_NO_INVALID_BYTE,
                  scanner.stack[0].if_offset);
        return 0;
    }
    result->impl = TC_IMPL_OK;
    return 0;
}
