#include "backend/common/frame_analysis.h"

#include <string.h>

#include "ir/instr.h"
#include "ir/type.h"

void tc_be_frame_analysis_unit(const TcPlatformProfile *profile, const TcIR *ir,
                               const TcUnit *unit, TcBeFrameFacts *out) {
    int has_frame = 0;
    int has_static = 0;
    int escapes = 0;
    int has_calls = 0;
    size_t v;
    size_t b;
    size_t i;
    if (out == NULL) {
        return;
    }
    memset(out, 0, sizeof(*out));
    if (profile == NULL || ir == NULL || unit == NULL) {
        out->registry_required = 1;
        out->checked_shadow_required = 1;
        out->frame_pointer_candidate = 1;
        return;
    }
    for (v = 0; v < unit->nvregs; v++) {
        uint32_t object_id;
        const TcObject *object;
        if (unit->vreg_objects == NULL || v >= unit->nvreg_objects ||
            unit->vreg_objects[v] == UINT32_MAX) {
            continue;
        }
        object_id = unit->vreg_objects[v];
        if (object_id >= ir->nobjects) {
            out->registry_required = 1;
            out->checked_shadow_required = profile->checked_build;
            out->frame_pointer_candidate = 1;
            return;
        }
        object = &ir->objects[object_id];
        if (object->region == TC_REG_FRAME) {
            has_frame = 1;
        } else if (object->region == TC_REG_STATIC) {
            has_static = 1;
        }
    }
    for (b = 0; b < unit->nblocks && !escapes; b++) {
        const TcBlock *block = &unit->blocks[b];
        for (i = 0; i < block->n; i++) {
            const TcInstr *instr = &block->instrs[i];
            if (instr->op == TC_CALL || instr->op == TC_CALL_INDIRECT) {
                has_calls = 1;
                if (has_frame) {
                    escapes = 1;
                    break;
                }
            }
            if (instr->op == TC_ADDR || instr->op == TC_STORE ||
                instr->op == TC_MEMMOVE || instr->op == TC_PTRDIFF) {
                escapes = 1;
                break;
            }
            if (instr->op == TC_RETURN && instr->type != NULL &&
                (instr->type->tag == TC_TY_PTR ||
                 instr->type->tag == TC_TY_FNPTR ||
                 instr->type->tag == TC_TY_STRUCT)) {
                escapes = 1;
                break;
            }
        }
    }
    out->registry_required = has_frame && (escapes || profile->checked_build);
    out->checked_shadow_required = profile->checked_build && has_frame;
    out->frame_pointer_candidate = has_calls || escapes;
    out->static_base_required = has_static;
}

int tc_be_unit_machine_leaf(const TcPlatformProfile *profile, const TcIR *ir,
                            const TcUnit *unit) {
    const TcFunc *func;
    int aarch64 = profile != NULL && profile->target != NULL &&
                  (strcmp(profile->target->name, "aarch64-linux-user") == 0 ||
                   strcmp(profile->target->name, "aarch64-baremetal") == 0);
    size_t b;
    size_t i;
    if (profile == NULL || ir == NULL || unit == NULL ||
        unit->func_id == TC_UNIT_TOP_LEVEL || unit->func_id >= ir->nfuncs) {
        return 0;
    }
    func = &ir->funcs[unit->func_id];
    if (func->sig.ret != NULL && func->sig.ret->tag == TC_TY_STRUCT) {
        return 0;
    }
    for (i = 0; i < func->sig.nparams; i++) {
        if (func->sig.params[i].type->tag == TC_TY_STRUCT) {
            return 0;
        }
    }
    for (b = 0; b < unit->nblocks; b++) {
        const TcBlock *block = &unit->blocks[b];
        for (i = 0; i < block->n; i++) {
            const TcInstr *instr = &block->instrs[i];
            switch (instr->op) {
            case TC_ADD:
            case TC_SUB:
            case TC_MUL:
                if (!aarch64 || !tc_type_is_integer(instr->type) ||
                    (instr->mode != TC_WRAP &&
                     tc_type_is_signed_integer(instr->type))) {
                    return 0;
                }
                break;
            case TC_NEG:
            case TC_ABS:
                if (!aarch64 || !tc_type_is_integer(instr->type) ||
                    (instr->mode != TC_WRAP &&
                     tc_type_is_signed_integer(instr->type))) {
                    return 0;
                }
                break;
            case TC_AND:
            case TC_OR:
            case TC_XOR:
            case TC_NOT:
                if (!aarch64 || !tc_type_is_integer(instr->type)) {
                    return 0;
                }
                break;
            case TC_EQ:
            case TC_NE:
            case TC_LT:
            case TC_LE:
            case TC_GT:
            case TC_GE:
                if (!aarch64 || !tc_type_is_integer(instr->type)) {
                    return 0;
                }
                break;
            case TC_PTREQ:
            case TC_PTRNE:
            case TC_PTRLT:
            case TC_PTRLE:
            case TC_PTRGT:
            case TC_PTRGE:
            case TC_FUNCADDR:
            case TC_FUNCEQ:
            case TC_FUNCNE:
            case TC_SIZEOF:
            case TC_BR:
            case TC_BR_IF:
            case TC_SWITCH:
            case TC_RETURN:
                break;
            case TC_COPY:
                if (!tc_type_is_scalar(instr->type)) {
                    return 0;
                }
                break;
            default:
                return 0;
            }
        }
    }
    return 1;
}

void tc_be_frame_analysis(const TcPlatformProfile *profile,
                          const TcBeFrameAnalysisInput *input,
                          TcBeFrameFacts *out) {
    int has_objects;
    if (out == NULL) {
        return;
    }
    memset(out, 0, sizeof(*out));
    if (profile == NULL || input == NULL) {
        out->registry_required = 1;
        out->checked_shadow_required = 1;
        out->frame_pointer_candidate = 1;
        return;
    }
    has_objects = input->has_frame_objects != 0;
    out->registry_required = has_objects &&
        (!input->no_escape_proven || input->address_may_escape);
    out->checked_shadow_required = profile->checked_build && has_objects;
    out->frame_pointer_candidate = input->has_calls || input->address_may_escape;
    out->static_base_required = input->has_static_access;
}
