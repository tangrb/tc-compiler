.section .text.foo.tc_bar,"ax",%progbits
.globl foo.tc_bar
.type foo.tc_bar,%function
foo.tc_bar:
    ret
.size foo.tc_bar, .-foo.tc_bar
