"""Project the exact native VR contact shapes onto the corresponding MorphBench skin."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'src/components/contacts'))
from profiles import assets, indexes, require, SOURCE, stock


def export_text(rows):
    groups = defaultdict(list)
    for slot, (node, xyz) in rows.items():
        ends = [xyz[:3], xyz[3:6]]
        if slot == 20:
            require(ends[0] == ends[1], 'Muzzle is not a sphere')
            ends.pop()
        groups[node].append(' & '.join(','.join(format(x, '.9g') for x in [*v, xyz[6]]) for v in ends))
    return '\n'.join(['[AffectedNodes]', *groups,
                      *(s for node, items in groups.items() for s in ('[' + node + ']', *items)), ''])


def cases(morphs):
    yield 'neutral', 0, {}
    yield 'middle', 50, {}
    yield 'heavy', 100, {}
    yield 'muzzle', 50, {'CLAWHeadMuzzleLong': 1, 'CLAWHeadMuzzleWide': 1}
    yield 'ears', 50, {'CLAWHeadEarSize': 1, 'CLAWHeadEarTilt': 1}
    yield 'tail', 50, {'CLAWTailLength': 1, 'CLAWTailLift': 1, 'CLAWTailFluff': 1}
    yield 'torso', 75, {'CLAWTorsoBellyRound': 1, 'CLAWTorsoChestSize': 1, 'CLAWTorsoBreastSize': 1}
    yield 'mixed', 70, {m: (idx % 7) / 7 for idx, m in enumerate(morphs)}
    yield 'return', 0, {}


def rows_from_text(lines):
    result = {}
    for line in lines:
        slot, node, *coords = line.split()
        require(len(coords) == 7 and int(slot) not in result, 'Ambiguous native contact')
        result[int(slot)] = (node, list(map(float, coords)))
    return result


def evaluate(exe, key, morphs, frames, names, samples):
    command = [str(exe), *key.split('-')]
    # The executable reports the compiled frame order before reading any sample.
    probe = subprocess.run(command, input='', text=True, capture_output=True, check=True)
    order = []
    for row in probe.stdout.split('READY')[0].splitlines():
        label, shape, slot, name = row.split('\t')
        if int(shape) < 0:
            require(np.allclose(frames[label], frames[name], atol=1e-5, rtol=0), 'Receiver origin changed')
            order.append(label)
        else:
            require(names[int(shape)][int(slot)] == name, 'Incorrect indexed skin input ' + label)
            order.append(name)
    matrices = np.asarray([frames[node] for node in order])[:, :3, :].ravel().tolist()
    data = '\n'.join(' '.join(map(str, [weight / 100, *(sliders.get(m, 0) for m in morphs), *matrices]))
                     for _, weight, sliders in samples) + '\n'
    run = subprocess.run(command, input=data, text=True, capture_output=True, check=True)
    for frame in run.stdout.split('READY\n')[1].split('END\n')[:-1]:
        yield rows_from_text(frame.splitlines())


def check(args):
    sys.path.insert(0, str(args.morphbench))
    from morphbench import Config, MorphBench
    from morphbench.colliders import Capsule
    from presenters.physics_document import parse_document
    args.out.mkdir(parents=True, exist_ok=False)
    cfg = Config(args.out / 'settings.json')
    cfg.set('pynifly', str(args.pynifly))
    report = {'native': stock.pin(args.exe), 'skeleton': stock.pin(args.skeleton),
              'support': stock.pin(SOURCE), 'application': str(args.morphbench), 'results': []}
    recipe = json.loads(SOURCE.read_bytes())
    samples = list(cases(recipe['morphs']))
    for key, spec in recipe['profiles'].items():
        base = assets(args.core, args.body, key)
        bench = MorphBench(cfg)
        nif, tri = Path(str(base) + '_0.nif'), base.with_suffix('.tri')
        require(stock.pin(nif)['sha256'] == spec['nif'] and stock.pin(tri)['sha256'] == spec['tri'], 'Body drift')
        bench.open(nif, tri, args.skeleton)
        bench.workspace_mode('physics')
        frames = bench.slots_anchors()
        used = sorted({name for row in spec['slots'] if row for name in row[1]})
        bench.respect_file_visibility(True)
        visibility = bench.file_visibility()
        report.setdefault('visibility', {})[key] = visibility
        visible = {s['name'] for s in visibility['shapes'] if s['inspectionVisible']}
        require(visibility['complete'] and set(used) <= visible, 'Hidden or unknown contact surface')
        if key.startswith('player-'):
            require(len(visible) == 10 and 'head' not in visible and 'eyes' not in visible,
                    'First-person visibility changed')
        names = [bench.model.shape(name).bone_order() for name in used]
        projected = evaluate(args.exe, key, recipe['morphs'], frames, names, samples)
        for (case, weight, sliders), rows in zip(samples, projected, strict=True):
            stem = args.out / (key + '-' + case)
            text = export_text(rows)
            stem.with_suffix('.txt').write_text(text, encoding='ascii', newline='\n')
            bench.set_sliders({k: v for k, v in sliders.items() if k in bench.morphs()}, replace=True)
            bench.physics_replace(parse_document('cbpc', text))
            bench.physics_weight(weight)
            require(bench.physics_export('cbpc') == text, 'MorphBench changed the untouched contact bank')
            preview = bench.physics_envelopes('cbpc')
            contacts = [r for r in preview['records'] if r['type'] == 'contact']
            require(len(contacts) == len(rows) and preview['lines'], 'Missing MorphBench contacts or wireframe')
            vertices = {name: bench.display_vertices(name) for name in used}
            errors, gaps = [], {}
            for (slot, (node, coords)), contact in zip(rows.items(), contacts, strict=True):
                require(contact['node'] == node and contact['status'] == 'resolved', 'Unresolved ' + node)
                ends = contact['world_endpoints']
                require(len(ends) == (1 if slot == 20 else 2), 'Incorrect primitive kind')
                for i, xyzr in enumerate(ends):
                    want = np.array(frames[node]) @ [*coords[i*3:i*3+3], 1.]
                    radius = np.linalg.norm(np.array(frames[node])[:3, 0]) * coords[6]
                    errors.append(max(abs(xyzr - np.array([*want[:3], radius]))))
                cap = Capsule(node, slot, ends[0][:3], ends[-1][:3], ends[0][3])
                ids = spec['slots'][slot][1]
                points = np.vstack([vertices[name][list(indexes(ranges, len(vertices[name])))] for name, ranges in ids.items()])
                gaps[slot] = float(max(cap.distance_to(points)))
            row = dict(profile=key, case=case, weight=weight, morphs=sliders, count=len(rows),
                       maxEndpointError=max(errors), maxSupportGap=max(gaps.values()), gaps=gaps,
                       export=stock.pin(stem.with_suffix('.txt')))
            report['results'].append(row)
            print(key, case, len(rows), 'endpoint', max(errors), 'gap', row['maxSupportGap'], flush=True)
            if case == 'neutral':
                baseline = rows
            if case == 'return':
                require(rows == baseline, 'Neutral reset did not restore the original profile')
            stock.write_json(args.out / 'report.json', report)
    require(all(row['maxEndpointError'] < 0.00005 and row['maxSupportGap'] <= 0.00005
                for row in report['results']), 'Contact geometry differs, inspect report.json')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('core', 'body', 'skeleton', 'pynifly', 'morphbench', 'exe', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    check(parser.parse_args())
