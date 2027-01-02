/* TC 0.0.46 IR finalization support module: irgen_instr.c. */
#include "frontend/irgen_internal.h"

#include <limits.h>
#include <stdlib.h>
#include <string.h>

#include "base/checked.h"
#include "frontend/ct.h"
#include "frontend/mem_stats.h"
#include "frontend/name_hash.h"
#include "frontend/name_index.h"
#include "frontend/perf_stats.h"
#include "ir/intrinsic.h"
#include "runtime/trap.h"


static int lower_instr(UnitBuild *u, const TcParseInstr *instr,
                       const TcOperand *implicit_dst) {
    TcInstr out;
    TcArg *args = NULL;
    size_t nargs = 0;
    TcOperand dst;
    const TcType *type = NULL;
    TcOpcode op = instr->op;
    memset(&out, 0, sizeof(out));
    out.op = op;
    out.mode = instr->mode;
    out.span = instr->span;
    if (op == TC_ASM) {
        if (!lower_asm(u, instr, implicit_dst, &out)) {
            return 0;
        }
        append_instr(u, u->cur, &out);
        return 1;
    }
    if (implicit_dst != NULL) {
        dst = *implicit_dst;
    } else if (!tc_opcode_has_result(op)) {
        dst.kind = TC_OP_DISCARD;
    } else if (!lower_target(u, instr, &dst)) {
        return 0;
    }
    switch (op) {
    case TC_ADD:
    case TC_SUB:
    case TC_MUL:
    case TC_DIV:
    case TC_MOD:
    case TC_SHL:
    case TC_SHR:
    case TC_AND:
    case TC_OR:
    case TC_XOR:
    case TC_EQ:
    case TC_NE:
    case TC_LT:
    case TC_LE:
    case TC_GT:
    case TC_GE:
    case TC_CAST:
    case TC_TRUNC:
    case TC_BITCAST:
    case TC_LOAD:
    case TC_STORE:
    case TC_MEMMOVE:
    case TC_ADDR:
    case TC_PTRADD:
    case TC_PTRSUB:
    case TC_PTRDIFF:
    case TC_PTREQ:
    case TC_PTRNE:
    case TC_PTRLT:
    case TC_PTRLE:
    case TC_PTRGT:
    case TC_PTRGE:
    case TC_SIZEOF:
    case TC_FUNCEQ:
    case TC_FUNCNE:
    case TC_MAKE:
    case TC_COPY:
    case TC_READ:
    case TC_WRITE:
    case TC_WRITELN:
        type = tc_sem_resolve_type_arg(u->an, u->module,
                                       &instr->args[0]);
        if (type == NULL) {
            return 0;
        }
        break;
    default:
        break;
    }
    out.type = type;
    if (op == TC_READ || op == TC_WRITE || op == TC_WRITELN ||
        op == TC_TRAP) {
        if (!lower_runtime_intrinsic(u, instr, type, &dst, &out)) {
            return 0;
        }
        append_instr(u, u->cur, &out);
        if (tc_instr_is_terminator(&out)) {
            u->terminated = 1;
        }
        return 1;
    }
    switch (op) {
    case TC_ADD:
    case TC_SUB:
    case TC_MUL:
    case TC_DIV:
    case TC_MOD:
    case TC_SHL:
    case TC_SHR:
    case TC_AND:
    case TC_OR:
    case TC_XOR:
    case TC_EQ:
    case TC_NE:
    case TC_LT:
    case TC_LE:
    case TC_GT:
    case TC_GE:
        nargs = 2;
        args = (TcArg *)ir_alloc(u->an, nargs * sizeof(TcArg));
        memset(args, 0, nargs * sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), type, &args[0].value) ||
            !lower_operand(u, tc_parse_arg_value_const(&instr->args[2]), type, &args[1].value)) {
            return 0;
        }
        break;
    case TC_NEG:
    case TC_ABS:
    case TC_NOT:
        type = tc_sem_resolve_type_arg(u->an, u->module, &instr->args[0]);
        out.type = type;
        nargs = 1;
        args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
        memset(args, 0, sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), type, &args[0].value)) {
            return 0;
        }
        break;
    case TC_CAST:
    case TC_TRUNC:
    case TC_BITCAST:
        nargs = 1;
        args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
        memset(args, 0, sizeof(TcArg));
        if (!lower_source_operand(u, instr, type, &args[0].value)) {
            return 0;
        }
        break;
    case TC_COPY:
        nargs = 1;
        args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
        memset(args, 0, sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), type, &args[0].value)) {
            return 0;
        }
        break;
    case TC_LOAD:
        nargs = 1;
        args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
        memset(args, 0, sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]),
                           tc_type_ptr_find(u->an->types, type),
                           &args[0].value)) {
            return 0;
        }
        break;
    case TC_READ:
        nargs = 0;
        break;
    case TC_STORE:
    case TC_WRITE:
    case TC_WRITELN:
        nargs = op == TC_STORE ? 2u : 1u;
        args = (TcArg *)ir_alloc(u->an, nargs * sizeof(TcArg));
        memset(args, 0, nargs * sizeof(TcArg));
        if (op == TC_STORE) {
            if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]),
                               tc_type_ptr_find(u->an->types, type),
                               &args[0].value) ||
                !lower_operand(u, tc_parse_arg_value_const(&instr->args[2]), type,
                               &args[1].value)) {
                return 0;
            }
        } else if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), type,
                                  &args[0].value)) {
            return 0;
        }
        break;
    case TC_MEMMOVE: {
        const TcType *pointer = tc_type_ptr_find(u->an->types, type);
        const TcType *usize = tc_type_scalar(u->an->types, TC_TY_USIZE);
        nargs = 3;
        args = (TcArg *)ir_alloc(u->an, nargs * sizeof(TcArg));
        memset(args, 0, nargs * sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), pointer,
                           &args[0].value) ||
            !lower_operand(u, tc_parse_arg_value_const(&instr->args[2]), pointer,
                           &args[1].value) ||
            !lower_operand(u, tc_parse_arg_value_const(&instr->args[3]), usize,
                           &args[2].value)) {
            return 0;
        }
        break;
    }
    case TC_ADDR:
        nargs = 1;
        args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
        memset(args, 0, sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), type, &args[0].value)) {
            return 0;
        }
        break;
    case TC_PTRADD:
    case TC_PTRSUB: {
        const TcType *pointer = tc_type_ptr_find(u->an->types, type);
        const TcType *usize = tc_type_scalar(u->an->types, TC_TY_USIZE);
        nargs = 2;
        args = (TcArg *)ir_alloc(u->an, nargs * sizeof(TcArg));
        memset(args, 0, nargs * sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), pointer,
                           &args[0].value) ||
            !lower_operand(u, tc_parse_arg_value_const(&instr->args[2]), usize,
                           &args[1].value)) {
            return 0;
        }
        break;
    }
    case TC_PTRDIFF: {
        const TcType *pointer = tc_type_ptr_find(u->an->types, type);
        nargs = 2;
        args = (TcArg *)ir_alloc(u->an, nargs * sizeof(TcArg));
        memset(args, 0, nargs * sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), pointer,
                           &args[0].value) ||
            !lower_operand(u, tc_parse_arg_value_const(&instr->args[2]), pointer,
                           &args[1].value)) {
            return 0;
        }
        break;
    }
    case TC_PTREQ:
    case TC_PTRNE:
    case TC_PTRLT:
    case TC_PTRLE:
    case TC_PTRGT:
    case TC_PTRGE: {
        const TcType *pointer = tc_type_ptr_find(u->an->types, type);
        nargs = 2;
        args = (TcArg *)ir_alloc(u->an, nargs * sizeof(TcArg));
        memset(args, 0, nargs * sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), pointer,
                           &args[0].value) ||
            !lower_operand(u, tc_parse_arg_value_const(&instr->args[2]), pointer,
                           &args[1].value)) {
            return 0;
        }
        break;
    }
    case TC_SIZEOF:
        nargs = 0;
        break;
    case TC_FUNCADDR: {
        TcOperand func;
        if (!lower_function_operand(u, tc_parse_arg_value_const(&instr->args[0]), &func)) {
            return 0;
        }
        out.type = fnptr_type_of(u, func.func);
        nargs = 1;
        args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
        memset(args, 0, sizeof(TcArg));
        args[0].value = func;
        break;
    }
    case TC_CALL: {
        TcOperand func;
        const TcFunc *callee;
        size_t i;
        if (!lower_function_operand(u, tc_parse_arg_value_const(&instr->args[0]), &func)) {
            return 0;
        }
        callee = &u->ir->funcs[func.func];
        nargs = instr->nargs;
        args = (TcArg *)ir_alloc(
            u->an, (nargs == 0 ? 1u : nargs) * sizeof(TcArg));
        memset(args, 0, (nargs == 0 ? 1u : nargs) * sizeof(TcArg));
        args[0].value = func;
        for (i = 1; i < instr->nargs; i++) {
            if (i - 1u >= callee->sig.nparams) {
                return 0;
            }
            args[i].name = instr->args[i].name;
            if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[i]),
                               callee->sig.params[i - 1u].type,
                               &args[i].value)) {
                return 0;
            }
        }
        break;
    }
    case TC_CALL_INDIRECT: {
        const TcType *signature = NULL;
        size_t i;
        nargs = instr->nargs;
        args = (TcArg *)ir_alloc(
            u->an, (nargs == 0 ? 1u : nargs) * sizeof(TcArg));
        memset(args, 0, (nargs == 0 ? 1u : nargs) * sizeof(TcArg));
        if (instr->nargs == 0 ||
            !lower_value_type(u, tc_parse_arg_value_const(&instr->args[0]), &signature) ||
            signature->tag != TC_TY_FNPTR) {
            return 0;
        }
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[0]), signature,
                           &args[0].value)) {
            return 0;
        }
        for (i = 1; i < instr->nargs; i++) {
            if (i - 1u >= signature->fnptr.n) {
                return 0;
            }
            args[i].name = instr->args[i].name;
            if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[i]),
                               signature->fnptr.params[i - 1u],
                               &args[i].value)) {
                return 0;
            }
        }
        break;
    }
    case TC_FUNCEQ:
    case TC_FUNCNE:
        nargs = 2;
        args = (TcArg *)ir_alloc(u->an, nargs * sizeof(TcArg));
        memset(args, 0, nargs * sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[1]), type,
                           &args[0].value) ||
            !lower_operand(u, tc_parse_arg_value_const(&instr->args[2]), type,
                           &args[1].value)) {
            return 0;
        }
        break;
    case TC_MAKE: {
        TcStructDef *def = tc_sem_struct_for_type(u->an, type);
        size_t i;
        if (def == NULL || instr->nargs - 1u != def->nfields) {
            return 0;
        }
        nargs = def->nfields;
        args = (TcArg *)ir_alloc(
            u->an, (nargs == 0 ? 1u : nargs) * sizeof(TcArg));
        memset(args, 0, (nargs == 0 ? 1u : nargs) * sizeof(TcArg));
        if (instr->args[1].name != NULL) {
            for (i = 1; i < instr->nargs; i++) {
                const TcField *field =
                    tc_sem_find_field(u->an, def, instr->args[i].name);
                size_t index;
                if (field == NULL) {
                    return 0;
                }
                index = (size_t)(field - def->fields);
                args[index].name = instr->args[i].name;
                if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[i]), field->type,
                                   &args[index].value)) {
                    return 0;
                }
            }
        } else {
            for (i = 0; i < def->nfields; i++) {
                if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[i + 1u]),
                                   def->fields[i].type,
                                   &args[i].value)) {
                    return 0;
                }
            }
        }
        break;
    }
    case TC_BR:
        nargs = 1;
        args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
        memset(args, 0, sizeof(TcArg));
        if (!lower_label_operand(u, tc_parse_arg_value_const(&instr->args[0]), &args[0].value)) {
            return 0;
        }
        break;
    case TC_BR_IF: {
        const TcType *boolean = tc_type_scalar(u->an->types, TC_TY_BOOL);
        nargs = 2;
        args = (TcArg *)ir_alloc(u->an, nargs * sizeof(TcArg));
        memset(args, 0, nargs * sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[0]), boolean,
                           &args[0].value) ||
            !lower_label_operand(u, tc_parse_arg_value_const(&instr->args[1]), &args[1].value)) {
            return 0;
        }
        break;
    }
    case TC_SWITCH: {
        size_t i;
        uint32_t *targets = (uint32_t *)ir_alloc(
            u->an, (instr->ntargets == 0 ? 1u : instr->ntargets) *
                        sizeof(uint32_t));
        const TcType *selector = NULL;
        if (instr->nargs < 2 || instr->ntargets != instr->nargs - 1u) {
            return 0;
        }
        if (tc_parse_arg_value_const(&instr->args[0])->kind == TC_PVAL_NAME) {
            if (!lower_value_type(u, tc_parse_arg_value_const(&instr->args[0]), &selector)) {
                return 0;
            }
        } else if (tc_parse_arg_value_const(&instr->args[0])->kind == TC_PVAL_INT) {
            selector = tc_type_scalar(
                u->an->types, tc_parse_arg_value_const(&instr->args[0])->int_unsigned_suffix
                                  ? TC_TY_U64
                                  : TC_TY_I64);
        } else {
            return 0;
        }
        for (i = 0; i < instr->ntargets; i++) {
            TcOperand label;
            if (!lower_label_operand(u, &instr->switch_targets[i], &label)) {
                return 0;
            }
            targets[i] = label.label;
        }
        nargs = 1;
        args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
        memset(args, 0, sizeof(TcArg));
        if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[0]), selector,
                           &args[0].value)) {
            return 0;
        }
        out.switch_targets = targets;
        out.ntargets = instr->ntargets;
        break;
    }
    case TC_RETURN:
        if (instr->nargs == 1) {
            const TcType *ret = u->unit->func_id == TC_UNIT_TOP_LEVEL
                                    ? NULL
                                    : u->ir->funcs[u->unit->func_id].sig.ret;
            nargs = 1;
            args = (TcArg *)ir_alloc(u->an, sizeof(TcArg));
            memset(args, 0, sizeof(TcArg));
            if (ret == NULL) {
                return 0;
            }
            if (!lower_operand(u, tc_parse_arg_value_const(&instr->args[0]), ret,
                               &args[0].value)) {
                return 0;
            }
        }
        break;
    case TC_TRAP:
        nargs = 0;
        break;
    default:
        return 0;
    }
    out.dst = dst;
    out.args = args;
    out.nargs = nargs;
    append_instr(u, u->cur, &out);
    if (tc_instr_is_terminator(&out)) {
        u->terminated = 1;
    }
    return 1;
}

