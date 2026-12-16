#define _POSIX_C_SOURCE 200809L

#include "backend/common/asm_audit.h"

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

#define TC_ELF_EM_ARM 40u
#define TC_ELF_EM_AARCH64 183u
#define TC_ELF_EM_RISCV 243u

typedef struct {
    const char *name;
    uint64_t value;
    uint64_t size;
    uint32_t section;
    uint32_t symtab;
    uint8_t bind;
    uint8_t type;
    uint16_t shndx;
} TcAuditSymbol;

typedef struct {
    uint64_t offset;
    int64_t addend;
    uint32_t type;
    uint32_t symbol;
    uint32_t target_section;
} TcAuditReloc;

typedef struct {
    uint32_t section;
    uint64_t start;
    uint64_t end;
} TcAuditRange;

typedef struct {
    const char *name;
    size_t length;
} TcAuditRawSymbol;

typedef struct {
    unsigned char *data;
    size_t size;
    int wide;
    uint16_t machine;
    uint64_t section_offset;
    uint16_t section_entry_size;
    uint16_t section_count;
    uint16_t section_names;
    TcAuditSymbol *symbols;
    size_t symbol_count;
    TcAuditReloc *relocs;
    size_t reloc_count;
    TcAuditRange *ranges;
    size_t range_count;
    TcAuditRawSymbol *raw_symbols;
    size_t raw_symbol_count;
    size_t *raw_slots;
    size_t *raw_definition_slots;
    size_t raw_slot_capacity;
    int raw_symbols_built;
    int raw_has_memset;
    int raw_has_memcpy;
    int raw_has_memmove;
    const TcIR *ir;
    int has_asm;
} TcAuditObject;

static int fail(char *error, size_t capacity, TcImplError impl,
                const char *message) {
    if (error != NULL && capacity != 0u) {
        snprintf(error, capacity, "%s", message);
    }
    return impl;
}

static int bytes_ok(const TcAuditObject *object, uint64_t offset,
                    uint64_t size) {
    return offset <= object->size && size <= object->size - offset;
}

static uint16_t read_u16(const unsigned char *p) {
    return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8u));
}

static uint32_t read_u32(const unsigned char *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8u) |
           ((uint32_t)p[2] << 16u) | ((uint32_t)p[3] << 24u);
}

static uint64_t read_u64(const unsigned char *p) {
    return (uint64_t)read_u32(p) | ((uint64_t)read_u32(p + 4u) << 32u);
}

static const unsigned char *section_at(const TcAuditObject *object,
                                       uint16_t index) {
    uint64_t offset;
    if (index >= object->section_count) {
        return NULL;
    }
    offset = object->section_offset + (uint64_t)index * object->section_entry_size;
    if (!bytes_ok(object, offset, object->section_entry_size)) {
        return NULL;
    }
    return object->data + offset;
}

static uint32_t section_type(const TcAuditObject *object, uint16_t index);
static uint64_t section_offset(const TcAuditObject *object, uint16_t index);
static uint64_t section_size(const TcAuditObject *object, uint16_t index);

static const char *section_name(const TcAuditObject *object, uint16_t index) {
    uint16_t strings = object->section_names;
    uint64_t offset;
    uint64_t size;
    uint64_t name_offset;
    const unsigned char *section = section_at(object, index);
    const unsigned char *start;
    const unsigned char *end;
    if (section == NULL || strings >= object->section_count ||
        section_type(object, strings) != 3u) {
        return NULL;
    }
    offset = section_offset(object, strings);
    size = section_size(object, strings);
    name_offset = read_u32(section);
    if (!bytes_ok(object, offset, size) || name_offset >= size) {
        return NULL;
    }
    start = object->data + offset + name_offset;
    end = (const unsigned char *)memchr(start, '\0', (size_t)(size - name_offset));
    return end == NULL ? NULL : (const char *)start;
}

static uint32_t section_type(const TcAuditObject *object, uint16_t index) {
    const unsigned char *section = section_at(object, index);
    return section == NULL ? UINT32_MAX : read_u32(section + 4u);
}

static uint64_t section_offset(const TcAuditObject *object, uint16_t index) {
    const unsigned char *section = section_at(object, index);
    if (section == NULL) {
        return 0u;
    }
    return object->wide ? read_u64(section + 24u) : read_u32(section + 16u);
}

static uint64_t section_size(const TcAuditObject *object, uint16_t index) {
    const unsigned char *section = section_at(object, index);
    if (section == NULL) {
        return 0u;
    }
    return object->wide ? read_u64(section + 32u) : read_u32(section + 20u);
}

static uint32_t section_link(const TcAuditObject *object, uint16_t index) {
    const unsigned char *section = section_at(object, index);
    if (section == NULL) {
        return UINT32_MAX;
    }
    return object->wide ? read_u32(section + 40u) : read_u32(section + 24u);
}

static uint32_t section_info(const TcAuditObject *object, uint16_t index) {
    const unsigned char *section = section_at(object, index);
    if (section == NULL) {
        return UINT32_MAX;
    }
    return object->wide ? read_u32(section + 44u) : read_u32(section + 28u);
}

static uint64_t section_entry_size(const TcAuditObject *object,
                                   uint16_t index) {
    const unsigned char *section = section_at(object, index);
    if (section == NULL) {
        return 0u;
    }
    return object->wide ? read_u64(section + 56u) : read_u32(section + 36u);
}

static int symbol_name(const TcAuditObject *object, uint16_t symtab,
                       uint32_t name_offset, const char **out) {
    uint32_t strings = section_link(object, symtab);
    uint64_t offset;
    uint64_t size;
    const unsigned char *start;
    const unsigned char *end;
    if (strings >= object->section_count) {
        return 0;
    }
    offset = section_offset(object, (uint16_t)strings);
    size = section_size(object, (uint16_t)strings);
    if (section_type(object, (uint16_t)strings) != 3u ||
        !bytes_ok(object, offset, size) || name_offset >= size) {
        return 0;
    }
    start = object->data + offset + name_offset;
    end = (const unsigned char *)memchr(start, '\0', (size_t)(size - name_offset));
    if (end == NULL) {
        return 0;
    }
    *out = (const char *)start;
    return 1;
}

