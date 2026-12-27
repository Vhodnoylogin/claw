"""Actual serialized motion selections and independent resource admission checks."""
import copy
import json
from pathlib import Path
import struct
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET

import test_source_package as base

ROOT = Path(__file__).resolve().parents[3] / "claw"
sys.path.insert(0, str(ROOT / 'src/python/physics'))
import fsmp_motion
import breast_gravity


def body_fixture(sex, marker=b'', geometry_tri=False, optional_shape=False):
    """Synthetic opaque geometry; actual existing producer adds the hook."""
    types = ['NiNode', 'NiStringExtraData', 'BSTriShape', 'BSShaderTextureSet']
    strings = [b'Scene Root', b'BODYTRI', ('Actors/WerewolfBeast/Character Assets/' + sex + 'bodywerewolf.tri').encode()]
    root = struct.pack('<II', 0, 0) if geometry_tri else struct.pack('<III', 0, 1, 1)
    geometry = struct.pack('<III', 0, 1, 1) + b'original geometry/skin' + marker if geometry_tri else b'original geometry/skin' + marker
    blocks = [root + b'original opaque root tail', struct.pack('<II', 1, 2), geometry]
    indices = [0, 1, 2]
    if optional_shape:
        if not geometry_tri:
            blocks[2] = struct.pack('<I', 0) + geometry
        strings.append(b'genitals')
        blocks.append(struct.pack('<IIII', len(strings)-1, 0, 0xffffffff, 0x08) + b'opaque optional shape')
        indices.append(2)
    for name in sorted(fsmp_motion.materials.DIFFUSES):
        slots = [(fsmp_motion.materials.BASE + name).encode(), b'shared-normal', *([b''] * 7)]
        blocks.append(struct.pack('<I', 9) + b''.join(struct.pack('<I', len(s)) + s for s in slots)); indices.append(3)
    sized = lambda data: struct.pack('<I', len(data)) + data
    return (b'Gamebryo File Format, Version 20.2.0.7\n' + struct.pack('<IBIII', 0x14020007, 1, 12, len(blocks), 100) + b'\0\0\0'
            + struct.pack('<H', len(types)) + b''.join(sized(t.encode()) for t in types)
            + struct.pack('<' + str(len(indices)) + 'H', *indices) + struct.pack('<' + str(len(blocks)) + 'I', *map(len, blocks))
            + struct.pack('<II', len(strings), max(map(len, strings))) + b''.join(sized(s) for s in strings)
            + struct.pack('<I', 0) + b''.join(blocks) + struct.pack('<II', 1, 0))


def abdomen_body_fixture(sex, *, motion=False, marker=b''):
    """Synthetic body metadata matching the reviewed NIF parent and skin routes."""
    nif = fsmp_motion.Nif(body_fixture(sex))
    nif.type_names.extend(('BSDismemberSkinInstance',))
    spine = len(nif.blocks)
    driver = spine + 1
    children = struct.pack('<III', 1, driver, 0) if motion else bytes(8)
    nif.append('NiNode', struct.pack('<II', nif.name('NPC Spine [Spn0]'), 0) + bytes(64) + children)
    if motion:
        nif.append('NiNode', struct.pack('<II', nif.name('CLAW Belly Motion'), 0) + bytes(72))
    for shape in ('body', 'fur_belly'):
        bones = (spine, driver) if motion else (spine,)
        skin = nif.append('BSDismemberSkinInstance', struct.pack('<4I', 0, 0, 0, len(bones))
                          + struct.pack(f'<{len(bones)}I', *bones))
        model = struct.pack('<I', nif.name(shape)) + bytes(84) + struct.pack('<I', skin) + marker
        if shape == 'body':
            nif.blocks[2] = model
        else:
            nif.append('BSTriShape', model)
    return nif.bytes()


def abdomen_rig_fixture():
    root = ET.fromstring(fsmp_motion.render_xml())
    for item in list(root):
        if item.get('name', item.get('bodyB')) not in ('Tails', 'TailBone01'):
            root.remove(item)
    parent = root.find("bone[@name='Tails']")
    driver = root.find("bone[@name='TailBone01']")
    joint = root.find('generic-constraint')
    parent.set('name', 'NPC Spine [Spn0]')
    driver.set('name', 'CLAW Belly Motion')
    joint.set('bodyA', 'NPC Spine [Spn0]')
    joint.set('bodyB', 'CLAW Belly Motion')
    driver.find('gravity-factor').text = '1'
    return ET.tostring(root, encoding='utf-8')


