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


ROOT = Path(__file__).resolve().parents[2] / "claw"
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
        self.assertEqual(prepare.SPLIT_COMMIT, record["sourceSplitCommit"])
        self.assertEqual(prepare.PREFIX, core.pinned(record["readmePrefix"]))
        self.assertTrue(prepare.PREFIX.read_bytes().endswith(b"\n\n"))
        for name, key in ((core.NATIVE, "runtime"), (core.READER, "stockFsmpReader")):
            core.native_image(name, record[key])
        with self.assertRaisesRegex(ValueError, "fresh"):
            prepare.prepare(self.args)
        self.assertEqual(saved, out.read_bytes())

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

    def test_direct_build_tracks_the_rig_header_and_the_compiled_physics_model(self):
        folder = self.args.out.parent
        header = folder / "stock-vr-physics-model.h"
        header.write_bytes(b"model")
        rig = prepare.CPP / "src/VRPlayerRig.inl"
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
        inputs = dict(Source=str(prepare.CPP / "src/Plugin.cpp"), Includes=[str(header), str(rig)])
        dependencies = folder / "Plugin-dependencies.json"
        core.write(dependencies, {"Data": inputs})
        prepare.check_direct_runtime(build, folder)
        del sources[str(rig)]
        with self.assertRaisesRegex(ValueError, "source inventory"):
            prepare.check_direct_runtime(build, folder)
        sources[str(rig)] = core.content(rig)["sha256"]
        inputs["Includes"].remove(str(header))
        core.write(dependencies, {"Data": inputs})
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
        self.assertNotIn("superseded", text)
        self.assertNotIn("@VERSION@", text)
        self.assertEqual(len(files), 3)
        upstream = {x["file"]: x["sha256"] for x in core.read(core.STOCK / "UPSTREAM.json")}
        for name in files:
            self.assertEqual(sha256((folder / name).read_bytes()).hexdigest(),
                             upstream["upstream/" + Path(name).name])

    def test_rc_checks_exported_version_and_reader_identity_without_loading_either_dll(self):
        fixture = run_path(str(Path(__file__).with_name("test_distribution_package.py")))["pe_fixture"]
        runtime, reader = self.args.runtime, self.args.reader
        data = bytearray(fixture())
        data[0x608:0x608 + len(reader.stem)] = reader.stem.encode()
        reader.write_bytes(data)
        runtime.write_bytes(fixture())
        with self.assertRaisesRegex(ValueError, "Expected CLAW 0.14.0"):
            core.check_rc_binaries(runtime, reader)
        runtime_data = bytearray(fixture())
        struct.pack_into("<I", runtime_data, 0x604, 14 << 16)
        runtime.write_bytes(runtime_data)
        self.assertEqual(len(core.check_rc_binaries(runtime, reader)), 2)
        reader.write_bytes(runtime_data)
        with self.assertRaisesRegex(ValueError, "SKSE identity"):
            core.check_rc_binaries(runtime, reader)

    def test_zero_gravity_and_wrong_weight_cannot_replace_installer_routes(self):
        catalog = {(row["male"], variant): row for row in core.read(core.STOCK / "ROUTE-PINS.json")
                   for variant in row["variants"]}
        members, routes = {}, {}
        for flags in product(("off", "on"), repeat=3):
            variant = "fsmp" + "".join("-" + label for label, value in
                                        zip(("tail", "abdomen", "breast"), flags) if value == "on")
            files = routes["/".join(flags)] = {}
            for sex, xml in (("female", "CLAWAnatomyFemale.xml"), ("male", "CLAWAbdomenTrial.xml")):
                if not (row := catalog.get((sex == "male", variant))):
                    continue
                for key, path in (("xml", f"SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/{xml}"),
                                  ("nif0", f"{core.MESH}/{sex}PlayerWerewolf_0.nif"),
                                  ("nif1", f"{core.MESH}/{sex}PlayerWerewolf_1.nif")):
                    source = files[path] = variant + "/" + path
                    members[source] = {"sha256": row[key]}
        core.check_reader_routes(routes, members)
        for suffix, substitute in (("xml", catalog[False, "fsmp-breast-zero"]["xml"]),
                                   ("1.nif", catalog[True, "fsmp-abdomen"]["nif1"])):
            source = next(v for v in routes["off/off/on"].values() if v.endswith(suffix))
            with self.subTest(suffix=suffix), patch.dict(members, {source: {"sha256": substitute}}):
                with self.assertRaisesRegex(ValueError, "Unexpected motion"):
                    core.check_reader_routes(routes, members)
