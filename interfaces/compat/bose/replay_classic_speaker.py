#!/usr/bin/env python3
"""Stage a speaker-only XML comparison for a selected donor user program."""
import argparse
import json
import hashlib
import re
from pathlib import Path

from audit_dax import SOURCES, inspect

HERE = Path(__file__).resolve().parent
PROGRAMS = json.loads((HERE / 'classic-speaker-tuning.json').read_text())['programs']


def recipe(directory, target_path, program):
    donor = inspect(directory / 'myron-310-odm-dax.xml', SOURCES['myron_odm'])
    raw = target_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCES['sheng_odm']:
        raise ValueError('expected sheng stock ODM dax-default.xml')
    target = inspect(target_path, SOURCES['sheng_odm'])
    mapping = PROGRAMS[program]
    source = next(p for p in donor['speaker_profiles'] if p['name'] == mapping['donor_profile'])
    dest = next(p for p in target['speaker_profiles'] if p['name'] == mapping['sheng_profile'])
    preset = source['ieq_preset']
    if (int(dest['id']) != mapping['target_id'] or source['ieq-amount'] != dest['ieq-amount']
            or donor['ieq_curves'][preset] != target['ieq_curves'][preset]):
        raise ValueError('stock user profile, IEQ amount or curve mismatch')
    settings = {'ieq': int(preset) if source['ieq-enable'] == 'true' else 0,
                'dialog': int(source['dialog-enhancer-enable'] == 'true'),
                'dialog_amount': int(source['dialog-enhancer-amount'])}
    return raw, dest, settings


def stage_speaker(raw, dest, settings):
    # Hash-pinned input. Splice only the user controls so all other bytes, even
    # comments and other endpoints in the same profile, retain their identity.
    start = raw.index(f'<profile id="{dest["id"]}" name="{dest["name"]}"'.encode())
    stop = raw.index(b'</profile>', start)
    start = raw.index(b'<endpoint_type id="speaker">', start, stop)
    stop = raw.index(b'</endpoint_type>', start, stop)
    block = raw[start:stop]
    fields = {'ieq-enable value': str(bool(settings['ieq'])).lower(),
              'dialog-enhancer-enable value': str(bool(settings['dialog'])).lower(),
              'dialog-enhancer-amount value': str(settings['dialog_amount'])}
    if settings['ieq']:
        fields['include ieq_preset'] = str(settings['ieq'])
    for key, value in fields.items():
        pattern = b'<' + key.encode() + b'="[^"]+"/>'
        block, count = re.subn(pattern, b'<' + key.encode() + b'="' + value.encode() + b'"/>', block)
        if count != 1:
            raise ValueError(f'ambiguous or missing speaker field {key}')
    return raw[:start] + block + raw[stop:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stock', required=True, type=Path, help='directory containing the verified myron XML')
    parser.add_argument('--sheng', type=Path, default=HERE.parents[2] / 'configs/audio/dax-default.xml')
    parser.add_argument('--program', choices=PROGRAMS, required=True)
    parser.add_argument('--stage', type=Path, required=True, help='create a new offline sheng XML; live DMS writes are intentionally unsupported')
    args = parser.parse_args()
    try:
        raw, dest, settings = recipe(args.stock, args.sheng, args.program)
        output = stage_speaker(raw, dest, settings)
        with args.stage.open('xb') as handle:
            handle.write(output)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
