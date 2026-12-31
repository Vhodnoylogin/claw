import copy
import unittest

from compatibility_016 import MANAGERS, scenario
from qualification_016 import providers
from source_016 import wild_case
from training_016 import compare, scenario as exercise


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.pins = [
            dict(path=s, real="D:/test/" + s, sha256="f" * 64)
            for s in ["CLAW.esp", "SKSE/Plugins/CLAWDistribution.dll"]
        ] + [dict(path=s, absent=True) for s in ["CLAW - Physics.esp", "CLAW - OBody Integration.esp"]]
        self.rows = [dict(item, status="not-found" if item.get("absent") else "verified",
                          winner=None if item.get("absent") else "CLAW") for item in self.pins]
        self.snap = dict(entries=copy.deepcopy(self.pins), observation=dict(
            files=self.rows, complete=True, count=len(self.rows)))

    def test_path_case_and_separators(self):
        self.rows[1].update(path="skse\\plugins\\CLAWDistribution.dll",
                            real="d:\\test\\skse\\plugins\\CLAWDistribution.dll")
        self.assertEqual(len(providers(self.snap, self.pins)), 4)

    def test_reject_duplicate_missing_or_shadowed_payload(self):
        for index, change in [
                (0, dict(path="claw - physics.esp")), (0, dict(status="not-found")),
                (0, dict(real="D:/unrelated/CLAW.esp")), (1, dict(sha256="0" * 64)),
                (2, dict(status="verified", winner="Legacy")),
                (3, dict(status="unknown"))]:
            with self.subTest(index=index, change=change), self.assertRaises(ValueError):
                snap = copy.deepcopy(self.snap)
                snap["observation"]["files"][index].update(change)
                providers(snap, self.pins)

    def test_plan_cannot_elide_explicit_pin(self):
        extra = dict(path="unexpected.esp", absent=True)
        with self.assertRaises(ValueError):
            providers(self.snap, self.pins + [extra])


class OverhaulTests(unittest.TestCase):
    def test_observe_one_manager_without_mutating_the_original(self):
        base = dict(name="control", steps=[dict(name="cast-vanilla-beast-form-once"),
                                          dict(name="active-vanilla-werewolf-timer")])
        for key, (plugin, local, quest) in MANAGERS.items():
            for edition in ("se", "vr"):
                steps = scenario(base, edition, key)["steps"]
                self.assertEqual(steps[0]["args"]["args"], [local, plugin])
                self.assertEqual(steps[0]["assert"][1]["equals"], quest)
                self.assertEqual(steps[0]["assert"][2]["equals"], steps[1]["args"]["self"]["form"])
                self.assertEqual(len(base["steps"]), 2)
                self.assertTrue(all(step["args"]["function"].startswith(("Get", "Is"))
                                    for step in steps if step.get("tool") == "papyrus"))
                dialogs = [step for step in steps if step.get("tool") == "menu"]
                if key == "gr":
                    self.assertEqual([step["args"]["action"] for step in dialogs],
                                     ["list", "describe", "describe", "accept", "list"])
                    self.assertEqual(dialogs[1]["assert"], dialogs[2]["assert"])
                    self.assertEqual(dialogs[3]["args"]["index"], 0)
                    self.assertIn(dict(path="buttons.0", equals="Werewolf"), dialogs[2]["assert"])
                else:
                    self.assertFalse(dialogs)


class MorphInputTests(unittest.TestCase):
    def test_wild_actor_has_no_manual_assignment(self):
        steps = wild_case()["steps"]
        self.assertFalse(any(step["args"].get("function") in (
            "AssignPreset", "Refresh", "GenActor", "Enable", "ApplyPresetByName", "EnableOBodySourcePopulation")
            for step in steps))
        reads = [step for step in steps if step["args"].get("script") == "OBodyNative"]
        self.assertEqual(len(reads), 21)
        self.assertTrue(all(step["args"]["function"] == "GetPresetAssignedToActor" for step in reads))

    def test_exercise_uses_stock_inputs(self):
        steps = exercise("se")["steps"]
        self.assertFalse(any(s["args"].get("function") in ("SetBodyMorph", "Refresh", "ConfigureMorphFamily")
                             for s in steps))
        self.assertEqual([s["args"]["args"] for s in steps if s["args"].get("function") == "SubmitActivity"],
                         [["swim", 175.], ["swim", 425.]])
        checkpoints = [s["args"]["request"] for s in steps if s["args"].get("operation") == "input.perform"]
        self.assertEqual([s["action"] for s in checkpoints], ["save_game", "load_game"])
        self.assertTrue(all(s["scope"] == "owned-disposable-profile" for s in checkpoints))

    def test_reject_stale_prior_gain_and_failed_clear(self):
        data = {}
        for label, value in (("before", 0.), ("trained 1", .01), ("trained 2", .04), ("rollback", 0.)):
            data[label + " source"] = {"morph": {"value": value}}
            data[label + " secondary"] = {"returned": 0.}
            data[label + " family"] = {"returned": "CLAW.CBBE.2.0.3.Geometry1"}
        for label, source in (("active", .04), ("neutral", 0.)):
            data[label + " family"] = data["before family"]
            data[label + " race"] = {"returned": {"formId": "0x000CDD84"}}
            data[label + " link"] = data[label + " end"] = {"returned": 2}
            for key, gain in (("Biceps", .22513025), ("Triceps", .232760481)):
                data[label + " " + key] = {"returned": source * gain}
                data[label + " read " + key] = {"returned": source * gain}
        self.assertEqual(compare(data)["humanArm"], [0., .01, .04, 0.])
        for field in ("active Biceps", "neutral read Triceps"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                compare({**data, field: {"returned": .01 * .22513025}})
