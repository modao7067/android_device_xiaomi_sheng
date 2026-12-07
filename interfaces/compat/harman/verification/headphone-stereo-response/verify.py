#!/usr/bin/env python3
"""Replay a continuous stereo phrase on the two stock headphone processors.

Usage: python3 -B verify.py LEGACY_PROBES OUTPUT_DIR
All original components are hash checked. Only scratch files and OUTPUT_DIR are written.
"""
import argparse
from array import array
from hashlib import sha256
import importlib.util
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import wave

sys.dont_write_bytecode = True

VER = Path(__file__).resolve().parents[1]
RATE, BLOCK, PHRASE = 48000, 2048, 24
FRAMES = PHRASE * BLOCK
PHASES = ('on', 'off', 'restored')
HOST_HASH = 'c4a3a0f764c9e35cd80967d3fdda2b8835947b751b2637e3ad3438094e7f5a08'
DONOR_HASH = '6f431ffad1891da0cdbb906a47c586da9516615a3635ff4a2a9d9c012a5368e3'


def digest(data):
    return sha256(data).hexdigest()


def checked(path, expected):
    data = path.read_bytes()
    if digest(data) != expected:
        raise ValueError(f'input hash mismatch: {path}')
    return data


def phrase():
    # Four 256-ms notes with a bass line. Both stereo channels have pitched content.
    # Identical input level in every run, with only note-envelope ramps.
    pcm = array('i')
    length = FRAMES // 4
    for melody, bass in zip((64, 67, 69, 67), (48, 52, 53, 55)):
        treble_hz, bass_hz = (440 * 2 ** ((n - 69) / 12) for n in (melody, bass))
        for i in range(length):
            t = 2 * math.pi * i / RATE
            env = min(i / 192, (length - 1 - i) / 480, 1) * math.exp(-1.2 * i / length)
            high = math.sin(t * treble_hz) + .25 * math.sin(2 * t * treble_hz)
            low = math.sin(t * bass_hz) + .15 * math.sin(3 * t * bass_hz)
            for sample in (.18 * high + .12 * low, .12 * high + .18 * low):
                pcm.append(round(sample * env * 2**31))
    return pcm.tobytes()


def candidate(host, donor, scenarios):
    pos, stock_groups = scenarios(host)
    _, donor_groups = scenarios(donor)
    assert b'HMBU' not in stock_groups
    lo, hi = donor_groups[b'HMBU']
    hmbu = donor[lo:hi]
    assert len(hmbu) == 820 and hmbu.count(b'MODU') == 2
    offset = stock_groups[b'OAL2'][0]
    blob = bytearray(host[:offset] + hmbu + host[offset:])
    for field, delta in ((4, len(hmbu)), (pos + 4, 1)):
        old, = struct.unpack_from('<I', host, field)
        struct.pack_into('<I', blob, field, old + delta)
    _, groups = scenarios(bytes(blob))
    start, end = groups[b'HMBU']
    assert blob[start:end] == hmbu
    restored = blob[:start] + blob[end:]
    for field in (4, pos + 4):
        restored[field:field + 4] = host[field:field + 4]
    assert restored == host
    return bytes(blob), dict(donor_offset=lo, inserted_at=offset, bytes=len(hmbu), sha256=digest(hmbu),
                             candidate_sha256=digest(blob), recovered_original_sha256=digest(restored))


def stages(cycle):
    requests = {0: 1, PHRASE: 6, PHRASE * 2: 1} if cycle else {0: 1}
    return [(f'b{i:03}', requests.get(i)) for i in range(PHRASE * 3)]


def set_planes(directory, pcm):
    samples = array('i', pcm)
    for channel, name in enumerate(('left', 'right')):
        (directory / name).write_bytes(samples[channel::2].tobytes())


def sheng_host(legacy, work, *, include_common=False):
    source = checked(legacy / 'replay.py', HOST_HASH).decode()
    # Keep the original init, SET, process, readback, allocator and file services.
    # Load each channel from an immutable plane and process one block per observation.
    source = source.replace("        for _ in range(12): process('zeros')", '''
        for channel, name in enumerate(('left', 'right')):
            offset = int(stage[1:]) % PHRASE * 8192
            label = f'{stage}_{name}'
            data.append(f'{label}: .incbin "{name}",{offset},8192')
            emit(f'r0 = ##in{channel}', f'r1 = ##{label}', 'r2 = ##8192')
            call(0xb0040520)
''')
    source = source.replace("VER = Path('/root/sheng-pixelos/android/device/xiaomi/sheng/interfaces/compat/harman/verification')", 'VER = Path(' + repr(str(VER)) + ')')
    if include_common:
        # The original observer selects the middle group using the node slot byte.
        # Remove only that observation filter. LWN1..4 are inactive list markers.
        slot_filter = "'r3 = memub(r5+#160)','p0 = cmp.eq(r3,#2)',f'if (!p0) jump skip_{stage}',"
        check = 'n["processor"] != "0x0"'
        marker_check = '(n["processor"] != "0x0" or (n["tag"] in ("LWN1", "LWN2", "LWN3", "LWN4") and n["enabled"] == 0))'
        assert source.count(slot_filter) == source.count(check) == 1
        source = source.replace(slot_filter, '').replace(check, marker_check)
    path = work / 'sheng_host.py'
    path.write_text(source)
    spec = importlib.util.spec_from_file_location('sheng_host', path)
    host = importlib.util.module_from_spec(spec)
    host.PHRASE = PHRASE
    spec.loader.exec_module(host)
    return host