static int parse_symbols(TcAuditObject *object, char *error,
                         size_t error_capacity) {
    size_t total = 0u;
    uint16_t i;
    size_t base = 0u;
    for (i = 0u; i < object->section_count; i++) {
        uint32_t type = section_type(object, i);
        uint64_t size;
        uint64_t entry_size;
        uint64_t count;
        if (type != 2u && type != 11u) {
            continue;
        }
        size = section_size(object, i);
        entry_size = section_entry_size(object, i);
        if (entry_size < (object->wide ? 24u : 16u) || size % entry_size != 0u) {
            return fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "invalid ELF symbol table geometry");
        }
        count = size / entry_size;
        if (count > SIZE_MAX - total) {
            return fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "ELF symbol table is too large");
        }
        total += (size_t)count;
    }
    if (total == 0u) {
        return fail(error, error_capacity, TC_IMPL_INTERNAL,
                    "ELF object has no symbol table");
    }
    object->symbols = (TcAuditSymbol *)calloc(total, sizeof(TcAuditSymbol));
    if (object->symbols == NULL) {
        return fail(error, error_capacity, TC_IMPL_OOM,
                    "out of memory auditing ELF symbols");
    }
    object->symbol_count = total;
    for (i = 0u; i < object->section_count; i++) {
        uint32_t type = section_type(object, i);
        uint64_t size;
        uint64_t entry_size;
        uint64_t offset;
        uint64_t count;
        uint64_t j;
        if (type != 2u && type != 11u) {
            continue;
        }
        size = section_size(object, i);
        entry_size = section_entry_size(object, i);
        offset = section_offset(object, i);
        count = size / entry_size;
        if (!bytes_ok(object, offset, size) || count > total - base) {
            free(object->symbols);
            object->symbols = NULL;
            return fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "ELF symbol table is out of range");
        }
        for (j = 0u; j < count; j++) {
            const unsigned char *entry = object->data + offset + j * entry_size;
            TcAuditSymbol *symbol = &object->symbols[base + (size_t)j];
            uint32_t name_offset;
            symbol->symtab = i;
            if (object->wide) {
                name_offset = read_u32(entry);
                symbol->bind = (uint8_t)(entry[4] >> 4u);
                symbol->type = (uint8_t)(entry[4] & 15u);
                symbol->shndx = read_u16(entry + 6u);
                symbol->value = read_u64(entry + 8u);
                symbol->size = read_u64(entry + 16u);
            } else {
                name_offset = read_u32(entry);
                symbol->value = read_u32(entry + 4u);
                symbol->size = read_u32(entry + 8u);
                symbol->bind = (uint8_t)(entry[12] >> 4u);
                symbol->type = (uint8_t)(entry[12] & 15u);
                symbol->shndx = read_u16(entry + 14u);
            }
            if (!symbol_name(object, i, name_offset, &symbol->name)) {
                free(object->symbols);
                object->symbols = NULL;
                return fail(error, error_capacity, TC_IMPL_INTERNAL,
                            "invalid ELF symbol name");
            }
            if (symbol->shndx != 0u && symbol->shndx < object->section_count &&
                symbol->value > section_size(object, symbol->shndx)) {
                free(object->symbols);
                object->symbols = NULL;
                return fail(error, error_capacity, TC_IMPL_INTERNAL,
                            "ELF symbol value is outside its section");
            }
        }
        base += (size_t)count;
    }
    return TC_IMPL_OK;
}

static size_t symtab_base(const TcAuditObject *object, uint16_t symtab) {
    size_t base = 0u;
    uint16_t i;
    for (i = 0u; i < symtab; i++) {
        uint32_t type = section_type(object, i);
        uint64_t entry_size;
        if (type != 2u && type != 11u) {
            continue;
        }
        entry_size = section_entry_size(object, i);
        if (entry_size != 0u) {
            base += (size_t)(section_size(object, i) / entry_size);
        }
    }
    return base;
}

static int parse_relocs(TcAuditObject *object, char *error,
                        size_t error_capacity) {
    size_t total = 0u;
    uint16_t i;
    size_t out = 0u;
    for (i = 0u; i < object->section_count; i++) {
        uint32_t type = section_type(object, i);
        uint64_t size;
        uint64_t entry_size;
        uint64_t count;
        if (type != 4u && type != 9u) {
            continue;
        }
        size = section_size(object, i);
        entry_size = section_entry_size(object, i);
        if (entry_size < (object->wide ? (type == 4u ? 24u : 16u)
                                       : (type == 4u ? 12u : 8u)) ||
            size % entry_size != 0u) {
            return fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "invalid ELF relocation geometry");
        }
        count = size / entry_size;
        if (count > SIZE_MAX - total) {
            return fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "ELF relocation table is too large");
        }
        total += (size_t)count;
    }
    if (total == 0u) {
        return TC_IMPL_OK;
    }
    object->relocs = (TcAuditReloc *)calloc(total, sizeof(TcAuditReloc));
    if (object->relocs == NULL) {
        return fail(error, error_capacity, TC_IMPL_OOM,
                    "out of memory auditing ELF relocations");
    }
    object->reloc_count = total;
    for (i = 0u; i < object->section_count; i++) {
        uint32_t type = section_type(object, i);
        uint64_t size;
        uint64_t entry_size;
        uint64_t offset;
        uint64_t count;
        uint64_t j;
        uint32_t link;
        uint16_t symtab;
        uint32_t target;
        size_t base;
        size_t table_count;
        uint64_t target_size;
        if (type != 4u && type != 9u) {
            continue;
        }
        link = section_link(object, i);
        target = section_info(object, i);
        if (link >= object->section_count || target >= object->section_count) {
            return fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "invalid ELF relocation section link");
        }
        symtab = (uint16_t)link;
        if (symtab >= object->section_count || target >= object->section_count ||
            (section_type(object, symtab) != 2u &&
             section_type(object, symtab) != 11u)) {
            return fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "invalid ELF relocation section link");
        }
        base = symtab_base(object, symtab);
        table_count = (size_t)(section_size(object, symtab) /
                               section_entry_size(object, symtab));
        target_size = section_size(object, (uint16_t)target);
        size = section_size(object, i);
        entry_size = section_entry_size(object, i);
        offset = section_offset(object, i);
        count = size / entry_size;
        if (!bytes_ok(object, offset, size) || count > total - out) {
            return fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "ELF relocation table is out of range");
        }
        for (j = 0u; j < count; j++) {
            const unsigned char *entry = object->data + offset + j * entry_size;
            uint64_t info = object->wide ? read_u64(entry + 8u)
                                         : read_u32(entry + 4u);
            uint64_t symbol_index = object->wide ? info >> 32u : info >> 8u;
            TcAuditReloc *reloc = &object->relocs[out++];
            if (symbol_index >= table_count) {
                return fail(error, error_capacity, TC_IMPL_INTERNAL,
                            "ELF relocation symbol index is out of range");
            }
            reloc->offset = object->wide ? read_u64(entry) : read_u32(entry);
            if (reloc->offset >= target_size) {
                return fail(error, error_capacity, TC_IMPL_INTERNAL,
                            "ELF relocation offset is outside its section");
            }
            if (type == 4u) {
                reloc->addend = object->wide
                                    ? (int64_t)read_u64(entry + 16u)
                                    : (int64_t)(int32_t)read_u32(entry + 8u);
            } else {
                uint64_t target_offset = section_offset(object, (uint16_t)target);
                size_t width = object->wide ? 8u : 4u;
                if (target_offset > SIZE_MAX - reloc->offset ||
                    !bytes_ok(object, target_offset + reloc->offset, width)) {
                    return fail(error, error_capacity, TC_IMPL_INTERNAL,
                                "ELF REL addend is outside its section");
                }
                reloc->addend = object->wide
                                    ? (int64_t)read_u64(object->data +
                                                        target_offset + reloc->offset)
                                    : (int64_t)(int32_t)read_u32(object->data +
                                                                target_offset + reloc->offset);
            }
            reloc->type = object->wide ? (uint32_t)(info & UINT32_MAX)
                                       : (uint32_t)(info & 0xffu);
            reloc->symbol = (uint32_t)(base + (size_t)symbol_index);
            reloc->target_section = target;
        }
    }
    return TC_IMPL_OK;
}

