"""Offline checks of the upgrade sequence. No game installation required."""
import unittest

from gravity_player import FIXTURE, SOURCE, gravity_options
from gravity_upgrade import upgrade


class UpgradeTests(unittest.TestCase):
    pair = dict(saveStem="Autotest_20261229_000001_123456_claw_cross_versions",
                essSha256="a" * 64, skseSha256="b" * 64)

    def plans(self, sex, pair=None):
        family = "CLAW.3BA.2.48.Geometry1" if sex == "female" else "CLAW.HIMBO.5.8.Geometry1"
        catalog = dict(profiles=[dict(id=family, rules=[])])
        surface = dict(indices=[3], groups={}, deltas={"Belly": [[0, 0, 1]]})
        enabled = gravity_options(sex, True, True)
        ref = dict(sex=sex, zero=False, fallback=False, installed=enabled, enabled=enabled,
                   jointDampingZ=.8, drivers={}, surfaces={"body": surface})
        return upgrade(ref, catalog, pair)

    def test_previous_version_saves_only_a_bound_human(self):
        for sex in ("female", "male"):
            old = self.plans(sex)
            self.assertEqual(old["fixture"], FIXTURE)
            names = [r["name"] for r in old["steps"]]
            self.assertLess(names.index("family"), names.index("save_game"))
            self.assertNotIn("cast-vanilla-beast-form-once", names)
            self.assertNotIn("load_game", names)
            self.assertEqual(names[-4:], ["restore-ordinary-first-person-before-quit", "turn-after-checkpoint",
                                          "check-exit-heading", "verify-ordinary-first-person-camera"])
            self.assertLess(names.index("save_game"), names.index("turn-after-checkpoint"))
            self.assertEqual(old["steps"][-3]["args"]["self"], {"form": "0x00000014"})
            self.assertEqual(old["steps"][-3]["args"]["args"], [0., 0., 180.])

    def test_upgrade_proves_recovery_before_cast_without_resetting_family(self):
        for sex in ("female", "male"):
            new = self.plans(sex, self.pair)
            self.assertTrue(new["requireSaveCustody"])
            self.assertEqual(new["fixture"], self.pair)
            steps = new["steps"]
            names = [r["name"] for r in steps]
            self.assertEqual(len(names), len(set(names)))
            self.assertFalse({"SetBodyMorph", "ConfigureMorphFamily", "Refresh", "SetSex"} &
                             {r["args"].get("function") for r in steps})
            self.assertLess(names.index("import family"), names.index("save_game"))
            self.assertLess(names.index("load_game"), names.index("reload family"))
            self.assertLess(names.index("reload family"), names.index("cast-vanilla-beast-form-once"))
            reads = [r for r in steps if r["args"].get("function") == "GetBodyMorph"
                     and r["args"]["args"][-1] == SOURCE]
            self.assertEqual(len(reads), 6)
            for before, absent, after in zip(reads[:2], reads[2:4], reads[4:]):
                self.assertEqual(before["args"], absent["args"])
                self.assertEqual(before["args"], after["args"])
                self.assertGreater(before["assert"][-1]["equals"], 0)
                self.assertEqual(absent["assert"][-1], {"path": "returned", "equals": 0.0})
                self.assertEqual(after["assert"], before["assert"])
            self.assertEqual(sum(n.startswith("CLAW solver ") for n in names), 12)

    def test_refuse_bootstrap_pair_bad_stem_or_partial_receipt(self):
        for pin in (FIXTURE, {}, dict(self.pair, saveStem="../user"), dict(self.pair, essSha256="123"),
                    dict(self.pair, skseSha256=FIXTURE["skseSha256"])):
            with self.assertRaises(ValueError):
                self.plans("male", pin)
