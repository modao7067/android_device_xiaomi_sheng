#!/usr/bin/env python3
"""Read-only replay of the sheng speaker-only profile delta; never loads an effect."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
SHENG = HERE.parents[3]
TOP = SHENG.parents[2]
SKU = 'etc/audio/sku_kalama/audio_policy_configuration.xml'
STOCK = TOP / 'vendor/xiaomi/sheng/proprietary/odm/etc/audio/sku_kalama_qssi/audio_policy_configuration.xml'
BASE = SHENG / 'configs/audio/sku_kalama/audio_policy_configuration.xml'
NAME = 'spatial output'
XI = '{http://www.w3.org/2001/XInclude}include'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def one(root, query):
    children = root.findall(query)
    require(len(children) == 1, f'expected exactly one {query}')
    return children[0]


def expand(node, product):
    for i, child in enumerate(list(node)):
        if child.tag == XI:
            path = child.attrib['href']
            require(path.startswith('/vendor/etc/') and '..' not in Path(path).parts, path)
            child = ET.parse(product / path[1:]).getroot()
            node[i] = child
        expand(child, product)


def exports(path):
    out = subprocess.check_output(['readelf', '--dyn-syms', '--wide', path], text=True)
    return {f[-1] for line in out.splitlines() if len(f := line.split()) == 8 and f[4] == 'GLOBAL' and f[6] != 'UND'}


def check(product, donor):
    base, stock = BASE.read_bytes(), STOCK.read_bytes()
    require(sha(base) == '8f800c4a8de3e34203197e8e4d93bcdfa01e6350e9ff83e4aebc77f5677eab72', 'unexpected SKU parent')
    require(sha(stock) == 'a062d1fabcd89a83f08aa69a9e0c3ea434a52ff233c0bad61abbf23f09f5d820', 'unexpected stock ODM')
    require(base == (product / 'vendor' / SKU).read_bytes(), 'build output differs from parent')
    patched = subprocess.check_output(['patch', '--batch', '--silent', '--fuzz=0', '--no-backup-if-mismatch',
                                       '--reject-file=-', '--output=-', BASE, HERE / 'speaker-profile.patch'])
    # Undo exactly the two permitted byte edits and require byte-for-byte recovery.
    stock_port = re.search(rb'^ +<mixPort name="spatial output"[^>]*>.*?</mixPort>\n', stock, re.M | re.S)[0]
    require(patched.count(stock_port) == 1 and patched.count(b',spatial output"') == 1, 'unexpected patch extent')
    require(patched.replace(stock_port, b'').replace(b',spatial output"', b'"') == base, 'unrelated changes')
    q = "./modules/module[@name='primary']"
    for raw in (stock, patched):
        primary = one(ET.fromstring(raw), q)
        speaker = one(primary, "./routes/route[@sink='Speaker']")
        require(NAME in speaker.attrib['sources'].split(','), 'missing speaker route')
    schema = TOP / 'hardware/interfaces/audio/7.1/config/audio_policy_configuration.xsd'
    for raw in (base, patched):
        tree = ET.fromstring(raw)
        expand(tree, product)
        subprocess.run(['xmllint', '--nonet', '--noout', '--schema', schema, '-'], input=ET.tostring(tree), check=True)
    libs = {'dolby': product / 'vendor/lib64/soundfx/libswspatializer.so', 'oppo': donor}
    hashes = {k: sha(v.read_bytes()) for k, v in libs.items()}
    require(hashes == {'dolby': '6252a830c7b01963a8a54281a6908d342e36bf7a012e7aa5d76f3c2488771846',
                       'oppo': '4aa7cd3a7fae520a2bde18d48ab092e4d72a23eec3bb6e419e23278cf9dc0fb7'}, 'unreviewed effect ELF')
    require('AELI' in exports(libs['dolby']), 'no stock effect factory export')
    symbols = exports(donor)
    require({'queryEffect', 'createEffect', 'destroyEffect'} <= symbols and 'AELI' not in symbols, 'unexpected OPPO ABI')
    return dict(parent_sha256=sha(base), stock_sha256=sha(stock), candidate_sha256=sha(patched),
                xsd='7.1; parent and candidate including vendor fragments', only_new_route='Speaker',
                effect_library_sha256=hashes, oppo_hidl_loadable=False, live_route_tested=False)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--product', type=Path, default=TOP / 'out-sheng-pixel-final-20261205-r2/target/product/sheng')
    ap.add_argument('--donor', type=Path, default=Path('/mnt/e/XiaomiPad6SProPort6.18-artifacts/reports/oppo-audio-offline-20261206-101657/libs/odm/libOplusSpatializerAidl.so'))
    args = ap.parse_args()
    print(json.dumps(check(args.product, args.donor), indent=2))
