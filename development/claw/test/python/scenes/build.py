"""Build one or more independent MO2 scene archives from repository sources only."""
from __future__ import annotations

import argparse
from collections import Counter
import importlib.util
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
from xml.etree import ElementTree as ET
import zipfile

TEST = Path(__file__).resolve().parents[2]
RES = TEST / 'resources'
SCENES = RES / 'scenes'
INSPECTION = RES / 'inspection'
SLIDERS = 'CalienteTools/BodySlide/SliderPresets/'
LANGUAGES = 'chinese english french german italian japanese polish russian spanish'.split()
RECIPES = {'inspection/scene.json', 'inspection/commands.json', 'inspection/bhunp/scenario.json',
           'inspection/beast-mixed-families/fixture.json'}


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


mixed = module('mixed_actors', INSPECTION / 'beast-mixed-families/build_fixture.py')
binary, inputs = mixed.binary, mixed.inputs


def read_json(path):
    return json.loads(path.read_bytes())


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def relative(path):
    resolved = (RES / path).resolve(strict=True)
    require(resolved.is_relative_to(RES), 'Scene source leaves test resources')
    return resolved


def manifest(key):
    require(re.fullmatch('[a-z][a-z0-9-]*', key), 'Invalid scene key')
    item = read_json(relative(f'scenes/{key}.json'))
    require(set(item) <= {'name', 'actors', 'source', 'actorsFrom', 'initiallyDisabled',
                          'lighting', 'presets', 'sceneFiles'}, 'Unknown scene option')
    require(re.fullmatch('test_CLAW[ A-Za-z0-9_-]+', item['name']), 'Unsafe archive name')
    if 'actors' in item:
        require(re.fullmatch(r'test_CLAW[ A-Za-z0-9_-]+\.esp', item['actors']), 'Unsafe plugin name')
        require(('actorsFrom' in item) != ('source' in item), 'Use one source for scene actors')
    if 'actorsFrom' in item:
        require(item['actorsFrom'] == 'living-physique' and key in ('external-coats', 'fsmp-binding'),
                'Only the two actor variants share regression source')
    return item


def variant(scene, work):
    """Materialize a separate Spriggit tree. No master or loose file points back to the source mod."""
    shared = manifest(scene['actorsFrom'])
    original, target = shared['actors'], scene['actors']
    require(original != target and type(scene['initiallyDisabled']) is bool, 'Invalid actor variant')
    root = relative(shared['source'])
    destination = work / 'variant'
    changed = 0
    for file in sorted(root.rglob('*')):
        if not file.is_file():
            continue
        require(file.resolve().is_relative_to(root) and file.suffix in ('.yaml', '.json'), 'Unexpected variant input')
        output = destination / file.relative_to(root).as_posix().replace(original, target)
        text = file.read_text(encoding='utf-8-sig').replace(original, target)
        if file == root / 'RecordData.yaml':
            text = re.sub(r'(?m)^  (Author|Description): .*$', '', text)
            text = text.replace('ModHeader:\n', 'ModHeader:\n  Author: CLAW test scenes\n'
                                f'  Description: {scene["name"]}\n')
        if not scene['initiallyDisabled'] and file.parts[-2].startswith('QASmoke - '):
            changed = text.count('  MajorRecordFlagsRaw: 3072\n')
            require(changed == 2 and text.count('  - InitiallyDisabled\n') == 4, 'Actor flag source changed')
            text = text.replace('  MajorRecordFlagsRaw: 3072\n', '  MajorRecordFlagsRaw: 1024\n')
            text = text.replace('  - InitiallyDisabled\n', '')
        output.parent.mkdir(exist_ok=True, parents=True)
        output.write_text(text, encoding='utf-8', newline='\n')
    require(scene['initiallyDisabled'] or changed == 2, 'Missing enabled pair')
    return destination


def compile_plugin(exe, source, folder, name):
    meta = read_json(source / 'spriggit-meta.json')
    require(meta == {'PackageName': 'Spriggit.Yaml.Skyrim', 'Version': '0.41.0',
                     'Release': 'SkyrimSE', 'ModKey': name}, 'Wrong release, plugin name or Spriggit format')
    plugin = folder / name
    cmd = [str(exe), 'deserialize', '-i', str(source), '-o', str(plugin), '-t', '1']
    run = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    if run.returncode or not plugin.is_file():
        raise ValueError(f'Spriggit failed on {name}\n' + run.stdout.decode('utf-8', 'replace')[-2000:])
    return plugin.read_bytes()


def check_records(data, *, light=False):
    rows = list(binary.records(data))
    require(rows and rows[0][:2] == (b'TES4', 0), 'Missing TES4')
    expected = ['Skyrim.esm'] + (['Update.esm', 'Dragonborn.esm'] if light else [])
    masters = [v.rstrip(b'\0').decode() for v in inputs.subrecords(rows[0][3])['MAST']]
    require(masters == expected, 'A scene may depend only on the required game masters')
    require(len({row[1] for row in rows}) == len(rows), 'Duplicate FormID')
    for kind, form, flags, raw, *_ in rows:
        require((kind == b'TES4' and form == 0) or (kind == b'CELL' and form == binary.CELL)
                or (form >> 24 == len(masters) and (form & 0xffffff) >= 0x800), 'Unexpected record override')
        require('VMAD' not in inputs.subrecords(raw) and not flags & 0x20, 'Script or deleted record')
    return rows