static int compare_audit_ranges(const void *left, const void *right) {
    const TcAuditRange *a = (const TcAuditRange *)left;
    const TcAuditRange *b = (const TcAuditRange *)right;
    if (a->section != b->section) {
        return a->section < b->section ? -1 : 1;
    }
    if (a->start != b->start) {
        return a->start < b->start ? -1 : 1;
    }
    if (a->end != b->end) {
        return a->end < b->end ? -1 : 1;
    }
    return 0;
}

static int build_ranges(TcAuditObject *object, const TcIR *ir,
                        char *error, size_t error_capacity) {
    size_t expected = 0u;
    size_t map_count;
    size_t u;
    uint16_t map_section = UINT16_MAX;
    size_t map_relocs = 0u;
    uint64_t pair_size = object->wide ? 16u : 8u;
    uint64_t word_size = object->wide ? 8u : 4u;
    const TcAuditReloc **map_by_offset = NULL;
    const char *invalid = NULL;
    TcImplError impl = TC_IMPL_INTERNAL;
    for (u = 0u; u < ir->nunits; u++) {
        size_t b;
        for (b = 0u; b < ir->units[u].nblocks; b++) {
            size_t i;
            for (i = 0u; i < ir->units[u].blocks[b].n; i++) {
                if (ir->units[u].blocks[b].instrs[i].op == TC_ASM) {
                    expected++;
                }
            }
        }
    }
    object->has_asm = expected != 0u;
    if (expected == 0u) {
        return TC_IMPL_OK;
    }
    if (expected > SIZE_MAX / 2u || expected > UINT64_MAX / pair_size) {
        return fail(error, error_capacity, TC_IMPL_INTERNAL,
                    "raw asm source mapping is too large");
    }
    map_count = expected * 2u;
    for (u = 0u; u < object->section_count; u++) {
        const char *name = section_name(object, (uint16_t)u);
        if (name != NULL && strcmp(name, ".tc_asm_sources") == 0) {
            if (map_section != UINT16_MAX) {
                return fail(error, error_capacity, TC_IMPL_INTERNAL,
                            "duplicate raw asm source mapping section");
            }
            map_section = (uint16_t)u;
        }
    }
    if (map_section == UINT16_MAX) {
        return fail(error, error_capacity, TC_IMPL_INTERNAL,
                    "raw asm source mapping section is missing");
    }
    if (section_size(object, map_section) != (uint64_t)expected * pair_size) {
        return fail(error, error_capacity, TC_IMPL_INTERNAL,
                    "raw asm source mapping section has the wrong size");
    }
    for (u = 0u; u < object->reloc_count; u++) {
        if (object->relocs[u].target_section == map_section) {
            map_relocs++;
        }
    }
    if (map_relocs != map_count) {
        return fail(error, error_capacity, TC_IMPL_INTERNAL,
                    "raw asm source mapping is incomplete");
    }
    if (map_count > SIZE_MAX / sizeof(*map_by_offset) ||
        expected > SIZE_MAX / sizeof(*object->ranges)) {
        return fail(error, error_capacity, TC_IMPL_INTERNAL,
                    "raw asm source mapping is too large");
    }
    map_by_offset = (const TcAuditReloc **)calloc(map_count,
                                                 sizeof(*map_by_offset));
    object->ranges = (TcAuditRange *)calloc(expected, sizeof(TcAuditRange));
    if (map_by_offset == NULL || object->ranges == NULL) {
        free(map_by_offset);
        free(object->ranges);
        object->ranges = NULL;
        return fail(error, error_capacity, TC_IMPL_OOM,
                    "out of memory auditing raw asm ranges");
    }
    for (u = 0u; u < object->reloc_count; u++) {
        const TcAuditReloc *reloc = &object->relocs[u];
        size_t index;
        if (reloc->target_section != map_section) {
            continue;
        }
        if (reloc->offset % word_size != 0u ||
            reloc->offset / word_size >= (uint64_t)map_count) {
            invalid = "raw asm source mapping is invalid";
            goto fail;
        }
        index = (size_t)(reloc->offset / word_size);
        if (map_by_offset[index] != NULL) {
            invalid = "raw asm source mapping is invalid";
            goto fail;
        }
        map_by_offset[index] = reloc;
    }
    for (u = 0u; u < expected; u++) {
        const TcAuditReloc *start = map_by_offset[u * 2u];
        const TcAuditReloc *end = map_by_offset[u * 2u + 1u];
        const TcAuditSymbol *start_symbol;
        const TcAuditSymbol *end_symbol;
        if (start == NULL || end == NULL ||
            start->symbol >= object->symbol_count ||
            end->symbol >= object->symbol_count) {
            invalid = "raw asm source mapping is incomplete";
            goto fail;
        }
        start_symbol = &object->symbols[start->symbol];
        end_symbol = &object->symbols[end->symbol];
        if (start_symbol->shndx == 0u ||
            start_symbol->shndx != end_symbol->shndx ||
            start->addend < 0 || end->addend < 0) {
            invalid = "raw asm source mapping is invalid";
            goto fail;
        }
        if (start_symbol->type == 3u && end_symbol->type == 3u) {
            object->ranges[u].start = (uint64_t)start->addend;
            object->ranges[u].end = (uint64_t)end->addend;
        } else if (strncmp(start_symbol->name, ".Ltc_asm_", 9u) == 0 &&
                   strstr(start_symbol->name, "_raw_start") != NULL &&
                   strncmp(end_symbol->name, ".Ltc_asm_", 9u) == 0 &&
                   strstr(end_symbol->name, "_raw_end") != NULL) {
            object->ranges[u].start = start_symbol->value +
                                      (uint64_t)start->addend;
            object->ranges[u].end = end_symbol->value +
                                    (uint64_t)end->addend;
        } else {
            invalid = "raw asm source mapping is invalid";
            goto fail;
        }
        if (object->ranges[u].start > object->ranges[u].end) {
            invalid = "raw asm source mapping is invalid";
            goto fail;
        }
        object->ranges[u].section = start_symbol->shndx;
    }
    object->range_count = expected;
    if (expected > 1u) {
        qsort(object->ranges, expected, sizeof(*object->ranges),
              compare_audit_ranges);
    }
    for (u = 1u; u < expected; u++) {
        if (object->ranges[u - 1u].section == object->ranges[u].section &&
            object->ranges[u].start < object->ranges[u - 1u].end) {
            invalid = "raw asm source ranges overlap or are out of order";
            goto fail;
        }
    }
    free(map_by_offset);
    return TC_IMPL_OK;

fail:
    free(map_by_offset);
    free(object->ranges);
    object->ranges = NULL;
    object->range_count = 0u;
    return fail(error, error_capacity, impl, invalid);
}

