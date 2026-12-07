#!/usr/bin/env python3
"""Check scene 1 → 7 → 1 on one sheng headphone DSP instance against both stock DSPs."""
import argparse
from array import array
import json
from pathlib import Path
import sys
import tempfile

from verify import BLOCK, PHRASE, digest, phrase, set_planes, sheng_host, thyme_run, read_blocks
from whole_music_bank import reference_pcm
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from headphone_music_bank import build


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy', type=Path)
    args = parser.parse_args()
    evidence = Path(__file__).resolve().parent/'evidence'
    rows = json.loads((evidence/'response.json').read_text())['recordings']
    stock_reference = array('i', reference_pcm(rows['sheng-steady'], evidence))
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        host = sheng_host(args.legacy.resolve(), work)
        fw = [host.pinned(host.ROOT/key, host.HASH[key]) for key in
              ('sheng/pil/adsp.b42', 'sheng/pil/adsp.b43', 'sheng/pil/adsp.b50')]
        at = 0xb003aefc - 0xb00264b0
        fw[2] = fw[2][:at] + bytes.fromhex('00c09f52') + fw[2][at+4:]
        bank = build(host.ROOT/'sheng/odm/etc/audio/misound_res_headphone.bin',
                     host.ROOT/'thyme/lib/rfsa/adsp/misound_res_headphone.bin')
        pcm = phrase()
        scaled = array('i', (x >> 4 for x in array('i', pcm)))
        donor, _ = thyme_run(args.legacy.resolve(), work/'donor', scaled.tobytes(), False)
        donor_reference = array('i', (x*16 for x in array('i', donor)))
        target = work/'sheng'
        target.mkdir()
        set_planes(target, pcm)
        host.OUT = target
        requests = {0:1, PHRASE:7, 2*PHRASE:1}
        stages = [(f'b{i:03}', requests.get(i)) for i in range(3*PHRASE)]
        states = host.run(target, bank, stages, *fw)
        output = array('i', read_blocks(target, states))
        phases = []
        for phase, (tag, reference) in enumerate((('NORM', stock_reference), ('EX29', donor_reference), ('NORM', stock_reference))):
            errors = []
            for block in range(phase*PHRASE, (phase+1)*PHRASE):
                span = slice(2*BLOCK*block, 2*BLOCK*(block+1))
                errors.append(max(abs(x-y) for x,y in zip(output[span], reference[span])))
                state = states[f'b{block:03}']
                assert state['reads'] == 1 and state['error'] == 0
            assert state['scene'] == tag and state['transition'] == 0
            cap = 128 if tag == 'EX29' else 0
            assert max(errors[-PHRASE//2:]) <= cap, (tag, errors)
            unsettled = [i for i,value in enumerate(errors) if value>cap]
            phases.append(dict(scene=tag, maximum_difference_by_block=errors,
                               settled_from_block=max(unsettled, default=-1)+1))
        print(json.dumps(dict(bank_sha256=digest(bank), channels=2, rate_hz=48000,
                              frames_per_block=BLOCK, phases=phases), indent=2))


if __name__ == '__main__':
    main()
