"""Portable checks for VR CDD87 derivation and archive projection."""
import hashlib
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT/"src/components/vr-body"), str(ROOT.parent/"claw/src/python/vr")]
import vr_dispatch as dispatch


def nif_fixture(tri_path, extra=b"BODYTRI", collision=None, shape_refs=(2,), name=b"body"):
    strings = [name, b"BODYTRI", dispatch.FSMP_HOOK, tri_path]
    blocks = [("NiNode", struct.pack("<III", 0, 0, 1)),
              ("BSTriShape", struct.pack(f"<{2 + len(shape_refs)}I", 0, len(shape_refs), *shape_refs)),
              ("NiStringExtraData", struct.pack("<II", strings.index(extra), 3))]
    if collision:
        blocks.append((collision, b""))
    def string(value):
        return struct.pack("<I", len(value)) + value
    return (b"Gamebryo File Format, Version 20.2.0.7\n" +
            struct.pack("<IBIII3BH", 0x14020007, 1, 12, len(blocks), 100, 0, 0, 0, len(blocks)) +
            b"".join(string(kind.encode("ascii")) for kind, _ in blocks) +
            b"".join(struct.pack("<H", i) for i in range(len(blocks))) +
            b"".join(struct.pack("<I", len(data)) for _, data in blocks) +
            struct.pack("<II", len(strings), max(map(len, strings))) +
            b"".join(map(string, strings)) + struct.pack("<I", 0) +
            b"".join(data for _, data in blocks) + struct.pack("<II", 1, 0))


class DispatchControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (dispatch.BASE/"ArmorAddons"/dispatch.ARMATURE).read_text(encoding="utf-8-sig")
        cls.header = (dispatch.BASE/"RecordData.yaml").read_text(encoding="utf-8-sig")

    def test_male_only_override_retains_world_and_female_weight(self):
        result = dispatch.armor_source(self.source, {"male"})
        self.assertIn("WeightSliderEnabled:\n  Male: False\n  Female: True\n",result)
        unchanged = lambda text: text.split("WorldModel:\n")[1].split("FirstPersonModel:\n")[0]
        self.assertEqual(unchanged(result),unchanged(self.source))
        for sex in dispatch.SEXES:
            self.assertIn(f"  {sex.capitalize()}:\n    File: {dispatch.armor_path(sex)}\n",result)
        self.assertIn("FormKey: 0CDD87:Skyrim.esm",result)

    def test_sex_controls_are_independent(self):
        self.assertIn("WeightSliderEnabled:\n  Male: True\n  Female: False\n",
                      dispatch.armor_source(self.source,{"female"}))
        self.assertIn("WeightSliderEnabled:\n  Male: False\n  Female: False\n",
                      dispatch.armor_source(self.source,{"male","female"}))

    def test_stock_first_person_changes_only_the_selected_range_flags(self):
        result = dispatch.armor_source(self.source, set(dispatch.SEXES), keep_stock_first_person=True)
        self.assertEqual(result, self.source.replace("WeightSliderEnabled:\n  Male: True\n  Female: True\n",
                                                     "WeightSliderEnabled:\n  Male: False\n  Female: False\n"))
        with self.assertRaisesRegex(ValueError, "requires a loose override"):
            dispatch.build(Path("unused"), set(dispatch.SEXES), resource_candidate=Path("unused"),
                           keep_stock_first_person=True)

    def test_incomplete_or_ambiguous_base_fails(self):
        for source in (self.source.replace("FirstPersonModel:\n",""),
                       self.source.replace("0CDD87","000007"),
                       self.source + "\nFirstPersonModel:\n  Example:\n"):
            with self.subTest(source=source[:70]), self.assertRaises(ValueError):
                dispatch.armor_source(source,{"male"})
        for sexes in (set(),{"unknown"}):
            with self.subTest(sexes=sexes), self.assertRaises(ValueError):
                dispatch.armor_source(self.source,sexes)

    def test_header_requires_claw_load_order_without_small_flag(self):
        data = dispatch.addon_header(self.header)
        self.assertIn("ModKey: CLAW - VR Body.esp\n",data)
        self.assertNotIn("  - Small\n",data)
        self.assertIn("  - Master: Skyrim.esm\n    FileSize: 0\n  - Master: CLAW.esp\n",data)

    def test_assembly_layout_preserves_the_exact_first_person_namespace(self):
        files = {
            dispatch.resource_paths(sex, endpoint): "a" * 64
            for sex in dispatch.SEXES for endpoint in (None, 0, 1)
        }
        manifest = {
            "schemaVersion": 1, "component": "CLAW/vr-body", "files": files,
            "worldOverrides": [], "skeletonFiles": [], "textureFiles": [],
        }
        self.assertEqual(dispatch.resource_layout(manifest), files)
        for invalid in (
            {**manifest, "skeletonFiles": ["skeleton.nif"]},
            {**manifest, "files": {**files, "textures/body.dds": "a" * 64}},
            {**manifest, "files": {name: "bad" for name in files}},
        ):
            with self.subTest(manifest=invalid), self.assertRaises(ValueError):
                dispatch.resource_layout(invalid)

    def test_fixed_profile_requires_both_ranges_and_resource_candidate(self):
        for sexes, resources in (({"male"}, Path("unused")), (set(dispatch.SEXES), None)):
            with self.subTest(sexes=sexes, resources=resources), self.assertRaisesRegex(
                    ValueError, "requires both sexes range-disabled and --resources"):
                dispatch.build(Path("unused"), sexes, resource_candidate=resources, fixed_profile_fomod=True)

    def test_bodytri_must_be_referenced_by_the_shape(self):
        correct = dispatch.bodytri_path("male").encode("ascii")
        for refs in ((), (0,), (2, 2), (2, 255)):
            with self.subTest(refs=refs), self.assertRaisesRegex(ValueError, "exactly one same-sex BODYTRI"):
                dispatch.require_static_nif(nif_fixture(correct, shape_refs=refs), expected_sex="male")

    def test_archive_choices_only_change_the_fixed_alias(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            esp = root/dispatch.ADDON
            esp.write_bytes(b"synthetic compiled ESP")
            assets = {dispatch.ADDON: esp.read_bytes()}
            hashes = {}
            for sex in dispatch.SEXES:
                for endpoint in (None, 0, 1):
                    relative = dispatch.resource_paths(sex, endpoint)
                    asset = root/"resources"/relative
                    asset.parent.mkdir(parents=True, exist_ok=True)
                    assets[relative] = (nif_fixture(dispatch.bodytri_path(sex).encode("ascii"))
                                        if endpoint is not None else relative.encode())
                    asset.write_bytes(assets[relative])
                    hashes[relative] = hashlib.sha256(assets[relative]).hexdigest()
            (root/"install-manifest.json").write_text(json.dumps({
                "schemaVersion": 1, "component": "CLAW/vr-body", "files": hashes,
                "worldOverrides": [], "skeletonFiles": [], "textureFiles": [],
            }), encoding="utf-8")

            direct = root/"direct.zip"
            fixed = root/"fixed.zip"
            repeated = root/"repeated.zip"
            dispatch.assemble(esp, root, direct)
            receipt = dispatch.assemble(esp, root, fixed, fixed_profile_fomod=True)
            dispatch.assemble(esp, root, repeated, fixed_profile_fomod=True)
            self.assertEqual(fixed.read_bytes(), repeated.read_bytes())
            with ZipFile(direct) as archive:
                self.assertEqual(archive.namelist(), [dispatch.ADDON, *sorted(hashes)])
                self.assertEqual({name: archive.read(name) for name in archive.namelist()}, assets)

            with ZipFile(fixed) as archive:
                self.assertEqual(len(archive.namelist()), 11)
                self.assertEqual(receipt["payloadSha256"], {
                    name: hashlib.sha256(archive.read(name)).hexdigest() for name in archive.namelist()
                })
                config = ET.fromstring(archive.read("fomod/ModuleConfig.xml"))
                dependencies, = config.findall("moduleDependencies")
                self.assertEqual(dependencies.get("operator"), "And")
                self.assertEqual([node.attrib for node in dependencies], [
                    {"file": "CLAW.esp", "state": "Active"},
                    {"file": "vrik.esp", "state": "Active"},
                ])
                required = config.findall("requiredInstallFiles/file")
                self.assertEqual(len(required), 7)
                self.assertEqual({
                    node.attrib["destination"]: archive.read(node.attrib["source"]) for node in required
                }, assets)
                group, = config.findall("installSteps/installStep/optionalFileGroups/group")
                self.assertEqual(group.attrib["type"], "SelectExactlyOne")
                choices = group.findall("plugins/plugin")
                self.assertEqual([choice.attrib["name"] for choice in choices],
                                 ["Male player profile", "Female player profile"])
                for sex, choice in zip(dispatch.SEXES, choices):
                    alias, = choice.findall("files/file")
                    self.assertEqual(alias.attrib["destination"], dispatch.LEGACY_ALIAS)
                    self.assertEqual(archive.read(alias.attrib["source"]), assets[dispatch.resource_paths(sex, 1)])

            self.check_inherited_tail(root, esp, assets)

            self.check_chest_preview(root, esp, assets)
            self.check_static_core(root, esp)

            target = dispatch.resource_paths("male", 1)
            manifest = root / "install-manifest.json"
            initial = json.loads(manifest.read_bytes())
            male_tri = dispatch.bodytri_path("male").encode("ascii")
            invalid_nifs = (
                (nif_fixture(male_tri, extra=dispatch.FSMP_HOOK), "FSMP binding"),
                (nif_fixture(male_tri, collision="bhkRigidBody"), "collision block"),
                (nif_fixture(male_tri, collision="RootCollisionNode"), "collision block"),
                (nif_fixture(dispatch.bodytri_path("female").encode("ascii")), "namespaced Body.tri"),
                (nif_fixture(b"actors\\werewolfbeast\\character assets\\malebodywerewolf.tri"), "namespaced Body.tri"),
            )
            for raw, error in invalid_nifs:
                (root / "resources" / target).write_bytes(raw)
                initial["files"][target] = hashlib.sha256(raw).hexdigest()
                manifest.write_text(json.dumps(initial), encoding="utf-8")
                for fixed_profile in (False, True):
                    rejected = root / "rejected.zip"
                    with self.subTest(fixed_profile=fixed_profile, error=error), self.assertRaisesRegex(ValueError, error):
                        dispatch.assemble(esp, root, rejected, fixed_profile_fomod=fixed_profile)
                    self.assertFalse(rejected.exists())

    def check_chest_preview(self, root, esp, assets):
        manifest_path = root / "install-manifest.json"
        original = manifest_path.read_bytes()
        manifest = json.loads(original)
        manifest["sourceVersion"] = "0.14.0-dev"
        low = dispatch.resource_paths("male", 0)
        low_path = root / "resources" / low
        pack_assets = dict(assets)
        pack_assets[low] = nif_fixture(dispatch.bodytri_path("male").encode("ascii"),
                                       name=b"lower endpoint")
        low_path.write_bytes(pack_assets[low])
        manifest["files"][low] = hashlib.sha256(pack_assets[low]).hexdigest()
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        path = root / "chest-preview.zip"
        try:
            dispatch.assemble(esp, root, path, fixed_profile_fomod=True)
        finally:
            low_path.write_bytes(assets[low])
            manifest_path.write_bytes(original)
        with ZipFile(path) as archive:
            self.assertIn("shared/" + low, archive.namelist())
            self.assertNotIn("shared/" + dispatch.resource_paths("female", 0), archive.namelist())
            config = ET.fromstring(archive.read("fomod/ModuleConfig.xml"))
            self.assertEqual({
                file.get("destination"): archive.read(file.get("source"))
                for file in config.findall("requiredInstallFiles/file")
            }, pack_assets)
            for sex, plugin in zip(
                    dispatch.SEXES, config.findall(".//plugins/plugin"), strict=True):
                self.assertIn("Core Preview and VRIK", plugin.findtext("description"))
                alias, = plugin.findall("files/file")
                self.assertEqual(alias.get("destination"), dispatch.LEGACY_ALIAS)
                self.assertEqual(archive.read(alias.get("source")), pack_assets[dispatch.resource_paths(sex, 1)])

    def check_static_core(self, root, esp):
        manifest_path = root / "install-manifest.json"
        original = manifest_path.read_bytes()
        manifest = json.loads(original)
        manifest.update(sourceVersion=dispatch.STATIC_CORE, maleAnatomy="hidden")
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        runtime = root / Path(dispatch.NATIVE).name
        runtime.write_bytes(b"VR fixture")
        path = root / "static.zip"
        try:
            for release in (False, True):
                with self.subTest(release=release), self.assertRaisesRegex(ValueError, "matching VR runtime"):
                    dispatch.assemble(esp, root, path, fixed_profile_fomod=True, release_candidate=release)
                self.assertFalse(path.exists())
            with patch.object(dispatch, "verify_record") as verify:
                dispatch.assemble(esp, root, path, fixed_profile_fomod=True, release_candidate=True, runtime=runtime)
                verify.assert_called_once_with(esp, frozenset(dispatch.SEXES))
        finally:
            manifest_path.write_bytes(original)
        with ZipFile(path) as archive:
            self.assertEqual(archive.read("shared/" + dispatch.NATIVE), runtime.read_bytes())
            self.assertEqual(ET.fromstring(archive.read("fomod/info.xml")).findtext("Version"),
                             dispatch.PREVIEW_VERSION)

    def check_inherited_tail(self, root, esp, assets):
        core = root / "claw-0.11.0.zip"
        routes = {}
        with ZipFile(core, "x") as archive:
            for sex in dispatch.SEXES:
                routes[sex] = f"SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/CLAWMotion{sex.title()}.xml"
                rig = ET.Element("system")
                for index in range(1, 6):
                    ET.SubElement(rig, "generic-constraint", bodyB=f"TailBone{index:02d}")
                archive.writestr(f"40 Motion/FSMP/{routes[sex]}", ET.tostring(rig))
        output = root / "tail.zip"
        with self.assertRaisesRegex(ValueError, "requires --fixed-profile-fomod"):
            dispatch.assemble(esp, root, output, inherit_tail_from=core)
        with self.assertRaisesRegex(ValueError, "exact released CLAW 0.11.0 archive"):
            dispatch.assemble(esp, root, output, fixed_profile_fomod=True, inherit_tail_from=core)
        self.assertFalse(output.exists())

        digest = hashlib.sha256(core.read_bytes()).hexdigest()
        with patch.object(dispatch, "CORE_0110_SHA256", digest):
            receipt = dispatch.assemble(esp, root, output, fixed_profile_fomod=True, inherit_tail_from=core)
        self.assertEqual(receipt["inheritedTail"]["xmlPaths"], routes)
        self.assertFalse(receipt["inheritedTail"]["runtimeQualified"])
        with ZipFile(output) as archive:
            self.assertEqual(set(archive.namelist()), {
                *(f"shared/{asset}" for asset in assets),
                *(f"profiles/{sex}/inherited-tail/{Path(dispatch.LEGACY_ALIAS).name}" for sex in dispatch.SEXES),
                "fomod/ModuleConfig.xml", "fomod/info.xml",
            })
            config = ET.fromstring(archive.read("fomod/ModuleConfig.xml"))
            groups = config.findall(".//optionalFileGroups/group")
            self.assertEqual([group.get("type") for group in groups], ["SelectExactlyOne"] * 2)
            sex_choices, tail_choices = (group.findall("plugins/plugin") for group in groups)
            self.assertEqual([option.find("typeDescriptor/type").get("name") for option in tail_choices],
                             ["Recommended", "Optional"])
            self.assertFalse(config.findall(".//plugin/files/file"))
            required = config.findall("requiredInstallFiles/file")
            self.assertEqual({row.get("destination"): archive.read(row.get("source")) for row in required}, assets)
            patterns = config.findall("conditionalFileInstalls/patterns/pattern")
            for sex, sex_choice in zip(dispatch.SEXES, sex_choices, strict=True):
                for tail_choice in tail_choices:
                    flags = {flag.get("name"): flag.text for option in (sex_choice, tail_choice)
                             for flag in option.findall("conditionFlags/flag")}
                    selected, = [item for item in patterns
                                 if all(flags.get(dep.get("flag")) == dep.get("value")
                                        for dep in item.findall("dependencies/flagDependency"))]
                    alias, = selected.findall("files/file")
                    self.assertEqual(alias.get("destination"), dispatch.LEGACY_ALIAS)
                    payload = archive.read(alias.get("source"))
                    if flags["playerTail"] == "static":
                        self.assertEqual(payload, assets[dispatch.resource_paths(sex, 1)])
                    else:
                        from fsmp_motion import HOOK, Nif

                        nif = Nif(payload)
                        hook = nif.blocks[-1]
                        name, value = struct.unpack("<II", hook)
                        self.assertEqual(nif.kind(len(nif.blocks) - 1), "NiStringExtraData")
                        self.assertEqual((nif.strings[name], nif.strings[value]),
                                         (HOOK.encode(), routes[sex].encode()))
