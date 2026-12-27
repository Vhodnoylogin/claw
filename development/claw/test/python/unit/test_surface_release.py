"""Real frozen assets and packaging boundaries, without a game or installation."""
import importlib.util
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'src/python/build-tools'))
import matrix_parts
import surface_edits as edit
spec=importlib.util.spec_from_file_location('core_candidate',ROOT/'src/python/build-tools/build-core-candidate.py')
package=importlib.util.module_from_spec(spec);spec.loader.exec_module(package)
spec=importlib.util.spec_from_file_location('matrix_candidate',ROOT/'src/python/build-tools/build-matrix-candidate.py')
candidate=importlib.util.module_from_spec(spec);spec.loader.exec_module(candidate)
BASE=ROOT/'target/references/releases/0.6.2.0/base/Meshes/Actors/WerewolfBeast/Character Assets'
RECIPE=ROOT/'resources/recipes/surface-repair-v1.json'


class SurfaceRelease(unittest.TestCase):

    def test_legacy_candidate_pins_every_part_used_for_the_v1_export(self):
        hashes = package.source_hashes()
        index = ROOT / matrix_parts.CONFIG / matrix_parts.MORPH
        names = {ref.attrib['name'] for ref in ET.parse(index).iter('Part')}
        self.assertTrue(names)
        paths = {f'{matrix_parts.CONFIG}/matrices/{name}.xml' for name in names}
        self.assertEqual({path for path in hashes if '/matrices/' in path}, paths)
        for path in paths | {'src/python/build-tools/matrix_parts.py', index.relative_to(ROOT).as_posix()}:
            self.assertEqual(hashes[path], edit.sha((ROOT/path).read_bytes()))

    def test_matrix_candidate_includes_shared_core_and_runtime_sources(self):
        files = candidate.native_sources()
        folder = 'claw/src/cpp/'
        units = files[folder + 'runtime-sources.txt'].decode().splitlines()
        for name in ['claw/CMakeLists.txt', 'common part/src/CMakeLists.txt', 'common part/include/Projection.h',
                     'common part/src/Projection.inl', 'common part/src/SourceBinding.inl', 'common part/include/MatrixKernel.h',
                     'common part/src/MatrixKernel.cpp', *(folder + unit for unit in units)]:
            self.assertEqual(files[name], (ROOT.parent/name).read_bytes())
        for family in ('CBBE', '3BA'):
            index = ET.fromstring(candidate.profiles(family))
            self.assertEqual(index.attrib['schemaVersion'], '2')
            self.assertTrue(index.findall('.//Part'))
            self.assertIsNone(index.find('.//Rule'))

    def test_no_overwriting_or_input_descendant(self):
        for output in (BASE,BASE/'new'):
            with self.assertRaisesRegex(ValueError,'New external'):
                edit.build(BASE,RECIPE,output)


    def test_family_selection_keeps_rules_and_explicit_sex_defaults(self):
        original=matrix_parts.load(ROOT / matrix_parts.CONFIG / matrix_parts.MORPH)
        for family in ('CBBE','3BA'):
            root=ET.fromstring(package.family_xml(family))
            self.assertEqual(root.attrib['schemaVersion'],'1')
            self.assertIsNone(root.find('.//Part'))
            self.assertEqual([(p.attrib,[r.attrib for r in p]) for p in root.findall('Profile')],
                             [(p.attrib,[r.attrib for r in p]) for p in original.findall('Profile')])
            d=root.find('Defaults')
            self.assertEqual(d.attrib['male'],'CLAW.HIMBO.5.8.Geometry1')
            self.assertEqual(d.attrib['female'],{'CBBE':'CLAW.CBBE.2.0.3.Geometry1','3BA':'CLAW.3BA.2.48.Geometry1'}[family])

    def test_package_paths_refuse_escape(self):
        for p in ('../bad','/bad','C:/bad','a\\bad'):
            with self.assertRaises(ValueError):package.destination(p)

if __name__=='__main__':unittest.main()
