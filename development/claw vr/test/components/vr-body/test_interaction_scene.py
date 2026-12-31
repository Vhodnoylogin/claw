import unittest
from interaction_scene import scenario
from interaction_report import player_windows
from probe_windows import callback_batches


class PlayerWindowTests(unittest.TestCase):
    def setUp(self):
        self.game = dict(pid=123, birth=456)
        self.samples = []
        for label in ["0 arm", "0 hold 0", "checkpoint 0 human return", "checkpoint 0 returned end",
                      "checkpoint 1 wolf", "1 hold 0", "checkpoint 1 human return", "checkpoint 1 returned end"]:
            index = len(self.samples)
            start = (1 + index // 2 * 2) * 10**9
            cb = dict(status="armed" if index % 2 == 0 else "no_matching_events", count=0,
                      dropped=0, sequence=0, events=[], moduleLoaded=True, sinkReady=True, unattributed=0,
                      contentionDropsSinceLoad=0, windowStartNs=start, windowEndNs=start + index % 2 * 10**9)
            data = dict(process=dict(pid=123, createdFileTime100ns=456, identityAvailable=True),
                        actor=dict(form=20, runtimeHandle=42, cell=3), producerFrame=100 + index,
                        sample=dict(lifecycleEpoch=7), lifecycleEpoch=7, cbpc=cb)
            self.samples.append((label, dict(targetFormId=20), data))

    def test_rearm_only_at_form_boundary(self):
        self.assertEqual(list(map(len, player_windows(self.samples, self.game))), [2] * 4)
        self.samples[1][2]["cbpc"].update(status="armed", windowStartNs=2 * 10**9)
        with self.assertRaises(ValueError):
            list(callback_batches(player_windows(self.samples, self.game)[0]))

    def test_reject_foreign_actor_or_reused_pid(self):
        self.samples[4][2]["actor"]["runtimeHandle"] += 1
        with self.assertRaises(ValueError):
            player_windows(self.samples, self.game)
        self.samples[4][2]["actor"]["runtimeHandle"] -= 1
        self.samples[4][2]["process"]["createdFileTime100ns"] += 1
        with self.assertRaises(ValueError):
            player_windows(self.samples, self.game)

    def test_reject_missing_arm_or_incomplete_human_control(self):
        for missing in [2, 4, 7]:
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                player_windows(self.samples[:missing] + self.samples[missing + 1:], self.game)

    def test_reject_residual_wolf_contact(self):
        cb = self.samples[-1][2]["cbpc"]
        event = dict(observedNs=cb["windowEndNs"], senderForm=20, sequence=1, stringArg="CLAWContactChestReceiver")
        cb.update(status="observed", events=[event], count=1, sequence=1)
        with self.assertRaises(ValueError):
            player_windows(self.samples, self.game)


class InteractionSceneTests(unittest.TestCase):
    def test_two_cycles_one_observer(self):
        steps = scenario("reactivate")["steps"]
        windows = [s["name"] for s in steps if s["args"].get("extension") == "autotest.cbpc"]
        self.assertEqual([s for s in windows if not s.startswith("checkpoint ")], ["0 arm"] + [
            f"{cycle} hold {i}" for cycle in range(2) for i in range(5)])
        poses = [s for s in windows if " pose " in s]
        self.assertEqual(poses, [f"checkpoint {cycle} pose {i} {j}" for cycle in (0, 1)
                                 for i in range(5) for j in (6, 12)])
        self.assertEqual([s for s in windows if s not in poses][6:10], [
                                         "checkpoint 0 advance-only-disposable-wolf-expiry",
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