static int is_managed_label(const char *name) {
    return strncmp(name, ".Ltc_asm_", 9u) == 0;
}

static int is_assembler_local(const char *name, uint8_t bind) {
    return bind == 0u && strncmp(name, ".L", 2u) == 0 &&
           strncmp(name, ".Ltc_", 5u) != 0;
}

static int asm_ident_char(unsigned char c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
           (c >= '0' && c <= '9') || c == '_';
}

static int slow_raw_text_has_symbol(const TcAuditObject *object,
                                    const char *name) {
    const TcIR *ir = object->ir;
    size_t name_length = strlen(name);
    size_t unit_index;
    if (!object->has_asm || ir == NULL || name_length < 2u ||
        strncmp(name, ".L", 2u) != 0) {
        return 0;
    }
    for (unit_index = 0u; unit_index < ir->nunits; unit_index++) {
        const TcUnit *unit = &ir->units[unit_index];
        size_t block_index;
        for (block_index = 0u; block_index < unit->nblocks; block_index++) {
            const TcBlock *block = &unit->blocks[block_index];
            size_t instr_index;
            for (instr_index = 0u; instr_index < block->n; instr_index++) {
                const TcInstr *instr = &block->instrs[instr_index];
                const TcInstrAux *aux;
                const char *text;
                size_t text_size;
                size_t i;
                if (instr->op != TC_ASM || instr->aux == NULL ||
                    instr->aux->kind != TC_INSTR_AUX_ASM) {
                    continue;
                }
                aux = instr->aux;
                text = aux->u.asm_body.text;
                text_size = aux->u.asm_body.text_size;
                if (text == NULL) {
                    continue;
                }
                for (i = 0u; i < text_size; i++) {
                    size_t start;
                    size_t end;
                    unsigned char previous = i == 0u ? 0u : (unsigned char)text[i - 1u];
                    if (text[i] != '.' || asm_ident_char(previous) ||
                        previous == '.' || previous == '$') {
                        continue;
                    }
                    start = i;
                    end = i + 1u;
                    while (end < text_size) {
                        unsigned char c = (unsigned char)text[end];
                        if (!asm_ident_char(c) && c != '.' && c != '$') {
                            break;
                        }
                        end++;
                    }
                    if (end - start == name_length &&
                        memcmp(text + start, name, name_length) == 0) {
                        return 1;
                    }
                }
            }
        }
    }
    return 0;
}

static int slow_raw_text_has_mapping_token(const TcAuditObject *object,
                                           const char *name, int definition) {
    const TcIR *ir = object->ir;
    size_t name_length = strlen(name);
    size_t unit_index;
    if (!object->has_asm || ir == NULL || name_length < 2u || name[0] != '$') {
        return 0;
    }
    for (unit_index = 0u; unit_index < ir->nunits; unit_index++) {
        const TcUnit *unit = &ir->units[unit_index];
        size_t block_index;
        for (block_index = 0u; block_index < unit->nblocks; block_index++) {
            const TcBlock *block = &unit->blocks[block_index];
            size_t instr_index;
            for (instr_index = 0u; instr_index < block->n; instr_index++) {
                const TcInstr *instr = &block->instrs[instr_index];
                const TcInstrAux *aux;
                const char *text;
                size_t text_size;
                size_t i;
                if (instr->op != TC_ASM || instr->aux == NULL ||
                    instr->aux->kind != TC_INSTR_AUX_ASM) {
                    continue;
                }
                aux = instr->aux;
                text = aux->u.asm_body.text;
                text_size = aux->u.asm_body.text_size;
                if (text == NULL) {
                    continue;
                }
                for (i = 0u; i < text_size; i++) {
                    size_t start;
                    size_t end;
                    unsigned char previous = i == 0u ? 0u : (unsigned char)text[i - 1u];
                    if (text[i] != '$' || asm_ident_char(previous) ||
                        previous == '.' || previous == '$') {
                        continue;
                    }
                    start = i;
                    end = i + 1u;
                    while (end < text_size) {
                        unsigned char c = (unsigned char)text[end];
                        if (!asm_ident_char(c) && c != '.' && c != '$') {
                            break;
                        }
                        end++;
                    }
                    if (end - start != name_length ||
                        memcmp(text + start, name, name_length) != 0) {
                        continue;
                    }
                    while (end < text_size &&
                           (text[end] == ' ' || text[end] == '\t')) {
                        end++;
                    }
                    if (definition) {
                        if (end < text_size && text[end] == ':') {
                            return 1;
                        }
                    } else if (end >= text_size || text[end] != ':') {
                        return 1;
                    }
                }
            }
        }
    }
    return 0;
}

static size_t raw_symbol_hash(const char *text, size_t length) {
    uint64_t hash = UINT64_C(1469598103934665603);
    size_t i;
    for (i = 0u; i < length; i++) {
        hash ^= (uint8_t)text[i];
        hash *= UINT64_C(1099511628211);
    }
    return (size_t)hash;
}

static int raw_symbol_token(const char *text, size_t size, size_t i,
                            size_t *start, size_t *end, int *definition) {
    unsigned char previous = i == 0u ? 0u : (unsigned char)text[i - 1u];
    size_t cursor;
    if (text[i] != '.' || i + 1u >= size || text[i + 1u] != 'L') {
        return 0;
    }
    if (asm_ident_char(previous) || previous == '.' || previous == '$') {
        return 0;
    }
    *start = i;
    *end = i + 1u;
    while (*end < size) {
        unsigned char c = (unsigned char)text[*end];
        if (!asm_ident_char(c) && c != '.' && c != '$') {
            break;
        }
        (*end)++;
    }
    cursor = *end;
    while (cursor < size && (text[cursor] == ' ' || text[cursor] == '\t')) {
        cursor++;
    }
    *definition = cursor < size && text[cursor] == ':';
    return 1;
}

