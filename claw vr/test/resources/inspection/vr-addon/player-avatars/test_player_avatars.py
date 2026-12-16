"""Unit checks for the owned avatar selector entry point and roster format."""

import unittest

from run import AvatarScene, ROSTER, command, skin_argb


def request(slot='light', identity='sample'):
    return {'schemaVersion': 1, 'requestId': identity, 'action': 'select', 'slot': slot}


class AvatarCommandTests(unittest.TestCase):
    def test_only_explicit_named_actions_and_slots(self):
        self.assertEqual(command(request('athletic'))['slot'], 'athletic')
        for bad in (request('someone-else'), request(identity='../sample'),
                    request() | {'player': '0x00000014'}, request() | {'schemaVersion': True},
                    request() | {'action': 'papyrus'}, request() | {'action': 'finish'}):
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                command(bad)

    def test_tints_use_signed_papyrus_integers(self):
        self.assertEqual(skin_argb([198, 176, 168]) & 0xFFFFFFFF, 0xFFC6B0A8)
        self.assertEqual(skin_argb([82, 61, 48], 0), 0x00523D30)
        with self.assertRaises(RuntimeError):
            skin_argb([False, 61, 48])

    def test_roster_uses_one_family_and_different_profiles(self):
        slots = list(ROSTER['slots'].values())
        self.assertEqual(len({tuple(slot['skin']['rgb']) for slot in slots}), 3)
        self.assertEqual(len({tuple(slot['hair']['rgb']) for slot in slots}), 3)
        for channel in slots[0]['expectedWolf']:
            self.assertLess(slots[0]['expectedWolf'][channel], slots[2]['expectedWolf'][channel])
            self.assertLess(slots[2]['expectedWolf'][channel], slots[1]['expectedWolf'][channel])

    def test_known_request_retries_do_not_dispatch_new_actions(self):
        scene = object.__new__(AvatarScene)
        positive = request()
        scene.record = {'commands': {'sample': {'request': positive, 'reply': {'slot': 'light'}}},
                        'pending': {'uncertain': True}}
        self.assertEqual(scene.execute(positive), {'slot': 'light'})
        with self.assertRaisesRegex(RuntimeError, 'different avatar action'):
            scene.execute(request('dark'))
        with self.assertRaisesRegex(RuntimeError, 'No new avatar writes'):
            scene.execute(request('dark', 'unseen'))


if __name__ == '__main__':
    unittest.main()
