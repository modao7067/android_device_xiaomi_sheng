#!/usr/bin/env python3
"""Replay normal manual music and AUTO off/on for one active thyme USB headset.

Usage: python3 -B verify.py REPORTS HARMAN_HEADPHONE > receipt.json
REPORTS contains thyme-hk-*-20261206, HARMAN_HEADPHONE contains thyme_replay.py.
Only a temporary directory is used for all intermediate files and tools.
"""
import argparse
from collections import Counter
import hashlib
from itertools import groupby
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def checked(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"unexpected input: {path}")
    return data


def run(args, cwd):
    return subprocess.check_output(args, cwd=cwd, text=True, timeout=90)


def effect_commands(reports, tmp):
    ref = reports / 'harman-qdsp-diff-20261206'
    lib = checked(ref / 'libmisoundfx.so', '45ff671e0bd5c7d78b0098a345b4c0fb28d8b054a22d70e464afd9186f450e6d')
    (tmp / 'libmisoundfx.so').write_bytes(lib)
    slices = checked(ref / 'slices.S', '044f9ec0817bd0e204b65f0305d54453a8d85ff6c3f06e84fbdd7ed08c21d632').decode()
    # Include the headphone branch of the same stock dispatcher in the old fixture.
    (tmp / 'fx.S').write_text(slices.replace('stock 0x8e08', 'stock 0x8cb0,0x8e08\nstock 0x8e08'))
    probe = checked(ref / 'probe.c', '05d613b93a493be0c00cb4cc1505fa813866748a4a96bba893383f488788b378').decode()
    probe = probe.replace('ctx[41]=2;', 'ctx[41]=0x04000000;').replace('c[96]!=2', 'c[96]!=0x04000000')
    probe = probe.replace('0x1000a100', '0x1000a101').replace('i<3;i++', 'i<2;i++')
    (tmp / 'fx.c').write_text(probe)
    run(['clang', '--target=armv7-linux-gnueabihf', '-mthumb', '-mfpu=neon', '-O2', '-fomit-frame-pointer',
         '-ffreestanding', '-fno-stack-protector', '-fno-pic', '-c', 'fx.c'], tmp)
    run(['clang', '--target=armv7-linux-gnueabihf', '-c', 'fx.S', '-o', 'slices.o'], tmp)
    run(['ld.lld', '-static', '-e', '_start', '--section-start=.stock=0x40000', '--defsym=stock_image=0x40000',
         '-o', 'fx', 'fx.o', 'slices.o'], tmp)
    lines = run(['qemu-arm', '-cpu', 'cortex-a15', './fx'], tmp).splitlines()
    assert lines[-1] == 'PASS'
    rows = [[int(v, 16) for v in line.split()[:8]] for line in lines[1:-1]]
    # The existing fixture checks the key-15 getter, payload, MID/PID and both app types.
    cases = []
    # Group the captured sends by scenario transitions: OFF/restore for each saved mode.
    batches = [list(group) for _, group in groupby(rows, key=lambda row: row[0])]
    assert len(batches) == 4
    for batch in (batches[0] + batches[1], batches[2] + batches[3]):
        counts = Counter((row[0], row[7]) for row in batch)
        off, restored = dict.fromkeys(row[0] for row in batch)
        cases.append(dict(saved=restored, off=off, restored=restored, requests=[
            dict(scene=s, immediate=counts[s, 0], persistent=counts[s, 1]) for s in (off, restored)]))
    assert [c['restored'] for c in cases] == [1, 4]
    return cases


def hal_cycles(reports, tmp, cases):
    hal = reports / 'thyme-hk-on-music-20261206/audio.primary.kona.so'
    checked(hal, '315434406cf87a2186edf6fcbfdb6f51a32185ba657d82ecd1a654e0f427a4f3')
    (tmp / hal.name).symlink_to(hal)
    run(['aarch64-linux-gnu-gcc', '-Wall', '-Wextra', '-Werror', '-O2', '-static', '-Wl,--section-start=.stock=0x1000000',
         HERE / 'hal.c', HERE / 'hal.S', '-lresolv', '-o', 'hal'], tmp)
    for case in cases:
        controls = [case[key] for key in ('saved', 'off', 'restored')]
        trace = run(['qemu-aarch64', './hal', *map(str, controls)], tmp).splitlines()
        states = [line.split()[2:] for line in trace if line.startswith('state ')]
        assert states == [[str(v), str(int(v == 4))] for v in controls]
        cal = [line.split()[1:] for line in trace if line.startswith('cal ')]
        assert cal == [[str(i), '1000a101', '1000a109', str(v)] for i, v in enumerate((1, 6, 1))]
        routes = [line for line in trace if line.startswith('route ')]
        assert routes == ([f'route {i} 4000000 1000a101 1000a113 1' for i in (0, 2)] if controls[0] == 4 else [])
        case.update(hal_trace=trace, dsp_scenes=[int(row[-1]) for row in cal])


