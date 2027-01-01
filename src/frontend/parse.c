/* TC 0.0.46 SYN parser (standard §14, §4.2, §4.11.3). */
#include "frontend/parse.h"
#include "frontend/mem_stats.h"
#include "frontend/string_pool.h"
#include "frontend/vec.h"

#include <stdlib.h>
#include <string.h>

typedef struct {
    void *items;
    size_t count;
    size_t cap;
#ifdef TC_FRONTEND_MEMORY_STATS
    TcMemVectorKind stats_kind;
#endif
} TcVec;

typedef struct {
    TcTokenKind kind;
    TcSpan span;
} TcOpenBlock;

#define TC_PARSE_MAX_SCRATCH (TC_FRONTEND_MAX_NESTING + 8u)

typedef struct {
    TcArena *arena;
    TcStringPool *strings;
    TcParseModule *module;
    TcChunkVec *tokens;
    size_t ntokens;
    size_t pos;
    int is_program;
    TcFrontendDiag diag;
    int has_diag;
    TcImplError impl;
    jmp_buf env;
    TcVec blocks;
    unsigned unsafe_depth;
    TcArena scratch[TC_PARSE_MAX_SCRATCH];
    size_t nscratch;
} TcParser;

/* ------------------------------------------------------------------------- */
/* Vector and failure helpers.                                               */
/* ------------------------------------------------------------------------- */

static void parse_oom(TcParser *p) {
    p->impl = TC_IMPL_OOM;
    longjmp(p->env, 1);
}

static void parse_impl_limit(TcParser *p) {
    p->impl = TC_IMPL_INTERNAL;
    longjmp(p->env, 1);
}

static TcArena *parse_scratch_acquire(TcParser *p) {
    TcArena *arena;
    if (p->nscratch >= TC_PARSE_MAX_SCRATCH) {
        parse_impl_limit(p);
    }
    arena = &p->scratch[p->nscratch];
    if (tc_arena_init_compact(arena, p->arena->alloc) != TC_RT_OK) {
        parse_impl_limit(p);
    }
    p->nscratch++;
    return arena;
}

static void parse_scratch_release(TcParser *p) {
    if (p->nscratch == 0u) {
        parse_impl_limit(p);
    }
    tc_arena_destroy(&p->scratch[--p->nscratch]);
}

static void parse_scratch_release_all(TcParser *p) {
    while (p->nscratch != 0u) {
        tc_arena_destroy(&p->scratch[--p->nscratch]);
    }
}

TC_SMALL_VEC_TYPE(TcSmallVecName, const char *);
TC_SMALL_VEC_TYPE(TcSmallVecSpan, TcSpan);
TC_SMALL_VEC_TYPE(TcSmallVecTypePtr, TcParseType *);
TC_SMALL_VEC_TYPE(TcSmallVecValue, TcParseValue);

typedef union {
    max_align_t alignment;
    unsigned char bytes[4096];
} TcInlineChunkStorage;

typedef struct {
    TcChunkVec vec;
    void *inline_chunks[1];
    TcInlineChunkStorage storage;
} TcInlineChunkVec;

static void parse_chunk_vec_init_inline(TcParser *p, TcInlineChunkVec *vec,
                                        TcArena *scratch, size_t element_size) {
    size_t capacity = sizeof(vec->storage.bytes) / element_size;
    if (capacity == 0u ||
        tc_chunk_vec_init_inline(&vec->vec, scratch, element_size,
                                 vec->inline_chunks, vec->storage.bytes,
                                 capacity) != 0) {
        if (tc_chunk_vec_init(&vec->vec, scratch, element_size) != 0) {
            parse_oom(p);
        }
    }
}

static void parse_small_vec_push(TcParser *p, TcSmallVec *vec,
                                 const void *item, TcSmallVecRole role) {
    if (tc_small_vec_push(vec, item, role) != 0) {
        parse_oom(p);
    }
}

static void *parse_small_vec_freeze(TcParser *p, TcSmallVec *vec) {
    void *result = tc_small_vec_compact(vec, p->arena);
    if (vec->count != 0u && result == NULL) {
        parse_oom(p);
    }
    return result;
}

static void vec_push(TcParser *p, TcVec *vec, const void *item, size_t size) {
    if (vec->count == vec->cap) {
        size_t cap = vec->cap == 0 ? 8u : vec->cap * 2u;
        void *fresh = tc_arena_alloc(p->arena, cap * size);
        if (fresh == NULL) {
            parse_oom(p);
        }
        if (vec->count != 0) {
            memcpy(fresh, vec->items, vec->count * size);
#ifdef TC_FRONTEND_MEMORY_STATS
            tc_mem_stats_copy(vec->count * size);
            tc_mem_stats_vector_growth(vec->stats_kind, vec->count * size);
#endif
        }
        vec->items = fresh;
        vec->cap = cap;
    }
    memcpy((char *)vec->items + vec->count * size, item, size);
    vec->count++;
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_vector_push(vec->stats_kind);
#endif
}

static void parse_fail_span(TcParser *p, TcDiagCode code, TcSpan span) {
    memset(&p->diag, 0, sizeof(p->diag));
    p->diag.code = code;
    p->diag.stage = TC_STAGE_SYN;
    p->diag.span = span;
    p->has_diag = 1;
    longjmp(p->env, 1);
}

static void parse_fail(TcParser *p, TcDiagCode code, const TcToken *token) {
    parse_fail_span(p, code, token->span);
}

static const TcToken *token_at(TcParser *p, size_t index) {
    const TcToken *token = (const TcToken *)tc_chunk_vec_at(p->tokens, index);
    if (token != NULL) {
        return token;
    }
    return (const TcToken *)tc_chunk_vec_at(p->tokens, p->ntokens - 1u);
}

static const TcToken *peek(TcParser *p) {
    return token_at(p, p->pos);
}

static const TcToken *peek2(TcParser *p) {
    return token_at(p, p->pos + 1u);
}

static const TcToken *advance(TcParser *p) {
    const TcToken *token = peek(p);
    if (token->kind != TC_TOK_EOF) {
        p->pos++;
    }
    return token;
}

static const TcToken *expect(TcParser *p, TcTokenKind kind) {
    const TcToken *token = peek(p);
    if (token->kind != kind) {
        parse_fail(p, TC_CE_SYNTAX, token);
    }
    return advance(p);
}

static const TcToken *expect_ident(TcParser *p) {
    const TcToken *token = peek(p);
    if (token->kind == TC_TOK_SELF && p->is_program) {
        /* §4.2/§4.8: #program may not use Self anywhere.  The rule is applied
         * uniformly, including IDENT-only declaration positions. */
        parse_fail(p, TC_CE_PROGRAM_MODE_MISUSE, token);
    }
    if (token->kind != TC_TOK_IDENT) {
        /* DISCARD in an IDENT-only position is TC_CE_SYNTAX at the '_'
         * (standard §12.5.1), which is exactly this position. */
        parse_fail(p, TC_CE_SYNTAX, token);
    }
    return advance(p);
}

static void expect_nl(TcParser *p) {
    const TcToken *token = peek(p);
    if (token->kind != TC_TOK_NL) {
        parse_fail(p, TC_CE_SYNTAX, token);
    }
    advance(p);
}

static void push_block(TcParser *p, TcTokenKind kind, TcSpan span) {
    TcOpenBlock block;
    if (p->blocks.count >= TC_FRONTEND_MAX_NESTING) {
        parse_impl_limit(p);
    }
    block.kind = kind;
    block.span = span;
    vec_push(p, &p->blocks, &block, sizeof(block));
}

static void pop_block(TcParser *p) {
    if (p->blocks.count == 0) {
        parse_impl_limit(p);
    }
    p->blocks.count--;
}

static void fail_missing_end(TcParser *p) {
    TcOpenBlock *blocks = (TcOpenBlock *)p->blocks.items;
    if (p->blocks.count == 0) {
        parse_fail(p, TC_CE_SYNTAX, peek(p));
    }
    parse_fail_span(p, TC_CE_MISSING_END, blocks[0].span);
}

/* Count the `then`/`end` balance from the current token to EOF: `ends` is the
 * number of `end` tokens that close one of the blocks already open on the
 * parser stack (i.e. `end`s seen at nesting depth 0 after pairing nested
 * `then`s).  This is a lexical pairing lookahead, not a grammar parse.
 *
 * If fewer ends remain than open enclosing blocks, at least one enclosing
 * opener is genuinely unpaired and MISSING_END (at the earliest opener) is
 * the right diagnostic.  If enough ends remain, the enclosing blocks are
 * paired; the unexpected module-level construct is an ordinary syntax error
 * at its own first token (e.g. an illegal nested `func`/`struct` inside a
 * struct or function that does have its own `end`). */
static int enclosing_blocks_paired(TcParser *p) {
    size_t i;
    int depth = 0;
    size_t ends = 0;
    for (i = p->pos; i < p->ntokens; i++) {
        TcTokenKind kind = token_at(p, i)->kind;
        if (kind == TC_TOK_EOF || kind == TC_TOK_PROGRAM ||
            kind == TC_TOK_LIB) {
            /* A new module pattern cannot close the current block. */
            break;
        }
        if (kind == TC_TOK_THEN) {
            depth++;
        } else if (kind == TC_TOK_END) {
            if (depth > 0) {
                depth--;
            } else {
                ends++;
            }
        }
    }
    return ends >= p->blocks.count;
}

static void fail_member_or_syntax(TcParser *p, const TcToken *token) {
    if (!enclosing_blocks_paired(p)) {
        fail_missing_end(p);
    }
    parse_fail(p, TC_CE_SYNTAX, token);
}

static int is_module_keyword(TcTokenKind kind) {
    switch (kind) {
    case TC_TOK_FUNC:
    case TC_TOK_STRUCT:
    case TC_TOK_ENUM:
    case TC_TOK_PUBLIC:
    case TC_TOK_PRIVATE:
    case TC_TOK_STATIC:
    case TC_TOK_IMPORT:
    case TC_TOK_PROGRAM:
    case TC_TOK_LIB:
    case TC_TOK_END:
        return 1;
    default:
        return 0;
    }
}

