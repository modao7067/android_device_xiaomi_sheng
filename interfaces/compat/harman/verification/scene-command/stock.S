// Keep original PC-relative code and constants together in the test executable.
// Only referenced imports, Android services and the GEF callbacks are supplied.
.section .text.sheng,"ax"
.balign 4096
image:
.macro body name, start, end
.org image+\start
.global \name
\name:
.incbin "misound.elf", \start, (\end)-(\start)
.endm
.macro binding offset, dest
.org image+\offset
b \dest
.endm
body constants, 0x7000, 0x9570
body command, 0xb9b8, 0xcec8
body values_ctor, 0x137cc, 0x1381c
body init_cache, 0x13d78, 0x142bc
body set_enabled, 0x15b54, 0x15c1c
body module_enabled, 0x16288, 0x16604
body build_ckv, 0x16604, 0x166f0
body queue_param, 0x167f4, 0x16a48
body apply_param, 0x16cac, 0x17574
body set_device, 0x17858, 0x17998
body receive_message, 0x17b54, 0x17dc4
binding 0x1cf40, allocate
binding 0x1cf58, memcpy
binding 0x1d000, ignored
binding 0x1d078, abort
binding 0x1d090, free
binding 0x1d0c0, ignored
binding 0x1d0f0, set_enabled
binding 0x1d1f8, queue_param
binding 0x1d210, calloc
binding 0x1d4b0, malloc
binding 0x1d708, abort
binding 0x1d720, ignored
binding 0x1d840, ignored
binding 0x1d858, values_ctor
binding 0x1d870, vector_add
binding 0x1d888, ignored
binding 0x1d8a0, ignored
binding 0x1d8b8, ignored
binding 0x1d8d0, module_enabled
binding 0x1d8e8, set_property
binding 0x1d918, vector_find
binding 0x1d978, ignored // saveParam: persistent preferences are external to this replay
binding 0x1dac8, build_ckv
binding 0x1dae0, init_buffer
binding 0x1daf8, buffer_range
binding 0x1db10, init_message
binding 0x1db28, set_buffer
binding 0x1db40, post_message
binding 0x1db58, route_refresh
binding 0x1db70, observe_worker
binding 0x1db88, ignored
binding 0x1dba0, ignored
binding 0x1dc48, message_what
binding 0x1dc60, find_buffer
.org image+0x1e6b0
.quad driver_ptr
.section .note.GNU-stack,"",%progbits