def actors(key, scene, data):
    rows = check_records(data)
    if key == 'beast-mixed':
        mixed.verify_plugin(data, read_json(INSPECTION / 'beast-mixed-families/fixture.json'))
        return
    if key == 'comparison':
        inputs.fixture_records(data)
        return
    require(Counter(r[0] for r in rows) == {b'TES4': 1, b'CELL': 1, b'NPC_': 2, b'ACHR': 2},
            'Expected only a QASmoke pair')
    parts = {form & 0xffffff: (kind, flags, inputs.subrecords(raw)) for kind, form, flags, raw, *_ in rows}
    require(parts[binary.CELL][2]['EDID'] == [b'QASmoke\0'], 'Wrong scene cell')
    require(type(scene['initiallyDisabled']) is bool, 'Set initial reference visibility explicitly')
    for i in range(2):
        kind, _, npc = parts[0x800 + i]
        placement, flags, ref = parts[0x900 + i]
        require(kind == b'NPC_' and placement == b'ACHR' and flags == (0xc00 if scene['initiallyDisabled'] else 0x400)
                and ref['NAME'] == [struct.pack('<I', 0x01000800 + i)], 'Wrong reference, flags or base')
        race = struct.unpack('<I', mixed.single(npc, 'RNAM', 4))[0]
        female = bool(mixed.single(npc, 'ACBS', 24)[0] & 1)
        require(female == (key == 'female-physics') and
                race == (0xcdd84 if key in ('male-physics', 'female-physics') else 0x13749), 'Actor sex/race changed')
        require(ref['DATA'] == [struct.pack('<6f', -554 + i * 330, 1893, 6650, 0, 0, 0)], 'Unexpected actor placement')


def lights(exe, source, folder):
    raw = compile_plugin(exe, source, folder, binary.NAME)
    rows = check_records(raw, light=True)
    require(Counter(r[0] for r in rows) == {b'TES4': 1, b'CELL': 1, b'LIGH': 1, b'REFR': 3}
            and rows[0][2] == 0x80, 'Expected one localized lighting scene')
    fields = {form: inputs.subrecords(payload) for _, form, _, payload, *_ in rows}
    string_id = struct.unpack('<I', mixed.single(fields[binary.CELL], 'FULL', 4))[0]
    light = mixed.single(fields[binary.LIGHT], 'DATA', 48)
    require(struct.unpack_from('<I', light, 4)[0] == 450 and light[8:11] == bytes((220, 225, 230)),
            'Lighting values changed')
    for i, xyz in enumerate(binary.POSITIONS, 1):
        ref = fields[binary.LIGHT + i]
        require(ref['NAME'] == [struct.pack('<I', binary.LIGHT)]
                and ref['DATA'] == [struct.pack('<6f', *xyz, 0, 0, 0)], 'Lighting reference changed')
    result = {binary.NAME: raw}
    for language in LANGUAGES:
        name = f'{Path(binary.NAME).stem}_{language.capitalize()}.STRINGS'
        table = (folder / 'Strings' / name).read_bytes()
        require(struct.unpack_from('<4I', table) == (1, len(table) - 16, string_id, 0)
                and len(table) > 17 and table[16:].count(b'\0') == 1 and table[-1] == 0, 'Wrong cell string table')
        result[f'Strings/{Path(binary.NAME).stem}_{language}.strings'] = table
    return result


def preset(group):
    if group == 'bhunp':
        data = (INSPECTION / 'bhunp/CLAW-BHUNP-Technical.xml').read_bytes()
        tree = ET.fromstring(data)
        require(tree.tag == 'SliderPresets' and len(tree) == 3, 'Expected the three BHUNP presets')
        for item, kind in zip(tree, ('Slim', 'Muscular', 'Heavy'), strict=True):
            require(item.tag == 'Preset' and item.get('name') == f'CLAW BHUNP Technical - Female {kind}'
                    and item.get('set') == 'BHUNP 3BBB Advanced Ver2 Nevernude', 'BHUNP preset mismatch')
            sliders = item.findall('SetSlider')
            keys = {s.get('name') for s in sliders}
            require(len(sliders) == 124 and len(keys) == 62 and all(keys)
                    and all(math.isfinite(float(s.get('value'))) for s in sliders)
                    and {(s.get('name'), s.get('size')) for s in sliders} ==
                    {(key, size) for key in keys for size in ('small', 'big')}, 'BHUNP endpoints differ')
        return SLIDERS + 'CLAW BHUNP Technical.xml', data
    require(group in ('human-contrast', 'human-contrast-male'), 'Unknown preset group')
    data = (RES / 'fixtures/CLAW-Human-Contrast.xml').read_bytes()
    inputs.preset_records(data)
    if group == 'human-contrast':
        return inputs.XML_PATH, data
    tree = ET.fromstring(data)
    tree[:] = tree.findall('Preset')[:3]
    tree[-1].tail = '\n'
    return SLIDERS + 'CLAW BHUNP Male Controls.xml', ET.tostring(tree, encoding='utf-8') + b'\n'