static int is_type_start(TcTokenKind kind) {
    switch (kind) {
    case TC_TOK_VOID:
    case TC_TOK_BOOL:
    case TC_TOK_INT8:
    case TC_TOK_INT16:
    case TC_TOK_INT32:
    case TC_TOK_INT64:
    case TC_TOK_UINT8:
    case TC_TOK_UINT16:
    case TC_TOK_UINT32:
    case TC_TOK_UINT64:
    case TC_TOK_ISIZE:
    case TC_TOK_USIZE:
    case TC_TOK_FLOAT32:
    case TC_TOK_FLOAT64:
    case TC_TOK_PTR:
    case TC_TOK_FNPTR:
        return 1;
    default:
        return 0;
    }
}

static int is_value_start(TcTokenKind kind) {
    switch (kind) {
    case TC_TOK_IDENT:
    case TC_TOK_SELF:
    case TC_TOK_INT:
    case TC_TOK_FLOAT:
    case TC_TOK_INF:
    case TC_TOK_INF_KW:
    case TC_TOK_TRUE:
    case TC_TOK_FALSE:
    case TC_TOK_NULLPTR:
    case TC_TOK_NAN:
        return 1;
    default:
        return 0;
    }
}

/* ------------------------------------------------------------------------- */
/* Types and values.                                                         */
/* ------------------------------------------------------------------------- */

static TcTypeTag scalar_tag(TcTokenKind kind) {
    switch (kind) {
    case TC_TOK_INT8: return TC_TY_I8;
    case TC_TOK_INT16: return TC_TY_I16;
    case TC_TOK_INT32: return TC_TY_I32;
    case TC_TOK_INT64: return TC_TY_I64;
    case TC_TOK_UINT8: return TC_TY_U8;
    case TC_TOK_UINT16: return TC_TY_U16;
    case TC_TOK_UINT32: return TC_TY_U32;
    case TC_TOK_UINT64: return TC_TY_U64;
    case TC_TOK_ISIZE: return TC_TY_ISIZE;
    case TC_TOK_USIZE: return TC_TY_USIZE;
    case TC_TOK_FLOAT32: return TC_TY_F32;
    case TC_TOK_FLOAT64: return TC_TY_F64;
    case TC_TOK_BOOL: return TC_TY_BOOL;
    default: return TC_TY_VOID;
    }
}

static TcParseType *new_type(TcParser *p, TcParseTypeKind kind, TcSpan span) {
    TcParseType *type = (TcParseType *)tc_arena_alloc0(p->arena, sizeof(*type));
    if (type == NULL) {
        parse_oom(p);
    }
    type->kind = kind;
    type->span = span;
    return type;
}

static TcParseType *parse_type_depth(TcParser *p, unsigned depth);

static TcParseType *parse_type_fnptr(TcParser *p, const TcToken *keyword,
                                     unsigned depth) {
    TcParseType *type = new_type(p, TC_PTYPE_FNPTR, keyword->span);
    TcSmallVecTypePtr params;
    TcArena *scratch = parse_scratch_acquire(p);
    tc_small_vec_init(&params.vec, sizeof(params.inline_storage[0]),
                      (unsigned char *)params.inline_storage, 4u);
    params.vec.arena = scratch;
    expect(p, TC_TOK_LT);
    type->ret = parse_type_depth(p, depth + 1u);
    if (peek(p)->kind == TC_TOK_COMMA) {
        for (;;) {
            TcParseType *param;
            advance(p);
            if (peek(p)->kind == TC_TOK_GT) {
                parse_fail(p, TC_CE_SYNTAX, peek(p));
            }
            param = parse_type_depth(p, depth + 1u);
            parse_small_vec_push(p, &params.vec, &param,
                                 TC_SMALL_VEC_CONSTRUCT);
            if (peek(p)->kind != TC_TOK_COMMA) {
                break;
            }
        }
    }
    expect(p, TC_TOK_GT);
    type->params = (TcParseType **)parse_small_vec_freeze(p, &params.vec);
    type->nparams = params.vec.count;
    parse_scratch_release(p);
    return type;
}

static TcParseType *parse_type_depth(TcParser *p, unsigned depth) {
    const TcToken *token = peek(p);
    if (depth > TC_FRONTEND_MAX_NESTING) {
        parse_impl_limit(p);
    }
    if (token->kind >= TC_TOK_VOID && token->kind <= TC_TOK_FNPTR) {
        advance(p);
        if (token->kind == TC_TOK_VOID) {
            return new_type(p, TC_PTYPE_VOID, token->span);
        }
        if (token->kind == TC_TOK_PTR) {
            TcParseType *type = new_type(p, TC_PTYPE_PTR, token->span);
            expect(p, TC_TOK_LT);
            type->pointee = parse_type_depth(p, depth + 1u);
            expect(p, TC_TOK_GT);
            return type;
        }
        if (token->kind == TC_TOK_FNPTR) {
            return parse_type_fnptr(p, token, depth);
        }
        {
            TcParseType *type = new_type(p, TC_PTYPE_SCALAR, token->span);
            type->scalar = scalar_tag(token->kind);
            return type;
        }
    }
    if (token->kind == TC_TOK_IDENT) {
        TcParseType *type = new_type(p, TC_PTYPE_NAME, token->span);
        const char *components[TC_FRONTEND_MAX_MODULE_COMPONENTS];
        TcSpan component_spans[TC_FRONTEND_MAX_MODULE_COMPONENTS];
        size_t ncomponents = 0u;
        components[ncomponents] = token->text;
        component_spans[ncomponents] = token->span;
        ncomponents++;
        advance(p);
        if (peek(p)->kind == TC_TOK_DOT) {
            for (;;) {
                const TcToken *component;
                advance(p);
                component = expect_ident(p);
                if (ncomponents >= TC_FRONTEND_MAX_MODULE_COMPONENTS) {
                    parse_impl_limit(p);
                }
                components[ncomponents] = component->text;
                component_spans[ncomponents] = component->span;
                ncomponents++;
                if (peek(p)->kind != TC_TOK_DOT) {
                    break;
                }
            }
        }
        type->components = (const char **)tc_arena_alloc(
            p->arena, ncomponents * sizeof(*type->components));
        type->component_spans = (TcSpan *)tc_arena_alloc(
            p->arena, ncomponents * sizeof(*type->component_spans));
        if (type->components == NULL || type->component_spans == NULL) {
            parse_oom(p);
        }
        memcpy(type->components, components,
               ncomponents * sizeof(*type->components));
        memcpy(type->component_spans, component_spans,
               ncomponents * sizeof(*type->component_spans));
        type->ncomponents = ncomponents;
        type->base = type->components[0];
        if (ncomponents > 1u) {
            type->member = type->components[ncomponents - 1u];
            type->member_span = type->component_spans[ncomponents - 1u];
        }
        return type;
    }
    if (token->kind == TC_TOK_SELF && p->is_program) {
        parse_fail(p, TC_CE_PROGRAM_MODE_MISUSE, token);
    }
    parse_fail(p, TC_CE_SYNTAX, token);
    return NULL;
}

static TcParseType *parse_type(TcParser *p) {
    return parse_type_depth(p, 0);
}

static TcParseValue parse_name_value(TcParser *p, const TcToken *token) {
    TcParseValue value;
    TcSmallVecName fields;
    TcSmallVecSpan field_spans;
    TcArena *scratch = parse_scratch_acquire(p);
    memset(&value, 0, sizeof(value));
    tc_small_vec_init(&fields.vec, sizeof(fields.inline_storage[0]),
                      (unsigned char *)fields.inline_storage, 4u);
    tc_small_vec_init(&field_spans.vec, sizeof(field_spans.inline_storage[0]),
                      (unsigned char *)field_spans.inline_storage, 4u);
    fields.vec.arena = scratch;
    field_spans.vec.arena = scratch;
    value.kind = TC_PVAL_NAME;
    value.base_span = token->span;
    value.span = token->span;
    if (token->kind == TC_TOK_SELF) {
        if (p->is_program) {
            parse_fail(p, TC_CE_PROGRAM_MODE_MISUSE, token);
        }
        value.base = "Self";
    } else {
        value.base = token->text;
    }
    advance(p);
    if (token->kind == TC_TOK_SELF) {
        if (peek(p)->kind != TC_TOK_DOT) {
            parse_fail(p, TC_CE_SYNTAX, peek(p));
        }
        advance(p);
    }
    while (token->kind == TC_TOK_SELF || peek(p)->kind == TC_TOK_DOT) {
        const TcToken *field_token;
        if (token->kind != TC_TOK_SELF) {
            advance(p);
        }
        field_token = expect_ident(p);
        parse_small_vec_push(p, &fields.vec, &field_token->text,
                             TC_SMALL_VEC_CONSTRUCT);
        parse_small_vec_push(p, &field_spans.vec, &field_token->span,
                             TC_SMALL_VEC_CONSTRUCT);
        if (token->kind == TC_TOK_SELF) {
            break;
        }
    }
    if (token->kind == TC_TOK_SELF) {
        while (peek(p)->kind == TC_TOK_DOT) {
            const TcToken *field_token;
            advance(p);
            field_token = expect_ident(p);
            parse_small_vec_push(p, &fields.vec, &field_token->text,
                                 TC_SMALL_VEC_CONSTRUCT);
            parse_small_vec_push(p, &field_spans.vec, &field_token->span,
                                 TC_SMALL_VEC_CONSTRUCT);
        }
    }
    value.fields = (const char **)parse_small_vec_freeze(p, &fields.vec);
    value.field_spans = (TcSpan *)parse_small_vec_freeze(p, &field_spans.vec);
    value.nfields = fields.vec.count;
    parse_scratch_release(p);
    return value;
}

