"""Check the actual release XML generator and both fixed-profile projections."""
import json
from pathlib import Path
from runpy import run_path
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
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
        self.assertEqual(self.info.findtext("Version"), "0.5.0-rc3")
        self.assertIn("0.14.0-rc3", self.info.findtext("Description"))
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

    def test_static_resources_exclude_only_the_replaced_dll(self):
        from unittest.mock import patch
        import json
        from hashlib import sha256

        paths = {vr.NATIVE: "old", "CLAW.esp": "esp", "Scripts/Example.pex": "pex"}
        data = {"old": {"sha256": "A"}, "esp": {"sha256": "B"}, "pex": {"sha256": "C"}}
        expected = sha256(json.dumps({"CLAW.esp": "B", "Scripts/Example.pex": "C"},
                                     sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        with patch.object(rc, "STATIC_SELECTION", expected):
            self.assertEqual(rc.static_selection(paths, data), expected)
            data["old"]["sha256"] = "D"
            self.assertEqual(rc.static_selection(paths, data), expected)
            for changed in (paths | {"Extra.txt": "pex"}, paths | {"CLAW.esp": "pex"}):
                with self.assertRaisesRegex(ValueError, "static SE resources"):
                    rc.static_selection(changed, data)

    def test_public_skyrim_script_keeps_compiled_body(self):
        header = bytes.fromhex("fa57c0de03020001") + bytes(range(8))
        body = b"\x00\x02\x00\x01a\x00\x01b"
        strings = (b"D:\\Temp\\CLAW.psc", b"user", b"machine")
        raw = header + b"".join(len(v).to_bytes(2, "big") + v for v in strings) + body
        with TemporaryDirectory() as folder:
            path = Path(folder) / "CLAW.pex"
            path.write_bytes(raw)
            rc.pack.public_script(path)
            self.assertEqual(path.read_bytes(), header + b"\x00\x08CLAW.psc" + bytes(4) + body)
            for wrong in (b"other", raw[:17], raw[:-len(body)], raw.replace(b"CLAW.psc", b"Test.psc")):
                path.write_bytes(wrong)
                with self.assertRaises(ValueError):
                    rc.pack.public_script(path)
                self.assertEqual(path.read_bytes(), wrong)

    def test_runtime_overlay_selects_one_vr_dll_and_one_player_alias(self):
        shared = {p: f"shared/{p}" for p in (*rc.PINS, vr.NOTICE, vr.NATIVE)}
        aliases = {sex: shared[vr.resource_paths(sex, 1)] for sex in vr.SEXES}
        for sex in vr.SEXES:
            shared[vr.resource_paths(sex, 0)] = aliases[sex]
        with self.assertRaisesRegex(ValueError, "reviewed fixed profile"):
            vr.fixed_profile_xml(shared, aliases)
        files = vr.fixed_profile_xml(shared, aliases, candidate=True)
        config, info = (ET.fromstring(files[name]) for name in (rc.CONFIG, rc.INFO))
        runtime = "b" * 64
        members = {**self.members, shared[vr.NATIVE]: {"sha256": runtime}}
        self.assertEqual(info.findtext("Version"), "0.15.0-dev.1")
        self.assertIn("CLAW 0.14.0.", info.findtext("Description"))
        self.assertNotIn(b"-rc3", b"".join(files.values()))
        profiles = rc.project(config, info, members, runtime_sha=runtime)
        newer = "0.15.0-dev.1"
        with self.assertRaisesRegex(ValueError, "core version"):
            rc.project(config, info, members, runtime_sha=runtime, core_version=newer)
        paired = vr.fixed_profile_xml(shared, aliases, candidate=True, core_version=newer)
        second, metadata = (ET.fromstring(paired[name]) for name in (rc.CONFIG, rc.INFO))
        self.assertEqual(metadata.findtext("Version"), "0.15.0-dev.3")
        with self.assertRaisesRegex(ValueError, "reviewed body"):
            rc.project(second, metadata, members, runtime_sha=runtime, core_version=newer)
        female = vr.resource_paths('female', 1)
        current = {**members, shared[female]: {"sha256": rc.resource_pins(newer)[female]}}
        updated = rc.project(second, metadata, current, runtime_sha=runtime, core_version=newer)
        for version in ("0.15.0-rc1", "0.15.0"):
            pair = vr.fixed_profile_xml(shared, aliases, candidate=True, core_version=version)
            installer, details = (ET.fromstring(pair[name]) for name in (rc.CONFIG, rc.INFO))
            self.assertEqual(details.findtext("Version"), version)
            self.assertIn("paws", details.findtext("Description"))
            self.assertEqual(rc.project(installer, details, current, runtime_sha=runtime, core_version=version), updated)
            with self.assertRaisesRegex(ValueError, "reviewed body"):
                rc.project(installer, details, members, runtime_sha=runtime, core_version=version)
            with self.assertRaisesRegex(ValueError, "core version"):
                rc.project(installer, details, current, runtime_sha=runtime, core_version=newer)
        for sex in vr.SEXES:
            changed = {p for p in profiles[sex] if profiles[sex][p] != updated[sex][p]}
            expected = {female, vr.resource_paths('female', 0)}
            if sex == 'female':
                expected.add(vr.LEGACY_ALIAS)
            self.assertEqual(changed, expected)
        with self.assertRaisesRegex(ValueError, "reviewed body"):
            rc.project(config, info, current, runtime_sha=runtime)
        with self.assertRaisesRegex(ValueError, "installation instructions"):
            rc.project(config, metadata, current, runtime_sha=runtime, core_version=newer)
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            vr.fixed_profile_xml(shared, aliases, candidate=True, core_version="0.14.5")
        for sex in vr.SEXES:
            self.assertEqual(len(profiles[sex]), 10)
            self.assertEqual(profiles[sex][vr.NATIVE], runtime)
            self.assertEqual(profiles[sex][vr.LEGACY_ALIAS], rc.PINS[vr.resource_paths(sex, 1)])
        for bad in (None, "a" * 64):
            with self.subTest(pin=bad), self.assertRaises(ValueError):
                rc.project(config, info, members, runtime_sha=bad)
        with self.assertRaises(ValueError):
            rc.project(config, info, self.members, runtime_sha=runtime)
        config.find(".//plugin/typeDescriptor/type").set("name", "Recommended")
        with self.assertRaisesRegex(ValueError, "player choice"):
            rc.project(config, info, members, runtime_sha=runtime)

    def test_only_vr_dll_matches_the_overlay_even_with_identical_player_pins(self):
        fixture = run_path(str(Path(__file__).with_name("test_distribution_package.py")))["current_dll"]
        pins = b"\0".join(pin.encode() for pin in rc.resource_pins(vr.MOTION_CORE).values())
        with TemporaryDirectory() as folder:
            dll = Path(folder) / "CLAWDistribution.dll"
            dll.write_bytes(fixture(edition=2) + pins)
            self.assertEqual(rc.runtime_metadata(dll, vr.MOTION_CORE)["clawEdition"], "VR")
            for change in (dict(edition=1), dict(edition=3), dict(edition=None), dict(flags=0),
                           dict(version=0x010400F0), dict(plugin=14 << 16), dict(name="Other")):
                dll.write_bytes(fixture(**({"edition": 2} | change)) + pins)
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, "Expected"):
                    rc.runtime_metadata(dll, vr.MOTION_CORE)

    def test_vr_body_and_contacts_are_not_interchangeable(self):
        fixture = run_path(str(Path(__file__).with_name("test_distribution_package.py")))["current_dll"]
        pins = b"\0".join(pin.encode() for pin in rc.resource_pins(vr.MOTION_CORE).values())
        common = (fixture(edition=2) + pins + b"\0GetContactNodes\0BeginContactTransfer\0"
                  b"AdvanceContacts\0ContactRigAbsent\0BeginLoadedPlayerWorld\0")
        layout = "CLAW.VR." + "a" * 64
        other = "CLAW.VR." + "b" * 64
        calls = (b"AttachColliderSphere", b"AttachColliderCapsule", b"DetachCollider")
        adapter = b"\0".join((*calls, layout.encode()))
        with TemporaryDirectory() as folder:
            dll = Path(folder) / "CLAWDistribution.dll"
            dll.write_bytes(common)
            self.assertEqual(rc.runtime_metadata(dll, vr.MOTION_CORE)["clawEdition"], "VR")
            with self.assertRaisesRegex(ValueError, "contact build"):
                rc.runtime_metadata(dll, vr.MOTION_CORE, contact_layout=layout)
            for part in (layout.encode(), *calls, adapter):
                dll.write_bytes(common + part)
                with self.subTest(part=part), self.assertRaisesRegex(ValueError, "VR Body"):
                    rc.runtime_metadata(dll, vr.MOTION_CORE)
            dll.write_bytes(common + adapter)
            self.assertEqual(rc.runtime_metadata(dll, vr.MOTION_CORE, contact_layout=layout)["clawEdition"], "VR")
            with self.assertRaisesRegex(ValueError, "contact build"):
                rc.runtime_metadata(dll, vr.MOTION_CORE, contact_layout=other)
            for bad in (adapter + b"\0" + other.encode(), *(adapter.replace(call, b"") for call in calls)):
                dll.write_bytes(common + bad)
                with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "contact build"):
                    rc.runtime_metadata(dll, vr.MOTION_CORE, contact_layout=layout)

    def test_player_mesh_pins_agree_across_installation_runtime_and_contacts(self):
        recipe = json.loads((vr.ROOT.parent / "claw vr/resources/contact-support.json").read_bytes())
        values = []
        for sex in vr.SEXES:
            profile = recipe["profiles"]["player-" + sex]
            values.extend((profile["nif"].encode(), profile["tri"].encode()))
        current = b"\0".join(values)
        rc.check_player_assets(current, vr.MOTION_CORE)
        for pin in values:
            with self.subTest(pin=pin), self.assertRaisesRegex(ValueError, "does not recognize"):
                rc.check_player_assets(current.replace(pin, b""), vr.MOTION_CORE)
        previous = b"\0".join(pin.encode() for pin in rc.PINS.values())
        rc.check_player_assets(previous, vr.STATIC_CORE)
        for binary, core in ((previous, vr.MOTION_CORE), (current, vr.STATIC_CORE)):
            with self.assertRaisesRegex(ValueError, "does not recognize"):
                rc.check_player_assets(binary, core)

    def test_legacy_body_cannot_be_presented_as_a_vr_native_build(self):
        with self.assertRaisesRegex(ValueError, "version"):
            rc.project(self.config, self.info, self.members, runtime_sha="0" * 64)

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
