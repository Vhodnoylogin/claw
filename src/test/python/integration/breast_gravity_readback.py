"""Replay measured FSMP P1 movement on the precise Morphbench breast surface."""

from argparse import ArgumentParser
from hashlib import file_digest
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from breast_attachment_world import observer_matrix, observe
from breast_gravity_scene import MORPH, NODES, SIDES
import fsmp_probe
from breast_gravity_motion import movement_samples
from p1_surface_replay import surface_contribution


def poses(path, mode, stage, *, resumed=False):
    scene = json.loads(path.read_bytes())
    if scene['status'] != 'CAPTURE_COMPLETE' or scene['gravityMode'] != mode:
        raise ValueError('Expected a completed and correctly labeled scene')
    actors = scene['series'][stage]['actors']
    wolf, = [spec for name, spec in actors.items() if name.endswith('Wolf')]
    label = f'cbbe-{stage}-profile'
    rows = (scene['resumedSamples'][label] if resumed else scene['gravitySamples'][label]['observations'])
    samples = [observe(row, wolf['reference'], wolf['base'], NODES, (MORPH,), weight=50.) for row in rows]
    for pose in samples:
        left, right = (pose['nodes'][node]['world']['translation'] for node in NODES[::2])
        if right[0] - left[0] <= 16. or abs(right[1] - left[1]) >= 6.:
            raise ValueError('A breast observation was taken outside the profile pose')
    return samples


def rel(pose, side):
    nodes = pose['nodes']
    return observer_matrix(fsmp_probe.relative(nodes[f'NPC {side} Breast P1']['world'],
                                               nodes[f'NPC {side} PreBreast P1']['world']))


def motion_poses(path, mode, stage):
    scene = json.loads(path.read_bytes())
    if scene['status'] != 'CAPTURE_COMPLETE' or scene['gravityMode'] != mode:
        raise ValueError('Expected a completed and correctly labeled motion scene')
    wolf = scene['locomotionSubject']
    record = scene['locomotion'][f'cbbe-{stage}-profile']
    rows = [record['baseline'], *record['observations']]
    samples = [observe(row, wolf['reference'], wolf['base'], NODES, (MORPH,),
                       weight=wolf['weight'], actor_role="owned-player") for row in rows]
    for previous, sample in zip(samples[:-1], samples[1:], strict=True):
        if sample['guard'] != previous['guard'] or sample['sample'] <= previous['sample']:
            raise ValueError('Locomotion was sampled across a gap in actor identity or time')
    moving, travel = movement_samples(rows, [sample['time'] for sample in samples])
    if len(moving) < 4 or travel < 20. or moving != record['movingSamples']:
        raise ValueError(f'No qualified locomotion evidence for {mode}/{stage} ({len(moving)} samples, {travel:.3f} GU)')
    admit = [samples[i + 1] for i in moving]
    residuals = {side: max(float(np.max(np.abs(rel(pose, side) -
                         observer_matrix(pose['nodes'][f'NPC {side} Breast P1']['local'])))) for pose in admit)
                 for side in SIDES}
    return admit, {'movingSamples': len(moving), 'netTravelGU': travel,
                   'localWorldMaxComponentResidual': residuals}


def match_gait(reference, gravity):
    """Pair the closest animated anchor poses without using the breast result."""
    def anchors(pose):
        parent = np.linalg.inv(observer_matrix(pose['root']))
        return np.stack([parent @ observer_matrix(pose['nodes'][name]['world']) for name in NODES[::2]])

    control_anchors = np.stack(list(map(anchors, reference)))
    active_anchors = np.stack(list(map(anchors, gravity)))
    delta = active_anchors[:, None] - control_anchors[None, :]
    turns = np.max(np.abs(delta[:, :, :, :3, :3]), axis=(2, 3, 4))
    travel = np.max(np.abs(delta[:, :, :, :3, 3]), axis=(2, 3))
    distance = np.hypot(turns / .12, travel / 1.5)
    nearest = distance.argmin(axis=1)
    pairs = [(int(i), int(j)) for i, j in enumerate(nearest) if distance[i, j] <= 1.]
    if len(pairs) < 4 or len({j for _, j in pairs}) < 4:
        raise ValueError('Fewer than four comparable animated control poses')
    return [reference[j] for _, j in pairs], [gravity[i] for i, _ in pairs], {
        'pairs': len(pairs), 'uniqueControlSamples': len({j for _, j in pairs}),
        'maxAnchorRotationComponentDiff': float(max(turns[i, j] for i, j in pairs)),
        'maxAnchorTranslationComponentDiffGU': float(max(travel[i, j] for i, j in pairs)),
    }


