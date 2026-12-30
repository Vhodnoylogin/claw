"""Replay the attached upper chest against bracketed engine camera positions.

Use the two equal pre-skin streams, one contemporaneous scene-node inventory
per pose and original NIF binds. This is neither an eye position nor a draw.
"""
from math import cos, radians, sin
from pathlib import Path, PureWindowsPath
from statistics import median
import sys
from tempfile import TemporaryDirectory

import numpy as np

from check_view import LEGACY_ALIAS, RIG, VR, probes, require, resource_paths
import autotest_geometry as ag
from player_scene import CAMERA_SAMPLES, CHEST_SIZES, chest_chunks, directions

sys.path.insert(0, str(VR.parent / 'claw/src/python/physics'))
from contact_diagnostics import nearest


def installed(root, report, temporary):
    """Open the VFS winners already checked by active_view.compare."""
    require(root is not None, 'Provide --morphbench-root to replay chest surfaces')
    sys.path.insert(0, str(Path(root) / 'app'))
    from morphbench import Config, MorphBench
    cfg = Config(Path(temporary) / 'config.json')
    cfg.set('pynifly', str(Path(root) / 'launcher/vendor/io_scene_nifly'))
    bench = MorphBench(cfg)
    sex = report['playerProfile']['sex']
    case = report['cases'][sex + '-1']['firstPerson']
    pins = {PureWindowsPath(p['path']): p for p in report['installedProfile']['vfs_pins']}

    def file(name, expected):
        p = pins[PureWindowsPath(name)]
        require(ag.digest(p['real']) == p['sha256'] == expected, 'Changed installed asset ' + name)
        return Path(p['real'])

    bench.open(file(LEGACY_ALIAS, case['nif']), file(resource_paths(sex), case['tri']),
               file(RIG, report['skeletonSha256']))
    bench.respect_file_visibility(True)
    require(bench.model.source_sha256 == case['nif'] and bench.morph_binding()['triSha256'] == case['tri'],
            'Body binding changed')
    return bench


def stream(bench, sex, phase, sample, actor):
    positions = {name: [] for name in CHEST_SIZES[sex]}
    paths, frames = {}, []
    for name, ids in chest_chunks(sex):
        row = sample(f'chest {phase} {name} {ids[0]}')
        g = row['geometry']
        ref = probes(bench, {name: ids})[name]
        path = ag.verify_mesh(g, ref, allow_sparse=True)
        require(row['actor'] == actor and g['perspective'] == 'third-person'
                and g['matches'][0]['appCulled'] is False and ref['vertices'] == CHEST_SIZES[sex][name]
                and paths.setdefault(name, path) == path, 'Changed attachment during chest readback')
        require(not frames or row['producerFrame'] > frames[-1], 'Repeated chest frame')
        frames.append(row['producerFrame'])
        positions[name].extend(v['cpuPosition'] for v in g['vertices'])
    return {k: np.asarray(v) for k, v in positions.items()}, paths, frames


def distance(shape, cpu, nodes, camera, heading):
    require(cpu.shape == (shape.vertex_count, 3) and np.isfinite(cpu).all(), 'Incomplete chest CPU positions')
    require(shape.pose_map(nodes) is not None, 'Incomplete pose for ' + shape.name)
    posed = shape.posed(cpu, nodes)
    require(posed.shape == cpu.shape and np.isfinite(posed).all(), 'Invalid reconstructed vertices')
    distances, closest, faces = nearest([camera], posed[shape.tris])
    angle = radians(heading)
    x, y, z = camera - closest[0]
    # An unsigned nearest distance alone does not say which way the camera
    # moved. Positive forward follows the actor's heading, independent of pitch.
    return dict(shape=shape.name, distanceGu=round(float(distances[0]), 4), triangle=int(faces[0]),
                forwardGu=round(float(x*sin(angle) + y*cos(angle)), 4), upGu=round(float(z), 4))


def replay(root, report, step, sample, camera):
    sex = report['playerProfile']['sex']
    actor = sample('forward-0')['actor']
    with TemporaryDirectory() as temporary:
        bench = installed(root, report, temporary)
        begin, paths, first = stream(bench, sex, 'start', sample, actor)
        end, final, last = stream(bench, sex, 'end', sample, actor)
        require(paths == final and all(np.array_equal(begin[n], end[n]) for n in begin),
                'Different pre-skin streams before and after pitch sweep')
        poses = {}
        for pose, _, _ in directions(True, 'chest'):
            readings = []
            for i in CAMERA_SAMPLES:
                label = f'{pose}-{i}'
                data = sample(label)
                frame = data['producerFrame']
                if frame not in camera[pose]['frames']:
                    continue
                g = data['geometry']
                require(data['actor'] == actor and first[-1] < frame < last[0], 'Unbracketed chest pose')
                nodes = {n['name']: ag.matrix(n['world']) for n in g['nodes']}
                require(len(nodes) == len(g['nodes']), 'Duplicate node in chest pose')
                points = [[step(prefix + label)['cam' + axis] for axis in 'XYZ']
                          for prefix in ('camera before ', 'camera after ')]
                center = np.mean(points, axis=0)
                surfaces = []
                for name, vertices in begin.items():
                    row, = [m for m in g['matches'] if m['path'] == paths[name]]
                    require(row['name'] == name and row['appCulled'] is False, 'Chest attachment hidden or replaced')
                    surfaces.append(distance(bench.model.shape(name), vertices, nodes, center,
                                             step('heading ' + label)['returned']))
                best = min(surfaces, key=lambda x: x['distanceGu'])
                readings.append(dict(frame=frame, bracketDriftGu=round(float(np.linalg.norm(center - points[0])*2), 4),
                                     **best))
            require(readings and len(readings) == len(camera[pose]['frames']), 'Missing chest observation')
            poses[pose] = dict(medianGu=median(x['distanceGu'] for x in readings), observations=readings)
        return dict(scope='camera-center-to-reconstructed-chest', renderedEyes=False, shapes=CHEST_SIZES[sex],
                    firstFrames=first, lastFrames=last, poses=poses)
