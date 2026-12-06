"""Summarize completed donor-vs-backend exact float comparisons."""
import hashlib
import itertools
import json
from pathlib import Path
import re
import sys

out = Path(sys.argv[1])
rows = []
for route, mask, cap in itertools.product((128, 256, 536870912), (3, 63, 1599, 185919), (2, 4, 6, 8, 12)):
    stem = f"{route}-{mask}-{cap}"
    log = (out / (stem + '.log')).read_text()
    marker = f'PASS route={route:#x} mask={mask:#x} cap={cap}'
    match = re.search('^' + marker + r' nonzero L=(\d+) R=(\d+) tail=(\d+) changed=(\d+)$', log, re.M)
    if not match or 'Service Type = 0 dev_id = 1' not in log:
        raise ValueError('Missing c17 Bluetooth music comparison for ' + stem)
    data = (out / (stem + '.pcm')).read_bytes()
    samples = 960 * (mask.bit_count() + 14)
    if len(data) != 4 * samples:
        raise ValueError('Incomplete float capture for ' + stem)
    rows.append(dict(route=hex(route), mask=hex(mask), cap=cap, samples=samples,
                     sha256=hashlib.sha256(data).hexdigest(),
                     nonzero_lr=list(map(int, match.groups()[:2])),
                     nonzero_tail=int(match[3]), different_from_front_pair=int(match[4])))
summary = dict(cases=len(rows), exact_float_samples=sum(row['samples'] for row in rows),
               output='48 kHz stereo interleaved float32 little endian', rows=rows)
(out / 'results.json').write_text(json.dumps(summary, indent=2) + '\n')
print('PASS', summary['cases'], 'sessions,', summary['exact_float_samples'], 'exact float samples')