def validate_inventory(key, entries):
    """Bound every destination. Verify actor names and presets with only the contents of this ZIP."""
    require(entries and len({s.casefold() for s in entries}) == len(entries), 'Empty or duplicate inventory')
    presets = set()
    needed = set()
    for path, blob in entries.items():
        if path.startswith(SLIDERS) and re.fullmatch(r'CLAW[ A-Za-z0-9_-]+\.xml', path[len(SLIDERS):]):
            tree = ET.fromstring(blob)
            require(tree.tag == 'SliderPresets' and all(el.tag in {'Preset', 'Group', 'SetSlider'}
                                                      for el in list(tree.iter())[1:]), 'Not a pure BodySlide preset')
            for p in tree:
                name = p.get('name')
                require(name and name not in presets, 'Invalid or duplicate preset')
                presets.add(name)
        elif path.startswith(f'test_CLAW/{key}/') and Path(path).name in {Path(f).name for f in RECIPES}:
            require(path == f'test_CLAW/{key}/{Path(path).name}', 'Invalid recipe path')
            item = json.loads(blob)
            needed.update(p['humanPreset'] for p in item.get('placements', []))
            needed.update(p['humanPreset'] for p in item.get('actors', []) if 'humanPreset' in p)
            if 'rotationViews' in item and path.endswith('/scene.json'):
                require(f'test_CLAW/{key}/commands.json' in entries, 'Missing view commands')
            if 'plugin' in item:
                require(item['plugin'] in entries, 'Missing scene plugin')
        elif path == binary.NAME or re.fullmatch(r'test_CLAW[ A-Za-z0-9_-]+\.esp', path):
            check_records(blob, light=path == binary.NAME)
        else:
            require(binary.NAME in entries and path in {f'Strings/{Path(binary.NAME).stem}_{s}.strings'
                                                         for s in LANGUAGES}, 'Unexpected scene file: ' + path)
    require(needed == presets, 'Scene must include exactly its own presets')


def assemble(key, work, exe):
    scene = manifest(key)
    files = {}
    if 'actors' in scene:
        name = scene['actors']
        source = variant(scene, work) if 'actorsFrom' in scene else relative(scene['source'])
        data = compile_plugin(exe, source, work, name)
        actors(key, scene, data)
        files[name] = data
    if 'lighting' in scene:
        files.update(lights(exe, relative(scene['lighting']), work))
    for group in scene.get('presets', []):
        name, data = preset(group)
        files[name] = data
    for source in scene.get('sceneFiles', []):
        require(source in RECIPES, 'Unknown scene data')
        files[f'test_CLAW/{key}/{Path(source).name}'] = relative(source).read_bytes()
    validate_inventory(key, files)
    return scene['name'] + '.zip', files


def write_zip(archive, entries):
    # Store already-small inputs uncompressed for reproducibility across zlib versions.
    with zipfile.ZipFile(archive, 'x') as writer:
        for path, data in sorted(entries.items()):
            info = zipfile.ZipInfo(path)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            writer.writestr(info, data)
    inputs.verify_zip(archive, entries)


def build(out, keys, exe):
    out = inputs.safe_output(out)
    require(keys and len(keys) == len(set(keys)), 'Choose distinct scenes')
    out.parent.mkdir(parents=True, exist_ok=True)
    receipt = {}
    with tempfile.TemporaryDirectory(dir=out.parent, prefix='.claw-scenes-') as temp:
        ready = Path(temp) / 'verified'
        ready.mkdir()
        for key in sorted(keys):
            manifest(key)
            work = Path(temp) / key
            work.mkdir()
            filename, entries = assemble(key, work, exe)
            archive = ready / filename
            write_zip(archive, entries)
            receipt[key] = dict(archive=filename, sha256=inputs.sha(archive.read_bytes()),
                                files={p: inputs.sha(d) for p, d in sorted(entries.items())})
        (ready / 'scenes.json').write_bytes(inputs.encoded(receipt))
        ready.rename(out)
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True, help='New external directory for the verified archives')
    parser.add_argument('--spriggit', type=Path, default=shutil.which('spriggit') or 'spriggit')
    parser.add_argument('--scene', action='append', help='Scene key. Repeat for more scenes. Default is all.')
    args = parser.parse_args(argv)
    keys = args.scene or [p.stem for p in SCENES.glob('*.json')]
    try:
        result = build(args.out, keys, args.spriggit)
    except (ValueError, OSError, AssertionError, KeyError, TypeError, struct.error, ET.ParseError,
            subprocess.TimeoutExpired, zipfile.BadZipFile) as exc:
        parser.exit(1, f'Scene packaging failed: {exc}\n')
    for record in result.values():
        print(record['sha256'], record['archive'])


if __name__ == '__main__':
    main()
