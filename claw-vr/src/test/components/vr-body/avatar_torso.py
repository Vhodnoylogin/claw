"""Measure camera-ball clearance of the retained upper-torso skin in VR."""
from __future__ import annotations

from argparse import ArgumentParser
import json
from pathlib import Path
import sys

import numpy as np

from surface_probe import sightline

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / 'src/main/components/vr-body'))
sys.path.insert(0, str(ROOT.parent / 'claw/src/test/components/contact-profiles'))
from posed_contact import Skin, breast_rig, contact_fit, offsets, read_json, read_pinned_asset, require, world_matrix
from vr_dispatch import SEXES, require_static_nif, resource_paths
from body_resource import visible_by_hidden_flags


LEGACY_LAYOUT = 'legacy-0110'
SPLIT_CHEST_LAYOUT = 'split-chest-0140'
TORSO_SHAPES = {LEGACY_LAYOUT: 'head', SPLIT_CHEST_LAYOUT: 'body_CLAWChest'}


def retained_shape(model, layout):
    name = TORSO_SHAPES[layout]
    matches = [shape for shape in model.shapes if shape.name.casefold() == name.casefold()]
    require(len(matches) == 1, f'Expected one retained {name} torso')
    if layout == SPLIT_CHEST_LAYOUT:
        heads = [shape for shape in model.shapes if shape.name.casefold() == 'head']
        require(len(heads) == 1 and not visible_by_hidden_flags(heads[0]),
                'Expected the split first-person head to be hidden in the pinned NIF')
        require(visible_by_hidden_flags(matches[0]), 'Expected body_CLAWChest to be visible in the pinned NIF')
    return matches[0]


def retained_torso(nif, tri, pynifly, *, layout=LEGACY_LAYOUT):
    """Read the exact installed candidates from independently admitted pins."""
    virtual_tri = tri['virtualPath'].replace('\\', '/').casefold()
    sexes = [sex for sex in SEXES if virtual_tri == resource_paths(sex).casefold()]
    require(len(sexes) == 1, 'Expected a namespaced VR Body.tri path')
    path, data = read_pinned_asset(nif)
    require_static_nif(data, expected_sex=sexes[0])
    _, raw = read_pinned_asset(tri)
    api, _, _ = breast_rig.load_pynifly(pynifly)
    model = api.NifFile(str(path))
    shape = retained_shape(model, layout)
    records = {key: value for key, value in offsets(raw).items() if key[0] == shape.name}
    require(records, 'Expected TRI fields for the retained upper torso')
    return shape, records


def observation_plan(shape, records):
    skin = Skin(shape, {}, {})
    require(skin.faces.ndim == 2 and skin.faces.shape[1] == 3 and len(skin.faces) > 0
            and skin.faces.min() >= 0 and skin.faces.max() < len(skin.vertices), 'Invalid retained torso topology')
    require(all(name == shape.name and 0 <= index < len(skin.vertices) for name, _, index in records),
            'TRI index is outside the retained torso')
    weights = skin.weights[np.unique(skin.faces)]
    return {'shape': shape.name, 'vertices': len(skin.vertices), 'triangles': len(skin.faces),
            'bones': [name for index, name in enumerate(skin.names) if np.any(weights[:, index] > 0)],
            'morphs': sorted({morph for _, morph, _ in records})}


def matrix(value):
    """Convert the typed post-VRIK/HIGGS pose to the shared skinning convention."""
    rotation = np.asarray(value['rotation'], dtype=float)
    require(rotation.shape == (3, 3), 'Expected three observed rotation rows')
    return world_matrix({'rotationRowMajor': rotation.reshape(9),
                         'translation': value['position'], 'scale': value['scale']})


