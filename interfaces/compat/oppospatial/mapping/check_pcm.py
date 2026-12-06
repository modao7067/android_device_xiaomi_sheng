"""Compare fixed-block stereo PCM and donor controls under Android/QEMU."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('out', type=Path)
parser.add_argument('linker')
parser.add_argument('libs')
parser.add_argument('curve', type=Path, nargs='?', help='AudioSystem speaker MUSIC curve log')
parser.add_argument('--jobs', type=int, choices=range(1, 9), default=4)
args = parser.parse_args()
out = args.out
# The hardware policy step and the OEM profile index are independent axes.
# None denotes a legacy synthetic dB probe, not a hardware policy step.
positive = [(mask, cap, 3, 8, -9, 1, None) for mask in (3, 0x3f, 0x63f, 0x2d63f)
            for cap in (2, 4, 6, 8, 12)]
positive += [(0x63f, 6, 3, 0, -18, 1, None), (0x63f, 6, 3, 16, 0, 1, None)]
negative = [(mask, 4, 3, 8, -9, 1, None) for mask in (0, 0x33, 0x603, 0x60f)]
negative += [(0x3f, 4, 0x33, 8, -9, 1, None), (3, 0, 3, 8, -9, 1, None)]
if args.curve:
    data = args.curve.read_bytes()
    lines = data.decode().splitlines()
    current = re.fullmatch(r'speaker stream=MUSIC index=(\d+) curveDb=(\S+)', lines[0])
    curve = [(int(step), float(db)) for step, db in (line.split() for line in lines[1:])]
    if (not current or [step for step, db in curve] != list(range(26)) or
            dict(curve).get(int(current[1])) != float(current[2])):
        raise ValueError('Incomplete or inconsistent sheng MUSIC speaker curve')
    (out / 'curve-source.json').write_text(json.dumps(dict(path=str(args.curve.resolve()),
        sha256=hashlib.sha256(data).hexdigest(), current=lines[0]), indent=2) + '\n')
    positive += [(0x63f, 6, 3, index, db, bank, step) for bank in (0, 1)
                 for index in range(17) for step, db in curve]


def compare(case):
    mask, cap, output, index, db, bank, step = case
    name = f'{mask:x}-cap{cap}-out{output:x}-i{index}-db{db}-b{bank}-s{step}'
    path = out / (name + '.pcm')
    log = out / (name + '.log')
    cmd = ['qemu-aarch64', '-L', str(out / 'root'), '-E', 'LD_LIBRARY_PATH=' + args.libs,
           args.linker, str(out / 'probe'), hex(mask), str(cap), hex(output), str(index),
           str(db), str(bank), str(path)]
    with log.open('xb') as stream:
        result = subprocess.run(cmd, stdout=stream, stderr=stream)
    text = log.read_text()
    if result.returncode:
        errors = [line for line in text.splitlines() if line.startswith(('line ', 'MISMATCH'))]
        raise RuntimeError(f'{log}\n' + ('\n'.join(errors) or text[-1800:]))
    pcm = path.read_bytes()
    blocks = 0
    level = None
    if case not in negative:
        blocks = mask.bit_count() + 10
        level = 1 + sum(index >= threshold for threshold in (4, 8, 12, 15))
        db32 = struct.unpack('f', struct.pack('f', db))[0]
        expected = [f'setParamforSpeaker, orientation {bank}, *pOri {1-bank},',
                    f'setParamforSpeaker, volume {index}, volumeLevel {level}']
        # Identify the donor's core instance. The process also hosts the adapter,
        # and both instances print the same process banner.
        load = re.search(r'audiox_loadpara \S+ (0x[0-9a-f]+) Service Type = 0 dev_id = 0 '
                         rf'newchange = 0 volumelevel {level}\b', text)
        donor_process = load and re.search(rf'spatObj {load[1]} data in [^\n]+ '
                                           rf'mVolumeDb {re.escape(f"{db32:.6f}")}(?:\n|$)', text)
        files = {int(n) for n in re.findall(r'Loading Parameter file \S*/SPK_MOVIE_lvl(\d+)\.bin', text)}
        if (not donor_process or len(pcm) != blocks * 960 * 4 or any(token not in text for token in expected)
                or files != set(range(1 + 5 * bank, 6 + 5 * bank))):
            raise ValueError(f'Unexpected donor controls, profile files or capture length: {log}')
        check = 'donor-stereo-bit-compare'
    else:
        if pcm:
            raise ValueError(f'Expected rejection: {log}')
        check = 'adapter-cap-rejection' if cap == 0 else 'donor-mask-rejection'
    digest = hashlib.sha256(pcm).hexdigest()
    if step is not None:
        path.unlink()  # The per-row hash and the original donor log are retained.
    return dict(check=check, mask=hex(mask), cap=cap, output=hex(output), index=index,
                db=db, bank=bank, policy_step=step, donor_level=level, blocks=blocks, sha256=digest)


rows = []
with ThreadPoolExecutor(args.jobs) as pool:
    # Run a bounded batch so a failing assertion stops a long sweep promptly.
    cases = positive + negative
    for start in range(0, len(cases), args.jobs * 2):
        rows.extend(pool.map(compare, cases[start:start + args.jobs * 2]))
        print(f'PASS {len(rows)}/{len(cases)}', flush=True)
(out / 'pcm-results.json').write_text(json.dumps(rows, indent=2) + '\n')