def read_shapes(nif, bench, rig):
    shapes = {}
    for shape in nif.shapes:
        names = tuple(shape.bone_weights)
        bones = [f'NPC {side} Breast P1' for side in SIDES]
        if not all(bone in names for bone in bones):
            continue
        skin = rig.matrix(shape.global_to_skin)
        matrices = {side: rig.matrix(shape.get_shape_skin_to_bone(bone)) @ skin
                    for side, bone in zip(SIDES, bones, strict=True)}
        weights = rig.read_weights(shape, names)
        influence = weights[:, [names.index(bone) for bone in bones]].T
        relevant = influence.max(axis=0) > .05
        if not relevant.any():
            continue
        vertices = {}
        for stage, value in (('00', 0.), ('80', 1.)):
            bench.set_slider(MORPH, value)
            vertices[stage] = np.asarray(bench.deformed(shape.name), dtype=float)[relevant]
        shapes[shape.name] = (vertices, weights[relevant], influence[:, relevant], matrices)
    return shapes


def score(shapes, tail, reference, gravity, stage, *, minimum_samples=12, paired=False):
    """Use the control pose in the measured anchor frame of each gravity sample."""
    expected = 1. if stage == '80' else 0.
    for samples in (tail, reference, gravity):
        if (len(samples) < minimum_samples or any(abs(p['morphs'][MORPH] - expected) >= 1e-5 for p in samples)):
            raise ValueError('Missing settled samples or effective morph mismatch')
    controls = {side: np.stack([rel(pose, side) for pose in reference]) for side in SIDES}
    tail_controls = {side: np.stack([rel(pose, side) for pose in tail]) for side in SIDES}
    motion = {side: {'worldDelta': [], 'localPitchDegrees': []} for side in SIDES}
    down = {name: [] for name in shapes}
    for index, pose in enumerate(gravity):
        differences = {}
        for side in SIDES:
            name = f'NPC {side} PreBreast P1'
            current = rel(pose, side)
            rotation = observer_matrix(pose['nodes'][name]['world'])[:3, :3]
            # Parent-relative P1 transforms are stable when the unloaded solver
            # does not write. Use the registered, zero-gravity lane as the
            # physical control, and report its spread and the tail-only spread.
            candidates = controls[side]
            if paired:
                control = candidates[index]
            else:
                mid = np.median(candidates, axis=0)
                control = candidates[np.linalg.norm(candidates - mid, axis=(1, 2)).argmin()]
            differences[side] = rotation @ (current - control)[:3, :]
            rotation_delta = current[:3, :3] @ np.linalg.inv(control[:3, :3])
            motion[side]['worldDelta'].append(differences[side][:, 3].tolist())
            motion[side]['localPitchDegrees'].append(float(np.degrees(np.arctan2(rotation_delta[2, 1], rotation_delta[1, 1]))))
        for role, (vertices, weights, influence, binds) in shapes.items():
            transforms = []
            for side in SIDES:
                full = np.zeros((4, 4))
                full[:3, :] = differences[side]
                transforms.append(full @ binds[side])
            _, delta = surface_contribution(vertices[stage], weights, influence, transforms)
            down[role].append(-delta[:, 2])

    return {
        'worldUnits': 'Skyrim game units',
        'morph': expected,
        'boneMovement': {side: {'medianWorldDelta': np.median(motion[side]['worldDelta'], axis=0).tolist(),
                                'medianLocalPitchDegrees': float(np.median(motion[side]['localPitchDegrees'])),
                                'tailOnlyControlSpreadGU': fsmp_probe.spread(tail_controls[side][:, :3, 3].tolist()),
                                'zeroGravityControlSpreadGU': fsmp_probe.spread(controls[side][:, :3, 3].tolist())}
                         for side in SIDES},
        'surfaces': {role: {'p90DownGU': float(np.quantile(np.median(values, axis=0), .9)),
                            'peakDownGU': float(np.max(np.median(values, axis=0))),
                            'perSampleP90DownGU': np.quantile(values, .9, axis=1).tolist()}
                     for role, values in down.items()},
    }


