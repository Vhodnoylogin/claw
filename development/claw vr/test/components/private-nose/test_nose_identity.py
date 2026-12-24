"""Acceptance controls for a private receiver that shares the NPC head frame."""

from copy import deepcopy
import unittest

from nose_identity import exact_identity_frame


RECEIVER = 'CLAWContactNoseReceiver'
HEAD = 'NPC Head [Head]'
ROOT = 'NPC Root [Root]'
FORM = '0xFF000123'


def snapshot():
    local = dict(translation=[0, 0, 0], rotationRowMajor=[1, 0, 0, 0, 1, 0, 0, 0, 1], scale=1)
    world = dict(translation=[12., 3., -1.], rotationRowMajor=[0, 1, 0, -1, 0, 0, 0, 0, 1], scale=1.25)
    return {'nodes': [
        dict(name=name, form=FORM, identity='actor', status='available', firstPerson=False,
             world=deepcopy(world), local=deepcopy(local))
        for name in (RECEIVER, HEAD, ROOT)
    ]}


class NoseIdentityTests(unittest.TestCase):
    def test_keep_receiver_and_root_without_mutating_the_input(self):
        raw = snapshot()
        result = exact_identity_frame(raw, FORM, RECEIVER, HEAD)
        self.assertEqual(result['nodes'], [raw['nodes'][0], raw['nodes'][2]])
        self.assertEqual(raw, snapshot())

    def test_reject_vector_widths_even_when_flat_values_match(self):
        for index, space in ((0, 'local'), (0, 'world'), (1, 'world')):
            for width in (2, 4):
                with self.subTest(index=index, space=space, width=width):
                    raw = snapshot()
                    pose = raw['nodes'][index][space]
                    flat = pose['translation'] + pose['rotationRowMajor']
                    pose['translation'] = flat[:width]
                    pose['rotationRowMajor'] = flat[width:]
                    with self.assertRaises(ValueError):
                        exact_identity_frame(raw, FORM, RECEIVER, HEAD)

    def test_reject_invalid_scalars_and_missing_frames(self):
        for edit in ({'scale': True}, {'scale': 0}, {'scale': float('inf')}, {'scale': 10**400},
                     {'translation': [0, False, 0]}, {'translation': [0, float('nan'), 0]},
                     {'rotationRowMajor': [True, 0, 0, 0, 1, 0, 0, 0, 1]}, {'rotationRowMajor': None}):
            with self.subTest(edit=edit):
                raw = snapshot()
                raw['nodes'][0]['local'].update(edit)
                with self.assertRaises(ValueError):
                    exact_identity_frame(raw, FORM, RECEIVER, HEAD)
        raw = snapshot()
        del raw['nodes'][1]['world']
        with self.assertRaises(ValueError):
            exact_identity_frame(raw, FORM, RECEIVER, HEAD)

    def test_reject_foreign_actor_or_different_pose(self):
        for edit in ({'identity': 'other'}, {'firstPerson': True}, {'status': 'unavailable'}):
            with self.subTest(edit=edit):
                raw = snapshot()
                raw['nodes'][1].update(edit)
                with self.assertRaises(ValueError):
                    exact_identity_frame(raw, FORM, RECEIVER, HEAD)
        raw = snapshot()
        raw['nodes'][1]['world']['translation'][0] += 0.1
        with self.assertRaises(ValueError):
            exact_identity_frame(raw, FORM, RECEIVER, HEAD)
