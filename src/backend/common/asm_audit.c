#include "backend/common/asm_audit.h"

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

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
            }
            reloc->type = object->wide ? (uint32_t)(info & UINT32_MAX)
                                       : (uint32_t)(info & 0xffu);
            reloc->symbol = (uint32_t)(base + (size_t)symbol_index);
            reloc->target_section = target;
        }
    }
    return TC_IMPL_OK;
}

static int build_ranges(TcAuditObject *object, const TcIR *ir,
                        char *error, size_t error_capacity) {
    size_t expected = 0u;
    size_t u;
    uint16_t map_section = UINT16_MAX;
    size_t map_relocs = 0u;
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
    if (section_size(object, map_section) !=
        expected * (object->wide ? 16u : 8u)) {
        return fail(error, error_capacity, TC_IMPL_INTERNAL,
                    "raw asm source mapping section has the wrong size");
    }
    for (u = 0u; u < object->reloc_count; u++) {
        if (object->relocs[u].target_section == map_section) {
            map_relocs++;
        }
    }
    if (map_relocs != expected * 2u) {
        return fail(error, error_capacity, TC_IMPL_INTERNAL,
                    "raw asm source mapping is incomplete");
    }
    object->ranges = (TcAuditRange *)calloc(expected, sizeof(TcAuditRange));
    if (object->ranges == NULL) {
        return fail(error, error_capacity, TC_IMPL_OOM,
                    "out of memory auditing raw asm ranges");
    }
    for (u = 0u; u < expected; u++) {
        uint64_t pair_size = object->wide ? 16u : 8u;
        uint64_t word_size = object->wide ? 8u : 4u;
        uint64_t start_offset = u * pair_size;
        const TcAuditReloc *start = NULL;
        const TcAuditReloc *end = NULL;
        size_t j;
        for (j = 0u; j < object->reloc_count; j++) {
            const TcAuditReloc *reloc = &object->relocs[j];
            if (reloc->target_section != map_section) {
                continue;
            }
            if (reloc->offset == start_offset) {
                start = reloc;
            } else if (reloc->offset == start_offset + word_size) {
                end = reloc;
            }
        }
        if (start == NULL || end == NULL ||
            start->symbol >= object->symbol_count ||
            end->symbol >= object->symbol_count) {
            free(object->ranges);
            object->ranges = NULL;
            return fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "raw asm source mapping is incomplete");
        }
        {
            const TcAuditSymbol *start_symbol = &object->symbols[start->symbol];
            const TcAuditSymbol *end_symbol = &object->symbols[end->symbol];
            if (start_symbol->shndx == 0u ||
                start_symbol->shndx != end_symbol->shndx ||
                start->addend < 0 || end->addend < 0) {
                free(object->ranges);
                object->ranges = NULL;
                return fail(error, error_capacity, TC_IMPL_INTERNAL,
                            "raw asm source mapping is invalid");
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
                free(object->ranges);
                object->ranges = NULL;
                return fail(error, error_capacity, TC_IMPL_INTERNAL,
                            "raw asm source mapping is invalid");
            }
            if (object->ranges[u].start > object->ranges[u].end) {
                free(object->ranges);
                object->ranges = NULL;
                return fail(error, error_capacity, TC_IMPL_INTERNAL,
                            "raw asm source mapping is invalid");
            }
            object->ranges[u].section = start_symbol->shndx;
        }
    }
    for (u = 1u; u < expected; u++) {
        if (object->ranges[u - 1u].section == object->ranges[u].section &&
            object->ranges[u].start < object->ranges[u - 1u].end) {
            free(object->ranges);
            object->ranges = NULL;
            return fail(error, error_capacity, TC_IMPL_INTERNAL,
                        "raw asm source ranges overlap or are out of order");
        }
    }
    object->range_count = expected;
    return TC_IMPL_OK;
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

static int raw_text_has_symbol(const TcAuditObject *object, const char *name) {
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

static int is_mapping_symbol(const TcAuditSymbol *symbol) {
    return symbol->bind == 0u && symbol->type == 0u &&
           symbol->shndx != 0u && symbol->name[0] == '$';
}

static int is_reserved_name(const char *name) {
    return strncmp(name, "tc_", 3u) == 0 ||
           strncmp(name, "__tc_", 5u) == 0 ||
           (name[0] == '.' && strncmp(name, ".L", 2u) != 0);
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
    size_t i;
    for (i = 0u; i < object->range_count; i++) {
        const TcAuditRange *range = &object->ranges[i];
        if (range->section == reloc->target_section &&
            reloc->offset >= range->start && reloc->offset < range->end) {
            return range;
        }
    }
    return NULL;
}

static const TcAuditRange *symbol_range(const TcAuditObject *object,
                                        const TcAuditSymbol *symbol) {
    size_t i;
    if (symbol->shndx == 0u) {
        return NULL;
    }
    for (i = 0u; i < object->range_count; i++) {
        const TcAuditRange *range = &object->ranges[i];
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
        if (is_managed_label(symbol->name) || is_assembler_local(symbol->name,
                                                                 symbol->bind) ||
            is_mapping_symbol(symbol) || symbol->type == 3u) {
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
        if (reloc_range(object, reloc) == NULL) {
            continue;
        }
        symbol = &object->symbols[reloc->symbol];
        if (reloc->type == 51u) {
            if (object->machine != 243u) {
                return fail(error, error_capacity, TC_IMPL_INTERNAL,
                            "unexpected relaxation relocation target");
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
        if (is_managed_label(symbol->name) ||
            is_assembler_local(symbol->name, symbol->bind) ||
            is_mapping_symbol(symbol)) {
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
    impl = audit_symbols(&object, error, error_capacity);
    if (impl != TC_IMPL_OK) {
        goto done;
    }
    impl = audit_relocs(&object, allowed_symbols, allowed_count, error,
                        error_capacity);

done:
    free(object.ranges);
    free(object.relocs);
    free(object.symbols);
    free(object.data);
    return impl;
}