class MotionFomodTests(unittest.TestCase):
    def setUp(self):
        # Reuse the existing packaging fixture without inheriting/rerunning its suites.
        self.fixture = base.SourcePackageTests()
        self.fixture.setUp(); self.addCleanup(self.fixture.doCleanups)
        self.f, self.package = self.fixture, base.package
        for name in self.package.MOTION_SOURCES:
            self.f.write(name, (ROOT / name).read_bytes())
        subprocess.run(['git', '-C', str(self.f.root), 'add', '--all'], check=True)
        for sex in ('male', 'female'):
            for weight in (0, 1): self.f.write('target/bodies/' + sex + 'bodywerewolf_' + str(weight) + '.nif', body_fixture(sex))
        self.receipts = self.prepare_motion()

    def pin(self, path):
        data = Path(path).read_bytes()
        return {'path': str(path), 'bytes': len(data), 'sha256': self.package.sha(data)}

    def prepare_motion(self, *, breast=True):
        resources = {sex + str(weight): self.pin(self.f.bodies / (sex + 'bodywerewolf_' + str(weight) + '.nif'))
                     for sex in ('male', 'female') for weight in (0, 1)}
        skeleton = self.f.write('target/motion-input/skeleton.nif', b'Synthetic pinned XP32 input, not an actual skeleton')
        resources['skeleton'] = self.pin(skeleton)
        # A legitimate builder can live in a separate checkout with identical rig source.
        rig_source = self.package.FSMP_RIG_SOURCE.as_posix()
        sources = [self.pin((ROOT if name == rig_source else self.f.root) / name)
                   for name in sorted(self.package.MOTION_SOURCES)]
        result = {}
        for provider in ('cbpc', 'fsmp'):
            folder = self.f.root / ('target/motion-' + provider)
            files = {name: ('# original synthetic motion fixture ' + name + '\n').encode() for name in self.package.CBPC_FILES} if provider == 'cbpc' else {}
            if provider == 'fsmp':
                for sex in ('male', 'female'):
                    xml = self.package.MOTION_XML + sex.title() + '.xml'
                    files[xml] = fsmp_motion.render_xml(breast and sex == 'female')
                    for weight in (0, 1):
                        raw = (self.f.bodies / (sex + 'bodywerewolf_' + str(weight) + '.nif')).read_bytes()
                        adapted, _ = fsmp_motion.materials.adapt_nif(raw)
                        hooked, _ = fsmp_motion.bind_nif(adapted, xml)
                        for route in ('bodywerewolf', 'PlayerWerewolf'):
                            files[self.package.MESH + '/' + sex + route + '_' + str(weight) + '.nif'] = hooked
            files['README.txt'] = b'Synthetic builder receipt; no actual provider/game qualification.'
            for name, data in files.items(): self.f.write(str((folder / 'package' / name).relative_to(self.f.root)), data)
            report = {'schemaVersion': 1, 'provider': provider,
                      'status': 'built-offline-motion-adapter-runtime-pending' if provider == 'cbpc' else 'built-offline-FSMP-motion-runtime-pending',
                      'collisionResponseEnabled': False, 'resources': copy.deepcopy(resources), 'sourceInputs': sources,
                      'runtimeQualified': False, 'files': [{'path': name, 'bytes': len(data), 'sha256': self.package.sha(data)} for name, data in files.items()]}
            path = folder / 'report.json'; path.write_bytes(self.package.encoded(report)); result[provider] = path
        return result

    def arguments(self, output='motion'):
        return dict(self.f.arguments(output=output), fsmp_motion_build=self.receipts['fsmp'])

    def mutate_report(self, provider, callback):
        path = self.receipts[provider]; report = json.loads(path.read_bytes()); callback(report)
        path.write_bytes(self.package.encoded(report))

    def prepare_abdomen(self):
        self.f.write(self.package.ABDOMEN_BUILD_SOURCE, (ROOT / self.package.ABDOMEN_BUILD_SOURCE).read_bytes())
        subprocess.run(['git', '-C', str(self.f.root), 'add', self.package.ABDOMEN_BUILD_SOURCE], check=True)
        folder = 'target/abdomen-test-input/'
        xml = abdomen_rig_fixture()
        self.f.write(folder + 'gravity/' + self.package.ABDOMEN_XML, xml)
        report = {'schema': 'claw-abdomen-gravity-trial/1', 'endpoints': {}, 'overlays': {'gravity': {
            'destination': self.package.ABDOMEN_XML, 'sha256': self.package.sha(xml)}}}
        for sex in ('male', 'female'):
            tri_name = f'{sex}bodywerewolf.tri'
            tri = (self.f.bodies / tri_name).read_bytes()
            self.f.write(folder + 'shared/' + self.package.MESH + '/' + tri_name, tri)
            for weight in (0, 1):
                name = f'{sex}bodywerewolf_{weight}.nif'
                marker = b'weight endpoint 1' if sex == 'male' and weight == 1 else b''
                original = abdomen_body_fixture(sex, marker=marker)
                self.f.write('target/bodies/' + name, original)
                hooked, _ = fsmp_motion.bind_nif(abdomen_body_fixture(sex, motion=True, marker=marker),
                                                  self.package.ABDOMEN_XML)
                self.f.write(folder + 'shared/' + self.package.MESH + '/' + name, hooked)
                report['endpoints'][name] = {'sourceSha256': self.package.sha(original),
                                               'nifSha256': self.package.sha(hooked),
                                               'triSha256': self.package.sha(tri)}
        self.receipts = self.prepare_motion(breast=False)
        return self.f.write(folder + 'trial.json', self.package.encoded(report))

    def test_tail_and_abdomen_select_independent_verified_model_and_xml_routes(self):
        abdomen = self.prepare_abdomen()
        result = self.package.build(**self.arguments(), fsmp_abdomen_build=abdomen)
        entries = self.package.read_zip(Path(result['archive']).read_bytes())
        self.assertEqual(len(result['selections']), 80)
        self.assertEqual({row['physics'] for row in result['selections']},
                         {'none', 'fsmp', 'fsmp-abdomen', 'fsmp-tail-abdomen'})
        config = ET.fromstring(entries['fomod/ModuleConfig.xml'])
        groups = config.findall("installSteps/installStep[@name='Werewolf motion']/optionalFileGroups/group")
        self.assertEqual([group.get('name') for group in groups], ['Tail motion', 'Abdomen motion'])
        for row in result['selections']:
            planned = {item['path']: item['source'] for item in row['files']}
            mode = row['physics']
            expected_prefix = ('00 Base/' if mode == 'none' else self.package.FSMP_PREFIX
                               if mode == 'fsmp' else self.package.ABDOMEN_PREFIX)
            for sex in ('male', 'female'):
                for weight in (0, 1):
                    actual = planned[f'{self.package.MESH}/{sex}bodywerewolf_{weight}.nif']
                    selected_weight = weight if sex == 'male' else 0
                    self.assertEqual(actual, f'{expected_prefix}{self.package.MESH}/{sex}bodywerewolf_{selected_weight}.nif')
                    self.assertEqual(actual, planned[f'{self.package.MESH}/{sex}PlayerWerewolf_{weight}.nif'])
            self.assertEqual((self.package.MALE_MOTION_XML in planned, self.package.FEMALE_MOTION_XML in planned),
                             (mode == 'fsmp',) * 2)
            self.assertEqual(self.package.ABDOMEN_XML in planned, mode in self.package.ABDOMEN_MOTION_PREFIXES)
            if self.package.ABDOMEN_XML in planned:
                xml = ET.fromstring(entries[planned[self.package.ABDOMEN_XML]])
                self.assertIsNotNone(xml.find("bone[@name='CLAW Belly Motion']"))
                self.assertEqual(xml.find("bone[@name='TailBone05']") is not None, mode == 'fsmp-tail-abdomen')
                self.assertFalse(any('Breast' in bone.get('name', '') for bone in xml.findall('bone')))
        self.assertEqual(sum(name.endswith('.nif') for name in entries), 9)
        self.assertFalse(result['motionProviders']['fsmp']['abdomenProfiles']['runtimeQualified'])
        both = self.package.ABDOMEN_MOTION_PREFIXES['fsmp-tail-abdomen'] + self.package.ABDOMEN_XML
        with self.assertRaisesRegex(ValueError, 'Combined FSMP configuration'):
            self.package.selection_audit(entries | {both: abdomen_rig_fixture()})

    def test_abdomen_rejects_changed_source_or_resealed_wrong_attachment(self):
        receipt = self.prepare_abdomen()
        report = json.loads(receipt.read_bytes())
        name = 'femalebodywerewolf_0.nif'
        model = receipt.parent / 'shared' / self.package.MESH / name
        changed = model.read_bytes().replace(b'CLAW Belly Motion', b'CLAW Belly MotioX')
        self.assertNotEqual(model.read_bytes(), changed)
        model.write_bytes(changed)
        with self.assertRaisesRegex(ValueError, 'does not match its source receipt'):
            self.package.build(**self.arguments(), fsmp_abdomen_build=receipt)
        report['endpoints'][name]['nifSha256'] = self.package.sha(changed)
        receipt.write_bytes(self.package.encoded(report))
        with self.assertRaisesRegex(ValueError, 'source shapes, skeleton and materials'):
            self.package.build(**self.arguments(), fsmp_abdomen_build=receipt)

    def test_core_hides_anatomy_in_both_motion_options_and_both_armor_routes(self):
        male = body_fixture('male', optional_shape=True)
        for weight in (0, 1):
            self.f.write(f'target/bodies/malebodywerewolf_{weight}.nif', male)
        self.receipts = self.prepare_motion()
        result = self.package.build(**self.arguments())
        entries = self.package.read_zip(Path(result['archive']).read_bytes())
        name = self.package.MESH + '/malebodywerewolf_0.nif'
        originals = {'00 Base/' + name: fsmp_motion.materials.adapt_nif(male)[0],
                     self.package.FSMP_PREFIX + name: (self.receipts['fsmp'].parent / 'package' / name).read_bytes()}
        self.assertEqual(set(result['optionalAnatomyVisibilityEdits']), set(originals))
        for member, original in originals.items():
            saved = entries[member]
            record = result['optionalAnatomyVisibilityEdits'][member]
            offset = record['edit']['offset']
            self.assertEqual(record['sourceSha256'], self.package.sha(original))
            self.assertEqual(record['sha256'], self.package.sha(saved))
            self.assertEqual(saved, original[:offset] + b'\x09' + original[offset+1:])
        for row in result['selections']:
            routed = [value for value in row['files'] if value['path'].endswith('.nif')
                      and value['path'].split('/')[-1].startswith('male')]
            self.assertEqual(len(routed), 4)
            expected = (self.package.FSMP_PREFIX if row['physics'] == 'fsmp' else '00 Base/') + name
            self.assertTrue(all(value['source'] == expected for value in routed))

    def test_forty_actual_plans_are_exclusive_and_share_matrices_tris_native(self):
        self.assertEqual(self.package.CBPC_FILES, {'SKSE/Plugins/' + name for name in
                         ('CBPCMasterConfig_CLAWMotion.txt', 'CBPConfig_CLAWMotion.txt',
                          'CBPCMasterConfig_CLAWBreastMotion.txt', 'CBPConfig_CLAWBreastMotion.txt')})
        result = self.package.build(**self.arguments())
        self.assertEqual(len(result['selections']), 40)
        self.assertEqual({(r['maleFamily'], r['family'], r['obody'], r['physics']) for r in result['selections']},
                         {(m, f, o, p) for m in self.package.MALE_FAMILIES for f in self.package.FEMALE_FAMILIES
                          for o in (False, True) for p in ('none', 'fsmp')})
        entries = self.package.read_zip(Path(result['archive']).read_bytes())
        expected_counts = {'none': 18, 'fsmp': 20}
        grouped = {}
        for row in result['selections']:
            self.assertEqual(base.check_installed_parts(self, row), expected_counts[row['physics']] + 2 * row['obody'])
            selected = {v['path']: v for v in row['files']}
            self.assertEqual(len(selected), len(row['files']))
            for name, value in selected.items():
                self.assertEqual(value['sha256'], self.package.sha(entries[value['source']]))
                if name.endswith('.nif'):
                    self.assertEqual(value['source'].startswith('40 Motion/FSMP/'), row['physics'] == 'fsmp')
            self.assertFalse(set(selected) & self.package.CBPC_FILES)
            common = {n: v['sha256'] for n, v in selected.items() if not n.endswith('.nif') and n not in self.package.CBPC_FILES
                      and not n.startswith(self.package.MOTION_XML)}
            key = row['maleFamily'], row['family'], row['obody']
            self.assertEqual(grouped.setdefault(key, common), common)
        self.assertEqual(sum(n.endswith('.nif') for n in entries), 4)  # two unhooked + two hooked; no route/weight copies.
        self.assertFalse(result['gameOrManagerExecuted'])
        self.assertEqual(set(result['motionProviders']), {'fsmp'})
        self.assertFalse(result['motionProviders']['fsmp']['runtimeQualified'])
        self.assertEqual(set(result['motionProviders']['fsmp']['sharedTriSha256']), {'male', 'female'})
        self.assertFalse(any(name.startswith('40 Motion/CBPC/') for name in entries))

    def test_tail_and_breasts_are_independent_and_share_core_assets(self):
        rig, chains = self.package._fsmp_core_chains(self.package.Inputs())
        tail = self.package._tail_only_fsmp_rig(fsmp_motion.render_xml(True), rig, chains['Female'])
        centers = {name: (0, 1.33, 1.49) for name in breast_gravity.P1_BONES}
        combined = breast_gravity.render_trial(tail, breast_gravity.GRAVITY_FACTOR, centers)
        rig_path = self.f.write('target/breast-gravity.xml', combined)
        result = self.package.build(**self.arguments(), fsmp_breast_xml=rig_path)
        entries = self.package.read_zip(Path(result['archive']).read_bytes())
        self.assertEqual(len(result['selections']), 80)
        config = ET.fromstring(entries['fomod/ModuleConfig.xml'])
        groups = config.findall("installSteps/installStep[@name='Werewolf motion']/optionalFileGroups/group")
        self.assertEqual([group.get('name') for group in groups], ['Tail motion', 'Breast motion'])
        for group in groups:
            self.assertEqual(group.get('type'), 'SelectExactlyOne')
            self.assertEqual([el.get('name') for el in group.findall('plugins/plugin/typeDescriptor/type')],
                             ['Recommended', 'Optional'])

        physics_states = {'none': (False, False), 'fsmp': (True, False),
                          'fsmp-breast': (False, True), 'fsmp-tail-breast': (True, True)}
        for row in result['selections']:
            selected = {entry['path']: entry['source'] for entry in row['files']}
            tail_enabled, breast_enabled = physics_states[row['physics']]
            self.assertEqual(self.package.MALE_MOTION_XML in selected, tail_enabled)
            self.assertEqual(self.package.FEMALE_MOTION_XML in selected, tail_enabled or breast_enabled)
            for name, source in selected.items():
                if name.endswith('.nif'):
                    female = Path(name).name.startswith('female')
                    self.assertEqual(source.startswith(self.package.FSMP_PREFIX),
                                     tail_enabled or female and breast_enabled)
            if self.package.FEMALE_MOTION_XML in selected:
                female = ET.fromstring(entries[selected[self.package.FEMALE_MOTION_XML]])
                self.assertEqual(female.find("bone[@name='Tails']") is not None, tail_enabled)
                for name in breast_gravity.P1_BONES:
                    self.assertEqual(female.find(f"bone[@name='{name}']") is not None, breast_enabled)
        self.assertEqual(sum(name.endswith('.nif') for name in entries), 4)

        # A stale or swapped profile must fail even if the installer still resolves.
        only = self.package.BREAST_MOTION_PREFIXES['fsmp-breast'] + self.package.FEMALE_MOTION_XML
        both = self.package.BREAST_MOTION_PREFIXES['fsmp-tail-breast'] + self.package.FEMALE_MOTION_XML
        with self.assertRaisesRegex(ValueError, 'must share the same breast rig'):
            self.package.selection_audit(entries | {only: entries[both]})

        only_path = self.f.write('target/breast-gravity-only.xml', entries[only])
        repeat = self.package.build(**self.arguments('breast-only-input'), fsmp_breast_xml=only_path)
        self.assertEqual(repeat['sha256'], result['sha256'])

    def test_breast_option_rejects_missing_bindings_and_wrong_tail(self):
        rig, chains = self.package._fsmp_core_chains(self.package.Inputs())
        tail = self.package._tail_only_fsmp_rig(fsmp_motion.render_xml(True), rig, chains['Female'])
        centers = {name: (0, 1.33, 1.49) for name in breast_gravity.P1_BONES}
        with self.assertRaisesRegex(ValueError, 'requires --fsmp-motion-build'):
            self.package.build(**self.f.arguments(), fsmp_breast_xml=Path('unused'))
        control = breast_gravity.render_trial(tail, 0, centers)
        control_path = self.f.write('target/breast-control.xml', control)
        with self.assertRaisesRegex(ValueError, 'positive native gravity'):
            self.package.build(**self.arguments(), fsmp_breast_xml=control_path)
        combined = ET.fromstring(breast_gravity.render_trial(tail, .25, centers))
        combined.find("bone[@name='Tails']/mass").text = '0.0'
        with self.assertRaisesRegex(ValueError, 'exact selected female tail'):
            path = self.f.write('target/changed-female-tail.xml', ET.tostring(combined))
            self.package.build(**self.arguments(), fsmp_breast_xml=path)

    def test_mutual_exclusion_is_read_from_xml_not_payload_priority(self):
        result = self.package.build(**self.arguments())
        entries = self.package.read_zip(Path(result['archive']).read_bytes()); config = ET.fromstring(entries['fomod/ModuleConfig.xml'])
        choices = config.find(".//group[@name='One werewolf motion provider']")
        self.assertEqual(choices.get('type'), 'SelectExactlyOne')
        self.assertEqual([p.get('name') for p in choices.findall('plugins/plugin')], ['None', 'Faster HDT-SMP'])
        self.assertEqual(choices.find('plugins/plugin/typeDescriptor/type').get('name'), 'Recommended')
        choices.set('type', 'SelectAny')
        altered = dict(entries); altered['fomod/ModuleConfig.xml'] = ET.tostring(config)
        with self.assertRaisesRegex(ValueError, 'mutually exclusive'): self.package.selection_audit(altered)
        choices.set('type', 'SelectExactlyOne')
        none, fsmp = choices.findall('plugins/plugin/typeDescriptor/type')
        none.set('name', 'Optional')
        fsmp.set('name', 'Recommended')
        altered['fomod/ModuleConfig.xml'] = ET.tostring(config)
        with self.assertRaisesRegex(ValueError, 'must be opt-in'):
            self.package.selection_audit(altered)
        none.set('name', 'Recommended')
        fsmp.set('name', 'Optional')
        pattern = next(p for p in config.findall('conditionalFileInstalls/patterns/pattern')
                       if p.find("dependencies/flagDependency[@flag='physicsMode'][@value='none']") is not None)
        body = pattern.find('files/file')
        base_source = body.get('source')
        moved_source = base_source.replace('00 Base/', 'test misplaced body/', 1)
        for row in pattern.findall('files/file'):
            if row.get('source') == base_source:
                row.set('source', moved_source)
        altered['fomod/ModuleConfig.xml'] = ET.tostring(config)
        with self.assertRaisesRegex(ValueError, 'must use the base models'):
            self.package.selection_audit(altered | {moved_source: entries[base_source]})
        with self.assertRaisesRegex(ValueError, 'known provider'):
            base.reader.resolve_selection(config, entries, native=True, male_family='HIMBO', family='3BA', physics='both')
        with self.assertRaisesRegex(ValueError, 'known provider'):
            base.reader.resolve_selection(config, entries, native=True, male_family='HIMBO', family='3BA', physics='cbpc')
        mapped = config.find("conditionalFileInstalls/patterns/pattern/dependencies/flagDependency[@flag='physicsMode'][@value='fsmp']")
        parent = next(p for p in config.findall('conditionalFileInstalls/patterns/pattern') if p.find('dependencies/flagDependency') is mapped)
        parent.find('files').append(copy.deepcopy(parent.find('files/file')))
        with self.assertRaisesRegex(ValueError, 'Conflicting installed destination'):
            base.reader.resolve_selection(config, entries, native=True, male_family='HIMBO', family='3BA', physics='fsmp')

    def test_changed_payload_or_foreign_body_is_rejected(self):
        path = self.receipts['fsmp'].parent / 'package' / (self.package.MOTION_XML + 'Male.xml'); path.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'Changed motion payload'): self.package.build(**self.arguments())
        self.receipts = self.prepare_motion()
        foreign = self.f.write('target/foreign-body.nif', body_fixture('male', b'anatomy-or-VR'))
        self.mutate_report('fsmp', lambda r: r['resources'].update(male0=self.pin(foreign)))
        with self.assertRaisesRegex(ValueError, 'selected core endpoint'): self.package.build(**self.arguments())

    def test_motion_disabled_rejects_hooks_in_the_base_meshes(self):
        name = self.package.MESH + '/malebodywerewolf_0.nif'
        xml = self.package.MOTION_XML + 'Male.xml'
        hooked, _ = fsmp_motion.bind_nif(body_fixture('male'), xml)
        for with_menu in (False, True):
            with self.subTest(with_menu=with_menu):
                arguments = self.arguments(output=f'base-hook-{with_menu}') if with_menu else self.f.arguments()
                result = self.package.build(**arguments)
                entries = self.package.read_zip(Path(result['archive']).read_bytes())
                entries['00 Base/' + name] = hooked
                readback = self.package.read_zip(self.package.zip_bytes(entries))
                with self.assertRaisesRegex(ValueError, 'Motion-disabled model contains an FSMP binding'):
                    self.package.selection_audit(readback)
        self.f.write('target/bodies/malebodywerewolf_0.nif', hooked)
        with self.assertRaisesRegex(ValueError, 'Motion-disabled model contains an FSMP binding'):
            self.package.build(**self.f.arguments(output='attempted-hooked-core'))

    def test_motion_enabled_requires_its_own_root_hook_in_the_archive(self):
        result = self.package.build(**self.arguments())
        entries = self.package.read_zip(Path(result['archive']).read_bytes())
        name = self.package.MESH + '/malebodywerewolf_0.nif'
        active = '40 Motion/FSMP/' + name
        for substitute in ('00 Base/' + name, active.replace('/male', '/female')):
            with self.subTest(member=substitute):
                readback = self.package.read_zip(self.package.zip_bytes(entries | {active: entries[substitute]}))
                with self.assertRaisesRegex(ValueError, 'Motion-enabled model must bind its own FSMP rig'):
                    self.package.selection_audit(readback)

    def test_archive_validates_both_fsmp_xml_payloads_and_their_routes(self):
        result = self.package.build(**self.arguments())
        entries = self.package.read_zip(Path(result['archive']).read_bytes())
        male, female = [self.package.FSMP_PREFIX + self.package.MOTION_XML + sex + '.xml' for sex in ('Male', 'Female')]
        historical = {}
        expected_tail = {'Tails', *(f'TailBone{index:02}' for index in range(1, 6))}
        for name in (male, female):
            original = (self.receipts['fsmp'].parent / 'package' / name.removeprefix(self.package.FSMP_PREFIX)).read_bytes()
            historical[name] = original
            root = ET.fromstring(entries[name])
            self.assertEqual({node.get('name') for node in root.findall('bone')}, expected_tail)
            self.assertEqual([joint.get('bodyB') for joint in root.findall('generic-constraint')],
                             [f'TailBone{index:02}' for index in range(1, 6)])
            for substitute in (b'not XML', original):
                with self.subTest(name=name, malformed=substitute == b'not XML'):
                    altered = self.package.read_zip(self.package.zip_bytes(entries | {name: substitute}))
                    with self.assertRaisesRegex(ValueError, 'Invalid FSMP motion system'):
                        self.package.selection_audit(altered)
        self.assertEqual(len(self.package.selection_audit(entries | historical)), 40)
        with self.assertRaisesRegex(ValueError, 'Invalid FSMP motion system'):
            self.package.selection_audit(entries | historical, allow_legacy_full_motion=False)

        config_path = 'fomod/ModuleConfig.xml'
        config = ET.fromstring(entries[config_path])
        for file in config.findall('conditionalFileInstalls/patterns/pattern/files/file'):
            if file.get('source') == male:
                file.set('source', female)
            elif file.get('source') == female:
                file.set('source', male)
        altered = self.package.read_zip(self.package.zip_bytes(entries | {config_path: ET.tostring(config)}))
        with self.assertRaisesRegex(ValueError, 'install each sex-specific XML at its own path'):
            self.package.selection_audit(altered)

    def test_archive_preserves_base_geometry_and_selected_body_routes(self):
        self.f.write('target/bodies/malebodywerewolf_1.nif', body_fixture('male', b'distinct high-weight geometry'))
        self.receipts = self.prepare_motion()
        result = self.package.build(**self.arguments())
        entries = self.package.read_zip(Path(result['archive']).read_bytes())
        name = self.package.FSMP_PREFIX + self.package.MESH + '/malebodywerewolf_0.nif'
        hooked, _ = fsmp_motion.bind_nif(body_fixture('male', b'changed geometry'), self.package.MOTION_XML + 'Male.xml')
        altered = self.package.read_zip(self.package.zip_bytes(entries | {name: hooked}))
        with self.assertRaisesRegex(ValueError, 'preserve its base mesh'):
            self.package.selection_audit(altered)

        config_path = 'fomod/ModuleConfig.xml'
        config = ET.fromstring(entries[config_path])
        opposite = name.replace('/malebodywerewolf_', '/femalebodywerewolf_')
        for file in config.findall('conditionalFileInstalls/patterns/pattern/files/file'):
            if file.get('source') == name:
                file.set('source', opposite)
            elif file.get('source') == opposite:
                file.set('source', name)
        altered = self.package.read_zip(self.package.zip_bytes(entries | {config_path: ET.tostring(config)}))
        with self.assertRaisesRegex(ValueError, 'body source differs from its sex and weight route'):
            self.package.selection_audit(altered)

        high = name.replace('_0.nif', '_1.nif')
        config = ET.fromstring(entries[config_path])
        for file in config.findall('conditionalFileInstalls/patterns/pattern/files/file'):
            if file.get('source') == high:
                file.set('source', name)
        altered = entries | {config_path: ET.tostring(config)}
        del altered[high]
        readback = self.package.read_zip(self.package.zip_bytes(altered))
        with self.assertRaisesRegex(ValueError, 'body source differs from its sex and weight route'):
            self.package.selection_audit(readback)

    def test_cbpc_receipts_and_injected_payloads_cannot_enter_working_installer(self):
        for fsmp in (None, self.receipts['fsmp']):
            with self.subTest(fsmp=fsmp), self.assertRaisesRegex(ValueError, 'CBPC motion remains research-only'):
                self.package.build(**self.f.arguments(), cbpc_motion_build=self.receipts['cbpc'], fsmp_motion_build=fsmp)
        result = self.package.build(**self.arguments())
        entries = self.package.read_zip(Path(result['archive']).read_bytes())
        for name in ('40 Motion/CBPC/SKSE/Plugins/CBPConfig_CLAWMotion.txt', 'NOTICES/CBPCMasterConfig_CLAWMotion.txt'):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'CBPC motion payload'):
                self.package.selection_audit(entries | {name: b'research configuration'})

    def test_unlisted_and_provider_or_test_payloads_are_rejected(self):
        for name in ('SKSE/Plugins/cbp.dll', 'Scripts/Test.pex', 'Textures/coat.dds', 'SKSE/Plugins/anatomy.xml'):
            with self.subTest(name=name):
                path = self.receipts['fsmp'].parent / 'package' / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(b'foreign')
                with self.assertRaisesRegex(ValueError, 'Unlisted motion payload'): self.package.build(**self.arguments())
                path.unlink()

    def test_rehashed_anatomy_or_contact_xml_is_rejected(self):
        name = self.package.MOTION_XML + 'Male.xml'
        path = self.receipts['fsmp'].parent / 'package' / name
        original = path.read_bytes()
        for extra in (b'<bone name="WWD 2"><mass>1</mass></bone>', b'<per-triangle-shape name="contact"/>'):
            with self.subTest(extra=extra):
                data = original.replace(b'</system>', extra + b'</system>'); path.write_bytes(data)
                self.mutate_report('fsmp', lambda r: next(v for v in r['files'] if v['path'] == name).update(bytes=len(data), sha256=self.package.sha(data)))
                with self.assertRaisesRegex(ValueError, 'FSMP motion system|motion scope'): self.package.build(**self.arguments())
        path.write_bytes(original)

    def test_rehashed_invalid_motion_rig_is_rejected(self):
        name = self.package.MOTION_XML + 'Female.xml'
        path = self.receipts['fsmp'].parent / 'package' / name
        original = path.read_bytes()
        breast = 'NPC L Breast P1'
        ear = 'NPC EarL [EarL]Bone01'
        cases = (
            ('opposite-breast-anchor', breast, lambda joint: joint.set('bodyA', 'NPC R PreBreast P1')),
            ('wrong-breast-frame', breast, lambda joint: setattr(joint.find('frameInA'), 'tag', 'frameInB')),
            ('self-constraint', ear, lambda joint: joint.set('bodyA', ear)),
            ('cycle', ear, lambda joint: joint.set('bodyA', 'NPC EarL [EarL]Bone02')),
            ('duplicate-damping', ear, lambda joint: joint.append(copy.deepcopy(joint.find('linearDamping')))),
            ('nonfinite-damping', ear, lambda joint: joint.find('linearDamping').set('x', 'nan')),
            ('overflow-damping', ear, lambda joint: joint.find('linearDamping').set('x', '1e39')),
            ('invalid-damping-token', ear, lambda joint: joint.find('linearDamping').set('x', '1_0')),
            ('reversed-linear-limits', ear, lambda joint: joint.find('linearLowerLimit').set('x', '1')),
        )
        for label, driver, change in cases:
            with self.subTest(label=label):
                parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
                root = ET.fromstring(original, parser=parser)
                change(root.find(f"generic-constraint[@bodyB='{driver}']"))
                ET.indent(root)
                data = ET.tostring(root, encoding='utf-8', xml_declaration=True) + b'\n'
                path.write_bytes(data)
                self.mutate_report('fsmp', lambda report: next(row for row in report['files'] if row['path'] == name)
                                   .update(bytes=len(data), sha256=self.package.sha(data)))
                with self.assertRaisesRegex(ValueError, 'FSMP'):
                    self.package.build(**self.arguments(output=label))

    def test_distinct_endpoints_keep_their_own_routes(self):
        self.f.write('target/bodies/femalebodywerewolf_1.nif', body_fixture('female', b'distinct-weight1'))
        self.receipts = self.prepare_motion()
        result = self.package.build(**self.arguments())
        for row in result['selections']:
            selected = {v['path']: v['source'] for v in row['files']}
            zero = selected[self.package.MESH + '/femalebodywerewolf_0.nif']
            one = selected[self.package.MESH + '/femalebodywerewolf_1.nif']
            self.assertNotEqual(zero, one)
            self.assertEqual(one, selected[self.package.MESH + '/femalePlayerWerewolf_1.nif'])

    def test_geometry_attached_bodytri_does_not_require_root_extra(self):
        for sex in ('male', 'female'):
            for weight in (0, 1): self.f.write('target/bodies/' + sex + 'bodywerewolf_' + str(weight) + '.nif', body_fixture(sex, geometry_tri=True))
        self.receipts = self.prepare_motion()
        result = self.package.build(**self.arguments())
        self.assertEqual(len(result['selections']), 40)

    def test_rehashed_geometry_hook_and_tri_counterexamples_are_rejected(self):
        directory = self.receipts['fsmp'].parent / 'package'
        name = self.package.MESH + '/femalebodywerewolf_0.nif'
        original = (directory / name).read_bytes()
        for before, after in ((b'original geometry/skin', b'altered! geometry/skin'),
                              (b'CLAWMotionFemale.xml', b'TESTMotionFemale.xml')):
            with self.subTest(after=after):
                changed = original.replace(before, after); self.assertNotEqual(changed, original)
                for route in ('bodywerewolf', 'PlayerWerewolf'):
                    relative = self.package.MESH + '/female' + route + '_0.nif'; (directory / relative).write_bytes(changed)
                    self.mutate_report('fsmp', lambda r, relative=relative: next(v for v in r['files'] if v['path'] == relative).update(bytes=len(changed), sha256=self.package.sha(changed)))
                with self.assertRaisesRegex(ValueError, 'core geometry|root hook'): self.package.build(**self.arguments())
                self.receipts = self.prepare_motion()
        # A different shared TRI filename cannot be admitted just by updating receipt hashes.
        for weight in (0, 1):
            p = self.f.bodies / ('femalebodywerewolf_' + str(weight) + '.nif')
            p.write_bytes(p.read_bytes().replace(b'femalebodywerewolf.tri', b'femalebodywerewxxx.tri'))
        self.receipts = self.prepare_motion()
        with self.assertRaisesRegex(ValueError, 'mismatched BODYTRI'): self.package.build(**self.arguments())


if __name__ == '__main__':
    unittest.main()
