#include "ir/asm.h"

#include <string.h>

const char *tc_asm_target_name(TcAsmTarget target) {
    switch (target) {
    case TC_ASM_AARCH64:
        return "aarch64";
    case TC_ASM_ARM32:
        return "arm32";
    case TC_ASM_RISCV32:
        return "riscv32";
    default:
        return NULL;
    }
}

int tc_asm_target_parse(const char *name, TcAsmTarget *out) {
    if (name == NULL || out == NULL) {
        return 0;
    }
    if (strcmp(name, "aarch64") == 0) {
        *out = TC_ASM_AARCH64;
        return 1;
    }
    if (strcmp(name, "arm32") == 0) {
        *out = TC_ASM_ARM32;
        return 1;
    }
    if (strcmp(name, "riscv32") == 0) {
        *out = TC_ASM_RISCV32;
        return 1;
    }
    return 0;
}