static TcParseValue parse_value(TcParser *p) {
    const TcToken *token = peek(p);
    TcParseValue value;
    memset(&value, 0, sizeof(value));
    value.span = token->span;
    switch (token->kind) {
    case TC_TOK_INT:
        value.kind = TC_PVAL_INT;
        value.int_negative = token->u.integer.negative;
        value.int_magnitude = token->u.integer.magnitude;
        value.int_unsigned_suffix = token->u.integer.has_unsigned_suffix;
        value.int_radix = token->u.integer.radix;
        advance(p);
        return value;
    case TC_TOK_FLOAT:
        value.kind = TC_PVAL_FLOAT;
        value.float_negative = token->u.flt.negative;
        value.float_bits = token->u.flt.bits;
        value.float_width = token->u.flt.width;
        advance(p);
        return value;
    case TC_TOK_INF:
        value.kind = TC_PVAL_INF;
        value.inf_negative = token->u.inf.negative;
        advance(p);
        return value;
    case TC_TOK_INF_KW:
        value.kind = TC_PVAL_INF;
        value.inf_negative = 0;
        advance(p);
        return value;
    case TC_TOK_NAN:
        value.kind = TC_PVAL_NAN;
        advance(p);
        return value;
    case TC_TOK_TRUE:
    case TC_TOK_FALSE:
        value.kind = TC_PVAL_BOOL;
        value.bool_value = token->kind == TC_TOK_TRUE;
        advance(p);
        return value;
    case TC_TOK_NULLPTR:
        value.kind = TC_PVAL_NULLPTR;
        advance(p);
        return value;
    case TC_TOK_IDENT:
    case TC_TOK_SELF:
        return parse_name_value(p, token);
    case TC_TOK_DISCARD:
        parse_fail(p, TC_CE_SYNTAX, token);
        break;
    default:
        break;
    }
    parse_fail(p, TC_CE_SYNTAX, token);
    return value;
}

static void parse_lvalue(TcParser *p, TcParseInstr *instr) {
    const TcToken *token = peek(p);
    TcSmallVecName fields;
    TcSmallVecSpan field_spans;
    TcArena *scratch;
    if (token->kind == TC_TOK_DISCARD) {
        instr->dst_discard = 1;
        advance(p);
        return;
    }
    if (token->kind != TC_TOK_IDENT && token->kind != TC_TOK_SELF) {
        parse_fail(p, TC_CE_SYNTAX, token);
    }
    scratch = parse_scratch_acquire(p);
    tc_small_vec_init(&fields.vec, sizeof(fields.inline_storage[0]),
                      (unsigned char *)fields.inline_storage, 4u);
    tc_small_vec_init(&field_spans.vec, sizeof(field_spans.inline_storage[0]),
                      (unsigned char *)field_spans.inline_storage, 4u);
    fields.vec.arena = scratch;
    field_spans.vec.arena = scratch;
    instr->dst_base = token->kind == TC_TOK_SELF ? "Self" : token->text;
    instr->dst_base_span = token->span;
    if (token->kind == TC_TOK_SELF) {
        if (p->is_program) {
            parse_fail(p, TC_CE_PROGRAM_MODE_MISUSE, token);
        }
        advance(p);
        if (peek(p)->kind != TC_TOK_DOT) {
            parse_fail(p, TC_CE_SYNTAX, peek(p));
        }
        advance(p);
    } else {
        advance(p);
    }
    if (token->kind == TC_TOK_SELF) {
        const TcToken *field_token = expect_ident(p);
        parse_small_vec_push(p, &fields.vec, &field_token->text,
                             TC_SMALL_VEC_CONSTRUCT);
        parse_small_vec_push(p, &field_spans.vec, &field_token->span,
                             TC_SMALL_VEC_CONSTRUCT);
    }
    while (peek(p)->kind == TC_TOK_DOT) {
        const TcToken *field_token;
        advance(p);
        field_token = expect_ident(p);
        parse_small_vec_push(p, &fields.vec, &field_token->text,
                             TC_SMALL_VEC_CONSTRUCT);
        parse_small_vec_push(p, &field_spans.vec, &field_token->span,
                             TC_SMALL_VEC_CONSTRUCT);
    }
    instr->dst_fields = (const char **)parse_small_vec_freeze(p, &fields.vec);
    instr->dst_field_spans = (TcSpan *)parse_small_vec_freeze(p, &field_spans.vec);
    instr->dst_nfields = fields.vec.count;
    parse_scratch_release(p);
}

/* ------------------------------------------------------------------------- */
/* Instructions.                                                             */
/* ------------------------------------------------------------------------- */

static TcParseArg parse_arg(TcParser *p) {
    TcParseArg arg;
    memset(&arg, 0, sizeof(arg));
    arg.span = peek(p)->span;
    if (peek(p)->kind == TC_TOK_IDENT && peek2(p)->kind == TC_TOK_COLON) {
        const TcToken *name = advance(p);
        advance(p);
        arg.name = name->text;
        arg.kind = TC_PARG_VALUE;
        *tc_parse_arg_value(&arg) = parse_value(p);
        arg.span = name->span;
        return arg;
    }
    if (is_type_start(peek(p)->kind)) {
        arg.kind = TC_PARG_TYPE;
        *tc_parse_arg_type(&arg) = *parse_type(p);
        arg.span = arg.as.type.span;
        return arg;
    }
    if (is_value_start(peek(p)->kind)) {
        arg.kind = TC_PARG_VALUE;
        *tc_parse_arg_value(&arg) = parse_value(p);
        arg.span = arg.as.value.span;
        return arg;
    }
    parse_fail(p, TC_CE_SYNTAX, peek(p));
    return arg;
}

static int is_asm_start(TcParser *p) {
    const TcToken *token = peek(p);
    return token->kind == TC_TOK_IDENT && strcmp(token->text, "asm") == 0 &&
           peek2(p)->kind == TC_TOK_DOT && p->pos + 2u < p->ntokens &&
           token_at(p, p->pos + 2u)->kind == TC_TOK_IDENT;
}

static int asm_clause_kind(const char *name) {
    if (strcmp(name, "out") == 0) {
        return TC_PASM_CLAUSE_OUT;
    }
    if (strcmp(name, "inout") == 0) {
        return TC_PASM_CLAUSE_INOUT;
    }
    if (strcmp(name, "in") == 0) {
        return TC_PASM_CLAUSE_IN;
    }
    if (strcmp(name, "clobber") == 0) {
        return TC_PASM_CLAUSE_CLOBBER;
    }
    return -1;
}

static TcParseAsmOperand parse_asm_operand(TcParser *p,
                                           TcAsmOperandDirection dir,
                                           TcSpan dir_span) {
    TcParseAsmOperand operand;
    const TcToken *class_token;
    memset(&operand, 0, sizeof(operand));
    operand.dir = dir;
    operand.dir_span = dir_span;
    if (peek(p)->kind == TC_TOK_DISCARD) {
        operand.is_discard = 1;
        operand.value.span = peek(p)->span;
        advance(p);
    } else {
        operand.value = parse_value(p);
        if (operand.value.kind == TC_PVAL_NAME) {
            operand.name = operand.value.base;
            operand.name_span = operand.value.base_span;
        }
    }
    expect(p, TC_TOK_COLON);
    class_token = expect_ident(p);
    operand.class_name = class_token->text;
    operand.class_span = class_token->span;
    operand.cls = strcmp(class_token->text, "imm") == 0
                      ? TC_ASM_OPERAND_IMM
                      : TC_ASM_OPERAND_REG;
    return operand;
}

TC_SMALL_VEC_TYPE(TcSmallVecAsmClauseKind, TcParseAsmClauseKind);
TC_SMALL_VEC_TYPE(TcSmallVecAsmSpan, TcSpan);
TC_SMALL_VEC_TYPE(TcSmallVecAsmInt, int);
TC_SMALL_VEC_TYPE(TcSmallVecAsmFlags, uint32_t);
TC_SMALL_VEC_TYPE(TcSmallVecAsmOperand, TcParseAsmOperand);
TC_SMALL_VEC_TYPE(TcSmallVecAsmClobber, TcParseAsmClobber);

typedef struct {
    TcSmallVecAsmClauseKind clause_kinds;
    TcSmallVecAsmSpan clause_spans;
    TcSmallVecAsmInt clause_empty;
    TcSmallVecAsmFlags effect_flags;
    TcSmallVecAsmSpan effect_spans;
    TcSmallVecAsmOperand operands;
    TcSmallVecAsmClobber clobbers;
} AsmHeaderBuild;

static void asm_header_push(TcParser *p, TcSmallVec *vec, const void *item) {
    parse_small_vec_push(p, vec, item, TC_SMALL_VEC_CONSTRUCT);
}

static void *asm_header_freeze(TcParser *p, TcSmallVec *vec) {
    void *result = tc_small_vec_compact(vec, p->arena);
    if (vec->count != 0 && result == NULL) {
        parse_oom(p);
    }
    return result;
}

static void parse_asm_clause(TcParser *p, AsmHeaderBuild *build,
                             const TcToken *keyword) {
    int kind = asm_clause_kind(keyword->text);
    size_t clause_number = build->clause_kinds.vec.count + 1u;
    int store_clause = clause_number <= 5u;
    int store_items = clause_number <= 4u;
    size_t clause_index = 0u;
    size_t operand_start = build->operands.vec.count;
    size_t clobber_start = build->clobbers.vec.count;
    advance(p);
    expect(p, TC_TOK_LPAREN);
    if (store_clause) {
        TcParseAsmClauseKind clause_kind = (TcParseAsmClauseKind)kind;
        asm_header_push(p, &build->clause_kinds.vec, &clause_kind);
        asm_header_push(p, &build->clause_spans.vec, &keyword->span);
        {
            int empty = 1;
            asm_header_push(p, &build->clause_empty.vec, &empty);
        }
        clause_index = build->clause_kinds.vec.count - 1u;
    }
    if (peek(p)->kind != TC_TOK_RPAREN) {
        for (;;) {
            if (kind == TC_PASM_CLAUSE_CLOBBER) {
                TcParseAsmClobber clobber;
                const TcToken *name = expect_ident(p);
                memset(&clobber, 0, sizeof(clobber));
                clobber.name = name->text;
                clobber.span = name->span;
                if (store_items) {
                    asm_header_push(p, &build->clobbers.vec, &clobber);
                }
            } else {
                TcAsmOperandDirection dir =
                    kind == TC_PASM_CLAUSE_OUT
                        ? TC_ASM_OPERAND_OUTPUT
                        : kind == TC_PASM_CLAUSE_INOUT
                              ? TC_ASM_OPERAND_INOUT
                              : TC_ASM_OPERAND_INPUT;
                TcParseAsmOperand operand = parse_asm_operand(p, dir, keyword->span);
                if (store_items) {
                    asm_header_push(p, &build->operands.vec, &operand);
                }
            }
            if (peek(p)->kind == TC_TOK_COMMA) {
                advance(p);
                if (peek(p)->kind == TC_TOK_RPAREN) {
                    parse_fail(p, TC_CE_SYNTAX, peek(p));
                }
                continue;
            }
            break;
        }
    }
    expect(p, TC_TOK_RPAREN);
    if (store_clause) {
        ((int *)build->clause_empty.vec.items)[clause_index] =
            build->operands.vec.count == operand_start &&
            build->clobbers.vec.count == clobber_start;
    }
}

