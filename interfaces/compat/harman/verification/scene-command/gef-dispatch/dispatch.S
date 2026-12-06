// Replay the result of the HAL device/stream lookup through the stock PAL calls.
// Synthetic caller supplies resolved PAL IDs, count, config and effect_data_in.
.text
.balign 4096
gef:
.macro enter
    stp x29,x30,[sp,#-112]!
    stp x19,x20,[sp,#16]
    stp x21,x22,[sp,#32]
    stp x23,x24,[sp,#48]
    stp x25,x26,[sp,#64]
    str x27,[sp,#80]
    mov x29,sp
    sub sp,sp,#32
.endm
.global live_dispatch
live_dispatch:
    enter
    mov x21,x0
    mov x20,x1
    mov x19,x2
    str w3,[sp,#4]
    mov w0,w4
    b live_result
.global cache_dispatch
cache_dispatch:
    enter
    mov x20,x0
    mov x19,x1
    mov x21,x2
    stur w3,[x29,#-12]
    mov w0,w4
    b cache_result
leave_frame:
    mov sp,x29
    ldp x19,x20,[sp,#16]
    ldp x21,x22,[sp,#32]
    ldp x23,x24,[sp,#48]
    ldp x25,x26,[sp,#64]
    ldr x27,[sp,#80]
    ldp x29,x30,[sp],#112
    ret
.org gef+0x4808
    mov w0,w22
    b leave_frame
.org gef+0x48b0
live_result:
.incbin "gef.elf", 0x48b0, 0x4944-0x48b0
.org gef+0x4c3c
    mov w0,w23
    b leave_frame
.org gef+0x4ce8
cache_result:
.incbin "gef.elf", 0x4ce8, 0x4d7c-0x4ce8
.org gef+0x62c8
    ret // Android log
.org gef+0x63a0
    b record_live
.org gef+0x63b8
    b record_cache
.section .note.GNU-stack,"",%progbits
