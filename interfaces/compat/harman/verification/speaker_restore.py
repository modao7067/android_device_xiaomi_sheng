#!/usr/bin/env python3
"""Restore sheng four-channel speaker PCM across the stock CAPI lifecycle (offline)."""
import argparse
import hashlib
import json
import struct
import sys
import tempfile
from pathlib import Path

from graph_lifecycle import run
from pal_scene import Forte, STOCK
from sheng_mms5_replay import HASH, ROOT, PCM, pinned

# Actions prior to restoring the saved scene. Each case starts in a fresh process.
ACTIONS = {'effect_cycle': ('off', 'settle', 'on'), 'format_only': ('media_format',),
           'format_enable': ('media_format', 'on'), 'close_reopen': ('reopen', 'on')}


def pcm(state):
    return [plane['sha256'] for plane in state['pcm_q31']]


def check_module_switch():
    # Read the factory speaker enable row. The MiSound live writer uses a different key.
    db = Forte(pinned(ROOT/'sheng/odm/etc/acdbdata/Forte/Forte_acdb_cal.acdb', STOCK))
    graph, tag = 0xb0000008, 0xc0001001
    def offset(chunk):
        return next(o for g,t,o in struct.iter_unpack('<3I', db.chunks[chunk][4:]) if (g,t)==(graph,tag))
    assert db.words('TMDE', offset('TMLU'), 3) == (1, 0x1000a100, 0x43b1)
    key_off, = (o for t,o in struct.iter_unpack('<2I',db.chunks['MTKL'][4:]) if t == tag)
    assert db.words('POOL',key_off,3) == (8,1,0xe1000000)
    table = offset('MTKT')
    assert db.words('MTLU', table, 2) == (1,2)
    for value in (0,1):
        sel, definition, data = db.words('MTLU', table+8+12*value, 3)
        count, pool = db.words('MTDO', data, 2)
        assert count == 1 and sel == value and db.words('POOL',pool,2) == (4,value)
        assert db.words('MTDE',definition,3) == (1,0x43b1,0x1000a101)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job',type=Path)
    args = parser.parse_args()
    work = Path(tempfile.mkdtemp(prefix='speaker-restore.', dir=args.job.resolve()))
    print(work, file=sys.stderr)
    check_module_switch()
    blobs = [pinned(ROOT/k,v) for k,v in HASH.items()]
    q31 = [round(struct.unpack('<f',struct.pack('<I',v))[0]*2**31) for v in PCM]
    bypass = [hashlib.sha256(struct.pack('<4i',*q31[i:i+4])+bytes(8176)).hexdigest() for i in range(0,16,4)]
    results = {}
    for selector, group in ((1,'NORM'),(2,'MOVI')):
        def measure(case, resource, stages, recovery):
            directory = work/f'{group}-{case}'
            directory.mkdir()
            observed = run(directory,48000,blobs,[(resource,False,stages)],recovery=recovery)
            return observed['states']
        original = measure('original','stock',[('pre',selector)],{})['pre']
        assert original['scene'] == group and pcm(original) != bypass
        results[group] = {'original':original}
        for case, actions in ACTIONS.items():
            stages = [('pre',selector),('hmbu',6),('restored',selector),('again',6),('restored_again',selector)]
            states = measure(case,'ordinal',stages,{'restored':actions,'restored_again':actions})
            assert pcm(states['pre']) == pcm(original)
            for before,after in [('hmbu','restored'),('again','restored_again')]:
                if case == 'format_only' and before == 'again':
                    assert states[before]['scene'] == 'NORM' and pcm(states[before]) == bypass
                else:
                    assert states[before]['scene'] == 'HMBU' and pcm(states[before]) != pcm(original)
                state = states[after]
                assert state['file_reads'] == 1
                matches = [a==b for a,b in zip(pcm(state),pcm(original))]
                expected = case in ('format_enable','close_reopen')
                assert matches == [expected]*4, (group,case,after,matches)
                if expected:
                    assert state['scene'] == group and state['engine'] != states[before]['engine']
            results[group][case] = states
    (work/'result.json').write_text(json.dumps(dict(rate=48000,frames=2048,inputs=HASH,
        actions=ACTIONS,states=results),indent=2)+'\n')


if __name__ == '__main__':
    main()