static TcParseAsm *parse_asm_body(TcParser *p, TcParseInstr *instr) {
    const TcToken *keyword = advance(p);
    TcParseAsm *body = (TcParseAsm *)tc_arena_alloc(p->arena, sizeof(TcParseAsm));
    if (body == NULL) {
        parse_oom(p);
    }
    AsmHeaderBuild build = {0};
    TcArena *scratch = parse_scratch_acquire(p);
#define INIT_ASM_VEC(name)                                                   \
    do {                                                                     \
        if (tc_small_vec_init(&build.name.vec,                             \
                              sizeof(build.name.inline_storage[0]),         \
                              (unsigned char *)build.name.inline_storage,   \
                              4u) != 0) {                                   \
            parse_oom(p);                                                    \
        }                                                                    \
        build.name.vec.arena = scratch;                                      \
    } while (0)
    INIT_ASM_VEC(clause_kinds);
    INIT_ASM_VEC(clause_spans);
    INIT_ASM_VEC(clause_empty);
    INIT_ASM_VEC(effect_flags);
    INIT_ASM_VEC(effect_spans);
    INIT_ASM_VEC(operands);
    INIT_ASM_VEC(clobbers);
#undef INIT_ASM_VEC
    memset(body, 0, sizeof(*body));
    body->span = keyword->span;
    expect(p, TC_TOK_DOT);
    {
        const TcToken *selector = expect_ident(p);
        body->selector = selector->text;
        body->selector_span = selector->span;
    }
    while (peek(p)->kind == TC_TOK_DOT) {
        const TcToken *dot = advance(p);
        const TcToken *suffix = expect_ident(p);
        uint32_t flag;
        if (strcmp(suffix->text, "volatile") == 0) {
            flag = TC_ASM_VOLATILE;
            body->volatile_span = suffix->span;
        } else if (strcmp(suffix->text, "memory") == 0) {
            flag = TC_ASM_MEMORY;
            body->memory_span = suffix->span;
        } else {
            parse_fail(p, TC_CE_SYNTAX, suffix);
            flag = 0u;
        }
        body->flags |= flag;
        if (build.effect_flags.vec.count < 3u) {
            asm_header_push(p, &build.effect_flags.vec, &flag);
            asm_header_push(p, &build.effect_spans.vec, &dot->span);
        }
    }
    while (peek(p)->kind != TC_TOK_THEN) {
        const TcToken *clause = peek(p);
        if (clause->kind != TC_TOK_IDENT || asm_clause_kind(clause->text) < 0 ||
            peek2(p)->kind != TC_TOK_LPAREN) {
            parse_fail(p, TC_CE_SYNTAX, clause);
        }
        parse_asm_clause(p, &build, clause);
    }
    body->clause_kinds = (TcParseAsmClauseKind *)asm_header_freeze(
        p, &build.clause_kinds.vec);
    body->clause_count = build.clause_kinds.vec.count;
    body->clause_spans = (TcSpan *)asm_header_freeze(p, &build.clause_spans.vec);
    body->clause_empty = (int *)asm_header_freeze(p, &build.clause_empty.vec);
    body->effect_flags = (uint32_t *)asm_header_freeze(p, &build.effect_flags.vec);
    body->effect_count = build.effect_flags.vec.count;
    body->effect_spans = (TcSpan *)asm_header_freeze(p, &build.effect_spans.vec);
    body->operands = (TcParseAsmOperand *)asm_header_freeze(p, &build.operands.vec);
    body->operand_count = build.operands.vec.count;
    body->clobbers = (TcParseAsmClobber *)asm_header_freeze(p, &build.clobbers.vec);
    body->clobber_count = build.clobbers.vec.count;
    parse_scratch_release(p);
    expect(p, TC_TOK_THEN);
    expect_nl(p);
    {
        const TcToken *raw = expect(p, TC_TOK_ASM_BODY);
        const TcToken *end = expect(p, TC_TOK_END);
        size_t i;
        size_t text_bytes;
        size_t span_bytes = tc_checked_mul_size(raw->u.asm_body.line_count,
                                                sizeof(TcAsmLineSpan));
        if (raw->u.asm_body.text_size == SIZE_MAX) {
            parse_oom(p);
        }
        text_bytes = raw->u.asm_body.text_size + 1u;
        if (span_bytes == SIZE_MAX) {
            parse_oom(p);
        }
        body->text = (const char *)tc_arena_alloc(p->arena, text_bytes);
        if (body->text == NULL ||
            (span_bytes != 0 && raw->u.asm_body.line_spans == NULL)) {
            parse_oom(p);
        }
        memcpy((void *)body->text, raw->u.asm_body.text, text_bytes);
        if (span_bytes != 0) {
            body->line_spans = (TcAsmLineSpan *)tc_arena_alloc(p->arena, span_bytes);
            if (body->line_spans == NULL) {
                parse_oom(p);
            }
            memcpy(body->line_spans, raw->u.asm_body.line_spans, span_bytes);
            for (i = 0; i < raw->u.asm_body.line_count; i++) {
                body->line_spans[i].span.file = p->module->path;
            }
        }
        body->text_size = raw->u.asm_body.text_size;
        body->line_count = raw->u.asm_body.line_count;
#ifdef TC_FRONTEND_MEMORY_STATS
        tc_mem_stats_copy(text_bytes + span_bytes);
#endif
        instr->end_span = end->span;
    }
    instr->op = TC_ASM;
    instr->mode = TC_STRICT;
    instr->has_suffix = 0;
    instr->span = keyword->span;
    instr->asm_body = body;
    return body;
}

TC_SMALL_VEC_TYPE(TcSmallVecArgs, TcParseArg);

static void parse_op_form(TcParser *p, TcParseInstr *instr) {
    const TcToken *token = peek(p);
    TcSmallVecArgs args;
    TcArena *scratch;
    /* Keep the caller-provided LHS (dst_*); only the op form fields are
     * replaced. */
    instr->args = NULL;
    instr->nargs = 0;
    if (token->kind == TC_TOK_SELF && p->is_program) {
        /* A bare-value initializer/assignment starting with Self is also a
         * #program Self misuse; the specific code wins over generic SYNTAX
         * at the same position (standard §4.2/§12.2 #4). */
        parse_fail(p, TC_CE_PROGRAM_MODE_MISUSE, token);
    }
    if (is_asm_start(p)) {
        parse_asm_body(p, instr);
        return;
    }
    scratch = parse_scratch_acquire(p);
    tc_small_vec_init(&args.vec, sizeof(TcParseArg),
                      (unsigned char *)args.inline_storage, 4u);
    args.vec.arena = scratch;
    if (token->kind != TC_TOK_MNEMONIC) {
        parse_fail(p, TC_CE_SYNTAX, token);
    }
    if (!token->u.mnemonic.combo_valid) {
        /* Unknown opcode suffix or undefined (base, suffix) combination:
         * TC_CE_SYNTAX at the mnemonic's first token (standard §12.5.1). */
        parse_fail(p, TC_CE_SYNTAX, token);
    }
    advance(p);
    instr->op = token->u.mnemonic.op;
    instr->mode = token->u.mnemonic.mode;
    instr->has_suffix = token->u.mnemonic.has_suffix;
    instr->span = token->span;
    instr->suffix_span = token->u.mnemonic.suffix_span;
    instr->end_span = token->span;
    while (peek(p)->kind != TC_TOK_NL && peek(p)->kind != TC_TOK_EOF) {
        TcParseArg arg;
        if (peek(p)->kind == TC_TOK_COMMA) {
            parse_fail(p, TC_CE_SYNTAX, peek(p));
        }
        arg = parse_arg(p);
        parse_small_vec_push(p, &args.vec, &arg, TC_SMALL_VEC_PARSE_ARGS);
        instr->end_span = token_at(p, p->pos - 1u)->span;
        if (peek(p)->kind == TC_TOK_COMMA) {
            advance(p);
            if (peek(p)->kind == TC_TOK_NL || peek(p)->kind == TC_TOK_EOF) {
                parse_fail(p, TC_CE_SYNTAX, peek(p));
            }
            continue;
        }
        break;
    }
    instr->args = (TcParseArg *)parse_small_vec_freeze(p, &args.vec);
    instr->nargs = args.vec.count;
    parse_scratch_release(p);
    if (instr->op == TC_SWITCH && instr->nargs > 1) {
        size_t i;
        TcParseValue *targets = (TcParseValue *)tc_arena_alloc(
            p->arena, (instr->nargs - 1u) * sizeof(TcParseValue));
        if (targets == NULL) {
            parse_oom(p);
        }
        for (i = 1; i < instr->nargs; i++) {
            targets[i - 1u] = *tc_parse_arg_value_const(&instr->args[i]);
        }
#ifdef TC_FRONTEND_MEMORY_STATS
        tc_mem_stats_copy((instr->nargs - 1u) * sizeof(TcParseValue));
#endif
        instr->switch_targets = targets;
        instr->ntargets = instr->nargs - 1u;
    }
}

static TcParseConstInit parse_const_init(TcParser *p) {
    TcParseConstInit init;
    memset(&init, 0, sizeof(init));
    init.span = peek(p)->span;
    if (is_asm_start(p) || peek(p)->kind == TC_TOK_MNEMONIC) {
        init.kind = TC_PCONST_OP;
        parse_op_form(p, tc_parse_const_init_op(&init));
    } else if (is_value_start(peek(p)->kind)) {
        init.kind = TC_PCONST_VALUE;
        *tc_parse_const_init_value(&init) = parse_value(p);
    } else {
        parse_fail(p, TC_CE_SYNTAX, peek(p));
    }
    return init;
}

