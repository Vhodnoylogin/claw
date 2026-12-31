"""Direct-source packaging contracts using synthetic headers, not game fixtures."""
import copy
import hashlib
import importlib.util
import itertools
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[3] / "claw"
SCRIPT = ROOT.parent / "tools/release-builder/src/package-source-build.py"
SPEC = importlib.util.spec_from_file_location("claw_source_package_contract", SCRIPT)
package = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(package)
READER_SPEC = importlib.util.spec_from_file_location('claw_fomod_selection_contract',
    ROOT.parent / 'tools/release-builder/src/build-unified-release.py')
reader = importlib.util.module_from_spec(READER_SPEC)
READER_SPEC.loader.exec_module(reader)
PIN = "1" * 40


def check_installed_parts(test, row):
    """Independent expectation from the two source indices and the selected pair."""
    source = ROOT / "resources/config"
    choices = {("male", row["maleFamily"]), ("female", row["family"])}
    references = list(ET.parse(source / "CoatMatrix.xml").findall("Part"))
    for profile in ET.parse(source / "MorphLinks.xml").findall("Profile"):
        if (profile.get("sex"), profile.get("family")) in choices:
            references.extend(profile.findall("Part"))
    expected = {r.get("name") + ".xml" for r in references}
    prefix = "SKSE/Plugins/CLAW/matrices/"
    installed = {f["path"][len(prefix):]: f["sha256"] for f in row["files"] if f["path"].startswith(prefix)}
    test.assertEqual(installed, {n: package.sha((source / "matrices" / n).read_bytes()) for n in expected})
    return row["runtimeFiles"] - len(expected)


def material_fixture(marker=b''):
    """Synthetic block-directory fixture; contains no game geometry or artwork."""
    names = ('body', 'head', 'eyes', 'furarms', 'furback', 'furbelly', 'furchest',
             'furface', 'furshoulders', 'furtail')
    def sized(value):
        return struct.pack('<I', len(value)) + value
    blocks = [struct.pack('<I', 9) + sized(
        b'textures\\actors\\character\\werewolf\\elegant\\' + name.encode() + b'.dds')
        + sized(b'shared-normal' + marker) + sized(b'') * 7 for name in names]
    return (b'Gamebryo File Format, Version 20.2.0.7\n'
            + struct.pack('<IBIII', 0x14020007, 1, 12, len(blocks), 100) + b'\0\0\0'
            + struct.pack('<H', 1) + sized(b'BSShaderTextureSet')
            + struct.pack('<10H', *([0] * 10))
            + struct.pack('<10I', *map(len, blocks)) + struct.pack('<III', 0, 0, 0)
            + b''.join(blocks) + struct.pack('<II', 1, 0))