static int next_raw_mapping_token(const char *text, size_t size, size_t *cursor,
                                  size_t *start, size_t *end, int *definition) {
    size_t i = *cursor;
    int line_start = 1;
    for (; i < size; i++) {
        char current = text[i];
        unsigned char previous;
        if (line_start && (current == ' ' || current == '\t')) {
            continue;
        }
        if (line_start && current == '#') {
            while (i < size && text[i] != '\n') {
                i++;
            }
            line_start = i < size && text[i] == '\n';
            continue;
        }
        line_start = 0;
        if (current == '/' && i + 1u < size && text[i + 1u] == '/') {
            i += 2u;
            while (i < size && text[i] != '\n') {
                i++;
            }
            line_start = i < size && text[i] == '\n';
            continue;
        }
        if (current == '/' && i + 1u < size && text[i + 1u] == '*') {
            i += 2u;
            while (i + 1u < size &&
                   !(text[i] == '*' && text[i + 1u] == '/')) {
                i++;
            }
            if (i + 1u < size) {
                i++;
            }
            continue;
        }
        if (current == '"' || current == '\'') {
            char quote = current;
            i++;
            while (i < size) {
                if (text[i] == '\\' && i + 1u < size) {
                    i += 2u;
                    continue;
                }
                if (text[i] == quote) {
                    break;
                }
                i++;
            }
            continue;
        }
        if (current == '\n') {
            line_start = 1;
            continue;
        }
        previous = i == 0u ? 0u : (unsigned char)text[i - 1u];
        if (current != '$' || asm_ident_char(previous) ||
            previous == '.' || previous == '$') {
            continue;
        }
        *start = i;
        *end = i + 1u;
        while (*end < size) {
            unsigned char c = (unsigned char)text[*end];
            if (!asm_ident_char(c) && c != '.' && c != '$') {
                break;
            }
            (*end)++;
        }
        {
            size_t after = *end;
            while (after < size && (text[after] == ' ' || text[after] == '\t')) {
                after++;
            }
            *definition = after < size && text[after] == ':';
        }
        *cursor = *end;
        return 1;
    }
    *cursor = size;
    return 0;
}

static void raw_symbol_insert(const TcAuditRawSymbol *symbols,
                              size_t *slots, size_t capacity, size_t index) {
    size_t slot = raw_symbol_hash(symbols[index].name, symbols[index].length) &
                  (capacity - 1u);
    while (slots[slot] != 0u) {
        slot = (slot + 1u) & (capacity - 1u);
    }
    slots[slot] = index + 1u;
}

static int raw_text_has_identifier(const TcAuditObject *object,
                                   const char *name) {
    const TcIR *ir = object->ir;
    size_t name_length = strlen(name);
    size_t unit_index;
    if (!object->has_asm || ir == NULL) {
        return 0;
    }
    for (unit_index = 0u; unit_index < ir->nunits; unit_index++) {
        const TcUnit *unit = &ir->units[unit_index];
        size_t block_index;
        for (block_index = 0u; block_index < unit->nblocks; block_index++) {
            const TcBlock *block = &unit->blocks[block_index];
            size_t instr_index;
            for (instr_index = 0u; instr_index < block->n; instr_index++) {
                const TcInstr *instr = &block->instrs[instr_index];
                const TcInstrAux *aux;
                const char *text;
                size_t text_size;
                size_t i;
                if (instr->op != TC_ASM || instr->aux == NULL ||
                    instr->aux->kind != TC_INSTR_AUX_ASM) {
                    continue;
                }
                aux = instr->aux;
                text = aux->u.asm_body.text;
                text_size = aux->u.asm_body.text_size;
                if (text == NULL) {
                    continue;
                }
                {
                    int line_start = 1;
                    for (i = 0u; i < text_size; i++) {
                        size_t start;
                        size_t end;
                        unsigned char previous;
                        char current = text[i];
                        if (line_start && (current == ' ' || current == '\t')) {
                            continue;
                        }
                        if (line_start && current == '#') {
                            while (i + 1u < text_size && text[i + 1u] != '\n') {
                                i++;
                            }
                            line_start = 0;
                            continue;
                        }
                        line_start = 0;
                        if (current == '/' && i + 1u < text_size &&
                            text[i + 1u] == '/') {
                            i += 2u;
                            while (i < text_size && text[i] != '\n') {
                                i++;
                            }
                            continue;
                        }
                        if (current == '/' && i + 1u < text_size &&
                            text[i + 1u] == '*') {
                            i += 2u;
                            while (i + 1u < text_size &&
                                   !(text[i] == '*' && text[i + 1u] == '/')) {
                                i++;
                            }
                            if (i + 1u < text_size) {
                                i++;
                            }
                            continue;
                        }
                        if (current == '"' || current == '\'') {
                            char quote = current;
                            i++;
                            while (i < text_size) {
                                if (text[i] == '\\' && i + 1u < text_size) {
                                    i += 2u;
                                    continue;
                                }
                                if (text[i] == quote) {
                                    break;
                                }
                                i++;
                            }
                            continue;
                        }
                        if (current == '\n') {
                            line_start = 1;
                            continue;
                        }
                        previous = i == 0u ? 0u : (unsigned char)text[i - 1u];
                        if (current != name[0] || asm_ident_char(previous) ||
                            previous == '.' || previous == '$') {
                            continue;
                        }
                        start = i;
                        end = i + 1u;
                        while (end < text_size) {
                            unsigned char c = (unsigned char)text[end];
                            if (!asm_ident_char(c) && c != '.' && c != '$') {
                                break;
                            }
                            end++;
                        }
                        if (end - start == name_length &&
                            memcmp(text + start, name, name_length) == 0) {
                            return 1;
                        }
                    }
                }
            }
        }
    }
    return 0;
}

