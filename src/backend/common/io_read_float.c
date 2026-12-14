/* Floating target reads are isolated from the integer input object. */
#include "backend/common/runtime_internal.h"
#include "frontend/num.h"
#include "runtime/rt_memory.h"

static int parse_float_token(TcInput *input, const char *token, size_t n,
                             unsigned width, uint64_t *out) {
    char small[128];
    char *digits = small;
    size_t ndigits = 0;
    size_t start = 0;
    size_t before = 0;
    size_t after = 0;
    int negative = 0;
    int exponent = 0;
    int exponent_negative = 0;
    size_t i;
    uint64_t bits = 0;
    TcFloatRange range = TC_FLOAT_OK;
    int rc;
    int ok = 0;

    if (n == 3 && tc_rt_memcmp(token, "inf", 3) == 0) {
        *out = tc_sem_inf_bits(width, 0);
        return 1;
    }
    if (n == 4 && tc_rt_memcmp(token, "-inf", 4) == 0) {
        *out = tc_sem_inf_bits(width, 1);
        return 1;
    }
    if (n == 3 && tc_rt_memcmp(token, "nan", 3) == 0) {
        *out = tc_sem_nan_bits(width);
        return 1;
    }
    if (n > sizeof(small)) {
        digits = (char *)input->alloc->alloc(input->alloc->ctx, n);
        if (digits == NULL) {
            return -1;
        }
    }
    if (token[0] == '-') {
        negative = 1;
        start = 1;
        if (n == 1) {
            goto done;
        }
    }
    i = start;
    while (i < n && token[i] >= '0' && token[i] <= '9') {
        digits[ndigits++] = token[i++];
        before++;
    }
    if (before == 0) {
        goto done;
    }
    if (i < n && token[i] == '.') {
        i++;
        while (i < n && token[i] >= '0' && token[i] <= '9') {
            digits[ndigits++] = token[i++];
            after++;
        }
        if (after == 0) {
            goto done;
        }
    }
    if (i < n && (token[i] == 'e' || token[i] == 'E')) {
        i++;
        if (i < n && token[i] == '-') {
            exponent_negative = 1;
            i++;
        } else if (i < n && token[i] == '+') {
            goto done;
        }
        if (i >= n) {
            goto done;
        }
        while (i < n && token[i] >= '0' && token[i] <= '9') {
            if (exponent > 100000) {
                goto done;
            }
            exponent = exponent * 10 + (int)(token[i] - '0');
            i++;
        }
        if (i != n) {
            goto done;
        }
    } else if (i != n) {
        goto done;
    }
    if (exponent_negative) {
        exponent = -exponent;
    }
    exponent -= (int)after;
    rc = tc_decimal_to_float_with_allocator(
        digits, ndigits, exponent, negative, width, tc_rt_allocator_float(),
        &bits, &range);
    if (rc == TC_RT_INVALID_ARGUMENT) {
        tc_rt_internal_error("invalid floating input converter");
    }
    if (rc == TC_RT_OOM) {
        ok = -1;
        goto done;
    }
    if (rc != TC_RT_OK || range != TC_FLOAT_OK) {
        goto done;
    }
    *out = bits & tc_sem_mask(width);
    ok = 1;
done:
    if (digits != small) {
        input->alloc->free(input->alloc->ctx, digits);
    }
    return ok;
}

static int read_float(unsigned width, uint64_t *out) {
    TcInput *input;
    TcInputStatus status;
    uint64_t start;
    uint64_t bits = 0;
    if (out == NULL) {
        tc_rt_internal_error("invalid floating read output");
    }
    input = tc_rt_input_state();
    if (input == NULL) {
        return 1;
    }
    start = input->consumed;
    status = tc_input_read_token(input);
    if (status == TC_INPUT_OK) {
        int rc = parse_float_token(input, input->token, input->token_len,
                                   width, &bits);
        status = rc < 0 ? TC_INPUT_OOM
                        : (rc == 1 ? TC_INPUT_OK : TC_INPUT_IO);
    }
    tc_input_finish(input, status, start);
    if (status == TC_INPUT_OOM) {
        tc_rt_runtime_exit(70);
    }
    if (status != TC_INPUT_OK) {
        return 1;
    }
    input->token_committed = 1;
    *out = bits;
    return 0;
}

int tc_rt_read_float32(uint32_t tag, uint64_t *out) {
    (void)tag;
    return read_float(32u, out);
}

int tc_rt_read_float64(uint32_t tag, uint64_t *out) {
    (void)tag;
    return read_float(64u, out);
}
