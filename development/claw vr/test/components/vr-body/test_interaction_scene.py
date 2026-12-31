import unittest
from interaction_scene import scenario


class InteractionSceneTests(unittest.TestCase):
    def test_two_cycles_one_observer(self):
        steps = scenario("reactivate")["steps"]
        windows = [s["name"] for s in steps if s["args"].get("extension") == "autotest.cbpc"]
        self.assertEqual([s for s in windows if not s.startswith("checkpoint ")], ["0 arm"] + [
            f"{cycle} hold {i}" for cycle in range(2) for i in range(5)])
        self.assertEqual(windows[6:10], ["checkpoint 0 advance-only-disposable-wolf-expiry",
                                         "checkpoint 0 human return", "checkpoint 0 returned end",
                                         "checkpoint 0 timer ended"])
        self.assertEqual(windows[-2:], ["checkpoint 1 human return", "checkpoint 1 returned end"])
        self.assertEqual(len(windows), len(set(windows)))
        self.assertTrue(all(f"checkpoint {tick}" in windows for tick in range(360, 372)))
        for cycle in range(2):
            points = [s["args"]["frame"]["right"]["matrix"][3::4] for s in steps
                      if s["name"].startswith(f"{cycle} ") and s["name"].endswith(" move")]
            self.assertEqual(len(points), 5)
            self.assertNotEqual(points[0], points[1])
            self.assertEqual(points, points[:2] * 2 + points[:1])
        self.assertFalse(any(s["args"].get("script") == "HiggsVR" for s in steps))

    def test_grip_has_negative_controls(self):
        steps = scenario("npc")["steps"]
        self.assertFalse(any(s["args"].get("extension") == "autotest.cbpc" for s in steps))
        self.assertEqual([s["name"] for s in steps if s["name"].endswith(" move")
                          and s["args"]["frame"]["right"]["controller"]["pressed"] & 4],
                         ["4 move", "5 move", "6 move"])
        self.assertEqual(sum(s["args"].get("function") == "GetGrabbedObject" for s in steps), 9)
