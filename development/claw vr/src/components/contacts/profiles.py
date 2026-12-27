"""Compile the four CLAW VR contact layouts from the exact installed anatomy."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
VR = HERE.parents[2]
CORE = VR.parent / 'claw'
sys.path.insert(0, str(CORE / 'src/components/contact-profiles/python'))
import posed_support as pose
import stock_receivers as stock
from posed_support import require

SOURCE = VR / 'resources/contact-support.json'
NOSE = 'CLAWContactNoseReceiver'
HEAD = 'NPC Head [Head]'
SKELETON = 'b64b614d06eb854512ef4a9d6b08777fe0f9580f47d495d20db16dabb9fc2dd0'
COUNTS = {'world-male': 120, 'world-female': 128, 'player-male': 95, 'player-female': 108}


def indexes(spec, limit):
    last = -1
    for section in spec.split(','):
        lo, _, hi = section.partition('-')
        first, final = int(lo), int(hi or lo)
        require(last < first <= final < limit, 'Overlapping or invalid skin vertex range')
        yield from range(first, final + 1)
        last = final


def assets(core, body, key):
    route, sex = key.split('-')
    wolf = Path('Meshes/Actors/WerewolfBeast')
    if route == 'player':
        return body / wolf / 'CLAW/FirstPerson' / sex / 'Body'
    return core / wolf / 'Character Assets' / (sex + 'bodywerewolf')


def design(api, base, key, spec, morphs, nodes):
    # Both installed weight endpoints use the same mesh in this generation.
    mesh_file = Path(str(base) + '_0.nif')
    other = Path(str(base) + '_1.nif')
    tri = base.with_suffix('.tri')
    require(stock.pin(mesh_file)['sha256'] == spec['nif'] and stock.pin(tri)['sha256'] == spec['tri']
            and (not other.exists() or stock.pin(other)['sha256'] == spec['nif']),
            'NIF/TRI identity differs from the authored contact support for ' + key)
    mesh = api.NifFile(str(mesh_file))
    used = sorted({shape for row in spec['slots'] if row for shape in row[1]})
    frames, shapes, skins = {}, [], {}
    for i, name in enumerate(used):
        shape = mesh.shape_dict[name]
        skin = skins[name] = pose.Skin(shape, skin_space=True)
        palette = list(shape.bone_names)
        require(len(skin.bodytri) == 1 and not (shape.flags & pose.NIF_HIDDEN)
                and len(palette) == len(set(palette)), 'Ambiguous or hidden support: ' + name)
        shapes.append((name, skin.bodytri[0], len(skin.points), len(skin.faces), len(palette)))
        # Preserve skin.weights column order but never merge different shape
        # transforms by bone name. Bind each column to its actual NIF index.
        for column, bone in enumerate(skin.bones):
            label = name + '/' + bone
            frames[label] = (i, palette.index(bone), bone)
            skin.bones[column] = label
    keys, membership, ranges, slots = {}, [], [], []
    for index, row in enumerate(spec['slots']):
        if not row:
            continue
        bone, points = row
        receiver = NOSE if index == 20 else nodes[bone]
        frames[receiver] = (-1, -1, bone)
        start = len(membership)
        for shape, ids in points.items():
            for vertex in indexes(ids, len(skins[shape].points)):
                membership.append(keys.setdefault((shape, vertex), len(keys)))
        require(len(membership) >= start + 3, 'Missing contact support')
        slots.append(index)
        ranges.append((receiver, start, len(membership) - start, 0.0001))
    require(len(spec['slots']) == 128 and len(slots) == COUNTS[key] and
            (20 in slots) == bool(spec.get('anchors')) == key.startswith('world-'), 'Unexpected slot layout')
    data = pose.compose_vertices(morphs, slots, skins, skins, pose.offsets(tri.read_bytes()), keys, membership, ranges)
    data['shapes'] = shapes
    data['frames'] = [frames[name] for name in data['bones']]
    return data


def render_plan(key, data, spec, morphs, identity):
    name = key.title().replace('-', '')
    code = ['#include "VRContacts.h"', 'namespace claw::physics {', 'namespace {',
            '    static constexpr std::string_view morphs[] = ' + pose.values(morphs) + ';',
            '    static constexpr ContactFrame frames[] = ' + pose.values(data['frames']) + ';']
    anchors = spec.get('anchors', [])
    if anchors:
        code.append('    static constexpr AuthoredSphereAnchor anchors[] = {')
        for a in anchors:
            code.append('        ' + pose.values([a[k] for k in ('morphs', 'weight', 'restCentroid', 'center', 'radius')]) + ',')
        code.append('    };')
    code += pose.render_arrays(data, compact=True)
    code += ['}', 'const VRPlan& ' + name + '() {', '    static const VRPlan plan{CompiledPosedVRSupport{' + json.dumps(identity) + ',',
             '        bones, morphs, slotIndexes, {influences, vertices, memberships, ranges,',
             '        std::size(bones), std::size(morphs), fields, binds}, shapes, frames, ' +
             ('anchors' if anchors else '{}') + '}};', '    return plan;', '}', '}', '']
    return '\n'.join(code)


def receiver_names(recipe):
    # Stock MalePhysics=0 filters affected nodes by name, including the
    # private Thigh/Calf leaves. The XP32 bones themselves must stay intact.
    nodes = stock.receiver_names(row[0] for profile in recipe['profiles'].values()
                                 for row in profile['slots'] if row)
    names = {bone: name.replace('Thigh', 'UpperLeg').replace('Calf', 'LowerLeg')
             for bone, name in nodes.items()}
    require(len({v.casefold() for v in names.values()} | {NOSE.casefold()}) == len(nodes) + 1,
            'Duplicate VR receiver')
    return names


def receivers(api, path, skeleton, nodes):
    require(stock.pin(skeleton)['sha256'] == SKELETON, 'Expected the supported XP32 werewolf skeleton')
    data = skeleton.read_bytes()
    before = stock.native_snapshot(api.NifFile(str(skeleton)))
    # Head and muzzle have different callback names but share the same parent.
    for addition in (nodes, {HEAD: NOSE}):
        result, leaves = stock.graft(data, addition, before)
        stock.verify_graft(data, result, leaves)
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(result)
        after = stock.native_snapshot(api.NifFile(str(path)))
        stock.verify_native(before, after, leaves)
        before, data = after, result


def build(core, body, provider, skeleton, pynifly, out):
    recipe = json.loads(SOURCE.read_bytes())
    require(recipe['schema'] == 'claw-vr-contact-support/1' and set(recipe['profiles']) == set(COUNTS)
            and len(set(recipe['morphs'])) == len(recipe['morphs']) == 32, 'Unsupported VR contact support')
    nodes = receiver_names(recipe)
    all_nodes = {**nodes, 'Nose': NOSE}
    stock.provider_inputs(provider, all_nodes, ())
    require(not out.exists(), 'Choose a fresh output directory')
    api, *_ = pose.load_pynifly(pynifly)
    bases = {key: assets(core, body, key) for key in COUNTS}
    stock.palette_readback(api, [Path(str(base) + '_0.nif') for base in bases.values()], all_nodes)
    stage = out / 'Data'
    receivers(api, stage / stock.SKELETON_PATH, skeleton, nodes)
    plugins = stage / 'SKSE/Plugins'
    plugins.mkdir(parents=True)
    for filename, text in stock.config_payload(all_nodes, player_only=False).items():
        (plugins / filename).write_bytes(text.encode('ascii'))
    layout = {'schema': recipe['schema'], 'coordinates': 'raw-skin-v1', 'source': stock.pin(SOURCE)['sha256'],
              'skeleton': stock.pin(stage / stock.SKELETON_PATH)['sha256'], 'nodes': all_nodes}
    identity = 'CLAW.VR.' + hashlib.sha256(json.dumps(layout, sort_keys=True).encode()).hexdigest()
    for key, base in bases.items():
        spec = recipe['profiles'][key]
        data = design(api, base, key, spec, recipe['morphs'], nodes)
        path = out / (key + '.cpp')
        path.write_text(render_plan(key, data, spec, recipe['morphs'], identity), encoding='ascii', newline='\n')
        print(key, len(data['slotIndexes']), 'regions,', len(data['vertices']), 'skin points', flush=True)
    pins = {name: provider / name for name in stock.STOCK}
    for name in ('CBPCMasterConfig.txt', 'CBPCollisionConfig.txt', 'CBPCPlayerCollisionEventConfig.txt'):
        pins['SKSE/Plugins/' + name] = provider / 'SKSE/Plugins' / name
    for path in stage.rglob('*'):
        if path.is_file():
            pins[path.relative_to(stage).as_posix()] = path
    for sex in ('male', 'female'):
        base = assets(core, body, 'world-' + sex)
        for endpoint in ('_0.nif', '_1.nif', '.tri'):
            source = Path(str(base) + ('.tri' if endpoint == '.tri' else '_0.nif'))
            pins[base.relative_to(core).as_posix() + endpoint] = source
    guard = {key: stock.pin(path) for key, path in pins.items()}
    (out / 'VRProviderPins.inc').write_text(''.join(
        '{"%s", "%s", %d},\n' % (key, row['sha256'], row['bytes']) for key, row in guard.items()),
        encoding='ascii')
    layout.update(identity=identity, counts=COUNTS, files=guard)
    stock.write_json(out / 'layout.json', layout)
    return layout


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('core', 'body', 'provider', 'skeleton', 'pynifly', 'out'):
        parser.add_argument('--' + flag, type=Path, required=True)
    build(**vars(parser.parse_args()))
