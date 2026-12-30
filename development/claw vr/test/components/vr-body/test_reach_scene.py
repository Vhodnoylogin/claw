import unittest
from copy import deepcopy

from reach_scene import scenario, verify_tracking, pose


class ReachSceneTests(unittest.TestCase):
    def test_same_input_in_both_forms(self):
        steps = scenario()["steps"]
        poses = [s["args"]["frame"] for s in steps if s["tool"] == "driver"]
        self.assertEqual(len(poses),9)
        self.assertEqual(poses[:4],poses[4:8])
        self.assertEqual(poses[0],poses[-1])
        self.assertEqual(poses[1]["left"],poses[2]["left"])
        self.assertNotEqual(poses[1]["hmd"],poses[2]["hmd"])

    def test_reject_foreign_tracking(self):
        frame = next(pose("floor",.88,.16))["args"]["frame"]
        actual = deepcopy(frame)
        for device in actual.values():
            device.update(valid=True, connected=True)
        verify_tracking(frame,actual)
        actual["left"]["matrix"][7] += .04
        with self.assertRaises(ValueError):
            verify_tracking(frame,actual)
