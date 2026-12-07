#!/usr/bin/env python3
"""Make an offline sheng ODM base speaker resource with the original thyme HMBU scene."""
import argparse
from hashlib import sha256
from pathlib import Path

from graph_lifecycle import fixtures, scenarios
from reload_resource import BASE_SHA
from sheng_mms5_replay import HASH, pinned

DONOR = 'thyme/lib/rfsa/adsp/misound_res_spk.bin'


def candidate(stock_path, donor_path):
    stock = pinned(stock_path, BASE_SHA)
    donor = pinned(donor_path, HASH[DONOR])
    result = fixtures(stock, donor)['added']
    _, original = scenarios(stock)
    _, updated = scenarios(result)
    if list(updated) != [*list(original)[:-1], b'HMBU', b'OAL2']:
        raise ValueError('Unexpected speaker scene order')
    for tag, (start, end) in original.items():
        left, right = updated[tag]
        if result[left:right] != stock[start:end]:
            raise ValueError(f'Stock scene changed: {tag!r}')
    left, right = updated[b'HMBU']
    start, end = scenarios(donor)[1][b'HMBU']
    if result[left:right] != donor[start:end]:
        raise ValueError('Donor scene changed')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sheng_odm_base', type=Path)
    parser.add_argument('thyme_resource', type=Path)
    parser.add_argument('new_output', type=Path)
    args = parser.parse_args()
    result = candidate(args.sheng_odm_base, args.thyme_resource)
    with args.new_output.open('xb') as output:
        output.write(result)
    print(sha256(result).hexdigest())
