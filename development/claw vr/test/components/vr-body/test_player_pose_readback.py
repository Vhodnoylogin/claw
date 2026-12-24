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

    def test_require_restore_of_every_owned_node(self):
        from player_pose_readback import verify_rig_log
        rows = ["CLAW player rig applied: actor=14 aliases=22 marker=true",
                "CLAW grounded stance applied 6/6", "CLAW grounded stance restored 6/6",
                "CLAW restored child route true slot=3 original=true",
                "CLAW player rig released aliases=22/22 markerDetached=true"]
        self.assertEqual(verify_rig_log(rows), {"leases": 1, "idleEntries": 1})
        self.assertEqual(verify_rig_log(rows[:3] + rows[1:]), {"leases": 1, "idleEntries": 2})
        for sample in [rows[:i] + rows[i+1:] for i in range(len(rows))] + [
            [line.replace(a, b) for line in rows] for a, b in (
                ("6/6", "4/6"), ("true", "false"), ("original=true", "original=false"),
                ("22/22", "21/22"), ("actor=14", "actor=15"), ("markerDetached=true", "markerDetached=false"))
        ] + [rows + rows[:1]]:
            with self.assertRaises(ValueError):
                verify_rig_log(sample)

    def test_stance_needs_real_motion_and_same_player(self):
        from player_pose_readback import gait
        actor = dict(form="0x00000014", runtimeHandle=20, loadGeneration=1)
        rest = [1., 0., 0., 0., 1., 0., 0., 0., 1.]
        held = [0., -1., 0., 1., 0., 0., 0., 0., 1.]
        m = {"forward-settings": [True, False]}
        for i, key in enumerate(("before", "moving", "moving2", "after")):
            player = dict(identity=actor, baseForm="0x00000007", cellForm="cell", loaded3D=True,
                          position=[min(i, 2)*8., 0., 0.])
            joints = [dict(name=name, identity=actor, status="available", firstPerson=False,
                           local={"rotationRowMajor": rest if i in (1, 2) else held})
                      for name in ("CME L Thigh [LThg]", "CME R Thigh [RThg]")]
            m["gait-" + key] = dict(refs=[player], nodes=joints, sessionId="game", loadGeneration=1, producerFrame=i)
        self.assertEqual(gait(m)["travelGU"], [0, 8, 16, 16])
        for prop, value in (("sessionId", "other"), ("producerFrame", 0),
                            ("refs", m["gait-before"]["refs"]), ("nodes", m["gait-after"]["nodes"])):
            bad = deepcopy(m)
            bad["gait-moving"][prop] = value
            with self.assertRaises(ValueError):
                gait(bad)
