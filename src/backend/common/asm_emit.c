#include "backend/common/asm_emit.h"

#include <stdlib.h>
#include <string.h>

#include "backend/common/debug_emit.h"

static int fail(char *error, size_t capacity, const char *message) {
    if (error != NULL && capacity != 0u) {
        snprintf(error, capacity, "%s", message);
    }
    return 0;
}

static int ident_start(unsigned char c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
}

static int ident_char(unsigned char c) {
    return ident_start(c) || (c >= '0' && c <= '9') || c == '_';
}

int tc_asm_allocate_registers(const TcInstrAux *aux, uint32_t *operand_regs,
                              char *error, size_t error_capacity) {
    static const uint32_t aarch64_pool[] = {9u, 10u, 11u, 12u, 13u, 14u, 15u};
    static const uint32_t arm32_pool[] = {0u, 1u, 2u, 3u, 12u};
    static const uint32_t riscv32_pool[] = {5u, 6u, 7u, 28u, 29u, 30u, 31u};
    const uint32_t *pool;
    size_t pool_count;
    size_t i;
    if (aux == NULL || aux->kind != TC_INSTR_AUX_ASM ||
        (aux->u.asm_body.operand_count != 0u && operand_regs == NULL)) {
        return fail(error, error_capacity, "invalid asm allocation input");
    }
    if (aux->u.asm_body.target == TC_ASM_AARCH64) {
        pool = aarch64_pool;
        pool_count = sizeof(aarch64_pool) / sizeof(aarch64_pool[0]);
    } else if (aux->u.asm_body.target == TC_ASM_ARM32) {
        pool = arm32_pool;
        pool_count = sizeof(arm32_pool) / sizeof(arm32_pool[0]);
    } else if (aux->u.asm_body.target == TC_ASM_RISCV32) {
        pool = riscv32_pool;
        pool_count = sizeof(riscv32_pool) / sizeof(riscv32_pool[0]);
    } else {
        return fail(error, error_capacity, "invalid asm target");
    }
    for (i = 0u; i < aux->u.asm_body.operand_count; i++) {
        size_t j;
        operand_regs[i] = UINT32_MAX;
        if (aux->u.asm_body.operands[i].cls != TC_ASM_OPERAND_REG) {
            continue;
        }
        for (j = 0u; j < pool_count; j++) {
            size_t k;
            int clobbered = 0;
            for (k = 0u; k < aux->u.asm_body.clobber_count; k++) {
                if (aux->u.asm_body.clobbers[k].reg_id == pool[j]) {
                    clobbered = 1;
                    break;
                }
            }
            for (k = 0u; k < i; k++) {
                if (operand_regs[k] == pool[j]) {
                    clobbered = 1;
                    break;
                }
            }
            if (!clobbered) {
                operand_regs[i] = pool[j];
                break;
            }
        }
        if (operand_regs[i] == UINT32_MAX) {
            return fail(error, error_capacity, "asm register capacity exhausted");
        }
    }
    for (i = 0u; i < aux->u.asm_body.operand_count; i++) {
        size_t j;
        if (operand_regs[i] == UINT32_MAX) {
            continue;
        }
        for (j = 0u; j < aux->u.asm_body.clobber_count; j++) {
            if (operand_regs[i] == aux->u.asm_body.clobbers[j].reg_id) {
                return fail(error, error_capacity,
                            "asm clobber overlaps an allocated operand");
            }
        }
    }
    return 1;
}

int tc_asm_callee_saved_bytes(const TcInstrAux *aux, uint64_t *out_bytes) {
    uint64_t bytes = 0u;
    size_t i;
    if (aux == NULL || out_bytes == NULL || aux->kind != TC_INSTR_AUX_ASM) {
        return 0;
    }
    for (i = 0u; i < aux->u.asm_body.clobber_count; i++) {
        uint32_t reg = aux->u.asm_body.clobbers[i].reg_id;
        if (aux->u.asm_body.target == TC_ASM_AARCH64) {
            if (reg >= 19u && reg <= 28u) {
                bytes += 16u;
            }
        } else if (aux->u.asm_body.target == TC_ASM_ARM32) {
            if ((reg >= 4u && reg <= 8u) || reg == 10u || reg == 11u) {
                bytes += 8u;
            }
        } else if (aux->u.asm_body.target == TC_ASM_RISCV32) {
            if (reg >= 18u && reg <= 27u) {
                bytes += 16u;
            }
        } else {
            return 0;
        }
    }
    *out_bytes = bytes;
    return 1;
}

