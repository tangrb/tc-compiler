/* TC 0.0.46 SEM support module: sem_flow.c. */
#include "frontend/sem_private.h"

#include "frontend/ct.h"
#include "frontend/irgen.h"
#include "frontend/mem_stats.h"
#include "frontend/name_hash.h"
#include "frontend/perf_stats.h"
#include "ir/intrinsic.h"
#include "runtime/semantics.h"

#include <limits.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>


/* ------------------------------------------------------------------------- */
/* Units: local declarations and statement bodies.                           */
/* ------------------------------------------------------------------------- */

static void add_local(Sem *s, TcLocal local) {
    s->locals[s->nlocals++] = local;
}

static void build_locals(Sem *s, const TcParseFunc *func, const TcFuncSig *sig,
                         const TcParseStmt *body, size_t nbody) {
    size_t i;
    size_t nparams = func == NULL ? 0 : func->nparams;
    size_t cap;
    size_t nlabels = 0;
    size_t expected_locals = nparams;
    if (nbody == SIZE_MAX || nparams > SIZE_MAX - nbody - 1u) {
        s->an->impl = TC_IMPL_INTERNAL;
        longjmp(s->an->env, 1);
    }
    cap = nparams + nbody + 1u;
    if (cap > SIZE_MAX / sizeof(TcLocal)) {
        s->an->impl = TC_IMPL_INTERNAL;
        longjmp(s->an->env, 1);
    }
    s->locals = (TcLocal *)function_alloc(s, cap * sizeof(TcLocal));
    s->nlocals = 0;
    memset(&s->local_index, 0, sizeof(s->local_index));
    for (i = 0; i < nbody; i++) {
        if (body[i].kind == TC_STMT_VAR || body[i].kind == TC_STMT_CONST) {
            expected_locals++;
        }
    }
    if (expected_locals != 0u) {
        sem_index_status(
            s->an, tc_name_index_reserve(s->scratch,
                                         TC_PERF_INDEX_SEM_LOCAL,
                                         &s->local_index, expected_locals));
    }
    s->stmt_cap = nbody + 1u;
    if (s->stmt_cap > SIZE_MAX / sizeof(size_t)) {
        s->an->impl = TC_IMPL_INTERNAL;
        longjmp(s->an->env, 1);
    }
    s->stmt_to_local = (size_t *)function_alloc(
        s, s->stmt_cap * sizeof(size_t));
    for (i = 0; i < s->stmt_cap; i++) {
        s->stmt_to_local[i] = SIZE_MAX;
    }
    tc_perf_stats_index_alloc(TC_PERF_INDEX_SEM_LOCAL,
                              s->stmt_cap * sizeof(size_t));
    memset(&s->label_index, 0, sizeof(s->label_index));
    for (i = 0; i < nbody; i++) {
        if (body[i].kind == TC_STMT_LABEL) {
            nlabels++;
        }
    }
    s->labels = (const char **)function_alloc(
        s, (nlabels == 0 ? 1u : nlabels) * sizeof(const char *));
    s->label_spans = (TcSpan *)function_alloc(
        s, (nlabels == 0 ? 1u : nlabels) * sizeof(TcSpan));
    if (nlabels != 0u) {
        sem_index_status(
            s->an, tc_name_index_reserve(s->scratch, TC_PERF_INDEX_IR_LABEL,
                                         &s->label_index, nlabels));
    }
    s->nlabels = 0;
    for (i = 0; i < nbody; i++) {
        size_t first_index = 0;
        int found;
        if (body[i].kind != TC_STMT_LABEL) {
            continue;
        }
        found = tc_name_index_find_raw(
            &s->label_index, sem_label_key, s, nlabels,
            tc_parse_stmt_label_const(&body[i])->name, &first_index);
        sem_find_status(s->an, found);
        if (found) {
            sem_diag_related(s, TC_CE_DUPLICATE_LABEL,
                             tc_parse_stmt_label_const(&body[i])->name_span,
                             s->label_spans[first_index]);
        }
        s->labels[s->nlabels] = tc_parse_stmt_label_const(&body[i])->name;
        s->label_spans[s->nlabels] = tc_parse_stmt_label_const(&body[i])->name_span;
        sem_index_status(
            s->an, tc_name_index_insert(
                      s->scratch, TC_PERF_INDEX_IR_LABEL, &s->label_index,
                      sem_label_key, s, nlabels, s->nlabels));
        s->nlabels++;
    }
    if (func != NULL && sig != NULL) {
        for (i = 0; i < func->nparams; i++) {
            TcLocal local;
            size_t first_index;
            memset(&local, 0, sizeof(local));
            local.name = func->params[i].name;
            local.span = func->params[i].name_span;
            local.kind = TC_LOC_PARAM;
            local.type = sig->params[i].type;
            local.visible_from = -1;
            if (sem_local_index_find_raw(s, local.name, &first_index)) {
                sem_diag_related(s, TC_CE_DUPLICATE_PARAMETER,
                                 local.span, s->locals[first_index].span);
            }
            add_local(s, local);
            sem_local_index_insert(s, s->nlocals - 1u);
        }
    }
    for (i = 0; i < nbody; i++) {
        TcLocal local;
        const char *name = NULL;
        TcSpan span;
        TcLocalKind kind;
        size_t first_index;
        if (body[i].kind == TC_STMT_VAR) {
            name = tc_parse_stmt_var_const(&body[i])->name;
            span = tc_parse_stmt_var_const(&body[i])->name_span;
            kind = TC_LOC_VAR;
        } else if (body[i].kind == TC_STMT_CONST) {
            name = tc_parse_stmt_cnst_const(&body[i])->name;
            span = tc_parse_stmt_cnst_const(&body[i])->name_span;
            kind = TC_LOC_CONST;
        } else {
            continue;
        }
        if (sem_local_index_find_raw(s, name, &first_index)) {
            sem_diag_related(s, TC_CE_DUPLICATE_NAME, span,
                             s->locals[first_index].span);
        }
        memset(&local, 0, sizeof(local));
        local.name = name;
        local.span = span;
        local.kind = kind;
        local.type = NULL;
        local.visible_from = (int)i;
        add_local(s, local);
        s->stmt_to_local[i] = s->nlocals - 1u;
        sem_local_index_insert(s, s->nlocals - 1u);
    }
}

