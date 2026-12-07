#!/usr/bin/env python3
"""Replay pinned MiSound5 CAPI graph construction, scene dispatch and destruction in QEMU."""
import base64
import zlib
import hashlib
import json
import os
import struct
import subprocess as sp
import tempfile
from pathlib import Path

from sheng_mms5_replay import HASH, ROOT, PCM, pinned


def scenarios(b):
    pos = b.index(b'NUMM')
    count, = struct.unpack_from('<I',b,pos+4)
    start = pos+8
    found = {}
    for _ in range(count):
        size, = struct.unpack_from('<I',b,start+4)
        end = start+8+size
        assert b[end-4:end] == b'ENDM' and b[start:start+4] not in found
        found[b[start:start+4]] = (start,end)
        start = end
    assert b[start:start+8] == b'ENDSEND0'
    return pos, found


def fixtures(stock, thyme):
    pos, regions = scenarios(stock)
    assert b'HMBU' not in regions
    i,j = scenarios(thyme)[1][b'HMBU']
    donor = thyme[i:j]
    def replace(start,end,body,added):
        b = bytearray(stock[:start]+body+stock[end:])
        for k,delta in ((4,len(b)-len(stock)),(pos+4,added)):
            n, = struct.unpack_from('<I',stock,k)
            struct.pack_into('<I',b,k,n+delta)
        scenarios(bytes(b))
        return bytes(b)
    insert = regions[b'OAL2'][0]
    return {'stock':stock, 'added':replace(insert,insert,donor,1),
            'before_norm':replace(regions[b'NORM'][0],regions[b'NORM'][0],donor,1),
            'ordinal':replace(regions[b'SYSS'][0],regions[b'SYSS'][0],donor,1),
            'startup':replace(*regions[b'NORM'],b'NORM'+donor[4:],0)}


def image(tmp,fw,globals_,runtime,code,data):
    sections, link = [], []
    def sec(name,addr,body,flags='ax',kind='@progbits'):
        sections.append(f'.section .{name},"{flags}",{kind}\n{body}')
        link.append((addr,f'.{name} {addr:#x} : {{ *(.{name}) }}'))
    for name,b in [('fw',fw),('globals',globals_),('rt',runtime)]: (tmp/name).write_bytes(b)
    sec('test',0x200000,'\n'.join(code)); sec('state',0x400000,'\n'.join(data),'aw')
    pos = base = 0xb00264b0
    for end in (0xb003c48c,0xb00404d0,0xb0040c3c,base+len(runtime)):
        sec(f'rt{pos:x}',pos,f'.incbin "rt",{pos-base},{end-pos}')
        if end != base+len(runtime): sec(f'log{end:x}',end,'jumpr r31')
        pos = end+4
    sec('stub',0xb00f0000,'alloc_stub: r6 = ##bump\njumpr r6\ncalloc_stub: r6 = ##zalloc\njumpr r6')
    base = pos = 0xb0100000
    services = {0xb012c1cc:'jumpr r31',0xb01340a4:'jump calloc_stub',0xb013ced8:'jump alloc_stub',
                0xb022b218:'jumpr r31',0xb022b290:'jumpr r31',0xb024d6a0:'jump alloc_stub',0xb024d704:'jump alloc_stub',
                0xb024d708:'jumpr r31',0xb024d70c:'jumpr r31'}
    for va,fn in [(0xb0226090,'open'),(0xb02266c8,'seek'),(0xb0226728,'tell'),
                  (0xb02263f0,'read'),(0xb022520c,'close')]:
        services[va] = 'jump fs_'+fn
    # Near trampolines only replace external file/heap services.
    sec('filehooks',0xb00f0100,'\n'.join('fs_'+fn+': r7 = ##file_'+fn+'\njumpr r7'
                                        for fn in ['open','seek','tell','read','close']))
    for end,insn in sorted([*services.items(),(base+len(fw),None)]):
        sec(f'orig{pos:x}',pos,f'.incbin "fw",{pos-base},{end-pos}')
        if insn: sec(f'shim{end:x}',end,insn)
        pos=end+4
    sec('globals',0xb0bf0000,'.incbin "globals"','aw')
    sec('bss',0xb0bf0000+len(globals_),f'.skip {0xd06000-len(globals_)}','aw','@nobits')
    (tmp/'probe.s').write_text('\n'.join(sections)+'\n')
    (tmp/'link.ld').write_text('ENTRY(_start)\nSECTIONS {\n'+'\n'.join(x for _,x in sorted(link))+'\n}\n')
    opts = dict(cwd=tmp,check=True,env=dict(os.environ,TMPDIR=str(tmp)))
    sp.run(['llvm-mc-20','-triple=hexagon','-mcpu=hexagonv66','-filetype=obj','probe.s','-o','probe.o'],**opts)
    sp.run(['ld.lld-20','-T','link.ld','probe.o','-o','probe'],**opts)
    return sp.check_output(['qemu-hexagon','./probe'],cwd=tmp,timeout=90)