static uint32_t frame_object(IrBuild *b, const TcType *type, int writable,
                             uint64_t *offset) {
    TcObject object;
    int ok = 0;
    uint64_t size = tc_sem_type_size(b->an, type, &ok);
    uint64_t align = b->an->W / 8u;
    uint64_t object_offset;
    if (!ok || !align_up(b->an, *offset, align, &object_offset) ||
        !tc_checked_add_u64(object_offset, size, offset)) {
        if (b->an->impl == TC_IMPL_OK) {
            b->an->impl = TC_IMPL_INTERNAL;
        }
        return UINT32_MAX;
    }
    memset(&object, 0, sizeof(object));
    object.module = TC_OBJECT_NO_MODULE;
    object.region = TC_REG_FRAME;
    object.offset = object_offset;
    object.size = size;
    object.type = type;
    object.lifetime = TC_LIFE_FRAME;
    object.init = NULL;
    object.writable = writable;
    object.parent = TC_OBJECT_NO_PARENT;
    return add_object(b, object);
}

static int build_unit(IrBuild *b, uint32_t module, TcMemberRetained *member,
                      uint32_t func_id, const TcParseFunc *func,
                      size_t func_member, const TcParseStmt *body,
                      size_t nbody) {
    UnitBuild u;
    TcUnit *unit;
    size_t i;
    size_t nparams = func != NULL ? func->nparams : 0;
    size_t expected_locals = nparams;
    uint64_t frame_offset = 0;
    memset(&u, 0, sizeof(u));
    u.b = b;
    u.an = b->an;
    u.ir = b->ir;
    u.module = module;
    u.func = func;
    u.func_member = func_member;
    u.body = body;
    u.nbody = nbody;
    unit = add_unit(b);
    u.unit = unit;
    /* Label table (source order). */
    for (i = 0; i < nbody; i++) {
        if (body[i].kind == TC_STMT_LABEL) {
            u.nlabels++;
        } else if (body[i].kind == TC_STMT_VAR ||
                   body[i].kind == TC_STMT_CONST) {
            expected_locals++;
        }
    }
    u.labels = (const char **)ir_alloc(
        b->an, (u.nlabels == 0 ? 1u : u.nlabels) * sizeof(const char *));
    u.label_block = (uint32_t *)ir_alloc(
        b->an, (u.nlabels == 0 ? 1u : u.nlabels) * sizeof(uint32_t));
    {
        size_t li = 0;
        for (i = 0; i < nbody; i++) {
            if (body[i].kind == TC_STMT_LABEL) {
                u.labels[li] = tc_parse_stmt_label_const(&body[i])->name;
                u.label_block[li] = UINT32_MAX;
                li++;
            }
        }
    }
    if (u.nlabels != 0u) {
        int reserved = tc_name_index_reserve(
            &b->an->ir_builder, TC_PERF_INDEX_IR_LABEL, &u.label_index,
            u.nlabels);
        if (reserved == 0) {
            b->an->impl = TC_IMPL_OOM;
            return 0;
        }
        if (reserved < 0) {
            b->an->impl = TC_IMPL_INTERNAL;
            return 0;
        }
    }
    for (i = 0; i < u.nlabels; i++) {
        int status = tc_name_index_insert(
            &b->an->ir_builder, TC_PERF_INDEX_IR_LABEL, &u.label_index,
            ir_label_key, &u, u.nlabels, i);
        if (status == 0) {
            b->an->impl = TC_IMPL_OOM;
            return 0;
        }
        if (status < 0) {
            b->an->impl = TC_IMPL_INTERNAL;
            return 0;
        }
    }
    /* Local table: parameters first, then var/const declarations. */
    if (nbody == SIZE_MAX || nparams > SIZE_MAX - nbody) {
        b->an->impl = TC_IMPL_INTERNAL;
        return 0;
    }
    u.nlocals = nparams + nbody;
    if (u.nlocals > SIZE_MAX / sizeof(IrLocal)) {
        b->an->impl = TC_IMPL_INTERNAL;
        return 0;
    }
    u.locals = (IrLocal *)ir_alloc(
        b->an, (u.nlocals == 0 ? 1u : u.nlocals) * sizeof(IrLocal));
    memset(u.locals, 0, (u.nlocals == 0 ? 1u : u.nlocals) * sizeof(IrLocal));
    u.nlocals = 0;
    if (expected_locals != 0u) {
        int reserved = tc_name_index_reserve(
            &b->an->ir_builder, TC_PERF_INDEX_SEM_LOCAL, &u.local_index,
            expected_locals);
        if (reserved == 0) {
            b->an->impl = TC_IMPL_OOM;
            return 0;
        }
        if (reserved < 0) {
            b->an->impl = TC_IMPL_INTERNAL;
            return 0;
        }
    }
    unit->func_id = func_id;
    unit->entry = 0;
    /* Pre-assign parameter and var vregs so references are stable. */
    for (i = 0; i < nparams; i++) {
        const TcType *type = member != NULL ? member->sig.params[i].type
                                            : NULL;
        IrLocal *local = &u.locals[u.nlocals++];
        uint32_t object;
        local->name = func->params[i].name;
        local->type = type;
        local->is_param = 1;
        local->stmt_index = SIZE_MAX;
        if (type == NULL) {
            b->an->impl = TC_IMPL_INTERNAL;
            return 0;
        }
        object = frame_object(b, type, 0, &frame_offset);
        if (object == UINT32_MAX) {
            return 0;
        }
        local->object = object;
        local->vreg = alloc_vreg(&u, type, object);
        ir_local_index_insert(&u, u.nlocals - 1u);
    }
    for (i = 0; i < nbody; i++) {
        const TcParseStmt *stmt = &body[i];
        if (stmt->kind != TC_STMT_VAR && stmt->kind != TC_STMT_CONST) {
            continue;
        }
        {
            TcParseArg arg;
            const TcType *type;
            IrLocal *local = &u.locals[u.nlocals++];
            memset(&arg, 0, sizeof(arg));
            arg.kind = TC_PARG_TYPE;
            *tc_parse_arg_type(&arg) =
                stmt->kind == TC_STMT_VAR ? tc_parse_stmt_var_const(stmt)->type
                                          : tc_parse_stmt_cnst_const(stmt)->type;
            type = tc_sem_resolve_type_arg(b->an, module, &arg);
            if (type == NULL) {
                b->an->impl = TC_IMPL_INTERNAL;
                return 0;
            }
            local->name = stmt->kind == TC_STMT_VAR ? tc_parse_stmt_var_const(stmt)->name
                                                    : tc_parse_stmt_cnst_const(stmt)->name;
            local->type = type;
            local->is_param = 0;
            local->stmt_index = i;
            if (stmt->kind == TC_STMT_VAR) {
                uint32_t object;
                if (func == NULL) {
                    if (i >= b->nprog_vars ||
                        b->prog_vars[i] == UINT32_MAX) {
                        b->an->impl = TC_IMPL_INTERNAL;
                        return 0;
                    }
                    object = b->prog_vars[i];
                } else {
                    object = frame_object(b, type, 1, &frame_offset);
                    if (object == UINT32_MAX) {
                        return 0;
                    }
                }
                local->object = object;
                local->vreg = alloc_vreg(&u, type, object);
            } else {
                local->is_const = 1;
                local->object = UINT32_MAX;
                local->vreg = UINT32_MAX;
            }
            ir_local_index_insert(&u, u.nlocals - 1u);
        }
    }
    /* Blocks and instructions. */
    u.cur = 0;
    u.terminated = 0;
    new_block(&u);
    for (i = 0; i < nbody; i++) {
        const TcParseStmt *stmt = &body[i];
        u.cur_stmt = i;
        if (stmt->kind == TC_STMT_LABEL) {
            int label = label_index_of(&u, tc_parse_stmt_label_const(stmt)->name);
            TcBlock *current = block_at(&u, u.cur);
            if (label < 0) {
                b->an->impl = TC_IMPL_INTERNAL;
                return 0;
            }
            if (current->n != 0 || u.terminated) {
                u.cur = (uint32_t)u.nblocks;
                new_block(&u);
                u.terminated = 0;
            }
            if (u.label_block[(size_t)label] == UINT32_MAX) {
                u.label_block[(size_t)label] = u.cur;
            }
            continue;
        }
        if (stmt->kind == TC_STMT_INSTR || stmt->kind == TC_STMT_VAR) {
            const TcParseInstr *instr =
                stmt->kind == TC_STMT_VAR ? &tc_parse_stmt_var_const(stmt)->init
                                          : tc_parse_stmt_instr_const(stmt);
            if (u.terminated) {
                u.cur = (uint32_t)u.nblocks;
                new_block(&u);
                u.terminated = 0;
            }
            if (stmt->kind == TC_STMT_VAR) {
                IrLocal *local = find_local(&u, tc_parse_stmt_var_const(stmt)->name, i + 1u);
                TcOperand dst;
                if (local == NULL || local->vreg == UINT32_MAX) {
                    b->an->impl = TC_IMPL_INTERNAL;
                    return 0;
                }
                memset(&dst, 0, sizeof(dst));
                dst.kind = TC_OP_VREG;
                dst.vreg = local->vreg;
                if (!lower_instr(&u, instr, &dst)) {
                    b->an->impl = TC_IMPL_INTERNAL;
                    return 0;
                }
            } else if (!lower_instr(&u, instr, NULL)) {
                b->an->impl = TC_IMPL_INTERNAL;
                return 0;
            }
        }
    }
    if (func_id == TC_UNIT_TOP_LEVEL) {
        int needs_exit = !u.terminated;
        if (!needs_exit && u.nblocks != 0u) {
            TcBlock *last = block_at(&u, u.cur);
            needs_exit = last != NULL && last->n != 0u &&
                         last->instrs[last->n - 1u].op == TC_BR_IF;
        }
        if (needs_exit) {
            TcSpan span;
            if (u.terminated) {
                u.cur = (uint32_t)u.nblocks;
                new_block(&u);
                u.terminated = 0;
            }
            span.file = b->an->modules[module].info->display_path;
            span.line = 1u;
            span.column = 1u;
            if (nbody != 0u) {
                span = body[nbody - 1u].span;
            }
            if (!append_platform_exit(&u, span)) {
                b->an->impl = TC_IMPL_INTERNAL;
                return 0;
            }
        }
    }
    unit->blocks = u.blocks;
    unit->nblocks = u.nblocks;
    unit->entry = 0;
    unit->vreg_types = u.vreg_types;
    unit->nvregs = u.nvregs;
    unit->vreg_objects = u.vreg_objects;
    unit->nvreg_objects = u.nvregs;
    /* Patch label operands (label index -> block id). */
    {
        size_t bi;
        for (bi = 0; bi < u.nblocks; bi++) {
            TcBlock *block = &u.blocks[bi];
            size_t k;
            for (k = 0; k < block->n; k++) {
                TcInstr *instr = &block->instrs[k];
                size_t ai;
                for (ai = 0; ai < instr->nargs; ai++) {
                    if (instr->args[ai].value.kind == TC_OP_LABEL) {
                        uint32_t li = instr->args[ai].value.label;
                        if (li >= u.nlabels ||
                            u.label_block[li] == UINT32_MAX) {
                            b->an->impl = TC_IMPL_INTERNAL;
                            return 0;
                        }
                        instr->args[ai].value.label = u.label_block[li];
                    }
                }
                for (ai = 0; ai < instr->ntargets; ai++) {
                    uint32_t li = instr->switch_targets[ai];
                    if (li >= u.nlabels ||
                        u.label_block[li] == UINT32_MAX) {
                        b->an->impl = TC_IMPL_INTERNAL;
                        return 0;
                    }
                    instr->switch_targets[ai] = u.label_block[li];
                }
            }
        }
    }
    /* CFG edges. */
    {
        size_t bi;
        for (bi = 0; bi < u.nblocks; bi++) {
            TcBlock *block = &u.blocks[bi];
            /* Successor capacity follows the terminator: a switch block has
             * one successor per target and target count is unbounded. */
            size_t succ_cap = 2;
            if (block->n != 0 &&
                block->instrs[block->n - 1u].op == TC_SWITCH &&
                block->instrs[block->n - 1u].ntargets > succ_cap) {
                succ_cap = block->instrs[block->n - 1u].ntargets;
            }
            uint32_t *succs = (uint32_t *)ir_alloc(
                b->an, succ_cap * sizeof(uint32_t));
            size_t nsucc = 0;
            uint32_t fallthrough = bi + 1u < u.nblocks
                                       ? (uint32_t)(bi + 1u)
                                       : UINT32_MAX;
            int terminates = 0;
            if (block->n != 0) {
                TcInstr *last = &block->instrs[block->n - 1u];
                switch (last->op) {
                case TC_BR:
                    if (last->nargs == 1 &&
                        last->args[0].value.kind == TC_OP_LABEL) {
                        succs[nsucc++] = last->args[0].value.label;
                    }
                    terminates = 1;
                    break;
                case TC_BR_IF:
                    if (last->nargs == 2 &&
                        last->args[1].value.kind == TC_OP_LABEL) {
                        succs[nsucc++] = last->args[1].value.label;
                    }
                    if (fallthrough != UINT32_MAX) {
                        succs[nsucc++] = fallthrough;
                    }
                    terminates = 1;
                    break;
                case TC_SWITCH: {
                    size_t k;
                    for (k = 0; k < last->ntargets; k++) {
                        succs[nsucc++] = last->switch_targets[k];
                    }
                    terminates = 1;
                    break;
                }
                case TC_RETURN:
                case TC_TRAP:
                    terminates = 1;
                    break;
                case TC_INTRINSIC:
                    if (tc_instr_is_terminator(last)) {
                        terminates = 1;
                    }
                    break;
                default:
                    break;
                }
            }
            if (!terminates && fallthrough != UINT32_MAX) {
                succs[nsucc++] = fallthrough;
            }
            {
                uint32_t *unique = (uint32_t *)ir_alloc(
                    b->an, (nsucc == 0 ? 1u : nsucc) * sizeof(uint32_t));
                size_t count = 0;
                size_t k;
                for (k = 0; k < nsucc; k++) {
                    size_t j;
                    int seen = 0;
                    for (j = 0; j < count; j++) {
                        if (unique[j] == succs[k]) {
                            seen = 1;
                        }
                    }
                    if (!seen) {
                        unique[count++] = succs[k];
                    }
                }
                block->succs = unique;
                block->nsucc = count;
            }
        }
        for (bi = 0; bi < u.nblocks; bi++) {
            size_t k;
            for (k = 0; k < u.blocks[bi].nsucc; k++) {
                u.blocks[u.blocks[bi].succs[k]].npred++;
            }
        }
        {
            size_t total_preds = 0;
            uint32_t *pred_pool;
            size_t offset = 0;
            for (bi = 0; bi < u.nblocks; bi++) {
                total_preds += u.blocks[bi].npred;
            }
            pred_pool = (uint32_t *)ir_alloc(
                b->an, (total_preds == 0 ? 1u : total_preds) *
                           sizeof(uint32_t));
            for (bi = 0; bi < u.nblocks; bi++) {
                u.blocks[bi].preds = pred_pool + offset;
                offset += u.blocks[bi].npred;
                u.blocks[bi].npred = 0;
            }
            for (bi = 0; bi < u.nblocks; bi++) {
                size_t k;
                for (k = 0; k < u.blocks[bi].nsucc; k++) {
                    u.blocks[u.blocks[bi].succs[k]].preds[
                        u.blocks[u.blocks[bi].succs[k]].npred++] =
                        (uint32_t)bi;
                }
            }
        }
    }
    return 1;
}

