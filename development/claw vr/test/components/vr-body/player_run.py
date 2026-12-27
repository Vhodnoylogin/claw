"""Verify one managed VR transformation against the exact MorphBench input and human inventory."""
import argparse
from collections import Counter
import json
from pathlib import Path

from active_view import compare
from check_view import require
import autotest_geometry as ag
from player_pose_readback import verify_rig_log
from player_scene import DIRECTIONS, GEOMETRY_VERSION, PROBES, RETURN_SAMPLES, scenario


def inventory(data):
    g = data['geometry']
    require(not data['truncated'] and g['status'] == 'inventory' and g['perspective'] == 'third-person'
            and g['origin'] == 'engine_world' and g['matchCount'] == len(g['matches']) > 0,
            'Missing world inventory')
    return Counter((r['name'].casefold(), r['vertexCount'], r['triangleCount']) for r in g['matches'])


def restoration(original, snapshots, sex):
    before = inventory(original)
    body = '3ba' if sex == 'female' else 'himbo - body hp'
    require(any(name == body and v > 0 and t > 0 for name, v, t in before), 'Unknown human model')
    identical = []
    previous = 0
    for row in snapshots:
        require(row['producerFrame'] > previous, 'Repeated return frame')
        previous = row['producerFrame']
        restored = inventory(row) == before
        require(restored or not any(identical), 'A different model reappeared after human restoration')
        identical.append(restored)
    require(len(identical) == RETURN_SAMPLES and all(identical[-3:]), 'Human geometry did not settle')
    return dict(samples=len(identical), firstMatch=identical.index(True) + 1, matched=sum(identical))


def verify_timer(states):
    require(len(states) == RETURN_SAMPLES and all(type(state) is bool for state in states),
            'Missing timer observation')
    require(not states[-1] and states == sorted(states, reverse=True), 'Timer still running or restarted')


def verify(managed, report):
    sex = report['playerProfile']['sex']
    run = Path(ag.read(managed)['run'])
    state = ag.read(run / 'state.json')
    termination = ag.read(run / 'result.json')['gameTermination']
    require(state['id'] == run.name and state['done'] and state['restored'] and not state['restoreErrors']
            and termination['game'] == state['game'] and termination['kind'] == 'normal_close'
            and termination['identityVerified'] and termination['exitCode'] == 0
            and termination['forcedGameStop'] is False
            and ag.read(run / 'original-saves-final.json')['status'] == 'unchanged', 'Incomplete VR restoration')
    expected = scenario(sex)
    require(ag.read(run / 'scenario.json') == expected, 'Unexpected player test')
    manifest, = [p for p in (run / 'test-extensions').glob('*.json') if ag.read(p)['id'] == ag.EXTENSION]
    samples = {name: row for name, _, row in ag.extension_samples(
        managed, manifest, ag.EXTENSION, GEOMETRY_VERSION, edition='vr')}
    index = {s['name']: i for i, s in enumerate(expected['steps'])}
    def step(name):
        return ag.read(run / f'step-{index[name]:03}.json')

    holds = [f'{prefix}-{i}' for prefix, _, n in DIRECTIONS for i in range(n)]
    result = compare(report, state, (step(name) for name in holds))
    require(result['sizesComplete'], 'Unobserved player mesh sizes')
    result['return'] = restoration(samples['human meshes'],
        (samples[f'return-{i}'] for i in range(RETURN_SAMPLES)), sex)
    verify_timer([step(f'return timer-{i}')['returned'] for i in range(RETURN_SAMPLES)])
    result['rig'] = verify_rig_log((run / 'evidence/CLAWDistribution.log').read_text(encoding='utf8').splitlines())
    result['meshes'] = {}
    for name, ids in PROBES.items():
        ref = report['playerProfile']['probes'][name]
        geometry = samples['mesh ' + name]['geometry']
        path = ag.verify_mesh(geometry, ref, allow_sparse=True)
        require(ref['indices'] == ids and geometry['matches'][0]['appCulled'] is False
                and all(any(row['path'] == path and row['name'].casefold() == name
                            for row in samples[label]['geometry']['matches']) for label in holds), 'Changed shape')
        if name == 'fur_arms':
            partitions = geometry['partitions']
            expected_rows = ([(0, 0, [-1] * len(ids))] if sex == 'female' else []) + [
                (ref['vertices'], ref['triangles'], ids)]
            require([(p['vertices'], p['triangles'], p['selectedLocalRows']) for p in partitions] == expected_rows,
                    'Changed partition numbering')
        result['meshes'][name] = dict(path=path, topology=ref['topology'], probes=len(ids),
                                    missingSlots=geometry['missingBoneNodes'])
    for name in ('morph', 'torso'):
        value = step(name)['returned']
        require(value == step(name + ' applied')['returned'] and step('post ' + name)['returned'] == 0
                and (name != 'morph' or value > 0), 'Incorrect morph lifecycle')
        result[name] = value
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('managed', type=Path)
    parser.add_argument('reference', type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.managed, ag.read(args.reference)), indent=2, allow_nan=False))