static TcLocal *local_slot(Sem *s, const char *name, int visible_from) {
    size_t index;
    tc_perf_stats_lookup_call(TC_PERF_LOCAL);
    tc_perf_stats_direct_access(TC_PERF_LOCAL);
    if (visible_from < 0 || (size_t)visible_from >= s->stmt_cap) {
        s->an->impl = TC_IMPL_INTERNAL;
        longjmp(s->an->env, 1);
    }
    index = s->stmt_to_local[(size_t)visible_from];
    if (index == SIZE_MAX || index >= s->nlocals ||
        strcmp(s->locals[index].name, name) != 0) {
        s->an->impl = TC_IMPL_INTERNAL;
        longjmp(s->an->env, 1);
    }
    return &s->locals[index];
}

/* ------------------------------------------------------------------------- */
/* Control-flow graph, reachability and definite initialization.            */
/*                                                                          */
/* Standard §5.7.1/§7.7: each program body and each function body is one     */
/* closed unit.  Nodes are source-level statements (instructions and        */
/* declarations); label declarations are block entries.  The DI sets are    */
/* the standard's maximum fixed point, initialized from U[n] for non-entry   */
/* reachable nodes and from the parameter set at the unit entry.            */
/* ------------------------------------------------------------------------- */

#define TC_DI_BLOCK_LOCALS 256u

static void bits_set(uint64_t *bits, size_t bit) {
    bits[bit >> 6] |= (uint64_t)1u << (bit & 63u);
}

static int bits_get(const uint64_t *bits, size_t bit) {
    return (int)((bits[bit >> 6] >> (bit & 63u)) & 1u);
}

static void bits_fill(uint64_t *bits, size_t words, uint64_t value) {
    size_t i;
    for (i = 0; i < words; i++) {
        bits[i] = value;
    }
}

static void bits_copy(uint64_t *dst, const uint64_t *src, size_t words) {
    memcpy(dst, src, words * sizeof(uint64_t));
}

static int bits_equal(const uint64_t *a, const uint64_t *b, size_t words) {
    return memcmp(a, b, words * sizeof(uint64_t)) == 0;
}

static int flow_bit_in_block(const TcFlow *flow, int bit) {
    return bit >= 0 && (size_t)bit >= flow->bit_base &&
           (size_t)bit - flow->bit_base < flow->block_bits;
}

static uint64_t di_pool_bytes(size_t nnodes, size_t nwords) {
    if (nnodes == SIZE_MAX) {
        return UINT64_MAX;
    }
    uint64_t nodes = (uint64_t)nnodes + 1u;
    uint64_t words = (uint64_t)nwords;
    uint64_t bytes;
    if (nodes > UINT64_MAX / 2u) {
        return UINT64_MAX;
    }
    bytes = 2u * nodes;
    if (words != 0u && bytes > UINT64_MAX / words) {
        return UINT64_MAX;
    }
    bytes *= words;
    if (bytes > UINT64_MAX / sizeof(uint64_t)) {
        return UINT64_MAX;
    }
    return bytes * sizeof(uint64_t);
}

static int flow_stmt_is_node(TcStmtKind kind) {
    return kind == TC_STMT_INSTR || kind == TC_STMT_VAR ||
           kind == TC_STMT_CONST || kind == TC_STMT_LABEL;
}

static int flow_label_arg(const TcParseArg *arg) {
    return arg->kind == TC_PARG_VALUE && arg->name == NULL &&
           tc_parse_arg_value_const(arg)->kind == TC_PVAL_NAME && tc_parse_arg_value_const(arg)->nfields == 0;
}

static uint32_t flow_label_target(const TcFlow *flow, const Sem *s,
                                  const TcParseArg *arg) {
    int label;
    if (!flow_label_arg(arg)) {
        return UINT32_MAX;
    }
    label = find_label_index(s, tc_parse_arg_value_const(arg)->base);
    if (label < 0) {
        return UINT32_MAX;
    }
    return flow->label_node[(size_t)label];
}

static uint32_t flow_next_node(const TcFlow *flow, size_t node) {
    return node + 1u < flow->nnodes ? (uint32_t)(node + 1u) : flow->end;
}

/* Duplicate switch targets denote one CFG edge (standard §7.7.1 item 3):
 * every listed target is an edge, but repeated labels add no new successor. */
static int flow_switch_seen(const TcFlow *flow, const Sem *s,
                            const TcParseInstr *instr, size_t upto) {
    uint32_t target = flow_label_target(flow, s, &instr->args[upto]);
    size_t i;
    if (target == UINT32_MAX) {
        return 0;
    }
    for (i = 1; i < upto; i++) {
        if (flow_label_target(flow, s, &instr->args[i]) == target) {
            return 1;
        }
    }
    return 0;
}

