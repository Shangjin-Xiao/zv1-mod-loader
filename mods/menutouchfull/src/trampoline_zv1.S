/* ZV-1 mt_original_* trampolines: replay the 12-byte prologue overwritten by the
 * SMOD hook, then jump to original+12. Resume literals are reference-layout
 * libObj addresses (base 0x05d00000) relocated at load time via RLC1. */
.syntax unified
.thumb
.section .text

.balign 4
.global mt_original_press
.hidden mt_original_press
.thumb_func
mt_original_press:
    push.w {r4,r5,r6,r7,r8,r9,sl,lr}
    sub sp, #0x20
    mov.w r9, #0x14
    movs r2, #1
    ldr.w pc, [pc, #0]
    .word 0x0632acc9          /* libObj+0x62acc8 |1 */

.balign 4
.global mt_original_move
.hidden mt_original_move
.thumb_func
mt_original_move:
    push.w {r4,r5,r6,r7,r8,r9,sl,lr}
    sub sp, #0x28
    mov.w r8, #0x14
    add r7, sp, #0x10
    ldr.w pc, [pc, #0]
    .word 0x0632ad85          /* libObj+0x62ad84 |1 */

.balign 4
.global mt_original_release
.hidden mt_original_release
.thumb_func
mt_original_release:
    push.w {r4,r5,r6,r7,r8,r9,sl,lr}
    sub sp, #0x20
    mov.w r8, #0x14
    movs r2, #1
    ldr.w pc, [pc, #0]
    .word 0x0632abbd          /* libObj+0x62abbc |1 */

.balign 4
.global mt_original_input
.hidden mt_original_input
.thumb_func
mt_original_input:
    push.w {r4,r5,r6,r7,r8,r9,sl,fp,lr}
    sub sp, #0x2c
    ldr.w r5, [pc, #16]        /* replay ldr r5,[pc,#360] value (GOT-relative slot offset) */
    add r7, sp, #0
    mov r0, r1
    mov r4, r1
    ldr.w pc, [pc, #0]
    .word 0x060fae0d          /* libObj+0x3fae0c |1 */
    .word 0x00fd6ad8          /* literal originally at libObj+0x3faf70 (not an address) */

.section .note.GNU-stack,"",%progbits
