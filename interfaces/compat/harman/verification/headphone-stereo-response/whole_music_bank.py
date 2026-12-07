#!/usr/bin/env python3
"""Replay the complete 10S headphone music bank on the sheng DSP and compare PCM."""
import argparse
from array import array
import json
import math
from pathlib import Path
import tempfile
import wave

from verify import BLOCK, FRAMES, checked, digest, phrase, sheng_host, sheng_run, thyme_run


def reference_pcm(row, directory):
    path = directory / row['file']
    checked(path, row['wav_sha256'])
    with wave.open(str(path), 'rb') as recording:
        assert (recording.getframerate(), recording.getnchannels(), recording.getsampwidth()) == (48000, 2, 4)
        pcm = recording.readframes(recording.getnframes())
    assert digest(pcm) == row['pcm_sha256'] and len(pcm) == 3 * FRAMES * 8
    return pcm


def alignment(observed, reference):
    # Find a common stereo delay within one process block. Score a sparse sample
    # from the final steady phrase, then evaluate every aligned sample in both channels.
    a, b = (array('i', data) for data in (observed, reference))
    begin, end = 2 * FRAMES + BLOCK, 3 * FRAMES - BLOCK
    probes = list(range(2 * begin, 2 * end, 2 * 89))
    def score(delay):
        offset = 2 * delay
        dot = sum(a[i] * b[i+offset] + a[i+1] * b[i+offset+1] for i in probes)
        energy = sum(b[i+offset] ** 2 + b[i+offset+1] ** 2 for i in probes)
        return dot / math.sqrt(energy)
    delay = max(range(-BLOCK, BLOCK + 1), key=score)
    squared, signal, observed_power, cross, unequal = 0, 0, 0, 0, 0
    for i in range(2 * begin, 2 * end):
        sample = b[i + 2 * delay]
        delta = a[i] - sample
        cross += sample * a[i]
        observed_power += a[i] ** 2
        squared += delta ** 2
        signal += sample ** 2
        unequal += delta != 0
    return dict(reference_offset_frames=delay, samples=2*(end-begin), unequal_samples=unequal,
                fitted_gain_observed_over_reference=round(cross / signal, 9),
                relative_residual_after_gain_fit=round(math.sqrt(max(0, 1 - (cross*cross)/(signal*observed_power))), 9),
                rms_error_relative_to_reference=round(math.sqrt(squared/signal), 9))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_probes', type=Path)
    args = parser.parse_args()
    evidence = Path(__file__).resolve().parent / 'evidence'
    rows = json.loads((evidence / 'response.json').read_text())['recordings']
    with tempfile.TemporaryDirectory() as scratch:
        tmp = Path(scratch)
        host = sheng_host(args.legacy_probes.resolve(), tmp, include_common=True)
        fw = [host.pinned(host.ROOT/key, host.HASH[key]) for key in
              ('sheng/pil/adsp.b42', 'sheng/pil/adsp.b43', 'sheng/pil/adsp.b50')]
        # Same external diagnostic service stub as the stereo response fixture.
        at = 0xb003aefc - 0xb00264b0
        fw[2] = fw[2][:at] + bytes.fromhex('00c09f52') + fw[2][at+4:]
        result = {}
        inputs = phrase()
        # MiSound4 0xb08ad800 selects the 32-bit conversion pair at +0x20/+0x28.
        # Its constructor sets these to float(2**-27) and 0x07ffffff.
        donor_input = array('i', (sample >> 4 for sample in array('i', inputs)))
        donor_pcm, _ = thyme_run(args.legacy_probes.resolve(), tmp/'reference', donor_input.tobytes(), False)
        reference = array('i', (sample * 16 for sample in array('i', donor_pcm))).tobytes()
        result['reference'] = dict(input_q=27, comparison_q=31, sha256=digest(reference))
        for name, key in [('sheng', 'sheng/odm/etc/audio/misound_res_headphone.bin'),
                          ('thyme', 'thyme/lib/rfsa/adsp/misound_res_headphone.bin')]:
            bank = host.pinned(host.ROOT/key, host.HP[key])
            pcm, states = sheng_run(host, tmp/name, fw, bank, inputs, False)
            nodes = states['b071']['nodes']
            assert all(row['reads'] == 1 and row['error'] == 0 and row['scene'] == 'NORM'
                       for row in states.values())
            if name == 'sheng':
                assert pcm == reference_pcm(rows['sheng-steady'], evidence)
            result[name] = dict(bank_sha256=digest(bank), pcm_sha256=digest(pcm),
                                final_nodes={n['tag']: bool(n['enabled']) for n in nodes if n['processor'] != '0x0'},
                                against_thyme=alignment(pcm, reference),
                                max_error_per_phrase=[max(abs(x-y) for x,y in zip(
                                    array('i', pcm[i:i+8*FRAMES]), array('i', reference[i:i+8*FRAMES])))
                                    for i in range(0, len(pcm), 8*FRAMES)])
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