static size_t flow_succ_count(const TcFlow *flow, const Sem *s,
                              const TcParseStmt *body, size_t node) {
    const TcParseStmt *stmt = &body[flow->node_stmt[node]];
    size_t i;
    if (stmt->kind != TC_STMT_INSTR) {
        return 1;
    }
    switch (tc_parse_stmt_instr_const(stmt)->op) {
    case TC_BR: {
        uint32_t target;
        if (tc_parse_stmt_instr_const(stmt)->nargs < 1) {
            return s->cfg_incomplete ? 0u : 1u;
        }
        target = flow_label_target(flow, s, &tc_parse_stmt_instr_const(stmt)->args[0]);
        if (target != UINT32_MAX) {
            return 1;
        }
        /* Shape error: conservative fallthrough.  A missing target is an
         * unresolved edge, represented by no successor. */
        return s->cfg_incomplete ? 0u : 1u;
    }
    case TC_BR_IF: {
        uint32_t target = UINT32_MAX;
        if (tc_parse_stmt_instr_const(stmt)->nargs >= 2) {
            target = flow_label_target(flow, s, &tc_parse_stmt_instr_const(stmt)->args[1]);
        }
        return target == UINT32_MAX ? 1u : 2u;
    }
    case TC_SWITCH: {
        size_t count = 0;
        int invalid = 0;
        if (tc_parse_stmt_instr_const(stmt)->nargs < 2) {
            return s->cfg_incomplete ? 0u : 1u;
        }
        for (i = 1; i < tc_parse_stmt_instr_const(stmt)->nargs; i++) {
            if (flow_label_target(flow, s, &tc_parse_stmt_instr_const(stmt)->args[i]) ==
                UINT32_MAX) {
                invalid = 1;
            } else if (!flow_switch_seen(flow, s, tc_parse_stmt_instr_const(stmt), i)) {
                count++;
            }
        }
        if (count == 0 && !s->cfg_incomplete) {
            return 1; /* shape error: conservative fallthrough */
        }
        if (invalid && !s->cfg_incomplete) {
            count++; /* malformed target: conservative fallthrough */
        }
        return count;
    }
    case TC_RETURN:
    case TC_TRAP:
        return 0;
    default:
        return 1;
    }
}

static void flow_fill_succs(const TcFlow *flow, const Sem *s,
                            const TcParseStmt *body, size_t node) {
    const TcParseStmt *stmt = &body[flow->node_stmt[node]];
    TcFlowNode *n = &flow->nodes[node];
    size_t i;
    n->nsucc = 0;
    if (stmt->kind != TC_STMT_INSTR) {
        n->succs[n->nsucc++] = flow_next_node(flow, node);
        return;
    }
    switch (tc_parse_stmt_instr_const(stmt)->op) {
    case TC_BR: {
        uint32_t target = UINT32_MAX;
        if (tc_parse_stmt_instr_const(stmt)->nargs >= 1) {
            target = flow_label_target(flow, s, &tc_parse_stmt_instr_const(stmt)->args[0]);
        }
        if (target != UINT32_MAX) {
            n->succs[n->nsucc++] = target;
        } else if (!s->cfg_incomplete) {
            n->succs[n->nsucc++] = flow_next_node(flow, node);
        }
        return;
    }
    case TC_BR_IF: {
        uint32_t target = UINT32_MAX;
        if (tc_parse_stmt_instr_const(stmt)->nargs >= 2) {
            target = flow_label_target(flow, s, &tc_parse_stmt_instr_const(stmt)->args[1]);
        }
        if (target != UINT32_MAX) {
            n->succs[n->nsucc++] = target;
        }
        n->succs[n->nsucc++] = flow_next_node(flow, node);
        return;
    }
    case TC_SWITCH: {
        int invalid = 0;
        int any = 0;
        if (tc_parse_stmt_instr_const(stmt)->nargs < 2) {
            if (!s->cfg_incomplete) {
                n->succs[n->nsucc++] = flow_next_node(flow, node);
            }
            return;
        }
        for (i = 1; i < tc_parse_stmt_instr_const(stmt)->nargs; i++) {
            uint32_t target =
                flow_label_target(flow, s, &tc_parse_stmt_instr_const(stmt)->args[i]);
            if (target == UINT32_MAX) {
                invalid = 1;
            } else if (!flow_switch_seen(flow, s, tc_parse_stmt_instr_const(stmt), i)) {
                n->succs[n->nsucc++] = target;
                any = 1;
            }
        }
        if ((!any && !s->cfg_incomplete) ||
            (invalid && !s->cfg_incomplete)) {
            n->succs[n->nsucc++] = flow_next_node(flow, node);
        }
        return;
    }
    case TC_RETURN:
    case TC_TRAP:
        return;
    default:
        n->succs[n->nsucc++] = flow_next_node(flow, node);
        return;
    }
}

/* DI read: a var base (including a field path base) must be initialized on
 * every reachable path.  Parameters/consts and module statics do not carry a
 * DI bit (standard §5.7.1 U[n]). */