/* ------------------------------------------------------------------------- */
/* Annotations.                                                              */
/* ------------------------------------------------------------------------- */

static TcParseValue parse_annotation_arg(TcParser *p) {
    const TcToken *token = peek(p);
    TcParseValue value;
    memset(&value, 0, sizeof(value));
    value.span = token->span;
    if (token->kind == TC_TOK_INT) {
        value.kind = TC_PVAL_INT;
        value.int_negative = token->u.integer.negative;
        value.int_magnitude = token->u.integer.magnitude;
        value.int_unsigned_suffix = token->u.integer.has_unsigned_suffix;
        value.int_radix = token->u.integer.radix;
        advance(p);
        return value;
    }
    if (token->kind == TC_TOK_IDENT || token->kind == TC_TOK_SELF) {
        TcSmallVecName fields;
        TcSmallVecSpan field_spans;
        TcArena *scratch = parse_scratch_acquire(p);
        const TcToken *field_token;
        tc_small_vec_init(&fields.vec, sizeof(fields.inline_storage[0]),
                          (unsigned char *)fields.inline_storage, 4u);
        tc_small_vec_init(&field_spans.vec, sizeof(field_spans.inline_storage[0]),
                          (unsigned char *)field_spans.inline_storage, 4u);
        fields.vec.arena = scratch;
        field_spans.vec.arena = scratch;
        value.kind = TC_PVAL_NAME;
        value.base_span = token->span;
        value.span = token->span;
        if (token->kind == TC_TOK_SELF) {
            if (p->is_program) {
                parse_fail(p, TC_CE_PROGRAM_MODE_MISUSE, token);
            }
            value.base = "Self";
            advance(p);
            if (peek(p)->kind != TC_TOK_DOT) {
                parse_fail(p, TC_CE_SYNTAX, peek(p));
            }
            advance(p);
            field_token = expect_ident(p);
            parse_small_vec_push(p, &fields.vec, &field_token->text,
                                 TC_SMALL_VEC_CONSTRUCT);
            parse_small_vec_push(p, &field_spans.vec, &field_token->span,
                                 TC_SMALL_VEC_CONSTRUCT);
        } else {
            value.base = token->text;
            advance(p);
            if (peek(p)->kind == TC_TOK_DOT) {
                advance(p);
                field_token = expect_ident(p);
                parse_small_vec_push(p, &fields.vec, &field_token->text,
                                     TC_SMALL_VEC_CONSTRUCT);
                parse_small_vec_push(p, &field_spans.vec, &field_token->span,
                                     TC_SMALL_VEC_CONSTRUCT);
            }
        }
        if (peek(p)->kind == TC_TOK_DOT) {
            parse_fail(p, TC_CE_SYNTAX, peek(p));
        }
        value.fields = (const char **)parse_small_vec_freeze(p, &fields.vec);
        value.field_spans = (TcSpan *)parse_small_vec_freeze(p, &field_spans.vec);
        value.nfields = fields.vec.count;
        parse_scratch_release(p);
        return value;
    }
    parse_fail(p, TC_CE_SYNTAX, token);
    return value;
}

static TcParseAnnotation parse_annotation(TcParser *p) {
    const TcToken *token = peek(p);
    TcParseAnnotation annotation;
    TcSmallVecValue args;
    TcArena *scratch = parse_scratch_acquire(p);
    tc_small_vec_init(&args.vec, sizeof(args.inline_storage[0]),
                      (unsigned char *)args.inline_storage, 4u);
    args.vec.arena = scratch;
    memset(&annotation, 0, sizeof(annotation));
    if (token->kind != TC_TOK_ANNOTATION) {
        parse_fail(p, TC_CE_SYNTAX, token);
    }
    annotation.span = token->span;
    annotation.name = token->text;
    advance(p);
    if (peek(p)->kind == TC_TOK_LPAREN) {
        advance(p);
        if (peek(p)->kind == TC_TOK_RPAREN) {
            parse_fail(p, TC_CE_SYNTAX, peek(p));
        }
        for (;;) {
            TcParseValue value = parse_annotation_arg(p);
            parse_small_vec_push(p, &args.vec, &value, TC_SMALL_VEC_CONSTRUCT);
            if (peek(p)->kind == TC_TOK_COMMA) {
                advance(p);
                if (peek(p)->kind == TC_TOK_RPAREN) {
                    parse_fail(p, TC_CE_SYNTAX, peek(p));
                }
                continue;
            }
            break;
        }
        expect(p, TC_TOK_RPAREN);
    }
    annotation.args = (TcParseValue *)parse_small_vec_freeze(p, &args.vec);
    annotation.nargs = args.vec.count;
    parse_scratch_release(p);
    return annotation;
}

static void parse_annotations(TcParser *p, TcVec *out) {
    while (peek(p)->kind == TC_TOK_ANNOTATION) {
        TcParseAnnotation annotation = parse_annotation(p);
        vec_push(p, out, &annotation, sizeof(annotation));
    }
}

/* ------------------------------------------------------------------------- */
/* Declarations.                                                             */
/* ------------------------------------------------------------------------- */

static TcParseImport parse_import(TcParser *p) {
    const TcToken *keyword = expect(p, TC_TOK_IMPORT);
    const TcToken *name = expect_ident(p);
    const char *components[TC_FRONTEND_MAX_MODULE_COMPONENTS];
    TcSpan component_spans[TC_FRONTEND_MAX_MODULE_COMPONENTS];
    size_t ncomponents = 1u;
    TcParseImport import_decl;
    components[0] = name->text;
    component_spans[0] = name->span;
    while (peek(p)->kind == TC_TOK_DOT) {
        const TcToken *component;
        advance(p);
        component = expect_ident(p);
        if (ncomponents >= TC_FRONTEND_MAX_MODULE_COMPONENTS) {
            parse_impl_limit(p);
        }
        components[ncomponents] = component->text;
        component_spans[ncomponents] = component->span;
        ncomponents++;
    }
    import_decl.components = (const char **)tc_arena_alloc(
        p->arena, ncomponents * sizeof(*import_decl.components));
    import_decl.component_spans = (TcSpan *)tc_arena_alloc(
        p->arena, ncomponents * sizeof(*import_decl.component_spans));
    if (import_decl.components == NULL || import_decl.component_spans == NULL) {
        parse_oom(p);
    }
    memcpy(import_decl.components, components,
           ncomponents * sizeof(*import_decl.components));
    memcpy(import_decl.component_spans, component_spans,
           ncomponents * sizeof(*import_decl.component_spans));
    import_decl.ncomponents = ncomponents;
    import_decl.name = name->text;
    import_decl.name_span = name->span;
    import_decl.span = keyword->span;
    import_decl.final_span = component_spans[ncomponents - 1u];
    expect_nl(p);
    return import_decl;
}

static TcParseField parse_field(TcParser *p) {
    const TcToken *modifier = peek(p);
    TcParseField field;
    memset(&field, 0, sizeof(field));
    if (modifier->kind == TC_TOK_READONLY) {
        field.readonly = 1;
        advance(p);
    } else if (modifier->kind == TC_TOK_VAR) {
        field.readonly = 0;
        advance(p);
    } else {
        parse_fail(p, TC_CE_SYNTAX, modifier);
    }
    field.span = modifier->span;
    {
        const TcToken *name = expect_ident(p);
        field.name = name->text;
        field.name_span = name->span;
    }
    expect(p, TC_TOK_COLON);
    field.type = *parse_type(p);
    /* SYN accepts every ANNOTATION(INT) in the field_padding shape.  The
     * "@padding only" name rule and N constraints are SEM (standard §2.6:
     * unknown/illegal-position annotations -> TC_CE_ANNOTATION; wider INT
     * forms -> TC_CE_CONST_FORM).  A bare annotation without "(INT)" is not a
     * field_padding shape and remains TC_CE_SYNTAX (§14.3). */
    if (peek(p)->kind == TC_TOK_ANNOTATION) {
        TcParseAnnotation annotation;
        TcSmallVecValue args;
        TcArena *scratch = parse_scratch_acquire(p);
        tc_small_vec_init(&args.vec, sizeof(args.inline_storage[0]),
                          (unsigned char *)args.inline_storage, 4u);
        args.vec.arena = scratch;
        memset(&annotation, 0, sizeof(annotation));
        annotation.span = peek(p)->span;
        annotation.name = peek(p)->text;
        advance(p);
        expect(p, TC_TOK_LPAREN);
        {
            const TcToken *arg = expect(p, TC_TOK_INT);
            TcParseValue value;
            memset(&value, 0, sizeof(value));
            value.kind = TC_PVAL_INT;
            value.int_negative = arg->u.integer.negative;
            value.int_magnitude = arg->u.integer.magnitude;
            value.int_unsigned_suffix = arg->u.integer.has_unsigned_suffix;
            value.int_radix = arg->u.integer.radix;
            value.span = arg->span;
            parse_small_vec_push(p, &args.vec, &value, TC_SMALL_VEC_CONSTRUCT);
        }
        expect(p, TC_TOK_RPAREN);
        annotation.args = (TcParseValue *)parse_small_vec_freeze(p, &args.vec);
        annotation.nargs = args.vec.count;
        parse_scratch_release(p);
        field.has_padding = 1;
        field.padding = annotation;
    }
    expect_nl(p);
    return field;
}

