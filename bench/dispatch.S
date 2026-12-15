/* Linux AArch64 process startup baseline, used only by the benchmark.
   Forward the argument list and environment to the same executable as the
   tiny C and C++ benchmarks. No libc startup or dynamic loader here. */
#include <asm/unistd.h>

    .text
    .global _start
    .type _start, %function
_start:
    ldr     x3, [sp]            // argc
    cmp     x3, #2
    b.lo    .Lfail
    add     x1, sp, #16         // argv + 1
    ldr     x0, [x1]
    add     x2, x1, x3, lsl #3  // envp follows the argv terminator
    mov     x8, #__NR_execve
    svc     #0
.Lfail:
    mov     w0, #1
    mov     x8, #__NR_exit
    svc     #0
    .size _start, .-_start
    .section .note.GNU-stack,"",%progbits
