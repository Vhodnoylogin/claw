from copy import deepcopy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from player_pose_readback import SIDES, verify_step


class HandStepTests(unittest.TestCase):
    def test_rejects_frozen_crossed_and_coupled_motion(self):
        rest = {arm: {k: [0., 0., 0.] for k in ("wrist", "wand")} for arm in SIDES}
        for arm, other in (SIDES, SIDES[::-1]):
            raised = deepcopy(rest)
            for channel in ("wrist", "wand"):
                raised[arm][channel][2] = 12.32
            verify_step(rest, raised, arm)
            for test in (rest, {arm: raised[other], other: raised[arm]},
                         {arm: raised[arm], other: raised[arm]},
                         {arm: dict(raised[arm], wrist=[0, 0, float("nan")]), other: rest[other]}):
                with self.assertRaises(ValueError):
                    verify_step(rest, test, arm)
