"""Check the actual release XML generator and both fixed-profile projections."""
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "src/main/components/vr-body"))
import package_vr as rc
import vr_dispatch as vr


class FixedProfileCandidate(unittest.TestCase):
    def setUp(self):
        shared = {p: f"shared/{p}" for p in (*rc.PINS, vr.NOTICE)}
        aliases = {sex: shared[vr.resource_paths(sex, 1)] for sex in vr.SEXES}
        for sex in vr.SEXES:
            shared[vr.resource_paths(sex, 0)] = aliases[sex]
        self.files = vr.fixed_profile_xml(shared, aliases, candidate=True)
        self.config = ET.fromstring(self.files[rc.CONFIG])
        self.info = ET.fromstring(self.files[rc.INFO])
        self.members = {shared[name]: {"sha256": digest} for name, digest in rc.PINS.items()}
        self.members.update({p: {"sha256": "0" * 64} for p in (*self.files, shared[vr.NOTICE])})

    def test_both_profiles_share_every_destination_except_player_mesh(self):
        profiles = rc.project(self.config, self.info, self.members)
        self.assertEqual(self.info.findtext("Name"), "CLAW - VR Werewolf Body")
        self.assertEqual(self.info.findtext("Version"), "0.5.0-rc1")
        self.assertIn("0.14.0-rc1", self.info.findtext("Description"))
        self.assertNotRegex(b"".join(self.files.values()).lower(), b"diagnostic|preview|-dev|experimental")
        for sex, layout in profiles.items():
            self.assertEqual(len(layout), 9)
            self.assertEqual(layout[vr.LEGACY_ALIAS], layout[vr.resource_paths(sex, 1)])
            self.assertEqual(layout[vr.LEGACY_ALIAS], layout[vr.resource_paths(sex, 0)])
        self.assertEqual({p for p in profiles["male"] if profiles["male"][p] != profiles["female"][p]},
                         {vr.LEGACY_ALIAS})

    def test_no_unreviewed_profiles(self):
        with self.assertRaisesRegex(ValueError, "only the static"):
            vr.fixed_profile_xml({}, {}, {}, candidate=True)
        with self.assertRaisesRegex(ValueError, "only the static"):
            vr.fixed_profile_xml({}, {}, chest_preview=True, candidate=True)

    def test_each_dependency_is_mandatory(self):
        for name in ("RaceMenu.esp", "vrik.esp", "CLAW.esp"):
            with self.subTest(name=name):
                config = ET.fromstring(self.files[rc.CONFIG])
                config.find(f"moduleDependencies/fileDependency[@file='{name}']").set("state", "Inactive")
                with self.assertRaisesRegex(ValueError, "requirements"):
                    rc.project(config, self.info, self.members)

    def test_reject_wrong_alias_and_unrelated_member(self):
        with self.assertRaisesRegex(ValueError, "members"):
            rc.project(self.config, self.info, {**self.members, "shared/test.esp": {}})
        self.config.find(".//plugin/files/file").set("source", "shared/" + vr.resource_paths("female", 1))
        with self.assertRaisesRegex(ValueError, "misrouted"):
            rc.project(self.config, self.info, self.members)

    def test_reject_runtime_drift_in_all_five_blobs(self):
        for name in rc.PINS:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "reviewed body"):
                rc.project(self.config, self.info, {**self.members, "shared/" + name: {"sha256": "0" * 64}})

    def test_reject_bad_inheritance(self):
        self.config.find("requiredInstallFiles/file").set("destination", "Meshes/Actors/WerewolfBeast/skeleton.nif")
        with self.assertRaisesRegex(ValueError, "misrouted"):
            rc.project(self.config, self.info, self.members)