static TcImplError build_raw_symbols(TcAuditObject *object, char *error,
                                     size_t error_capacity) {
    size_t count = 0u;
    size_t capacity = 1u;
    size_t index = 0u;
    size_t unit_index;
    if (!object->has_asm || object->ir == NULL) {
        object->raw_symbols_built = 1;
        return TC_IMPL_OK;
    }
    for (unit_index = 0u; unit_index < object->ir->nunits; unit_index++) {
        const TcUnit *unit = &object->ir->units[unit_index];
        size_t block_index;
        for (block_index = 0u; block_index < unit->nblocks; block_index++) {
            const TcBlock *block = &unit->blocks[block_index];
            size_t instr_index;
            for (instr_index = 0u; instr_index < block->n; instr_index++) {
                const TcInstr *instr = &block->instrs[instr_index];
                const TcInstrAux *aux;
                const char *text;
                size_t text_size;
                size_t i;
                if (instr->op != TC_ASM || instr->aux == NULL ||
                    instr->aux->kind != TC_INSTR_AUX_ASM) {
                    continue;
                }
                aux = instr->aux;
                text = aux->u.asm_body.text;
                text_size = aux->u.asm_body.text_size;
                if (text == NULL) {
                    continue;
                }
                for (i = 0u; i < text_size; i++) {
                    size_t start;
                    size_t end;
                    int definition;
                    if (raw_symbol_token(text, text_size, i, &start, &end,
                                         &definition)) {
                        if (count == SIZE_MAX) {
                            return fail(error, error_capacity,
                                        TC_IMPL_INTERNAL,
                                        "too many raw asm symbol tokens");
                        }
                        count++;
                        i = end - 1u;
                    }
                }
                {
                    size_t cursor = 0u;
                    size_t start;
                    size_t end;
                    int definition;
                    while (next_raw_mapping_token(text, text_size, &cursor,
                                                  &start, &end, &definition)) {
                        if (count == SIZE_MAX) {
                            return fail(error, error_capacity,
                                        TC_IMPL_INTERNAL,
                                        "too many raw asm symbol tokens");
                        }
                        count++;
                    }
                }
            }
        }
    }
    if (count == 0u) {
        object->raw_has_memset = raw_text_has_identifier(object, "memset");
        object->raw_has_memcpy = raw_text_has_identifier(object, "memcpy");
        object->raw_has_memmove = raw_text_has_identifier(object, "memmove");
        object->raw_symbols_built = 1;
        return TC_IMPL_OK;
    }
    if (count > SIZE_MAX / 2u) {
        return fail(error, error_capacity, TC_IMPL_INTERNAL,
                    "too many raw asm symbol tokens");
    }
    while (capacity < count * 2u) {
        if (capacity > SIZE_MAX / 2u) {
            return fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "raw asm symbol table is too large");
        }
        capacity *= 2u;
    }
    if (count > SIZE_MAX / sizeof(TcAuditRawSymbol) ||
        capacity > SIZE_MAX / sizeof(size_t)) {
        return fail(error, error_capacity, TC_IMPL_INTERNAL,
                    "raw asm symbol table is too large");
    }
    object->raw_symbols = (TcAuditRawSymbol *)malloc(
        count * sizeof(TcAuditRawSymbol));
    object->raw_slots = (size_t *)calloc(capacity, sizeof(size_t));
    object->raw_definition_slots = (size_t *)calloc(capacity, sizeof(size_t));
    if (object->raw_symbols == NULL || object->raw_slots == NULL ||
        object->raw_definition_slots == NULL) {
        free(object->raw_symbols);
        free(object->raw_slots);
        free(object->raw_definition_slots);
        object->raw_symbols = NULL;
        object->raw_slots = NULL;
        object->raw_definition_slots = NULL;
        return fail(error, error_capacity, TC_IMPL_OOM,
                    "out of memory indexing raw asm symbols");
    }
    object->raw_slot_capacity = capacity;
    for (unit_index = 0u; unit_index < object->ir->nunits; unit_index++) {
        const TcUnit *unit = &object->ir->units[unit_index];
        size_t block_index;
        for (block_index = 0u; block_index < unit->nblocks; block_index++) {
            const TcBlock *block = &unit->blocks[block_index];
            size_t instr_index;
            for (instr_index = 0u; instr_index < block->n; instr_index++) {
                const TcInstr *instr = &block->instrs[instr_index];
                const TcInstrAux *aux;
                const char *text;
                size_t text_size;
                size_t i;
                if (instr->op != TC_ASM || instr->aux == NULL ||
                    instr->aux->kind != TC_INSTR_AUX_ASM) {
                    continue;
                }
                aux = instr->aux;
                text = aux->u.asm_body.text;
                text_size = aux->u.asm_body.text_size;
                if (text == NULL) {
                    continue;
                }
                for (i = 0u; i < text_size; i++) {
                    size_t start;
                    size_t end;
                    int definition;
                    if (!raw_symbol_token(text, text_size, i, &start, &end,
                                          &definition)) {
                        continue;
                    }
                    object->raw_symbols[index].name = text + start;
                    object->raw_symbols[index].length = end - start;
                    raw_symbol_insert(object->raw_symbols, object->raw_slots,
                                      capacity, index);
                    if (definition) {
                        raw_symbol_insert(object->raw_symbols,
                                          object->raw_definition_slots,
                                          capacity, index);
                    }
                    index++;
                    i = end - 1u;
                }
                {
                    size_t cursor = 0u;
                    size_t start;
                    size_t end;
                    int definition;
                    while (next_raw_mapping_token(text, text_size, &cursor,
                                                  &start, &end, &definition)) {
                        object->raw_symbols[index].name = text + start;
                        object->raw_symbols[index].length = end - start;
                        raw_symbol_insert(object->raw_symbols, object->raw_slots,
                                          capacity, index);
                        if (definition) {
                            raw_symbol_insert(object->raw_symbols,
                                              object->raw_definition_slots,
                                              capacity, index);
                        }
                        index++;
                    }
                }
            }
        }
    }
    object->raw_symbol_count = index;
    object->raw_has_memset = raw_text_has_identifier(object, "memset");
    object->raw_has_memcpy = raw_text_has_identifier(object, "memcpy");
    object->raw_has_memmove = raw_text_has_identifier(object, "memmove");
    object->raw_symbols_built = 1;
    return TC_IMPL_OK;
}

static int raw_symbol_set_contains(const TcAuditObject *object,
                                   const size_t *slots, const char *name) {
    size_t length = strlen(name);
    size_t slot;
    if (slots == NULL) {
        return 0;
    }
    slot = raw_symbol_hash(name, length) & (object->raw_slot_capacity - 1u);
    while (slots[slot] != 0u) {
        const TcAuditRawSymbol *symbol =
            &object->raw_symbols[slots[slot] - 1u];
        if (symbol->length == length &&
            memcmp(symbol->name, name, length) == 0) {
            return 1;
        }
        slot = (slot + 1u) & (object->raw_slot_capacity - 1u);
    }
    return 0;
}

static int raw_text_has_symbol(const TcAuditObject *object, const char *name) {
    if (!object->raw_symbols_built) {
        return slow_raw_text_has_symbol(object, name);
    }
    return name[0] == '.' && name[1] == 'L' &&
           raw_symbol_set_contains(object, object->raw_slots, name);
}

static int raw_text_has_mapping_token(const TcAuditObject *object,
                                      const char *name, int definition) {
    if (!object->raw_symbols_built) {
        return slow_raw_text_has_mapping_token(object, name, definition);
    }
    return name[0] == '$' &&
           raw_symbol_set_contains(object,
                                   definition ? object->raw_definition_slots
                                              : object->raw_slots,
                                   name);
}