static void flow_check_value(Sem *s, const TcFlow *flow, size_t node,
                             const TcParseValue *value) {
    TcLocal *local;
    int bit;
    if (value->kind != TC_PVAL_NAME) {
        return;
    }
    if (strcmp(value->base, "Self") == 0) {
        return;
    }
    {
        TcMember *member = find_member(s->module, value->base);
        if (member != NULL && member->kind == TC_MEM_IMPORT) {
            return;
        }
    }
    local = lookup_local(s, value->base);
    if (local == NULL || local->kind != TC_LOC_VAR) {
        return;
    }
    bit = flow->local_bit[(size_t)(local - s->locals)];
    if (!flow_bit_in_block(flow, bit)) {
        return;
    }
    if (!bits_get(flow->nodes[node].in, (size_t)bit - flow->bit_base)) {
        sem_diag_flow(s, TC_CE_UNINITIALIZED, value->base_span);
    }
}

static void flow_check_target(Sem *s, const TcFlow *flow, size_t node,
                              const TcParseInstr *instr) {
    TcLocal *local;
    int bit;
    if (instr->dst_discard || instr->dst_base == NULL) {
        return;
    }
    if (strcmp(instr->dst_base, "Self") == 0) {
        return;
    }
    {
        TcMember *member = find_member(s->module, instr->dst_base);
        if (member != NULL && member->kind == TC_MEM_IMPORT) {
            return;
        }
    }
    local = lookup_local(s, instr->dst_base);
    if (local == NULL || local->kind != TC_LOC_VAR) {
        return;
    }
    bit = flow->local_bit[(size_t)(local - s->locals)];
    if (!flow_bit_in_block(flow, bit)) {
        return;
    }
    if (!bits_get(flow->nodes[node].in, (size_t)bit - flow->bit_base)) {
        s->flow_order = 0;
        sem_diag_flow(s, TC_CE_UNINITIALIZED, instr->dst_base_span);
    }
}

static void flow_check_reads(Sem *s, const TcFlow *flow, size_t node,
                             const TcParseInstr *instr) {
    size_t i;
    size_t first = 0;
    switch (instr->op) {
    case TC_ASM: {
        const TcParseAsm *body = instr->asm_body;
        if (body != NULL) {
            for (i = 0u; i < body->operand_count; i++) {
                const TcParseAsmOperand *operand = &body->operands[i];
                if (operand->value.kind == TC_PVAL_NAME) {
                    s->flow_order = (uint32_t)(i + 1u);
                    flow_check_value(s, flow, node, &operand->value);
                }
            }
        }
        return;
    }
    case TC_BR:
    case TC_ADDR:
        return;
    case TC_BR_IF:
    case TC_SWITCH:
        /* args[0] is the condition/selector; the remaining args are labels. */
        for (i = 0; i < instr->nargs && i < 1u; i++) {
            if (instr->args[i].kind == TC_PARG_VALUE) {
                s->flow_order = (uint32_t)(i + 1u);
                flow_check_value(s, flow, node, tc_parse_arg_value_const(&instr->args[i]));
            }
        }
        return;
    case TC_CALL:
    case TC_FUNCADDR:
        first = 1;
        break;
    default:
        break;
    }
    for (i = first; i < instr->nargs; i++) {
        if (instr->args[i].kind == TC_PARG_VALUE) {
            s->flow_order = (uint32_t)(i + 1u);
            flow_check_value(s, flow, node, tc_parse_arg_value_const(&instr->args[i]));
        }
    }
}

static void flow_mark_value(TcFlow *flow, Sem *s, const TcParseValue *value) {
    TcLocal *local;
    if (value->kind != TC_PVAL_NAME || strcmp(value->base, "Self") == 0) {
        return;
    }
    {
        TcMember *member = find_member(s->module, value->base);
        if (member != NULL && member->kind == TC_MEM_IMPORT) {
            return;
        }
    }
    local = lookup_local(s, value->base);
    if (local != NULL && local->kind == TC_LOC_VAR) {
        flow->local_bit[(size_t)(local - s->locals)] = 0;
    }
}

static void flow_mark_target(TcFlow *flow, Sem *s, const TcParseInstr *instr) {
    TcLocal *local;
    if (instr->dst_discard || instr->dst_base == NULL ||
        strcmp(instr->dst_base, "Self") == 0) {
        return;
    }
    {
        TcMember *member = find_member(s->module, instr->dst_base);
        if (member != NULL && member->kind == TC_MEM_IMPORT) {
            return;
        }
    }
    local = lookup_local(s, instr->dst_base);
    if (local != NULL && local->kind == TC_LOC_VAR) {
        flow->local_bit[(size_t)(local - s->locals)] = 0;
    }
}

static void flow_mark_reads(TcFlow *flow, Sem *s, const TcParseInstr *instr) {
    size_t i;
    size_t first = 0;
    switch (instr->op) {
    case TC_ASM: {
        const TcParseAsm *body = instr->asm_body;
        if (body != NULL) {
            for (i = 0u; i < body->operand_count; i++) {
                const TcParseAsmOperand *operand = &body->operands[i];
                if (operand->value.kind == TC_PVAL_NAME) {
                    flow_mark_value(flow, s, &operand->value);
                }
            }
        }
        return;
    }
    case TC_BR:
        return;
    case TC_ADDR:
        if (instr->nargs >= 2u && instr->args[1].kind == TC_PARG_VALUE) {
            flow_mark_value(flow, s, tc_parse_arg_value_const(&instr->args[1]));
        }
        return;
    case TC_BR_IF:
    case TC_SWITCH:
        if (instr->nargs >= 1u && instr->args[0].kind == TC_PARG_VALUE) {
            flow_mark_value(flow, s, tc_parse_arg_value_const(&instr->args[0]));
        }
        return;
    case TC_CALL:
    case TC_FUNCADDR:
        first = 1;
        break;
    default:
        break;
    }
    for (i = first; i < instr->nargs; i++) {
        if (instr->args[i].kind == TC_PARG_VALUE) {
            flow_mark_value(flow, s, tc_parse_arg_value_const(&instr->args[i]));
        }
    }
}

