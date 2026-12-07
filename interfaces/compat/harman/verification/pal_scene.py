#!/usr/bin/env python3
"""Resolve one factory PAL media configuration per route and replay a private Forte delta."""
import argparse
import hashlib
import json
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from forte_scene import STOCK, TAG, adapt

STREAM = 'PAL_STREAM_DEEP_BUFFER'
KV_HASH = '4640cf56a2a5fdef04072ccb5e69dbfecde319368c14ad1d8c3493887426dbcc'


def pal_vector(xml, device, codec=None, stream_type=STREAM):
    def node(kind):
        return next(n for n in xml.iter(kind) if device in n.get('id', '').split(','))

    stream, = (n for n in xml.iter('stream') if n.get('type') == stream_type)
    rx, = (n for n in stream.findall('keys_and_values') if n.attrib == {'Direction': 'RX', 'Instance': '1'})
    dev, = (n for n in node('device').findall('keys_and_values') if n.get('CodecFormat') == codec)
    pp, = (n for n in node('devicepp').findall('keys_and_values') if set(n.attrib) == {'StreamType'}
           and stream_type in n.get('StreamType').split(','))
    vector = {}
    for config in (rx, dev, pp):
        for entry in config.findall('graph_kv'):
            key, value = (int(entry.attrib[field], 0) for field in ('key', 'value'))
            if vector.setdefault(key, value) != value:
                raise ValueError('inconsistent PAL route keys')
    return vector


class Forte:
    def __init__(self, data):
        self.chunks = {}
        offset = 12
        while offset < len(data):
            name, size = struct.unpack_from('<4sI', data, offset)
            self.chunks[name.decode()] = data[offset + 8:offset + 8 + size]
            offset += 8 + size
        if offset != len(data):
            raise ValueError('incomplete Forte chunk')

    def words(self, chunk, pos, count):
        return struct.unpack_from(f'<{count}I', self.chunks[chunk], pos)

    def graphs(self, vector):
        pos = 4
        for _ in range(self.words('GKVT', 0, 1)[0]):
            n, count = self.words('GKVT', pos, 2)
            pos += 8
            for _ in range(count):
                *keys, lookup = self.words('GKVT', pos, n + 1)
                pos += 4 * (n + 1)
                if set(keys) != vector.keys():
                    continue
                width, rows = self.words('GKVL', lookup, 2)
                assert width == n
                for i in range(rows):
                    *values, pool, _data = self.words('GKVL', lookup + 8 + 4*i*(n+2), n+2)
                    if dict(zip(keys, values)) != vector:
                        continue
                    size, nodes = self.words('POOL', pool, 2)
                    cursor = pool + 8
                    for _ in range(nodes):
                        graph, destinations = self.words('POOL', cursor, 2)
                        yield graph
                        cursor += 8 + 4 * destinations
                    assert cursor == pool + 4 + size

    def scenes(self):
        def tables(name):
            return {g: off for g, tag, off in struct.iter_unpack('<3I', self.chunks[name][4:]) if tag == TAG}
        key_offset, = (off for tag, off in struct.iter_unpack('<2I', self.chunks['MTKL'][4:]) if tag == TAG)
        assert self.words('POOL', key_offset, 3) == (8, 1, 0xe3000000)
        modules = tables('TMLU')
        result = {}
        for graph, table in tables('MTKT').items():
            one, mid, instance = self.words('TMDE', modules[graph], 3)
            keys, rows = self.words('MTLU', table, 2)
            assert one == keys == 1
            for i in range(rows):
                scene, definition, offsets = self.words('MTLU', table + 8 + 12*i, 3)
                assert self.words('MTDE', definition, 3) == (1, instance, 0x1000a109)
                count, addr = self.words('MTDO', offsets, 2)
                size, payload = self.words('POOL', addr, 2)
                assert count == 1 and size == 4 and (graph, scene) not in result
                result[graph, scene] = mid, instance, payload
        return result


def audit(odm, a2dp_codec='CODEC_TYPE_LDAC'):
    xml = (odm/'usecaseKvManager.xml').read_bytes()
    blob = (odm/'acdbdata/Forte/Forte_acdb_cal.acdb').read_bytes()
    assert hashlib.sha256(xml).hexdigest() == KV_HASH and hashlib.sha256(blob).hexdigest() == STOCK
    stock = Forte(blob)
    baseline = stock.scenes()
    results = {}
    for route, codec in [('SPEAKER', None), ('WIRED_HEADPHONE', None), ('USB_HEADSET', None),
                         ('BLUETOOTH_A2DP', a2dp_codec)]:
        vector = pal_vector(ET.fromstring(xml), 'PAL_DEVICE_OUT_' + route, codec)
        graph, = (g for g in stock.graphs(vector) if (g, 0) in baseline)
        mid, instance, _ = baseline[graph, 0]
        assert mid == (0x1000a100 if route == 'SPEAKER' else 0x1000a102)
        candidate = Forte(adapt(blob, graph))
        assert (graph, 6) not in baseline
        assert candidate.scenes() == {**baseline, (graph, 6): (mid, instance, 6)}
        assert list(candidate.graphs(vector)) == list(stock.graphs(vector))
        results[route] = dict(codec=codec, keys={hex(k):hex(v) for k,v in vector.items()},
                              subgraph=hex(graph), mid=hex(mid), miid=hex(instance),
                              stock_selectors=[s for g,s in baseline if g == graph], candidate_payload_le='06000000')
    return results


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('odm_etc', type=Path)
    p.add_argument('--a2dp-codec', choices=['LDAC', 'LHDC'], default='LDAC',
                   help='factory PAL codec key for the endpoint under review')
    args = p.parse_args()
    print(json.dumps(audit(args.odm_etc, 'CODEC_TYPE_' + args.a2dp_codec), indent=2))
