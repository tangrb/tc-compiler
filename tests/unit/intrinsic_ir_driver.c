/* Private test driver for frozen 0.0.50 intrinsic-IR descriptors. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "backend/aarch64/emit.h"
#include "backend/arm32/emit.h"
#include "backend/riscv32/emit.h"
#include "contract/contract.h"
#include "driver/cli.h"
#include "ir/intrinsic.h"
#include "runtime/alloc.h"
#include "runtime/profile.h"
#include "vm/vm.h"

#define DRIVER_MAGIC "TCIRv1\0\0"
#define DRIVER_NAME_CAP 256u

typedef struct {
    uint8_t bytes[4096];
    size_t length;
} Capture;

static int read_exact(FILE *file, void *out, size_t size) {
    return fread(out, 1u, size, file) == size;
}

static int read_u32(FILE *file, uint32_t *out) {
    uint8_t bytes[4];
    if (!read_exact(file, bytes, sizeof(bytes))) {
        return 0;
    }
    *out = (uint32_t)bytes[0] | ((uint32_t)bytes[1] << 8) |
           ((uint32_t)bytes[2] << 16) | ((uint32_t)bytes[3] << 24);
    return 1;
}

static int read_u64(FILE *file, uint64_t *out) {
    uint8_t bytes[8];
    if (!read_exact(file, bytes, sizeof(bytes))) {
        return 0;
    }
    *out = (uint64_t)bytes[0] | ((uint64_t)bytes[1] << 8) |
           ((uint64_t)bytes[2] << 16) | ((uint64_t)bytes[3] << 24) |
           ((uint64_t)bytes[4] << 32) | ((uint64_t)bytes[5] << 40) |
           ((uint64_t)bytes[6] << 48) | ((uint64_t)bytes[7] << 56);
    return 1;
}

static int capture_write(void *ctx, const uint8_t *bytes, size_t size) {
    Capture *capture = (Capture *)ctx;
    if (size > sizeof(capture->bytes) - capture->length) {
        return -1;
    }
    memcpy(capture->bytes + capture->length, bytes, size);
    capture->length += size;
    return 0;
}

static int capture_flush(void *ctx) {
    (void)ctx;
    return 0;
}

static int empty_read(void *ctx, uint8_t *buf, size_t cap, size_t *size,
                      TcIoStatus *status) {
    (void)ctx;
    (void)buf;
    (void)cap;
    *size = 0u;
    *status = TC_IO_EOF;
    return 0;
}

static void ignore_trap(void *ctx, TcErrorKind kind, int line) {
    (void)ctx;
    (void)kind;
    (void)line;
}

static int select_profile(uint32_t id, TcPlatformProfile *profile) {
    switch (id) {
    case 0u:
        return tc_profile_init_aarch64_linux_user(profile);
    case 1u:
        return tc_profile_init_aarch64_baremetal(profile);
    case 2u:
        return tc_profile_init_arm32_baremetal(profile);
    case 3u:
        return tc_profile_init_riscv32_baremetal(profile);
    case 4u:
        return tc_profile_init_generic_w32(profile);
    case 5u:
        return tc_profile_init_aarch64_linux_user(profile);
    default:
        return 0;
    }
}

static const TcType *descriptor_type(TcTypeTable *types, uint32_t tag) {
    if (tag == (uint32_t)TC_TY_PTR) {
        return tc_type_ptr_find(types, tc_type_scalar(types, TC_TY_U8));
    }
    if (tag >= (uint32_t)TC_TY_COUNT) {
        return NULL;
    }
    return tc_type_scalar(types, (TcTypeTag)tag);
}

typedef struct {
    uint32_t profile_id;
    uint32_t intrinsic_id;
    uint32_t nparams;
    uint32_t flags;
    uint32_t tags[4];
    uint64_t bits[4];
    char names[4][DRIVER_NAME_CAP];
} DriverDescriptor;

typedef struct {
    TcPlatformProfile profile;
    TcTypeTable *types;
    TcIntrinsicSignature signature;
    TcModule module;
    TcUnit unit;
    TcBlock block;
    TcInstr instrs[2];
    TcInstrAux aux;
    TcInstrAux exit_aux;
    TcArg args[4];
    TcArg exit_args[1];
    TcIR ir;
} BuiltIR;

static int read_descriptor(FILE *file, DriverDescriptor *descriptor) {
    static const uint8_t magic[8] = {'T', 'C', 'I', 'R', 'v', '1', 0u, 0u};
    uint8_t observed[8];
    uint32_t i;
    memset(descriptor, 0, sizeof(*descriptor));
    if (!read_exact(file, observed, sizeof(observed)) ||
        memcmp(observed, magic, sizeof(observed)) != 0 ||
        !read_u32(file, &descriptor->profile_id) ||
        !read_u32(file, &descriptor->intrinsic_id) ||
        !read_u32(file, &descriptor->nparams) ||
        !read_u32(file, &descriptor->flags) ||
        descriptor->profile_id > 5u ||
        descriptor->intrinsic_id >= (uint32_t)TC_INTRINSIC_ID_COUNT ||
        descriptor->nparams > 4u) {
        return 0;
    }
    for (i = 0u; i < descriptor->nparams; i++) {
        uint32_t name_length;
        if (!read_u32(file, &descriptor->tags[i]) ||
            !read_u64(file, &descriptor->bits[i]) ||
            !read_u32(file, &name_length) ||
            name_length >= DRIVER_NAME_CAP ||
            !read_exact(file, descriptor->names[i], name_length)) {
            return 0;
        }
        descriptor->names[i][name_length] = '\0';
        if (descriptor->tags[i] == (uint32_t)TC_TY_PTR && name_length == 0u) {
            return 0;
        }
    }
    return fgetc(file) == EOF && !ferror(file);
}

static int build_ir(const DriverDescriptor *descriptor, BuiltIR *built) {
    uint32_t i;
    memset(built, 0, sizeof(*built));
    if (!select_profile(descriptor->profile_id, &built->profile)) {
        return 0;
    }
    built->profile.checked_build = (descriptor->flags & 1u) != 0u;
    built->types = tc_type_table_create(tc_allocator_libc());
    if (built->types == NULL ||
        tc_intrinsic_prepare_types(built->types) != TC_IMPL_OK ||
        !tc_type_table_freeze(built->types) ||
        tc_intrinsic_resolve(built->types,
                             (TcIntrinsicId)descriptor->intrinsic_id,
                             &built->signature) != TC_IMPL_OK) {
        return 0;
    }
    built->module.id = 0u;
    built->module.path = "intrinsic.tc";
    built->aux.kind = TC_INSTR_AUX_INTRINSIC;
    built->aux.u.intrinsic.id = (TcIntrinsicId)descriptor->intrinsic_id;
    for (i = 0u; i < descriptor->nparams; i++) {
        const TcType *type = descriptor_type(built->types, descriptor->tags[i]);
        if (type == NULL) {
            return 0;
        }
        built->args[i].value.kind = TC_OP_CONST;
        built->args[i].value.konst.type = type;
        built->args[i].value.konst.bits = descriptor->bits[i];
        if (descriptor->tags[i] == (uint32_t)TC_TY_PTR) {
            built->args[i].name = descriptor->names[i];
        }
    }
    memset(&built->instrs[0], 0, sizeof(built->instrs[0]));
    built->instrs[0].op = TC_INTRINSIC;
    built->instrs[0].mode = TC_STRICT;
    built->instrs[0].type = built->signature.result;
    built->instrs[0].dst.kind = TC_OP_DISCARD;
    built->instrs[0].args = built->args;
    built->instrs[0].nargs = descriptor->nparams;
    built->instrs[0].aux = &built->aux;
    built->instrs[0].span.file = "intrinsic.tc";
    built->instrs[0].span.line = 1u;
    built->instrs[0].span.column = 1u;
    built->block.id = 0u;
    built->block.instrs = built->instrs;
    built->block.n = 1u;
    if (!built->signature.terminator) {
        built->exit_aux.kind = TC_INSTR_AUX_INTRINSIC;
        built->exit_aux.u.intrinsic.id = TC_INTR_RT_PLATFORM_EXIT;
        built->exit_args[0].value.kind = TC_OP_CONST;
        built->exit_args[0].value.konst.type =
            tc_type_scalar(built->types, TC_TY_U32);
        built->exit_args[0].value.konst.bits = 0u;
        memset(&built->instrs[1], 0, sizeof(built->instrs[1]));
        built->instrs[1].op = TC_INTRINSIC;
        built->instrs[1].mode = TC_STRICT;
        built->instrs[1].type = tc_type_scalar(built->types, TC_TY_VOID);
        built->instrs[1].dst.kind = TC_OP_DISCARD;
        built->instrs[1].args = built->exit_args;
        built->instrs[1].nargs = 1u;
        built->instrs[1].aux = &built->exit_aux;
        built->instrs[1].span = built->instrs[0].span;
        built->block.n = 2u;
    }
    built->unit.func_id = TC_UNIT_TOP_LEVEL;
    built->unit.blocks = &built->block;
    built->unit.nblocks = 1u;
    built->unit.entry = 0u;
    built->ir.types = built->types;
    built->ir.modules = &built->module;
    built->ir.nmodules = 1u;
    built->ir.units = &built->unit;
    built->ir.nunits = 1u;
    built->ir.profile = &built->profile;
    return 1;
}

static void destroy_ir(BuiltIR *built) {
    if (built->types != NULL) {
        tc_type_table_destroy(built->types);
        built->types = NULL;
    }
}

static int run_vm(BuiltIR *built) {
    Capture capture;
    TcIoSink sink;
    TcIoSrc source;
    TcIo io;
    TcTrapHandler trap;
    TcVmResult result;
    TcVmStatus status;
    TcImplError impl = TC_IMPL_OK;
    size_t i;
    memset(&capture, 0, sizeof(capture));
    sink.write = capture_write;
    sink.flush = capture_flush;
    sink.ctx = &capture;
    source.read = empty_read;
    source.ctx = NULL;
    io.out = &sink;
    io.in = &source;
    trap.trap = ignore_trap;
    trap.ctx = NULL;
    built->profile.io = &io;
    built->profile.alloc = (TcAllocator *)tc_allocator_libc();
    built->profile.trap = &trap;
    if (tc_profile_validate_runtime(&built->profile) != TC_PROFILE_OK) {
        return tc_impl_error_exit(TC_IMPL_INTERNAL);
    }
    memset(&result, 0, sizeof(result));
    status = tc_vm_run(&built->ir, &built->profile, &result, &impl);
    printf("status=%d impl=%d trapped=%d kind=%u span=%s:%u:%u stdout_hex=",
           (int)status, (int)impl, result.trapped,
           result.trapped ? (unsigned)result.kind : 0u,
           result.span.file != NULL ? result.span.file : "-",
           (unsigned)result.span.line, (unsigned)result.span.column);
    for (i = 0u; i < capture.length; i++) {
        printf("%02x", (unsigned)capture.bytes[i]);
    }
    printf("\n");
    return tc_impl_error_exit(impl);
}

static int emit_status_exit(int status, int internal, int unavailable,
                            int oom, int io) {
    if (status == 0) {
        return 0;
    }
    if (status == internal) {
        return tc_impl_error_exit(TC_IMPL_INTERNAL);
    }
    if (status == oom) {
        return tc_impl_error_exit(TC_IMPL_OOM);
    }
    if (status == io || status == unavailable) {
        return tc_impl_error_exit(TC_IMPL_IO);
    }
    return tc_impl_error_exit(TC_IMPL_INTERNAL);
}

static int run_asm(BuiltIR *built, const char *path) {
    FILE *output = fopen(path, "wb");
    char error[256];
    int status;
    if (output == NULL) {
        return tc_impl_error_exit(TC_IMPL_IO);
    }
    error[0] = '\0';
    if (built->profile.target != NULL &&
        strcmp(built->profile.target->name, "aarch64-linux-user") == 0) {
        status = (int)tc_aarch64_emit_asm(output, &built->ir, &built->profile,
                                          built->profile.target, NULL, error,
                                          sizeof(error), NULL, NULL);
        status = emit_status_exit(status, (int)TC_AARCH64_EMIT_INTERNAL,
                                  (int)TC_AARCH64_EMIT_UNSUPPORTED,
                                  (int)TC_AARCH64_EMIT_OOM,
                                  (int)TC_AARCH64_EMIT_IO);
    } else if (built->profile.target != NULL &&
               strcmp(built->profile.target->name,
                      "aarch64-baremetal") == 0) {
        status = (int)tc_aarch64_emit_asm(output, &built->ir, &built->profile,
                                          built->profile.target, NULL, error,
                                          sizeof(error), NULL, NULL);
        status = emit_status_exit(status, (int)TC_AARCH64_EMIT_INTERNAL,
                                  (int)TC_AARCH64_EMIT_UNSUPPORTED,
                                  (int)TC_AARCH64_EMIT_OOM,
                                  (int)TC_AARCH64_EMIT_IO);
    } else if (built->profile.target != NULL &&
               strcmp(built->profile.target->name, "arm32-baremetal") == 0) {
        status = (int)tc_arm32_emit_asm(output, &built->ir, &built->profile,
                                        built->profile.target, NULL, error,
                                        sizeof(error), NULL, NULL);
        status = emit_status_exit(status, (int)TC_ARM32_EMIT_INTERNAL,
                                  (int)TC_ARM32_EMIT_UNSUPPORTED,
                                  (int)TC_ARM32_EMIT_OOM,
                                  (int)TC_ARM32_EMIT_IO);
    } else if (built->profile.target != NULL &&
               strcmp(built->profile.target->name,
                      "riscv32-baremetal") == 0) {
        status = (int)tc_riscv32_emit_asm(output, &built->ir, &built->profile,
                                          built->profile.target, NULL, error,
                                          sizeof(error), NULL, NULL);
        status = emit_status_exit(status, (int)TC_RISCV32_EMIT_INTERNAL,
                                  (int)TC_RISCV32_EMIT_UNSUPPORTED,
                                  (int)TC_RISCV32_EMIT_OOM,
                                  (int)TC_RISCV32_EMIT_IO);
    } else {
        status = tc_impl_error_exit(TC_IMPL_UNAVAILABLE);
    }
    if (fclose(output) != 0 && status == 0) {
        status = tc_impl_error_exit(TC_IMPL_IO);
    }
    if (status != 0) {
        remove(path);
    }
    if (status != 0 && error[0] != '\0') {
        fprintf(stderr, "intrinsic IR emit: %s\n", error);
    }
    return status;
}

int main(int argc, char **argv) {
    DriverDescriptor descriptor;
    BuiltIR built;
    FILE *input;
    int status = 0;
    if (argc != 3) {
        return tc_impl_error_exit(TC_IMPL_USAGE);
    }
    input = fopen(argv[1], "rb");
    if (input == NULL) {
        return tc_impl_error_exit(TC_IMPL_IO);
    }
    if (!read_descriptor(input, &descriptor)) {
        fclose(input);
        return tc_impl_error_exit(TC_IMPL_INTERNAL);
    }
    fclose(input);
    memset(&built, 0, sizeof(built));
    if (!build_ir(&descriptor, &built)) {
        destroy_ir(&built);
        return tc_impl_error_exit(TC_IMPL_INTERNAL);
    }
    if (strcmp(argv[2], "--validate") == 0) {
        int valid = tc_instr_validate(&built.instrs[0]);
        if (valid && built.instrs[0].op == TC_INTRINSIC &&
            (built.instrs[0].aux->u.intrinsic.id == TC_INTR_RT_IO_WRITE_INT ||
             built.instrs[0].aux->u.intrinsic.id == TC_INTR_RT_IO_WRITE_F32 ||
             built.instrs[0].aux->u.intrinsic.id == TC_INTR_RT_IO_WRITE_F64) &&
            built.instrs[0].args[2].value.kind == TC_OP_CONST) {
            valid = tc_intrinsic_bits_valid(
                built.instrs[0].aux->u.intrinsic.id,
                (uint32_t)built.instrs[0].args[0].value.konst.bits,
                built.instrs[0].args[2].value.konst.bits,
                built.profile.addr_width);
        }
        if (!valid) {
            status = tc_impl_error_exit(TC_IMPL_INTERNAL);
        } else {
            printf("valid=1\n");
        }
    } else if (strcmp(argv[2], "--vm") == 0) {
        status = run_vm(&built);
    } else if (strncmp(argv[2], "--asm=", 6u) == 0) {
        status = run_asm(&built, argv[2] + 6u);
    } else {
        status = tc_impl_error_exit(TC_IMPL_USAGE);
    }
    destroy_ir(&built);
    return status;
}
