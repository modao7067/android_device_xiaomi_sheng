#!/usr/bin/env python3
"""Replay the stock sheng CAPI resource GET and two-path file selection in Hexagon QEMU."""
import hashlib
import json
import struct
import tempfile
from pathlib import Path

from graph_lifecycle import image
from sheng_mms5_replay import HASH, ROOT, pinned

BASE = 'sheng/odm/etc/audio/misound_res_spk.bin'
BASE_SHA = '2e38e26259bd37c6f1cd0e2401bfddd5fc0cb3667ea914e3df65b39efcb3efba'
# Flags: override file available, command (0/1 or absent), deliver properties.
STAGES = [('boot', False, None, False), ('base', False, None, True),
          ('appeared', True, None, True), ('set_zero', True, 0, False),
          ('pending', True, 1, False), ('override', True, None, True),
          ('missing_pending', False, 1, False), ('fallback', False, None, True)]



def speaker_calibration():
    """Resolve speaker tag, key, instance and both selector payloads in factory Forte."""
    path = ROOT/'sheng/odm/etc/acdbdata/Forte/Forte_acdb_cal.acdb'
    digest = 'd9c2b9bf1281337bebfcaf498b2a9d12bd583f548a86bdf006cf5f8683bde6e4'
    blob = pinned(path,digest)
    chunks = {}
    offset = 12
    while offset < len(blob):
        name,size = struct.unpack_from('<4sI',blob,offset)
        offset += 8
        chunks[name.decode()] = blob[offset:offset+size]
        offset += size
    assert offset == len(blob)
    def words(chunk,offset,count):
        return struct.unpack_from(f'<{count}I',chunks[chunk],offset)
    def lookup(chunk,*prefix):
        fmt = '<'+'I'*(len(prefix)+1)
        values = struct.iter_unpack(fmt,chunks[chunk][4:])
        offset, = (r[-1] for r in values if r[:-1]==prefix)
        return offset
    graph, tag = 0xb0000008, 0xc0001018
    assert words('POOL',lookup('MTKL',tag),3) == (8,1,0xfc000000)
    assert words('TMDE',lookup('TMLU',graph,tag),3) == (1,0x1000a100,0x43b1)
    table = lookup('MTKT',graph,tag)
    assert words('MTLU',table,2) == (1,2)
    rows = []
    for i in range(2):
        selector,de,do = words('MTLU',table+8+12*i,3)
        assert words('MTDE',de,3) == (1,0x43b1,0x1000a127)
        count,pool = words('MTDO',do,2)
        size,value = words('POOL',pool,2)
        assert (count,size,selector,value)==(1,4,i,i)
        rows.append(dict(selector=selector,bytes=size,value=value,pool_offset=hex(pool)))
    offset = 4
    while offset < len(chunks['CSLU']):
        group,n = words('CSLU',offset,2)
        if group==graph: break
        offset += 8+8*n
    assert (group,n)==(graph,1)
    keylist,table = words('CSLU',offset+8,2)
    keys,ncal,de,do,_ = words('CDLU',table,5)
    assert (keylist,keys,ncal)==(0,0,1)
    count, = words('CDDE',de,1)
    assert words('CDDO',do,1)==(count,)
    entry, = (i for i in range(count) if words('CDDE',de+4+8*i,2)==(0x43b1,0x1000a127))
    pool, = words('CDDO',do+4+4*entry,1)
    assert words('POOL',pool,2)==(4,0)
    return dict(sha256=digest,graph=hex(graph),tag=hex(tag),key='0xfc000000',mid='0x1000a100',
                miid='0x43b1',pid='0x1000a127',keyless_default=0,rows=rows)


