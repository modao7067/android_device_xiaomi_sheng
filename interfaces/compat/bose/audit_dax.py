#!/usr/bin/env python3
"""Compare stock DAX speaker program settings and IEQ curves. Emit JSON to stdout."""
import argparse
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

SOURCES = {
    'myron_odm': '50bc867a689e651809b14672cc13c882f478a54665a61697a4f796fbe3b63cf0',
    'sheng_odm': 'd799ae1bf1020ad9c710b30e6af36e401c4abffae7b46df5b04bae88f3392a43',
    'sheng_vendor': '7c1c8e15a20214761f21f6c339ab3c9990566443de3864cf341ca1ace8d9543f',
}
FIELDS = ('ieq-enable', 'ieq-amount', 'mi-dialog-enhancer-steering-enable',
          'dialog-enhancer-enable', 'dialog-enhancer-amount', 'dialog-enhancer-ducking')


def inspect(path, expected_hash):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_hash:
        raise ValueError(f'{path}: expected stock SHA-256 {expected_hash}')
    root = ET.fromstring(data)
    profiles = []
    for profile in root.findall('profile'):
        speaker = profile.find("data/endpoint_type[@id='speaker']")
        if speaker is None:
            continue
        fields = {child.tag: child.attrib['value'] for child in speaker if child.tag in FIELDS}
        fields['ieq_preset'] = speaker.find('include[@ieq_preset]').attrib['ieq_preset']
        profiles.append({'id': profile.attrib['id'], 'name': profile.attrib['name'], **fields})
    curves = {}
    for preset in root.findall("preset[@type='ieq']"):
        bands = [[int(b.attrib['frequency']), int(b.attrib['target'])]
                 for b in preset.findall('data/ieq-bands/band_ieq')]
        curves[preset.attrib['id']] = {'name': preset.attrib['name'], 'bands': bands}
    return {'sha256': expected_hash, 'speaker_profiles': profiles, 'ieq_curves': curves}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in SOURCES:
        parser.add_argument(name, type=Path)
    paths = vars(parser.parse_args())
    try:
        sources = {name: inspect(paths[name], digest) for name, digest in SOURCES.items()}
    except (OSError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')
    curves = sources['myron_odm']['ieq_curves']
    same = [key for key, curve in curves.items() if all(
        source['ieq_curves'].get(key) == curve for source in sources.values())]
    print(json.dumps({'sources': sources, 'identical_ieq_presets': same}, indent=2))


if __name__ == '__main__':
    main()
