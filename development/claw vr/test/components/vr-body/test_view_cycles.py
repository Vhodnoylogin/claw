import unittest
from view_cycles import scenario


class ViewCycles(unittest.TestCase):
    def test_second_cast_follows_end_of_first_timer(self):
        rows = scenario("repeat")["steps"]
        steps = {row["name"]: i for i, row in enumerate(rows)}
        self.assertEqual(len(steps), len(rows))
        self.assertLess(steps["0 timer ended"], steps["1 cast-vanilla-beast-form-once"])
        for n in ("0", "1"):
            timer = rows[steps[n + " timer ended"]]
            self.assertEqual(timer["args"]["function"], "IsRunning")
            self.assertIs(timer["assert"][-1]["equals"], False)
        self.assertLess(rows[steps["0 wolf settled"]]["assert"][-1]["min"],
                        rows[steps["1 wolf settled"]]["assert"][-1]["min"])

    def test_reload_keeps_checkpoint_in_same_attempt(self):
        for mode in ("human", "wolf"):
            rows = scenario(mode)["steps"]
            actions = [r["args"]["request"] for r in rows if r["tool"] == "platform"]
            self.assertEqual([r["action"] for r in actions], ["save_game", "load_game"])
            self.assertEqual({r["scope"] for r in actions}, {"owned-disposable-profile"})
            self.assertEqual(len({r["saveTag"] for r in actions}), 1)
            before = [r["args"] for r in rows if r["name"].startswith("before ")]
            after = [r["args"] for r in rows if r["name"].startswith("after ")]
            self.assertTrue(before)
            self.assertEqual(before, after)
