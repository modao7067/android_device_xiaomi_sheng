#!/usr/bin/env python3
"""Verify staged XML differs from sheng stock only in the selected speaker controls."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

BOSE = Path(__file__).resolve().parents[1]
SHENG = BOSE.parents[2]
sys.path.insert(0, str(BOSE))
from replay_classic_speaker import recipe, stage_speaker

# donor-derived expected outcomes, independent of the serializer
CASES = {'Bass_Boost': (2, 2, 1, 3), 'Clear_Voice': (2, 0, 1, 5),
         'Default-reference': (0, 0, 1, 3)}


# Full serialized fixtures reviewed against stock: 2, 3 and 1 speaker-only
# control changes respectively. ElementTree alone discards XML comments.
REVIEWED = {
    'Bass_Boost': '913dd03b2c03ce0118642534f14c5aee7b552bb0aed5f890cc88fd028bd58907',
    'Clear_Voice': '6e2cc9d4064acb272b783743fd85b9c554404b050a791567e123a0a1a1fc0521',
    'Default-reference': 'b0c271d91e22b4093094b60acef8290c51c0501c638a331c788c1e76b7443053',
}


def verify_xml(raw, staged, profile, tone, dialog, amount):
    reference = ET.fromstring(raw)
    speaker = reference.find(f"profile[@id='{profile}']/data/endpoint_type[@id='speaker']")
    if tone:
        speaker.find('include[@ieq_preset]').set('ieq_preset', str(tone))
    speaker.find('ieq-enable').set('value', str(bool(tone)).lower())
    speaker.find('dialog-enhancer-enable').set('value', str(bool(dialog)).lower())
    speaker.find('dialog-enhancer-amount').set('value', str(amount))
    assert ET.tostring(reference) == ET.tostring(ET.fromstring(staged))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stock', type=Path)
    args = parser.parse_args()
    for program, expected in CASES.items():
        raw, dest, settings = recipe(args.stock, SHENG / 'configs/audio/dax-default.xml', program)
        assert (int(dest['id']), *settings.values()) == expected
        staged = stage_speaker(raw, dest, settings)
        verify_xml(raw, staged, *expected)
        assert hashlib.sha256(staged).hexdigest() == REVIEWED[program], program
        print(json.dumps({'program': program, 'sheng_profile': dest['id'], 'speaker_controls': settings}))


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('requires assertions')
    main()