def replay(tmp):
    hashes = {**{k:v for k,v in HASH.items() if k.startswith('sheng/')}, BASE:BASE_SHA}
    def source(k):
        return pinned(ROOT/k,hashes[k])
    firmware, globals_, runtime = [source(f'sheng/pil/adsp.b{i}') for i in (42,43,50)]
    quad = source('sheng/odm/etc/audio/misound_res_spk4ch.bin')
    base = source(BASE)
    (tmp/'quad').write_bytes(quad)
    (tmp/'base').write_bytes(base)
    data = f'''
.balign 16
capi: .space 640
value: .word 0
payload: .word value,4,4
result: .word 0
output: .word result,0,4
format: .word 0,1,0,4,32,31,48000,1,2
.hword 1,2,3,4
.space 56
callback: .word event,0
ports: .word 1,1
heap_id: .word 0
props: .word 0x10001,callback,8,8,0,0, 0x10002,ports,8,8,0,0, 0x10003,heap_id,4,4,0,0, 0x10008,format,100,100,0x101,0
properties: .word 4,props
has_data: .word 0
opens: .word 0,0
reads: .word 0,0
position: .word 0
name_data: .asciz "../../../../data/vendor/audio/misound_res_spk.bin"
name_odm: .asciz "../../../odm/etc/audio/misound_res_spk.bin"
.balign 8
quad_file: .word {len(quad)}
.incbin "quad"
base_file: .word {len(base)}
.incbin "base"
.balign 16
heap_ptr: .word heap
observations: .space {len(STAGES)*32}
heap: .space 33554432
heap_end:
'''
    asm = ['.global _start','_start:', 'r29 = add(r29,#-16)', 'r0 = #0']
    def call(addr): asm.extend((f'r7 = ##{addr:#x}', 'callr r7'))
    def check(): asm.extend(('p0 = cmp.eq(r0,#0)','if (!p0) jump bad'))
    call(0xb06ee8d0)
    for i, (_, available, cmd, rebuild) in enumerate(STAGES):
        asm += ['r0 = ##has_data',f'memw(r0+#0) = #{int(available)}']
        if cmd is not None:
            asm += ['r0 = ##value',f'memw(r0+#0) = #{cmd}','r0 = ##capi',
                    'r1 = ##0x1000a127','r2 = #0','r3 = ##payload']
            call(0xb048ed40)
            check()
        if rebuild:
            asm += ['r0 = ##capi','r1 = ##properties']
            call(0xb048df50)
            check()
        asm += ['r0 = ##result','r1 = ##0xdeadbeef','memw(r0+#0) = r1',
                'r3 = ##output','memw(r3+#4) = #0','r0 = ##capi','r1 = ##0x1000a127','r2 = #0']
        call(0xb048f27c)
        asm += [f'r5 = ##observations+{32*i}', 'memw(r5++#4) = r0']
        for label, offset in [('result',0),('output',4),('opens',0),('opens',4),('reads',0),('reads',4)]:
            asm += [f'r2 = ##{label}', f'r3 = memw(r2+#{offset})','memw(r5++#4) = r3']
        asm += ['r0 = ##capi','r0 = memw(r0+#28)','r1 = #-1','p0 = cmp.eq(r0,#0)',
                'if (!p0) r1 = memub(r0+#28)','memw(r5++#4) = r1']
    asm += ['r0 = ##capi']; call(0xb048ecd8)
    asm += ['r0 = #1','r1 = ##observations',f'r2 = ##{len(STAGES)*32}',
            'r6 = #64','trap0(#1)','r0 = #0','r6 = #93','trap0(#1)']
    asm.append('''
event: r0 = #0
jumpr r31
bump: r7 = ##heap_ptr
r6 = memw(r7+#0)
r0 = add(r0,#15)
r0 = and(r0,#-16)
r0 = add(r0,r6)
r8 = ##heap_end
p0 = cmp.gtu(r0,r8)
if (p0) jump bad
memw(r7+#0) = r0
r0 = r6
jumpr r31
zalloc: r0 = mpyi(r0,r1)
jump bump
file_open: allocframe(#8)
memw(r29+#0) = r0
r1 = ##name_data
r7 = ##0xb0059f60
callr r7
p0 = cmp.eq(r0,#0)
if (!p0) jump odm_open
r2 = ##opens
memw(r2+#0) += #1
r2 = ##has_data
r3 = memw(r2+#0)
p0 = cmp.eq(r3,#0)
r0 = ##quad_file
if (p0) r0 = #0
dealloc_return
odm_open: r0 = memw(r29+#0)
r1 = ##name_odm
r7 = ##0xb0059f60
callr r7
p0 = cmp.eq(r0,#0)
if (!p0) jump bad
r2 = ##opens
memw(r2+#4) += #1
r0 = ##base_file
dealloc_return
file_seek: p0 = cmp.eq(r1,#0)
if (!p0) jump bad
r3 = ##position
r4 = memw(r0+#0)
p0 = cmp.eq(r2,#2)
r4 = mux(p0,r4,#0)
memw(r3+#0) = r4
r0 = #0
jumpr r31
file_tell: r0 = ##position
r0 = memw(r0+#0)
jumpr r31
file_read: p0 = cmp.eq(r1,#1)
if (!p0) jump bad
r4 = memw(r3+#0)
p0 = cmp.eq(r2,r4)
if (!p0) jump bad
r4 = ##position
r5 = memw(r4+#0)
p0 = cmp.eq(r5,#0)
if (!p0) jump bad
memw(r4+#0) = r2
r4 = ##reads
r5 = ##base_file
p0 = cmp.eq(r3,r5)
if (p0) r4 = add(r4,#4)
memw(r4+#0) += #1
allocframe(#8)
memw(r29+#0) = r2
r1 = add(r3,#4)
r7 = ##0xb0040520
callr r7
r0 = memw(r29+#0)
dealloc_return
file_close: r0 = #0
jumpr r31
bad: r0 = #111
r6 = #93
trap0(#1)
''')
    raw = image(tmp, firmware, globals_, runtime, asm, [data])
    keys = ('status','mode','actual_len','data_opens','odm_opens','data_reads','odm_reads','wrapper_error')
    assert len(raw) == 32*len(STAGES)
    records = {stage[0]:dict(zip(keys,values)) for stage,values in zip(STAGES,struct.iter_unpack('<8I',raw))}
    assert [r['mode'] for r in records.values()] == [0,2,2,2,10,1,10,2]
    assert [(r['data_reads'],r['odm_reads']) for r in records.values()] == [
        (0,0),(0,1),(0,1),(0,1),(0,1),(1,1),(1,1),(1,1)]
    assert all(r['actual_len']==r['status']==0 for r in records.values())
    assert all(records[k]['wrapper_error']==0 for k, *_ in STAGES[1:])
    return dict(inputs=hashes, forte=speaker_calibration(), stages=records,stdout_hex=raw.hex(),stdout_sha256=hashlib.sha256(raw).hexdigest())


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir='/root/sheng-pixelos/diagnostics') as tmp:
        print(json.dumps(replay(Path(tmp)),indent=2))
