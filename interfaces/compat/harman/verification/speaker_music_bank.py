#!/usr/bin/env python3
"""Add the Mi 10S music program to the sheng base speaker bank's EX29 scene."""
import argparse
from pathlib import Path
import struct

from graph_lifecycle import scenarios
from reload_resource import BASE_SHA
from sheng_mms5_replay import pinned
from thyme_speaker_four_plane import extend_music, music_filter


def build(stock_path, thyme_path):
    stock = pinned(stock_path, BASE_SHA)
    donor = extend_music(stock_path, thyme_path)
    # Model 0 is the first model in this pinned 10S SPKD. Validate its boundary
    # against the start of the next model before relocating its ID to free slot 4.
    model = donor[32:2060]
    if (model[:8] != b'MODL' + bytes(4) or model[-4:] != b'ENDM'
            or donor[2060:2068] != struct.pack('<4sI', b'MODL', 1)):
        raise ValueError('Unexpected Mi 10S music model')
    relocated = struct.pack('<4sI', b'MODL', 4) + model[8:]
    music = donor[slice(*scenarios(donor)[1][b'NORM'])]
    original = music_filter(music)
    assignments = [struct.pack('<4siif', b'MMS0', -1, plane, 0) for plane in range(4)]
    if original[24:-4] != b''.join(assignments):
        raise ValueError('Unexpected Mi 10S four-plane model assignments')
    new_filter = original[:24] + b''.join(row[:-4] + struct.pack('<f', 4) for row in assignments) + original[-4:]
    new_scene = b'EX29' + music[4:].replace(original, new_filter)
    count_offset, groups = scenarios(stock)
    end_models = count_offset - 8
    if stock[end_models:count_offset] != b'ENDFENDP' or b'EX29' in groups:
        raise ValueError('Unexpected sheng base bank')
    insert_at = groups[b'OAL2'][0]
    bank = bytearray(stock[:end_models] + relocated + stock[end_models:insert_at]
                     + new_scene + stock[insert_at:])
    for at, delta in ((4, len(relocated) + len(new_scene)), (12, len(relocated)),
                      (20, len(relocated)), (count_offset + len(relocated) + 4, 1)):
        old, = struct.unpack_from('<I', bank, at)
        struct.pack_into('<I', bank, at, old + delta)
    bank = bytes(bank)
    _, updated = scenarios(bank)
    if any(bank[slice(*updated[tag])] != stock[slice(*bounds)] for tag, bounds in groups.items()):
        raise ValueError('Original scene changed')
    return bank


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sheng_base', type=Path)
    parser.add_argument('thyme_resource', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    bank = build(args.sheng_base, args.thyme_resource)
    with args.output.open('xb') as out:
        out.write(bank)