static TcParseStruct parse_struct(TcParser *p, int is_public, int has_visibility,
                                  TcSpan visibility_span) {
    const TcToken *keyword = expect(p, TC_TOK_STRUCT);
    TcParseStruct structure;
    TcInlineChunkVec fields;
    TcArena *scratch = parse_scratch_acquire(p);
    memset(&structure, 0, sizeof(structure));
    parse_chunk_vec_init_inline(p, &fields, scratch, sizeof(TcParseField));
    structure.span = keyword->span;
    structure.is_public = is_public;
    structure.has_visibility = has_visibility;
    structure.visibility_span = visibility_span;
    push_block(p, TC_TOK_STRUCT, keyword->span);
    {
        const TcToken *name = expect_ident(p);
        structure.name = name->text;
        structure.name_span = name->span;
    }
    expect(p, TC_TOK_THEN);
    expect_nl(p);
    for (;;) {
        const TcToken *token = peek(p);
        if (token->kind == TC_TOK_END) {
            break;
        }
        if (token->kind == TC_TOK_EOF) {
            fail_missing_end(p);
        }
        if (token->kind == TC_TOK_READONLY || token->kind == TC_TOK_VAR) {
            TcParseField field = parse_field(p);
            if (tc_chunk_vec_push(&fields.vec, &field, TC_CHUNK_VEC_PARSE_OTHER) != 0) {
                parse_oom(p);
            }
            continue;
        }
        if (is_module_keyword(token->kind) || token->kind == TC_TOK_CONST ||
            token->kind == TC_TOK_UNSAFE) {
            fail_member_or_syntax(p, token);
        }
        parse_fail(p, TC_CE_SYNTAX, token);
    }
    {
        const TcToken *end = expect(p, TC_TOK_END);
        structure.end_span = end->span;
    }
    expect_nl(p);
    pop_block(p);
    structure.fields = (TcParseField *)tc_chunk_vec_compact(&fields.vec, p->arena);
    if (fields.vec.count != 0 && structure.fields == NULL) {
        parse_oom(p);
    }
    structure.nfields = fields.vec.count;
    parse_scratch_release(p);
    return structure;
}

static TcParseEnum parse_enum(TcParser *p, int is_public, int has_visibility,
                              TcSpan visibility_span) {
    const TcToken *keyword = expect(p, TC_TOK_ENUM);
    TcParseEnum enumeration;
    TcInlineChunkVec variants;
    TcArena *scratch = parse_scratch_acquire(p);
    memset(&enumeration, 0, sizeof(enumeration));
    parse_chunk_vec_init_inline(p, &variants, scratch, sizeof(TcParseEnumVariant));
    enumeration.span = keyword->span;
    enumeration.is_public = is_public;
    enumeration.has_visibility = has_visibility;
    enumeration.visibility_span = visibility_span;
    push_block(p, TC_TOK_ENUM, keyword->span);
    {
        const TcToken *name = expect_ident(p);
        enumeration.name = name->text;
        enumeration.name_span = name->span;
    }
    expect(p, TC_TOK_COLON);
    enumeration.underlying = *parse_type(p);
    expect(p, TC_TOK_THEN);
    expect_nl(p);
    for (;;) {
        const TcToken *token = peek(p);
        if (token->kind == TC_TOK_END) {
            break;
        }
        if (token->kind == TC_TOK_EOF) {
            fail_missing_end(p);
        }
        if (token->kind != TC_TOK_IDENT) {
            if (is_module_keyword(token->kind) || token->kind == TC_TOK_CONST ||
                token->kind == TC_TOK_UNSAFE) {
                fail_member_or_syntax(p, token);
            }
            parse_fail(p, TC_CE_SYNTAX, token);
        }
        {
            TcParseEnumVariant variant;
            memset(&variant, 0, sizeof(variant));
            variant.name = token->text;
            variant.name_span = token->span;
            advance(p);
            if (peek(p)->kind == TC_TOK_EQ) {
                advance(p);
                variant.has_value = 1;
                variant.value = parse_const_init(p);
            }
            expect_nl(p);
            if (tc_chunk_vec_push(&variants.vec, &variant,
                                  TC_CHUNK_VEC_PARSE_OTHER) != 0) {
                parse_oom(p);
            }
        }
    }
    {
        const TcToken *end = expect(p, TC_TOK_END);
        enumeration.end_span = end->span;
    }
    expect_nl(p);
    pop_block(p);
    enumeration.variants = (TcParseEnumVariant *)tc_chunk_vec_compact(
        &variants.vec, p->arena);
    if (variants.vec.count != 0 && enumeration.variants == NULL) {
        parse_oom(p);
    }
    enumeration.nvariants = variants.vec.count;
    parse_scratch_release(p);
    return enumeration;
}

static TcParseParam parse_param(TcParser *p) {
    TcParseParam param;
    TcVec annotations = {0};
    memset(&param, 0, sizeof(param));
    parse_annotations(p, &annotations);
    {
        const TcToken *name = expect_ident(p);
        param.name = name->text;
        param.name_span = name->span;
    }
    expect(p, TC_TOK_COLON);
    param.type = *parse_type(p);
    param.annotations = (TcParseAnnotation *)annotations.items;
    param.nannotations = annotations.count;
    return param;
}

static void parse_statement_into(TcParser *p, TcChunkVec *body);

static TcParseFunc parse_func(TcParser *p, int is_public, int has_visibility,
                              TcSpan visibility_span, TcVec *annotations) {
    const TcToken *keyword = expect(p, TC_TOK_FUNC);
    TcParseFunc function;
    TcVec params = {0};
    TcInlineChunkVec body;
    TcArena *scratch = parse_scratch_acquire(p);
    memset(&function, 0, sizeof(function));
    parse_chunk_vec_init_inline(p, &body, scratch, sizeof(TcParseStmt));
    function.span = keyword->span;
    function.is_public = is_public;
    function.has_visibility = has_visibility;
    function.visibility_span = visibility_span;
    function.annotations = (TcParseAnnotation *)annotations->items;
    function.nannotations = annotations->count;
    push_block(p, TC_TOK_FUNC, keyword->span);
    {
        const TcToken *name = expect_ident(p);
        function.name = name->text;
        function.name_span = name->span;
    }
    expect(p, TC_TOK_LPAREN);
    if (peek(p)->kind != TC_TOK_RPAREN) {
        for (;;) {
            TcParseParam param = parse_param(p);
            vec_push(p, &params, &param, sizeof(param));
            if (peek(p)->kind == TC_TOK_COMMA) {
                advance(p);
                if (peek(p)->kind == TC_TOK_RPAREN) {
                    parse_fail(p, TC_CE_SYNTAX, peek(p));
                }
                continue;
            }
            break;
        }
    }
    expect(p, TC_TOK_RPAREN);
    function.ret = *parse_type(p);
    expect(p, TC_TOK_THEN);
    expect_nl(p);
    for (;;) {
        const TcToken *token = peek(p);
        if (token->kind == TC_TOK_END) {
            break;
        }
        if (token->kind == TC_TOK_EOF) {
            fail_missing_end(p);
        }
        if (is_module_keyword(token->kind)) {
            fail_member_or_syntax(p, token);
        }
        parse_statement_into(p, &body.vec);
    }
    {
        const TcToken *end = expect(p, TC_TOK_END);
        function.end_span = end->span;
    }
    expect_nl(p);
    pop_block(p);
    function.params = (TcParseParam *)params.items;
    function.nparams = params.count;
    function.body = (TcParseStmt *)tc_chunk_vec_compact(&body.vec, p->arena);
    if (body.vec.count != 0 && function.body == NULL) {
        parse_oom(p);
    }
    function.nbody = body.vec.count;
    parse_scratch_release(p);
    return function;
}

/* ------------------------------------------------------------------------- */
/* Statements.                                                               */
/* ------------------------------------------------------------------------- */

static TcParseStmt parse_var_statement(TcParser *p) {
    const TcToken *keyword = expect(p, TC_TOK_VAR);
    TcParseStmt stmt;
    TcParseVarStmt *var;
    memset(&stmt, 0, sizeof(stmt));
    stmt.kind = TC_STMT_VAR;
    stmt.span = keyword->span;
    stmt.unsafe_depth = p->unsafe_depth;
    var = tc_parse_stmt_var(&stmt);
    {
        const TcToken *name = expect_ident(p);
        var->name = name->text;
        var->name_span = name->span;
        expect(p, TC_TOK_COLON);
        var->type = *parse_type(p);
        if (peek(p)->kind != TC_TOK_EQ) {
            parse_fail(p, TC_CE_VAR_MISSING_INIT, name);
        }
        advance(p);
        if (peek(p)->kind == TC_TOK_NL || peek(p)->kind == TC_TOK_EOF) {
            parse_fail(p, TC_CE_VAR_MISSING_INIT, name);
        }
        if (peek(p)->kind == TC_TOK_SELF && p->is_program) {
            parse_fail(p, TC_CE_PROGRAM_MODE_MISUSE, peek(p));
        }
        if (!is_asm_start(p) && peek(p)->kind != TC_TOK_MNEMONIC) {
            /* The initializer must be one op, not a bare value (standard
             * §4.11.3/§6.12). */
            parse_fail(p, TC_CE_SYNTAX, peek(p));
        }
        parse_op_form(p, &var->init);
    }
    expect_nl(p);
    stmt.end_span = token_at(p, p->pos - 1u)->span;
    return stmt;
}

static TcParseStmt parse_const_statement(TcParser *p) {
    const TcToken *keyword = expect(p, TC_TOK_CONST);
    TcParseStmt stmt;
    TcParseConstStmt *cnst;
    memset(&stmt, 0, sizeof(stmt));
    stmt.kind = TC_STMT_CONST;
    stmt.span = keyword->span;
    stmt.unsafe_depth = p->unsafe_depth;
    cnst = tc_parse_stmt_cnst(&stmt);
    {
        const TcToken *name = expect_ident(p);
        cnst->name = name->text;
        cnst->name_span = name->span;
        expect(p, TC_TOK_COLON);
        cnst->type = *parse_type(p);
        if (peek(p)->kind != TC_TOK_EQ) {
            parse_fail(p, TC_CE_SYNTAX, peek(p));
        }
        advance(p);
        if (peek(p)->kind == TC_TOK_NL || peek(p)->kind == TC_TOK_EOF) {
            parse_fail(p, TC_CE_SYNTAX, peek(p));
        }
        cnst->init = parse_const_init(p);
    }
    expect_nl(p);
    stmt.end_span = token_at(p, p->pos - 1u)->span;
    return stmt;
}

static TcParseStmt parse_label_statement(TcParser *p) {
    const TcToken *keyword = expect(p, TC_TOK_LABEL);
    TcParseStmt stmt;
    TcParseLabelStmt *label;
    memset(&stmt, 0, sizeof(stmt));
    stmt.kind = TC_STMT_LABEL;
    stmt.span = keyword->span;
    stmt.unsafe_depth = p->unsafe_depth;
    label = tc_parse_stmt_label(&stmt);
    {
        const TcToken *name = expect_ident(p);
        label->name = name->text;
        label->name_span = name->span;
    }
    expect(p, TC_TOK_COLON);
    expect_nl(p);
    stmt.end_span = token_at(p, p->pos - 1u)->span;
    return stmt;
}