static int flow_is_linear(const TcFlow *flow, const TcParseStmt *body) {
    size_t node;
    for (node = 0; node < flow->nnodes; node++) {
        const TcParseStmt *stmt = &body[flow->node_stmt[node]];
        if (!flow->reachable[node]) {
            continue;
        }
        if (stmt->kind == TC_STMT_INSTR) {
            TcOpcode op = tc_parse_stmt_instr_const(stmt)->op;
            if (op == TC_BR || op == TC_BR_IF || op == TC_SWITCH) {
                return 0;
            }
        }
        if (flow->nodes[node].nsucc > 1u || flow->nodes[node].npred > 1u) {
            return 0;
        }
    }
    return 1;
}

static void flow_report_missing_return(Sem *s) {
    TcSpan related;
    if (s->func == NULL || s->ret == NULL || type_is_void(s->ret)) {
        return;
    }
    related = s->func->end_span;
    sem_diag(s, TC_CE_MISSING_RETURN, s->func->ret.span, &related,
             TC_DIAG_ORIGIN_CONSTRUCT, TC_DIAG_SITE_NONE,
             TC_DIAG_PHASE_NONE, 0);
}

static void check_unit_flow(Sem *s, const TcParseStmt *body, size_t nbody) {
    TcFlow flow;
    size_t i;
    size_t nnodes = 0;
    size_t total_succs = 0;
    size_t *fill;
    uint32_t *succ_pool;
    uint32_t *pred_pool;
    uint32_t *queue;
    size_t top;
    size_t nbits = 0;
    int linear;
    size_t block_words;
    uint64_t pool_bytes;
    uint64_t *scratch_in;
    uint64_t *scratch_out;

    memset(&flow, 0, sizeof(flow));
    for (i = 0; i < nbody; i++) {
        if (flow_stmt_is_node(body[i].kind)) {
            nnodes++;
        }
    }
    if (nnodes == 0) {
        /* Empty (or only lexical-marker) body: no entry node.  A non-void
         * function has no path that returns (standard §7.7.3). */
        if (s->func != NULL && s->ret != NULL && !type_is_void(s->ret)) {
            flow_report_missing_return(s);
        }
        return;
    }
    flow.nnodes = nnodes;
    flow.end = (uint32_t)nnodes;
    flow.nodes = (TcFlowNode *)function_alloc(
        s, (nnodes + 1u) * sizeof(TcFlowNode));
    flow.node_stmt = (size_t *)function_alloc(s, nnodes * sizeof(size_t));
    flow.stmt_node = (size_t *)function_alloc(
        s, (nbody == 0 ? 1u : nbody) * sizeof(size_t));
    flow.label_node = (uint32_t *)function_alloc(
        s, (s->nlabels == 0 ? 1u : s->nlabels) * sizeof(uint32_t));
    for (i = 0; i < nbody; i++) {
        flow.stmt_node[i] = SIZE_MAX;
    }
    for (i = 0; i < s->nlabels; i++) {
        flow.label_node[i] = UINT32_MAX;
    }
    {
        size_t node = 0;
        for (i = 0; i < nbody; i++) {
            if (!flow_stmt_is_node(body[i].kind)) {
                continue;
            }
            flow.node_stmt[node] = i;
            flow.stmt_node[i] = node;
            if (body[i].kind == TC_STMT_LABEL) {
                int label = find_label_index(s, tc_parse_stmt_label_const(&body[i])->name);
                if (label >= 0 && flow.label_node[(size_t)label] ==
                                      UINT32_MAX) {
                    flow.label_node[(size_t)label] = (uint32_t)node;
                }
            }
            node++;
        }
    }
    for (i = 0; i < nnodes; i++) {
        total_succs += flow_succ_count(&flow, s, body, i);
    }
    succ_pool = (uint32_t *)function_alloc(
        s, (total_succs == 0 ? 1u : total_succs) * sizeof(uint32_t));
    {
        size_t offset = 0;
        for (i = 0; i < nnodes; i++) {
            flow.nodes[i].succs = succ_pool + offset;
            flow_fill_succs(&flow, s, body, i);
            offset += flow.nodes[i].nsucc;
        }
    }
    for (i = 0; i < nnodes; i++) {
        size_t k;
        for (k = 0; k < flow.nodes[i].nsucc; k++) {
            flow.nodes[flow.nodes[i].succs[k]].npred++;
        }
    }
    pred_pool = (uint32_t *)function_alloc(
        s, (total_succs == 0 ? 1u : total_succs) * sizeof(uint32_t));
    fill = (size_t *)function_alloc(s, (nnodes + 1u) * sizeof(size_t));
    for (i = 0; i <= nnodes; i++) {
        fill[i] = 0;
    }
    /* Assign predecessor slices after the total counts are known. */
    {
        size_t offset = 0;
        for (i = 0; i <= nnodes; i++) {
            flow.nodes[i].preds = pred_pool + offset;
            offset += flow.nodes[i].npred;
        }
    }
    for (i = 0; i < nnodes; i++) {
        size_t k;
        for (k = 0; k < flow.nodes[i].nsucc; k++) {
            uint32_t target = flow.nodes[i].succs[k];
            flow.nodes[target].preds[fill[target]++] = (uint32_t)i;
        }
    }

    flow.reachable = (uint8_t *)function_alloc(s, nnodes + 1u);
    queue = (uint32_t *)function_alloc(s, (nnodes + 1u) * sizeof(uint32_t));
    top = 0;
    flow.reachable[0] = 1;
    queue[top++] = 0;
    while (top > 0) {
        uint32_t node = queue[--top];
        size_t k;
        for (k = 0; k < flow.nodes[node].nsucc; k++) {
            uint32_t target = flow.nodes[node].succs[k];
            if (!flow.reachable[target]) {
                flow.reachable[target] = 1;
                queue[top++] = target;
            }
        }
    }

    flow.local_bit = (int *)function_alloc(
        s, (s->nlocals == 0 ? 1u : s->nlocals) * sizeof(int));
    flow.stmt_bit = (int *)function_alloc(
        s, (nbody == 0 ? 1u : nbody) * sizeof(int));
    for (i = 0; i < s->nlocals; i++) {
        flow.local_bit[i] = -1;
    }
    for (i = 0; i < nbody; i++) {
        flow.stmt_bit[i] = -1;
    }
    for (i = 0; i < nbody; i++) {
        size_t node = flow.stmt_node[i];
        if (node == SIZE_MAX || !flow.reachable[node]) {
            continue;
        }
        if (body[i].kind == TC_STMT_INSTR) {
            const TcParseInstr *instr = tc_parse_stmt_instr_const(&body[i]);
            flow_mark_target(&flow, s, instr);
            flow_mark_reads(&flow, s, instr);
        } else if (body[i].kind == TC_STMT_VAR) {
            flow_mark_reads(&flow, s, &tc_parse_stmt_var_const(&body[i])->init);
        }
    }
    for (i = 0; i < s->nlocals; i++) {
        if (s->locals[i].kind != TC_LOC_VAR || flow.local_bit[i] < 0) {
            continue;
        }
        if (nbits > (size_t)INT_MAX) {
            s->an->impl = TC_IMPL_INTERNAL;
            longjmp(s->an->env, 1);
        }
        flow.local_bit[i] = (int)nbits++;
        if (s->locals[i].visible_from >= 0 &&
            s->locals[i].visible_from < (int)nbody &&
            flow.stmt_bit[s->locals[i].visible_from] < 0) {
            flow.stmt_bit[s->locals[i].visible_from] = (int)(nbits - 1u);
        }
    }
    flow.nbits = nbits;
    flow.nwords = (nbits + 63u) / 64u;
    if (flow.nwords == 0) {
        flow.nwords = 1;
    }
    linear = flow_is_linear(&flow, body);
    block_words = linear ? flow.nwords
                         : (nbits < TC_DI_BLOCK_LOCALS
                                ? nbits
                                : TC_DI_BLOCK_LOCALS);
    block_words = (block_words + 63u) / 64u;
    if (block_words == 0) {
        block_words = 1;
    }
    pool_bytes = nbits == 0
                     ? 0u
                     : (linear ? (uint64_t)flow.nwords * sizeof(uint64_t)
                               : di_pool_bytes(nnodes, block_words));
    if (pool_bytes == UINT64_MAX || pool_bytes > SIZE_MAX) {
        s->an->impl = TC_IMPL_INTERNAL;
        longjmp(s->an->env, 1);
    }
#ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_di(nbits,
                    nbits == 0 ? 0u : (linear ? 1u : (nbits + TC_DI_BLOCK_LOCALS - 1u) /
                                                       TC_DI_BLOCK_LOCALS),
                    pool_bytes, linear);
