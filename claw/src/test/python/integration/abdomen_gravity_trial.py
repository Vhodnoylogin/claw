"""Prepare an offline FSMP abdomen trial from two-sex CLAW world-body assets."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

import numpy as np


ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT / 'src/main/python' / name) for name in ('build-tools', 'physics')]
import breast_rig as rig
import expressive_body as expressive
import fsmp_motion as fsmp


PARENT = 'NPC Spine [Spn0]'
DRIVER = 'CLAW Belly Motion'
MORPH = 'CLAWTorsoBellyRound'
XML = fsmp.XML_ROOT + 'CLAWAbdomenTrial.xml'
SHAPES = ('body', 'fur_belly')
LIMITS = (('linearLowerLimit', (-.35, -.5, -.65)), ('linearUpperLimit', (.35, .5, .65)),
          ('angularLowerLimit', (-.12, -.025, -.025)), ('angularUpperLimit', (.12, .025, .025)),
          ('linearStiffness', (12, 10, 8)), ('angularStiffness', (40, 60, 60)),
          ('linearDamping', (.65, .65, .65)), ('angularDamping', (.65, .65, .65)),
          ('linearEquilibrium', (0, 0, 0)), ('angularEquilibrium', (0, 0, 0)))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def render_xml(gravity):
    root = ET.Element('system')
    anchor = ET.SubElement(root, 'bone', name=PARENT)
    ET.SubElement(anchor, 'mass').text = '0'
    bone = ET.SubElement(root, 'bone', name=DRIVER)
    for key, value in (('mass', '.10'), ('linearDamping', '.4'), ('angularDamping', '.4'),
                       ('gravity-factor', str(gravity)), ('wind-factor', '0')):
        ET.SubElement(bone, key).text = value
    ET.SubElement(bone, 'inertia', x='.10', y='.10', z='.10')
    joint = ET.SubElement(root, 'generic-constraint', bodyA=PARENT, bodyB=DRIVER)
    ET.SubElement(joint, 'frameInB')
    for key, values in LIMITS:
        ET.SubElement(joint, key, dict(zip('xyz', map(str, values), strict=True)))
    ET.indent(root)
    xml = ET.tostring(root, encoding='utf-8', xml_declaration=True) + b'\n'
    fsmp._load_rig()[0].validate_core(xml, ((PARENT, (DRIVER,), 'frameInB'),))
    return xml


def verify_morphbench(xml, gravity):
    from morphbench.physics_workspace import PhysicsWorkspace
    from presenters.physics_document import parse_document

    document = parse_document('fsmp', xml.decode('utf-8'))
    workspace = PhysicsWorkspace(document)
    if document['warnings'] or workspace.export_text().encode('utf-8') != xml:
        raise ValueError('Morphbench does not losslessly round-trip the abdomen trial')
    group, = [g for g in document['groups'] if g['tag'] == 'bone' and g['name'] == DRIVER]
    field, = [f for f in document['fields'] if f['group'] == group['id'] and f['label'] == 'gravity-factor']
    joint, = workspace.envelopes()['records']
    if (field['value'] != gravity or (joint['body_a'], joint['body_b']) != (PARENT, DRIVER)
            or not joint['range_supported'] or not joint['frame_supported']):
        raise ValueError('Morphbench disagrees with the authored gravity or nominal constraint')
    for kind in ('linear', 'angular'):
        observed = tuple(tuple(row[side] for row in joint[kind]) for side in ('lower', 'upper'))
        expected = tuple(dict(LIMITS)[f'{kind}{side}Limit'] for side in ('Lower', 'Upper'))
        if observed != expected:
            raise ValueError('Morphbench nominal limit disagreement: ' + kind)
    return {'gravity': gravity, 'fields': len(document['fields']), 'constraint': joint}


def transfer(shape, delta):
    names = list(shape.bone_weights)
    donor = names.index(PARENT)
    weights = rig.read_weights(shape, names)
    vertices = np.asarray(shape.verts)
    x, y, z = vertices.T
    thigh = weights[:, [i for i, n in enumerate(names) if 'Thigh' in n]].sum(axis=1)
    p1 = weights[:, [i for i, n in enumerate(names) if 'Breast P1' in n]].sum(axis=1)
    mask = expressive.window(z, 67., 94., 6.) * expressive.window(x, -18., 18., 5.)
    mask *= expressive.smooth((y - 4.) / 6.) * expressive.smooth((delta[:, 1] - 1.) / 7.)
    mask *= 1. - expressive.smooth(thigh / .05)
    mask[p1 > 0] = 0
    capacity = rig.capacity_fade(vertices, shape.tris, weights, 2.)
    amount = weights[:, donor] * .3 * mask * capacity
    amount[amount < .001] = 0.
    if not np.any(amount) or np.any(amount[(weights > 0).sum(axis=1) >= 4]):
        raise ValueError('Invalid abdomen transfer support: ' + shape.name)
    plan = weights.copy()
    plan[:, donor] -= amount
    return [*names, DRIVER], np.column_stack((plan, amount))


def compare_projection(config, skeleton, source, target, tri, weights):
    from morphbench.api import MorphBench
    from morphbench.config import Config

    baseline, candidate = (MorphBench(Config(config)) for _ in range(2))
    for editor, nif in ((baseline, source), (candidate, target)):
        editor.open(str(nif), str(tri), str(skeleton))
    results = {}
    for coefficient in (0., .5, 1.):
        for editor in (baseline, candidate):
            editor.set_slider(MORPH, coefficient)
        report = {}
        for name, driver_weights in weights.items():
            vertices = candidate.deformed(name)
            if not np.array_equal(vertices, baseline.deformed(name)):
                raise ValueError(f'Morphbench geometry changed at {MORPH}={coefficient}: {name}')
            mobile = driver_weights > 0
            projected = vertices.copy()
            projected[:, 2] -= .5 * driver_weights
            if not np.array_equal(projected[~mobile], vertices[~mobile]) or not np.all(projected[mobile, 2] < vertices[mobile, 2]):
                raise ValueError(f'Censored or out-of-region controlled projection: {name}')
            report[name] = {'unchangedOutsideSupport': int((~mobile).sum()),
                            'downP90': float(np.quantile(vertices[mobile, 2] - projected[mobile, 2], .9))}
        results[str(coefficient)] = report
    return results


def write_endpoint(api, source, tri, target, helper_local, config, skeleton):
    original, candidate = (api.NifFile(str(source)) for _ in range(2))
    if DRIVER in original.nodes:
        raise ValueError('Abdomen helper is already present')
    if original.root.get_extra_data(blockname='NiStringExtraData', name=fsmp.HOOK) is not None:
        raise ValueError('Use an unhooked core body for the standalone abdomen trial')
    parent_world = rig.matrix(original.nodes[PARENT].global_transform)
    helper_world = parent_world @ helper_local
    candidate.add_node(DRIVER, rig._transform_buffer(api, helper_local), parent=PARENT)
    originals = {shape.name: shape for shape in original.shapes}
    deltas = expressive.decode(tri.read_bytes(), {n: len(s.verts) for n, s in originals.items()})
    plans = {}
    for shape in candidate.shapes:
        if shape.name not in SHAPES:
            continue
        base = originals[shape.name]
        names, weights = transfer(base, deltas[shape.name, MORPH])
        plans[shape.name] = (names, weights)
        shape.add_bone(DRIVER, rig._transform_buffer(api, helper_world), PARENT)
        for name in names[:-1]:
            shape.set_skin_to_bone_xform(name, base.get_shape_skin_to_bone(name).copy())
        parent_bind = rig.matrix(base.get_shape_skin_to_bone(PARENT))
        helper_bind = np.linalg.inv(helper_world) @ parent_world @ parent_bind
        shape.set_skin_to_bone_xform(DRIVER, rig._transform_buffer(api, helper_bind))
        for column, name in enumerate(names):
            shape.setShapeWeights(name, [(int(i), float(weights[i, column]))
                                         for i in np.flatnonzero(weights[:, column])])
        shape.set_partitions(base.partitions, base.partition_tris)

    candidate.filepath = str(target)
    candidate.save()
    target.write_bytes(fsmp.bind_nif(target.read_bytes(), XML)[0])
    result = api.NifFile(str(target))
    hook = result.root.get_extra_data(blockname='NiStringExtraData', name=fsmp.HOOK)
    if (hook is None or hook.string_data != XML or set(result.nodes) - set(original.nodes) != {DRIVER}
            or result.nodes[DRIVER].parent.name != PARENT):
        raise ValueError('Output NIF lost the abdomen parent, node or XML hook')
    if tuple(s.name for s in result.shapes) != tuple(originals):
        raise ValueError('Shape ordering changed')
    result_world = rig.matrix(result.nodes[DRIVER].global_transform)
    if not np.allclose(result_world, helper_world, atol=1e-5, rtol=0):
        raise ValueError('Serialized abdomen helper does not retain its bind frame')
    observations, probe_weights = {}, {}
    for shape in result.shapes:
        base = originals[shape.name]
        if (shape.verts != base.verts or shape.tris != base.tris or shape.uvs != base.uvs or
                shape.normals != base.normals or shape.textures != base.textures or
                shape.shader_block_name != base.shader_block_name or
                shape.shader.properties.Shader_Flags_1 != base.shader.properties.Shader_Flags_1 or
                shape.shader.properties.Shader_Flags_2 != base.shader.properties.Shader_Flags_2):
            raise ValueError('Neutral geometry or rendered material changed on ' + shape.name)
        old_names = list(base.bone_weights)
        if shape.name not in plans:
            if shape.bone_weights != base.bone_weights:
                raise ValueError('Untargeted skin weights changed on ' + shape.name)
            continue
        names, desired = plans[shape.name]
        before, after = rig.read_weights(base, names), rig.read_weights(shape, names)
        mobile = after[:, -1] > 0
        unchanged_columns = [i for i, n in enumerate(old_names) if n != PARENT]
        if (not mobile.any() or np.max((after > 0).sum(axis=1)) > 4 or
                np.max(abs(after.sum(axis=1) - before.sum(axis=1))) > .001 or
                np.max(abs(after - desired)) > .002 or
                np.max(abs(after[:, unchanged_columns] - before[:, unchanged_columns])) > .001):
            raise ValueError('Serialized weights violate the local transfer: ' + shape.name)
        if any(not np.array_equal(rig.matrix(shape.get_shape_skin_to_bone(name)),
                                  rig.matrix(base.get_shape_skin_to_bone(name))) for name in old_names):
            raise ValueError('Existing binds changed on ' + shape.name)
        new_bind = rig.matrix(shape.get_shape_skin_to_bone(DRIVER))
        bind_error = np.max(abs(result_world @ new_bind - parent_world @ rig.matrix(base.get_shape_skin_to_bone(PARENT))))
        if bind_error > 1e-4:
            raise ValueError('Rest-pose transfer modified the donor bind product')
        probe_weights[shape.name] = after[:, -1]
        observations[shape.name] = {'mobileVertices': int(mobile.sum()), 'peakWeight': float(after[:, -1].max()),
                                    'bindProductMaximumError': float(bind_error)}
    # This applies a known half-unit translation to the checked skin influence,
    # not a simulated solver pose. Morphbench supplies the exact morphed points.
    return observations, compare_projection(config, skeleton, source, target, tri, probe_weights)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('bodies', 'skeleton', 'morphbench', 'morphbench-config', 'out'):
        parser.add_argument('--' + option, required=True, type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.morphbench.resolve(strict=True) / 'src/main'))
    api, _ = expressive.load_api()
    skeleton = api.NifFile(str(args.skeleton.resolve(strict=True)))
    parent = rig.matrix(skeleton.nodes[PARENT].global_transform)
    stock_belly = rig.matrix(skeleton.nodes['NPC Belly'].global_transform)
    helper = np.eye(4)
    helper[:3, 3] = (np.linalg.inv(parent) @ stock_belly)[:3, 3]
    xmls = {name: render_xml(gravity) for name, gravity in (('control', 0), ('gravity', 1))}
    if xmls['gravity'].replace(b'<gravity-factor>1</gravity-factor>', b'<gravity-factor>0</gravity-factor>') != xmls['control']:
        raise ValueError('Gravity XML lanes differ in more than their trial factor')
    checks = {name: verify_morphbench(xml, gravity) for gravity, (name, xml) in enumerate(xmls.items())}
    out = expressive.authored_output(args.out, (args.bodies, args.skeleton))
    meshes = out / 'shared' / fsmp.MESH
    meshes.mkdir(parents=True)
    guard = out / 'INCOMPLETE.txt'
    guard.write_text('Do not stage this trial until all four NIF endpoints pass readback.\n', encoding='utf-8')
    receipt = {'schema': 'claw-abdomen-gravity-trial/1', 'gameValidated': False,
               'morphbenchRevision': subprocess.check_output(('git', '-C', str(args.morphbench), 'rev-parse', 'HEAD'), text=True).strip(),
               'skeletonSha256': digest(args.skeleton), 'helperLocalTranslation': helper[:3, 3].tolist(),
               'morphbenchConfigSha256': digest(args.morphbench_config),
               'morphbenchNominalAuthoring': checks, 'overlays': {}, 'endpoints': {}}
    for name, xml in xmls.items():
        path = out / name / XML
        path.parent.mkdir(parents=True)
        path.write_bytes(xml)
        receipt['overlays'][name] = {'destination': XML, 'sha256': digest(path)}
    for sex in ('male', 'female'):
        tri = args.bodies / f'{sex}bodywerewolf.tri'
        (meshes / tri.name).write_bytes(tri.read_bytes())
        for weight in (0, 1):
            name = f'{sex}bodywerewolf_{weight}.nif'
            source, target = args.bodies / name, meshes / name
            measured, projection = write_endpoint(api, source, tri, target, helper,
                                                  args.morphbench_config, args.skeleton)
            receipt['endpoints'][name] = {'sourceSha256': digest(source), 'nifSha256': digest(target),
                                          'triSha256': digest(tri), 'diagnostics': measured,
                                          'morphbenchHalfUnitProjection': projection}
    (out / 'trial.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    guard.unlink()


if __name__ == '__main__':
    main()