def run(tmp, rate, blobs, jobs, *, recovery=None, odm_fallback=False, resources=None):
    fw,g,rt,stock,thyme = blobs
    files = fixtures(stock,thyme) if resources is None else resources
    asm = ['.global _start','_start:','r29 = add(r29,#-16)','r28 = ##results']
    emit = lambda *x: asm.extend(x)
    def call(va): emit(f'r7 = ##{va:#x}','callr r7')
    def word(expr): emit('r3 = '+expr,'memw(r28++#4) = r3')
    q31 = [round(struct.unpack('<f',struct.pack('<I',v))[0]*2**31) for v in PCM]
    data = ['.balign 8','cursor: .word results','tap_nodes: .word 0,0','tap_ptr: .word tap,tap+16,tap+32,tap+48','tap: .space 64','heap_ptr: .word heap','capi: .space 640','value: .word 0','payload: .word value,4,4','format: .word 0,1,0,4,32,31,'+str(rate)+',1,2','.hword 1,2,3,4','.space 56','callback: .word event,0','ports: .word 1,1','heap_id: .word 0',
            'props: .word 0x10001,callback,8,8,0,0, 0x10002,ports,8,8,0,0, 0x10003,heap_id,4,4,0,0',
            'property: .word 0x10008,format,100,100,0x101,0','properties: .word 4,props',
            'inptr: .word in0,in1,in2,in3',
            *[f'in{j}: .word '+','.join(map(str,q31[4*j:4*j+4]))+'\n.space 8176' for j in range(4)],
            'zero: .space 8192','zeros: .word zero,zero,zero,zero',
            'outptr: .word out,out+8192,out+16384,out+24576','out: .space 32768']
    data += ['filename: .asciz "../../../../data/vendor/audio/misound_res_spk.bin"',
             '.balign 8','backing: .word 0','position: .word 0','read_count: .word 0']
    if odm_fallback:
        data.append('odm_filename: .asciz "../../../odm/etc/audio/misound_res_spk.bin"')
        data.append('.balign 8')
    for name,b in files.items():
        (tmp/name).write_bytes(b)
        data.extend([f'file_{name}: .word {len(b)}',f'.incbin "{name}"','.balign 8'])
    emit('r0 = #0'); call(0xb06ee8d0)
    # Recovery runs use the complete in-place speaker CAPI. Stage inputs are immutable.
    if recovery is not None:
        data += ['.balign 8', 'format_only: .word 1,property',
                 'io_buf: .word '+','.join(f'out+{8192*i},8192,8192' for i in range(4)),
                 'io_stream: .word 0,0,0,0,io_buf,4', 'io_port: .word io_stream']

    def checked_capi(entry, *args):
        emit('r0 = ##capi', *args)
        call(entry)
        emit('p0 = cmp.eq(r0,#0)', 'if (!p0) jump overflow')

    def process(frames, inp):
        if recovery is not None:
            assert frames == 2048
            for i in range(4):
                emit(f'r0 = ##out+{8192*i}', f'r1 = ##{inp}', f'r1 = memw(r1+#{4*i})', 'r2 = ##8192')
                call(0xb0040520)  # copy the input into the in-place plane
                emit('r0 = ##io_buf', 'r1 = ##8192', f'memw(r0+#{12*i+4}) = r1')
            checked_capi(0xb048e79c, 'r1 = ##io_port', 'r2 = ##io_port')
            return
        emit('r0 = ##capi','r0 = memw(r0+#28)',f'r1 = ##{inp}','r2 = ##outptr',f'r3 = ##{frames}','r4 = #31'); call(0xb06ee1e4)
    def set_param(pid,value):
        emit('r0 = ##value',f'memw(r0+#0) = #{value}','r0 = ##capi',f'r1 = ##{pid}',
             'r2 = #0','r3 = ##payload'); call(0xb048ed40)
        emit('p0 = cmp.eq(r0,#0)','if (!p0) jump overflow')
    labels = []
    for name,evict,stages in jobs:
        emit('r0 = ##backing',f'r1 = ##file_{name}','memw(r0+#0) = r1')
        if evict:
            set_param(0x1000a127,1)
        if recovery is not None and not labels:
            checked_capi(0xb048de38, 'r1 = ##properties')
        else:
            checked_capi(0xb048df50, 'r1 = ##properties')
        set_param(0x1000a101,1)
        for stage,scene in stages:
            if recovery is not None:
                for action in recovery.get(stage, ()):
                    if action == 'off':
                        set_param(0x1000a101, 0)
                    elif action == 'on':
                        set_param(0x1000a101, 1)
                    elif action == 'settle':
                        for _ in range(12): process(2048, 'zeros')
                    elif action == 'media_format':
                        checked_capi(0xb048df50, 'r1 = ##format_only')
                    elif action == 'reopen':
                        checked_capi(0xb048ecd8)
                        checked_capi(0xb048de38, 'r1 = ##properties')
                    else:
                        raise ValueError(f'unknown CAPI lifecycle action: {action}')
            if scene is not None:
                set_param(0x1000a109,scene)
            # Settle with real process blocks. The wrapper's idle optimization
            # also checks for pending commands before running the graph.
            for _ in range(12): process(2048,'zeros')
            emit('r0 = ##out','r1 = #165','r2 = ##32768'); call(0xb003f660)
            process(2048,'inptr')
            labels.append(stage)
            emit('r28 = ##cursor','r28 = memw(r28+#0)')
            emit('r4 = ##capi','r4 = memw(r4+#28)'); word('memub(r4+#28)'); emit('r4 = memw(r4+#8)')
            word('r4'); word('memw(r4+#328)'); word('memub(r4+#36)'); word('memub(r4+#28)')
            emit('r5 = memw(r4+#8)'); word('memw(r5+#0)'); word('memw(r5+#4)'); word('memuh(r4+#24)'); emit('r2 = ##read_count'); word('memw(r2+#0)')
            emit('r5 = memw(r4+#0)','r6 = #0',f'next_{stage}:','p0 = cmp.eq(r5,#0)',f'if (p0) jump done_{stage}',
                 'r3 = memub(r5+#160)','p0 = cmp.eq(r3,#2)',f'if (!p0) jump skip_{stage}',
                 'r3 = add(r6,#1)','p0 = cmp.gtu(r3,#12)','if (p0) jump overflow','r6 = r3')
            emit('r2 = ##tap_nodes','r3 = memw(r5+#156)','r1 = memw(r5+#96)')
            for j,t in enumerate([b'AMP0',b'MMS0']):
                emit(f'r7 = ##{int.from_bytes(t,"little")}', 'p0 = cmp.eq(r7,r3)', f'if (p0) memw(r2+#{4*j}) = r1')
            word('memw(r5+#156)'); word('r5'); word('memw(r5+#96)'); word('memub(r5+#4)')
            emit('r3 = memw(r5+#156)',f'r2 = ##{int.from_bytes(b"MMS0","little")}','p0 = cmp.eq(r2,r3)',f'if (!p0) jump no_sos_{stage}',
                 'r2 = memw(r5+#96)','r2 = memw(r2+#16)')
            for j in range(4): emit(f'r3 = memw(r2+#{j*4})'); word('memw(r3+#16)')
            emit(f'jump skip_{stage}',f'no_sos_{stage}:','r28 = add(r28,#16)',f'skip_{stage}:','r5 = memw(r5+#168)',f'jump next_{stage}',f'done_{stage}:')
            word('#0'); emit('r4 = ##outptr')
            for j in range(4):
                emit('r5 = memw(r4++#4)')
                emit('r1 = ##2048',f'copy_{stage}_{j}:'); word('memw(r5++#4)')
                emit('r1 = add(r1,#-1)','p0 = cmp.eq(r1,#0)',f'if (!p0) jump copy_{stage}_{j}')
            emit('r7 = ##cursor','memw(r7+#0) = r28')
            if stage.endswith('_tap'):
                # Last observation before destruction, so this direct processor
                # probe cannot affect the graph PCM or subsequent stage histories.
                assert (stage,scene) == stages[-1]
                for chain in ((0,1), (0,), (1,)):
                    emit('r4 = ##tap')
                    for x in PCM: emit(f'r3 = ##{x}','memw(r4++#4) = r3')
                    for j in chain:
                        emit('r4 = ##tap_nodes',f'r0 = memw(r4+#{4*j})','r1 = ##tap_ptr','r2 = #4','r3 = #4',
                             'r4 = memw(r0+#0)','r4 = memw(r4+#8)','callr r4')
                    emit('r7 = ##cursor','r28 = memw(r7+#0)','r4 = ##tap')
                    for _ in PCM: word('memw(r4++#4)')
                    emit('memw(r7+#0) = r28')
    emit('r0 = ##capi'); call(0xb048ecd8)
    emit('r28 = ##cursor','r28 = memw(r28+#0)','r1 = ##results','r2 = sub(r28,r1)','r0 = #1','r6 = #64','trap0(#1)','r0 = #0','r6 = #93','trap0(#1)',
         'zalloc:','allocframe(#8)','r0 = mpyi(r0,r1)','memw(r29+#0) = r0','call bump','r2 = memw(r29+#0)','memw(r29+#4) = r0','r1 = #0','r7 = ##0xb003f660','callr r7','r0 = memw(r29+#4)','dealloc_return','bump:','r7 = ##heap_ptr','r6 = memw(r7+#0)','r0 = add(r0,#15)','r0 = and(r0,#-16)','r0 = add(r0,r6)',
         'r8 = ##heap_end','p0 = cmp.gtu(r0,r8)','if (p0) jump overflow','memw(r7+#0) = r0','r0 = r6','jumpr r31',
         'overflow:','r0 = #111','r6 = #93','trap0(#1)')
    emit('event:', 'r0 = #0','jumpr r31','file_open:', 'allocframe(#8)')
    if odm_fallback:
        emit('memw(r29+#0) = r0', 'r1 = ##filename', 'r7 = ##0xb0059f60', 'callr r7',
             'p0 = cmp.eq(r0,#0)', 'if (!p0) jump open_odm', 'r0 = #0', 'dealloc_return',
             'open_odm:', 'r0 = memw(r29+#0)', 'r1 = ##odm_filename')
    else:
        emit('r1 = ##filename')
    emit('r7 = ##0xb0059f60','callr r7',
         'p0 = cmp.eq(r0,#0)','if (!p0) jump overflow','r0 = ##backing','r0 = memw(r0+#0)','dealloc_return',
         'file_seek:', 'p0 = cmp.eq(r1,#0)','if (!p0) jump overflow','r3 = ##position','p0 = cmp.eq(r2,#2)',
         'r4 = memw(r0+#0)','r4 = mux(p0,r4,#0)','memw(r3+#0) = r4','r0 = #0','jumpr r31',
         'file_tell:', 'r0 = ##position','r0 = memw(r0+#0)','jumpr r31',
         'file_read:', 'p0 = cmp.eq(r1,#1)','if (!p0) jump overflow','r4 = memw(r3+#0)',
         'p0 = cmp.eq(r2,r4)','if (!p0) jump overflow','r4 = ##read_count','memw(r4+#0) += #1',
         'r4 = ##position','r5 = memw(r4+#0)','p0 = cmp.eq(r5,#0)','if (!p0) jump overflow',
         'memw(r4+#0) = r2','allocframe(#8)','memw(r29+#0) = r2','r1 = add(r3,#4)',
         'r7 = ##0xb0040520','callr r7','r0 = memw(r29+#0)','dealloc_return',
         'file_close:', 'r0 = #0','jumpr r31')
    data += [f'results: .space {33792*len(labels)}','.balign 16','heap: .fill 33554432,1,165','heap_end:']
    raw = image(tmp,fw,g,rt,asm,data)
    words=iter(struct.unpack(f'<{len(raw)//4}I',raw))
    out = {}
    baseline = []
    def tag(n): return n.to_bytes(4,'little').decode('ascii')
    for label in labels:
        err,engine,pool,mode,sel,scene,n,dirty,reads = [next(words) for _ in range(9)]
        nodes = []
        while (k:=next(words)):
            wire,processor,on,*counts = [next(words) for _ in range(7)]
            nodes.append(dict(tag=tag(k),wire=hex(wire),processor=hex(processor),enabled=on,sos=counts if tag(k)=='MMS0' else None))
        pcm = []
        for plane in range(4):
            wave = [next(words) for _ in range(2048)]
            if label == 'initial':
                baseline.append(wave)
            elif label == 'reopen':
                assert wave == baseline[plane], f'NORM restore differs on plane {plane}'
            assert 0xa5a5a5a5 not in wave, 'output not written'
            active = [i for i,v in enumerate(wave) if v]
            pcm.append(dict(head_at_onset=wave[active[0]:active[0]+4] if active else [],nonzero=len(active),start=active[:1],sha256=hashlib.sha256(struct.pack('<2048I',*wave)).hexdigest()))
        out[label]=dict(file_reads=reads,error=err,engine=hex(engine),pool=hex(pool),selector_mode=mode,selector=sel,scene=tag(scene),modules=n,transition=dirty,nodes=nodes,pcm_q31=pcm)
        if label.endswith('_tap'):
            for key in ('active_pair_f32', 'amp_only_f32', 'mms_only_f32'):
                out[label][key] = [[f'{next(words):08x}' for _ in range(4)] for _ in range(4)]
    assert list(words)==[]
    return dict(rate=rate,states=out,stdout_len=len(raw),stdout_sha256=hashlib.sha256(raw).hexdigest(),stdout_zlib_b64=base64.b64encode(zlib.compress(raw,9)).decode())


