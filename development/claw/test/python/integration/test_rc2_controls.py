"""Falsification checks use copies of the RC2 summaries. Original runs are read-only."""
from copy import deepcopy
import json
import unittest

import check_rc2_016 as rc
from controller_check_016 import error


class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((rc.EVIDENCE / "rc2-016.json").read_bytes())
        rc.check(cls.report)

    def test_vr_verdict_rejects_inverted_observations(self):
        cases = [
            ("reactivate", ("counts", 1), 1, "Human contacts"),
            ("reactivate", ("controls", 6), 0, "Touch controls"),
            ("cbpc", ("controls", 0), 3, "Touch controls"),
            ("cbpc", ("tracking", "maxWandErrorGU"), 2, "hand motion"),
            ("cbpc", ("tracking", "rightWandToHmdGU", 1), 51.273, "far/near separation"),
            ("npc", ("heldDeltaY", "head"), 0, "NPC did not follow"),
            ("female", ("sex",), "male", "body selection"),
            ("cbbe-1", ("morph", "human source"), 0, "Morph"),
            ("cbbe-1", ("poses", "60", "medians", "cameraHeight"), 110, "Pose"),
            ("cbbe-1", ("morph", "wolf readback"), 0, "Morph"),
            ("reactivate", ("calibration", "1 human return", "bodySize"), 1.1, "Restoration"),
            ("ostim-female", ("idle", 1), "unknown", "Idle OStim"),
            ("ostim-male", ("humanRestored",), False, "VR inventory"),
        ]
        for case, keys, wrong, message in cases:
            with self.subTest(case=case, field=keys):
                data = deepcopy(self.report["editions"]["vr"])
                row = data["runs"][case]["checks"]
                for key in keys[:-1]:
                    row = row[key]
                row[keys[-1]] = wrong
                with self.assertRaisesRegex(ValueError, message):
                    rc.verify_vr(data)

    def test_comparisons_require_matching_installs_and_correct_dll(self):
        for field, source, message in (("vfsSha256", "base", "Different installations"),
                                       ("distributionSha256", "cbpc", "Wrong VFS DLL")):
            with self.subTest(field=field):
                changed = deepcopy(self.report)
                runs = changed["editions"]["vr"]["runs"]
                runs["female"][field] = runs[source][field]
                with self.assertRaisesRegex(ValueError, message):
                    rc.check(changed)

    def test_coat_must_survive_reload(self):
        data = deepcopy(self.report["editions"]["se"]["runs"])
        data["himbo"]["checks"]["coat"]["variation"][1] += .1
        with self.assertRaisesRegex(ValueError, "Changed coat"):
            rc.verify_coats(data, "himbo")

    def test_missing_turn_or_different_provider(self):
        alternate = deepcopy(self.report)
        alternate["editions"]["se"]["runs"]["3ba-turns"]["checks"]["turns"][0]["observedSpineDelta"] = 0.
        with self.assertRaisesRegex(ValueError, "parent movement"):
            rc.check(alternate)
        alternate = deepcopy(self.report)
        hashes = alternate["editions"]["vr"]["winnerHashes"]["claw - vr body.esp"]
        hashes[next(iter(hashes))] = "0" * 64
        with self.assertRaisesRegex(ValueError, "Wrong installation"):
            rc.check(alternate)

    def test_stationary_wand_rejects_changed_input(self):
        frame = {"right": {"matrix": [1, 0, 0, .25, 0, 1, 0, 1., 0, 0, 1, -.5]},
                 "hmd": {"matrix": [1, 0, 0, 0, 0, 1, 0, 1.5, 0, 0, 1, 0]}}
        head = {"translation": [1., 2., 3.], "rotationRowMajor": [0, -1, 0, 1, 0, 0, 0, 0, 1]}
        rig = {"uprightHmd": {"world": head}, "rightWand": {"world": {"translation": [-3., 4., -1.]}}}
        self.assertEqual(error(frame, rig, 8., "right"), 0.)
        frame["right"]["matrix"][3] = 0.
        with self.assertRaisesRegex(ValueError, "Controller disagrees"):
            error(frame, rig, 8., "right")
