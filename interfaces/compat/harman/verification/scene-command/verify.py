#!/usr/bin/env python3
"""Offline scene-command, callback failure and per-route Hexagon replay."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
VER = HERE.parent
sys.path.insert(0, str(VER))
from graph_lifecycle import run as run_speaker
from pal_scene import Forte, audit
from forte_scene import adapt
from replay_gef_routes import LIB, SHA
from sheng_mms5_replay import HASH, ROOT, pinned

HP_HELPER = 'c4a3a0f764c9e35cd80967d3fdda2b8835947b751b2637e3ad3438094e7f5a08'
TAG, KEY, PID = 0xc0001003, 0xe3000000, 0x1000a109
PRIMARY_SHA = '4a07c2a3a56c002145bcf04dff8485efd39423e5e605bedb47f073281402db5d'
PAL_SHA = '7bb2bb3ad88c37ac1b74ce930747f313dd363dcb26cdee9053d626fff44171d7'
ROUTES = {'SPEAKER': 2, 'BLUETOOTH_A2DP': 128}


def replay_commands(work, device, automatic, live_rc, store_rc, after_post=None):
    args = [device, automatic, live_rc, store_rc]
    if after_post is not None:
        args.append(after_post)
    trace = subprocess.check_output(['qemu-aarch64', './probe', *map(str, args)], cwd=work, text=True)
    stages = []
    for line in trace.splitlines():
        event, *fields = line.split()
        if event == 'send':
            stage = dict(request=int(fields[0]), live=[], store=[], streams=[], mixer=[])
            stages.append(stage)
        elif event in ('stream', 'mixer'):
            stage['streams' if event == 'stream' else 'mixer'].append(list(map(int, fields)))
        elif event == 'property':
            assert fields[0] == 'persist.vendor.audio.auto.scenario'
            stage['auto_property'] = fields[1]
        elif event in ('live', 'store'):
            dev, flags, rate, persist, rc, *words = map(int, fields)
            assert dev == (device if after_post is None else after_post) and persist == 1
            expected = 6 if stage['request'] == 6 else automatic
            if event == 'live':
                assert rate == 48000 and rc == live_rc
                assert words == [28, 1, TAG, 16, 1, 0, KEY, expected]
            else:
                assert rate == 0 and rc == store_rc
                assert words == [24, 0, TAG, 0, 8, PID, expected]
            stage[event].append(dict(device=dev, flags=flags, rate=rate, rc=rc, words=words))
        elif event == 'queued':
            assert fields == ['0', '0']
            stage['queued'] = list(map(int, fields))
        elif event == 'worker':
            stage['worker'] = int(fields[0])
        else:
            raise ValueError(line)
    assert [s['request'] for s in stages] == [6, 6, 4]
    for stage in (stages[0], stages[2]):
        assert stage['streams'] == [[0x40000, 27], [8, 2], [16, 3], [1, 18]]
        value = 6 if stage['request'] == 6 else automatic
        assert stage['mixer'] == [[direction, TAG, 1, KEY, value]
                                  for direction in ([1, 2] if live_rc else [1])]
        assert [c['flags'] for c in stage['live']] == [0x40000, 8, 16, 1]
        assert [c['flags'] for c in stage['store']] == [1, 0x40000]
        assert stage['worker'] == (store_rc if live_rc and store_rc else 0)
    assert [stages[i]['auto_property'] for i in (0, 2)] == ['false', 'true']
    assert stages[1]['worker'] == -22 and not stages[1]['live'] and not stages[1]['store']
    return stages


def pcm_comparison(states, key):
    def hashes(stage):
        data = states[stage]
        if key == 'pcm_q31':
            return [p['sha256'] for p in data[key]]
        return [data[key]]  # interleaved stereo
    return {stage: dict(scene=s['scene'], pcm=hashes(stage),
                        matches_before=[a == b for a, b in zip(hashes('before'), hashes(stage))])
            for stage, s in states.items()}


def run_dsp(work, helper_path, selectors, stock_table, candidate_table, blobs, graph, route):
    # Resolve what the captured live TKV would select for this specific XML graph.
    applied = []
    for selector in selectors:
        mid, miid, value = candidate_table[graph, selector]
        if selector == 6:
            assert (graph, selector) not in stock_table
        else:
            assert (mid, miid, value) == stock_table[graph, selector]
        applied.append(value)
    restore = applied[1]
    stages = [('before', restore), ('hmbu', applied[0]), ('restore', restore)]
    if route == 'SPEAKER':
        jobs = [('ordinal', False, stages), ('stock', True, [('reload_stock', restore)])]
        states = run_speaker(work, 48000, blobs, jobs)['states']
        result = pcm_comparison(states, 'pcm_q31')
    else:
        pinned(helper_path, HP_HELPER)
        spec = importlib.util.spec_from_file_location('headphone_replay', helper_path)
        hp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hp)
        hp.OUT = work  # all generated PCM is private to this invocation
        stock_hp, thyme_hp = [pinned(ROOT/k, v) for k, v in hp.HP.items()]
        files = hp.fixtures(stock_hp, thyme_hp)
        fw, globals_, rt = blobs[:3]
        offset = 0xb003aefc - 0xb00264b0  # external diagnostic print service
        rt = rt[:offset] + bytes.fromhex('00c09f52') + rt[offset+4:]
        states = hp.run(work, files['added'], stages, fw, globals_, rt)
        states.update(hp.run(work, files['stock'], [('fresh_stock', restore)], fw, globals_, rt))
        result = pcm_comparison(states, 'sha256')
    expected_scene = {1: 'NORM', 2: 'MOVI'}[restore]
    assert result['before']['scene'] == result['restore']['scene'] == expected_scene
    if route == 'SPEAKER':
        assert result['restore']['matches_before'] == [False] * 4
        assert result['reload_stock']['matches_before'] == [True] * 4
    else:
        assert result['restore']['matches_before'] == result['fresh_stock']['matches_before'] == [True]
    assert result['hmbu']['scene'] == 'HMBU'
    assert result['hmbu']['pcm'] != result['before']['pcm']
    return dict(subgraph=hex(graph), mid=hex(mid), miid=hex(miid), pid=hex(PID),
                candidate_payloads=applied, stock_no_row=6, states=result)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('job', type=Path, help='existing harman-headphone diagnostics directory')
    args = p.parse_args()
    job = args.job.resolve()
    work = Path(tempfile.mkdtemp(prefix='scene-command.', dir=job))
    print(work, file=sys.stderr)
    (work/'misound.elf').write_bytes(pinned(LIB, SHA))
    android = next(p for p in VER.parents if (p/'device/xiaomi/sheng').is_dir())
    lib64 = android/'out-sheng-pixel-final-20261205-r2/target/product/sheng/vendor/lib64'
    (work/'primary.elf').write_bytes(pinned(lib64/'hw/audio.primary.kalama.so', PRIMARY_SHA))
    (work/'pal.elf').write_bytes(pinned(lib64/'libar-pal.so', PAL_SHA))
    subprocess.run(['aarch64-linux-gnu-gcc', '-Wall', '-Wextra', '-Werror', '-static', '-O2',
                    '-fno-strict-aliasing', HERE/'host.c', HERE/'stock.S', HERE/'pal.S', '-o', 'probe'], cwd=work, check=True)
    odm = android/'vendor/xiaomi/sheng/proprietary/odm/etc'
    # Preserve the ordinary command trace identity used by gef-dispatch/verify.py.
    power = subprocess.check_output(['qemu-aarch64','./probe','2','1','0','0','power'],cwd=work,text=True)
    lines = power.splitlines()
    assert [s for s in lines if s.startswith('power ')] == ['power 3','power 4','power 3']
    assert [s for s in lines if s.startswith('mixer ')] == [
        f'mixer 1 {0xc0001001} 1 {0x10000} {v}' for v in (1,0,1)]
    assert [s for s in lines if s.startswith('store ')] == [
        f'store 2 {flag} 0 1 0 24 0 {0xc0001001} 0 8 {0x1000a101} {v}'
        for v in (1,0,1) for flag in (1,0x40000)]
    (work/'speaker-power.log').write_text(power)
    routes = audit(odm, 'CODEC_TYPE_LHDC')
    forte = (odm/'acdbdata/Forte/Forte_acdb_cal.acdb').read_bytes()
    stock = Forte(forte).scenes()
    blobs = [pinned(ROOT/k, v) for k, v in HASH.items()]
    result = dict(misound_sha256=SHA, primary_sha256=PRIMARY_SHA, pal_sha256=PAL_SHA, forte_sha256=hashlib.sha256(forte).hexdigest(), routes={})
    for name, device in ROUTES.items():
        graph = int(routes[name]['subgraph'], 16)
        candidate = Forte(adapt(forte, graph)).scenes()
        cases = {}
        for auto in (1, 2):
            for live, store in ((0, 0), (-22, 0), (0, -5), (-22, -5)):
                cases[f'auto{auto}_live{live}_cache{store}'] = replay_commands(work, device, auto, live, store)
        dsp = {}
        for auto in (1, 2):
            rows = cases[f'auto{auto}_live0_cache0']
            # One deep-buffer TKV per non-duplicate command; OR'd worker status alone is insufficient.
            selected = [packet[-1] for row in rows for packet in row['mixer'] if packet[0] == 1]
            scratch = work/f'{name}-{auto}'
            scratch.mkdir()
            dsp[auto] = run_dsp(scratch, job/'replay.py', selected, stock, candidate, blobs, graph, name)
        result['routes'][name] = dict(commands=cases, dsp=dsp)
    result['change_between_post_and_handler'] = {
        f'{old}_to_{new}': replay_commands(work, old, 1, 0, 0, new)
        for old, new in ((128, 2), (2, 128))}
    (work/'result.json').write_text(json.dumps(result, indent=2)+'\n')


if __name__ == '__main__':
    main()
