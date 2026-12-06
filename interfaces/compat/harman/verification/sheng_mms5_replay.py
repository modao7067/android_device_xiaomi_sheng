#!/usr/bin/env python3
"""Offline four-plane replay of the pinned sheng MiSound5 AMP0/MMS0 subchain."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess as sp
import tempfile

ROOT = Path('/mnt/e/XiaomiPad6SProPort6.18-artifacts/reports/thyme-hk-dsp-module-20261206')
HERE = Path(__file__).resolve().parent
HASH = {
    'sheng/pil/adsp.b42': '0668320a7625774bc98971848eb2b6a93fd4b1f749287bb91be71f31ffe8872e',
    'sheng/pil/adsp.b43': 'b344ce90aad6f03a7c2684f0c9c361d596cec79dba6a5cccf717bde448945261',
    'sheng/pil/adsp.b50': 'b323dd7b449661b84574b333e816df4a07dfee35d590a627e555f24c6fd6a683',
    'sheng/odm/etc/audio/misound_res_spk4ch.bin': '1808aef2cba2f99b90df8b8c793831ef48061a71c87a12bd5324bab1df87b522',
    'thyme/lib/rfsa/adsp/misound_res_spk.bin': 'ebb1755b5ec910046dfc4dc75ddf2e620350eedd788ff5e3e298b6e44a46a4d9',
}
DONOR_SHA = 'ef124378de87639d90f2bb67440bf1018e8a734e78289a11bacc155f85feb1e6'
PCM = [0x3e800000,0,0xbe000000,0x3f000000, 0xbf000000,0x3e000000,0,0x3e800000,
       0,0x3e800000,0xbf000000,0xbe000000, 0x3e000000,0xbe800000,0x3f000000,0]


def pinned(path, digest):
    b = path.read_bytes()
    if hashlib.sha256(b).hexdigest() != digest:
        raise ValueError(f'not pinned: {path}')
    return b


def models(b):
    pos = 32
    table = {}
    while b[pos:pos+4] == b'MODL':
        key, = struct.unpack_from('<I', b, pos+4)
        assert key not in table
        rates = table[key] = {}
        pos += 8
        while b[pos:pos+4] == b'SMPR':
            rate, tag, count = struct.unpack_from('<I4sI', b, pos+4)
            assert tag == b'NSOS' and b[pos+16:pos+20] == b'COEF' and rate not in rates
            coef = pos+20
            pos = coef+24*count
            assert b[pos:pos+4] == b'SCAL'
            rates[rate] = (count, coef, pos+4)
            pos += 4+4*(count+1)
        assert b[pos:pos+4] == b'ENDM'
        pos += 4
    assert b[pos:pos+4] == b'ENDF' and sorted(table) == list(range(22))
    return table


def profile(b, key):
    pos = b.index(b'NUMM')+8
    while b[pos:pos+4] != b'ENDS':
        n, = struct.unpack_from('<I', b, pos+4)
        end = pos+8+n
        if b[pos:pos+4] == key:
            groups = {}
            pos += 8
            while b[pos:pos+4] == b'MODU':
                tag = b[pos+4:pos+8].decode('ascii')
                rec = []
                pos += 8
                while b[pos:pos+4] == tag.encode():
                    rec.append(struct.unpack_from('<iiI', b, pos+4))
                    pos += 16
                groups.setdefault(tag, []).append(rec)
                assert b[pos:pos+4] == b'EMOD'
                pos += 4
            assert b[pos:end] == b'ENDM'
            return {k:v[0] for k,v in groups.items() if k in ('AMP0','MMS0') and len(v)==1}
        pos = end
    raise ValueError(key)


def run(tmp, blobs, rate):
    fw, g, rt, stock, thyme = blobs
    table = models(stock)
    norm, hmbu = profile(stock,b'NORM'), profile(thyme,b'HMBU')
    capacity, = struct.unpack_from('<I', stock, 28)
    assert capacity == 25
    data = ['.balign 8','heap_ptr: .word heap', 'grammar: .space 40',
            f'ctx: .space 144\n.word 4,{rate}\n.space 32',
            'buf: .word 0,0,0,4,4,0,dry,wet,0', 'dry: .word dr,dr+16,dr+32,dr+48',
            'wet: .word wr,wr+16,wr+32,wr+48','dr: .space 64','wr: .space 64']
    asm = ['.global _start','_start:', 'r29 = add(r29,#-16)','r28 = ##results']
    def emit(*lines): asm.extend(lines)
    def call(va): emit(f'r7 = ##{va:#x}', 'callr r7')
    def output(expr): emit('r3 = '+expr, 'memw(r28++#4) = r3')
    # Keep the sheng grammar, model bank and the other NORM modules. Only
    # diagnostic in-memory copies get alternative AMP0/MMS0 record lists.
    def module(tag, rows):
        tag = tag.encode()
        return b'MODU'+tag+b''.join(tag+struct.pack('<iiI',*r) for r in rows)+b'EMOD'
    donor = hmbu['MMS0']
    assert donor == [(-1,-1,0x3f800000),(-1,0,0x41b00000),(-1,1,0x41b00000)]
    descs = ['N','D','Pair','All']
    emit('r0 = ##grammar'); call(0xb06eee48)
    for name, amp, mms in [('N',norm['AMP0'],norm['MMS0']), ('D',hmbu['AMP0'],donor),
                           ('Pair',norm['AMP0'],donor+norm['MMS0'][3:]),
                           ('All',norm['AMP0'],donor+[(-1,i,donor[-1][2]) for i in (2,3)])]:
        pos = stock.index(b'NORM',stock.index(b'NUMM')+8)
        n, = struct.unpack_from('<I',stock,pos+4)
        region = stock[pos+8:pos+8+n]
        for tag,rows in [('AMP0',amp),('MMS0',mms)]:
            before = module(tag,norm[tag]); assert region.count(before)==1
            region = region.replace(before,module(tag,rows))
        b = bytearray(stock[:pos+4]+struct.pack('<I',len(region))+region+stock[pos+8+n:])
        total, = struct.unpack_from('<I',stock,4)
        struct.pack_into('<I',b,4,total+len(b)-len(stock))
        if name == 'N': assert b == stock
        (tmp/name).write_bytes(b)
        data.extend([f'cache{name}: .space 100',f'.word 1,{len(b)}',f'.incbin "{name}"',
                     '.balign 8',f'parsed{name}: .space 40',f'{name}: .word 0',f'{name}amp: .word 0'])
        emit('r0 = ##grammar',f'r1 = ##cache{name}',f'r2 = ##parsed{name}'); call(0xb06ef7e4)
        output('r0'); emit(f'r0 = ##parsed{name}'); output('memw(r0+#4)'); output('memw(r0+#20)')
        emit('r0 = add(r0,#12)', f'r1 = ##{int.from_bytes(b"NORM","little")}'); call(0xb06f0ca8)
        # Scene+8 is its first 0x28-byte descriptor. NORM order comes from
        # the stock profile. Read back the FourCC before using each pointer.
        emit('r4 = add(r0,#8)', f'r5 = ##{name}amp','memw(r5+#0) = r4'); output('memw(r4+#4)')
        emit('r4 = add(r4,#120)',f'r5 = ##{name}','memw(r5+#0) = r4'); output('memw(r4+#4)')
        for i in range(4): output(f'memw(r4+#{16+i*4})')
    def config(wire, desc):
        emit(f'r0 = ##{wire}',f'r1 = ##{desc}','r1 = memw(r1+#0)','r2 = #1'); call(0xb06f5df0)
    def enable(wire, on):
        emit(f'r0 = ##{wire}', f'r1 = #{on}'); call(0xb06fbb40)
    def node(wire, tag):
        data.append(f'{wire}: .word 0,0,0,4\n.space 160')  # diagnostic fade length
        emit('r0 = ##ctx',f'r1 = ##{int.from_bytes(tag.encode(),"little")}',
             f'r2 = #{capacity}',f'r3 = ##{wire}+96'); call(0xb06f5694)
    def render(wire):
        # Save dry input with original Buffer copy, execute wet processing and
        # the stock WireNode fade/bypass. No host routing based on enable bits.
        emit('r0 = ##buf'); call(0xb06f4d5c)
        emit(f'r0 = ##{wire}','r0 = memw(r0+#96)','r1 = ##buf','r2 = #0'); call(0xb06f9e0c)
        emit(f'r0 = ##{wire}','r1 = ##buf'); call(0xb06fbd18)
    def input_block(zero=False):
        emit('r4 = ##wr')
        for x in PCM: emit(f'r3 = ##{0 if zero else x}', 'memw(r4++#4) = r3')
    cases = []
    for i,(label,amp_desc,first,amp_on,mms_on,second) in enumerate([
        ('both_off','Namp','N',0,0,None), ('amp_only','Namp','N',1,0,None),
        ('mms_only','Namp','N',0,1,None), ('norm','Namp','N',1,1,None),
        ('norm_reapply','Namp','N',1,1,'N'), ('warm_pair','Namp','N',1,1,'Pair'),
        ('warm_donor_mms','Namp','N',1,1,'D'), ('warm_all','Namp','N',1,1,'All'),
        ('fresh_all','Namp','All',1,1,None), ('fresh_pair','Namp','Pair',1,1,None),
        ('fresh_donor_rows','Damp','D',1,1,None), ('warm_donor_rows','Namp','N',1,1,'Damp+D'),
        ('warm_donor_amp_only_change','Namp','N',1,1,'Damp'),
        ('restore','Namp','All',1,1,'N'), ('toggle','Namp','N',1,1,'off_on'),
    ]):
        a, m = f'aw{i}', f'mw{i}'
        node(a,'AMP0'); node(m,'MMS0'); config(a,amp_desc); config(m,first)
        if not amp_on: enable(a,0)
        if not mms_on: enable(m,0)
        def settle():
            input_block(True); render(a); render(m)
        def block(stage):
            input_block(); render(a); render(m)
            cases.append((label,stage))
            for w in (a,m):
                emit(f'r0 = ##{w}'); call(0xb06fbb84); output('r0')
                emit(f'r4 = ##{w}'); output('memub(r4+#5)')
            emit(f'r4 = ##{m}','r4 = memw(r4+#96)','r4 = memw(r4+#16)')
            for j in range(4):
                emit(f'r5 = memw(r4+#{4*j})'); output('memw(r5+#16)')
            emit('r4 = ##wr')
            for _ in PCM: output('memw(r4++#4)')
        settle(); block('first')
        if second == 'off_on': enable(a,0); enable(m,0)
        elif second == 'Damp': config(a,'Damp')
        elif second == 'Damp+D': config(a,'Damp'); config(m,'D')
        elif second: config(m,second)
        settle(); block('second')
        if second == 'off_on' or label == 'norm':
            if second == 'off_on': enable(a,1); enable(m,1)
            settle(); block('third')
    size = 4*(9*len(descs)+24*len(cases))
    emit('r0 = #1','r1 = ##results',f'r2 = ##{size}','r6 = #64','trap0(#1)',
         'r0 = #0','r6 = #93','trap0(#1)',
         'bump:', 'r7 = ##heap_ptr','r6 = memw(r7+#0)','r0 = add(r0,#7)','r0 = and(r0,#-8)',
         'r0 = add(r0,r6)','r8 = ##heap_end','p0 = cmp.gtu(r0,r8)','if (p0) jump overflow',
         'memw(r7+#0) = r0','r0 = r6','jumpr r31','overflow:','r0 = #111','r6 = #93','trap0(#1)')
    data.extend([f'results: .space {size}', '.balign 16','heap: .fill 1572864,1,165','heap_end:'])
    sections, link = [], []
    def section(name,va,body,flags='ax',kind='@progbits'):
        sections.append(f'.section .{name},"{flags}",{kind}\n'+body)
        link.append((va,f'.{name} {va:#x} : {{ *(.{name}) }}'))
    for name,b in [('fw',fw),('globals',g),('rt',rt)]: (tmp/name).write_bytes(b)
    section('test',0x200000,'\n'.join(asm))
    section('state',0x400000,'\n'.join(data),'aw'); section('rt',0xb00264b0,'.incbin "rt"')
    section('stub',0xb00f0000,'alloc_stub: r6 = ##bump\njumpr r6')
    pos = base = 0xb0100000
    for end,insn in [(0xb013ced8,'jump alloc_stub'),(0xb024d6a0,'jump alloc_stub'),(0xb024d704,'jump alloc_stub'),
                     (0xb024d70c,'jumpr r31'),(base+len(fw),None)]:
        section(f'fw{pos:x}',pos,f'.incbin "fw",{pos-base},{end-pos}')
        if insn: section(f'patch{end:x}',end,insn)
        pos = end+4
    section('globals',0xb0bf0000,'.incbin "globals"','aw')
    section('zbss',0xb0bf0000+len(g),f'.skip {0xd06000-len(g)}','aw','@nobits')
    (tmp/'probe.s').write_text('\n'.join(sections)+'\n')
    (tmp/'link.ld').write_text('ENTRY(_start)\nSECTIONS {\n'+'\n'.join(s for _,s in sorted(link))+'\n}\n')
    opts = dict(cwd=tmp,env=dict(os.environ,TMPDIR=str(tmp)),check=True)
    sp.run(['llvm-mc-20','-triple=hexagon','-mcpu=hexagonv66','-filetype=obj','probe.s','-o','probe.o'],**opts)
    sp.run(['ld.lld-20','-T','link.ld','probe.o','-o','probe'],**opts)
    raw = sp.check_output(['qemu-hexagon','./probe'],cwd=tmp,timeout=20)
    words = iter(struct.unpack(f'<{size//4}I',raw))
    parser = {}
    slots = {}
    for d in descs:
        rc, scenes, maxs, amp, mms = [next(words) for _ in range(5)]
        parser[d] = [rc,scenes,maxs,amp.to_bytes(4,'little').decode(),mms.to_bytes(4,'little').decode()]
        slots[d] = [bool(next(words)) for _ in range(4)]
    result = {}
    for label,stage in cases:
        ae,ad,me,md = [next(words) for _ in range(4)]
        counts = [next(words) for _ in range(4)]
        pcm = [[f'{next(words):08x}' for _ in range(4)] for _ in range(4)]
        result.setdefault(label,{})[stage] = dict(enable=[ae,me],dirty=[ad,md],sos=counts,pcm=pcm)
    return dict(rate=rate,model0_nsos=table[0][rate][0],parser=parser,slots=slots,cases=result,qemu_stdout_hex=raw.hex())


def verify(r, donor):
    n, c = r['model0_nsos'], r['cases']
    assert n > 0 and donor['rate_hz'] == r['rate']
    assert all(x == [0,24,25,'AMP0','MMS0'] for x in r['parser'].values())
    assert r['slots'] == {'N':[1]*4, 'D':[0]*4, 'Pair':[0,0,1,1], 'All':[0]*4}
    dry = [[f'{v:08x}' for v in PCM[i:i+4]] for i in range(0,16,4)]
    donor_out = donor['amp_then_mms_pcm_bits']
    assert donor['input_bits'] == dry[0]+dry[1] and donor['cases']['after_HMBU_index1']['sections'] == [0,0]
    def flt(bits): return struct.unpack('>f', bytes.fromhex(bits))[0]
    for key, stages in c.items():
        for stage, x in stages.items():
            flags = {'both_off':[0,0], 'amp_only':[1,0], 'mms_only':[0,1]}.get(key,[1,1])
            if key == 'toggle' and stage == 'second': flags = [0,0]
            assert x['enable'] == flags and x['dirty'] == [0,0], (key,stage)
            if key in ('fresh_all','fresh_donor_rows') or (key=='restore' and stage=='first'): sos = [0]*4
            elif key == 'fresh_pair': sos = [0,0,n,n]
            else: sos = [n]*4
            assert x['sos'] == sos, (key,stage,x['sos'])
    for stage in ('first','second'):
        pcm = lambda key: c[key][stage]['pcm']
        amp, mms, norm = pcm('amp_only'), pcm('mms_only'), pcm('norm')
        assert pcm('both_off') == dry and pcm('fresh_all') == amp
        assert pcm('fresh_pair') == amp[:2]+norm[2:]
        for i in range(4):
            gain = 10**((2 if i<2 else -3)/20)
            assert all(abs(flt(y)-gain*flt(x)) < 1e-6 for x,y in zip(dry[i],amp[i]))
            assert dry[i] != mms[i] and norm[i] not in (dry[i],amp[i],mms[i])
        assert pcm('fresh_donor_rows')[0]+pcm('fresh_donor_rows')[1] == donor_out
        for key in ('norm_reapply','warm_pair','warm_all','warm_donor_mms'):
            assert pcm(key) == norm, (key,stage)
    assert c['warm_donor_rows']['first'] == c['norm']['first']
    assert c['warm_donor_rows'] == c['warm_donor_amp_only_change']
    assert all(a != b for a,b in zip(c['warm_donor_rows']['second']['pcm'],c['fresh_donor_rows']['second']['pcm']))
    assert c['restore']['second'] == c['norm']['first']
    assert c['toggle']['first'] == c['norm']['first'] and c['toggle']['second']['pcm'] == dry
    assert c['toggle']['third']['pcm'] != dry
    return {'thyme_HMBU_after_index1_sos':donor['cases']['after_HMBU_index1']['sections'],
            'thyme_AMP0_MMS0_ch0_ch1':donor_out,
            'cold_donor_rows_match_on_shared_planes':True,
            'warm_donor_rows_equal_amp_only_change':True,
            'toggle_third_equals_continuously_enabled':c['toggle']['third']==c['norm']['third']}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root',type=Path,default=ROOT)
    opt = ap.parse_args()
    blobs = [pinned(opt.root/name,sha) for name,sha in HASH.items()]
    donor = json.loads(pinned(HERE/'thyme-mms-replay.json',DONOR_SHA))
    out = dict(inputs=HASH, thyme_replay_sha256=DONOR_SHA,
               input_f32_bits_by_plane=[[f'{v:08x}' for v in PCM[i:i+4]] for i in range(0,16,4)], runs=[])
    # WSL-native scratch; only the JSON goes to stdout.
    with tempfile.TemporaryDirectory(dir='/root/sheng-pixelos/diagnostics') as scratch:
        for hz in (44100,48000,88200,96000,192000):
            r = run(Path(scratch),blobs,hz)
            d, = [d for d in donor['runs'] if d['rate_hz'] == hz]
            r['comparison'] = verify(r,d)
            out['runs'].append(r)
    print(json.dumps(out,indent=2))


if __name__ == '__main__':
    main()
