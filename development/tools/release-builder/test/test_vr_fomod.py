"""Exercise the single-archive VR installer without copyrighted game inputs."""
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import package_vr_fomod as release
from package_vr_fomod import RECIPE, VERSION, vr


class PhysicsInstaller(unittest.TestCase):
    def setUp(self):
        xml = release.installer()
        self.root = ET.fromstring(xml[release.CONFIG])
        self.info = ET.fromstring(xml[release.INFO])
        self.members = {k: {"sha256": "0" * 64} for k in
                        (*xml, "shared/" + vr.NOTICE, "contacts/" + release.CONTACT_DOC)}
        self.members.update({"shared/" + k: {"sha256": v} for k, v in release.resource_pins(VERSION).items()})
        self.members["standard/" + vr.NATIVE] = {"sha256": RECIPE["bodyDllSha256"]}
        self.members.update({"contacts/" + k: {"sha256": v} for k, v in RECIPE["contacts"].items()})

    def project(self):
        return release.project(self.root, self.members)

    def test_exclusive_physics_and_independent_sex(self):
        self.assertEqual(self.info.findtext("Version"), "0.15.0")
        self.assertEqual(self.info.findtext("Name"), self.root.findtext("moduleName"))
        profiles = self.project()
        self.assertEqual(len(profiles), 4)
        for sex in vr.SEXES:
            body, cbpc = profiles[sex + "-standard"], profiles[sex + "-cbpc"]
            self.assertEqual((len(body), len(cbpc)), (10, 22))
            self.assertEqual(body[vr.LEGACY_ALIAS], body[vr.resource_paths(sex, 1)])
            self.assertEqual(set(body) & set(RECIPE["contacts"]), {vr.NATIVE})
            self.assertEqual({k for k in body if body[k] != cbpc[k]}, {vr.NATIVE})
            self.assertIn("CLAW - Physics.esp", cbpc)
            self.assertNotIn("SKSE/Plugins/cbp.dll", cbpc)
        for mode in ("standard", "cbpc"):
            male, female = (profiles[sex + "-" + mode] for sex in vr.SEXES)
            self.assertEqual({k for k in male if male[k] != female[k]}, {vr.LEGACY_ALIAS})

    def test_no_competing_runtime(self):
        ET.SubElement(self.root.find("requiredInstallFiles"), "file", source="standard/" + vr.NATIVE,
                      destination=vr.NATIVE, priority="1")
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.project()

    def test_no_mixed_or_unverified_skeleton(self):
        self.members["contacts/Meshes/Actors/WerewolfBeast/Character Assets/skeleton.nif"]["sha256"] = "1" * 64
        with self.assertRaisesRegex(ValueError, "Wrong files"):
            self.project()

    def test_missing_physics_choice(self):
        self.root.findall(".//group")[1].set("type", "SelectAny")
        with self.assertRaisesRegex(ValueError, "Require both"):
            self.project()

    def test_unmapped_payload(self):
        self.members["shared/SKSE/Plugins/cbp.dll"] = {"sha256": "0" * 64}
        with self.assertRaisesRegex(ValueError, "Unreferenced"):
            self.project()

    def test_wrong_runtime_route(self):
        self.root.findall(".//group")[1].find("plugins/plugin/files/file").set("source", "contacts/" + vr.NATIVE)
        with self.assertRaisesRegex(ValueError, "Wrong files"):
            self.project()
