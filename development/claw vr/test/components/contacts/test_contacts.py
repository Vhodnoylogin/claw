"""Offline contact invariants. The game and editor integrations have separate runs."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'src/components/contacts'))
import profiles
from profiles import pose, stock


class Contacts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.recipe = json.loads(profiles.SOURCE.read_bytes())
        cls.layouts = cls.recipe['profiles']

    def test_exact_slot_ownership(self):
        self.assertEqual(set(profiles.COUNTS), set(self.layouts))
        self.assertEqual(32, len(set(self.recipe['morphs'])))
        for key, spec in self.layouts.items():
            with self.subTest(key):
                slots = spec['slots']
                self.assertEqual(128, len(slots))
                self.assertEqual(profiles.COUNTS[key], sum(bool(v) for v in slots))
                self.assertEqual(bool(slots[20]), key.startswith('world-'))
                self.assertEqual(bool(spec.get('anchors')), bool(slots[20]))
                self.assertEqual(all(bool(v) for v in slots[120:]), key.endswith('-female'))
                if key.startswith('player-'):
                    self.assertFalse(any('head' in v[1] or 'Ear' in v[0] for v in slots if v))
                for row in filter(None, slots):
                    self.assertGreaterEqual(sum(len(list(profiles.indexes(indices, 65536)))
                                                for indices in row[1].values()), 3)

    def test_replay_uses_explicit_scales_without_normalizing_vrik(self):
        from replay_pose import pose_frames

        matrix = [1.00015, 0., 0., 0., 0., 1., 0., 0., 0., 0., 1., 0.]
        frame = dict(name='receiver', world=matrix)
        frames, scales = pose_frames([dict(frame, scale=1.)])
        self.assertEqual(1.00015, frames['receiver'][0, 0])
        self.assertEqual(1., scales['receiver'])
        self.assertEqual({}, pose_frames([frame])[1])
        for bad in ([], [frame, frame], [frame, dict(frame, name='second', scale=1.)],
                    [dict(frame, scale=0.)], [dict(frame, scale=np.nan)],
                    [dict(frame, world=[np.inf] + matrix[1:])]):
            with self.assertRaises(ValueError):
                pose_frames(bad)

    def test_acknowledgment_replay_keeps_the_predecessor_across_large_deltas(self):
        from replay_pose import update_bank

        def receipt(mode, changed, payload):
            return dict(application=mode, changedSlots=list(changed),
                        capsules=[dict(slot=i, mode=mode) for i in payload])

        expected = set(range(120))
        bank = {}
        update_bank(bank, expected, receipt('full', range(120), range(120)))
        update_bank(bank, expected, receipt('delta', range(108), range(108)))
        self.assertEqual('delta', bank[107]['mode'])
        self.assertEqual('full', bank[108]['mode'])
        saved = dict(bank)
        for row in (receipt('full', range(120), range(119)), receipt('delta', [0, 1], [0]),
                    receipt('delta', [1, 0], [0, 1]), receipt('delta', [0], [0, 0]),
                    receipt('delta', [], []), receipt('delta', [120], [120])):
            with self.assertRaises(ValueError):
                update_bank(bank, expected, row)
            self.assertEqual(saved, bank)
        with self.assertRaises(ValueError):
            update_bank({}, expected, receipt('delta', [1], [1]))

    def test_bad_partition_is_not_silently_truncated(self):
        for text in ('2-0', '1-2,2', '-1', '6', '3,1', ''):
            with self.subTest(text), self.assertRaises(ValueError):
                list(profiles.indexes(text, 6))

    def test_receiver_config_touches_only_private_werewolf_nodes(self):
        nodes = profiles.receiver_names(self.recipe)
        self.assertEqual('CLAWContactLUpperLegReceiver', nodes['NPC L Thigh [LThg]'])
        self.assertEqual('CLAWContactRLowerLegReceiver', nodes['NPC R Calf [LClf]'])
        for key in ('world-male', 'player-male'):
            for bone, _ in filter(None, self.layouts[key]['slots']):
                self.assertNotRegex(nodes[bone].lower(), 'thigh|calf|breast|butt|belly')
        nodes['Nose'] = profiles.NOSE
        config = stock.config_payload(nodes, player_only=False)
        self.assertEqual({stock.MASTER_FILE, stock.TUNING_FILE}, set(config))
        entries = config[stock.MASTER_FILE].splitlines()[1:]
        self.assertEqual(29, len(set(entries)))
        for row in entries:
            name, alias, scope = row.split('=')
            self.assertTrue(name.startswith('CLAWContact') and name.endswith('Receiver'))
            self.assertEqual(stock.TUNING_ALIAS, alias)
            self.assertEqual('IsRaceFormId(Skyrim.esm|0CDD84)', scope)

    def test_vr_raw_skin_has_no_second_global_to_skin_translation(self):
        global_to_skin = np.eye(4)
        global_to_skin[1, 3] = -.28
        bind = np.eye(4)
        bind[:3, 3] = [2., 3., 4.]
        shape = SimpleNamespace(verts=np.eye(3), tris=[[0, 1, 2]], bone_weights={'head': []},
                                global_to_skin=global_to_skin, get_shape_skin_to_bone=lambda _: bind,
                                extra_data=lambda _: [])
        with patch.object(pose, 'matrix', side_effect=lambda v: v), \
             patch.object(pose, 'read_weights', return_value=np.ones((3, 1))):
            raw = pose.Skin(shape, skin_space=True)
            model = pose.Skin(shape)
        np.testing.assert_equal(raw.binds[0], bind)
        np.testing.assert_equal(model.binds[0], bind @ global_to_skin)
        np.testing.assert_equal(raw.points, np.eye(3))


class ContactWindowTests(unittest.TestCase):
    node = 'CLAWContactNoseReceiver'
    kind = 'CBPCPlayerCollisionWithFemaleEvent'

    def fixture(self, *, other=40., target=4., far=50., generation=2, scale=2.):
        from probe_windows import ContactWindows

        self.probe = dict(actor=42, node=self.node, slot=20, hand='left',
                          far=[100, 200], hold=[300, 500])
        windows = ContactWindows(500)
        rows = {20: dict(node=self.node, geometry=[0., 0., 0., 0., 0., 0., 1.])}
        ack = dict(actor=42, registration=1, generation=2, token=7,
                   world=3, female=True, acknowledgedUs=80)
        windows.acknowledged(ack, rows)
        for at, x in [(100, far), (200, far), (300, target), (400, target), (500, target)]:
            if at == 300:
                windows.acknowledged(dict(ack, generation=generation), rows)
            windows.consume(f'CLAW wands {at} {x} 0 0 1 {other} 0 0 1 0 0 0\n')
            windows.consume(f'CLAW receivers {at+3} 42 7 {self.node} 1 0 0 0 1 0 0 0 1 0 0 0 {scale}\n')
        return windows

    def test_callback_requires_matching_actor_kind_node_and_time(self):
        w = self.fixture()
        for event in [(250, 42, self.kind, self.node), (450, 43, self.kind, self.node),
                      (450, 42, 'CBPCPlayerCollisionWithMaleEvent', self.node),
                      (450, 42, self.kind, 'CLAWContactChestReceiver')]:
            w.events.append(event)
        self.assertFalse(w.check(self.probe)['confirmed'])
        w.consume(f'CLAW CBPC event 401 42 {self.kind} {self.node} 0.2\n')
        result = w.check(self.probe)
        self.assertTrue(result['confirmed'])
        self.assertEqual((result['closestEventUs'], result['maxPairDelayUs']), (1, 3))
        w.events.append((150, 42, self.kind, self.node))
        self.assertFalse(w.check(self.probe)['confirmed'])

    def test_isolation_scale_and_geometry_are_independent_of_replies(self):
        for option in [dict(far=4.), dict(target=9.), dict(other=0.), dict(scale=.5)]:
            with self.subTest(option):
                w = self.fixture(**option)
                w.events.append((400, 42, self.kind, self.node))
                self.assertFalse(w.check(self.probe)['confirmed'])
        w = self.fixture()
        w.events.append((400, 42, self.kind, self.node))
        self.assertFalse(w.check(dict(self.probe, hand='right'))['confirmed'])

    def test_rejects_mixed_identity_stale_token_and_truncation_during_measurement(self):
        with self.assertRaises(ValueError):
            self.fixture(generation=3).check(self.probe)
        w = self.fixture()
        with self.assertRaises(ValueError):
            w.check(dict(self.probe, hold=[310, 500]))
        with self.assertRaises(ValueError):
            w.consume('CLAW receivers 504 42 8\n')
        with self.assertRaises(ValueError):
            w.consume('CLAW receivers 504 42 7 partial')
        w.consume('CLAW wands 600 4 0 0 1 40 0 0 1 0 0 0\n')
        w.consume('CLAW receivers 604 42 7 partial')
        self.assertTrue(w.ignored_tail)


if __name__ == '__main__':
    unittest.main()
