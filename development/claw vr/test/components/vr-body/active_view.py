"""Compare the equipped player body in Autotest Geometry with the installed MorphBench view."""
from __future__ import annotations

import argparse
import json
from pathlib import Path, PureWindowsPath
import re

from check_view import LEGACY_ALIAS, RIG, SE_READER, require


def reference(report):
    """The first-person resource is equipped under the world root by VRIK."""
    profile = report['playerProfile']
    sex = profile['sex']
    require(report['scope'] == 'nif-file' and report['runtimeEvaluated'] is False
            and sex in ('female', 'male') and profile['path'] == LEGACY_ALIAS, 'Wrong reference profile')
    first, last = (report['cases'][f'{sex}-{weight}']['firstPerson'] for weight in (0, 1))
    require(first == last and last['nif'] == profile['sha256'], 'The endpoints or alias disagree')
    sizes = last['sizes']
    visible, hidden = map(set, (last['visible'], last['hidden']))
    require(visible.isdisjoint(hidden) and set(sizes) == visible | hidden
            and {'body', 'body_CLAWChest', 'claws'} <= visible and {'eyes', 'head', 'mouth'} <= hidden,
            'Incomplete body reference')
    expected = {name.casefold(): (name in hidden, *size) for name, size in sizes.items()}
    require(len(expected) == len(sizes), 'Ambiguous reference names')
    return expected


def check_vfs(report, proof):
    """Only consume a successful Autotest prelaunch observation for this profile."""
    pins = report['installedProfile']['vfs_pins']
    required = {PureWindowsPath(pin['path']): pin for pin in pins}
    require(len(required) == len(pins)
            and required.get(PureWindowsPath(LEGACY_ALIAS), {}).get('sha256') == report['playerProfile']['sha256']
            and required.get(PureWindowsPath(RIG), {}).get('sha256') == report['skeletonSha256']
            and required.get(PureWindowsPath(SE_READER), {}).get('absent') is True,
            'Incomplete profile pins')
    verify_providers(required, proof)


def verify_providers(required, proof):
    groups = [proof['observation']] if 'observation' in proof else [b['recheck'] for b in proof['batches']]
    winners = {}
    for group in groups:
        require(group['complete'] is True, 'Incomplete VFS observation')
        for row in group['files']:
            path = PureWindowsPath(row['path'])
            require(path not in winners, f'Duplicate VFS entry for {path}')
            winners[path] = row
    for name, pin in required.items():
        require(name in winners, f'Unobserved VFS entry for {name}')
        observed = winners[name]
        if pin.get('absent'):
            require(observed['status'] == 'not-found', f'Unexpected {name}')
        else:
            require(observed['status'] == 'verified' and observed['sha256'] == pin['sha256']
                    and PureWindowsPath(observed['real']) == PureWindowsPath(pin['real']), f'Wrong supplier for {name}')


def match_body(expected, geometry):
    require(geometry['status'] == 'inventory' and geometry['perspective'] == 'third-person'
            and geometry['origin'] == 'engine_world', 'Expected an inventory of the world root')
    rows = geometry['matches']
    require(geometry['matchCount'] == len(rows), 'Partial inventory')
    paths, parents, found, missing_sizes = set(), set(), set(), set()
    for row in rows:
        name, path = row['name'].casefold(), row['path']
        require(re.fullmatch(r'0(?:\.[0-9]+)+', path) and path not in paths, 'Ambiguous shape path')
        paths.add(path)
        if name not in expected:
            continue
        require(name not in found, f'Duplicate {name} in the player scene')
        found.add(name)
        parents.add(path.rsplit('.', 1)[0])
        hidden, vertices, triangles = expected[name]
        require(row['appCulled'] is hidden, f'Unexpected visibility for {name}')
        require(row['skinned'] is True and vertices > 0 and triangles > 0, f'Unexpected skin for {name}')
        if row.get('countSource') == 'unavailable' and row['vertexCount'] == row['triangleCount'] == 0:
            # Geometry 1.0.2 may reject a partition list containing an empty section.
            # Keep the observed culling decision, never invent the runtime dimensions.
            missing_sizes.add(name)
        else:
            require(row.get('countSource') != 'unavailable' and row['vertexCount'] == vertices
                    and row['triangleCount'] == triangles, f'Unexpected geometry for {name}')
    require(found == expected.keys(), f'Missing shapes {sorted(expected.keys() - found)}')
    require(len(parents) == 1, 'The body is split across different scene branches')
    parent, = parents
    require(sum(path.startswith(parent + '.') for path in paths) == len(found), 'Extra geometry in the body')
    return parent, missing_sizes