def sheng_run(host, directory, fw, blob, pcm, cycle):
    directory.mkdir()
    set_planes(directory, pcm)
    host.OUT = directory
    state = host.run(directory, blob, stages(cycle), *fw)
    return read_blocks(directory, state), state


def thyme_run(legacy, directory, pcm, cycle):
    directory.mkdir()
    source = checked(legacy / 'thyme_replay.py', DONOR_HASH).decode()
    jobs = stages(cycle)
    source = source.replace('scenes = [None,6,4,1]', f'scenes = {[s for _, s in jobs]!r}')
    source = source.replace('for scene in scenes:', 'for i, scene in enumerate(scenes):')
    source = source.replace("for inp in ['silence']*12 + ['signal']:", "for inp in ['signal']:")
    source = source.replace('fill_{scene}', 'fill_{i}')
    source = source.replace("asm += ['r0 = ##engine',f'r1 = ##{inp}'", """asm += ['r0 = ##signal', f'r1 = ##left+{(i % PHRASE) * 8192}', 'memw(r0+#0) = r1',
                f'r1 = ##right+{(i % PHRASE) * 8192}', 'memw(r0+#4) = r1']
        asm += ['r0 = ##engine',f'r1 = ##{inp}'""")
    source = source.replace('assert len(samples)==2048', 'assert len(samples)==2048*PHRASE')
    source = source.replace("struct.pack('<2048i',", "struct.pack(f'<{len(samples)}i',")
    source = source.replace("('thyme_original','thyme6','thyme4','thyme1')", repr([name for name, _ in jobs]))
    expected = ['HMBU' if cycle and PHRASE <= i < 2 * PHRASE else 'NORM' for i in range(len(jobs))]
    source = source.replace("['NORM','HMBU','HMBU','NORM']", repr(expected))
    (directory / 'input.s32le').write_bytes(pcm)
    exe = directory / 'thyme.py'
    exe.write_text(f'PHRASE = {PHRASE}\n' + source)
    subprocess.run([sys.executable, '-B', exe], cwd=directory, check=True, timeout=90)
    state = json.loads((directory / 'thyme-result.json').read_text())
    return read_blocks(directory, state), state


def read_blocks(directory, states):
    blocks = []
    for name, state in states.items():
        data = (directory / (name + '.s32le')).read_bytes()
        assert len(data) == 8 * BLOCK and digest(data) == state['sha256']
        blocks.append(data)
    assert len(blocks) == 3 * PHRASE
    return b''.join(blocks)


def stats(a, b):
    first, last, peak, different, power = None, None, 0, 0, 0
    for i, ((l, r), (u, v)) in enumerate(zip(struct.iter_unpack('<ii', a), struct.iter_unpack('<ii', b))):
        dl, dr = l - u, r - v
        if dl or dr:
            first = i if first is None else first
            last, different = i, different + 1
        peak = max(peak, abs(dl), abs(dr))
        power += dl * dl + dr * dr
    assert len(a) == len(b) == 8 * FRAMES
    return dict(different_frames=different, first=first, last=last, max_abs_q31=peak,
                rms_delta_full_scale=round(math.sqrt(power / (2 * FRAMES)) / 2**31, 9))


def compare(a, b):
    return {key: stats(a[i*8*FRAMES:(i+1)*8*FRAMES], b[i*8*FRAMES:(i+1)*8*FRAMES])
            for i, key in enumerate(PHASES)}


