"""Compare final stereo PCM with the pinned donor effect; retain logs and hashes."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

out = Path(sys.argv[1])
linker, libs = sys.argv[2:]
positive = [(mask, cap, 3, 8, -9) for mask in (3, 0x3f, 0x63f, 0x2d63f)
            for cap in (2, 4, 6, 8, 12)]
positive += [(0x63f, 6, 3, 0, -18), (0x63f, 6, 3, 16, 0)]
negative = [(mask, 4, 3, 8, -9) for mask in (0, 0x33, 0x603, 0x60f)]
negative += [(0x3f, 4, 0x33, 8, -9), (3, 0, 3, 8, -9)]
rows = []
for case in positive + negative:
    mask, cap, output, index, db = case
    name = f'{mask:x}-cap{cap}-out{output:x}-index{index}-db{db}'
    path = out / (name + '.pcm')
    log = out / (name + '.log')
    cmd = ['qemu-aarch64', '-L', str(out / 'root'), '-E', 'LD_LIBRARY_PATH=' + libs,
           linker, str(out / 'probe'), hex(mask), str(cap), hex(output), str(index),
           str(db), str(path)]
    with log.open('xb') as stream:
        result = subprocess.run(cmd, stdout=stream, stderr=stream)
    text = log.read_text()
    if result.returncode:
        errors = [line for line in text.splitlines() if line.startswith(('line ', 'MISMATCH'))]
        raise RuntimeError(f'{log}\n' + ('\n'.join(errors) or text[-1800:]))
    pcm = path.read_bytes()
    blocks = 0
    if case in positive:
        blocks = mask.bit_count() + 10
        assert len(pcm) == blocks * 960 * 4 and any(pcm)
        assert 'Service Type = 0 dev_id = 0' in text
        check = 'donor-stereo-bit-compare'
    else:
        assert not pcm
        check = 'adapter-cap-rejection' if cap == 0 else 'donor-mask-rejection'
    rows.append(dict(check=check, mask=hex(mask), cap=cap, output=hex(output), index=index,
                     db=db, bank=1, blocks=blocks, sha256=hashlib.sha256(pcm).hexdigest()))
    print('PASS', name, blocks, flush=True)
(out / 'pcm-results.json').write_text(json.dumps(rows, indent=2) + '\n')
