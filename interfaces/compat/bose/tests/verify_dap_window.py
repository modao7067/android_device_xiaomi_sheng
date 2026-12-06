#!/usr/bin/env python3
"""Exercise the host replay against the archived window and altered inputs."""
import argparse
from pathlib import Path
import unittest

from replay_dap_window import replay, replay_read


class WindowTest(unittest.TestCase):
    def test_real_route_and_disabled_instance(self):
        result = replay(self.window)
        self.assertEqual((result['io'], result['mix_port'], result['speaker_device_port']), (21, 5, 3))
        self.assertEqual((result['track_session'], result['dap_session'], result['dap_effect_id']), (169, 0, 11))
        self.assertEqual(result['controller_pid'], 3536)
        self.assertFalse(result['dap_enabled'])
        self.assertIsNone(result['active_profile'])
        self.assertIsNone(result['dms_endpoint'])
        self.assertFalse(result['restore_verified'])

    def test_altered_archives(self):
        for original, change in ((b'"DAP_offload"; Disabled', b'"DAP_offload"; Enabled'),
                                 (b'AUDIO_DEVICE_OUT_SPEAKER', b'AUDIO_DEVICE_OUT_WIRED_HEADPHONE'),
                                 (b'START_FLINGER', b'START_FLINGER\nprofile=2')):
            with self.subTest(change=change):
                self.assertIn(original, self.window)
                with self.assertRaisesRegex(ValueError, 'reviewed speaker window'):
                    replay(self.window.replace(original, change))


class ActiveReadTest(unittest.TestCase):
    def test_read_on_active_speaker(self):
        result = replay_read(self.directory)
        self.assertEqual((result['io'], result['mix_port'], result['speaker_device_port']), (21, 5, 3))
        self.assertEqual((result['track_session'], result['dap_session'], result['dap_effect_id']), (217, 0, 11))
        self.assertTrue(result['dap_enabled'])
        self.assertFalse(result['shell_has_control'])
        self.assertEqual(result['active_profile'], 0)
        self.assertEqual(result['parameters'], {'104': [0], '105': [1], '106': [1],
                                               '108': [4], '110': [0] * 20})
        self.assertIsNone(result['dms_endpoint'])
        self.assertEqual(result['a2dp_comparison'], dict(uid=10209, track_port=108, track_session=241,
                                                        dap_effect_id=11, io=221, mix_port=93, device_port=91,
                                                        identical_get_output=True))
        self.assertFalse(result['speaker_only_write_verified'])
        self.assertFalse(result['cross_endpoint_write_verified'])
        self.assertFalse(result['restore_verified'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('window', type=Path)
    parser.add_argument('dap_read', type=Path, nargs='?', help='additional reviewed DAP read directory')
    args = parser.parse_args()
    WindowTest.window = args.window.read_bytes()
    if args.dap_read is None:
        ActiveReadTest = unittest.skip('no DAP read directory supplied')(ActiveReadTest)
    else:
        ActiveReadTest.directory = args.dap_read
    unittest.main(argv=[__file__], verbosity=2)
