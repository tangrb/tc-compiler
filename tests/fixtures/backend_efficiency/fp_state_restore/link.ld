OUTPUT_ARCH(riscv)
ENTRY(_start)

__stack_top = 0x88000000;

SECTIONS
{
  . = 0x80000000;
  .text : {
    *(.text._start)
    *(.text*)
  }
  .rodata : { *(.rodata*) }
  .data : { *(.data*) }
  .bss : { *(.bss*) *(COMMON) }
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
