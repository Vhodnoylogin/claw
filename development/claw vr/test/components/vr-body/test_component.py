"""Offline current-body composition checks; never manager/engine/game calls."""
from pathlib import Path
from hashlib import sha256
import importlib.util
import itertools
import json
import os
import sys
import unittest
import numpy as np

REPO = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location('claw_vr_component_build', REPO/'src/components/vr-body/build.py')
component = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(component)
SKELETON = component.ROOT / "resources/donors/skeleton.nif"


class CompositionPolicyTests(unittest.TestCase):
    def test_autotest_pins_include_each_supplier_and_forbid_the_se_reader(self):
        from tempfile import TemporaryDirectory
        from check_view import LEGACY_ALIAS, RIG, SE_READER, WORLD, autotest_pins, digest
        with TemporaryDirectory() as directory:
            roots = [Path(directory) / name for name in ('core', 'vr', 'xp32')]
            names = [WORLD + '/femalebodywerewolf_1.nif', LEGACY_ALIAS, RIG]
            files = [folder / name for folder, name in zip(roots, names)]
            for path in files:
                path.parent.mkdir(parents=True)
                path.write_bytes(path.name.encode())
            args = ({names[0]: digest(files[0])}, {LEGACY_ALIAS: digest(files[1])}, digest(files[2]))
            pins = autotest_pins(roots, *args)
            self.assertEqual(pins[:-1], [dict(path=name, real=str(path), sha256=digest(path))
                                         for name, path in zip(names, files)])
            self.assertEqual(pins[-1], dict(path=SE_READER, absent=True))
            with self.assertRaisesRegex(ValueError, 'separate physical'):
                autotest_pins([roots[0]] * 3, *args)
            for path in files:
                original = path.read_bytes()
                path.write_bytes(original + b'other profile')
                with self.subTest(path=path), self.assertRaisesRegex(ValueError, 'Wrong physical input'):
                    autotest_pins(roots, *args)
                path.write_bytes(original)

    def test_static_profile_uses_the_installed_rig_and_excludes_the_se_reader(self):
        from tempfile import TemporaryDirectory
        from check_view import digest, static_winners
        with TemporaryDirectory() as folder:
            root = Path(folder)
            rig = 'Meshes/Actors/WerewolfBeast/Character Assets/skeleton.nif'
            winners = {rig: digest(SKELETON)}
            (root / rig).parent.mkdir(parents=True)
            (root / rig).write_bytes(SKELETON.read_bytes())
            static_winners(root, winners)
            reader = root / 'SKSE/Plugins/CLAWStockFsmpMatrixReader.dll'
            reader.parent.mkdir(parents=True)
            reader.touch()
            with self.assertRaisesRegex(ValueError, 'SE reader'):
                static_winners(root, winners)
            reader.unlink()
            (root / rig).write_bytes(SKELETON.read_bytes() + b'other rig')
            with self.assertRaisesRegex(ValueError, 'overridden .*skeleton.nif'):
                static_winners(root, winners)

    def test_installed_profile_refuses_split_roots_or_an_unknown_player(self):
        from types import SimpleNamespace
        from check_view import installed_profile
        for sex, body in ((None, REPO), ('female', REPO.parent)):
            args = SimpleNamespace(player_sex=sex, core=REPO, body=body)
            with self.subTest(sex=sex), self.assertRaisesRegex(ValueError, 'one resolved Data tree'):
                installed_profile(args, {}, {})

    def test_fixed_profile_alias_must_match_the_intended_player(self):
        from tempfile import TemporaryDirectory
        from check_view import LEGACY_ALIAS, digest, player_alias, resource_paths
        with TemporaryDirectory() as directory:
            root = Path(directory)
            mesh = root / LEGACY_ALIAS
            with self.assertRaisesRegex(ValueError, 'Missing player'):
                player_alias(root, 'male', {})
            mesh.parent.mkdir(parents=True)
            mesh.write_bytes(b'female')
            expected = {resource_paths('female', 1): digest(mesh), resource_paths('male', 1): '0' * 64}
            self.assertEqual(player_alias(root, 'female', expected)['sex'], 'female')
            with self.assertRaisesRegex(ValueError, 'Wrong player'):
                player_alias(root, 'male', expected)

    def test_model_visibility_requires_exact_names_and_complete_ancestry(self):
        from check_view import visibility
        rows = [dict(name=name, state=state, complete=True, viewerVisible=True, inspectionVisible=state == 'visible')
                for name, state in (('head', 'hidden'), ('claws', 'visible'))]
        sample = dict(scope='nif-file', runtimeEvaluated=False, respectFileVisibility=True, showFileHidden=False,
                      complete=True, shapes=rows)
        self.assertEqual(visibility(sample, {'head'}), {'claws'})
        with self.assertRaises(ValueError):
            visibility(sample, {'claws'})
        for invalid in (dict(complete=False), dict(runtimeEvaluated=True), dict(respectFileVisibility=False),
                        dict(showFileHidden=True), dict(shapes=[*rows, rows[0]])):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                visibility({**sample, **invalid}, {'head'})
        for change in (dict(state='unknown'), dict(complete=False), dict(viewerVisible=False),
                       dict(inspectionVisible=True)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                visibility({**sample, 'shapes': [{**rows[0], **change}, rows[1]]}, {'head'})

    def test_core_skeleton_matches_both_vr_profiles(self):
        digest = component.resource.sha256(SKELETON)
        for name in ("current-010.json", "current-014-chest.json"):
            with self.subTest(profile=name):
                self.assertEqual(component.resource.read_json(component.RESOURCES / name)["skeletonSha256"], digest)

    def test_namespace_separates_every_sex_endpoint_from_world_assets(self):
        paths = {component.resource_paths(s, e) for s in ('male', 'female') for e in (None, 0, 1)}
        self.assertEqual(len(paths), 6)
        self.assertTrue(all('/CLAW/FirstPerson/' in p and 'Character Assets' not in p for p in paths))
        for sex in ('male', 'female'):
            self.assertTrue(component.bodytri_path(sex).startswith('actors\\werewolfbeast\\claw\\firstperson\\'))
        for sex, endpoint in [('unknown', 0), ('male', True), ('female', 2)]:
            with self.assertRaises(ValueError): component.resource_paths(sex, endpoint)

    def test_affine_box_encloses_all_corners_not_just_symmetric_endpoints(self):
        matrices = np.asarray([[[[1., -.3, .5, 2], [-.2, 1, .1, -1], [0, 0, 1, .5]],
                                [[.5, .1, 0, -.5], [0, .3, 0, 1], [.2, 0, 1, 0]]]])
        vertices = np.asarray([[1., 2, 3], [-3., .5, 2]])
        fields = [np.asarray([[.4, -.7, 1], [1, .2, -.3]]), np.asarray([[-1, .1, -.5], [-.6, -.8, 1]])]
        bound = component.affine_box_bound(matrices, vertices, fields)
        for corner in itertools.product((0, 1), repeat=2):
            points = vertices + sum((a*b for a, b in zip(corner, fields)), np.zeros_like(vertices))
            actual = np.einsum('pvij,vj->pvi', matrices[..., :3], points) + matrices[..., 3]
            self.assertLessEqual(float(np.linalg.norm(actual, axis=-1).max()), bound)

    def test_affine_bound_includes_translation_and_zero_padding(self):
        zero = np.zeros((1, 1, 3, 4)); vertices = np.zeros((1, 3))
        self.assertGreater(component.affine_box_bound(zero, vertices, []), 0)
        zero[0, 0, :, 3] = [3, 4, 0]
        self.assertGreaterEqual(component.affine_box_bound(zero, vertices, []), 5)

    def test_nonfinite_or_wrong_vertex_directions_reject(self):
        matrix = np.zeros((1, 2, 3, 4)); vertices = np.zeros((2, 3))
        for field in [np.full((2, 3), np.nan), np.zeros((1, 3))]:
            with self.assertRaises(ValueError): component.affine_box_bound(matrix, vertices, [field])

    def test_unqualified_reference_path_cannot_be_a_world_bodytri(self):
        with self.assertRaisesRegex(ValueError, 'namespace'):
            component.namespace_bodytri(b'', 'source.tri', 'actors\\werewolfbeast\\character assets\\malebodywerewolf.tri')

    def test_complete_field_tuple_map_cannot_silently_omit_directions(self):
        field = np.ones((2, 3)); other = np.zeros((2, 3))
        got = component.shape_fields({('body', 'new-current-morph'): field, ('head', 'another'): other}, 'body')
        self.assertEqual(len(got), 1); np.testing.assert_array_equal(got[0], field)

    def test_protected_cards_stay_whole_without_touching_other_cards(self):
        faces = np.asarray([[0, 1, 2], [1, 3, 2], [4, 5, 6]])
        protected = np.asarray([True, False, False, False, False, False, False])
        got = component.protect_selection(faces, np.ones(3, bool), protected, True)
        np.testing.assert_array_equal(got, [False, False, True])
        surface = component.protect_selection(faces, np.ones(3, bool), protected, False)
        np.testing.assert_array_equal(surface, [False, True, True])


@unittest.skipUnless(os.environ.get('CLAW_VR_COMPONENT_ROOT'), 'Explicit built component candidate required')
class NativeCurrentCompositionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(os.environ['CLAW_VR_COMPONENT_ROOT'])
        cls.manifest = component.resource.read_json(cls.root/'install-manifest.json')
        cls.core_chest_split = cls.manifest['sourceVersion'] in component.vr_dispatch.SPLIT_CORES
        profile_name = 'current-014-chest.json' if cls.core_chest_split else 'current-010.json'
        cls.profile = component.resource.read_json(component.RESOURCES/profile_name)
        cls.male_anatomy_hidden = cls.manifest.get('maleAnatomy') == 'hidden'
        cls.api, _, cls.Trip, _ = component.resource.dependencies(Path(os.environ['CLAW_VR_COMPONENT_PYNIFLY']), Path(os.environ['CLAW_VR_COMPONENT_MORPHBENCH']))
        cls.skeleton = cls.api.NifFile(str(SKELETON))
        cls.head = component.resource.head_descendant_names(cls.skeleton, component.isolation.HEAD)

    def test_six_real_resources_match_manifest_and_namespace(self):
        manifest = self.manifest
        self.assertEqual(len(manifest['files']), 6)
        self.assertEqual(manifest['worldOverrides'], [])
        self.assertFalse(manifest['nativeDispatchQualified'])
        self.assertFalse(manifest['defaultInstallEnabled'])
        for rel, digest in manifest['files'].items():
            self.assertEqual(component.resource.sha256(self.root/'resources'/rel), digest)
        for sex in ('female', 'male'):
            tri = self.root/'resources'/component.resource_paths(sex)
            for endpoint in (0, 1):
                with self.subTest(sex=sex, endpoint=endpoint):
                    path = self.root/'resources'/component.resource_paths(sex, endpoint)
                    component.require_static_nif(path.read_bytes())
                    nif = self.api.NifFile(str(path))
                    receipt = component.verify_first_person(nif, self.Trip, tri, sex, self.profile, self.head,
                                                            male_anatomy_hidden=self.male_anatomy_hidden)
                    self.assertEqual(receipt['visibleHeadSubtreeWeights'], 0)
                    self.assertEqual(receipt['publicMorphCount'], self.profile['publicMorphCount'][sex])

    def test_exterior_fur_only_changes_backface_rendering(self):
        report = component.resource.read_json(self.root/'build-report.json')
        source = self.manifest['sourceVersion']
        if source not in component.vr_dispatch.EXTERIOR_FUR_CORES:
            self.assertNotIn('exteriorFurShaders', report)
            return
        pack = component.core_archive.open_tools(component.core_archive.PACKAGER.with_name('package_vr.py'))
        for sex in ('female', 'male'):
            name = component.resource_paths(sex, 1)
            path = self.root/'resources'/name
            data = path.read_bytes()
            self.assertEqual(sha256(data).hexdigest(), pack.resource_pins(source)[name])
            self.assertEqual(data, (self.root/'resources'/component.resource_paths(sex, 0)).read_bytes())
            if sex == 'male':
                self.assertEqual(sha256(data).hexdigest(), pack.PINS[name])
                continue
            model = self.api.NifFile(str(path))
            previous = component.head_split.Nif(data)
            self.assertEqual(set(report['exteriorFurShaders']), set(component.VIEW_FUR))
            for layer, owner in report['exteriorFurShaders'].items():
                shape = model.shape_dict[layer]
                self.assertEqual(shape.shader.id, owner)
                self.assertEqual(shape.shader.properties.Alpha, 1.)
                self.assertEqual(shape.shader.properties.Shader_Flags_2, 0x8001)
                block = bytearray(previous.blocks[owner])
                block[20] |= 0x10
                previous.blocks[owner] = bytes(block)
            self.assertEqual(sha256(previous.bytes()).hexdigest(), pack.PINS[name])
            with self.assertRaisesRegex(ValueError, 'material'):
                component.exterior_fur(data, model)

    def test_actual_new_split_preserves_current_tri_material_uv_and_skin(self):
        report = component.resource.read_json(self.root/'build-report.json')
        for sex in ('female', 'male'):
            name = sex+'bodywerewolf_0.nif'
            if 'staticCore' in report:
                self.assertEqual(report['staticCore']['motion'], 'off/off')
                self.assertEqual(report['selectedBodySha256'], self.profile['inputSha256'])
                source = Path(os.environ['CLAW_VR_SOURCE_BODY'])/name
                for file, digest in report['selectedBodySha256'].items():
                    self.assertEqual(component.resource.sha256(source.parent/file), digest)
            else:
                source = next(Path(p) for p in report['inputSha256'] if Path(p).name == name)
            tri = source.with_name(sex+'bodywerewolf.tri')
            nif = self.api.NifFile(str(source)); raw = self.Trip.from_filepath(str(tri)).shapes
            fields, _ = component.morph_quality.decode_fields(tri.read_bytes(), raw, {s.name: len(s.verts) for s in nif.shapes})
            plan, _ = component.anatomical_plan(nif, fields, self.head, self.profile['protectedMorphs'][sex],
                                                core_chest_split=self.core_chest_split)
            receipt = component.head_split.verify(self.api, self.Trip, source, self.root/sex/'split.nif', tri, self.root/sex/'split.tri', plan)
            self.assertEqual(receipt['publicMorphCount'], self.profile['publicMorphCount'][sex])
            self.assertTrue(all(row['exactMaterialsBindsUvNormals'] for row in receipt['shapes'].values()))

    def test_hiding_retained_torso_is_rejected_on_actual_candidate(self):
        sex = 'female'; tri = self.root/'resources'/component.resource_paths(sex)
        nif = self.api.NifFile(str(self.root/'resources'/component.resource_paths(sex, 0)))
        shape = 'body_CLAWChest' if self.core_chest_split else 'body'
        nif.shape_dict[shape].flags |= component.resource.HIDDEN
        with self.assertRaisesRegex(ValueError, 'visibility'):
            component.verify_first_person(nif, self.Trip, tri, sex, self.profile, self.head)

    def test_rejects_male_anatomy_with_wrong_visibility(self):
        sex = 'male'; tri = self.root/'resources'/component.resource_paths(sex)
        nif = self.api.NifFile(str(self.root/'resources'/component.resource_paths(sex, 0)))
        nif.shape_dict['genitals'].flags ^= component.resource.HIDDEN
        with self.assertRaisesRegex(ValueError, 'visibility'):
            component.verify_first_person(nif, self.Trip, tri, sex, self.profile, self.head,
                                          male_anatomy_hidden=self.male_anatomy_hidden)


if __name__ == '__main__': unittest.main()