def dsp_cycle(legacy, reports, tmp, scenes, expected):
    source = checked(legacy / 'thyme_replay.py', '6f431ffad1891da0cdbb906a47c586da9516615a3635ff4a2a9d9c012a5368e3').decode()
    signal = checked(legacy / 'input.s32le', 'a14165b0350ec9798d1990137b734ef001c299ea797c0202fdce192179be3170')
    (tmp / 'input.s32le').write_bytes(signal)
    # Change only the fixed test vector, labels and expected slot names in a private copy.
    source = re.sub(r'^REF = .*$', 'REF = ' + repr(str(reports / 'thyme-hk-dsp-module-20261206')), source, flags=re.M)
    source = source.replace('scenes = [None,6,4,1]', 'scenes = ' + repr([None, *scenes, None]))
    source = source.replace('for scene in scenes:', 'for step, scene in enumerate(scenes):').replace('fill_{scene}', 'fill_{step}')
    source = source.replace("'thyme_original','thyme6','thyme4','thyme1'", "'initial','on','off','restored','next_block'")
    source = source.replace("['NORM','HMBU','HMBU','NORM']", repr([*expected, 'NORM']))
    (tmp / 'dsp.py').write_text(source)
    run([sys.executable, '-B', 'dsp.py'], tmp)
    stages = json.loads((tmp / 'thyme-result.json').read_text())
    frames = {name: list(struct.iter_unpack('<ii', (tmp / (name + '.s32le')).read_bytes())) for name in stages}
    assert all(len(pcm) == 2048 for pcm in frames.values())
    return stages, frames


def difference(original, other):
    deltas = [max(abs(a - b) for a, b in zip(left, right)) for left, right in zip(original, other)]
    changed = [i for i, delta in enumerate(deltas) if delta]
    return dict(different_stereo_frames=len(changed), peak_absolute_s32_delta=max(deltas),
                first_changed_frame=next(iter(changed), None))


def groups(path, digest):
    data = checked(path, digest)
    pos = data.index(b'NUMM') + 4
    count, = struct.unpack_from('<I', data, pos)
    pos += 4
    result = {}
    for _ in range(count):
        tag, length = struct.unpack_from('<4sI', data, pos)
        body = data[pos + 8:pos + 8 + length]
        assert len(body) == length and body.endswith(b'ENDM')
        result[tag.decode()] = [m.decode() for m in re.findall(rb'MODU([A-Z0-9]{4})', body)]
        pos += 8 + length
    assert data[pos:pos + 8] == b'ENDSEND0'
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reports', type=Path)
    parser.add_argument('legacy_pcm_probe', type=Path)
    args = parser.parse_args()
    reports = args.reports.resolve()
    resources = reports / 'thyme-hk-dsp-module-20261206'
    modules = {
        'thyme': groups(resources / 'thyme/lib/rfsa/adsp/misound_res_headphone.bin', '6b1f62d0672d6e888dafca1b29a8c86fcd2a3d1eae559f0f3ab665f2d5884373'),
        'sheng': groups(resources / 'sheng/odm/etc/audio/misound_res_headphone.bin', '5790b53a623e9bbca874795d5a62e2feada3a25cd22ecdcf4235f7eb64b426aa'),
    }
    assert modules['thyme']['HMBU'] == ['AMP0', 'MBC0'] and 'HMBU' not in modules['sheng']
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        cases = effect_commands(reports, tmp)
        hal_cycles(reports, tmp, cases)
        assert cases[0]['dsp_scenes'] == cases[1]['dsp_scenes']
        stages, frames = dsp_cycle(args.legacy_pcm_probe, reports, tmp, cases[1]['dsp_scenes'],
                                   ['NORM', 'NORM', 'HMBU', 'NORM'])
        control, reference = dsp_cycle(args.legacy_pcm_probe, reports, tmp, [1, None, None], ['NORM'] * 4)
        assert frames['on'] == reference['on'] and frames['off'] != reference['off']
        assert frames['next_block'] == reference['next_block']
        pcm = dict(protocol='Before each 2048-frame Q31 stereo probe, process 12 blocks of 2048 silent frames. The final observation adds no scene write. The steady control sets 1 once and continues with the same input schedule.',
                   stages=stages, steady_music_sha256={k: v['sha256'] for k, v in control.items()},
                   vs_pre_toggle={k: difference(frames['on'], frames[k]) for k in ('off', 'restored', 'next_block')},
                   vs_time_matched_steady_music={k: difference(reference[k], frames[k]) for k in ('off', 'restored', 'next_block')})
    print(json.dumps(dict(inputs='thyme V12.0.3.0.RGACNDM / sheng OS3.0.303.0.WNXCNXM',
        fixture='com.miui.player, one active primary music usecase, USB headset, ACDB 10, 48 kHz stereo',
        scope='Separate stock ARM effect, AArch64 HAL and Hexagon DSP replays. HAL starts with one decoded live request per step and resolved ACDB id. No Android transport, persistence, hardware or audible output measured.',
        stock_control_evidence={
            'app': 'HeadsetSettings at DEX file offsets 0x190c34 and 0x190c4c-0x190c54: OFF setScenario(6), ON setScenario(getScenario()). Framework key 15, MUSIC=1 and AUTO=4.',
            'effect': 'libmisoundfx.so 0x7f68-0x7f72 backs up the active scene on OFF; 0x7a04-0x7a18 reads it back. The ARM fixture asserts the getter before using it for ON.',
            'hal': '0x75fe4-0x7601c enables AUTO and enumerates active usecases on first entry; 0x76034 clears AUTO on OFF. get_scenario selects the music client, set_scenario takes the USB headset branch at 0x81c40-0x81ca0 and the intermediate PID is normalized at 0x7605c-0x76068.',
            'old_direct_6_to_4': 'The previous headphone-audit.json sends 4 directly to the DSP; thyme headphone has no SYSS group. This control omits the HAL selection of 1.',
            'sheng': 'Stock ODM headphone groups below; previous Forte audit covers eight headphone graphs, MID 0x1000a102, selectors 0-3. The present cycle executes thyme only.',
        }, modules=modules, effect_and_hal=cases, shared_dsp_replay=pcm), indent=2))


if __name__ == '__main__':
    main()
