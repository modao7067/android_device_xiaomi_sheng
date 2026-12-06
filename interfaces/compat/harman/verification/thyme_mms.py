#!/usr/bin/env python3
"""Run pinned MiSound4 packets on the unmodified thyme donor resource (no device)."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess as sp
import tempfile

ROOT = Path('/mnt/e/XiaomiPad6SProPort6.18-artifacts/reports/thyme-hk-dsp-module-20261206/thyme')
HASH = {'pil/adsp.b11': '26d48990c7016437fb4266fa94b6f2b1f8e77e16e1ff14b5c88ddafbbfa5b993',
        'pil/adsp.b16': 'ca4659b936bfb8b78f2f136684a718fcddfd52ef16d149a9825fc467178b9ccb',
        'pil/adsp.b12': '29ce7b753e1aed5e7d32c560b270eadb3e69c7be92aa8eaa5d91d62d3e744883',
        'lib/rfsa/adsp/misound_res_spk.bin': 'ebb1755b5ec910046dfc4dc75ddf2e620350eedd788ff5e3e298b6e44a46a4d9'}


def model_table(blob):
    pos = 32
    models = {}
    while blob[pos:pos+4] == b'MODL':
        key, = struct.unpack_from('<I', blob, pos+4)
        pos += 8
        rates = {}
        while blob[pos:pos+4] == b'SMPR':
            rate, nsos, count = struct.unpack_from('<I4sI', blob, pos+4)
            assert nsos == b'NSOS' and blob[pos+16:pos+20] == b'COEF'
            pos += 20 + 24*count
            assert blob[pos:pos+4] == b'SCAL'
            rates[rate] = count
            pos += 4 + 4*(count+1)
        assert blob[pos:pos+4] == b'ENDM' and key not in models
        pos += 4
        models[key] = rates
    assert blob[pos:pos+4] == b'ENDF' and sorted(models) == list(range(22))
    return models


def run(root, tmp, rate):
    blobs = []
    for name, digest in HASH.items():
        b = (root/name).read_bytes()
        if hashlib.sha256(b).hexdigest() != digest:
            raise ValueError(f'not pinned: {name}')
        blobs.append(b)
    fw, runtime, globals_data, donor = blobs
    models = model_table(donor)
    rate_bits, = struct.unpack('<I', struct.pack('<f', rate))
    # Section VAs preserve absolute data/vtable references and PC-relative calls.
    regions = [('rt', 0xb0149000, runtime)]
    start = 0xb0200000
    for name, end, after in [('pre',0xb072ab98,0xb072ab9c),
                             ('middle',0xb072d210,0xb072d21c),
                             ('next',0xb072d290,0xb072d29c),
                             ('post',0xb0200000+len(fw),0)]:
        regions.append((name,start,fw[start-0xb0200000:end-0xb0200000]))
        start = after
    sections, link = [], []
    def section(name, va, body, flags='ax'):
        sections.append(f'.section .{name},"{flags}"\n'+body)
        link.append(f'.{name} {va:#x} : {{ *(.{name}) }}')
    for name, va, data in regions:
        (tmp/name).write_bytes(data)
        section(name, va, f'.incbin "{name}"')
    section('free', 0xb072ab98, 'jumpr r31')
    section('new_array', 0xb072d210, 'r6 = ##bump\njumpr r6')
    section('new_object', 0xb072d290, 'r6 = ##bump\njumpr r6')
    (tmp/'globals').write_bytes(globals_data)
    section('globals', 0xb0caa000, '.incbin "globals"', 'aw')
    section('file_size', 0xb172fa40, f'.word 0,{len(donor)},0,0', 'a')
    (tmp/'donor').write_bytes(donor)
    section('resource', 0x300000, '.incbin "donor"', 'a')
    # Select real MMS0 records from the named, length-delimited profiles.
    def record(profile, idx):
        start = donor.index(profile, donor.index(b'NUMM')+8)
        size, = struct.unpack_from('<I', donor, start+4)
        limit = start+8+size
        assert donor[limit-4:limit] == b'ENDM'
        off = donor.index(b'MODUMMS0', start+8, limit)+8
        while donor[off:off+4] == b'MMS0':
            target, i, value = struct.unpack_from('<iif', donor, off+4)
            if i == idx and target == -1:
                return off, value
            off += 16
        raise ValueError((profile,idx))
    # Statically initialized file handle points at the full resource. SP position
    # 0x10 is the MMFD start just after SPMD and its byte length.
    data = ['.balign 8','cursor: .word 0x300000,0x30fa14,0,0,16,0',
            f'context: .word 0,{rate_bits:#x},2', 'chain: .word 0,items,0,0',
            'items: .space 64','heap_ptr: .word heap','pcm_ptrs: .word left,right',
            'left: .space 16','right: .space 16','descriptor: .space 16','results: .space 2048',
            '.balign 16','heap: .fill 131072,1,165','heap_end:']
    asm = ['.global _start','_start:', 'r29 = add(r29,#-16)','r28 = ##results',
           'r0 = ##context','r1 = ##chain','r2 = ##cursor']
    def call(va):
        asm.extend([f'r7 = ##{va:#x}', 'callr r7'])
    call(0xb08af8a4)  # parse both modules and all HMBU records through ENDM
    asm += ['memw(r28++#4) = r0','r2 = ##chain','r3 = memw(r2+#12)',
            'memw(r28++#4) = r3','r2 = ##cursor','r3 = memw(r2+#4)',
            'memw(r28++#4) = r3','r2 = ##items','r26 = memw(r2+#4)']
    samples = [0x3e800000,0,0xbe000000,0x3f000000,0xbf000000,0x3e000000,0,0x3e800000]
    labels = []
    def observe(label):
        labels.append(label)
        asm.extend(['r2 = memw(r26+#0)','memw(r28++#4) = r2',
                    'r2 = memw(r26+#8)','memw(r28++#4) = r2','r3 = memw(r26+#16)'])
        for i in [0,4]:
            asm.extend([f'r4 = memw(r3+#{i})','r5 = memw(r4+#16)','memw(r28++#4) = r5',
                        'r5 = memw(r4+#12)','r5 = memw(r5+#0)','memw(r28++#4) = r5'])
        asm.append('r3 = ##left')
        for bits in samples:
            asm.extend([f'r4 = ##{bits:#x}','memw(r3++#4) = r4'])
        # Invoke the actual MMS0 node process via its constructed vtable.
        asm.extend(['r0 = r26','r1 = ##pcm_ptrs','r2 = #2','r3 = #4',
                    'r4 = memw(r0+#0)','r4 = memw(r4+#8)','callr r4','r3 = ##left'])
        for _ in samples:
            asm.extend(['r4 = memw(r3++#4)','memw(r28++#4) = r4'])
    observe('fresh_HMBU')
    records = []
    for profile, i in [('MOVI',0),('NORM',1),('HMBU',0),('HMBU',1)]:
        off, value = record(profile.encode(), i)
        records.append(dict(profile=profile, offset=hex(off), index=i, value=value))
        asm += [f'r6 = ##{0x300000+off}', 'r0 = ##context','r1 = ##chain',
                'r2 = ##tag','r3 = memw(r6+#4)','r4 = memw(r6+#8)',
                'r5 = memw(r6+#12)','r7 = ##cursor','memw(r29+#0) = r7']
        call(0xb08afc40)
        observe(f'after_{profile}_index{i}')
    # Separate direct call to the stock reader with its caller's zeroed descriptor.
    asm += ['r0 = ##cursor','r1 = ##descriptor',f'r2 = ##{rate}','r3 = #22']
    call(0xb08afd24)
    asm += ['r2 = ##descriptor']
    for _ in range(4):
        asm += ['r3 = memw(r2++#4)','memw(r28++#4) = r3']
    # Reuse the two stock nodes on freshly loaded input, in donor list order.
    asm.append('r3 = ##left')
    for bits in samples:
        asm.extend([f'r4 = ##{bits:#x}','memw(r3++#4) = r4'])
    for offset in (0, 4):
        asm += ['r4 = ##items',f'r0 = memw(r4+#{offset})','r1 = ##pcm_ptrs',
                'r2 = #2','r3 = #4','r4 = memw(r0+#0)','r4 = memw(r4+#8)','callr r4']
    asm.append('r3 = ##left')
    for _ in samples:
        asm.extend(['r4 = memw(r3++#4)','memw(r28++#4) = r4'])
    data.append('tag: .asciz "MMS0"')
    size = 4*(3+4+len(samples)+len(labels)*(6+len(samples)))
    asm += ['r0 = #1','r1 = ##results',f'r2 = #{size}','r6 = #64','trap0(#1)',
            'r0 = #0','r6 = #93','trap0(#1)', 'bump:', 'r7 = ##heap_ptr',
            'r6 = memw(r7+#0)','r0 = add(r0,#7)','r0 = and(r0,#-8)',
            'r0 = add(r0,r6)','r8 = ##heap_end','p0 = cmp.gtu(r0,r8)',
            'if (p0) jump overflow','memw(r7+#0) = r0','r0 = r6','jumpr r31',
            'overflow:', 'r0 = #111','r6 = #93','trap0(#1)']
    section('test', 0x200000, '\n'.join(asm)); section('state', 0x400000, '\n'.join(data), 'aw')
    (tmp/'probe.s').write_text('\n'.join(sections)+'\n')
    (tmp/'link.ld').write_text('ENTRY(_start)\nSECTIONS {\n'+'\n'.join(sorted(link,key=lambda x:int(x.split()[1],16)))+'\n}\n')
    opts = dict(cwd=tmp,env=dict(os.environ,TMPDIR=str(tmp)),check=True)
    sp.run(['llvm-mc-20','-triple=hexagon','-mcpu=hexagonv66','-filetype=obj','probe.s','-o','probe.o'],**opts)
    sp.run(['ld.lld-20','-T','link.ld','probe.o','-o','probe'],**opts)
    raw = sp.check_output(['qemu-hexagon','./probe'],cwd=tmp,timeout=12)
    if len(raw) != size:
        raise ValueError(f'short stdout: {len(raw)} / {size}')
    words = iter(struct.unpack(f'<{size//4}I',raw))
    rc, count, end = [next(words) for _ in range(3)]
    cases = {}
    for label in labels:
        vt, enabled, n0, g0, n1, g1 = [next(words) for _ in range(6)]
        cases[label] = dict(vtable=hex(vt),enabled=enabled,sections=[n0,n1],gain0_bits=[hex(g0),hex(g1)],
                            pcm_bits=[f'{next(words):08x}' for _ in samples])
    descriptor = [next(words) for _ in range(4)]
    assert descriptor == [24,0,0,0]
    both = [f'{next(words):08x}' for _ in samples]
    source = [f'{x:08x}' for x in samples]
    assert both != source
    n0, n1 = models[10][rate], models[0][rate]
    expected = [[0,0],[n0,0],[n0,n1],[0,n1],[0,0]]
    assert (rc, count, end) == (0, 2, 0x30fa80)
    for case, counts in zip(cases.values(), expected):
        assert case['sections'] == counts and case['vtable'] == '0xb0c00024'
        assert case['enabled'] == 1 and case['gain0_bits'] == ['0x3f800000']*2
        for i, active in enumerate(counts):
            side = slice(4*i,4*i+4)
            assert (case['pcm_bits'][side] == source[side]) == (active == 0)
    return dict(rate_hz=rate,key22_descriptor=descriptor,amp_then_mms_pcm_bits=both,resource_cursor_end=hex(end-0x300000),parser_rc=rc,nodes=count,
                input_bits=[f'{x:08x}' for x in samples],records=records,cases=cases,
                qemu_stdout_hex=raw.hex())


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',default=ROOT,type=Path)
    args = p.parse_args()
    with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
        runs = [run(args.root.resolve(), Path(tmp), rate) for rate in (44100, 48000, 88200, 96000, 192000)]
        print(json.dumps(dict(inputs=HASH, evidence_root=str(args.root.resolve()), runs=runs), indent=2))