#endif
    if (nbits == 0) {
        if (s->func != NULL && s->ret != NULL && !type_is_void(s->ret) &&
            flow.reachable[flow.end]) {
            flow_report_missing_return(s);
        }
        return;
    }
    if (linear) {
        uint64_t *state = (uint64_t *)function_alloc(
            s, (size_t)pool_bytes);
        flow.bit_base = 0;
        flow.block_bits = nbits;
        bits_fill(state, flow.nwords, 0);
        for (i = 0; i < nnodes; i++) {
            size_t si = flow.node_stmt[i];
            if (!flow.reachable[i]) {
                continue;
            }
            flow.nodes[i].in = state;
            s->stmt_index = (int)si;
            s->flow_node = i;
            s->flow_order = 0;
            s->flow_ordered = 1;
            if (body[si].kind == TC_STMT_INSTR) {
                flow_check_target(s, &flow, i, tc_parse_stmt_instr_const(&body[si]));
                flow_check_reads(s, &flow, i, tc_parse_stmt_instr_const(&body[si]));
            } else if (body[si].kind == TC_STMT_VAR) {
                flow_check_reads(s, &flow, i, &tc_parse_stmt_var_const(&body[si])->init);
            }
            if (body[si].kind == TC_STMT_VAR) {
                int bit = flow.stmt_bit[si];
                if (bit >= 0) {
                    bits_set(state, (size_t)bit);
                }
            }
        }
        s->flow_ordered = 0;
    } else {
        uint64_t *in_pool = (uint64_t *)function_alloc(s, (size_t)(pool_bytes / 2u));
        uint64_t *out_pool = (uint64_t *)function_alloc(s, (size_t)(pool_bytes / 2u));
        size_t start;
        scratch_in = (uint64_t *)function_alloc(
            s, block_words * sizeof(uint64_t));
        scratch_out = (uint64_t *)function_alloc(
            s, block_words * sizeof(uint64_t));
        for (start = 0; start < nbits; start += TC_DI_BLOCK_LOCALS) {
            size_t block_bits = nbits - start;
            size_t words;
            if (block_bits > TC_DI_BLOCK_LOCALS) {
                block_bits = TC_DI_BLOCK_LOCALS;
            }
            words = (block_bits + 63u) / 64u;
            flow.bit_base = start;
            flow.block_bits = block_bits;
            for (i = 0; i <= nnodes; i++) {
                flow.nodes[i].in = in_pool + i * block_words;
                flow.nodes[i].out = out_pool + i * block_words;
                bits_fill(flow.nodes[i].in, words, 0);
                bits_fill(flow.nodes[i].out, words, 0);
            }
            for (i = 0; i < nnodes; i++) {
                if (!flow.reachable[i]) {
                    continue;
                }
                if (i != 0) {
                    bits_fill(flow.nodes[i].in, words, ~(uint64_t)0);
                }
                bits_fill(flow.nodes[i].out, words, ~(uint64_t)0);
            }
            for (;;) {
                int changed = 0;
                for (i = 0; i < nnodes; i++) {
                    size_t k;
                    if (!flow.reachable[i]) {
                        continue;
                    }
                    if (i == 0) {
                        bits_fill(scratch_in, words, 0);
                    } else {
                        bits_fill(scratch_in, words, ~(uint64_t)0);
                        for (k = 0; k < flow.nodes[i].npred; k++) {
                            uint32_t pred = flow.nodes[i].preds[k];
                            size_t w;
                            if (!flow.reachable[pred]) {
                                continue;
                            }
                            for (w = 0; w < words; w++) {
                                scratch_in[w] &= flow.nodes[pred].out[w];
                            }
                        }
                    }
                    bits_copy(scratch_out, scratch_in, words);
                    if (body[flow.node_stmt[i]].kind == TC_STMT_VAR) {
                        int bit = flow.stmt_bit[flow.node_stmt[i]];
                        if (flow_bit_in_block(&flow, bit)) {
                            bits_set(scratch_out, (size_t)bit - flow.bit_base);
                        }
                    }
                    if (!bits_equal(flow.nodes[i].in, scratch_in, words) ||
                        !bits_equal(flow.nodes[i].out, scratch_out, words)) {
                        bits_copy(flow.nodes[i].in, scratch_in, words);
                        bits_copy(flow.nodes[i].out, scratch_out, words);
                        changed = 1;
                    }
                }
                if (!changed) {
                    break;
                }
            }
            for (i = 0; i < nnodes; i++) {
                size_t si = flow.node_stmt[i];
                if (!flow.reachable[i]) {
                    continue;
                }
                s->stmt_index = (int)si;
                s->flow_node = i;
                s->flow_order = 0;
                s->flow_ordered = 1;
                if (body[si].kind == TC_STMT_INSTR) {
                    flow_check_target(s, &flow, i, tc_parse_stmt_instr_const(&body[si]));
                    flow_check_reads(s, &flow, i, tc_parse_stmt_instr_const(&body[si]));
                } else if (body[si].kind == TC_STMT_VAR) {
                    flow_check_reads(s, &flow, i, &tc_parse_stmt_var_const(&body[si])->init);
                }
            }
            s->flow_ordered = 0;
        }
    }
    if (s->func != NULL && s->ret != NULL && !type_is_void(s->ret) &&
        flow.reachable[flow.end]) {
        flow_report_missing_return(s);
    }
}