int tc_asm_unit_callee_saved_bytes(const TcUnit *unit, uint64_t *out_bytes) {
    uint64_t maximum = 0u;
    size_t b;
    if (unit == NULL || out_bytes == NULL) {
        return 0;
    }
    for (b = 0u; b < unit->nblocks; b++) {
        size_t i;
        for (i = 0u; i < unit->blocks[b].n; i++) {
            const TcInstr *instr = &unit->blocks[b].instrs[i];
            if (instr->op == TC_ASM) {
                uint64_t bytes;
                if (!tc_asm_callee_saved_bytes(instr->aux, &bytes)) {
                    return 0;
                }
                if (bytes > maximum) {
                    maximum = bytes;
                }
            }
        }
    }
    *out_bytes = maximum;
    return 1;
}

static TcImplError write_bytes(FILE *out, const char *text, size_t size) {
    return size == 0u || fwrite(text, 1u, size, out) == size
               ? (ferror(out) ? TC_IMPL_IO : TC_IMPL_OK)
               : TC_IMPL_IO;
}

static size_t asm_label_hash(const char *text, size_t length) {
    uint64_t hash = UINT64_C(1469598103934665603);
    size_t i;
    for (i = 0u; i < length; i++) {
        hash ^= (uint8_t)text[i];
        hash *= UINT64_C(1099511628211);
    }
    return (size_t)hash;
}

