// The product HAL flag decoder is a position-independent leaf.
.text
.balign 4
.global pal_stream_type
pal_stream_type:
.incbin "primary.elf", 0x35b54, 124

// The product PAL session reads its own payload ABI, prepares AGM metadata,
// selects the FE mixer control and performs the RX -> TX fallback.
.section .text.shengpal,"ax"
.balign 4096
pal_image:
.macro pal_body name, start, size
.org pal_image+\start
.global \name
\name:
.incbin "pal.elf", \start, \size
.endm
.macro pal_binding offset, dest
.org pal_image+\offset
b \dest
.endm
pal_body control_name, 0x7742e, 12
pal_binding 0xdf2b4, vector_append_one
pal_body session_tkv, 0x200838, 784
pal_body tag_metadata, 0x22c2e8, 192
pal_binding 0x30ada0, ignored
pal_binding 0x30afe0, free
pal_binding 0x30b0a0, free
pal_binding 0x30c0c0, mixer_write
pal_binding 0x30c7c0, malloc
pal_binding 0x30dca0, tag_metadata
pal_binding 0x30f180, abort
.org pal_image+0x316e68
.quad log_mask
.section .note.GNU-stack,"",%progbits