def pin(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ('tail-only', 'zero-gravity', 'gravity', 'nif', 'tri', 'skeleton', 'morphbench', 'config'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--locomotion', action='store_true')
    parser.add_argument('--match-gait', action='store_true')
    args = parser.parse_args()
    if args.match_gait and not args.locomotion:
        parser.error('--match-gait requires --locomotion')
    sys.path.insert(0, str(args.morphbench/'src/main'))
    from morphbench.api import MorphBench
    from morphbench.config import Config
    from attachment_audit import helpers

    config = Config(args.config)
    bench = MorphBench(config)
    bench.open(str(args.nif), str(args.tri), str(args.skeleton))
    _, rig = helpers()
    api, _, _ = rig.load_pynifly(Path(json.loads(args.config.read_bytes())['pynifly']))
    shapes = read_shapes(api.NifFile(str(args.nif)), bench, rig)
    result = {}
    resumed = {}
    motion = {}
    has_resumed = bool(json.loads(args.gravity.read_bytes()).get('resumedSamples'))
    for stage in ('00', '80'):
        if args.locomotion:
            tail = poses(args.tail_only, 'tail-only', stage)
            control, control_motion = motion_poses(args.zero_gravity, 'zero-gravity', stage)
            gravity, active_motion = motion_poses(args.gravity, 'gravity', stage)
            motion[stage] = {'zeroGravity': control_motion, 'gravity': active_motion}
            if args.match_gait:
                control, gravity, match = match_gait(control, gravity)
                motion[stage]['gaitMatch'] = match
            result[stage] = score(shapes, tail, control, gravity, stage, minimum_samples=4, paired=args.match_gait)
        else:
            samples = [poses(path, mode, stage) for path, mode in ((args.tail_only, 'tail-only'),
                       (args.zero_gravity, 'zero-gravity'), (args.gravity, 'gravity'))]
            result[stage] = score(shapes, *samples, stage)
        if has_resumed:
            resumed_poses = poses(args.gravity, 'gravity', stage, resumed=True)
            resumed[stage] = {side: np.median([rel(pose, side)[:3, 3] for pose in resumed_poses], axis=0).tolist()
                              for side in SIDES}
    small, large = (result[stage]['surfaces']['head']['p90DownGU'] for stage in ('00', '80'))
    positive_bilateral = all(size['boneMovement'][side]['medianWorldDelta'][2] < -.02
                             for size in result.values() for side in SIDES)
    print(json.dumps({'inputsSha256': {key: pin(path) for key, path in vars(args).items() if isinstance(path, Path) and path.is_file()},
                      'toolRevision': subprocess.check_output(['git', '-C', str(args.morphbench), 'rev-parse', 'HEAD'], text=True).strip(),
                      'scope': 'Live bone samples and offline Morphbench-deformed vertices. P1 skinning contribution only, no render synchronization.',
                      'sizes': result, 'resumedAnimationP1RelativeTranslationGU': resumed, 'locomotion': motion,
                      'checks': {'bothBonesDown': positive_bilateral,
                          'headSurfaceAdditionalP90DownGU': large - small,
                          'largerMorphDropsMore': positive_bilateral and small > .02 and large - small > .02}},
                     indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