static TcImplError emit_raw_with_labels(FILE *out, const TcInstrAux *aux,
                                        size_t unit_index, size_t instr_index,
                                        const char *const *replacements,
                                        const TcLineMap *linemap,
                                        const TcInstr *instr,
                                        const size_t *label_slots,
                                        size_t label_slot_capacity,
                                        char *error, size_t error_capacity) {
    size_t i = 0u;
    uint32_t raw_line = 1u;
    (void)error;
    (void)error_capacity;
    if (out == NULL || aux == NULL || aux->kind != TC_INSTR_AUX_ASM ||
        (aux->u.asm_body.operand_count != 0u && replacements == NULL) ||
        (linemap != NULL && instr == NULL)) {
        return TC_IMPL_INTERNAL;
    }
    if (fprintf(out, ".Ltc_asm_%zu_%zu_raw_start:\n", unit_index,
                instr_index) < 0) {
        return TC_IMPL_IO;
    }
    while (i < aux->u.asm_body.text_size) {
        char c = aux->u.asm_body.text[i];
        if ((i == 0u || aux->u.asm_body.text[i - 1u] == '\n') &&
            linemap != NULL) {
            TcImplError impl = tc_debug_emit_asm_location(
                out, linemap, instr, raw_line);
            if (impl != TC_IMPL_OK) {
                return impl;
            }
        }
        if (c == '%') {
            size_t p = i + 1u;
            uint64_t value = 0u;
            if (p < aux->u.asm_body.text_size &&
                aux->u.asm_body.text[p] == '%') {
                if (fputc('%', out) == EOF) {
                    return TC_IMPL_IO;
                }
                i = p + 1u;
                continue;
            }
            if (p >= aux->u.asm_body.text_size ||
                aux->u.asm_body.text[p] < '0' ||
                aux->u.asm_body.text[p] > '9') {
                return TC_IMPL_INTERNAL;
            }
            if (aux->u.asm_body.text[p] == '0') {
                p++;
                if (p < aux->u.asm_body.text_size &&
                    aux->u.asm_body.text[p] >= '0' &&
                    aux->u.asm_body.text[p] <= '9') {
                    return TC_IMPL_INTERNAL;
                }
            } else {
                while (p < aux->u.asm_body.text_size &&
                       aux->u.asm_body.text[p] >= '0' &&
                       aux->u.asm_body.text[p] <= '9') {
                    if (value <= aux->u.asm_body.operand_count) {
                        value = value * 10u +
                                (uint64_t)(aux->u.asm_body.text[p] - '0');
                    }
                    p++;
                }
            }
            if (p < aux->u.asm_body.text_size &&
                ident_char((unsigned char)aux->u.asm_body.text[p])) {
                return TC_IMPL_INTERNAL;
            }
            if (value >= aux->u.asm_body.operand_count ||
                replacements[value] == NULL) {
                return TC_IMPL_INTERNAL;
            }
            {
                TcImplError impl = write_bytes(out, replacements[value],
                                               strlen(replacements[value]));
                if (impl != TC_IMPL_OK) {
                    return impl;
                }
            }
            i = p;
            continue;
        }
        if (c == '@' && i + 1u < aux->u.asm_body.text_size &&
            aux->u.asm_body.text[i + 1u] == '@') {
            size_t start = i + 2u;
            size_t end = start;
            size_t j;
            int found = 0;
            if (start >= aux->u.asm_body.text_size ||
                !ident_start((unsigned char)aux->u.asm_body.text[start])) {
                return TC_IMPL_INTERNAL;
            }
            end++;
            while (end < aux->u.asm_body.text_size &&
                   ident_char((unsigned char)aux->u.asm_body.text[end])) {
                end++;
            }
            if (label_slots != NULL) {
                size_t slot = asm_label_hash(aux->u.asm_body.text + start,
                                             end - start) &
                              (label_slot_capacity - 1u);
                while (label_slots[slot] != 0u) {
                    const TcAsmLabel *label =
                        &aux->u.asm_body.labels[label_slots[slot] - 1u];
                    if (strlen(label->name) == end - start &&
                        memcmp(label->name, aux->u.asm_body.text + start,
                               end - start) == 0) {
                        if (fprintf(out, ".Ltc_asm_%zu_%zu_%u", unit_index,
                                    instr_index, label->symbol_suffix) < 0) {
                            return TC_IMPL_IO;
                        }
                        found = 1;
                        break;
                    }
                    slot = (slot + 1u) & (label_slot_capacity - 1u);
                }
            } else {
                for (j = 0u; j < aux->u.asm_body.label_count; j++) {
                    const TcAsmLabel *label = &aux->u.asm_body.labels[j];
                    if (strlen(label->name) == end - start &&
                        memcmp(label->name, aux->u.asm_body.text + start,
                               end - start) == 0) {
                        if (fprintf(out, ".Ltc_asm_%zu_%zu_%u", unit_index,
                                    instr_index, label->symbol_suffix) < 0) {
                            return TC_IMPL_IO;
                        }
                        found = 1;
                        break;
                    }
                }
            }
            if (!found) {
                return TC_IMPL_INTERNAL;
            }
            i = end;
            continue;
        }
        if (fputc((unsigned char)c, out) == EOF) {
            return TC_IMPL_IO;
        }
        i++;
        if (c == '\n') {
            raw_line++;
        }
    }
    if (aux->u.asm_body.text_size != 0u &&
        aux->u.asm_body.text[aux->u.asm_body.text_size - 1u] != '\n' &&
        fputc('\n', out) == EOF) {
        return TC_IMPL_IO;
    }
    if (aux->u.asm_body.target == TC_ASM_AARCH64) {
        if (fprintf(out,
                    "  b .Ltc_asm_%zu_%zu_pool_done\n"
                    "  .ltorg\n"
                    ".Ltc_asm_%zu_%zu_pool_done:\n"
                    ".Ltc_asm_%zu_%zu_raw_end:\n"
                    "  .section .tc_asm_sources,\"\",%%progbits\n"
                    "  .quad .Ltc_asm_%zu_%zu_raw_start, .Ltc_asm_%zu_%zu_raw_end\n"
                    "  .previous\n",
                    unit_index, instr_index, unit_index, instr_index,
                    unit_index, instr_index, unit_index, instr_index,
                    unit_index, instr_index) < 0) {
            return TC_IMPL_IO;
        }
    } else if (aux->u.asm_body.target == TC_ASM_ARM32) {
        if (fprintf(out,
                    "  b .Ltc_asm_%zu_%zu_pool_done\n"
                    "  .ltorg\n"
                    ".Ltc_asm_%zu_%zu_pool_done:\n"
                    ".Ltc_asm_%zu_%zu_raw_end:\n"
                    "  .section .tc_asm_sources,\"\",%%progbits\n"
                    "  .long .Ltc_asm_%zu_%zu_raw_start, .Ltc_asm_%zu_%zu_raw_end\n"
                    "  .previous\n",
                    unit_index, instr_index, unit_index, instr_index,
                    unit_index, instr_index, unit_index, instr_index,
                    unit_index, instr_index) < 0) {
            return TC_IMPL_IO;
        }
    } else {
        if (fprintf(out,
                    ".Ltc_asm_%zu_%zu_raw_end:\n"
                    "  .section .tc_asm_sources,\"\",%%progbits\n"
                    "  .long .Ltc_asm_%zu_%zu_raw_start, .Ltc_asm_%zu_%zu_raw_end\n"
                    "  .previous\n",
                    unit_index, instr_index, unit_index, instr_index,
                    unit_index, instr_index) < 0) {
            return TC_IMPL_IO;
        }
    }
    return ferror(out) ? TC_IMPL_IO : TC_IMPL_OK;
}