static int is_mapping_symbol(const TcAuditObject *object,
                             const TcAuditSymbol *symbol) {
    if (symbol->bind != 0u || symbol->type != 0u ||
        symbol->shndx == 0u || symbol->name[0] != '$') {
        return 0;
    }
    if (object->machine == TC_ELF_EM_AARCH64) {
        return strcmp(symbol->name, "$x") == 0 ||
               strcmp(symbol->name, "$d") == 0;
    }
    if (object->machine == TC_ELF_EM_ARM) {
        return strcmp(symbol->name, "$a") == 0 ||
               strcmp(symbol->name, "$t") == 0 ||
               strcmp(symbol->name, "$d") == 0;
    }
    if (object->machine == TC_ELF_EM_RISCV) {
        return strncmp(symbol->name, "$xrv", 4u) == 0;
    }
    return 0;
}

static int is_reserved_name(const char *name) {
    return strncmp(name, "tc_", 3u) == 0 ||
           strncmp(name, "__tc_", 5u) == 0 ||
           (name[0] == '.' && strncmp(name, ".L", 2u) != 0);
}

static int is_compiler_external_name(const char *name) {
    return strcmp(name, "memset") == 0 || strcmp(name, "memcpy") == 0 ||
           strcmp(name, "memmove") == 0;
}

static int raw_references_compiler_external(const TcAuditObject *object,
                                            const char *name) {
    if (strcmp(name, "memset") == 0) {
        return object->raw_has_memset;
    }
    if (strcmp(name, "memcpy") == 0) {
        return object->raw_has_memcpy;
    }
    if (strcmp(name, "memmove") == 0) {
        return object->raw_has_memmove;
    }
    return 0;
}

static int asm_external_name_valid(const char *name) {
    const unsigned char *p = (const unsigned char *)name;
    if (!((*p >= 'A' && *p <= 'Z') || (*p >= 'a' && *p <= 'z') || *p == '_')) {
        return 0;
    }
    p++;
    while (*p != 0u) {
        if (!((*p >= 'A' && *p <= 'Z') || (*p >= 'a' && *p <= 'z') ||
              (*p >= '0' && *p <= '9') || *p == '_' || *p == '.' || *p == '$')) {
            return 0;
        }
        p++;
    }
    return strncmp(name, "tc_", 3u) != 0 && strncmp(name, "__tc_", 5u) != 0;
}

static int validate_allowed(const char *const *allowed, size_t count,
                            char *error, size_t error_capacity) {
    size_t i;
    for (i = 0u; i < count; i++) {
        size_t j;
        if (allowed[i] == NULL || !asm_external_name_valid(allowed[i])) {
            return fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "invalid asm external-symbol descriptor");
        }
        for (j = 0u; j < i; j++) {
            if (strcmp(allowed[i], allowed[j]) == 0) {
                return fail(error, error_capacity, TC_IMPL_INTERNAL,
                            "duplicate asm external-symbol descriptor");
            }
        }
    }
    return TC_IMPL_OK;
}

static int allowed_symbol(const char *const *allowed, size_t count,
                          const char *name) {
    size_t i;
    for (i = 0u; i < count; i++) {
        if (strcmp(allowed[i], name) == 0) {
            return 1;
        }
    }
    return 0;
}

static const TcAuditRange *reloc_range(const TcAuditObject *object,
                                       const TcAuditReloc *reloc) {
    size_t low = 0u;
    size_t high = object->range_count;
    while (low < high) {
        size_t middle = low + (high - low) / 2u;
        const TcAuditRange *range = &object->ranges[middle];
        if (range->section < reloc->target_section ||
            (range->section == reloc->target_section &&
             range->end <= reloc->offset)) {
            low = middle + 1u;
        } else {
            high = middle;
        }
    }
    if (low < object->range_count) {
        const TcAuditRange *range = &object->ranges[low];
        if (range->section == reloc->target_section &&
            reloc->offset >= range->start && reloc->offset < range->end) {
            return range;
        }
    }
    return NULL;
}

static const TcAuditRange *symbol_range(const TcAuditObject *object,
                                        const TcAuditSymbol *symbol) {
    size_t low = 0u;
    size_t high = object->range_count;
    if (symbol->shndx == 0u) {
        return NULL;
    }
    while (low < high) {
        size_t middle = low + (high - low) / 2u;
        const TcAuditRange *range = &object->ranges[middle];
        if (range->section < symbol->shndx ||
            (range->section == symbol->shndx &&
             range->start <= symbol->value)) {
            low = middle + 1u;
        } else {
            high = middle;
        }
    }
    if (low != 0u) {
        const TcAuditRange *range = &object->ranges[low - 1u];
        if (range->section == symbol->shndx && range->start != range->end &&
            symbol->value >= range->start && symbol->value <= range->end) {
            return range;
        }
    }
    return NULL;
}

static TcImplError audit_symbols(TcAuditObject *object, char *error,
                                 size_t error_capacity) {
    size_t i;
    for (i = 0u; i < object->symbol_count; i++) {
        const TcAuditSymbol *symbol = &object->symbols[i];
        if (symbol->bind == 2u || symbol->bind == 3u) {
            return fail(error, error_capacity, TC_IMPL_UNAVAILABLE,
                        "raw weak/common symbol is not permitted");
        }
        if (symbol->name[0] != '\0' && symbol->shndx == 0xfff1u) {
            return fail(error, error_capacity, TC_IMPL_UNAVAILABLE,
                        "raw absolute symbol definition is not permitted");
        }
        if (symbol->name[0] == '\0' || symbol->shndx == 0u) {
            continue;
        }
        if (symbol_range(object, symbol) == NULL) {
            continue;
        }
        if (is_assembler_local(symbol->name, symbol->bind) &&
            raw_text_has_symbol(object, symbol->name)) {
            return fail(error, error_capacity, TC_IMPL_UNAVAILABLE,
                        "raw asm defines a non-managed local symbol");
        }
        if (is_mapping_symbol(object, symbol)) {
            if (raw_text_has_mapping_token(object, symbol->name, 1)) {
                return fail(error, error_capacity, TC_IMPL_UNAVAILABLE,
                            "raw asm defines a mapping symbol");
            }
            continue;
        }
        if (is_managed_label(symbol->name) || is_assembler_local(symbol->name,
                                                                 symbol->bind) ||
            symbol->type == 3u) {
            continue;
        }
        return fail(error, error_capacity, TC_IMPL_UNAVAILABLE,
                    "raw asm defines a non-managed symbol");
    }
    return TC_IMPL_OK;
}

