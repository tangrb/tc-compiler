/* TC 0.0.46 AArch64 entry point for the QEMU virt platform instance.
 *
 * QEMU virt RAM starts at 0x40000000; the TC code is linked there.  The stack
 * grows down from the platform stack top supplied by the linker script.
 * tc_main is emitted by the backend; a normal return follows the profile's
 * normal exit.  This image is executed by qemu-system-aarch64; the platform
 * seam file decides whether stdout/termination use semihosting or PL011/PSCI.
 *
 * Floating-point code needs CPACR_EL1.FPEN.  QEMU treats unmapped memory as
 * Device memory, where scalar accesses must be aligned even when SCTLR_EL1.A
 * is clear.  A minimal identity MMU mapping therefore marks the TC RAM Normal
 * before generated code runs; the language's unaligned-access policy is
 * standard §6.7.
 */
    .section .text._start,"ax",%progbits
    .p2align 2
    .globl _start
    .type _start, %function
_start:
    mrs x0, cpacr_el1
    orr x0, x0, #(3 << 20)
    msr cpacr_el1, x0
    isb
    /* Identity-map the low 512 GiB: entry 0 is Device for the virt UARTs,
     * entry 1 is Normal for the linked image, input image, and stack. */
    adrp x1, __tc_page_table
    add x1, x1, :lo12:__tc_page_table
    msr ttbr0_el1, x1
    mov x0, #0xff
    msr mair_el1, x0
    mov x0, #0x200000000
    mov x2, #0xd59
    orr x0, x0, x2
    msr tcr_el1, x0
    dsb sy
    isb
    mrs x0, sctlr_el1
    orr x0, x0, #1
    bic x0, x0, #(1 << 1)
    msr sctlr_el1, x0
    isb
    /* A flat image carries no BSS metadata; zero it before generated code or
     * the runtime observes any static object. */
    ldr x1, =__bss_start
    ldr x2, =__bss_end
    cmp x1, x2
    b.hs 2f
1:
    str xzr, [x1], #8
    cmp x1, x2
    b.lo 1b
2:
    ldr x0, =__tc_stack_top
    mov sp, x0
    bl tc_main
    ldr x0, =__tc_rt_normal_status
    ldr w0, [x0]
    bl tc_rt_runtime_exit
1:
    b 1b
    .size _start, .-_start

    .section .tc_page_table,"a",%progbits
    .p2align 12
    .globl __tc_page_table
__tc_page_table:
    .quad 0x00000411
    .quad 0x40000401

    .section .note.GNU-stack,"",%progbits
