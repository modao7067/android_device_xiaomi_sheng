"""Check r2 A2DP calibration and archived A2DP GEF dispatch without opening a device."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pal_scene import Forte, KV_HASH, STOCK

A2DP = 'PAL_DEVICE_OUT_BLUETOOTH_A2DP'
DISPATCH_SHA = 'c09549c2265d291e675d91902856ec35a92644e56195f58c9e227c8c8635675b'


def read_pinned(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f'Unexpected input digest for {path}')
    return data


def check_calibration(odm):
    xml = ET.fromstring(read_pinned(odm / 'usecaseKvManager.xml', KV_HASH))
    db = Forte(read_pinned(odm / 'acdbdata/Forte/Forte_acdb_cal.acdb', STOCK))
    scenes = db.scenes()
    for stream, graph, instance in [('PAL_STREAM_SPATIAL_AUDIO', 0xb00001c2, 0x4a48),
                                    ('PAL_STREAM_GENERIC', 0xb000006a, 0x442e),
                                    ('PAL_STREAM_DEEP_BUFFER', 0xb000006a, 0x442e)]:
        rx, = xml.findall(f'.//stream[@type="{stream}"]/keys_and_values[@Direction="RX"][@Instance="1"]')
        pp, = (row for row in xml.findall(f'.//devicepp[@id="{A2DP}"]/keys_and_values')
               if set(row.attrib) == {'StreamType'} and stream in row.get('StreamType').split(','))
        for codec in ('LDAC', 'LHDC'):
            dev, = xml.findall(f'.//device[@id="{A2DP}"]/keys_and_values[@CodecFormat="CODEC_TYPE_{codec}"]')
            vector = {int(kv.get('key'), 0): int(kv.get('value'), 0)
                      for row in (rx, dev, pp) for kv in row.findall('graph_kv')}
            graphs = set(db.graphs(vector))
            actual = {key: value for key, value in scenes.items() if key[0] in graphs}
            expected = {(graph, selector): (0x1000a102, instance, selector) for selector in range(4)}
            if actual != expected:
                raise ValueError(f'{stream} {codec}: unexpected scene table {actual}')
            print(f'{stream} {codec}: graph={graph:#x} MIID={instance:#x} selectors=0,1,2,3')


def check_dispatch(path):
    trace = json.loads(read_pinned(path, DISPATCH_SHA))
    cases = [row for row in trace['cases'] if row['route'] == 'BLUETOOTH_A2DP'
             and row['flags'] == 0x40000 and row['lookup_count'] == 1 and row['injected'] == 0]
    for request, selector in [(6, 6), (4, 2)]:  # The archived automatic scene was 2.
        for operation, payload in [
                ('live', [32, 28, 1, 0xc0001003, 16, 1, 0, 0xe3000000, selector, 1]),
                ('store', [28, 24, 0, 0xc0001003, 0, 8, 0x1000a109, selector, 0, 1, 1, 1])]:
            case, = (row for row in cases if row['operation'] == operation and row['request'] == request)
            if case['pal_args'] != [[4, 8, 27, *payload]] or case['gef_status'] != 0:
                raise ValueError(f'Unexpected spatial {operation} dispatch for request {request}')
            print(f'GEF {operation}: A2DP device=8 stream=27 request={request} selector={selector}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('odm_etc', type=Path, help='r2 target/product/sheng/odm/etc')
    parser.add_argument('dispatch', type=Path, help='archived gef-dispatch result.json')
    args = parser.parse_args()
    check_calibration(args.odm_etc)
    check_dispatch(args.dispatch)