static void check_body(Sem *s, const TcParseFunc *func, const TcFuncSig *sig,
                       const TcParseStmt *body, size_t nbody) {
    size_t i;
    tc_arena_destroy(&s->an->function_scratch);
    tc_arena_init_compact(&s->an->function_scratch, s->an->alloc);
    s->scratch = &s->an->function_scratch;
    build_locals(s, func, sig, body, nbody);
    for (i = 0; i < nbody; i++) {
        s->stmt_index = (int)i;
        s->module_const_init = 0;
        s->skip_safety = body[i].kind == TC_STMT_CONST;
        s->unsafe_context = s->fn_unsafe || s->fast ||
                            body[i].unsafe_depth > 0;
        switch (body[i].kind) {
        case TC_STMT_INSTR:
            check_instr(s, tc_parse_stmt_instr_const(&body[i]), NULL, 0);
            break;
        case TC_STMT_VAR: {
            const TcType *declared =
                resolve_value_type(s, &tc_parse_stmt_var_const(&body[i])->type, 0);
            TcLocal *slot = local_slot(s, tc_parse_stmt_var_const(&body[i])->name, (int)i);
            if (slot != NULL) {
                slot->type = declared;
            }
            if (declared != NULL) {
                s->declaring_name = tc_parse_stmt_var_const(&body[i])->name;
                check_instr(s, &tc_parse_stmt_var_const(&body[i])->init, declared, 1);
                s->declaring_name = NULL;
            }
            break;
        }
        case TC_STMT_CONST: {
            const TcType *declared =
                resolve_value_type(s, &tc_parse_stmt_cnst_const(&body[i])->type, 0);
            TcLocal *slot = local_slot(s, tc_parse_stmt_cnst_const(&body[i])->name, (int)i);
            if (slot != NULL) {
                slot->type = declared;
            }
            if (declared != NULL) {
                s->declaring_name = tc_parse_stmt_cnst_const(&body[i])->name;
                check_const_init(s, &tc_parse_stmt_cnst_const(&body[i])->init, declared);
                s->declaring_name = NULL;
            }
            break;
        }
        case TC_STMT_UNSAFE_BEGIN:
            /* @safe forbids every unsafe block, including an empty one; this
             * violation outranks UNSAFE_* and FAST_CALL (standard §9.3/§9.8). */
            if (s->fn_safe) {
                sem_diag_flow(s, TC_CE_SAFE_VIOLATION, body[i].span);
            }
            break;
        case TC_STMT_LABEL:
        case TC_STMT_UNSAFE_END:
            break;
        }
    }
    s->skip_safety = 0;
    s->unsafe_context = 0;
    check_unit_flow(s, body, nbody);
    s->scratch = NULL;
    s->locals = NULL;
    memset(&s->local_index, 0, sizeof(s->local_index));
    s->stmt_to_local = NULL;
    s->stmt_cap = 0;
    s->labels = NULL;
    s->label_spans = NULL;
    memset(&s->label_index, 0, sizeof(s->label_index));
    s->nlocals = 0;
    s->nlabels = 0;
 #ifdef TC_FRONTEND_MEMORY_STATS
    tc_mem_stats_lifecycle_release(TC_MEM_LIFECYCLE_FUNCTION_SCRATCH,
                                   s->an->function_scratch.total);
 #endif
    tc_arena_destroy(&s->an->function_scratch);
}

