import json
from pathlib import Path
import unittest
from speaker_route import LIVE, amps, audit, playback


class SavedSpeakerTest(unittest.TestCase):
    def test_pinned_inputs_and_outputs(self):
        result = json.loads(json.dumps(audit()))
        self.assertEqual(result, json.loads(Path(__file__).with_name('speaker-route.json').read_text()))
        self.assertIsNone(result['mms0_to_amp'])

    def test_empty_dolby_readback_is_not_six_enabled(self):
        with self.assertRaises(ValueError):
            amps((LIVE/'dolby.amps').read_text())

    def test_duplicate_amp_is_not_a_sixth_endpoint(self):
        with self.assertRaises(ValueError):
            amps((LIVE/'xiaomi.amps').read_text().replace('TLL', 'TLH'))

    def test_mismatched_policy_window(self):
        with self.assertRaises(ValueError):
            playback((LIVE/'xiaomi.flinger').read_text(), (LIVE/'oreality.policy').read_text())

    def test_idle_speaker_and_active_other_output_do_not_join(self):
        flinger = (LIVE/'xiaomi.flinger').read_text().replace('Standby: no','Standby: yes')
        with self.assertRaises(ValueError):
            playback(flinger, (LIVE/'xiaomi.policy').read_text())


if __name__ == '__main__':
    unittest.main()