def player_observation(state, step, *, provider='geometry'):
    """Bind each player sample to the final owned world and expected observer."""
    origin, data = step['evidence'], step['result']
    source, sample = origin['provider']['sample'], data['sample']
    actor, game = data['actor'], origin['game']
    require(provider in ('geometry', 'cbpc') and step['extension']['extension'] == 'autotest.' + provider
            and step['extension']['operation'] == 'sample'
            and data['provider'] == 'autotest_' + provider and origin['gameEdition'] == 'vr'
            and origin['runId'] == state['id'] and game == state['game'] == source['game']
            and game['pid'] == data['process']['pid'] and game['birth'] == data['process']['createdFileTime100ns']
            and actor['form'] == 20 and actor['runtimeHandle'] > 0
            and data['available'] is True and data['ok'] is True
            and (data.get('truncated') is False or (provider == 'cbpc' and 'truncated' not in data))
            and source['epoch'] == data['lifecycleEpoch'] == sample['lifecycleEpoch']
            and source['worldGeneration'] == origin['worldGeneration'] == state['ownedWorldGeneration']
            and source['sequence'] == sample['sequence'], 'Stale or incomplete player sample')
    return data


def compare(report, state, steps):
    expected = reference(report)
    proof = state['vrSkseDispatch']['prelaunchVfs']
    require(state['gameEdition'] == 'vr' and state['id'] == proof['runId'], 'Wrong VR run')
    check_vfs(report, proof)
    identity, frames, sequence = None, [], None
    unavailable = {}
    for step in steps:
        origin, data = step['evidence'], player_observation(state, step)
        source, sample = origin['provider']['sample'], data['sample']
        branch, missing = match_body(expected, data['geometry'])
        current = (data['actor'], source['epoch'], source['worldGeneration'], branch, origin['scenarioSha256'])
        require(identity is None or identity == current, 'Actor, world or scene branch changed')
        identity = current
        frame = data['producerFrame']
        require(type(frame) is int and frame > 0 and (not frames or frame > frames[-1]), 'Reused frame')
        current_sequence = sample['sequence']
        require(type(current_sequence) is int and current_sequence >= 0
                and (sequence is None or current_sequence > sequence), 'Reused or out-of-order sample')
        sequence = current_sequence
        frames.append(frame)
        for name in sorted(missing):
            unavailable.setdefault(name, []).append(frame)
    require(frames, 'No samples')
    return dict(scope='attached-player-geometry', sex=report['playerProfile']['sex'], branch=branch,
                frames=frames, visible=sum(not row[0] for row in expected.values()), shapes=len(expected),
                sizesComplete=not unavailable, missingSizes=unavailable, eyeVisibilityEvaluated=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path, help='check-vr-view report with physical suppliers')
    parser.add_argument('state', type=Path, help='Autotest state.json from the same run')
    parser.add_argument('samples', type=Path, nargs='+', help='Ordered player inventories in one transformation')
    args = parser.parse_args()
    load = lambda path: json.loads(path.read_bytes())
    verdict = compare(load(args.reference), load(args.state), map(load, args.samples))
    print(json.dumps(verdict, indent=2))
    if not verdict['sizesComplete']:
        raise SystemExit(2)
