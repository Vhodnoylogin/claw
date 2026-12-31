"""Keep the player colour intervention separate from the stock motion control."""
import unittest

import view_coat_016 as view


class PlayerControls(unittest.TestCase):
    def test_colour_intervention(self):
        baseline, edited, repeat = [s["steps"] for s in
                                    (view.scenario(False), view.scenario(True), view.material_scenario())]
        for steps in (baseline, edited, repeat):
            self.assertEqual(len(steps), len({s["name"] for s in steps}))
        self.assertFalse(any(s["args"].get("function") == "SetTintMaskColor" for s in baseline))
        for steps in (edited, repeat):
            names = [s["name"] for s in steps]
            self.assertLess(names.index("dark"), names.index("changed skin"))
            self.assertLess(names.index("changed skin"), names.index("cast-vanilla-beast-form-once"))
            self.assertEqual(names.count("auburn"), 1)
        self.assertEqual(sum(s["args"].get("function") == "Cast" for s in repeat), 2)
        self.assertEqual(sum(s["args"].get("function") == "RequestCoatSurfaceAudit" for s in repeat), 3)

    def test_same_tracking(self):
        def frames(spec):
            return {s["name"]: s["args"]["frame"] for s in spec["steps"] if s["tool"] == "driver"}
        human = frames(view.scenario(False))
        wolf = frames(view.height_016.scenario(True))
        for name, _, _ in view.height_016.POSES[4:9]:
            self.assertEqual(human[name + " pose"], wolf[name + " pose"])