def wav(directory, name, pcm):
    path = directory / (name + '.wav')
    with wave.open(str(path), 'wb') as w:
        w.setparams((2, 4, RATE, 0, 'NONE', 'not compressed'))
        w.writeframes(pcm)
    return dict(wav_sha256=digest(path.read_bytes()), pcm_sha256=digest(pcm))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('probes', type=Path)
    ap.add_argument('output', type=Path)
    args = ap.parse_args()
    assert sys.byteorder == 'little' and array('i').itemsize == 4
    pcm = phrase()
    with tempfile.TemporaryDirectory() as scratch:
        tmp = Path(scratch)
        host = sheng_host(args.probes.resolve(), tmp)
        fw = [host.pinned(host.ROOT / name, host.HASH[name]) for name in ('sheng/pil/adsp.b42', 'sheng/pil/adsp.b43', 'sheng/pil/adsp.b50')]
        # Same external firmware logging service used by the original CAPI fixture.
        offset = 0xb003aefc - 0xb00264b0
        fw[2] = fw[2][:offset] + bytes.fromhex('00c09f52') + fw[2][offset + 4:]
        target_key = 'sheng/odm/etc/audio/misound_res_headphone.bin'
        donor_key = 'thyme/lib/rfsa/adsp/misound_res_headphone.bin'
        stock = host.pinned(host.ROOT / target_key, host.HP[target_key])
        donor = host.pinned(host.ROOT / donor_key, host.HP[donor_key])
        added, identity = candidate(stock, donor, host.scenarios)
        data, states = {}, {}
        for name, blob, cycle in [('sheng-stock', stock, True), ('sheng-added', added, True),
                                  ('sheng-steady', stock, False), ('sheng-added-steady', added, False)]:
            data[name], states[name] = sheng_run(host, tmp / name, fw, blob, pcm, cycle)
        for name, cycle in [('thyme-stock', True), ('thyme-steady', False)]:
            data[name], states[name] = thyme_run(args.probes.resolve(), tmp / name, pcm, cycle)
        nodes = {}
        for name, rows in states.items():
            for i, row in enumerate(rows.values()):
                off = name in ('sheng-added', 'thyme-stock') and PHRASE <= i < PHRASE * 2
                tag = 'HMBU' if off else 'NORM'
                if name.startswith('sheng'):
                    assert row['reads'] == 1 and row['error'] == 0
                    active = [(n['tag'], n['enabled']) for n in row['nodes']]
                    observation = dict(scene=row['scene'], selector=row['selector'], transition=row['transition'], nodes=active)
                    history = nodes.setdefault(name, [])
                    if i % PHRASE == 0 or history[-1]['after_process'] != observation:
                        history.append(dict(block=i, after_process=observation))
                    if i % PHRASE == PHRASE - 1:
                        assert row['scene'] == tag and active == ([('AMP0', 1), ('MBC0', 1)] if off else [('SBC0', 1)]), (name, i, row)
                else:
                    assert row['slots'][1] == dict(tag=tag, nodes=2 if off else 0)
        comparisons = {name: compare(data[a], data[b]) for name, a, b in (
            ('stock_vs_steady', 'sheng-stock', 'sheng-steady'),
            ('added_steady_vs_stock_steady', 'sheng-added-steady', 'sheng-steady'),
            ('added_vs_steady', 'sheng-added', 'sheng-added-steady'),
            ('thyme_vs_steady', 'thyme-stock', 'thyme-steady'),
            ('added_vs_thyme', 'sheng-added', 'thyme-stock'))}
        assert data['sheng-steady'] == data['sheng-added-steady']
        assert comparisons['added_vs_steady']['on']['different_frames'] == 0
        assert comparisons['added_vs_steady']['off']['different_frames'] > 0
        out = args.output.resolve()
        out.mkdir(parents=True, exist_ok=True)
        assert data['sheng-stock'] == data['sheng-steady']
        for name in ('added_vs_steady', 'thyme_vs_steady'):
            assert comparisons[name]['restored']['last'] < FRAMES - BLOCK
        recordings = {}
        saved = {}
        for name, recording in dict(input=pcm * 3, **data).items():
            sha = digest(recording)
            if sha not in saved:
                saved[sha] = dict(file=name + '.wav', **wav(out, name, recording))
            recordings[name] = saved[sha]
        donor_receipt = checked(VER / 'headphone-music-cycle/receipt.json',
                                '17edbc2746d74f2c5c4bfc483c1c660be6ce6f55167654035172272924a6bd68')
        report = dict(sample_rate=RATE, channels=2, frames_per_phase=FRAMES, block_frames=BLOCK,
                      stimulus='Four-note synthetic stereo music phrase, repeated without gaps or normalization. One fresh process per run. SET once at each boundary in cycle runs; steady runs SET music only once.',
                      dsp_scene_requests=[1, 6, 1], prior_donor_cycle_commit='0e627b380e433f19a00023b8ee5d5a16cbe01875',
                      inputs={**host.HP, **{k:v for k,v in host.HASH.items() if '/pil/' in k}}, candidate=identity,
                      source_modules=json.loads(donor_receipt)['modules'],
                      fixture_scope='Stock sheng headphone CAPI init 0xb048bc10, SET 0xb048cac4 and process 0xb048c580. Thyme headphone engine process 0xb08ad794 and stock event consumer. Q31 little-endian. Identical software enable controls, input, channel map and sample rate across sheng arms. Only the 820-byte donor group, target HEAD length and NUMM count differ. No EQ, mixer, output volume, route or persistent file is written.',
                      portability='Existing sheng Forte headphone rows cover 0-3; this replay passes 6 directly to CAPI after the donor HAL has resolved the music scenario. Whole-graph outputs include distinct permanent processing groups and engine implementations. The individual contribution of each node and calibration for any physical headset are outside this comparison.',
                      middle_nodes=nodes, comparisons=comparisons, recordings=recordings)
        (out / 'response.json').write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
