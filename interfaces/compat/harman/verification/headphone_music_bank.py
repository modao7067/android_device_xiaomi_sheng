#!/usr/bin/env python3
"""Add a separately selectable 10S music scene to the sheng headphone bank."""
import argparse
from hashlib import sha256
from pathlib import Path
import struct

from graph_lifecycle import scenarios
from sheng_mms5_replay import pinned

BASE = '5790b53a623e9bbca874795d5a62e2feada3a25cd22ecdcf4235f7eb64b426aa'
DONOR = '6b1f62d0672d6e888dafca1b29a8c86fcd2a3d1eae559f0f3ab665f2d5884373'


def build(stock_path, donor_path):
    stock = pinned(stock_path, BASE)
    donor = pinned(donor_path, DONOR)
    header, stock_groups = scenarios(stock)
    _, donor_groups = scenarios(donor)
    limiter = b'OAL2'
    if stock[slice(*stock_groups[limiter])] != donor[slice(*donor_groups[limiter])]:
        raise ValueError('Different factory limiter calibration')
    music = donor[slice(*donor_groups[b'NORM'])]
    if music != b'NORM\x04\0\0\0ENDM' or b'EX29' in stock_groups:
        raise ValueError('Unexpected headphone music scene layout')
    scene = b'EX29' + music[4:]
    offset = stock_groups[limiter][0]
    result = bytearray(stock[:offset] + scene + stock[offset:])
    for at, delta in ((4, len(scene)), (header + 4, 1)):
        value, = struct.unpack_from('<I', result, at)
        struct.pack_into('<I', result, at, value + delta)
    result = bytes(result)
    _, groups = scenarios(result)
    for tag, bounds in stock_groups.items():
        if result[slice(*groups[tag])] != stock[slice(*bounds)]:
            raise ValueError(f'Original headphone scene changed: {tag!r}')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stock', type=Path)
    parser.add_argument('donor', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    data = build(args.stock, args.donor)
    with args.output.open('xb') as output:
        output.write(data)
    print(sha256(data).hexdigest())