static TcParseStmt parse_instruction_statement(TcParser *p) {
    TcParseStmt stmt;
    TcParseInstr *instr;
    memset(&stmt, 0, sizeof(stmt));
    stmt.kind = TC_STMT_INSTR;
    stmt.span = peek(p)->span;
    stmt.unsafe_depth = p->unsafe_depth;
    instr = tc_parse_stmt_instr(&stmt);
    parse_lvalue(p, instr);
    if (peek(p)->kind != TC_TOK_EQ) {
        parse_fail(p, TC_CE_SYNTAX, peek(p));
    }
    advance(p);
    if (peek(p)->kind == TC_TOK_NL || peek(p)->kind == TC_TOK_EOF) {
        parse_fail(p, TC_CE_SYNTAX, peek(p));
    }
    parse_op_form(p, instr);
    expect_nl(p);
    stmt.end_span = token_at(p, p->pos - 1u)->span;
    return stmt;
}

static void parse_body_push(TcParser *p, TcChunkVec *body,
                            const TcParseStmt *stmt) {
    if (tc_chunk_vec_push(body, stmt, TC_CHUNK_VEC_PARSE_BODY) != 0) {
        parse_oom(p);
    }
}

static void parse_unsafe_statement(TcParser *p, TcChunkVec *body) {
    const TcToken *keyword = expect(p, TC_TOK_UNSAFE);
    TcParseStmt begin;
    memset(&begin, 0, sizeof(begin));
    begin.kind = TC_STMT_UNSAFE_BEGIN;
    begin.span = keyword->span;
    begin.unsafe_depth = p->unsafe_depth;
    expect(p, TC_TOK_THEN);
    expect_nl(p);
    begin.end_span = token_at(p, p->pos - 1u)->span;
    parse_body_push(p, body, &begin);
    push_block(p, TC_TOK_UNSAFE, keyword->span);
    p->unsafe_depth++;
    for (;;) {
        const TcToken *token = peek(p);
        if (token->kind == TC_TOK_END) {
            break;
        }
        if (token->kind == TC_TOK_EOF) {
            fail_missing_end(p);
        }
        if (is_module_keyword(token->kind)) {
            fail_member_or_syntax(p, token);
        }
        parse_statement_into(p, body);
    }
    {
        const TcToken *end = expect(p, TC_TOK_END);
        TcParseStmt finish;
        memset(&finish, 0, sizeof(finish));
        finish.kind = TC_STMT_UNSAFE_END;
        finish.span = end->span;
        p->unsafe_depth--;
        finish.unsafe_depth = p->unsafe_depth;
        expect_nl(p);
        finish.end_span = token_at(p, p->pos - 1u)->span;
        pop_block(p);
        parse_body_push(p, body, &finish);
    }
}

static void parse_statement_into(TcParser *p, TcChunkVec *body) {
    const TcToken *token = peek(p);
    TcParseStmt stmt;
    switch (token->kind) {
    case TC_TOK_VAR:
        stmt = parse_var_statement(p);
        parse_body_push(p, body, &stmt);
        return;
    case TC_TOK_CONST:
        stmt = parse_const_statement(p);
        parse_body_push(p, body, &stmt);
        return;
    case TC_TOK_LABEL:
        stmt = parse_label_statement(p);
        parse_body_push(p, body, &stmt);
        return;
    case TC_TOK_UNSAFE:
        parse_unsafe_statement(p, body);
        return;
    case TC_TOK_DISCARD:
    case TC_TOK_IDENT:
    case TC_TOK_SELF:
        if (token->kind == TC_TOK_SELF && p->is_program) {
            parse_fail(p, TC_CE_PROGRAM_MODE_MISUSE, token);
        }
        stmt = parse_instruction_statement(p);
        parse_body_push(p, body, &stmt);
        return;
    case TC_TOK_END:
        parse_fail(p, TC_CE_SYNTAX, token);
        return;
    case TC_TOK_EOF:
        fail_missing_end(p);
        return;
    default:
        break;
    }
    if (is_module_keyword(token->kind)) {
        if (p->blocks.count != 0) {
            fail_member_or_syntax(p, token);
        }
        parse_fail(p, TC_CE_SYNTAX, token);
    }
    parse_fail(p, TC_CE_SYNTAX, token);
}

/* ------------------------------------------------------------------------- */
/* Module structure.                                                         */
/* ------------------------------------------------------------------------- */

static void parse_pattern(TcParser *p, TcParseModule *module) {
    const TcToken *token = peek(p);
    if (token->kind == TC_TOK_PROGRAM) {
        module->is_program = 1;
    } else if (token->kind == TC_TOK_LIB) {
        module->is_program = 0;
    } else {
        parse_fail(p, TC_CE_SYNTAX, token);
    }
    module->pattern_span = token->span;
    p->is_program = module->is_program;
    advance(p);
    expect_nl(p);
}

static void parse_const_decl(TcParser *p, int is_static, int is_public,
                             int has_visibility, TcSpan visibility_span,
                             TcParseConstDecl *out) {
    const TcToken *keyword;
    const TcToken *name;
    memset(out, 0, sizeof(*out));
    if (is_static) {
        keyword = expect(p, TC_TOK_STATIC);
        expect(p, TC_TOK_VAR);
    } else {
        keyword = expect(p, TC_TOK_CONST);
    }
    out->span = keyword->span;
    out->is_static = is_static;
    out->is_public = is_public;
    out->has_visibility = has_visibility;
    out->visibility_span = visibility_span;
    name = expect_ident(p);
    out->name = name->text;
    out->name_span = name->span;
    expect(p, TC_TOK_COLON);
    out->type = *parse_type(p);
    if (peek(p)->kind != TC_TOK_EQ) {
        if (is_static) {
            parse_fail(p, TC_CE_VAR_MISSING_INIT, name);
        }
        parse_fail(p, TC_CE_SYNTAX, peek(p));
    }
    advance(p);
    if (peek(p)->kind == TC_TOK_NL || peek(p)->kind == TC_TOK_EOF) {
        if (is_static) {
            parse_fail(p, TC_CE_VAR_MISSING_INIT, name);
        }
        parse_fail(p, TC_CE_SYNTAX, peek(p));
    }
    out->init = parse_const_init(p);
    expect_nl(p);
}

static void parse_program(TcParser *p, TcVec *imports, TcVec *structs,
                          TcVec *enums, TcChunkVec *body) {
    while (peek(p)->kind == TC_TOK_IMPORT) {
        TcParseImport import_decl = parse_import(p);
        vec_push(p, imports, &import_decl, sizeof(import_decl));
    }
    while (peek(p)->kind == TC_TOK_STRUCT || peek(p)->kind == TC_TOK_ENUM) {
        if (peek(p)->kind == TC_TOK_STRUCT) {
            TcParseStruct structure = parse_struct(p, 0, 0, peek(p)->span);
            vec_push(p, structs, &structure, sizeof(structure));
        } else {
            TcParseEnum enumeration = parse_enum(p, 0, 0, peek(p)->span);
            vec_push(p, enums, &enumeration, sizeof(enumeration));
        }
    }
    for (;;) {
        const TcToken *token = peek(p);
        if (token->kind == TC_TOK_EOF) {
            break;
        }
        if (token->kind == TC_TOK_STRUCT || token->kind == TC_TOK_ENUM ||
            token->kind == TC_TOK_IMPORT) {
            parse_fail(p, TC_CE_MODULE_LAYER, token);
        }
        if (token->kind == TC_TOK_FUNC || token->kind == TC_TOK_STATIC ||
            token->kind == TC_TOK_PUBLIC || token->kind == TC_TOK_PRIVATE) {
            parse_fail(p, TC_CE_PROGRAM_MODE_MISUSE, token);
        }
        if (token->kind == TC_TOK_SELF) {
            parse_fail(p, TC_CE_PROGRAM_MODE_MISUSE, token);
        }
        if (token->kind == TC_TOK_PROGRAM || token->kind == TC_TOK_LIB) {
            parse_fail(p, TC_CE_SYNTAX, token);
        }
        parse_statement_into(p, body);
    }
}

