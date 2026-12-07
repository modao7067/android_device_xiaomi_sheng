#!/usr/bin/env python3
"""Regression for the release-1502 BoseReadback capture (pass the inner bose directory)."""
import argparse
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from bluetooth_playback import BASS, VOICE, DEFAULT, replay


class ReleasePlayback(unittest.TestCase):
    def test_release(self):
        result = replay(self.archive)
        route = result['playback']
        self.assertEqual((route['track_session'], route['uid'], route['io'], route['sink'],
                          route['dap'], result['dms_port']), (89, 10209, 85, 30, 19, 4))
        self.assertEqual([result['stages'][m]['profile'] for m in (BASS, VOICE, DEFAULT)], [9, 10, 3])
        self.assertEqual(result['released']['profile'], 3)
        self.assertFalse(result['released']['enabled'])

    def test_reject_changed_evidence(self):
        cases = [
            (BASS + '-before.txt', 'Session ID: 89;', 'Session ID: 91;'),
            (VOICE + '-policy.txt', '[sink 1] Device Port ID: 30;', '[sink 1] Device Port ID: 31;'),
            (BASS + '-ports.txt', 'control=false', 'control=true'),
            (VOICE + '-ports.txt', 'port=4 param=105 value=1', 'port=4 param=105 value=0'),
            (BASS + '-ports.txt', 'GEQ [0,', 'GEQ [1,'),
            (VOICE + '-ports.txt', 'ENDPOINT 4 1 9', 'ENDPOINT 4 1 7'),
            (VOICE + '-ports.txt', 'ENDPOINT 6 1 6', 'ENDPOINT 5 1 9'),
            (BASS + '-ports.txt', 'TUNING 5 default_usb', 'TUNING 5 super_bass'),
            (DEFAULT + '-ports.txt', 'port=1 param=108 value=6', 'port=1 param=108 value=7'),
            ('released-headphone.txt', 'ENDPOINT 6 1 6', 'ENDPOINT 6 1 5'),
        ]
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for capture in self.archive.glob('*.txt'):
                shutil.copyfile(capture, directory / capture.name)
            for name, old, new in cases:
                with self.subTest(name=name, field=old):
                    text = (self.archive / name).read_text(encoding='utf-8-sig')
                    self.assertIn(old, text)
                    path = directory / name
                    path.write_text(text.replace(old, new), encoding='utf-8')
                    with self.assertRaises(ValueError):
                        replay(directory)
                    path.write_text(text, encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    ReleasePlayback.archive = parser.parse_args().archive
    unittest.main(argv=[__file__], verbosity=2)
