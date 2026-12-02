/* Host-only allocator injection probe for runtime arena capacity measurements. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "frontend/num.h"
#include "ir/type.h"
#include "runtime/input.h"

typedef struct ProbeState ProbeState;

typedef struct {
    size_t size;
    ProbeState *owner;
} Allocation;

struct ProbeState {
    size_t current;
    size_t peak;
    size_t allocations;
};

typedef struct {
    const unsigned char *data;
    size_t size;
    size_t pos;
    size_t pause_at;
    int paused;
} Source;

static ProbeState integer_probe;
static ProbeState float_probe;
static const char *probe_profile;

static void *probe_alloc(void *ctx, size_t size) {
    ProbeState *probe = (ProbeState *)ctx;
    Allocation *allocation;
    allocation = (Allocation *)malloc(sizeof(*allocation) + size);
    if (allocation == NULL) {
        return NULL;
    }
    allocation->size = size;
    allocation->owner = probe;
    probe->current += size;
    probe->allocations++;
    if (probe->current > probe->peak) {
        probe->peak = probe->current;
    }
    return allocation + 1;
}

static void *probe_realloc(void *ctx, void *ptr, size_t size) {
    ProbeState *probe = (ProbeState *)ctx;
    Allocation *old;
    Allocation *fresh;
    size_t copy;
    if (ptr == NULL) {
        return probe_alloc(ctx, size);
    }
    old = (Allocation *)ptr - 1;
    fresh = (Allocation *)malloc(sizeof(*fresh) + size);
    if (fresh == NULL) {
        return NULL;
    }
    copy = old->size < size ? old->size : size;
    memcpy(fresh + 1, old + 1, copy);
    fresh->size = size;
    fresh->owner = old->owner;
    probe->current -= old->size;
    probe->current += size;
    probe->allocations++;
    if (probe->current > probe->peak) {
        probe->peak = probe->current;
    }
    free(old);
    return fresh + 1;
}

static void probe_free(void *ctx, void *ptr) {
    Allocation *allocation;
    (void)ctx;
    if (ptr == NULL) {
        return;
    }
    allocation = (Allocation *)ptr - 1;
    allocation->owner->current -= allocation->size;
    free(allocation);
}

const TcAllocator *probe_allocator_int(void) {
    static const TcAllocator allocator = {
        probe_alloc, probe_realloc, probe_free, &integer_probe
    };
    return &allocator;
}

const TcAllocator *probe_allocator_float(void) {
    static const TcAllocator allocator = {
        probe_alloc, probe_realloc, probe_free, &float_probe
    };
    return &allocator;
}

static int source_read(void *ctx, uint8_t *buf, size_t cap,
                       size_t *n, TcIoStatus *status) {
    Source *source = (Source *)ctx;
    size_t count;
    if (source->pause_at != 0 && !source->paused &&
        source->pos >= source->pause_at) {
        source->paused = 1;
        *n = 0;
        *status = TC_IO_AGAIN;
        return 0;
    }
    count = source->size - source->pos;
    if (count > cap) {
        count = cap;
    }
    if (count > 7) {
        count = 7;
    }
    if (count != 0) {
        memcpy(buf, source->data + source->pos, count);
        source->pos += count;
    }
    *n = count;
    if (source->pos == source->size &&
        !(source->pause_at != 0 && !source->paused)) {
        *status = TC_IO_EOF;
    } else {
        *status = TC_IO_OK;
    }
    return 0;
}

static void reset_probe(void) {
    memset(&integer_probe, 0, sizeof(integer_probe));
    memset(&float_probe, 0, sizeof(float_probe));
}

static void report(const char *name, int status) {
    printf("{\"profile\":\"%s\",\"scenario\":\"%s\",\"status\":%d,"
           "\"integer_peak_bytes\":%zu,\"float_peak_bytes\":%zu,"
           "\"integer_allocations\":%zu,\"float_allocations\":%zu}\n",
           probe_profile, name, status, integer_probe.peak, float_probe.peak,
           integer_probe.allocations, float_probe.allocations);
}

static int read_value(TcInput *input, unsigned width, const TcType *type) {
    uint64_t bits = 0;
    return tc_input_read_scalar(input, width, type, &bits);
}

int main(int argc, char **argv) {
    static unsigned char integer_token[16384];
    static unsigned char float_token[16384];
    static const unsigned char mixed[] = "41 42 1.5";
    TcTypeTable *table = tc_type_table_create(tc_allocator_libc());
    const TcType *i32 = tc_type_scalar(table, TC_TY_I32);
    const TcType *f64 = tc_type_scalar(table, TC_TY_F64);
    Source source;
    TcInput input;
    int status;

    if (argc != 2 ||
        (strcmp(argv[1], "aarch64-linux-user") != 0 &&
         strcmp(argv[1], "aarch64-baremetal") != 0 &&
         strcmp(argv[1], "arm32-baremetal") != 0 &&
         strcmp(argv[1], "riscv32-baremetal") != 0)) {
        fprintf(stderr, "usage: %s <profile>\n", argv[0]);
        return 2;
    }
    probe_profile = argv[1];
    memset(integer_token, '0', sizeof(integer_token));
    memcpy(float_token, "0.", 2);
    memset(float_token + 2, '1', sizeof(float_token) - 5);
    memcpy(float_token + sizeof(float_token) - 3, "e-1", 3);
    if (table == NULL || i32 == NULL || f64 == NULL) {
        return 2;
    }

    reset_probe();
    source.data = integer_token;
    source.size = sizeof(integer_token);
    source.pos = 0;
    source.pause_at = 0;
    source.paused = 0;
    tc_input_init(&input, &(TcIoSrc){source_read, &source}, probe_allocator_int());
    status = read_value(&input, 32, i32);
    report("integer_token_16384", status);
    tc_input_destroy(&input);

    reset_probe();
    source.data = float_token;
    source.size = sizeof(float_token);
    source.pos = 0;
    source.pause_at = 0;
    source.paused = 0;
    tc_input_init(&input, &(TcIoSrc){source_read, &source}, probe_allocator_int());
    status = read_value(&input, 64, f64);
    if (status != TC_INPUT_OK) {
        fprintf(stderr, "float token: len=%zu eof=%d error=%d first=%.16s last=%.16s\n",
                input.token_len, input.eof, input.error, input.token,
                input.token + (input.token_len > 16 ? input.token_len - 16 : 0));
    }
    report("float_token_16384", status);
    tc_input_destroy(&input);

    reset_probe();
    source.data = mixed;
    source.size = sizeof(mixed) - 1;
    source.pos = 0;
    source.pause_at = 0;
    source.paused = 0;
    tc_input_init(&input, &(TcIoSrc){source_read, &source}, probe_allocator_int());
    status = read_value(&input, 32, i32);
    if (status == TC_INPUT_OK) {
        status = tc_input_restart(&input);
    }
    if (status == 0) {
        status = read_value(&input, 32, i32);
    }
    if (status == TC_INPUT_OK) {
        status = read_value(&input, 64, f64);
    }
    report("mixed_read_restart", status);
    tc_input_destroy(&input);

    reset_probe();
    source.data = float_token;
    source.size = sizeof(float_token);
    source.pos = 0;
    source.pause_at = sizeof(float_token);
    source.paused = 0;
    tc_input_init(&input, &(TcIoSrc){source_read, &source}, probe_allocator_int());
    status = read_value(&input, 64, f64);
    if (status == TC_INPUT_PAUSE) {
        status = tc_input_restart(&input);
    } else {
        status = -1;
    }
    if (status == 0) {
        status = read_value(&input, 64, f64);
    }
    report("float_restart_replay", status);
    tc_input_destroy(&input);

    tc_type_table_destroy(table);
    return integer_probe.current == 0 && float_probe.current == 0 ? 0 : 3;
}