class SourcePackageTests(unittest.TestCase):
    def setUp(self):
        temporary = ROOT / "target/test-source-package"
        temporary.mkdir(parents=True, exist_ok=True)
        self.directory = tempfile.TemporaryDirectory(dir=temporary)
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name) / "checkout/claw"
        self.root.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.root.parent)], check=True)
        subprocess.run(["git", "-C", str(self.root), "config", "core.autocrlf", "false"], check=True)
        self.write(".gitignore", b"/target/\n")
        self.write("CMakeLists.txt", b"# synthetic native source fixture\n")
        self.write("src/cpp/src/Plugin.cpp", b"// synthetic code, not the supplied DLL implementation\n")
        for name in ("package-source-build.py", "build-unified-release.py"):
            self.write("src/" + name, (ROOT.parent / "tools/release-builder/src" / name).read_bytes(), module="tools/release-builder")
        material = "src/python/build-tools/player_only_materials.py"
        self.write(material, (ROOT / material).read_bytes())
        self.shared = {}
        for name in ("src/MatrixKernel.cpp", "src/Projection.inl", "src/SourceBinding.inl", "src/CMakeLists.txt",
                     "include/Projection.h", "include/MatrixKernel.h"):
            data = ("// synthetic " + name).encode()
            self.write(name, data, module="common part")
            self.shared["common part/" + name] = package.sha(data)
        for name in (package.ANATOMY_VISIBILITY, package.NIF_RESOURCE):
            self.write(name, (ROOT / name).read_bytes())
        for name in ("ModuleConfig.xml", "info.xml"):
            self.write("resources/publication/unified-installer/" + name,
                       (ROOT / "resources/publication/unified-installer" / name).read_bytes())
        for path in (ROOT / "resources/config").rglob("*.xml"):
            self.write(path.relative_to(ROOT).as_posix(), path.read_bytes())
        helper = "src/python/build-tools/matrix_parts.py"
        self.write(helper, (ROOT / helper).read_bytes())
        for name in package.APPEARANCE_FILES:
            relative = package.appearance_source(name)
            self.write(relative, (ROOT / relative).read_bytes())
        self.write(package.RUNTIME_README, (ROOT / package.RUNTIME_README).read_bytes())
        self.write(package.MODEL_SWAP_SOURCE, (ROOT / package.MODEL_SWAP_SOURCE).read_bytes())
        self.write("README.md", b"Synthetic package contract fixture; no real native source closure claim.\n")
        for name in ("src/papyrus/claw/CLAWDistributionNative.psc",
                     "src/papyrus/obody/CLAWOBodySourceHost.psc",
                     "src/papyrus/obody/build.py", "src/papyrus/obody/README.md",
                     "src/python/physics/wiring.py"):
            self.write(name, b"# synthetic source-closure fixture\n")
        subprocess.run(["git", "-C", str(self.root), "add", "--all"], check=True)
        self.native = self.write("target/native/CLAWDistribution.dll", b"MZ" + b"x" * 100)
        self.game = self.write("target/plugins/CLAW.esp", b"TES4" + b"x" * 100)
        self.pex = self.write("target/scripts/CLAWDistributionNative.pex", b"\xfa\x57\xc0\xde" + b"x" * 100)
        self.host = self.write("target/plugins/CLAW - OBody Integration.esp", b"TES4" + b"y" * 100)
        self.host_pex = self.write("target/scripts/CLAWOBodySourceHost.pex", b"\xfa\x57\xc0\xde" + b"y" * 100)
        self.bodies = self.root / "target/bodies"
        for sex in ("male", "female"):
            for ending in ("_0.nif", "_1.nif", ".tri"):
                self.write("target/bodies/" + sex + "bodywerewolf" + ending,
                           b"PIRT" + sex.encode() + b"x" * 100 if ending == ".tri" else material_fixture())
        self.closure = self.root / "target/source-companion"
        self.manifest = {"schemaVersion": 1, "kind": "claw-native-source-companion",
            "review": {"status": "source-closure-reviewed", "reviewId": "synthetic-contract-fixture-only",
                       "nativeDllSha256": package.sha(self.native.read_bytes()),
                       "nativeSources": {name: package.sha((self.root / name).read_bytes()) for name in (
                           "CMakeLists.txt", "src/cpp/src/Plugin.cpp")} | self.shared},
            "commonlib": {"repository": "https://github.com/example/CommonLibSSE-NG", "commit": PIN,
                          "sourceRoot": "upstream/CommonLib", "license": "NOTICES/CommonLib.txt"}, "files": []}
        for name, role, data in (("upstream/CommonLib/CMakeLists.txt", "source", b"# fixture\n"),
                                 ("upstream/CommonLib/include/SKSE/Version.h", "source", b"// fixture\n"),
                                 ("NOTICES/CommonLib.txt", "license", b"Synthetic notice, not a real CommonLib licence.\n")):
            path = self.write("target/source-companion/" + name, data)
            self.manifest["files"].append({"path": name, "role": role, "bytes": len(data), "sha256": package.sha(data)})
        self.save_manifest()
        self.patcher = patch.object(package, "ROOT", self.root)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def write(self, name, data, *, module="claw"):
        self.assertIn(module, ("claw", "common part", "tools/release-builder"))
        root = self.root.parent / module
        path = root / name
        self.assertTrue(path.resolve().is_relative_to(root.resolve()))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def save_manifest(self):
        (self.closure / "companion-manifest.json").write_bytes(package.encoded(self.manifest))

    def arguments(self, *, host=True, output="first"):
        values = dict(native_dll=self.native, bodies_dir=self.bodies, game_esp=self.game,
                      native_pex=self.pex, source_companion_dir=self.closure, commonlib_commit=PIN,
                      out=self.root / "target" / output)
        if host:
            values.update(obody_esp=self.host, obody_pex=self.host_pex)
        return values

    def test_cbpc_receipt_is_refused_for_the_working_installer(self):
        for fsmp in (None, self.root / 'target/not-supplied-fsmp.json'):
            with self.subTest(fsmp=fsmp), self.assertRaisesRegex(ValueError, 'CBPC motion remains research-only'):
                package.build(**self.arguments(), cbpc_motion_build=self.root / 'target/not-supplied-cbpc.json', fsmp_motion_build=fsmp)

    def test_archive_rejects_texture_payloads_and_unreferenced_configs(self):
        result = package.build(**self.arguments())
        files = package.read_zip(Path(result["archive"]).read_bytes())
        self.assertEqual(result["texturePayloads"], 0)
        for item in ("00 Base/textures/coat.dds", "NOTICES/credit.txt"):
            with self.subTest(item=item), self.assertRaisesRegex(ValueError, "Texture redistribution"):
                package.selection_audit(files | {item: b"DDS " + bytes(124)})
        with self.assertRaisesRegex(ValueError, "Unreferenced installer payload"):
            package.selection_audit(files | {"00 Base/SKSE/Plugins/CLAW/CoatPolicy.xml": b"<old/>"})

    def test_external_catalog_path_and_mapping_are_verified(self):
        cases = (("CoatLibrary.xml", b"textures/DiverseElegantWerewolves/Black/body.dds",
                  b"textures/CLAW/Black/body.dds", "texture reference"),
                 ("CoatMapping.xml", b'material="randomized/black"', b'material="unknown/coat"', "do not agree"))
        for name, original, invalid, error in cases:
            relative = "resources/appearance/" + name
            valid = (self.root / relative).read_bytes()
            with self.subTest(name=name):
                self.assertIn(original, valid)
                self.write(relative, valid.replace(original, invalid, 1))
                with self.assertRaisesRegex(ValueError, error):
                    package.build(**self.arguments())
                self.write(relative, valid)

    def test_colour_groups_reject_missing_unknown_and_nonfinite_anchors(self):
        relative = "resources/appearance/CoatMapping.xml"
        valid = (self.root / relative).read_bytes()
        for original, invalid, error in (
                (b'<Variant id="elegant-2k-2.1/black"/>', b'<Variant id="unknown/coat"/>', "do not agree"),
                (b'<Variant id="elegant-2k-2.1/black"/>', b'', "do not agree"),
                (b'<Anchor red="', b'<Anchor unexpected="', "colour anchor")):
            with self.subTest(invalid=invalid):
                self.assertIn(original, valid)
                self.write(relative, valid.replace(original, invalid, 1))
                with self.assertRaisesRegex(ValueError, error):
                    package.build(**self.arguments())
        root = ET.fromstring(valid)
        for invalid in ("nan", "1e999", "-1", "1.01"):
            with self.subTest(anchor=invalid):
                root.find("Group/Anchor").set("red", invalid)
                self.write(relative, ET.tostring(root))
                with self.assertRaisesRegex(ValueError, "colour anchor"):
                    package.build(**self.arguments())
        self.write(relative, valid)

    def test_regional_variant_reuse_requires_saved_seed_and_unique_materials_within_group(self):
        prefix = "00 Base/" + package.APPEARANCE_PATH
        files = {prefix + name: (ROOT / "resources/appearance" / name).read_bytes()
                 for name in ("CoatLibrary.xml", "CoatMapping.xml")}
        package.audit_external_coats(files)
        key = prefix + "CoatMapping.xml"
        for case in ("missing", "unknown", "duplicate", "alias"):
            with self.subTest(case=case):
                tree = ET.fromstring(files[key])
                group = tree.find("HairGroup[@id='grey']")
                if case == "missing":
                    del tree.attrib["regionalSeed"]
                elif case == "unknown":
                    tree.set("regionalSeed", "random")
                elif case == "duplicate":
                    group.append(copy.deepcopy(group.find("Variant")))
                else:
                    group.find("Variant").set("id", tree.find("Alias").get("id"))
                with self.assertRaisesRegex(ValueError, "regional"):
                    package.audit_external_coats({**files, key: ET.tostring(tree)})

    def test_full_package_has_literal_minimal_twenty_selections_and_no_development_payload(self):
        result = package.build(**self.arguments())
        self.assertEqual([check_installed_parts(self, row) for row in result["selections"]], [18, 20]*10)
        self.assertEqual({(row['maleFamily'], row['family'], row['obody']) for row in result['selections']},
                         {(male, female, host) for male in package.MALE_FAMILIES
                          for female in package.FEMALE_FAMILIES for host in (False, True)})
        files = package.read_zip(Path(result["archive"]).read_bytes())
        self.assertEqual(Path(result["archive"]).name,
                         "CLAW - Customizable Lycanthrope Appearance and Weight.zip")
        self.assertEqual(sum(name.endswith(".dll") for name in files), 1)
        self.assertEqual(sum(name.endswith(".nif") for name in files), 2)
        self.assertFalse(result["gameOrManagerExecuted"])
        self.assertFalse(result["runtimeInputsCompiledByThisCommand"])
        self.assertFalse(result["historicalArchiveUsedAsSource"])
        self.assertFalse(any(name.startswith(("Source/", "source/", "claw/", "dependencies/")) for name in files))
        self.assertFalse(any(Path(name).suffix.lower() in {".cpp", ".h", ".hpp", ".py", ".ps1", ".psc", ".cmake"} for name in files))
        self.assertFalse(any(Path(name).suffix.lower() in package.ARCHIVES for name in files))
        self.assertEqual(result["packageLayout"], "runtime-results-only")
        self.assertEqual(result["sourceFilesIncluded"], 0)
        self.assertNotIn("claw-source-build.json", files)
        self.assertNotIn("NOTICES/CORRESPONDING-SOURCE.json", files)
        self.assertIn("NOTICES/CommonLib.txt", files)
        self.assertFalse(any(name.startswith("NOTICES/NOTICES/") for name in files))
        self.assertIn(b"https://github.com/Vhodnoylogin/claw", files["README.md"])
        self.assertEqual(json.loads(files["00 Base/" + package.MODEL_SWAP_OVERRIDE]), [])
        self.assertNotIn(b"cmake -", files["README.md"])
        self.assertIsNone(result["sourceCommit"])
        self.assertFalse(result["sourceReference"]["publicAvailabilityChecked"])
        validation = json.loads((Path(result["archive"]).parent / "source-validation.json").read_text())
        self.assertFalse(validation["sourceIncludedInGameArchive"])
        self.assertIn("claw/src/cpp/src/Plugin.cpp", validation["validatedFiles"])
        self.assertIn("dependencies/upstream/CommonLib/include/SKSE/Version.h", validation["validatedFiles"])
        self.assertEqual(set(files), {item["source"] for choice in result["selections"] for item in choice["files"]}
                         | {"fomod/ModuleConfig.xml", "fomod/info.xml", "README.md", "NOTICES/CommonLib.txt", "NOTICES/THIRD-PARTY.txt"})
        for row in result["selections"]:
            matrix = next(item for item in row["files"] if item["path"].endswith("MorphLinks.xml"))
            installed_matrix = ET.fromstring(files[matrix["source"]])
            defaults = installed_matrix.find("Defaults")
            installed_profiles = installed_matrix.findall("Profile")
            self.assertEqual(len(installed_profiles), 2)
            self.assertEqual({(profile.get('sex'), profile.get("family")) for profile in installed_profiles},
                             {('male', row['maleFamily']), ('female', row["family"])})
            self.assertEqual({profile.get("id") for profile in installed_profiles},
                             {defaults.get("male"), defaults.get("female")})

    def test_selected_profiles_preserve_each_authored_rule_and_reject_unknown_family(self):
        original = (self.root / "resources/config/MorphLinks.xml").read_bytes()
        source = ET.fromstring(original)
        for male in package.MALE_FAMILIES:
            for family in package.FEMALE_FAMILIES:
                actual = ET.fromstring(package.profiles(original, family, male))
                for profile in actual.findall("Profile"):
                    donor = next(row for row in source.findall("Profile") if row.get("id") == profile.get("id"))
                    self.assertEqual(profile.attrib, donor.attrib)
                    self.assertEqual([rule.attrib for rule in profile], [rule.attrib for rule in donor])
        with self.assertRaisesRegex(ValueError, "supported male and female body"):
            package.profiles(original, "Unknown")
        with self.assertRaisesRegex(ValueError, "supported male and female body"):
            package.profiles(original, 'CBBE', 'Unknown')
        missing = ET.fromstring(original)
        missing.remove(next(row for row in missing if row.get('family') == 'UNP'))
        with self.assertRaisesRegex(ValueError, 'canonical seven'):
            package.profiles(ET.tostring(missing), 'UNP')

    def test_model_swapper_override_rejects_rules_and_nonarray_payloads(self):
        result = package.build(**self.arguments())
        files = package.read_zip(Path(result["archive"]).read_bytes())
        for payload in (b'{}', b'null', b'[{"OriginalModel":"wolf.nif","Variants":[]}]'):
            with self.subTest(payload=payload):
                changed = dict(files)
                changed["00 Base/" + package.MODEL_SWAP_OVERRIDE] = payload
                with self.assertRaisesRegex(ValueError, 'empty JSON array'):
                    package.selection_audit(changed)

    def test_serialized_fomod_requires_active_racemenu(self):
        result = package.build(**self.arguments())
        entries = package.read_zip(Path(result['archive']).read_bytes())
        path = 'fomod/ModuleConfig.xml'
        good = ET.fromstring(entries[path])
        with self.assertRaisesRegex(ValueError, 'Module dependency refused'):
            reader.resolve_selection(good, entries, native=True, male_family='Vanilla', family='Vanilla', racemenu=False)
        for failure in ('missing', 'inactive', 'bypass', 'duplicate'):
            with self.subTest(failure=failure):
                config = ET.fromstring(entries[path])
                group = config.find('moduleDependencies')
                if failure == 'missing':
                    config.remove(group)
                elif failure == 'inactive':
                    group[0].set('state', 'Inactive')
                elif failure == 'bypass':
                    group.set('operator', 'Or')
                    ET.SubElement(group, 'gameDependency', version='1.0.0.0')
                else:
                    config.append(copy.deepcopy(group))
                altered = package.read_zip(package.zip_bytes(entries | {path: ET.tostring(config)}))
                with self.assertRaisesRegex(ValueError, 'serialized installer must require active RaceMenu'):
                    package.selection_audit(altered)

    def test_serialized_fomod_rejects_swapped_sources_with_complete_destinations(self):
        result = package.build(**self.arguments())
        entries = package.read_zip(Path(result['archive']).read_bytes())
        config_path = 'fomod/ModuleConfig.xml'
        coat = package.APPEARANCE_PATH
        mesh = package.MESH + '/'
        for first, second in ((coat + 'CoatMatrix.xml', coat + 'CoatMapping.xml'),
                              (coat + 'CoatLibrary.xml', package.MODEL_SWAP_OVERRIDE),
                              (mesh + 'malebodywerewolf.tri', mesh + 'femalebodywerewolf.tri'),
                              ('CLAW.esp', mesh + 'malebodywerewolf.tri')):
            config = ET.fromstring(entries[config_path])
            files = {row.get('destination'): row for row in config.findall('requiredInstallFiles/file')}
            first_source, second_source = files[first].get('source'), files[second].get('source')
            files[first].set('source', second_source)
            files[second].set('source', first_source)
            altered = package.read_zip(package.zip_bytes(entries | {config_path: ET.tostring(config)}))
            with self.subTest(first=first, second=second), self.assertRaisesRegex(ValueError, 'fixed runtime destination'):
                package.selection_audit(altered)

    def test_packaged_fomod_survives_vortex_string_stream_encoding(self):
        # Nexus-Mods/fomod-installer XmlScriptType.StringStream at
        # af3c8355b2e22f1c7c4272c8eb3cb928ccb5f8c1 removes only a
        # double-quoted encoding before writing UTF-16 big-endian with a BOM.
        # Reading valid UTF-8 directly missed the published installer failure.
        def vortex_stream(data):
            text = re.sub(r'^([^>]*)encoding="[^"]+"', r'\1', data.decode('utf-8'))
            return b'\xfe\xff' + text.encode('utf-16-be')

        legacy = ET.tostring(ET.Element('config'), encoding='utf-8', xml_declaration=True)
        self.assertEqual(ET.fromstring(legacy).tag, 'config')
        with self.assertRaises(ET.ParseError):
            ET.fromstring(vortex_stream(legacy))

        result = package.build(**self.arguments())
        files = package.read_zip(Path(result['archive']).read_bytes())
        for name in ('fomod/ModuleConfig.xml', 'fomod/info.xml'):
            with self.subTest(member=name):
                direct = ET.fromstring(files[name])
                processed = ET.fromstring(vortex_stream(files[name]))
                self.assertEqual(ET.tostring(direct), ET.tostring(processed))
        self.assertEqual([check_installed_parts(self, row) for row in result['selections']], [18, 20]*10)

    def test_absent_optional_host_has_no_broken_host_choice(self):
        result = package.build(**self.arguments(host=False))
        self.assertEqual([check_installed_parts(self, row) for row in result["selections"]], [18]*10)
        files = package.read_zip(Path(result["archive"]).read_bytes())
        self.assertNotIn(b'folder source="30 OBody Source"', files["fomod/ModuleConfig.xml"])
        self.assertFalse(any(name.startswith("30 OBody Source/") for name in files))

    def test_independent_families_remain_selectable_without_plugin_markers(self):
        result = package.build(**self.arguments())
        files = package.read_zip(Path(result['archive']).read_bytes())
        config = ET.fromstring(files['fomod/ModuleConfig.xml'])
        select = lambda **kwargs: reader.resolve_selection(config, files, native=True, **kwargs)
        installed = select(male_family='Vanilla', family='Vanilla', obody=False)
        self.assertIn(reader.FAMILY_DEST, installed)
        self.assertIn('Vanilla-and-Vanilla', installed[reader.FAMILY_DEST])
        self.assertNotIn(b'1.7.104', files['fomod/ModuleConfig.xml'])
        with self.assertRaisesRegex(ValueError, 'Module dependency'):
            select(male_family='Vanilla', family='Vanilla', racemenu=False)
        with self.assertRaisesRegex(ValueError, 'dependency-blocked'):
            select(male_family='Vanilla', family='Vanilla', host=True, obody=False)
        for male in package.MALE_FAMILIES:
            for female in package.FEMALE_FAMILIES:
                with self.subTest(male=male, female=female):
                    installed = select(male_family=male, family=female)
                    self.assertIn(male+'-and-'+female, installed[reader.FAMILY_DEST])

    def test_body_markers_recommend_exactly_one_choice_without_blocking_manual_choices(self):
        result = package.build(**self.arguments())
        files = package.read_zip(Path(result['archive']).read_bytes())
        config = ET.fromstring(files['fomod/ModuleConfig.xml'])
        steps = config.findall('installSteps/installStep')
        self.assertEqual([step.get('name') for step in steps][1:3], ['Male body', 'Female body'])
        groups = [step.find('optionalFileGroups/group') for step in steps[1:3]]
        self.assertTrue(all(len(step.findall('optionalFileGroups/group')) == 1 for step in steps[1:3]))
        markers = ('HIMBO.esp', 'CBBE.esp', '3BBB.esp', 'BHUNP3BBB.esp')
        for bits in itertools.product((False, True), repeat=len(markers)):
            active = {marker for marker, present in zip(markers, bits) if present}
            expected = {'male': 'HIMBO' if 'HIMBO.esp' in active else 'Vanilla',
                        'female': ('BHUNP' if 'BHUNP3BBB.esp' in active else
                                   '3BA' if '3BBB.esp' in active else
                                   'CBBE' if 'CBBE.esp' in active else 'Vanilla')}
            for group in groups:
                sex = group.get('name').split()[0].lower()
                choices = {choice.get('name'): reader.plugin_type(choice, '1.4.15.0', active, {})
                           for choice in group.findall('plugins/plugin')}
                with self.subTest(active=sorted(active), sex=sex):
                    self.assertEqual(group.get('type'), 'SelectExactlyOne')
                    self.assertEqual({kind for kind in choices.values()}, {'Optional', 'Recommended'})
                    self.assertEqual([name for name, kind in choices.items() if kind == 'Recommended'], [expected[sex]])
            for male in package.MALE_FAMILIES:
                for female in package.FEMALE_FAMILIES:
                    reader.resolve_selection(config, files, native=True, male_family=male,
                                             family=female, additional_active=active)

    def test_classic_unp_is_manual_and_does_not_guess_from_shared_body_or_eyebrow_markers(self):
        result = package.build(**self.arguments())
        files = package.read_zip(Path(result['archive']).read_bytes())
        config = ET.fromstring(files['fomod/ModuleConfig.xml'])
        group = config.find("installSteps/installStep[@name='Female body']/optionalFileGroups/group")
        unp = group.find("plugins/plugin[@name='UNP']")
        self.assertEqual(unp.find('typeDescriptor/type').get('name'), 'Optional')
        self.assertEqual(unp.findall('.//fileDependency'), [])
        self.assertIn('Renewal 4.6', unp.findtext('description'))
        self.assertIn('no runtime BodySlide morphs', unp.findtext('description'))
        markers = {'SGEyebrows.esp', 'UNP.esp', 'meshes/actors/character/character assets/femalebody_0.nif'}
        for active in (set(), markers, markers | {'CBBE.esp', '3BBB.esp', 'BHUNP3BBB.esp'}):
            self.assertEqual(reader.plugin_type(unp, '1.7.104.0', active, {}), 'Optional')
            for male in package.MALE_FAMILIES:
                installed = reader.resolve_selection(config, files, native=True, male_family=male,
                                                     family='UNP', additional_active=active)
                matrix = ET.fromstring(files[installed[reader.FAMILY_DEST]])
                self.assertEqual(matrix.find('Defaults').get('female'), 'CLAW.UNP.4.6.Weight1')
                self.assertEqual({row.get('family') for row in matrix if row.get('sex') == 'female'}, {'UNP'})

    def test_conditional_mapping_missing_or_duplicated_cannot_pass_selection_audit(self):
        result = package.build(**self.arguments())
        files = package.read_zip(Path(result['archive']).read_bytes())
        for change in ('missing', 'duplicate'):
            config = ET.fromstring(files['fomod/ModuleConfig.xml'])
            patterns = config.find('conditionalFileInstalls/patterns')
            if change == 'missing': patterns.remove(patterns[0])
            else: patterns.append(ET.fromstring(ET.tostring(patterns[0])))
            modified = {**files, 'fomod/ModuleConfig.xml': ET.tostring(config)}
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'runtime|Conflicting'):
                package.selection_audit(modified)

    def test_legacy_combined_family_resolver_retains_historical_native_version_boundary(self):
        config = ET.fromstring((ROOT/'resources/publication/unified-installer/ModuleConfig.xml').read_bytes())
        files = {'00 Base/CLAW.esp': b'fixture', '10 Native/SKSE/Plugins/CLAWDistribution.dll': b'fixture',
                 '20 Human Family/HIMBO-and-CBBE/'+reader.FAMILY_DEST: b'fixture'}
        installed = reader.resolve_selection(config, files, native=True, family='CBBE')
        self.assertIn(reader.FAMILY_DEST, installed)
        for game in ('1.4.15.0', '1.5.97.0', '1.6.1170.0', '1.7.104.1'):
            with self.subTest(game=game), self.assertRaisesRegex(ValueError, 'Unsupported'):
                reader.resolve_selection(config, files, native=True, family='CBBE', game_version=game)
        with self.assertRaisesRegex(ValueError, 'Unknown human resource family'):
            reader.resolve_selection(config, files, native=True, family='UNP')

    def test_missing_pex_and_half_supplied_host_fail_before_output(self):
        for change in ("missing", "half-host"):
            args = self.arguments(output=change)
            if change == "missing": args["native_pex"] = self.root / "target/missing.pex"
            else: args.pop("obody_pex")
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "Missing required|supplied together"):
                package.build(**args)
            self.assertFalse(args["out"].exists())

    def test_frozen_reference_input_cannot_be_relabelled_as_a_fresh_result(self):
        old = self.write("target/references/releases/CLAWDistribution.dll", self.native.read_bytes())
        args = self.arguments();args["native_dll"] = old
        with self.assertRaisesRegex(ValueError, "frozen reference"):
            package.build(**args)
        self.assertFalse(args["out"].exists())

    def test_companion_native_pin_license_and_nested_archive_are_enforced(self):
        original = json.loads(json.dumps(self.manifest))
        for change in ("dll", "source", "commonlib", "license", "archive"):
            self.manifest = json.loads(json.dumps(original))
            if change == "dll": self.manifest["review"]["nativeDllSha256"] = "0" * 64
            if change == "source": self.manifest["review"]["nativeSources"] = {}
            if change == "commonlib": self.manifest["commonlib"]["commit"] = "2" * 40
            if change == "license": self.manifest["files"][-1]["sha256"] = "0" * 64
            if change == "archive":
                self.write("target/source-companion/old-source.zip", b"PK not source")
                self.manifest["files"].append({"path": "old-source.zip", "role": "source", "bytes": 13, "sha256": "0" * 64})
            self.save_manifest();args = self.arguments(output=change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                package.build(**args)
            self.assertFalse(args["out"].exists())

    def test_untracked_source_is_excluded_but_tracked_compiled_source_is_rejected(self):
        self.write("src/untracked.txt", b"untracked fixture must remain unshipped")
        result = package.build(**self.arguments())
        self.assertNotIn("src/untracked.txt", result["sourceSelection"]["selected"])
        self.write("src/cpp/compiled.dll", b"MZ forbidden tracked output")
        subprocess.run(["git", "-C", str(self.root), "add", "src/cpp/compiled.dll"], check=True)
        with self.assertRaisesRegex(ValueError, "not corresponding source"):
            package.build(**self.arguments(output="compiled"))
        self.assertFalse((self.root / "target/compiled").exists())

    def test_unused_publication_images_donors_scenes_physics_and_vr_are_omitted(self):
        names = ("resources/publication/media/large-photo.png",
                 "resources/donors/unused.nif", "test/resources/inspection/scene.json",
                 "src/python/physics/unshipped.py", "src/python/vr/unshipped.py")
        for name in names:
            self.write(name, b"unneeded tracked source fixture" * 10)
        subprocess.run(["git", "-C", str(self.root), "add", *names], check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        result = package.build(**self.arguments())
        files = package.read_zip(Path(result["archive"]).read_bytes())
        self.assertTrue(set(names).issubset(result["sourceSelection"]["omittedTrackedSource"]))
        for name in names:
            self.assertNotIn("claw/" + name, files)
            self.assertNotIn(name, result["sourceSelection"]["selected"])
        self.assertIn("src/python/physics/wiring.py", result["sourceSelection"]["selected"])
        self.assertGreater(sum(row["bytes"] for row in result["sourceSelection"]["omittedTrackedSource"].values()), 0)

    def test_different_weight_endpoints_are_preserved_not_silently_deduplicated(self):
        high = self.write("target/bodies/femalebodywerewolf_1.nif", material_fixture(b'different-high'))
        result = package.build(**self.arguments())
        files = package.read_zip(Path(result["archive"]).read_bytes())
        self.assertEqual(sum(name.endswith(".nif") for name in files), 3)
        for row in result["selections"]:
            item = next(item for item in row["files"] if item["path"].endswith("femalebodywerewolf_1.nif"))
            self.assertIn(b'shared-normaldifferent-high', files[item["source"]])
            low = next(item for item in row["files"] if item["path"].endswith("femalebodywerewolf_0.nif"))
            self.assertNotEqual(files[item["source"]], files[low["source"]])
            alias = next(item for item in row["files"] if item["path"].endswith("femalePlayerWerewolf_1.nif"))
            self.assertEqual(alias['source'], item['source'])

    def test_nested_archives_are_rejected_by_name_and_content_without_renaming(self):
        for name in ("source.zip", "source.7z", "source.rar", "source.tar.gz", "source.whl", "source.nupkg"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "Nested archive"):
                package.validate_no_nested_archives({"Source/" + name: b"fixture bytes"})
        payloads = (package.zip_bytes({"plain.txt": b"ordinary file"}), b"7z\xbc\xaf\x27\x1c" + b"x" * 20,
                    b"Rar!\x1a\x07" + b"x" * 20, b"\x1f\x8b" + b"x" * 20,
                    b"\x00" * 257 + b"ustar" + b"x" * 20)
        for index, data in enumerate(payloads):
            with self.subTest(signature=index), self.assertRaisesRegex(ValueError, "Nested archive"):
                package.validate_no_nested_archives({"Source/misnamed.txt": data})
        disguised = self.write("target/source-companion/upstream/CommonLib/archive-as-source.txt", payloads[0])
        self.manifest["files"].append({"path": "upstream/CommonLib/archive-as-source.txt", "role": "source",
                                      "bytes": disguised.stat().st_size, "sha256": package.sha(disguised.read_bytes())})
        self.save_manifest()
        with self.assertRaisesRegex(ValueError, "Nested archive"):
            package.build(**self.arguments(output="renamed-archive"))
        self.assertFalse((self.root / "target/renamed-archive").exists())

    def test_body_tri_requires_little_endian_bodymorph_magic(self):
        self.write("target/bodies/malebodywerewolf.tri", b"TRIP" + b"incorrect reversed body morph header" * 3)
        with self.assertRaisesRegex(ValueError, "Unexpected input header: malebodywerewolf.tri"):
            package.build(**self.arguments(output="wrong-tri"))
        self.assertFalse((self.root / "target/wrong-tri").exists())

    def test_source_commit_is_pinned_only_when_exact_reviewed_source_exists_there(self):
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=Source Package Fixture",
                        "-c", "user.email=fixture@example.invalid", "commit", "-qm", "Synthetic source fixture"], check=True)
        commit = subprocess.check_output(["git", "-C", str(self.root), "rev-parse", "HEAD"], text=True).strip()
        args = self.arguments();args["source_commit"] = commit
        result = package.build(**args)
        self.assertEqual(result["sourceCommit"], commit)
        self.assertTrue(result["sourceReference"]["localCommitValidated"])
        self.assertFalse(result["sourceReference"]["publicAvailabilityChecked"])
        files = package.read_zip(Path(result["archive"]).read_bytes())
        self.assertIn(("https://github.com/Vhodnoylogin/claw/tree/" + commit).encode(), files["README.md"])
        self.write("resources/config/MorphLinks.xml", (self.root/"resources/config/MorphLinks.xml").read_bytes().replace(b'<MorphLinkProfiles', b'<MorphLinkProfiles ' ,1))
        args["out"] = self.root / "target/source-drift"
        with self.assertRaisesRegex(ValueError, "Source commit differs"):
            package.build(**args)
        self.assertFalse(args["out"].exists())

    def test_unknown_source_commit_and_header_notices_cannot_enter_runtime_payload(self):
        for requested in ("main", "0" * 40):
            args = self.arguments(output="bad-commit");args["source_commit"] = requested
            with self.subTest(commit=requested), self.assertRaisesRegex(ValueError, "Source commit"):
                package.build(**args)
            self.assertFalse(args["out"].exists())
        data = b"#pragma once\n// synthetic API declaration, not a licence text\n"
        self.write("target/source-companion/NOTICES/API.h", data)
        self.manifest["files"].append({"path": "NOTICES/API.h", "role": "license", "bytes": len(data), "sha256": package.sha(data)})
        self.save_manifest()
        result = package.build(**self.arguments(output="notices"))
        files = package.read_zip(Path(result["archive"]).read_bytes())
        self.assertFalse(any(name.endswith('.h') for name in files))
        self.assertIn('NOTICES/CommonLib.txt', files)

    def test_literal_missing_base_mapping_is_rejected_and_build_is_deterministic(self):
        first = package.build(**self.arguments())
        second = package.build(**self.arguments(output="second"))
        self.assertEqual(first["sha256"], second["sha256"])
        files = package.read_zip(Path(first["archive"]).read_bytes())
        xml = ET.fromstring(files["fomod/ModuleConfig.xml"])
        required = xml.find("requiredInstallFiles")
        required.remove(required[-1])
        files["fomod/ModuleConfig.xml"] = ET.tostring(xml)
        with self.assertRaisesRegex(ValueError, "four PlayerOnly model aliases"):
            package.selection_audit(package.read_zip(package.zip_bytes(files)))


if __name__ == "__main__":
    unittest.main()
