#!/usr/bin/env python3
"""Generate an offline AAC deep-buffer Forte candidate on the installed speaker7 base."""
import argparse
import hashlib
import json
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

from pal_scene import Forte, KV_HASH, STREAM
from forte_scene import GRAPH, add_scene, words

PARENT = 'c6387f49833bc40a432ede34e82a09d35d98667d9cd5ae9d51c0736cf60666ea'
A2DP = 'PAL_DEVICE_OUT_BLUETOOTH_A2DP'


def aac_routes(xml):
    stream, = xml.findall(f'.//stream[@type="{STREAM}"]')
    device, = xml.findall(f'.//device[@id="{A2DP}"]')
    devicepp, = xml.findall(f'.//devicepp[@id="{A2DP}"]')
    pp, = (row for row in devicepp if STREAM in row.get('StreamType', '').split(','))
    for rx in stream.findall('keys_and_values[@Direction="RX"]'):
        for codec in device.findall('keys_and_values'):
            if 'CODEC_TYPE_AAC' not in codec.get('CodecFormat', '').split(','):
                continue
            vector = {}
            for row in (rx, codec, pp):
                for kv in row.findall('graph_kv'):
                    key, value = (int(kv.attrib[field], 0) for field in ('key', 'value'))
                    if vector.setdefault(key, value) != value:
                        raise ValueError('conflicting stream, device or devicepp keys')
            yield rx.attrib['Instance'], codec.attrib['AbrEnabled'], vector


def build(parent, xml):
    if hashlib.sha256(parent).hexdigest() != PARENT or hashlib.sha256(xml).hexdigest() != KV_HASH:
        raise ValueError('expected installed sheng speaker7 Forte and OS3.0.303.0.WNXCNXM XML')
    reference = Forte(parent)
    scenes = reference.scenes()
    if scenes.get((GRAPH, 7)) != (0x1000a100, 0x43b1, 7):
        raise ValueError('missing installed speaker music scene')
    routes, targets = [], set()
    for instance, abr, vector in aac_routes(ET.fromstring(xml)):
        graphs = list(reference.graphs(vector))
        if graphs:
            graph, = (g for g in graphs if (g, 0) in scenes)
            targets.add(graph)
        routes.append(dict(rx_instance=instance, abr=abr, gkv={hex(k): hex(v) for k, v in vector.items()},
                           graphs=list(map(hex, graphs))))
    graph, = targets
    mid, miid, _ = scenes[graph, 0]
    if mid != 0x1000a102 or (graph, 7) in scenes:
        raise ValueError('expected a headphone scene table with selector 7 free')

    chunks = {name.encode('ascii'): bytearray(data) for name, data in reference.chunks.items()}
    add_scene(chunks, graph, 7)
    body = b''.join(name + words(len(chunk)) + chunk for name, chunk in chunks.items())
    blob = parent[:8] + struct.pack('<I', len(body)) + body
    if Forte(blob).scenes() != {**scenes, (graph, 7): (mid, miid, 7)}:
        raise ValueError('candidate scene delta exceeds the headphone selector')
    return blob, dict(parent_sha256=PARENT, xml_sha256=KV_HASH, candidate_sha256=hashlib.sha256(blob).hexdigest(),
                      xml_routes=routes, subgraph=hex(graph), mid=hex(mid), miid=hex(miid), selector=7,
                      parent_scenes=len(scenes), candidate_scenes=len(scenes) + 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('parent', type=Path)
    parser.add_argument('stock_xml', type=Path)
    parser.add_argument('output', type=Path, help='new Forte_acdb_cal.acdb file')
    args = parser.parse_args()
    blob, receipt = build(args.parent.read_bytes(), args.stock_xml.read_bytes())
    with args.output.open('xb') as out:
        out.write(blob)
    print(json.dumps(receipt, indent=2))


if __name__ == '__main__':
    main()