static void parse_library(TcParser *p, TcVec *imports, TcVec *structs,
                          TcVec *enums, TcVec *consts, TcVec *funcs) {
    int layer = 0;
    while (peek(p)->kind == TC_TOK_IMPORT) {
        TcParseImport import_decl = parse_import(p);
        vec_push(p, imports, &import_decl, sizeof(import_decl));
        layer = 2;
    }
    for (;;) {
        const TcToken *token = peek(p);
        if (token->kind == TC_TOK_EOF) {
            break;
        }
        if (token->kind == TC_TOK_IMPORT) {
            parse_fail(p, TC_CE_MODULE_LAYER, token);
        }
        if (token->kind == TC_TOK_STRUCT || token->kind == TC_TOK_ENUM) {
            parse_fail(p, TC_CE_MISSING_VISIBILITY, token);
        }
        if (token->kind == TC_TOK_CONST || token->kind == TC_TOK_STATIC ||
            token->kind == TC_TOK_FUNC) {
            parse_fail(p, TC_CE_MISSING_VISIBILITY, token);
        }
        if (token->kind == TC_TOK_VAR) {
            parse_fail(p, TC_CE_PROGRAM_MODE_MISUSE, token);
        }
        if (token->kind == TC_TOK_PROGRAM || token->kind == TC_TOK_LIB) {
            parse_fail(p, TC_CE_SYNTAX, token);
        }
        if (token->kind == TC_TOK_PUBLIC || token->kind == TC_TOK_PRIVATE) {
            const TcToken *visibility = advance(p);
            int is_public = visibility->kind == TC_TOK_PUBLIC;
            const TcToken *member = peek(p);
            if (member->kind == TC_TOK_STRUCT) {
                TcParseStruct structure;
                if (layer > 3) {
                    parse_fail(p, TC_CE_MODULE_LAYER, visibility);
                }
                structure = parse_struct(p, is_public, 1, visibility->span);
                vec_push(p, structs, &structure, sizeof(structure));
                layer = 3;
                continue;
            }
            if (member->kind == TC_TOK_ENUM) {
                TcParseEnum enumeration;
                if (layer > 3) {
                    parse_fail(p, TC_CE_MODULE_LAYER, visibility);
                }
                enumeration = parse_enum(p, is_public, 1, visibility->span);
                vec_push(p, enums, &enumeration, sizeof(enumeration));
                layer = 3;
                continue;
            }
            if (member->kind == TC_TOK_CONST || member->kind == TC_TOK_STATIC) {
                TcParseConstDecl declaration;
                if (layer > 4) {
                    parse_fail(p, TC_CE_MODULE_LAYER, visibility);
                }
                parse_const_decl(p, member->kind == TC_TOK_STATIC, is_public, 1,
                                 visibility->span, &declaration);
                vec_push(p, consts, &declaration, sizeof(declaration));
                layer = 4;
                continue;
            }
            if (member->kind == TC_TOK_ANNOTATION ||
                member->kind == TC_TOK_FUNC) {
                TcVec annotations = {0};
                TcParseFunc function;
                if (layer > 5) {
                    parse_fail(p, TC_CE_MODULE_LAYER, visibility);
                }
                parse_annotations(p, &annotations);
                function = parse_func(p, is_public, 1, visibility->span,
                                      &annotations);
                vec_push(p, funcs, &function, sizeof(function));
                layer = 5;
                continue;
            }
            if (member->kind == TC_TOK_VAR) {
                parse_fail(p, TC_CE_PROGRAM_MODE_MISUSE, member);
            }
            if (member->kind == TC_TOK_PUBLIC || member->kind == TC_TOK_PRIVATE ||
                member->kind == TC_TOK_IMPORT) {
                parse_fail(p, TC_CE_SYNTAX, member);
            }
            parse_fail(p, TC_CE_SYNTAX, member);
        }
        if (token->kind == TC_TOK_ANNOTATION) {
            TcVec annotations = {0};
            parse_annotations(p, &annotations);
            if (peek(p)->kind == TC_TOK_FUNC) {
                parse_fail(p, TC_CE_MISSING_VISIBILITY, peek(p));
            }
            parse_fail(p, TC_CE_SYNTAX, peek(p));
        }
        if (token->kind == TC_TOK_LABEL || token->kind == TC_TOK_UNSAFE ||
            token->kind == TC_TOK_DISCARD || token->kind == TC_TOK_IDENT ||
            token->kind == TC_TOK_SELF || token->kind == TC_TOK_MNEMONIC) {
            parse_fail(p, TC_CE_PROGRAM_MODE_MISUSE, token);
        }
        parse_fail(p, TC_CE_SYNTAX, token);
    }
}

static void parse_module_body(TcParser *p, TcParseModule *module) {
    TcVec imports = {0};
    TcVec structs = {0};
    TcVec enums = {0};
    TcVec consts = {0};
    TcVec funcs = {0};
    TcInlineChunkVec body;
    TcArena *scratch = parse_scratch_acquire(p);
    parse_chunk_vec_init_inline(p, &body, scratch, sizeof(TcParseStmt));

    parse_pattern(p, module);
    if (module->is_program) {
        parse_program(p, &imports, &structs, &enums, &body.vec);
    } else {
        parse_library(p, &imports, &structs, &enums, &consts, &funcs);
    }
    if (peek(p)->kind != TC_TOK_EOF) {
        parse_fail(p, TC_CE_SYNTAX, peek(p));
    }
    module->imports = (TcParseImport *)imports.items;
    module->nimports = imports.count;
    module->structs = (TcParseStruct *)structs.items;
    module->nstructs = structs.count;
    module->enums = (TcParseEnum *)enums.items;
    module->nenums = enums.count;
    module->consts = (TcParseConstDecl *)consts.items;
    module->nconsts = consts.count;
    module->funcs = (TcParseFunc *)funcs.items;
    module->nfuncs = funcs.count;
    module->body = (TcParseStmt *)tc_chunk_vec_compact(&body.vec, p->arena);
    if (body.vec.count != 0 && module->body == NULL) {
        parse_oom(p);
    }
    module->nbody = body.vec.count;
    parse_scratch_release(p);
}

/* ------------------------------------------------------------------------- */
/* Public API.                                                               */
/* ------------------------------------------------------------------------- */

const char *tc_parse_type_name(const TcParseType *type) {
    if (type == NULL) {
        return NULL;
    }
    if (type->kind == TC_PTYPE_NAME) {
        return type->member != NULL ? type->member : type->base;
    }
    return NULL;
}

const char *tc_parse_value_name(const TcParseValue *value) {
    if (value == NULL || value->kind != TC_PVAL_NAME) {
        return NULL;
    }
    return value->base;
}

void tc_parse_module_destroy(TcParseModule *module) {
    if (module == NULL) {
        return;
    }
    tc_arena_destroy(&module->arena);
    tc_arena_destroy(&module->token_arena);
    module->arena.alloc->free(module->arena.alloc->ctx, module);
}

int tc_parse_source_with_allocator(const char *path, const uint8_t *bytes,
                                   size_t size, const TcAllocator *alloc,
                                   TcParseModule **out_module,
                                   TcFrontendDiag *out_diag,
                                   TcImplError *out_impl) {
    static const TcConditionEnv default_conditions = {
        NULL, 0u, 64u, TC_COND_STATIC, TC_COND_TARGET_NONE,
        TC_COND_PLATFORM_NONE, 0
    };
    return tc_parse_source_conditional(path, bytes, size, alloc,
                                       &default_conditions, out_module,
                                       out_diag, out_impl);
}

int tc_parse_source_conditional(const char *path, const uint8_t *bytes,
                                size_t size, const TcAllocator *alloc,
                                const TcConditionEnv *conditions,
                                TcParseModule **out_module,
                                TcFrontendDiag *out_diag,
                                TcImplError *out_impl) {
    TcParseModule *module;
    TcLexResult lex;
    TcParser *parser;
    int failed;
    if (out_module == NULL || out_diag == NULL || out_impl == NULL ||
        path == NULL || !tc_allocator_is_valid(alloc)) {
        return -1;
    }
    memset(out_diag, 0, sizeof(*out_diag));
    *out_module = NULL;
    *out_impl = TC_IMPL_OK;
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_set_stage(TC_MEM_STAGE_PARSE);
#endif

    module = (TcParseModule *)alloc->alloc(alloc->ctx, sizeof(*module));
    if (module == NULL) {
        *out_impl = TC_IMPL_OOM;
        return -1;
    }
    memset(module, 0, sizeof(*module));
    tc_arena_init(&module->arena, alloc);
    tc_arena_init(&module->token_arena, alloc);
    tc_string_pool_init(&module->strings, &module->arena);
    module->path = tc_arena_strdup(&module->arena, path);
    if (module->path == NULL) {
        *out_impl = TC_IMPL_OOM;
        tc_parse_module_destroy(module);
        return -1;
    }
    if (tc_lex_intern_conditional(module->path, bytes, size,
                                  &module->token_arena, &module->strings,
                                  conditions, &lex) != 0) {
        *out_impl = lex.impl != TC_IMPL_OK ? lex.impl : TC_IMPL_INTERNAL;
        tc_parse_module_destroy(module);
        return -1;
    }
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_set_stage(TC_MEM_STAGE_PARSE);
#endif
    if (lex.has_diag && !lex.defer_diag) {
        *out_diag = lex.diag;
        out_diag->span.file = path;
        if (lex.impl != TC_IMPL_OK) {
            *out_impl = lex.impl;
            tc_parse_module_destroy(module);
            return -1;
        }
        tc_parse_module_destroy(module);
        return 0;
    }
    module->selected_token_hash = lex.selected_token_hash;

    parser = (TcParser *)alloc->alloc(alloc->ctx, sizeof(*parser));
    if (parser == NULL) {
        *out_impl = TC_IMPL_OOM;
        tc_parse_module_destroy(module);
        return -1;
    }
    memset(parser, 0, sizeof(*parser));
    parser->arena = &module->arena;
    parser->strings = &module->strings;
    parser->module = module;
    parser->tokens = &lex.tokens;
    parser->ntokens = lex.count;
    parser->pos = 0;
    parser->impl = TC_IMPL_OK;

    failed = setjmp(parser->env);
    if (failed) {
        TcImplError failure_impl = parser->impl;
        *out_impl = failure_impl;
        if (parser->has_diag) {
            if (lex.has_diag &&
                (lex.diag.span.line < parser->diag.span.line ||
                 (lex.diag.span.line == parser->diag.span.line &&
                  lex.diag.span.column <= parser->diag.span.column))) {
                *out_diag = lex.diag;
                out_diag->span.file = path;
            } else {
                *out_diag = parser->diag;
                out_diag->span.file = path;
                if (parser->diag.has_related) {
                    out_diag->related.file = path;
                }
            }
        }
        parse_scratch_release_all(parser);
        alloc->free(alloc->ctx, parser);
        tc_parse_module_destroy(module);
        return failure_impl == TC_IMPL_OK ? 0 : -1;
    }
    parse_module_body(parser, module);
    if (lex.has_diag) {
        *out_diag = lex.diag;
        out_diag->span.file = path;
        parse_scratch_release_all(parser);
        alloc->free(alloc->ctx, parser);
        tc_parse_module_destroy(module);
        return 0;
    }
    if (parser->nscratch != 0u) {
        parse_scratch_release_all(parser);
        alloc->free(alloc->ctx, parser);
        tc_parse_module_destroy(module);
        *out_impl = TC_IMPL_INTERNAL;
        return -1;
    }
    tc_arena_destroy(&module->token_arena);
    alloc->free(alloc->ctx, parser);
    *out_module = module;
    return 0;
}

int tc_parse_source(const char *path, const uint8_t *bytes, size_t size,
                    TcParseModule **out_module, TcFrontendDiag *out_diag,
                    TcImplError *out_impl) {
    return tc_parse_source_with_allocator(path, bytes, size, tc_allocator_libc(),
                                          out_module, out_diag, out_impl);
}
