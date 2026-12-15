import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from player_colour_contrast import colours, materials


class PlayerColourTests(unittest.TestCase):
    def test_one_unambiguous_hair_source(self):
        surface = dict(name="HairNord", feature=6, tint=[1, .5, 0])
        skin = dict(name="3BA", feature=5, tint=[.7, .7, .7], diffusePath="female/femalebody_1.dds")
        sample = dict(schema=1, ageMs=12, surfaces=[skin, surface, surface])
        self.assertEqual(colours(sample)["hair"], (1, .5, 0))
        for tint in ([0, 0, 0], [1, 0, float("nan")], [1], None):
            with self.subTest(tint=tint), self.assertRaises(ValueError):
                colours(dict(sample, surfaces=[skin, surface, dict(surface, tint=tint)]))

    def test_reject_stale_manual_duplicate_and_unbound_textures(self):
        path = "textures/DiverseElegantWerewolves/White/body.dds"
        names = ["body", "head", "body_CLAWChest", "fur_arms", "fur_chest", "fur_belly"]
        rows = [dict(name=name, managed=True, healthyLease=True, tracked=True, ownDiffuse=True,
                     diffusePath=path, diffuseResource=path) for name in names + list("abcdefg")]
        sample = dict(schema=1, ageMs=20, leaseRootCurrent=True, surfaces=rows,
                      coatDecision={"pattern": "White"}, modelGeneration=1)
        state = dict(override="", effective="White")
        self.assertEqual(len(materials(sample, state)["paths"]), 13)
        for delta in (dict(ageMs=2100), dict(leaseRootCurrent=False), dict(surfaces=rows + rows[:1])):
            with self.assertRaises(ValueError):
                materials(dict(sample, **delta), state)
        for delta in (dict(healthyLease=False), dict(ownDiffuse=False), dict(diffuseResource="other")):
            with self.assertRaises(ValueError):
                materials(dict(sample, surfaces=[dict(rows[0], **delta)] + rows[1:]), state)
        with self.assertRaises(ValueError):
            materials(sample, dict(state, override="White"))
