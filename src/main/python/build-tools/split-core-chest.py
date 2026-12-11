"""Move the chest out of the reviewed core head mesh, preserving its material."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

import numpy as np

import breast_rig as rig
import head_split
import vr_head

CHEST = 'body_CLAWChest'
BREAST_BONES = ('NPC L Breast P1', 'NPC R Breast P1')
ASSETS = 'Meshes/Actors/WerewolfBeast/Character Assets'
PROFILE = head_split.ROOT / 'src/main/resources/recipes/core-chest-split.json'


def chest_plan(nif, raw, head_bones):
    """Select only the core skin cut. Existing coat and fur shapes stay whole."""
    if CHEST in {shape.name for shape in nif.shapes}:
        raise ValueError('Core body is already split')
    plan = {shape.name: {'action': 'torso', 'mapping': {}} for shape in nif.shapes}
    if len(plan) != len(nif.shapes) or 'head' not in plan:
        raise ValueError('Expected one uniquely named core head shape')
    head = next(shape for shape in nif.shapes if shape.name == 'head')
    vertices = np.asarray(head.verts)
    triangles = np.asarray(head.tris, dtype=int)
    names = list(head.bone_weights)
    weights = rig.read_weights(head, names)
    head_mass = weights[:, [i for i, name in enumerate(names) if name in head_bones]].sum(1) / weights.sum(1)
    selected = head_split.classify(vertices, triangles, head_mass, .5)
    breast = rig.dense_morph(raw, head.name, 'CLAWTorsoBreastSize', len(vertices))
    protected = np.any(breast != 0, axis=1)
    protected |= np.any(weights[:, [i for i, name in enumerate(names) if name in BREAST_BONES]] > 0, axis=1)
    selected &= ~np.any(protected[triangles], axis=1)
    if selected.all() or not selected.any():
        raise ValueError('Expected both head and chest triangles')
    mapping = head_split.mapping(triangles, selected, len(vertices))
    if np.any(protected[mapping['headVertices']]):
        raise ValueError('A breast vertex was retained on the head')
    plan['head'] = {'action': 'split', 'sourceBlock': head.id, 'mapping': mapping}
    return plan, triangles


def rename_chest_nif(data, split_head_block):
    """Rename just the two verified pieces and keep their block IDs and data."""
    nif = head_split.Nif(data)
    old, appended = b'head', b'head' + head_split.SUFFIX.encode()
    chest = CHEST.encode()
    if chest in nif.strings:
        raise ValueError('Core chest name is already present')
    old_idx, appended_idx = nif.strings.index(old), nif.strings.index(appended)
    matches = [index for index, block in enumerate(nif.blocks)
               if nif.kind(index) == 'BSTriShape' and struct.unpack_from('<I', block)[0] == appended_idx]
    if (len(matches) != 1 or nif.kind(split_head_block) != 'BSTriShape' or
            struct.unpack_from('<I', nif.blocks[split_head_block])[0] != old_idx):
        raise ValueError('Split names do not identify two distinct core pieces')
    head_block, = matches
    nif.strings[appended_idx] = chest
    for block, name in ((split_head_block, appended_idx), (head_block, old_idx)):
        nif.blocks[block] = head_split.encode('<I', name) + nif.blocks[block][4:]
    return nif.bytes()


def rename_chest_tri(data):
    """Replace TRIP labels without touching a morph name, scale or packed delta."""
    reader = head_split.Reader(data)
    if reader.take(4) not in (b'PIRT', b'\0IRT'):
        raise ValueError('Expected packed BODYTRI')
    count, = reader.unpack('<H')
    parts = [data[:reader.pos]]
    renames = {b'head': CHEST.encode(), b'head' + head_split.SUFFIX.encode(): b'head'}
    seen = set()
    for _ in range(count):
        label = reader.take(reader.unpack('<B')[0])
        name = renames.get(label, label)
        if name in seen:
            raise ValueError('Core TRI shape names collide after chest renaming')
        seen.add(name)
        start = reader.pos
        for _ in range(reader.unpack('<H')[0]):
            reader.take(reader.unpack('<B')[0] + 4)
            reader.take(reader.unpack('<H')[0] * 8)
        parts.extend((head_split.encode('<B', len(name)), name, data[start:reader.pos]))
    reader.done()
    return b''.join(parts)


def verify_named_chest(api, trip, model, tri, readback):
    shapes = api.NifFile(str(model)).shape_dict
    for source_name, dest in (('head', CHEST), ('head' + head_split.SUFFIX, 'head')):
        shape = shapes[dest]
        traced = readback['shapes'][source_name]
        if len(shape.verts) != traced['vertices'] or len(shape.tris) != traced['triangles']:
            raise ValueError('Named chest shape differs from the verified split')
    raw = trip.from_filepath(str(tri)).shapes
    head = shapes['head']
    if ('CLAWTorsoBreastSize' in raw.get('head', {}) or
            any(weight > 0 for bone in BREAST_BONES for _, weight in head.bone_weights.get(bone, []))):
        raise ValueError('Named head must not carry breast morphs or weights')
    readback['shapes'][CHEST] = readback['shapes'].pop('head')
    readback['shapes']['head'] = readback['shapes'].pop('head' + head_split.SUFFIX)


def build(input_root, skeleton, output, pynifly):
    input_root, skeleton = Path(input_root).resolve(strict=True), Path(skeleton).resolve(strict=True)
    profile = json.loads(PROFILE.read_text(encoding='utf-8'))
    inputs = {skeleton: profile['skeletonSha256'], PROFILE: rig.sha256(PROFILE)}
    for sex, spec in profile['sexes'].items():
        inputs[input_root / f'00 Base/{ASSETS}/{sex}bodywerewolf.tri'] = spec['triSha256']
        for variant, digest in spec['nifSha256'].items():
            inputs[input_root / f'{variant}/{ASSETS}/{sex}bodywerewolf_0.nif'] = digest
    if any(rig.sha256(path) != digest for path, digest in inputs.items()):
        raise ValueError('Core release input differs from the reviewed chest-split profile')
    out = rig.safe_output(output, inputs)
    api, trip, dependency = rig.load_pynifly(pynifly)
    skel = api.NifFile(str(skeleton))
    parents = {name: node.parent.name if node.parent else None for name, node in skel.nodes.items()}
    head_bones = vr_head.descendants(parents, vr_head.HEAD)
    sources = {path: rig.sha256(path) for path in
               (Path(__file__), Path(head_split.__file__), Path(rig.__file__), Path(vr_head.__file__),
                dependency/'NiflyDLL.dll', dependency/'pyn/pynifly.py', dependency/'tri/tripfile.py')}
    result = {'status': 'offline-check-incomplete', 'baselineArchiveSha256': profile['archiveSha256'],
              'inputSha256': {str(path): digest for path, digest in inputs.items()},
              'toolSha256': {str(path): digest for path, digest in sources.items()}, 'sexes': {}}
    out.mkdir(parents=True)
    try:
        for sex, spec in profile['sexes'].items():
            stem = f'{sex}bodywerewolf'
            tri = input_root / f'00 Base/{ASSETS}/{stem}.tri'
            out_tri = out / f'assets/00 Base/{ASSETS}/{stem}.tri'
            out_tri.parent.mkdir(parents=True, exist_ok=True)
            raw = trip.from_filepath(str(tri)).shapes
            row = {'bodyVariants': {}}
            result['sexes'][sex] = row
            static_plan = None
            variants = ['00 Base', *(name for name in spec['nifSha256'] if name != '00 Base')]
            for variant in variants:
                nif = input_root / f'{variant}/{ASSETS}/{stem}_0.nif'
                plan, faces = chest_plan(api.NifFile(str(nif)), raw, head_bones)
                indices = plan['head']['mapping']
                if variant == '00 Base':
                    static_plan = plan
                    static_triangles = faces
                    split_tri = head_split.split_trip(tri.read_bytes(), plan)
                    out_tri.write_bytes(rename_chest_tri(split_tri))
                if (static_plan is None or not np.array_equal(faces, static_triangles) or
                        any(not np.array_equal(static_plan['head']['mapping'][key], value)
                            for key, value in indices.items())):
                    raise ValueError('Motion and static routes cannot share the same TRI remapping')
                out_nif = out / f'assets/{variant}/{ASSETS}/{stem}_0.nif'
                out_nif.parent.mkdir(parents=True, exist_ok=True)
                data, binary = head_split.split_nif(nif.read_bytes(), plan, {})
                with TemporaryDirectory(dir=out) as temporary:
                    proof_nif, proof_tri = Path(temporary)/'split.nif', Path(temporary)/'split.tri'
                    proof_nif.write_bytes(data)
                    proof_tri.write_bytes(split_tri)
                    verified = head_split.verify(api, trip, nif, proof_nif, tri, proof_tri, plan,
                                                 skel if variant == '00 Base' else None)
                data = rename_chest_nif(data, plan['head']['sourceBlock'])
                out_nif.write_bytes(data)
                verify_named_chest(api, trip, out_nif, out_tri, verified)
                binary['shapeNameEdits'] = [CHEST, 'head']
                row['bodyVariants'][variant] = {'path': str(out_nif.relative_to(out).as_posix()),
                                                'sha256': rig.sha256(out_nif), 'binary': binary,
                                                'readback': verified}
                if variant == '00 Base':
                    vr_input = out/'vr-input'
                    vr_input.mkdir(exist_ok=True)
                    for endpoint in (0, 1):
                        (vr_input/f'{stem}_{endpoint}.nif').write_bytes(data)
                    (vr_input/f'{stem}.tri').write_bytes(out_tri.read_bytes())
            row['triSha256'] = rig.sha256(out_tri)
            row['triPath'] = out_tri.relative_to(out).as_posix()
        if any(rig.sha256(path) != digest for path, digest in {**inputs, **sources}.items()):
            raise ValueError('Input or build tool changed during the split')
        result['status'] = 'offline-core-chest-split-verified'
    finally:
        (out/'core-chest-split.json').write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('input-root', 'skeleton', 'out', 'pynifly'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    build(args.input_root, args.skeleton, args.out, args.pynifly)


if __name__ == '__main__':
    main()