JOBS = [('stock',False,[('initial',None),('stock6',6),('stock1',1)]),
        ('startup',False,[('stale',None)]),
        ('before_norm',True,[('tag_control',None)]),
        ('added',True,[('added1',None),('added6',6)]),
        ('ordinal',True,[('ord1',None),('ord6',6),('ord_back',1),('ord6_again',6),('ord_back2',1),('ord6_tap',6)]),
        ('startup',True,[('startup_tap',None)]),
        ('stock',True,[('reopen',None)])]


def verify(r, donor):
    s = r['states']; n = {44100:20,48000:13,96000:13}[r['rate']]
    def channels(a,b):
        return [x['sha256']==y['sha256'] for x,y in zip(s[a]['pcm_q31'],s[b]['pcm_q31'])]
    prev = None
    for (name,_,stages),reads in zip(JOBS,[1,1,2,3,4,5,6]):
        for k,scene in stages:
            x = s[k]; nodes=x['nodes']
            sys = k in ('stock6','added6')
            hmbu = k in ('ord6','ord6_again','ord6_tap')
            cold = k=='startup_tap'
            assert x['scene'] == ('SYSS' if sys else 'HMBU' if hmbu else 'NORM')
            assert x['selector_mode']==1 and x['selector']==(scene or 1)
            tags = ['AMP0','MMS0'] if sys or hmbu or cold else ['AMP0','PBE0','MBC0','MMS0']
            assert x['file_reads']==reads and x['error']==x['transition']==0
            assert [v['tag'] for v in nodes]==tags and len(tags)==x['modules']
            assert all(v['enabled']==1 for v in nodes) and nodes[-1]['sos']==[0 if hmbu or cold else n]*4
            assert all(y['nonzero']>0 for y in x['pcm_q31'])
            if scene is None:
                assert not prev or x['pool']!=prev['pool'] and x['engine']!=prev['engine']
            else:
                assert x['pool']==prev['pool'] and x['engine']==prev['engine']
                assert all(nodes[0][key] == prev['nodes'][0][key] for key in ('wire','processor'))
                assert nodes[-1]['wire']==prev['nodes'][-1]['wire']
                assert nodes[-1]['processor']!=prev['nodes'][-1]['processor']
            prev=x
    for k in ('stale','added1','ord1','tag_control','reopen'): assert all(channels(k,'initial'))
    cold = s['startup_tap']['active_pair_f32']; hot=s['ord6_tap']['active_pair_f32']
    assert cold[0]+cold[1]==donor['amp_then_mms_pcm_bits']
    # Additional planes use the same amplitudes, including the opposite sign.
    lut=dict(zip(donor['input_bits'],donor['amp_then_mms_pcm_bits']))
    lut.update({f'{int(x,16)^0x80000000:08x}':f'{int(y,16)^0x80000000:08x}' for x,y in list(lut.items()) if int(x,16)})
    extrapolated=[[lut[f'{v:08x}'] for v in PCM[i:i+4]] for i in range(0,16,4)]
    dry = [[f'{x:08x}' for x in PCM[i:i+4]] for i in range(0,16,4)]
    for stage in ('ord6_tap','startup_tap'):
        assert s[stage]['mms_only_f32'] == dry
        assert s[stage]['amp_only_f32'] == s[stage]['active_pair_f32']
    assert hot[1] == dry[1] and hot[3] == dry[3]
    assert cold==extrapolated
    assert [a == b for a,b in zip(hot,cold)] == [True,False,True,False]
    return dict(cold_pair_matches_donor_stereo=True,hot_pair_equals_cold=[a==b for a,b in zip(hot,cold)],
                hot_full_first_equals_cold=channels('ord6','startup_tap'),
                hot_restore_equals_fresh_norm=channels('ord_back','initial'),
                stock_hot_return_equals_fresh_norm=channels('stock1','initial'),
                reread_restore_equals_fresh_norm=channels('reopen','initial'))


def main():
    from sheng_mms5_replay import DONOR_SHA
    donor_path=Path(__file__).with_name('thyme-mms-replay.json')
    donor=json.loads(pinned(donor_path,DONOR_SHA))
    blobs=[pinned(ROOT/k,v) for k,v in HASH.items()]
    result=dict(inputs=HASH,thyme_stdout_report_sha256=DONOR_SHA,
                diagnostic_resource_sha256={k:hashlib.sha256(v).hexdigest() for k,v in fixtures(*blobs[-2:]).items()},
                stages=JOBS,runs=[])
    with tempfile.TemporaryDirectory(dir='/root/sheng-pixelos/diagnostics') as scratch:
        for hz in (44100,48000,96000):
            r=run(Path(scratch),hz,blobs,JOBS)
            d,=[x for x in donor['runs'] if x['rate_hz']==hz]
            r['checks']=verify(r,d); result['runs'].append(r)
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