def captured_bones(observation, virtual_tri, *, layout):
    if virtual_tri is None:
        require(layout == LEGACY_LAYOUT, 'Split chest requires the pinned BODYTRI route')
        return observation['bones']
    version = 2 if layout == SPLIT_CHEST_LAYOUT else 1
    require(type(observation.get('torsoCaptureVersion')) is int and observation['torsoCaptureVersion'] == version,
            'Expected the native torso capture extension')
    if layout == SPLIT_CHEST_LAYOUT:
        require(observation.get('torsoShape') == TORSO_SHAPES[layout],
                'Captured torso shape differs from the pinned split chest')
    actual = observation.get('torsoBodyTri')

    def path(value):
        return value.replace('\\', '/').casefold().removeprefix('meshes/')

    require(isinstance(actual, str) and path(actual) == path(virtual_tri), 'Captured torso BODYTRI differs from the pinned asset')
    return observation['torsoBones']


def clearance(shape, records, observation, *, virtual_tri=None, layout=LEGACY_LAYOUT, world_forward=None):
    """Consume one actor-bound native observation, including its effective TRI values.

    The caller verifies the subject, archive winner and native capture provenance.
    This reconstructs the retained surface only. The left camera's near distance
    supplies a ball radius, and the resulting margin is separate from visibility.
    """
    require(shape.name.casefold() == TORSO_SHAPES[layout].casefold(), 'Torso shape differs from the selected layout')
    plan = observation_plan(shape, records)
    require(observation.get('phase') == 'PostVrikPostHiggs', 'Expected a co-sampled avatar phase')
    visible = [row for row in observation['shapes'] if row['name'].casefold() == plan['shape'].casefold()]
    require(len(visible) == 1 and visible[0].get('ancestorCull') is False and visible[0].get('skinned') is True,
            'Expected the unculled retained skinned torso')
    bones = captured_bones(observation, virtual_tri, layout=layout)
    missing = sorted(set(plan['bones']) - bones.keys())
    require(not missing, 'Missing influential torso bones: ' + ', '.join(missing))
    values = observation.get('effectiveMorphs')
    require(isinstance(values, dict) and all(type(values.get(name)) in (int, float) and np.isfinite(values[name])
                                             for name in plan['morphs']), 'Complete co-sampled effective TRI values required')
    near = observation['nearLeft']
    require(type(near) in (float, int) and np.isfinite(near) and near > 0, 'Invalid engine near distance')
    camera = matrix(observation['camera'])[:3, 3]
    frames = {name: matrix(bones[name]['world']) for name in plan['bones']}
    skin = Skin(shape, records, values)
    selected, triangles = np.unique(skin.faces, return_inverse=True)
    vertices = skin.support(selected, frames, None)
    surface = vertices[triangles.reshape(-1, 3)]
    distance = float(contact_fit.triangle_distance([camera], surface)[0])
    return {'triangles': len(surface), 'closestReconstructedTorsoDistanceGu': distance,
            'leftCameraBallMarginGu': distance - near, 'torsoSeparatesFromBall': distance > near,
            'orientedCenterLine': None if world_forward is None else sightline(surface, camera, world_forward, near),
            'renderedPixelsVerified': False}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('assets', type=Path,
                        help='JSON with exact nif and tri pins and the tri virtualPath')
    parser.add_argument('--pynifly', type=Path, required=True)
    parser.add_argument('--layout', choices=TORSO_SHAPES, default=LEGACY_LAYOUT,
                        help='Select split-chest-0140 for the current first-person split body')
    parser.add_argument('--observation', type=Path, help='One already admitted native avatar envelope')
    parser.add_argument('--world-forward', type=float, nargs=3, metavar=('X', 'Y', 'Z'),
                        help='World direction from the same camera sample, normal to its near plane')
    args = parser.parse_args()
    if args.world_forward and not args.observation:
        parser.error('--world-forward requires --observation')
    assets = read_json(args.assets)
    shape, records = retained_torso(assets['nif'], assets['tri'], args.pynifly, layout=args.layout)
    result = observation_plan(shape, records)
    if args.observation:
        observation = read_json(args.observation)
        require(observation.get('schema') == 'claw-vr-vrik-world-avatar/1' and observation.get('status') == 'ready',
                'Expected a ready native avatar envelope')
        result['clearance'] = clearance(shape, records, observation['sample'],
                                        virtual_tri=assets['tri']['virtualPath'], layout=args.layout,
                                        world_forward=args.world_forward)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
