/* TC 0.0.54 conditional compilation frontend vectors. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "frontend/conditional.h"
#include "frontend/lex.h"

static int failures;
static size_t checks;

#define CHECK(condition)                                                          \
    do {                                                                          \
        checks++;                                                                 \
        if (!(condition)) {                                                         \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition);          \
            failures++;                                                           \
        }                                                                         \
    } while (0)

#define CHECK_EQ(actual, expected)                                                \
    do {                                                                          \
        long long actual_value = (long long)(actual);                             \
        long long expected_value = (long long)(expected);                         \
        checks++;                                                                 \
        if (actual_value != expected_value) {                                     \
            printf("FAIL %s:%d: %s == %s (%lld != %lld)\n", __FILE__, __LINE__,   \
                   #actual, #expected, actual_value, expected_value);             \
            failures++;                                                           \
        }                                                                         \
    } while (0)

static TcConditionEnv make_env(const char *const *names, size_t nnames,
                               unsigned width, TcConditionMode mode,
                               TcConditionTarget target,
                               TcConditionPlatform platform, int checked) {
    TcConditionEnv env;
    memset(&env, 0, sizeof(env));
    env.names = names;
    env.nnames = nnames;
    env.word_size = width;
    env.mode = mode;
    env.target = target;
    env.platform = platform;
    env.checked = checked;
    return env;
}

static int lex_ok(const char *source, const TcConditionEnv *env,
                  TcArena *arena, TcLexResult *lex) {
    TcStringPool strings;
    memset(lex, 0, sizeof(*lex));
    tc_string_pool_init(&strings, arena);
    return tc_lex_intern_conditional("conditional.tc", (const uint8_t *)source,
                                     strlen(source), arena, &strings, env, lex);
}

static int token_text_is(const TcLexResult *lex, const char *text) {
    size_t i;
    for (i = 0u; i < lex->count; i++) {
        const TcToken *token = tc_lex_token_at(lex, i);
        if (token->kind == TC_TOK_IDENT && token->text != NULL &&
            strcmp(token->text, text) == 0) {
            return 1;
        }
    }
    return 0;
}

static void expect_selected(const char *source, const TcConditionEnv *env,
                            const char *yes, const char *no) {
    TcArena arena;
    TcLexResult lex;
    tc_arena_init(&arena, NULL);
    CHECK_EQ(lex_ok(source, env, &arena, &lex), 0);
    if (lex.has_diag) {
        printf("unexpected diagnostic for:\n%s\ncode=%d stage=%d at %u:%u\n",
               source, (int)lex.diag.code, (int)lex.diag.stage,
               lex.diag.span.line, lex.diag.span.column);
    }
    CHECK(!lex.has_diag);
    if (yes != NULL) {
        CHECK(token_text_is(&lex, yes));
    }
    if (no != NULL) {
        CHECK(!token_text_is(&lex, no));
    }
    tc_arena_destroy(&arena);
}

static void expect_diag(const char *source, const TcConditionEnv *env,
                        TcDiagCode code, TcStage stage, uint32_t line,
                        uint32_t column) {
    TcArena arena;
    TcLexResult lex;
    tc_arena_init(&arena, NULL);
    CHECK_EQ(lex_ok(source, env, &arena, &lex), 0);
    CHECK(lex.has_diag);
    if (lex.has_diag) {
        CHECK_EQ(lex.diag.code, code);
        CHECK_EQ(lex.diag.stage, stage);
        CHECK_EQ(lex.diag.span.line, line);
        CHECK_EQ(lex.diag.span.column, column);
    }
    tc_arena_destroy(&arena);
}

static void test_names_and_merge(void) {
    static const char *const left[] = {"z", "a", "a"};
    static const char *const right[] = {"m", "a"};
    const char **merged = NULL;
    size_t count = 0u;
    TcArena arena;
    CHECK(tc_condition_name_valid("Foo_2"));
    CHECK(tc_condition_name_valid("_x"));
    CHECK(!tc_condition_name_valid(NULL));
    CHECK(!tc_condition_name_valid(""));
    CHECK(!tc_condition_name_valid("_"));
    CHECK(!tc_condition_name_valid("2x"));
    CHECK(!tc_condition_name_valid("TC_W64"));
    CHECK(!tc_condition_name_valid("a-b"));
    tc_arena_init(&arena, NULL);
    CHECK_EQ(tc_condition_set_merge(&arena, left, 3u, right, 2u,
                                   &merged, &count), TC_IMPL_OK);
    CHECK_EQ(count, 3u);
    CHECK(strcmp(merged[0], "a") == 0);
    CHECK(strcmp(merged[1], "m") == 0);
    CHECK(strcmp(merged[2], "z") == 0);
    tc_arena_destroy(&arena);
}

static void test_environment_and_expressions(void) {
    static const char *const names[] = {"FOO"};
    static const char *const empty[] = {NULL};
    TcConditionEnv env = make_env(names, 1u, 64u, TC_COND_VM,
                                  TC_COND_TARGET_NONE, TC_COND_PLATFORM_NONE, 0);
    TcConditionEnv w32 = make_env(empty, 0u, 32u, TC_COND_STATIC,
                                  TC_COND_TARGET_NONE, TC_COND_PLATFORM_NONE, 1);
    expect_selected("#program\n#if FOO then\nyes\n#else\nno\n#end\n",
                    &env, "yes", "no");
    expect_selected("#program\n#if not FOO then\nyes\n#else\nno\n#end\n",
                    &env, "no", "yes");
    expect_selected("#program\n#if true or false and false then\nyes\n#else\nno\n#end\n",
                    &env, "yes", "no");
    expect_selected("#program\n#if (true or false) and false then\nyes\n#else\nno\n#end\n",
                    &env, "no", "yes");
    expect_selected("#program\n#if defined(MISSING) then\nyes\n#else\nno\n#end\n",
                    &env, "no", "yes");
    expect_selected("#program\n#if TC_W32 then\nyes\n#else\nno\n#end\n",
                    &w32, "yes", "no");
    expect_selected("#program\n#if TC_CHECKED then\nyes\n#else\nno\n#end\n",
                    &w32, "yes", "no");
    expect_diag("#program\n#if false and MISSING then\nx\n#end\n", &env,
                TC_CE_COND_UNKNOWN_NAME, TC_STAGE_SYN, 2u, 15u);
    expect_diag("#program\n#if true or MISSING then\nx\n#end\n", &env,
                TC_CE_COND_UNKNOWN_NAME, TC_STAGE_SYN, 2u, 13u);
    expect_diag("#program\n#if add then\nx\n#end\n", &env,
                TC_CE_COND_EXPRESSION, TC_STAGE_SYN, 2u, 5u);
    expect_diag("#program\n#if defined(true) then\nx\n#end\n", &env,
                TC_CE_COND_EXPRESSION, TC_STAGE_SYN, 2u, 13u);
    expect_selected("#program\n#if true then\nyes\n#else-if MISSING then\nno\n#end\n",
                    &env, "yes", "no");
    expect_selected("#program\n#if false then\n#if MISSING then\nno\n#end\n#else\nyes\n#end\n",
                    &env, "yes", "no");
}

static void test_directives_and_depth(void) {
    TcConditionEnv env = make_env(NULL, 0u, 64u, TC_COND_VM,
                                  TC_COND_TARGET_NONE, TC_COND_PLATFORM_NONE, 0);
    expect_diag("#program\n#if true\nx\n#end\n", &env,
                TC_CE_COND_EXPRESSION, TC_STAGE_SYN, 2u, 9u);
    expect_diag("#program\n#if true then extra\nx\n#end\n", &env,
                TC_CE_COND_DIRECTIVE, TC_STAGE_SYN, 2u, 15u);
    expect_diag("#program\n#else\n", &env,
                TC_CE_COND_DIRECTIVE, TC_STAGE_SYN, 2u, 1u);
    expect_diag("#program\n#if true then\nx\n", &env,
                TC_CE_COND_DIRECTIVE, TC_STAGE_SYN, 2u, 1u);
    expect_diag("#program\n#if true then\nx\n#else\n#else\n#end\n", &env,
                TC_CE_COND_DIRECTIVE, TC_STAGE_SYN, 5u, 1u);
    expect_diag("#program\n#if true then\nx\n#else\n#else-if false then\n#end\n", &env,
                TC_CE_COND_DIRECTIVE, TC_STAGE_SYN, 5u, 1u);
    expect_diag("#program\n#if true then \\\nx\n#end\n", &env,
                TC_CE_COND_DIRECTIVE, TC_STAGE_SYN, 2u, 15u);
    {
        char source[4096];
        size_t i = 0u;
        memcpy(source + i, "#program\n", 9u);
        i += 9u;
        for (int depth = 0; depth < 64; depth++) {
            memcpy(source + i, "#if true then\n", 14u);
            i += 14u;
        }
        for (int depth = 0; depth < 64; depth++) {
            memcpy(source + i, "#end\n", 5u);
            i += 5u;
        }
        source[i] = '\0';
        expect_selected(source, &env, NULL, NULL);
    }
    {
        char source[4096];
        size_t i = 0u;
        memcpy(source + i, "#program\n", 9u);
        i += 9u;
        for (int depth = 0; depth < 65; depth++) {
            memcpy(source + i, "#if true then\n", 14u);
            i += 14u;
        }
        memcpy(source + i, "#end\n", 5u);
        i += 5u;
        source[i] = '\0';
        expect_diag(source, &env, TC_CE_COND_DEPTH, TC_STAGE_SYN, 66u, 1u);
    }
    {
        char source[4096];
        size_t i = 0u;
        memcpy(source + i, "#program\n#if ", 13u);
        i += 13u;
        for (int depth = 0; depth < 65; depth++) {
            source[i++] = '(';
        }
        source[i++] = 't';
        source[i++] = 'r';
        source[i++] = 'u';
        source[i++] = 'e';
        for (int depth = 0; depth < 65; depth++) {
            source[i++] = ')';
        }
        memcpy(source + i, " then\nx\n#end\n",
               sizeof(" then\nx\n#end\n") - 1u);
        i += sizeof(" then\nx\n#end\n") - 1u;
        source[i] = '\0';
        expect_diag(source, &env, TC_CE_COND_DEPTH, TC_STAGE_SYN, 2u, 69u);
    }
    {
        char source[17000];
        TcArena arena;
        TcLexResult lex;
        size_t i = 0u;
        memcpy(source + i, "#program\n#if ", 13u);
        i += 13u;
        memset(source + i, 'x', TC_FRONTEND_MAX_TOKEN_BYTES + 1u);
        i += TC_FRONTEND_MAX_TOKEN_BYTES + 1u;
        memcpy(source + i, " then\nx\n#end\n",
               sizeof(" then\nx\n#end\n") - 1u);
        i += sizeof(" then\nx\n#end\n") - 1u;
        source[i] = '\0';
        tc_arena_init(&arena, NULL);
        CHECK_EQ(lex_ok(source, &env, &arena, &lex), -1);
        CHECK_EQ(lex.impl, TC_IMPL_INTERNAL);
        CHECK(!lex.has_diag);
        tc_arena_destroy(&arena);
    }
}

static void test_inactive_raw_and_positions(void) {
    TcConditionEnv env = make_env(NULL, 0u, 64u, TC_COND_VM,
                                  TC_COND_TARGET_NONE, TC_COND_PLATFORM_NONE, 0);
    expect_selected("#program\n#if false then\nvar bad: int32 =\n#end\n",
                    &env, NULL, "bad");
    expect_diag("#program\n#if false then\n#if 1 then\n#endif\n#end\n", &env,
                TC_CE_COND_EXPRESSION, TC_STAGE_SYN, 3u, 5u);
    expect_diag("#program\n#if false then\n\xc3\xa9\n#end\n", &env,
                TC_CE_SYNTAX, TC_STAGE_LEX, 3u, 1u);
    expect_selected("#program\n#if false then\n/// \xe4\xb8\xad\xe6\x96\x87 #if\n#end\n",
                    &env, NULL, NULL);
    expect_selected("#program\n#if true then\nunsafe then\n_ = asm.aarch64 then\n#end\nend\n#end\n",
                    &env, NULL, NULL);
    expect_selected("#program\n#if false then\nunsafe then\n_ = asm.aarch64 then\n#end\nend\n#end\n",
                    &env, NULL, NULL);
    expect_diag("#program\nstruct S then\n#if true then\nx: int32\n#end\nend\n",
                &env, TC_CE_COND_DIRECTIVE, TC_STAGE_SYN, 3u, 1u);
    expect_selected("#lib\npublic func f() void then\n#if true then\nvar x: int32 = copy int32, 1\n#end\nend\n",
                    &env, "x", "missing");
    expect_diag("#program\nunsafe then\nvar y: int32 = asm.aarch64 \\\n#if true then\nthen\nnop\nend\nend\n",
                &env, TC_CE_COND_DIRECTIVE, TC_STAGE_SYN, 4u, 1u);
    expect_selected("#program\n#if false then\nunsafe then\n"
                    "_ = asm.aarch64 then\nend /// not the terminator\n"
                    "#if true then\nend\n#end\n",
                    &env, NULL, NULL);
    expect_diag("#program\nunsafe then\n_ = asm.aarch64 then\n"
                "end /// not the terminator\n",
                &env, TC_CE_SYNTAX, TC_STAGE_SYN, 4u, 5u);
    expect_diag("#program\n#if false then\n\" #if true then\n#end\n#end\n",
                &env, TC_CE_SYNTAX, TC_STAGE_LEX, 3u, 1u);
    expect_diag("#program\n#if false then\nx #if true then \"\n#end\n#end\n",
                &env, TC_CE_COND_DIRECTIVE, TC_STAGE_SYN, 3u, 3u);
    expect_diag("#program\n#if false then\n\" _ = asm.aarch64 then\n"
                "#if true then\nend\n#end\n",
                &env, TC_CE_SYNTAX, TC_STAGE_LEX, 3u, 1u);
    expect_diag("#program\n#if false then\nx #if true then _ = asm.aarch64 then\n"
                "#if true then\nend\n#end\n",
                &env, TC_CE_COND_DIRECTIVE, TC_STAGE_SYN, 3u, 3u);
    expect_diag("#program\nvar x: int32 = copy int32, 1 / 2\n#if true then\n#end\n",
                &env, TC_CE_SYNTAX, TC_STAGE_LEX, 2u, 30u);
    expect_diag("#program\n#if true then extra\nvar x: int32 = copy int32, 1 / 2\n#end\n",
                &env, TC_CE_COND_DIRECTIVE, TC_STAGE_SYN, 2u, 15u);
    expect_selected("#program\r\n#if true then\r\nvar x: int32 = copy int32, 1\r\n#end\r\n",
                    &env, "x", "missing");
    expect_selected("#program\r#if true then\rvar x: int32 = copy int32, 1\r#end\r",
                    &env, "x", "missing");
}

int main(void) {
    test_names_and_merge();
    test_environment_and_expressions();
    test_directives_and_depth();
    test_inactive_raw_and_positions();
    if (failures != 0) {
        printf("frontend.conditional: %d failure(s), %zu checks\n", failures, checks);
        return 1;
    }
    printf("frontend.conditional: %zu checks passed\n", checks);
    return 0;
}
