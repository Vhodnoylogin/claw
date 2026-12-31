import copy
import unittest

from compatibility_016 import MANAGERS, appearance_case, scenario
from qualification_016 import inspect_products, observation, providers
from source_016 import assignment, readiness, wild_case, wild_after_load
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

    def test_split_proof_requires_the_same_second_pass_and_coverage(self):
        rows = [dict(x, real=x.get("real"), origins=[], archive=None) for x in self.rows]

        def reply(files):
            return dict(files=files, count=len(files), profile="test", snapshot={"generation": 1}, complete=True)

        split = dict(schemaVersion=3, byteLimitedObservation=dict(reply(rows), complete=False),
                     batches=[dict(observation=reply(group), recheck=copy.deepcopy(reply(group)))
                              for group in (rows[:2], rows[2:])])
        self.assertEqual(observation(split)["files"], rows)
        altered = copy.deepcopy(split)
        altered["batches"][0]["recheck"]["files"][0]["real"] = "Z:/other"
        with self.assertRaises(ValueError):
            observation(altered)
        split["batches"].reverse()
        with self.assertRaises(ValueError):
            observation(split)

    def test_every_installed_member_must_win_in_priority_order(self):
        core, vr = "Core", "VR"
        dll, esp = "SKSE/Plugins/CLAWDistribution.dll", "CLAW - VR Body.esp"
        base, extra = {"CLAW.esp": "A", dll: "B"}, {esp: "C", dll: "D"}
        installed = {core: base, vr: extra}
        archives = {key: dict(edition=key, members={p: dict(sha256=v) for p, v in paths.items()})
                    for key, paths in installed.items()}
        files = [dict(winner=vr if p in extra else core, status="verified", path=p, sha256=v)
                 for p, v in (base | extra).items()]
        self.assertEqual(len(inspect_products(files, archives, installed, [vr, core])), 3)
        for rows, mods in [(files[:-1], [vr, core]), (files, [core, vr])]:
            with self.assertRaises(ValueError):
                inspect_products(rows, archives, installed, mods)


class OverhaulTests(unittest.TestCase):
    def test_moonlight_switch_changes_only_the_disposable_setting(self):
        for disabled in (False, True):
            items = {x["name"]: x for x in appearance_case("se", disabled)["steps"]}
            self.assertEqual("disable MT appearance" in items, disabled)
            if disabled:
                setting = items["disable MT appearance"]["args"]
                self.assertEqual(setting["self"]["form"], "0x0D02E197")
                self.assertEqual(setting["function"], "SetValue")
                self.assertEqual(setting["args"], [0.])
            self.assertEqual(items["appearance during"]["args"]["function"], "GetValue")
            self.assertEqual(items["stock MT skin worn"]["args"]["function"], "IsEquipped")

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
    def test_post_load_waiting_for_provider_is_not_an_assignment(self):
        reads = {"load_game": {"lifecycle": dict(worldReady=True, pidChanged=False, generationChanged=True)},
                 "ordinary actor": {"returned": dict(formType="62", formId="0xFF000ABC")},
                 "base form": {"returned": dict(formId="0x00013BAB")},
                 "post-load CLAWOBodySourceHostQuest running": {"returned": True}}
        for key, result in zip(("initial", "reload", *(f"ordinary {i}" for i in range(4))),
                               (1, 2, 4, 4, 4, 4), strict=True):
            reads[key + " GetOBodySourceStatus"] = {"returned": result}
        self.assertFalse(readiness(reads)["wildAssignmentObserved"])
        reads["ordinary 3 GetOBodySourceStatus"]["returned"] = 2
        with self.assertRaises(ValueError):
            readiness(reads)

    def test_wild_actor_has_no_manual_assignment(self):
        steps = wild_after_load()["steps"]
        self.assertFalse(any(step["args"].get("function") in (
            "AssignPreset", "Refresh", "GenActor", "Enable", "ApplyPresetByName", "EnableOBodySourcePopulation")
            for step in steps))
        reads = [step for step in steps if step["args"].get("script") == "OBodyNative"]
        self.assertEqual(len(reads), 22)
        self.assertTrue(all(step["args"]["function"] == "GetPresetAssignedToActor" for step in reads))
        self.assertEqual(sum(s["name"].endswith(" wolf") for s in wild_case()["steps"]), 7)

    def test_ready_provider_cannot_stand_in_for_a_wild_preset(self):
        rows = {"wolf race": {"formId": "0x000CDD84"}, "wolf 3D": True, "loaded assignment": "",
                "actual yaw": 148., "actual pitch": 0., "wolf identity": {"formId": "0x0E000901"},
                "empty reticle": None, "empty reticle again": None, "loaded generation": 2}
        for i in range(7):
            for key, value in dict(wolf="", enabled=4, status=2, family="CLAW.HIMBO.5.8.Geometry1",
                                   error="", torso=.125, applied=.125).items():
                rows[f"{i} {key}"] = value
        values = {k: dict(returned=v) for k, v in rows.items()}
        with self.assertRaises(ValueError):
            assignment(values)
        for i in range(1, 7):
            values[f"{i} wolf"]["returned"] = "Neutral"
        self.assertEqual(assignment(values)["preset"], "Neutral")
        values["6 applied"]["returned"] = .5
        with self.assertRaises(ValueError):
            assignment(values)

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
