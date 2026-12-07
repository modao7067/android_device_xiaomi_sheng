#!/usr/bin/env python3
"""Replay the OS3 MiSound5 model lookup and scene selector using stock Hexagon packets."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile

FW_BASE = 0xb0100000
STOCK = {
    'sheng/pil/adsp.b42': '0668320a7625774bc98971848eb2b6a93fd4b1f749287bb91be71f31ffe8872e',
    'thyme/lib/rfsa/adsp/misound_res_spk.bin': 'ebb1755b5ec910046dfc4dc75ddf2e620350eedd788ff5e3e298b6e44a46a4d9',
    'sheng/odm/etc/audio/misound_res_spk.bin': '2e38e26259bd37c6f1cd0e2401bfddd5fc0cb3667ea914e3df65b39efcb3efba',
    'sheng/odm/etc/audio/misound_res_spk4ch.bin': '1808aef2cba2f99b90df8b8c793831ef48061a71c87a12bd5324bab1df87b522',
}

POWER = {
    'game': '035165b814ef8eb55fa5ae3155ef06a1a43dd03b0264a0f4cc759b2652e6a5cf',
    'sva': '615f6a7179f317da4c4c627dfa010a43908177c2012b72c2a4f9db6bc329aba9',
    'video': '68784a5defc0e11955fb1a20f914ddef9af7275b340322639461b868edba4550',
}
def parse_resource(blob):
    def word(pos):
        return struct.unpack_from('<I', blob, pos)[0]

    # These exact-hash SPKD files use four-byte aligned model headers before NUMM.
    if blob[:4] != b'SPKD':
        raise ValueError('expected SPKD header')
    end = blob.index(b'NUMM')
    models = [word(i + 4) for i in range(0, end, 4) if blob[i:i+4] == b'MODL']
    pos = end + 8
    profiles = {}
    for _ in range(word(end + 4)):
        tag = blob[pos:pos+4].decode('ascii')
        limit = pos + 8 + word(pos + 4)
        pos += 8
        groups = []
        while blob[pos:pos+4] == b'MODU':
            module = blob[pos+4:pos+8]
            pos += 8
            params = []
            while blob[pos:pos+4] == module:
                params.append(struct.unpack_from('<iif', blob, pos+4))
                pos += 16
            if blob[pos:pos+4] != b'EMOD':
                raise ValueError(f'invalid module boundary at {pos:#x}')
            if module == b'MMS0':
                groups.append(params)
            pos += 4
        if pos + 4 != limit or blob[pos:limit] != b'ENDM':
            raise ValueError(f'invalid group boundary at {pos:#x}')
        profiles[tag] = groups
        pos = limit
    if blob[pos:pos+8] != b'ENDSEND0':
        raise ValueError('missing end of resource')
    return models, profiles


def replay(firmware, models, cases):
    # Keep PC-relative calls/branches at their original displacement. Only the
    # harness exits at the parser continuation and the two WireNode branch targets use new code.
    base = 0xb06efdb8
    slices = [(base, 0xb06efe08, 'slot'), (0xb06f0aa8, 0xb06f0ad8, 'has_key'),
              (0xb06f0bf8, 0xb06f0c2c, 'get_word'), (0xb06f0ca8, 0xb06f0cc8, 'get_model'),
              (0xb06f1198, 0xb06f11f8, 'scene'), (0xb06f5ec8, 0xb06f5ee4, 'wire_model')]
    asm = ['.text', '.balign 4', 'slices:']
    for start, stop, name in slices:
        asm += [f'.org {start-base}', name + ':',
                '.byte ' + ','.join(map(str, firmware[start-FW_BASE:stop-FW_BASE]))]
        if name == 'slot':
            asm.append('jumpr r28')
        if name == 'wire_model':
            asm += ['r0 = #0', 'jumpr r28', f'.org {0xb06f5ef0-base}', 'r0 = #1', 'jumpr r28']
    asm += ['.global _start', '_start:', 'r18 = ##slots', 'r0 = ##model_map',
            'memw(r29+#0) = r0', 'r20 = ##results']
    for i, (idx, _) in enumerate(cases):
        asm += ['r0 = #-1', f'memw(r18+#{16+4*idx}) = r0', f'r22 = ##record{i}', f'r28 = ##done{i}', 'jump slot', f'done{i}:',
                f'r0 = memw(r18+#{16+4*idx})', 'memw(r20++#4) = r0']
    # The scene map is synthetic, keyed with entries observed in the stock
    # initializer. Test the map adapter, independently of resource loading.
    for value in [1, 2, 6, 99]:
        asm += ['r0 = ##context', f'r1 = #{value}', 'r2 = r20', 'call scene', 'r20 = add(r20,#4)']
    asm.append('r23 = r20')
    for i, (ptr, rate) in enumerate([('null_slot', 48000), ('sos_slot', 44100), ('sos_slot', 48000)]):
        asm += [f'r20 = ##{ptr}', f'r18 = ##{rate}', f'r28 = ##wire_done{i}', 'jump wire_model',
                f'wire_done{i}:', 'memw(r23++#4) = r0']
    nbytes = 4 * (len(cases) + 4 + 3)
    asm += ['r0 = #1', 'r1 = ##results', f'r2 = ##{nbytes}', 'r6 = #64', 'trap0(#1)',
            'r0 = #0', 'r6 = #93', 'trap0(#1)', '.data', '.balign 8', 'slots: .space 40',
            'null_slot: .word 0', 'sos_slot: .word sos_model', 'sos_model: .word 0,rate_node',
            'rate_node: .word 48000,0,1,0', 'model_map: .word model0', 'context: .word 0,0,0,scene1,0,0,0',
            'scene1: .word 1,0x4d524f4e,0,scene2', 'scene2: .word 2,0x49564f4d,0,scene20',
            'scene20: .word 20,0x55424d48,0,0', f'results: .space {nbytes}']
    # Distinct nonzero markers stand in for SOS model pointers. No coefficient
    # data or amplifier settings enter the harness.
    for i, key in enumerate(models):
        link = f'model{i+1}' if i+1 < len(models) else '0'
        asm.append(f'model{i}: .word {key},0,{key+1},{link}')
    for i, (idx, value) in enumerate(cases):
        bits = struct.unpack('<I', struct.pack('<f', value))[0]
        asm.append(f'record{i}: .word -1,{idx},{bits}')
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        env = dict(os.environ, TMPDIR=str(tmp))
        (tmp/'probe.s').write_text('\n'.join(asm)+'\n')
        subprocess.run(['llvm-mc-20','-triple=hexagon','-mcpu=hexagonv67','-filetype=obj','probe.s','-o','probe.o'], cwd=tmp, env=env, check=True)
        subprocess.run(['ld.lld-20','-e','_start','probe.o','-o','probe'], cwd=tmp, env=env, check=True)
        raw = subprocess.check_output(['qemu-hexagon','./probe'], cwd=tmp, env=env, timeout=15)
    return struct.unpack(f'<{nbytes//4}I',raw)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('evidence_root', type=Path)
    root = ap.parse_args().evidence_root.resolve()
    hashes = dict(STOCK)
    hashes.update({f'sheng/odm/etc/audio/misound_res_spk_power_{k}.bin': v for k, v in POWER.items()})
    inventories = {}
    fw_name, thyme_name, base_name, four_name = STOCK.keys()
    labels = {thyme_name: 'thyme', base_name: 'sheng_base', four_name: 'sheng_4ch'}
    for name, digest in hashes.items():
        blob = (root / name).read_bytes()
        if hashlib.sha256(blob).hexdigest() != digest:
            raise ValueError(f'unexpected stock input: {name}')
        if name == fw_name:
            firmware = blob
            continue
        ids, groups = parse_resource(blob)
        label = labels.get(name, Path(name).stem)
        inventories[label] = dict(model_ids=ids, group_names=list(groups),
                                  mms={k: groups[k] for k in ('NORM', 'MOVI', 'SYSS', 'HMBU') if k in groups})
    ids = inventories['sheng_4ch']['model_ids']
    cases = [(i, float(value)) for value in (0, 10, 20, 21, 22) for i in range(4)]
    # Exercise a fractional key as well. Each destination starts at 0xffffffff.
    cases.append((0, 10.9))
    actual = replay(firmware, ids, cases)
    expected = [int(v)+1 if int(v) in ids else 0 for _, v in cases]
    expected += [int.from_bytes(k,'little') for k in (b'NORM',b'MOVI',b'HMBU',b'NORM')]
    expected += [0, 0, 1]
    if list(actual) != expected:
        raise ValueError(f'QEMU mismatch: {actual!r}')
    scene_words = actual[len(cases):len(cases) + 4]
    wire_cases = ('null_slot_at_48000', 'model_without_44100', 'model_with_48000')
    result = dict(
        stock=hashes, resources=inventories,
        model_lookup=[dict(index=i, value=v, returned_marker=p) for (i, v), p in zip(cases, actual)],
        wire_node_branch={k: 'read_rate_entry' if v else 'diagnostic_0x31'
                          for k, v in zip(wire_cases, actual[-3:])},
        zero_flag_scene_map=[x.to_bytes(4, 'little').decode() for x in scene_words],
    )
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
