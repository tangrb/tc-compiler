/* Private test driver for the 0.0.50 asm external-symbol descriptor. */
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#include "backend/common/asm_audit.h"
#include "contract/contract.h"
#include "driver/cli.h"
#include "driver/frontend_driver.h"
#include "driver/profile_select.h"

int main(int argc, char **argv) {
    const char *symbols[64];
    size_t symbol_count = 0u;
    const char *audit_object = NULL;
    const char *audit_raw_text = NULL;
    char *filtered[256];
    int filtered_count = 1;
    int i;
    const char *violation;
    TcPlatformProfile profile;
    TcCliOptions options;
    TcCliParseResult parsed;
    filtered[0] = argv[0];
    tc_cli_ignore_sigpipe();
    tc_cli_reduce_protocol_init();
    if (tc_cli_reduce_protocol_failed()) {
        return tc_impl_error_exit(TC_IMPL_IO);
    }
    for (i = 1; i < argc; i++) {
        const char prefix[] = "--allow-symbol=";
        if (strncmp(argv[i], prefix, sizeof(prefix) - 1u) == 0) {
            const char *name = argv[i] + sizeof(prefix) - 1u;
            if (name[0] == '\0' || symbol_count == sizeof(symbols) / sizeof(symbols[0]) ||
                filtered_count >= (int)(sizeof(filtered) / sizeof(filtered[0])) - 1) {
                return TC_EXIT_INTERNAL;
            }
            symbols[symbol_count++] = name;
        } else if (strncmp(argv[i], "--audit-object=", 15u) == 0) {
            audit_object = argv[i] + 15u;
        } else if (strncmp(argv[i], "--audit-raw-text=", 17u) == 0) {
            audit_raw_text = argv[i] + 17u;
        } else {
            if (filtered_count >= (int)(sizeof(filtered) / sizeof(filtered[0])) - 1) {
                return TC_EXIT_INTERNAL;
            }
            filtered[filtered_count++] = argv[i];
        }
    }
    filtered[filtered_count] = NULL;
    if (audit_object != NULL) {
        TcInstr instr;
        TcInstrAux aux;
        TcBlock block;
        TcUnit unit;
        TcIR ir;
        char error[256];
        TcImplError impl;
        int fd = open(audit_object, O_RDONLY);
        if (fd < 0) {
            return TC_EXIT_UNAVAILABLE;
        }
        memset(&instr, 0, sizeof(instr));
        memset(&aux, 0, sizeof(aux));
        memset(&block, 0, sizeof(block));
        memset(&unit, 0, sizeof(unit));
        memset(&ir, 0, sizeof(ir));
        instr.op = TC_ASM;
        if (audit_raw_text != NULL) {
            aux.kind = TC_INSTR_AUX_ASM;
            aux.u.asm_body.text = audit_raw_text;
            aux.u.asm_body.text_size = strlen(audit_raw_text);
            instr.aux = &aux;
        }
        block.instrs = &instr;
        block.n = 1u;
        unit.blocks = &block;
        unit.nblocks = 1u;
        ir.units = &unit;
        ir.nunits = 1u;
        impl = tc_asm_audit_object_fd(fd, &ir, symbols, symbol_count,
                                      error, sizeof(error));
        close(fd);
        if (impl != TC_IMPL_OK) {
            fprintf(stderr, "asm audit: %s\n", error);
        }
        return tc_impl_error_exit(impl);
    }
    violation = tc_contract_check();
    if (violation != NULL) {
        fprintf(stderr, "tc-asm-allowlist-test: tc_error_internal: %s\n", violation);
        return tc_impl_error_exit(TC_IMPL_INTERNAL);
    }
    tc_cli_options_init(&options);
    parsed = tc_cli_parse(filtered_count, filtered, &options, "tc-aot");
    if (parsed != TC_CLI_PARSE_OK) {
        if (parsed == TC_CLI_PARSE_IO) {
            return tc_impl_error_exit(TC_IMPL_IO);
        }
        return tc_driver_report_cli_error("tc-aot", &options);
    }
    if (options.help || options.version) {
        return tc_driver_cli_guard(&options);
    }
    if (!tc_driver_select_profile(options.profile_name, &profile)) {
        return tc_driver_cli_guard(&options);
    }
    return tc_driver_frontend_with_asm_symbols("tc-aot", &options, symbols,
                                               symbol_count);
}
