"""Offline checks for isolated scene packages."""
import runpy
import unittest
from pathlib import Path

builder = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scenes/build.py"))
manifest = builder["manifest"]
validate = builder["validate_inventory"]


class ScenePackages(unittest.TestCase):
    def test_distinct_packages(self):
        scenes = [manifest(p.stem) for p in builder["SCENES"].glob("*.json")]
        self.assertTrue(scenes)
        for field in ("name", "actors"):
            values = [s[field].casefold() for s in scenes if field in s]
            self.assertEqual(len(values), len(set(values)))

    def test_shared_source_distinct_start_states(self):
        for key, disabled in (("external-coats", False), ("fsmp-binding", True)):
            scene = manifest(key)
            self.assertEqual(scene["actorsFrom"], "living-physique")
            self.assertIs(scene["initiallyDisabled"], disabled)

    def test_reject_overrides(self):
        for path in ("CLAW.esp", "SKSE/Plugins/CLAWDistribution.dll", "SKSE/Plugins/skee.ini",
                     "meshes/body.nif", "textures/coat.dds", "scripts/CLAW.pex", "../scene.json"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Unexpected scene file"):
                validate("comparison", {path: b"x"})

    def test_missing_scene_resources(self):
        for recipe in (b'{"plugin":"test_CLAWOther.esp"}', b'{"placements":[{"humanPreset":"other"}]}'):
            with self.assertRaises(ValueError):
                validate("comparison", {"test_CLAW/comparison/scene.json": recipe})


if __name__ == "__main__":
    unittest.main()