TcImplError tc_asm_emit_raw(FILE *out, const TcInstrAux *aux,
                             size_t unit_index, size_t instr_index,
                             const char *const *replacements,
                             const TcLineMap *linemap, const TcInstr *instr,
                             char *error, size_t error_capacity) {
    size_t *label_slots = NULL;
    size_t label_slot_capacity = 1u;
    size_t i;
    TcImplError impl;
    if (out == NULL || aux == NULL || aux->kind != TC_INSTR_AUX_ASM ||
        (aux->u.asm_body.operand_count != 0u && replacements == NULL) ||
        (linemap != NULL && instr == NULL)) {
        return TC_IMPL_INTERNAL;
    }
    if (aux->u.asm_body.label_count > 16u) {
        if (aux->u.asm_body.label_count > SIZE_MAX / 2u) {
            return TC_IMPL_INTERNAL;
        }
        while (label_slot_capacity < aux->u.asm_body.label_count * 2u) {
            if (label_slot_capacity > SIZE_MAX / 2u) {
                return TC_IMPL_INTERNAL;
            }
            label_slot_capacity *= 2u;
        }
        if (label_slot_capacity > SIZE_MAX / sizeof(size_t)) {
            return TC_IMPL_INTERNAL;
        }
        label_slots = (size_t *)calloc(label_slot_capacity, sizeof(size_t));
        if (label_slots == NULL) {
            return TC_IMPL_OOM;
        }
        for (i = 0u; i < aux->u.asm_body.label_count; i++) {
            const TcAsmLabel *label = &aux->u.asm_body.labels[i];
            size_t slot;
            if (label->name == NULL || label->name[0] == '\0') {
                free(label_slots);
                return TC_IMPL_INTERNAL;
            }
            slot = asm_label_hash(label->name, strlen(label->name)) &
                   (label_slot_capacity - 1u);
            while (label_slots[slot] != 0u) {
                size_t prior = label_slots[slot] - 1u;
                const TcAsmLabel *existing =
                    &aux->u.asm_body.labels[prior];
                if (strcmp(existing->name, label->name) == 0) {
                    free(label_slots);
                    return TC_IMPL_INTERNAL;
                }
                slot = (slot + 1u) & (label_slot_capacity - 1u);
            }
            label_slots[slot] = i + 1u;
        }
    }
    impl = emit_raw_with_labels(out, aux, unit_index, instr_index, replacements,
                                linemap, instr, label_slots,
                                label_slot_capacity, error, error_capacity);
    free(label_slots);
    return impl;
}
