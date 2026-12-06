"""Verify channel/time order at the OEM core boundary and test stereo audibility numerically."""
import array
import hashlib
import json
import math
import re
import subprocess
import sys
from pathlib import Path

FRAMES = 480
BLOCKS = 4
LABELS = {0: 'FL', 1: 'FR', 2: 'FC', 3: 'LFE', 4: 'BL', 5: 'BR', 9: 'SL',
          10: 'SR', 12: 'TFL', 14: 'TFR', 15: 'TBL', 17: 'TBR'}


def expected(block, frame, plane, lane):
    if lane not in (-2, plane):
        return 0
    if block == 0:
        code = 3 if frame == 1 + 11*plane else -2 if frame == 471-plane else 0
    else:
        code = ((frame*(2*plane+3) + frame//17 + 3*block + plane) % 17) - 8
    # Measured for these small, exactly representable float stimuli (code/32).
    return -code * (1 << 26)


def observe(out, linker, libs, mask, width, cap, lane, tag, base):
    raw = base / (tag+'.bin')
    logfile = base / (tag+'.log')
    with logfile.open('xb') as log:
        subprocess.run(['qemu-aarch64', '-L', str(out/'root'), '-E', 'LD_LIBRARY_PATH='+libs,
                        linker, str(out/'probe'), hex(mask), str(lane), str(cap), str(raw)],
                       stderr=log, stdout=log, check=True)
    log = logfile.read_text()
    assert 'mCurrentDevice 0x2, dev_id 0' in log and 'Service Type = 0 dev_id = 0' in log
    assert 'mSpeakerSupported 1' in log and 'prepareForProfileBuffers(-' not in log
    args = re.findall(r'TAP width=(\d+) arg=(\d+) frames=480 rc=0', log)
    assert args == [(str(width), str(min(cap,width)))]*BLOCKS, args
    data = raw.read_bytes()
    stride = 4 * FRAMES * (width + 2)
    assert len(data) == BLOCKS * stride
    hits = set()
    pcm = array.array('f')
    for block in range(BLOCKS):
        start = block * stride
        end_planes = start + 4*FRAMES*width
        buf = array.array('i'); buf.frombytes(data[start:end_planes])
        pcm.frombytes(data[end_planes:start+stride])
        for j in range(width):
            plane = buf[j*FRAMES:(j+1)*FRAMES]
            if any(plane):
                hits.add(j)
            for f, sample in enumerate(plane):
                if sample != expected(block,f,j,lane):
                    raise ValueError(f'{mask:#x} cap={cap} {tag} block={block} plane={j} frame={f}: {sample}')
    assert all(map(math.isfinite, pcm))
    return sorted(hits), pcm, int(args[0][1])


def main():
    out_name, linker, libs = sys.argv[1:]; out = Path(out_name)
    assert __debug__ and sys.byteorder == 'little' and array.array('i').itemsize == 4
    rows = []
    for mask in [3,0x3f,0x63f,0x2d63f]:
        bits = [LABELS[i] for i in range(32) if mask >> i & 1]; w = len(bits)
        for cap in sorted({4,w}):
            base = out/f'{mask:x}-cap{cap}'; base.mkdir()
            matrix, peaks, digests = {}, {}, {}
            for lane in [-1, *range(w), -2]:
                tag = 'silence' if lane==-1 else 'combined' if lane==-2 else bits[lane]
                hits, pcm, active = observe(out,linker,libs,mask,w,cap,lane,tag,base)
                digests[tag] = hashlib.sha256(pcm.tobytes()).hexdigest()
                if lane == -1:
                    assert not hits; baseline = pcm
                elif lane == -2:
                    assert hits == list(range(w))
                else:
                    matrix[tag] = hits
                    peaks[tag] = max(abs(a-b) for a,b in zip(pcm, baseline))
                    assert hits == [lane] and (peaks[tag] > 0) == (lane < active), (tag,hits,peaks)
            row = dict(mask=hex(mask), android_order=bits, requested_cap=cap, core_arg=active,
                       plane_hits=matrix, stereo_peak_difference_vs_silence=peaks,
                       exact_input_checks=(w+2)*w*FRAMES*BLOCKS, input_layout='input[plane*480+frame]',
                       output_sha256=digests)
            rows.append(row)
            print(hex(mask), 'cap', cap, 'effective', active, 'nonzero stereo delta:',
                  ','.join(k for k,v in peaks.items() if v), flush=True)
    (out/'mapping.json').write_text(json.dumps(rows,indent=2)+'\n')


if __name__ == '__main__':
    main()
