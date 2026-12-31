"""File projection and diagnostic controls. These tests do not launch Skyrim."""
import json
import unittest
from xml.etree import ElementTree as ET

from ostim_files_016 import destinations, REPORT
import ostim_016 as diagnostic


class FileChecks(unittest.TestCase):
    def test_union_includes_renames_and_preserves_subfolders(self):
        xml = ET.fromstring(r"""<config>
        <file source="Male/Body.nif" destination="Meshes\Player.nif"/>
        <file source="Female/Body.nif" destination="Meshes/PLAYER.NIF"/>
        <folder source="Base" destination=""/>
        <folder source="Physics" destination="SKSE/Plugins"/>
        </config>""")
        paths = destinations(xml, {"male/body.nif", "female/body.nif", "base/claw.esp",
                                  "physics/contacts/example.ini", "baseother/extra.txt"})
        self.assertEqual(paths, {"meshes/player.nif", "claw.esp", "skse/plugins/contacts/example.ini"})

    def test_incomplete_input_is_not_a_clean_result(self):
        for tag in ("file", "folder"):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                destinations(ET.fromstring(f'<{tag} source="a" destination="x"/>'), {"b"})

    def test_report_distinguishes_files_from_runtime(self):
        files = json.loads((REPORT / "ostim-files-016.json").read_bytes())
        start = json.loads((REPORT / "ostim-startup-016.json").read_bytes())
        self.assertEqual(start["result"], "failed")
        self.assertTrue(start["restored"] and start["queueClosed"])
        self.assertEqual(start["observed"]["formId"], diagnostic.MANAGER)
        for label in ("0.15.0", "0.16.0-rc1", "0.16.0-rc2"):
            self.assertEqual(files[label]["sharedPaths"], [])
            self.assertEqual(files[label]["sharedRecords"], [])
            self.assertEqual(sorted(files[label]["positionMorphCounts"].values()), [31, 31, 32, 32])
            self.assertEqual(sum(bool(m["hiddenDetail"]) for m in files[label]["models"].values()),
                             3 if label == "0.15.0" else 4)
        inputs = {x["sha256"] for x in start["inputs"].values() if "sha256" in x}
        self.assertTrue(set(files["0.16.0-rc1"]["archives"].values()) <= inputs)
        self.assertIn(files["ostim"]["7.5.2a"], inputs)
        self.assertIn(files["ostim"]["vr7.5.2a-2"], inputs)

    def test_optional_probe_verifies_light_slot_before_each_query(self):
        for sex in ("male", "female"):
            steps = diagnostic.scenario(sex)["steps"]
            for phase in diagnostic.STAGES:
                pos, = [i for i, step in enumerate(steps) if step["name"] == phase + " framework"]
                self.assertEqual(steps[pos]["args"]["args"], [0x801, "OStim.esp"])
                guards = {a["path"]: a["equals"] for a in steps[pos]["assert"]}
                self.assertEqual(guards["returned.formId"], diagnostic.MANAGER)
                self.assertEqual(guards["returned.editorId"], "OSexIntegrationMainQuest")
                self.assertEqual(steps[pos + 1]["args"]["self"]["form"], diagnostic.MANAGER)

    def test_activity_or_wrong_identity_does_not_pass(self):
        data = {"framework": {"formId": diagnostic.MANAGER, "editorId": "OSexIntegrationMainQuest",
                              "scriptType": "OSexIntegrationMain"},
                "quest": True, "DLL": diagnostic.OSTIM_VERSION, "API": diagnostic.OSTIM_VERSION,
                "threads": 0, "AA count": 0, "AA crc": diagnostic.FNIS_CRC - 2**32}
        values = {f"{phase} {k}": {"returned": v} for phase in diagnostic.STAGES for k, v in data.items()}
        self.assertEqual(diagnostic.validate(values)["idle"], list(diagnostic.STAGES))
        for key, value in [("human quest", False), ("beast threads", 1), ("returned API", 0),
                           ("beast framework", dict(data["framework"], formId="0xFE001801"))]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                diagnostic.validate({**values, key: {"returned": value}})