static TcImplError audit_relocs(TcAuditObject *object,
                                const char *const *allowed,
                                size_t allowed_count, char *error,
                                size_t error_capacity) {
    size_t i;
    for (i = 0u; i < object->reloc_count; i++) {
        const TcAuditReloc *reloc = &object->relocs[i];
        const TcAuditSymbol *symbol;
        if (reloc->symbol >= object->symbol_count) {
            return fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "ELF relocation symbol is out of range");
        }
        symbol = &object->symbols[reloc->symbol];
        if (reloc->type == 51u) {
            if (object->machine != TC_ELF_EM_RISCV) {
                return fail(error, error_capacity, TC_IMPL_INTERNAL,
                            "unexpected relaxation relocation target");
            }
            continue;
        }
        if (reloc_range(object, reloc) == NULL) {
            if (symbol->shndx == 0u) {
                if (is_reserved_name(symbol->name)) {
                    continue;
                }
                if (is_compiler_external_name(symbol->name) &&
                    !raw_references_compiler_external(object, symbol->name)) {
                    continue;
                }
                return fail(error, error_capacity, TC_IMPL_INTERNAL,
                            "unattributed raw asm relocation");
            }
            continue;
        }
        if (symbol->type == 3u) {
            return fail(error, error_capacity, TC_IMPL_UNAVAILABLE,
                        "raw asm references a section symbol");
        }
        if (symbol->shndx == 0u) {
            if (is_reserved_name(symbol->name) ||
                !allowed_symbol(allowed, allowed_count, symbol->name)) {
                return fail(error, error_capacity, TC_IMPL_UNAVAILABLE,
                            "raw asm references a symbol outside the allowlist");
            }
            continue;
        }
        if (is_assembler_local(symbol->name, symbol->bind) &&
            raw_text_has_symbol(object, symbol->name)) {
            return fail(error, error_capacity, TC_IMPL_UNAVAILABLE,
                        "raw asm references a non-managed local symbol");
        }
        if (is_mapping_symbol(object, symbol)) {
            if (raw_text_has_mapping_token(object, symbol->name, 0)) {
                return fail(error, error_capacity, TC_IMPL_UNAVAILABLE,
                            "raw asm references a mapping symbol");
            }
            continue;
        }
        if (is_managed_label(symbol->name) ||
            is_assembler_local(symbol->name, symbol->bind)) {
            continue;
        }
        return fail(error, error_capacity, TC_IMPL_UNAVAILABLE,
                    "raw asm references a compiler-owned symbol");
    }
    return TC_IMPL_OK;
}

TcImplError tc_asm_audit_object_fd(int fd, const TcIR *ir,
                                   const char *const *allowed_symbols,
                                   size_t allowed_count,
                                   char *error, size_t error_capacity) {
    struct stat status;
    TcAuditObject object;
    TcImplError impl;
    size_t done = 0u;
    memset(&object, 0, sizeof(object));
    if (fd < 0 || ir == NULL ||
        (allowed_count != 0u && allowed_symbols == NULL)) {
        return fail(error, error_capacity, TC_IMPL_INTERNAL,
                    "invalid raw asm audit input");
    }
    object.ir = ir;
    impl = validate_allowed(allowed_symbols, allowed_count, error,
                            error_capacity);
    if (impl != TC_IMPL_OK) {
        return impl;
    }
    if (fstat(fd, &status) != 0 || status.st_size < 16 ||
        (uintmax_t)status.st_size > SIZE_MAX) {
        return fail(error, error_capacity, TC_IMPL_IO,
                    "cannot read relocatable object");
    }
    object.size = (size_t)status.st_size;
    object.data = (unsigned char *)malloc(object.size);
    if (object.data == NULL) {
        return fail(error, error_capacity, TC_IMPL_OOM,
                    "out of memory auditing relocatable object");
    }
    while (done < object.size) {
        ssize_t count = pread(fd, object.data + done, object.size - done,
                              (off_t)done);
        if (count < 0) {
            impl = fail(error, error_capacity, TC_IMPL_IO,
                        "cannot read relocatable object");
            goto done;
        }
        if (count == 0) {
            impl = fail(error, error_capacity, TC_IMPL_IO,
                        "truncated relocatable object");
            goto done;
        }
        done += (size_t)count;
    }
    if (memcmp(object.data, "\177ELF", 4u) != 0 || object.data[5] != 1u ||
        (object.data[4] != 1u && object.data[4] != 2u)) {
        impl = fail(error, error_capacity, TC_IMPL_INTERNAL,
                    "AOT object is not little-endian ELF");
        goto done;
    }
    object.wide = object.data[4] == 2u;
    if (object.wide) {
        uint64_t offset;
        if (object.size < 64u) {
            impl = fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "truncated ELF64 header");
            goto done;
        }
        object.machine = read_u16(object.data + 18u);
        offset = read_u64(object.data + 40u);
        object.section_entry_size = read_u16(object.data + 58u);
        object.section_count = read_u16(object.data + 60u);
        object.section_names = read_u16(object.data + 62u);
        if (object.section_entry_size < 64u || object.section_count == 0u ||
            offset > object.size ||
            (uint64_t)object.section_count * object.section_entry_size >
                object.size - offset) {
            impl = fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "invalid ELF64 section table");
            goto done;
        }
        object.section_offset = offset;
    } else {
        uint64_t offset;
        if (object.size < 52u) {
            impl = fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "truncated ELF32 header");
            goto done;
        }
        object.machine = read_u16(object.data + 18u);
        offset = read_u32(object.data + 32u);
        object.section_entry_size = read_u16(object.data + 46u);
        object.section_count = read_u16(object.data + 48u);
        object.section_names = read_u16(object.data + 50u);
        if (object.section_entry_size < 40u || object.section_count == 0u ||
            offset > object.size ||
            (uint64_t)object.section_count * object.section_entry_size >
                object.size - offset) {
            impl = fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "invalid ELF32 section table");
            goto done;
        }
        object.section_offset = offset;
    }
    impl = parse_symbols(&object, error, error_capacity);
    if (impl != TC_IMPL_OK) {
        goto done;
    }
    impl = parse_relocs(&object, error, error_capacity);
    if (impl != TC_IMPL_OK) {
        goto done;
    }
    impl = build_ranges(&object, ir, error, error_capacity);
    if (impl != TC_IMPL_OK) {
        goto done;
    }
    impl = build_raw_symbols(&object, error, error_capacity);
    if (impl != TC_IMPL_OK) {
        goto done;
    }
    impl = audit_symbols(&object, error, error_capacity);
    if (impl != TC_IMPL_OK) {
        goto done;
    }
    impl = audit_relocs(&object, allowed_symbols, allowed_count, error,
                        error_capacity);

done:
    free(object.raw_symbols);
    free(object.raw_slots);
    free(object.raw_definition_slots);
    free(object.ranges);
    free(object.relocs);
    free(object.symbols);
    free(object.data);
    return impl;
}
