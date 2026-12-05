#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Summarize a completed P81c signals probe capture without synthesizing input."""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
import json
from pathlib import Path
import re


def analyze(text):
    if 'SIGNALS_READY input=NVTCapacitivePenP81c ' not in text:
        raise ValueError('Expected a P81c input capture')
    footer = re.search(r'^SIGNALS_FINISHED reports=(\d+) events=(\d+) other_hid=(\d+) failed=0$',
                       text, re.MULTILINE)
    if not footer:
        raise ValueError('Missing successful capture footer')
    reports = re.findall(r'^HID time_ns=(\d+) report=(05[0-9a-f]{28})$', text, re.MULTILINE)
    times = [int(t) for t, _ in reports]
    pressures = [int.from_bytes(bytes.fromhex(data)[1:3], 'little') for _, data in reports]
    events = re.findall(r'^NVT time_ns=(\d+) type=(\d+) code=(\d+) value=(-?\d+)$',
                        text, re.MULTILINE)
    if [len(reports), len(events)] != [int(footer[1]), int(footer[2])]:
        raise ValueError('Parsed report/event count differs from probe footer')
    if any(t < prev for prev, t in zip(times, times[1:])):
        raise ValueError('Out-of-order HID timestamps')
    if any(kind == '0' and code == '3' for _, kind, code, _ in events):
        raise ValueError('Input stream contains SYN_DROPPED')
    edges = [(int(t), int(v)) for t, kind, code, v in events if (kind, code) == ('1', '330')]
    if any(t < prev or v == old for (prev, old), (t, v) in zip(edges, edges[1:])):
        raise ValueError('Out-of-order or repeated tip edge')
    gaps = Counter()
    contact_ns = 0
    for (start, value), (end, _) in zip(edges, edges[1:]):
        if value:
            contact_ns += end - start
        elif end - start < 6_000_000:
            first = bisect_right(times, start) - 1
            # Bracket both physical edges. A positive sample before release
            # alone cannot establish contact when the pen next reports zero.
            last = bisect_left(times, end)
            if (first < 0 or last == len(times) or start - times[first] > 20_000_000
                    or times[last] - end > 20_000_000):
                gaps['pressure_unavailable'] += 1
            elif min(pressures[first:last + 1]) > 0:
                gaps['positive_pressure'] += 1
            else:
                gaps['zero_pressure_observed'] += 1
    downs = Counter(t // 1_000_000_000 for t, v in edges if v == 1)
    axis = [int(v) for _, kind, code, v in events if (kind, code) == ('3', '24')]
    return dict(nonzero_axis_levels=len({v for v in axis if v > 0}),
                max_axis_pressure=max(axis, default=None), hid_reports=len(reports), input_events=len(events), downs=sum(downs.values()),
                max_downs_per_integer_second=max(downs.values(), default=0),
                complete_contact_seconds=round(contact_ns / 1e9, 6),
                short_up_intervals=sum(gaps.values()), short_up_by_hid=dict(gaps))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('signals', type=Path)
    args = parser.parse_args()
    print(json.dumps(analyze(args.signals.read_text()), indent=2))
