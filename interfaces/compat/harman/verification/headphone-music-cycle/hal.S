// thyme V12.0.3.0.RGACNDM audio.primary.kona.so. Keep PC-relative stock VAs.
.section .stock,"ax",%progbits
.balign 4096
stock_base:
.macro stock start, end, displacement=0
 .org \start
 .incbin "audio.primary.kona.so", (\start-\displacement), (\end-\start)
.endm
stock 0x3a310,0x3a320     // default request fields
stock 0x745c8,0x7470c     // platform_set_scenario, active-usecase selection
stock 0x75f60,0x7608c     // decoded calibration request, AUTO and PID translation
 b parsed_return
stock 0x81b34,0x81cf8     // set_scenario, including the actual device list branch
stock 0x81db8,0x81f08     // get_scenario, package list and priorities
stock 0x95858,0x95878     // audio_is_music_usecase
stock 0x9b5d8,0x9b648     // compare_device_type
stock 0x9b7fc,0x9b874     // get_device_types
.macro plt address,target
 .org \address
 b \target
.endm
.org 0xac240              // log
 ret
plt 0xac250,__stack_chk_fail
plt 0xac590,stock_base+0x9b7fc
plt 0xac8b0,stock_base+0x9b5d8
plt 0xad8c0,strcmp
plt 0xae900,stock_base+0x95858
plt 0xae910,stock_base+0x81db8
plt 0xae920,stock_base+0x81b34
plt 0xae970,stock_base+0x745c8
plt 0xaedb0,__b64_ntop
plt 0xaedc0,transport
.org 0xb2eb0              // relocated scenaio_priority
 .quad stock_base+0xc318c
stock 0xc318c,0xc4824,0x1000

.text
.global parsed_request
.type parsed_request,%function
// (platform, decoded u32, PID, MID, ACDB id). Enter after route resolution.
parsed_request:
 stp x29,x30,[sp,#-64]!
 stp x24,x25,[sp,#16]
 stp x26,x28,[sp,#32]
 sub sp,sp,#0x60
 mov x24,x0
 mov x28,x0
 mov x25,x1
 mov w26,#4
 str w2,[sp,#0x58]
 str w3,[sp,#0x54]
 str w4,[sp,#0x3c]
 b stock_base+0x75f60
parsed_return:
 add sp,sp,#0x60
 ldp x24,x25,[sp,#16]
 ldp x26,x28,[sp,#32]
 ldp x29,x30,[sp],#64
 ret
.section .note.GNU-stack,"",%progbits
