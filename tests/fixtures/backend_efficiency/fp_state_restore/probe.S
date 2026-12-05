/* Independent M0a observer for RISC-V32 fcsr and mstatus.FS save/restore. */
    .section .text._start,"ax",@progbits
    .p2align 2
    .globl _start
    .type _start, @function
_start:
    .option push
    .option norelax
    la sp, __stack_top
    .option pop
    csrr t0, mstatus
    li t1, 0x2000
    csrs mstatus, t1
    call probe_main
    li t0, 0x100000
    beqz a0, .Lpass
    li t1, 0x3333
    slli t2, a0, 16
    or t1, t1, t2
    sw t1, 0(t0)
    j .Lhalt
.Lpass:
    li t1, 0x5555
    sw t1, 0(t0)
.Lhalt:
    j .Lhalt
    .size _start, .-_start

    .section .text.probe_save_restore,"ax",@progbits
    .p2align 2
    .globl probe_save_restore
    .type probe_save_restore, @function
probe_save_restore:
    csrr t0, fcsr
    csrr t1, mstatus
    li t2, 0x7f
    csrw fcsr, t2
    li t2, 0x6000
    csrs mstatus, t2
    csrr t3, fcsr
    li t4, 0x7f
    bne t3, t4, .Lfail
    csrr t3, mstatus
    li t4, 0x6000
    and t3, t3, t4
    li t4, 0x6000
    bne t3, t4, .Lfail
    csrw fcsr, t0
    csrw mstatus, t1
    li a0, 0
    ret
.Lfail:
    csrw fcsr, t0
    csrw mstatus, t1
    li a0, 1
    ret
    .size probe_save_restore, .-probe_save_restore

    .section .text.semihost_write0,"ax",@progbits
    .p2align 4
    .globl semihost_write0
    .type semihost_write0, @function
semihost_write0:
    mv a1, a0
    li a0, 4
    .p2align 4
    .option push
    .option norvc
    slli zero, zero, 0x1f
    ebreak
    srai zero, zero, 0x7
    .option pop
    ret
    .size semihost_write0, .-semihost_write0

    .section .note.GNU-stack,"",@progbits
