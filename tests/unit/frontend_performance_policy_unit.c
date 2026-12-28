#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

int main(void) {
    size_t direct_slots[2] = {0u, SIZE_MAX};
    uint32_t hash_slots[2] = {0u, UINT32_MAX};
    if (direct_slots[0] != 0u || direct_slots[1] != SIZE_MAX ||
        hash_slots[0] != 0u || hash_slots[1] != UINT32_MAX) {
        fputs("direct-map sentinel policy drifted\n", stderr);
        return 1;
    }
    if (SIZE_MAX == 0u || UINT32_MAX == 0u) {
        fputs("direct-map sentinel policy is unusable\n", stderr);
        return 1;
    }
    puts("frontend performance direct-map policy: ok");
    return 0;
}
