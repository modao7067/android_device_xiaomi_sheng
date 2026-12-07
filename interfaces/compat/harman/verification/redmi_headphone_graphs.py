#!/usr/bin/env python3
"""Build and verify the LHDC deep-buffer and spatial headphone scene tables together."""
import argparse
import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from pal_scene import Forte, KV_HASH, pal_vector
from forte_scene import adapt_graphs


def candidate(odm):
    xml = (odm / 'usecaseKvManager.xml').read_bytes()
    if hashlib.sha256(xml).hexdigest() != KV_HASH:
        raise ValueError('unrecognized sheng PAL configuration')
    stock = (odm / 'acdbdata/Forte/Forte_acdb_cal.acdb').read_bytes()
    reference = Forte(stock)
    scenes = reference.scenes()
    vectors = {}
    routes = {}
    added = {}
    for stream in ('PAL_STREAM_DEEP_BUFFER', 'PAL_STREAM_SPATIAL_AUDIO'):
        vector = pal_vector(ET.fromstring(xml), 'PAL_DEVICE_OUT_BLUETOOTH_A2DP', 'CODEC_TYPE_LHDC', stream)
        graphs = list(reference.graphs(vector))
        graph, = (g for g in graphs if (g, 0) in scenes)
        mid, instance, _ = scenes[graph, 0]
        if mid != 0x1000a102 or (graph, 6) in scenes or scenes[graph, 1] != (mid, instance, 1):
            raise ValueError(f'Unexpected headphone scene table for {stream}')
        added[graph, 6] = (mid, instance, 6)
        vectors[stream] = vector
        routes[stream] = {'subgraph': hex(graph), 'instance': hex(instance)}
    blob = adapt_graphs(stock, [graph for graph, _ in added])
    result = Forte(blob)
    if result.scenes() != {**scenes, **added}:
        raise ValueError('Unrelated scene mapping changed')
    for vector in vectors.values():
        if list(result.graphs(vector)) != list(reference.graphs(vector)):
            raise ValueError('PAL graph selection changed')
    return blob, routes


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('odm_etc', type=Path)
    parser.add_argument('--output', type=Path, help='write the verified candidate to a new file')
    args = parser.parse_args()
    blob, routes = candidate(args.odm_etc)
    if args.output:
        with args.output.open('xb') as stream:
            stream.write(blob)
    print(json.dumps({'routes': routes, 'sha256': hashlib.sha256(blob).hexdigest()}, indent=2))