int build_units(IrBuild *b) {
    TcAnalysis *an = b->an;
    size_t mi;
    for (mi = 0; mi < an->nmodules; mi++) {
        TcParseModule *parse = an->modules[mi].info->parse;
        if (parse->is_program) {
            if (!build_unit(b, (uint32_t)mi, NULL, TC_UNIT_TOP_LEVEL, NULL,
                            SIZE_MAX, parse->body, parse->nbody)) {
                return 0;
            }
        }
    }
    for (mi = 0; mi < an->nmodules; mi++) {
        TcParseModule *parse = an->modules[mi].info->parse;
        size_t i;
        for (i = 0; i < parse->nfuncs; i++) {
            TcMemberRetained *member =
                tc_sem_retained_func_member(an, (uint32_t)mi, i);
            size_t fm = SIZE_MAX;
            if (member == NULL || member->kind != TC_MEM_FUNC) {
                an->impl = TC_IMPL_INTERNAL;
                return 0;
            }
            fm = (size_t)(member - an->modules[mi].retained);
            {
                uint32_t fid = func_id_for(b, (uint32_t)mi,
                                           &parse->funcs[i]);
                if (fid == UINT32_MAX ||
                    !build_unit(b, (uint32_t)mi, member, fid,
                                &parse->funcs[i], fm,
                                parse->funcs[i].body,
                                parse->funcs[i].nbody)) {
                    return 0;
                }
            }
        }
    }
    /* `units` grows by reallocation while functions are built, so body
     * pointers captured during the loop would dangle.  Fix them up once the
     * unit array is final. */
    {
        size_t unit_index;
        for (unit_index = 0; unit_index < b->nunits; unit_index++) {
            uint32_t function_id = b->units[unit_index].func_id;
            if (function_id != TC_UNIT_TOP_LEVEL &&
                function_id < b->ir->nfuncs) {
                b->ir->funcs[function_id].body = &b->units[unit_index];
            }
        }
    }
    return 1;
}
