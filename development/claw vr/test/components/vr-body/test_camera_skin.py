"""Cover full CPU stream selection and avoid measuring rest-space fallbacks."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import numpy as np

from camera_skin import distance
from player_scene import CAMERA_SAMPLES, CHEST_SIZES, directions, scenario


class ChestCameraTests(unittest.TestCase):
    def test_pre_and_post_read_every_index_in_original_order(self):
        for sex, shapes in CHEST_SIZES.items():
            rows = scenario(sex, vanilla=True, sweep=True, camera_samples='chest', guard_player=True)['steps']
            by_name = {r['name']: r for r in rows}
            self.assertEqual(len(by_name), len(rows))
            labels = list(by_name)
            for name, count in shapes.items():
                for phase in ('start', 'end'):
                    ids = []
                    for label, row in by_name.items():
                        if not label.startswith(f'chest {phase} {name} ') or label.endswith(' world'):
                            continue
                        selection = row['args']['request']['selection']
                        self.assertEqual(selection['name'], name)
                        self.assertTrue(selection['topology'])
                        self.assertLessEqual(len(selection['indices']), 128)
                        ids.extend(selection['indices'])
                        self.assertEqual(labels.index(label) < labels.index('forward-8'), phase == 'start')
                        self.assertEqual(labels.index(label) > labels.index('level-12'), phase == 'end')
                    self.assertEqual(ids, list(range(count)))
            for key, _, _ in directions(True, 'chest'):
                for i in CAMERA_SAMPLES:
                    nodes = by_name[f'{key}-{i}']['args']['request']['selection']['nodes']
                    self.assertEqual(len(nodes), len(set(nodes)))
                    self.assertLessEqual(len(nodes), 32)
                    self.assertEqual('NPC L Breast P1' in nodes, sex == 'female')
                    self.assertIn('NPC Neck [Neck]', nodes)
        with self.assertRaisesRegex(ValueError, 'sweep'):
            scenario('male', camera_samples='chest')

    def test_uses_projection_inside_triangle_and_requires_a_complete_pose(self):
        cpu = np.array([[0., 0., 1.], [2., 0., 1.], [0., 2., 1.]])
        shape = SimpleNamespace(name='chest', vertex_count=3, tris=np.array([[0, 1, 2]]),
                                pose_map=Mock(return_value=None), posed=Mock(return_value=cpu+[0., 0., 3.]))
        eye = np.array([.5, .5, 0.])
        with self.assertRaisesRegex(ValueError, 'Incomplete pose'):
            distance(shape, cpu, {}, eye, 0)
        shape.posed.assert_not_called()
        shape.pose_map.return_value = object()
        self.assertEqual(distance(shape, cpu, {}, eye, 0),
                         dict(shape='chest', distanceGu=4, triangle=0, forwardGu=0, upGu=-4))
        side = np.array([3., 0., 4.])
        for heading, expected in ((0, 0), (90, 1), (270, -1)):
            result = distance(shape, cpu, {}, side, heading)
            self.assertEqual((result['distanceGu'], result['forwardGu'], result['upGu']), (1, expected, 0))
        with self.assertRaisesRegex(ValueError, 'CPU positions'):
            distance(shape, cpu[:2], {}, eye, 0)
