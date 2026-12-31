"""Offline input and provenance checks using generated model and PE headers."""
import argparse
from hashlib import sha256
import importlib.util
from itertools import product
import json
from pathlib import Path
from runpy import run_path
import struct
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[3] / "claw"
SPEC = importlib.util.spec_from_file_location(
    "prepare_core", Path(__file__).resolve().parents[1] / "src/prepare-core-014.py")
prepare = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(prepare)
core = prepare.core


def fake_dll(tag):
    data = bytearray(128)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3c, 64)
    struct.pack_into("<4sH", data, 64, b"PE\0\0", 0x8664)
    struct.pack_into("<HH", data, 86, 0x2000, 0x20b)
    return data + tag


class PreviewTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.args = a = argparse.Namespace(
            template=folder / "template.7z", seven_zip=folder / "tool.exe",
            split_receipt=folder / "split.json", out=folder / "inputs.json",
            runtime=folder / "CLAWDistribution.dll", reader=folder / "CLAWStockFsmpMatrixReader.dll",
            runtime_receipt=folder / "runtime.json", reader_receipt=folder / "reader.json")
        a.template.write_bytes(b"template")
        a.seven_zip.write_bytes(b"tool")
        a.runtime.write_bytes(fake_dll(b"runtime"))
        a.reader.write_bytes(fake_dll(b"reader"))
        native = {f"X:/old checkout/claw/{name}": digest
                  for name, digest in prepare.source_hashes().items()}
        tools = {name: "a" * 64 for name in ("cmake.exe", "cl.exe", "link.exe",
                                             "IPluginInterface.h", "stock-vr-physics-model.h")}
        core.write(a.runtime_receipt, dict(core.content(a.runtime), sourceSha256=native,
                                          toolAndLibrarySha256=tools))
        reader = prepare.CPP / "stock-fsmp"
        core.write(a.reader_receipt, dict(core.content(a.reader),
            recipeSha256=core.content(reader / "BUILD-RECIPE.json")["sha256"],
            bulletClosureSha256=core.content(reader / "BULLET-HEADERS.json")["sha256"]))

        def model(name):
            path = folder / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(name.encode())
            return core.content(path)["sha256"]

        sexes = {}
        for sex, routes in core.SOURCE_NIFS.items():
            tri = f"assets/00 Base/{core.MESH}/{sex}bodywerewolf.tri"
            row = sexes[sex] = dict(triPath=tri, triSha256=model(tri), bodyVariants={})
            for route in routes:
                name = f"assets/{route}/{core.MESH}/{sex}bodywerewolf_0.nif"
                row["bodyVariants"][route] = dict(path=name, sha256=model(name),
                    readback={"shapes": {"head": {}, "body_CLAWChest": {}}})
        core.write(a.split_receipt, dict(status="offline-core-chest-split-verified", sexes=sexes,
                                         baselineArchiveSha256=core.content(a.template)["sha256"]))
        self.enterContext(patch.dict(prepare.PINS, {
            key: core.content(path)["sha256"] for key, path in (
                ("template", a.template), ("sevenZip", a.seven_zip), ("splitReceipt", a.split_receipt))}))

    def rejected(self, message):
        with self.assertRaisesRegex(ValueError, message):
            prepare.prepare(self.args)
        self.assertFalse(self.args.out.exists())

    def test_relocated_receipts_and_immutable_prefix(self):
        out = prepare.prepare(self.args)
        saved = out.read_bytes()
        record = json.loads(saved)
        self.assertEqual("0.14.0-dev", record["version"])
        self.assertEqual(record["schemaVersion"], 2)
        self.assertEqual(record["matrixSha256"], core.matrix_hashes(core.matrix_inputs()))
        self.assertIn("matrices/morph-face-height.xml", record["matrixSha256"])
        self.assertIn("matrices/coat-selection.xml", record["matrixSha256"])
        self.assertEqual(prepare.SPLIT_COMMIT, record["sourceSplitCommit"])
        self.assertEqual(prepare.PREFIX, core.pinned(record["readmePrefix"]))
        self.assertTrue(prepare.PREFIX.read_bytes().endswith(b"\n\n"))
        for name, key in ((core.NATIVE, "runtime"), (core.READER, "stockFsmpReader")):
            core.native_image(name, record[key])
        with self.assertRaisesRegex(ValueError, "fresh"):
            prepare.prepare(self.args)
        self.assertEqual(saved, out.read_bytes())

    def test_missing_or_changed_matrix_rejected_before_template_edits(self):
        pins = core.matrix_hashes(core.matrix_inputs())
        for name in ("MorphLinks.xml", "CoatMatrix.xml", "matrices/morph-tail-weight.xml",
                     "matrices/coat-palette.xml"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "Matrix inputs changed"):
                core.stage_matrices(self.args.out.parent, pins | {name: "0"*64})
        del pins["matrices/morph-tail-weight.xml"]
        with self.assertRaisesRegex(ValueError, "Matrix inputs changed"):
            core.stage_matrices(self.args.out.parent, pins)

    def test_no_implicit_local_paths(self):
        for path in (Path("relative.json"), ROOT / "src/generated.json"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                prepare.external(path)

    def test_reviewed_inputs_cannot_repin_themselves(self):
        for name in ("template", "seven_zip", "split_receipt"):
            with self.subTest(name=name):
                path = getattr(self.args, name)
                old = path.read_bytes()
                path.write_bytes(old + b" ")
                self.rejected("Pin differs")
                path.write_bytes(old)

    def test_geometry_changed_beside_unchanged_receipt(self):
        receipt = self.args.split_receipt
        (receipt.parent / core.read(receipt)["sexes"]["female"]["triPath"]).write_bytes(b"changed")
        self.rejected("Pin differs")

    def test_swapping_both_matching_pairs_fails(self):
        a = self.args
        a.runtime, a.reader = a.reader, a.runtime
        a.runtime_receipt, a.reader_receipt = a.reader_receipt, a.runtime_receipt
        self.rejected("Wrong DLL")

    def test_unrelated_or_stale_image(self):
        self.args.runtime.write_bytes(fake_dll(b"changed"))
        self.rejected("DLL build receipt differs")

    def test_stale_or_truncated_native_inventory(self):
        receipt = self.args.runtime_receipt
        obj = core.read(receipt)
        key = next(k for k in obj["sourceSha256"] if k.endswith("/Projection.h"))
        obj["sourceSha256"][key] = "0" * 64
        core.write(receipt, obj)
        self.rejected("source inventory differs")
        del obj["sourceSha256"][key]
        core.write(receipt, obj)
        self.rejected("source inventory differs")

    def test_image_hash_and_size_alone_do_not_prove_build(self):
        core.write(self.args.runtime_receipt, core.content(self.args.runtime))
        self.rejected("CMake runtime")

    def test_stale_reader_pins(self):
        for name in ("recipeSha256", "bulletClosureSha256"):
            with self.subTest(name=name):
                record = core.read(self.args.reader_receipt)
                core.write(self.args.reader_receipt, {**record, name: "0" * 64})
                self.rejected("Reader receipt differs")
                core.write(self.args.reader_receipt, record)

    def test_matching_receipt_for_non_pe_still_fails(self):
        a = self.args
        a.reader.write_bytes(b"wrong format")
        core.write(a.reader_receipt, {**core.read(a.reader_receipt), **core.content(a.reader)})
        self.rejected("Missing PE")

    def test_revalidate_both_pins_before_packaging(self):
        pair = core.read(prepare.prepare(self.args))["runtime"]
        for path in (self.args.runtime, self.args.runtime_receipt):
            with self.subTest(name=path.name):
                old = path.read_bytes()
                path.write_bytes(old + b" ")
                with self.assertRaisesRegex(ValueError, "Pin differs"):
                    core.native_image(core.NATIVE, pair)
                path.write_bytes(old)

    def test_runtime_inventory_matches_the_private_sources(self):
        actual = {p for p in (prepare.CPP / "src").iterdir()
                  if p.suffix in {".cpp", ".h", ".hpp", ".inl"}
                  and p.name not in {"Preset.cpp", "Tool.cpp", "StockFsmpWriteAdmission.cpp"}}
        self.assertCountEqual(prepare.RUNTIME_SOURCES, actual)
        self.assertEqual({p.stem for p in actual if p.suffix == ".cpp"}, {
            "Plugin", "ActorRuntime", "MorphRuntime", "PhysicsRuntime",
            "Serialization", "Papyrus", "Lifecycle", "VRPlayerRig"})

    def test_direct_build_tracks_each_compilation_and_the_physics_model(self):
        folder = self.args.out.parent
        header = folder / "stock-vr-physics-model.h"
        header.write_bytes(b"model")
        rig = prepare.CPP / "src/VRPlayerRig.cpp"
        sources = {str(ROOT.parent / path): digest for path, digest in prepare.source_hashes().items()
                   if Path(path).suffix in (".h", ".cpp", ".hpp", ".inl")}
        sources[str(header)] = core.content(header)["sha256"]
        tools = {}
        for name in ("cl.exe", "link.exe", "IPluginInterface.h", "CommonLibSSE.lib"):
            path = folder / name
            path.write_bytes(name.encode())
            tools[str(path)] = core.content(path)["sha256"]
        build = dict(sourceSha256=sources, toolAndLibrarySha256=tools,
                     generatedPhysicsModelHeader=dict(path=str(header), sha256=sources[str(header)]))
        units = [p for p in prepare.RUNTIME_SOURCES if p.suffix == ".cpp"]
        for unit in units:
            includes = [str(header)] if unit.stem == "PhysicsRuntime" else []
            core.write(folder / f"{unit.stem}-dependencies.json",
                       {"Data": dict(Source=str(unit), Includes=includes)})
        prepare.check_direct_runtime(build, folder)
        for unit in units:
            with self.subTest(unit=unit.name):
                report = folder / f"{unit.stem}-dependencies.json"
                original = core.read(report)
                report.unlink()
                with self.assertRaisesRegex(ValueError, "omitted"):
                    prepare.check_direct_runtime(build, folder)
                core.write(report, {"Data": {**original["Data"], "Source": str(folder / unit.name)}})
                with self.assertRaisesRegex(ValueError, "different source"):
                    prepare.check_direct_runtime(build, folder)
                core.write(report, original)
        del sources[str(rig)]
        with self.assertRaisesRegex(ValueError, "source inventory"):
            prepare.check_direct_runtime(build, folder)
        sources[str(rig)] = core.content(rig)["sha256"]
        dependencies = folder / "PhysicsRuntime-dependencies.json"
        inputs = core.read(dependencies)
        inputs["Data"]["Includes"].remove(str(header))
        core.write(dependencies, inputs)
        with self.assertRaisesRegex(ValueError, "omitted"):
            prepare.check_direct_runtime(build, folder)

    def test_rc_replaces_preview_text_and_retains_exact_provider_notices(self):
        folder = self.args.out.parent
        (folder / "fomod").mkdir()
        (folder / "NOTICES").mkdir()
        xml = folder / "fomod/ModuleConfig.xml"
        xml.write_bytes(b"<config><moduleName>CLAW 0.13.0</moduleName><groups /></config>")
        (folder / "README.md").write_bytes(b"superseded source reference")
        readme = prepare.verified("readme", core.RC_README)
        files = core.release_text(folder, "0.14.0-rc1", core.pinned(readme).read_bytes())
        self.assertEqual(xml.read_bytes(), b"<config><moduleName>CLAW 0.14.0-rc1</moduleName><groups /></config>")
        text = (folder / "README.md").read_text(encoding="utf-8")
        self.assertIn("Version 0.14.0-rc1", text)
        self.assertIn("Skyrim SE 1.7.104", text)
        self.assertNotIn("superseded", text)
        self.assertNotIn("@VERSION@", text)
        self.assertEqual(len(files), 3)
        upstream = {x["file"]: x["sha256"] for x in core.read(core.STOCK / "UPSTREAM.json")}
        for name in files:
            self.assertEqual(sha256((folder / name).read_bytes()).hexdigest(),
                             upstream["upstream/" + Path(name).name])

    def test_current_instructions_require_matching_dependencies_without_an_executable_pin(self):
        folder = self.args.out.parent
        (folder / "fomod").mkdir()
        (folder / "NOTICES").mkdir()
        (folder / "fomod/ModuleConfig.xml").write_bytes(b"<config><moduleName>CLAW 0.13.0</moduleName></config>")
        core.release_text(folder, "0.15.0", core.RC_README.read_bytes())
        text = (folder / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("1.7.104", text)
        self.assertIn("SKSE and Address Library for your game version", text)
        self.assertIn("Faster HDT-SMP 4.1.1", text)
        self.assertIn("For Skyrim VR, leave both options off", text)

    def test_rc_checks_exported_version_and_reader_identity_without_loading_either_dll(self):
        fixture = run_path(str(Path(__file__).with_name("test_distribution_package.py")))["pe_fixture"]
        runtime, reader = self.args.runtime, self.args.reader
        data = bytearray(fixture())
        data[0x608:0x608 + len(reader.stem)] = reader.stem.encode()
        struct.pack_into("<I", data, 0x604, 3 << 4)
        reader.write_bytes(data)
        runtime.write_bytes(fixture())
        with self.assertRaisesRegex(ValueError, "Expected CLAW 0.14.0"):
            core.check_rc_binaries(runtime, reader)
        runtime_data = bytearray(fixture())
        struct.pack_into("<I", runtime_data, 0x604, 14 << 16)
        runtime.write_bytes(runtime_data)
        self.assertEqual(len(core.check_rc_binaries(runtime, reader)), 2)
        with self.subTest("reader without the private model switch"):
            struct.pack_into("<I", data, 0x604, 2 << 4)
            reader.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "provider-gated"):
                core.check_rc_binaries(runtime, reader)
            struct.pack_into("<I", data, 0x604, 3 << 4)
            reader.write_bytes(data)
        with self.subTest("VR hidden after SE"):
            mixed = bytearray(runtime_data)
            struct.pack_into("<I", mixed, 0x910, 0x010400F0)
            runtime.write_bytes(mixed)
            with self.assertRaisesRegex(ValueError, "SE versions only"):
                core.check_rc_binaries(runtime, reader)
            runtime.write_bytes(runtime_data)
        reader.write_bytes(runtime_data)
        with self.assertRaisesRegex(ValueError, "SKSE identity"):
            core.check_rc_binaries(runtime, reader)

    def test_damped_release_requires_matching_native_pair(self):
        fixture = run_path(str(Path(__file__).with_name("test_distribution_package.py")))["current_dll"]
        runtime, reader = self.args.runtime, self.args.reader
        for minor, patch_level in ((14, 4), (15, 3), (15, 4)):
            for target, version in ((runtime, minor << 16), (reader, patch_level << 4)):
                target.write_bytes(fixture(name=target.stem, plugin=version))
            if (minor, patch_level) == (15, 4):
                self.assertEqual(len(core.check_rc_binaries(runtime, reader, core_minor=15)), 2)
            else:
                with self.assertRaisesRegex(ValueError, "Expected"):
                    core.check_rc_binaries(runtime, reader, core_minor=15)
        for target, version in ((runtime, 15 << 16), (reader, 4 << 4)):
            for changes in (dict(edition=None), dict(edition=2), dict(edition=3), dict(edition=7),
                            dict(extended=2), dict(flags=0), dict(minimum=1), dict(version=0x01070680)):
                target.write_bytes(fixture(name=target.stem, plugin=version, **changes))
                with self.subTest(target=target.stem, changes=changes), self.assertRaisesRegex(ValueError, "SE DLL"):
                    core.check_rc_binaries(runtime, reader, core_minor=15)
            target.write_bytes(fixture(name=target.stem, plugin=version))

    def test_settling_requires_current_reader_and_distribution(self):
        fixture = run_path(str(Path(__file__).with_name("test_distribution_package.py")))["current_dll"]
        runtime, reader = self.args.runtime, self.args.reader
        for minor, patch in ((15, 5), (16, 4), (16, 5)):
            runtime.write_bytes(fixture(name=runtime.stem, plugin=minor << 16))
            reader.write_bytes(fixture(name=reader.stem, plugin=patch << 4))
            if (minor, patch) == (16, 5):
                self.assertEqual(len(core.check_rc_binaries(runtime, reader, core_minor=16)), 2)
            else:
                with self.assertRaisesRegex(ValueError, "Expected"):
                    core.check_rc_binaries(runtime, reader, core_minor=16)

    def test_zero_gravity_and_wrong_weight_cannot_replace_installer_routes(self):
        catalog = {(row["male"], variant): row for row in core.read(core.STOCK / "ROUTE-PINS.json")
                   for variant in row["variants"]}
        members, routes = {}, {}
        base = {
            f"00 Base/{core.MESH}/malebodywerewolf_0.nif":
                "839ecec85a13dc8c111a67d28e2d0e5934184e31c511c773fc50d272a065ba12",
            f"00 Base/{core.MESH}/femalebodywerewolf_0.nif":
                "06d87776d92adce245717a22d60f97ac7cb22f60ba3598cf0cbfde9fb750e3dd",
        }
        members.update({name: {"sha256": digest} for name, digest in base.items()})
        for flags in product(("off", "on"), repeat=2):
            variant = "fsmp" + "".join("-" + label for label, value in
                                        zip(("abdomen", "breast"), flags) if value == "on")
            files = routes["/".join(flags)] = {}
            for sex, xml in (("female", "CLAWAnatomyFemale.xml"), ("male", "CLAWAbdomenTrial.xml")):
                if not (row := catalog.get((sex == "male", variant))):
                    continue
                for key, path in (("xml", f"SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/{xml}"),
                                  ("nif0", f"{core.GRAVITY}/{sex}bodywerewolf_0.nif"),
                                  ("nif1", f"{core.GRAVITY}/{sex}bodywerewolf_1.nif")):
                    source = files[path] = variant + "/" + path
                    members[source] = {"sha256": row[key]}
        core.check_reader_routes(routes, members)
        damped = {p["xml"]: p["dampedXml"] for p in catalog.values() if "dampedXml" in p}
        revised = {k: {"sha256": damped[m["sha256"]]} for k, m in members.items() if k.endswith(".xml")}
        self.assertEqual(len(set(x["sha256"] for x in revised.values())), 4)
        core.check_reader_routes(routes, members | revised, core_minor=15)
        settled = {p["xml"]: p["settledXml"] for p in catalog.values() if "settledXml" in p}
        self.assertEqual(len(set(settled.values())), 4)
        current = {k: {"sha256": settled[members[k]["sha256"]]} for k in revised}
        core.check_reader_routes(routes, members | current, core_minor=16)
        for path in current:
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Unexpected motion data"):
                core.check_reader_routes(routes, members | current | {path: revised[path]}, core_minor=16)
        with self.assertRaisesRegex(ValueError, "Unexpected motion data"):
            core.check_reader_routes(routes, members | revised)
        for path in revised:
            for xml in (members[path]["sha256"], catalog[False, "fsmp-breast-zero"]["dampedXml"]):
                with self.subTest(path=path, xml=xml), self.assertRaisesRegex(ValueError, "Unexpected motion data"):
                    core.check_reader_routes(routes, members | revised | {path: {"sha256": xml}}, core_minor=15)
        for path in base:
            with self.subTest(base=path), patch.dict(members, {path: {"sha256": "f" * 64}}):
                with self.assertRaisesRegex(ValueError, "Static fallback"):
                    core.check_reader_routes(routes, members)
        for suffix, substitute in (("xml", catalog[False, "fsmp-breast-zero"]["xml"]),
                                   ("1.nif", catalog[True, "fsmp-abdomen"]["nif1"])):
            source = next(v for v in routes["off/on"].values() if v.endswith(suffix))
            with self.subTest(suffix=suffix), patch.dict(members, {source: {"sha256": substitute}}):
                with self.assertRaisesRegex(ValueError, "Unexpected motion"):
                    core.check_reader_routes(routes, members)
