"""Stage narrower neutral ribs and independent abdomen and rib-width fields."""

import argparse
import json
from pathlib import Path
import struct

import numpy as np

import expressive_body as body
from head_split import Nif
from surface_edits import PackedPartitions, trip_records, write_trip


RIB_WIDTH = 'CLAWTorsoRibcageWidth'
ABDOMEN = ('CLAWTorsoBellyRound', 'CLAWTorsoGirth')
SKIN = ('body', 'head')
BASE_SHAPE = 'neutral-rib-offset'
FIELDS = (*ABDOMEN, RIB_WIDTH)
ABDOMEN_TOP = 96.


def rib_support(vertices):
    x, y, z = vertices.T
    # A smooth lateral falloff keeps the width field monotonic across the
    # rib-to-arm transition, including duplicated vertices at material seams.
    return (body.window(z, 88., 118., 10.) * body.smooth((y + 20.) / 12.)
            * body.smooth((30. - y) / 10.) * np.exp(-(x / 27.)**4))


def lateral_field(vertices, amplitude):
    displacement = np.zeros_like(vertices)
    displacement[:, 0] = vertices[:, 0] * amplitude
    return displacement


def change_neutral(payload, shapes, geometry, fields):
    """Edit only the packed X coordinates at admitted skinned partitions."""
    nif = Nif(payload)
    written = set()
    before = nif.blocks.copy()
    for name, displacement in fields.items():
        if not np.any(displacement):
            continue
        shape = shapes[name].id
        if nif.kind(shape) != 'BSTriShape':
            raise ValueError('Expected a packed skinned shape: ' + name)
        block = nif.blocks[shape]
        infos, = struct.unpack_from('<I', block, 4)
        skin, = struct.unpack_from('<I', block, 88 + 4 * infos)
        if nif.kind(skin) != 'BSDismemberSkinInstance':
            raise ValueError('Unexpected skin instance: ' + name)
        partition, = struct.unpack_from('<I', nif.blocks[skin], 4)
        if partition in written or nif.kind(partition) != 'NiSkinPartition':
            raise ValueError('Unexpected shared skin partition: ' + name)
        packed = PackedPartitions(nif.blocks[partition])
        original = np.ascontiguousarray(packed.vertices[:, :12]).view('<f4')
        if not np.array_equal(original, geometry[name].astype('<f4')) or np.any(displacement[:, 1:]):
            raise ValueError('Packed vertex order or lateral-only invariant changed: ' + name)
        new_x = np.ascontiguousarray(original[:, 0] + displacement[:, 0], dtype='<f4')
        packed.vertices[:, :4] = new_x.view(np.uint8).reshape(-1, 4)
        nif.blocks[partition] = packed.bytes()
        written.add(partition)
    result = nif.bytes()
    decoded = Nif(result)
    if {i for i, (a, b) in enumerate(zip(before, decoded.blocks, strict=True)) if a != b} != written:
        raise ValueError('Unexpected NIF block edits')
    return result


def prepare(api, nif_path, tri_path):
    payload, trip = nif_path.read_bytes(), tri_path.read_bytes()
    shapes = {shape.name: shape for shape in api.NifFile(str(nif_path)).shapes}
    geometry = {name: np.asarray(shape.verts, float) for name, shape in shapes.items()}
    faces = {name: np.asarray(shape.tris, int) for name, shape in shapes.items()}
    decoded = body.decode(trip, {name: len(vertices) for name, vertices in geometry.items()})
    generated = {name: {key: np.zeros_like(vertices) for key in (*FIELDS, BASE_SHAPE)}
                 for name, vertices in geometry.items()}
    for name in SKIN:
        vertices = geometry[name]
        abdomen = body.smooth((ABDOMEN_TOP - vertices[:, 2]) / 18.)
        for key in ABDOMEN:
            generated[name][key] = decoded.get((name, key), np.zeros_like(vertices)) * abdomen[:, None]
        support = rib_support(vertices)
        generated[name][BASE_SHAPE] = lateral_field(vertices, -.105 * support)
        generated[name][RIB_WIDTH] = lateral_field(vertices, .39 * support)
    follows = body.coat_followers(geometry, faces, generated, (*FIELDS, BASE_SHAPE), belly_follow=True)
    neutral = {name: fields[BASE_SHAPE] for name, fields in generated.items()}
    model = change_neutral(payload, shapes, geometry, neutral)
    magic, records = trip_records(trip)
    changeable = set((*SKIN, *body.COAT))
    for name, rows in records:
        if name not in changeable:
            continue
        edits = {key: body.encode_field(key, generated[name][key]) for key in FIELDS}
        rows[:] = [edits.pop(row[0], row) for row in rows]
        rows.extend(row for row in edits.values() if row[2])
    result = write_trip(magic, records)
    after = body.decode(result, {name: len(vertices) for name, vertices in geometry.items()})
    keep = {key for key in decoded.keys() | after.keys() if key[1] not in FIELDS or key[0] not in changeable}
    if any(key not in decoded or key not in after or not np.array_equal(decoded[key], after[key]) for key in keep):
        raise ValueError('Unrelated morph changed, including the female breast projection')
    for name in SKIN:
        chest = geometry[name][:, 2] >= ABDOMEN_TOP
        if any(np.any(after[name, key][chest]) for key in ABDOMEN):
            raise ValueError('Abdomen moves the rib cage on ' + name)
        if np.any(after[name, RIB_WIDTH][:, 1:]):
            raise ValueError('Rib width moved the depth or height of the rib cage')
    return model, result, {'sourceNif': body.sha(payload), 'sourceTri': body.sha(trip),
                           'nif': body.sha(model), 'tri': body.sha(result), 'protectedFields': len(keep),
                           'coatFollowers': follows}


def build(inputs, output):
    body.authored_output(output, [inputs / 'malebodywerewolf_0.nif'])
    api, _ = body.load_api()
    report = {}
    outputs = {}
    for sex in ('male', 'female'):
        stem = sex + 'bodywerewolf'
        low, high, tri = (inputs / (stem + suffix) for suffix in ('_0.nif', '_1.nif', '.tri'))
        if low.read_bytes() != high.read_bytes():
            raise ValueError('Expected equal neutral weight endpoints for ' + sex)
        model, morphs, report[sex] = prepare(api, low, tri)
        outputs.update({low.name: model, high.name: model, tri.name: morphs})
    output.mkdir(parents=True)
    for name, payload in outputs.items():
        (output / name).write_bytes(payload)
    (output / 'torso-shape-report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    build(args.input.resolve(), args.output.resolve())
