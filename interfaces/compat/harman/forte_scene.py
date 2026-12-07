#!/usr/bin/env python3
"""Build scene lookup candidates against the stock sheng Forte calibration."""
import argparse
import hashlib
import struct
from pathlib import Path

STOCK = 'd9c2b9bf1281337bebfcaf498b2a9d12bd583f548a86bdf006cf5f8683bde6e4'
GRAPH = 0xb0000008
TAG = 0xc0001003


def words(*values):
    return struct.pack(f'<{len(values)}I', *values)


def adapt(data, graph_id=GRAPH):
    return adapt_graphs(data, [graph_id])


def adapt_graphs(data, graph_ids, *, speaker_music=False):
    graphs = tuple(graph_ids)
    if not graphs or len(set(graphs)) != len(graphs):
        raise ValueError('expected one or more distinct graph IDs')
    if speaker_music and graphs != (GRAPH,):
        raise ValueError('the EX29 music resource is specific to the internal speaker')
    if hashlib.sha256(data).hexdigest() != STOCK:
        raise ValueError('expected OS3.0.303.0.WNXCNXM stock Forte_acdb_cal.acdb')
    chunks = {}
    offset = 12
    while offset < len(data):
        name, size = struct.unpack_from('<4sI', data, offset)
        chunks[name] = bytearray(data[offset + 8:offset + 8 + size])
        offset += size + 8

    for graph_id in graphs:
        add_scene(chunks, graph_id, 7 if speaker_music else 6)
    body = b''.join(name + words(len(chunk)) + chunk for name, chunk in chunks.items())
    return data[:8] + words(len(body)) + body


def add_scene(chunks, graph_id, selector):
    lookup = chunks[b'MTKT']
    matches = [(index, table) for index, (graph, tag, table) in enumerate(
        struct.iter_unpack('<3I', lookup[4:])) if (graph, tag) == (graph_id, TAG)]
    (index, table), = matches
    (module_offset,) = (off for graph, tag, off in struct.iter_unpack('<3I', chunks[b'TMLU'][4:])
                        if (graph, tag) == (graph_id, TAG))
    modules, mid, instance = struct.unpack_from('<3I', chunks[b'TMDE'], module_offset)
    if modules != 1 or mid not in (0x1000a100, 0x1000a102):
        raise ValueError('expected a MiSound speaker or headphone instance')
    entries = chunks[b'MTLU']
    keys, count = struct.unpack_from('<2I', entries, table)
    if (keys, count) != (1, 4):
        raise ValueError('unexpected stock selector table')
    rows = entries[table + 8:table + 8 + 12 * count]
    defs = [definition for selector, definition, _ in struct.iter_unpack('<3I', rows)]
    if len(set(defs)) != 1 or chunks[b'MTDE'][defs[0]:defs[0]+12] != words(1, instance, 0x1000a109):
        raise ValueError('unexpected scene module instance or parameter')

    # Offsets in this format are relative to each chunk. Append a private table
    # so shared rows or pool entries for other graphs retain their original values.
    pool = chunks[b'POOL']
    offsets = chunks[b'MTDO']
    new_offsets = len(offsets)
    offsets.extend(words(1, len(pool)))
    pool.extend(words(4, selector))
    struct.pack_into('<I', lookup, 4 + 12 * index + 8, len(entries))
    entries.extend(words(1, count + 1) + rows + words(selector, defs[0], new_offsets))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stock', type=Path)
    parser.add_argument('candidate', type=Path, help='new offline output file')
    parser.add_argument('--graph', type=lambda value: int(value, 0), action='append',
                        help='verified subgraph; repeat for multiple routes (default: speaker)')
    parser.add_argument('--speaker-music', action='store_true',
                        help='map selector 7 to the EX29 speaker music scene')
    args = parser.parse_args()
    result = adapt_graphs(args.stock.read_bytes(), args.graph or [GRAPH], speaker_music=args.speaker_music)
    with args.candidate.open('xb') as out:
        out.write(result)


if __name__ == '__main__':
    main()
