"""Check the stationary-window filter and the camera-to-bone projection."""
from math import radians
import unittest

from headset_pose import BONES, measurement, summarize


def sample():
    camera = [14, 23, 130, radians(179.9), 0]
    other = [14, 23, 130, radians(-179.9), 0]
    nodes = {bone: [i, camera[:], [10, 20, 100], other[:], i + 1]
             for i, bone in enumerate(BONES.values(), 1)}
    return dict(start=[1, [10, 20, 5], .1, camera], end=[5, [10, 20, 5], .11, other],
                health={'current': 120}, scale=1.13, views={'third': nodes},
                rot=90, race='0x000CDD84', endRace='0x000CDD84')


class PoseTests(unittest.TestCase):
    def test_actor_axis_and_camera_brackets(self):
        row = sample()
        row['views']['third'][BONES['neck']][3][0] += 1
        m = summarize([row])['medians']
        self.assertEqual((m['cameraHeight'], m['chestForward'], m['neckForward'], m['headUp']),
                         (125, 4, 4.5, 30))
        row['rot'] = 0
        self.assertEqual(measurement(row)['headForward'], 3)

    def test_rejects_pause_motion_bad_node_and_wrong_world_order(self):
        for path, value in [(('end', 2), .1), (('endRace',), '0x00013746'),
                            (('end', 1, 0), 11), (('end', 3, 1), 21),
                            (('end', 3, 4), .2), (('end', 3, 3), 0),
                            (('views', 'third', BONES['head'], 2), [0, 0, 0]),
                            (('views', 'third', BONES['neck'], 0), 1)]:
            row = sample()
            field = row
            for part in path[:-1]:
                field = field[part]
            field[path[-1]] = value
            self.assertIsNone(measurement(row), path)
        with self.assertRaisesRegex(ValueError, 'overlapping'):
            summarize([sample(), sample()])
