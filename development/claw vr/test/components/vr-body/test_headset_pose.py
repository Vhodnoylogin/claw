"""Check the stationary-window filter and the camera-to-bone projection."""
from math import radians
import unittest

from headset_pose import BONES, floor_reach, geometry_window, measurement, summarize


class FloorReach(unittest.TestCase):
    def test_gap_and_penetration(self):
        for side in ('left', 'right'):
            for ground in (-20, 4976):
                key = ('session', 3, side)
                result = floor_reach((*key, ground - 1), (*key, ground + 7), (*key, ground))
                self.assertEqual(result, dict(targetClearance=-1, pawClearance=7, pawAboveTarget=8))

    def test_reject_mixed_samples(self):
        sample = ('a', 5, 'left', 0)
        for bad in [('b', 5, 'left', 0), ('a', 6, 'left', 0),
                    ('a', 5, 'right', 0), ('a', 5, 'left', float('nan'))]:
            with self.assertRaises(ValueError):
                floor_reach(sample, bad, sample)
            with self.assertRaises(ValueError):
                floor_reach(sample, sample, bad)


def sample():
    camera = [14, 23, 130, radians(179.9), 0]
    other = [14, 23, 130, radians(-179.9), 0]
    nodes = {bone: [i, camera[:], [10, 20, 100], other[:], i + 1]
             for i, bone in enumerate(BONES.values(), 1)}
    return dict(start=[1, [10, 20, 5], .1, camera], end=[5, [10, 20, 5], .11, other],
                health={'current': 120}, scale=1.13, views={'third': nodes},
                rot=90, race='0x000CDD84', endRace='0x000CDD84')


class PoseTests(unittest.TestCase):
    def test_geometry_and_hardware_share_the_same_axes_and_stability_limits(self):
        row = sample()
        geo = dict(origin='engine_world', units='skyrim_engine_units', perspective='third-person',
                   status='inventory', rootWorld={'translation': row['start'][1]},
                   nodes=[dict(name=name, world=dict(translation=node[2], scale=1.1))
                          for name, node in row['views']['third'].items()])
        start = dict(freeCam=False, orbit={'on': False}, stateId=9, camAngles='worldEuler',
                     showMenus=False, camX=14, camY=23, camZ=130, camYaw=radians(179.9), camPitch=0)
        end = dict(start, camYaw=radians(-179.9))
        values = geometry_window(90, start, geo, end)
        actual = measurement(row)
        for key in ('chestForward', 'neckForward', 'headUp', 'cameraHeight'):
            self.assertEqual(values[key], actual[key])
        self.assertEqual(values['chestScale'], 1.1)
        tilted = geometry_window(90, dict(start, camPitch=radians(-60)), geo,
                                 dict(end, camPitch=radians(-59)))
        self.assertAlmostEqual(tilted['worldPitchDegrees'], -59.5)
        self.assertIsNone(geometry_window(0, start, geo, dict(end, camZ=128)))
        self.assertIsNone(geometry_window(0, start, geo, dict(end, camPitch=radians(3))))
        for change in ({'freeCam': True}, {'orbit': {'on': True}}, {'stateId': 0}, {'showMenus': True}):
            with self.assertRaisesRegex(ValueError, 'camera state'):
                geometry_window(0, start, geo, dict(end, **change))
        with self.assertRaises(ValueError):
            geometry_window(0, start, dict(geo, nodes=geo['nodes'] * 2), end)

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