static TcMember *value_member_at(TcModuleSem *module, size_t decl_index) {
    size_t index;
    TcMember *member;
    tc_perf_stats_lookup_call(TC_PERF_MEMBER);
    if (decl_index >= module->info->parse->nconsts) {
        module->analysis->impl = TC_IMPL_INTERNAL;
        longjmp(module->analysis->env, 1);
    }
    tc_perf_stats_direct_access(TC_PERF_MEMBER);
    index = module->decl_to_member[decl_index];
    if (index == SIZE_MAX) {
        return NULL;
    }
    if (index >= module->nmembers) {
        module->analysis->impl = TC_IMPL_INTERNAL;
        longjmp(module->analysis->env, 1);
    }
    member = &module->members[index];
    if ((member->kind != TC_MEM_CONST && member->kind != TC_MEM_STATIC) ||
        member->decl_index != decl_index) {
        module->analysis->impl = TC_IMPL_INTERNAL;
        longjmp(module->analysis->env, 1);
    }
    return member;
}

static void check_module_values(Sem *s) {
    TcParseModule *parse = s->module->info->parse;
    size_t i;
    for (i = 0; i < parse->nconsts; i++) {
        TcMember *m = value_member_at(s->module, i);
        if (m == NULL || tc_member_type(m) == NULL) {
            continue;
        }
        s->module_const_init = 1;
        s->skip_safety = 1;
        s->const_decl_index = i;
        s->public_position = m->is_public;
        s->stmt_index = 0;
        s->declaring_name = m->name;
        check_const_init(s, &parse->consts[i].init, tc_member_type(m));
        s->declaring_name = NULL;
    }
}

void check_all_units(TcAnalysis *an) {
    size_t mi;
    an->next_diag_unit = 0u;
    for (mi = 0; mi < an->nmodules; mi++) {
        TcModuleSem *module = &an->modules[mi];
        TcParseModule *parse = module->info->parse;
        Sem s;
        size_t i;
        memset(&s, 0, sizeof(s));
        s.an = an;
        s.module_index = (uint32_t)mi;
        s.module = module;
        s.is_program = parse->is_program;
        s.ret = NULL;
        check_module_values(&s);
        if (parse->is_program) {
            memset(&s, 0, sizeof(s));
            s.an = an;
            s.module_index = (uint32_t)mi;
            s.module = module;
            s.is_program = 1;
            s.func = NULL;
            s.ret = NULL;
            if (an->next_diag_unit == UINT32_MAX) {
                an->impl = TC_IMPL_INTERNAL;
                longjmp(an->env, 1);
            }
            s.diag_unit = an->next_diag_unit++;
            check_body(&s, NULL, NULL, parse->body, parse->nbody);
        } else {
            for (i = 0; i < module->nmembers; i++) {
                TcMember *m = &module->members[i];
                Sem fs;
                if (m->kind != TC_MEM_FUNC) {
                    continue;
                }
                memset(&fs, 0, sizeof(fs));
                fs.an = an;
                fs.module_index = (uint32_t)mi;
                fs.module = module;
                fs.func = tc_member_func(m);
                fs.ret = m->sig.ret;
                /* A public signature is a public position; the body is not.
                 * PRIVATE_TYPE applies to public signatures, public struct
                 * fields and public const/static declarations/initializers
                 * (standard §4.6). */
                fs.public_position = 0;
                parse_func_effects(tc_member_func(m), &fs.fn_unsafe, &fs.fast,
                                   &fs.fn_safe);
                if (an->next_diag_unit == UINT32_MAX) {
                    an->impl = TC_IMPL_INTERNAL;
                    longjmp(an->env, 1);
                }
                fs.diag_unit = an->next_diag_unit++;
                check_body(&fs, tc_member_func(m), &m->sig, tc_member_func(m)->body,
                           tc_member_func(m)->nbody);
            }
        }
    }
}
