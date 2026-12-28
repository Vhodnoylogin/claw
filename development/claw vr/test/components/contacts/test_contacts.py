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

    def test_self_contact_requires_two_held_responses_and_three_releases(self):
        from probe_windows import player_holds
        target = 'CLAWContactChestReceiver'
        plan = dict(positions=[[i % 2, 1, 0] for i in range(5)], receiver=target)

        def listen(hits=(1, 3), offset=1, kind=self.kind):
            events, rows = [], []
            for i in range(-1, 5):
                end = (i + 1) * 2_000_000_000
                name = 'arm player' if i < 0 else f'touch {i} report'
                if i >= 0:
                    events.append(dict(senderForm=20, name=kind, stringArg=target if i in hits else self.node,
                                       observedNs=end - offset, sequence=len(events) + 1))
                cb = dict(moduleLoaded=True, sinkReady=True, dropped=0, unattributed=0, contentionDropsSinceLoad=0,
                          status='observed' if events else 'armed', count=len(events), sequence=len(events),
                          windowStartNs=0, windowEndNs=end, events=events.copy())
                rows.append((name, dict(targetFormId=20), dict(cbpc=cb)))
            return rows

        result = player_holds(listen(), 'female', plan)
        self.assertEqual([r['targetHits'] for r in result], [0, 1, 0, 1, 0])
        self.assertEqual(result[4]['held'], [self.node])
        for invalid in (listen((3,)), listen((1,)), listen((0, 1, 3)), listen((1, 2, 3)),
                        listen((1, 3, 4)), listen(offset=1_000_000_000), listen(kind='wrong'), listen()[:-1]):
            with self.assertRaises(ValueError):
                player_holds(invalid, 'female', plan)
        self.assertIsNone(player_holds(listen(), 'female', dict(positions=plan['positions']))[0]['targetHits'])

    def test_directed_moves_touch_only_one_controller_at_a_time(self):
        from contact_scene import TARGETS, controls, frame

        rest = frame()
        expected = controls()
        self.assertIsNone(expected['final listener'])
        for slot, (name, side, xyz) in TARGETS.items():
            pose = frame(side, xyz)
            self.assertEqual([k for k in pose if rest[k] != pose[k]], [side])
            self.assertEqual(pose[side]['controller'], rest[side]['controller'])
            self.assertIsNone(expected[f'{slot} far events'])
            self.assertEqual(expected[f'{slot} held events'][1], 'CLAWContact' + name + 'Receiver')

    def test_head_and_muzzle_require_distinct_leaves_under_the_same_parent(self):
        from contact_scene import check_receivers

        nodes = {profiles.HEAD: 'Head', 'Nose': profiles.NOSE, 'Unused': 'Other'}
        slots = [[profiles.HEAD]] + [None] * 19 + [[profiles.HEAD]]
        head = dict(name='Head', parent=dict(name=profiles.HEAD), world=dict(scale=1.))
        nose = dict(head, name=profiles.NOSE)
        stats = check_receivers(dict(nodes=[head, nose]), slots, nodes)
        self.assertEqual(stats['activeReceiverNames'], 2)
        for rows in ([head], [nose, nose], [head, nose, nose], [head, dict(nose, world=None)],
                     [head, dict(nose, parent=dict(name='Nose'))]):
            with self.assertRaises(ValueError):
                check_receivers(dict(nodes=rows), slots, nodes)

    def test_observer_only_counts_new_callbacks(self):
        from probe_windows import callback_batches, check_holds, compare_callbacks

        event = dict(sequence=1, observedNs=15, senderForm=42, name=self.kind, stringArg=self.node,
                     numberArg=0.3241666555404663)

        def sample(label, status, last, rows, **changes):
            data = dict(moduleLoaded=True, sinkReady=True, dropped=0, unattributed=0,
                        contentionDropsSinceLoad=0, events=rows, count=len(rows), sequence=len(rows),
                        status=status, windowStartNs=10, windowEndNs=last)
            return label, dict(targetFormId=42), dict(cbpc=data | changes)

        arm = sample('start', 'armed', 10, [])
        far = sample('control', 'no_matching_events', 12, [])
        hand = sample('probe', 'observed', 20, [event])
        later = sample('repeat', 'observed', 30, [event])
        self.assertEqual(dict(callback_batches([arm, far, hand, later])),
                         dict(start=[], control=[], probe=[event], repeat=[]))
        targets = {'probe': (self.kind, self.node), 'repeat': None}
        self.assertEqual(check_holds([arm, hand, later], targets, 7)['repeat']['held'], [])
        for wrong, duration in ((targets, 4), (targets, 11), (dict(targets, probe=None), 7),
                                (dict(targets, probe=(self.kind, 'other')), 7),
                                (dict(targets, repeat=(self.kind, self.node)), 7)):
            with self.assertRaises(ValueError):
                check_holds([arm, hand, later], wrong, duration)
        live = [sample('start', 'armed', 10, []),
                sample('held', 'observed', 4100, [dict(event, observedNs=2010)])]
        matching = [(2, 42, self.kind, self.node, 0.32416666)]
        self.assertEqual(compare_callbacks(live, matching),
                         dict(callbacks=1, maxDeliveryOffsetNs=10))
        for wrong in ([], matching * 2, [(2, 43, self.kind, self.node, 0.32416666)],
                      [(2, 42, self.kind, 'other', 0.32416666)], [(5, 42, self.kind, self.node, 0.32416666)],
                      [(2, 42, self.kind, self.node, 0.3241667)]):
            with self.assertRaises(ValueError):
                compare_callbacks(live, wrong)
        for bad in (dict(dropped=1), dict(unattributed=1), dict(contentionDropsSinceLoad=1),
                    dict(windowStartNs=12), dict(sequence=2), dict(sinkReady=False),
                    dict(moduleLoaded=False), dict(windowEndNs=11)):
            with self.assertRaises(ValueError):
                list(callback_batches([arm, far, sample('bad', 'observed', 20, [event], **bad)]))
        for wrong in (dict(senderForm=43), dict(observedNs=11), dict(sequence=2)):
            with self.assertRaises(ValueError):
                list(callback_batches([arm, far, sample('bad', 'observed', 20, [event | wrong])]))
        for bad in ([hand], [arm, arm], [arm, hand, far], [arm, hand, sample(
                'repeat', 'observed', 30, [dict(event, stringArg='wrong')])]):
            with self.assertRaises(ValueError):
                list(callback_batches(bad))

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
            w.events.append((*event, 0.2))
        self.assertFalse(w.check(self.probe)['confirmed'])
        w.consume(f'CLAW CBPC event 401 42 {self.kind} {self.node} 0.2\n')
        result = w.check(self.probe)
        self.assertTrue(result['confirmed'])
        self.assertEqual((result['closestEventUs'], result['maxPairDelayUs']), (1, 3))
        w.events.append((150, 42, self.kind, self.node, 0.2))
        self.assertFalse(w.check(self.probe)['confirmed'])

    def test_holds_are_selected_before_looking_at_events(self):
        w = self.fixture()
        self.assertEqual(w.stationary(42, 100), [(100, 200), (300, 500)])
        w.events.append((400, 42, self.kind, self.node, 0.2))
        self.assertEqual(w.stationary(42, 150), [(300, 500)])
        self.assertEqual(w.stationary(20, 100), [])
        self.assertEqual(self.fixture(generation=3).stationary(42, 100), [(100, 200), (300, 500)])

    def test_isolation_scale_and_geometry_are_independent_of_replies(self):
        for option in [dict(far=4.), dict(target=9.), dict(other=0.), dict(scale=.5)]:
            with self.subTest(option):
                w = self.fixture(**option)
                w.events.append((400, 42, self.kind, self.node, 0.2))
                self.assertFalse(w.check(self.probe)['confirmed'])
        w = self.fixture()
        w.events.append((400, 42, self.kind, self.node, 0.2))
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
