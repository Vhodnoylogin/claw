"""Controls for the declared, right-handed, neutral-origin HMD series."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gaze_sweep import DIRECTIONS, pose


class GazePoseTests(unittest.TestCase):
    def test_opposite_yaw_is_not_a_pass(self):
        position = (0., 1.65, 0.)
        c, s = math.cos(math.radians(55)), math.sin(math.radians(55))
        for sign in (-1, 1):
            frame = dict(hmdTrackingMatrix=[
                [c, 0, sign*s, 0], [0, 1., 0, 1.65], [-sign*s, 0, c, 0]])
            pose(frame, (0, 55*sign), position)
            for wrong in ((0, -55*sign), (55*sign, 0), (0, 0)):
                with self.subTest(sign=sign, wrong=wrong), self.assertRaises(ValueError):
                    pose(frame, wrong, position)

    def test_no_origin_drift_or_nonfinite_basis(self):
        for value in (.04, float('nan'), float('inf')):
            frame = dict(hmdTrackingMatrix=[[1, 0, 0, value], [0, 1, 0, 1.65], [0, 0, 1, 0]])
            with self.subTest(value=value), self.assertRaises(ValueError):
                pose(frame, (0, 0), (0, 1.65, 0))

    def test_both_downward_pitches_are_required(self):
        self.assertEqual([p for _, p, _ in DIRECTIONS], [0, -35, 0, 0, 25, 60, 0])
        pose60 = dict(hmdTrackingMatrix=[[1,0,0,0],[0,.5,math.sqrt(.75),1.65],[0,-math.sqrt(.75),.5,0]])
        pose(pose60, (60, 0), (0, 1.65, 0))
        with self.assertRaises(ValueError):
            pose(pose60, (25, 0), (0, 1.65, 0))
