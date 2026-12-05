#include <stdint.h>

extern int probe_save_restore(void);

static inline uint32_t read_fcsr(void) {
    uint32_t value;
    __asm__ volatile ("csrr %0, fcsr" : "=r" (value));
    return value;
}

static inline void write_fcsr(uint32_t value) {
    __asm__ volatile ("csrw fcsr, %0" :: "r" (value));
}

static inline uint32_t read_mstatus(void) {
    uint32_t value;
    __asm__ volatile ("csrr %0, mstatus" : "=r" (value));
    return value;
}

static inline void write_mstatus(uint32_t value) {
    __asm__ volatile ("csrw mstatus, %0" :: "r" (value));
}

int probe_main(void) {
    const uint32_t initial_fcsr = 0x25u;
    uint32_t initial_mstatus = (read_mstatus() & ~0x6000u) | 0x2000u;
    uint32_t observed;
    int result;

    write_fcsr(initial_fcsr);
    write_mstatus(initial_mstatus);
    if (read_fcsr() != initial_fcsr) {
        return 1;
    }
    observed = read_mstatus() & 0x6000u;
    if (observed != 0x2000u) {
        return 2;
    }

    result = probe_save_restore();
    if (result != 0) {
        return 3;
    }
    if (read_fcsr() != initial_fcsr) {
        return 4;
    }
    observed = read_mstatus() & 0x6000u;
    if (observed != 0x2000u) {
        return 5;
    }

    return 0;
}
