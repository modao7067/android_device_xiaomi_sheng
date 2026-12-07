#!/usr/bin/env python3
"""Build an offline four-plane music resource from the thyme speaker calibration."""
import argparse
import struct
from pathlib import Path

from graph_lifecycle import scenarios
from odm_speaker_candidate import DONOR
from reload_resource import BASE_SHA
from sheng_mms5_replay import HASH, pinned


def music_filter(scene):
    tag = b'MODUMMS0'
    if scene.count(tag) != 1:
        raise ValueError('Expected exactly one MMS0 music filter')
    start = scene.index(tag)
    return scene[start:scene.index(b'EMOD', start) + 4]


def extend_music(stock_path, thyme_path):
    stock = pinned(stock_path, BASE_SHA)
    thyme = pinned(thyme_path, HASH[DONOR])
    _, groups = scenarios(thyme)
    start, end = groups[b'NORM']
    music = thyme[start:end]
    stereo = music_filter(music)
    quad = music_filter(stock[slice(*scenarios(stock)[1][b'NORM'])])
    # Both 10S music channels use the same model. sheng names two additional
    # planes with the same model index. The coefficients come from the 10S bank.
    rows = [struct.pack('<4siif', b'MMS0', -1, i, 0.0) for i in range(4)]
    if stereo[-36:-4] != b''.join(rows[:2]) or quad != stereo[:-4] + b''.join(rows[2:]) + b'EMOD':
        raise ValueError('Expected symmetric model 0 selections on both devices')
    extended = bytearray(music.replace(stereo, quad))
    struct.pack_into('<I', extended, 4, len(extended) - 8)
    # On a 25-scene bank, sheng selects slot 22 for the 10S OFF command.
    system, off = groups[b'SYSS'], groups[b'HMBU']
    if list(groups)[22:24] != [b'SYSS', b'HMBU'] or system[1] != off[0]:
        raise ValueError('Unexpected thyme system and Harman scene positions')
    result = bytearray(thyme[:start] + extended + thyme[end:system[0]] + thyme[slice(*off)]
                       + thyme[slice(*system)] + thyme[off[1]:])
    struct.pack_into('<I', result, 4, len(result) - 8)
    result = bytes(result)
    _, updated = scenarios(result)
    for name, original_bounds in groups.items():
        expected = extended if name == b'NORM' else thyme[slice(*original_bounds)]
        if result[slice(*updated[name])] != expected:
            raise ValueError(f'Unexpected change in scene {name!r}')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sheng_odm_base', type=Path)
    parser.add_argument('thyme_resource', type=Path)
    parser.add_argument('new_output', type=Path)
    args = parser.parse_args()
    data = extend_music(args.sheng_odm_base, args.thyme_resource)
    with args.new_output.open('xb') as out:
        out.write(data)
