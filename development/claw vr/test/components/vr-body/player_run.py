"""Verify one managed VR transformation against the exact MorphBench input and human inventory."""
import argparse
from collections import Counter
import json
from math import dist, isfinite
from pathlib import Path
import re
from statistics import median

from active_view import compare, player_observation
from check_view import require
import autotest_geometry as ag
from player_pose_readback import verify_rig_log
from player_scene import (CAMERA_SAMPLES, DIRECTIONS, GEOMETRY_VERSION, HIMBO_ARMOR, HIMBO_POINTS, INPUTS, LOOKS, PROBES, REGISTRATION_SAMPLES,
                          RETURN_SAMPLES, directions, journal_intervals, reload_option, scenario)


def inventory(data):
    g = data['geometry']
    require(not data['truncated'] and g['status'] == 'inventory' and g['perspective'] == 'third-person'
            and g['origin'] == 'engine_world' and g['matchCount'] == len(g['matches']) > 0,
            'Missing world inventory')
    return Counter((r['name'].casefold(), r['vertexCount'], r['triangleCount']) for r in g['matches'])


def armor_topology(sample, pins):
    # The single-shape HIMBO fixture can inherit the armor's runtime name.
    # Match both installed weight endpoints and both geometry observations.
    root = 'meshes/actors/character/character assets/malebody_'
    files = {p['path'].replace('\\', '/').lower(): p.get('sha256') for p in pins}
    require(files.get(root + '0.nif') == '4f72e36d456ff60fccc5bd99612dd28dd4bfc017d49276952caf6b458bc8f5bb'
            and files.get(root + '1.nif') == '12cbb4624f74f1d7182545d4bb7d9dc3dc1c2e4218df02e5254925b410fd060d',
            'Different HIMBO endpoints')
    digest = 'eab7df6f56b4d3ce'
    for label in ('human meshes', f'return-{RETURN_SAMPLES - 1}'):
        observed = sample('armor ' + label)
        g = observed['geometry']
        require(not observed['truncated'] and g['status'] == 'available' and g['topologyStatus'] == 'available'
                and g['matchCount'] == len(g['matches']) == 1, 'Incomplete armor observation')
        mesh, topology = g['matches'][0], g['topology']
        require(mesh['name'] == HIMBO_ARMOR and mesh['skinned'] and not mesh['dynamic']
                and mesh['vertexCount'] == 14597 and mesh['triangleCount'] == topology['triangleCount'] == 28346
                and digest in (topology['directFNV64'], topology['mappedFNV64']), 'Different HIMBO armor topology')
        require(g['origin'] == 'engine_world' and g['perspective'] == 'third-person'
                and g['vertexStatus'] == 'available' and g['vertexSamples'] == len(HIMBO_POINTS)
                and [v['index'] for v in g['vertices']] == list(HIMBO_POINTS)
                and all(dist(v['cpuPosition'], HIMBO_POINTS[v['index']]) < .00005 for v in g['vertices']),
                'Unexpected HIMBO vertex samples')
        source = sample(label)
        require(observed['producerFrame'] >= source['producerFrame']
                and [m['path'] for m in source['geometry']['matches'] if m['name'] == HIMBO_ARMOR] == [mesh['path']],
                'Ambiguous armor path')
    return digest


# Names and counts of the two stock shapes at both endpoints in Skyrim VR
# Meshes0.bsa. RaceMenu's Body overlays can have the same vertex counts.
STOCK_BODY = {
    'male': (('maleunderwearbody:0', 1385, 2432), ('maleunderwear_1', 417, 516)),
    'female': (('femaleunderwearbody:0', 1353, 2412), ('femaleunderwear', 676, 688)),
}


def restoration(original, snapshots, sex, *, armor=False, vanilla=False):
    before = inventory(original)
    body = '3ba' if sex == 'female' else 'himbo - body hp'
    if vanilla:
        require(not armor and all(before[key] == 1 for key in STOCK_BODY[sex]), 'Unknown vanilla body')
    elif armor:
        require(sex == 'male' and before[HIMBO_ARMOR.casefold(), 14597, 28346] == 1, 'Unknown armor model')
    else:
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


def contact_sample(sex, value):
    parts = value.split('|')
    fields = dict(pair.split('=', 1) for pair in parts)
    require(len(fields) == len(parts) and fields.keys() >= {'generation', 'ledger', 'status'},
            'Ambiguous contact sample')
    require(fields.get('sex') == str(int(sex == 'female')) and fields.get('active') == 'TRUE',
            'Wrong player or inactive integration')
    sample = {key: int(fields[key]) for key in ('status', 'generation', 'ledger')}
    if 'busyRetries' in fields:
        retries = int(fields['busyRetries'])
        require(0 <= retries <= 20 and (sample['status'] != 8 or retries == 20), 'Invalid busy wait')
        sample['busyRetries'] = retries
    return sample


def verify_contacts(sex, expected, replies):
    """The player alias may retain reserved indices after the receiving rig disappears."""
    require(len(replies) == len(DIRECTIONS) + 1 and type(expected) is int and 0 < expected <= 128,
            'Incomplete contact controls')
    samples = [contact_sample(sex, value) for value in replies]
    active, back = samples[:-1], samples[-1]
    require(any(s['status'] == 4 for s in active), 'No observed contact acknowledgment')
    require(all(s['status'] in (4, 8) and s['ledger'] == expected for s in active)
            and len({s['generation'] for s in active}) == 1, 'Incomplete or replaced contact bank')
    require((back['status'], back['ledger']) in ((10, expected), (7, 0), (2, 0)),
            'Player contacts still live or cleanup unconfirmed')
    return dict(beast=active, human=back, reserved=back['status'] == 10)


def initial_contacts(sex, count, step):
    require(type(count) is int and 0 < count <= 128, 'Invalid contact capacity')
    samples = [contact_sample(sex, step(f'registration {i}')['returned']) for i in range(REGISTRATION_SAMPLES)]
    full = [i for i, row in enumerate(samples) if (row['status'], row['ledger']) == (4, count)]
    require(len(full) >= 2 and full == list(range(full[0], len(samples))), 'Registration did not settle')
    require(all(row['status'] in (0, 1, 8) and row['ledger'] == 0 for row in samples[:full[0]]),
            'Partial or rejected initial registration')
    require(all(row['generation'] == samples[-1]['generation'] for row in samples[full[0]:]),
            'Initial contact generation changed')
    return dict(samples=samples, firstComplete=full[0] + 1)


def verify_journal(sex, expected, step, sample, generation, journal=True):
    name, _, count = DIRECTIONS[0]
    previous = sample(f'{name}-{count - 1}')
    checks = []
    for index, _ in enumerate(journal_intervals(journal), 1):
        prefix = f'{index} ' if index > 1 else ''
        current = journal_readback(sex, expected, previous, step, sample, prefix)
        if checks:
            require(checks[-1]['banks'][-1]['generation'] == current['banks'][0]['generation'],
                    'Contact bank changed between cycles')
        previous = sample(prefix + 'journal mesh after')
        checks.append(current)
    require(checks[-1]['banks'][-1]['generation'] == generation, 'Journal recovery did not persist')
    return checks[0] if len(checks) == 1 else dict(cycles=checks)


def journal_readback(sex, expected, baseline, read, sample, prefix):
    """Require one real hide/reveal and a new full bank on the same actor."""
    def step(key):
        return read(prefix + key)

    for phase in ('before', 'entered', 'during', 'pre-close', 'returned', 'after'):
        reply = step('journal ' + phase)
        menu = 'Journal Menu' if phase in ('entered', 'during', 'pre-close') else 'HUD Menu'
        require(reply['messageBoxOpen'] is False and reply['openMenus'] == [menu], 'Unexpected menu stack')
    for action in ('open', 'close'):
        reply = step('journal ' + action)
        require(reply['queued'] is True and reply['name'] == 'Journal Menu' and reply['action'] == action,
                'Wrong menu request')
    for check in ('absent', 'closed'):
        require(step('journal ' + check)['returned'] is False, 'Journal still present')
    shapes = baseline['geometry']['matches']
    frames, banks = [], []
    previous = baseline
    for phase in ('before', 'during', 'after'):
        mesh = sample(prefix + 'journal mesh ' + phase)
        require(mesh['actor'] == baseline['actor'] and mesh['lifecycleEpoch'] == baseline['lifecycleEpoch']
                and mesh['producerFrame'] > previous['producerFrame']
                and mesh['sample']['sequence'] > previous['sample']['sequence'], 'Stale journal geometry')
        require(inventory(mesh) == inventory(baseline) and mesh['geometry']['matches'] ==
                ([dict(row, appCulled=True) for row in shapes] if phase == 'during' else shapes),
                'Expected the same player shapes hidden only during the Journal')
        frames.append(mesh['producerFrame'])
        banks.append(contact_sample(sex, step('journal bank ' + phase)['returned']))
        previous = mesh
    before, during, after = banks
    require([(b['status'], b['ledger']) for b in banks] == [(4, expected), (7, 0), (4, expected)]
            and before['generation'] < during['generation'] <= after['generation'],
            'Journal did not suspend and renew the contact bank')
    return dict(frames=frames, banks=banks)


def verify_load_events(transition, game):
    events = [e for e in transition.get('events', []) if e['topic'] == 'lifecycle']
    require(transition.get('beforeGame') == game == transition.get('afterGame')
            and [e['data']['event'] for e in events] == ['preLoadGame', 'postLoadGame']
            and all(type(e['seq']) is int for e in events)
            and 0 < events[0]['seq'] < events[1]['seq'], 'Unverified load events or process change')


def verify_fixture_load(state, pin):
    """The first observation in the new process must still match the old human save."""
    transition = state['initialWorldTransition']
    intent = state['initialFixtureLoadIntent']
    verify_load_events(transition, state['game'])
    require(state['fixture'] == intent['fixture'] == pin and intent['game'] == state['game']
            and intent['requestAttempted'] and intent['acknowledged'] and state['gameplayBootstrap']['loadedFixture']
            and transition['mode'] == 'fixture' and transition['completed']
            and transition['worldGeneration'] == state['ownedWorldGeneration'] == 1,
            'Unverified initial fixture')


def verify_fixture(state, pin, sex, previous, reply, result):
    verify_fixture_load(state, pin)
    human = contact_sample(sex, reply)
    require(human['ledger'] == previous and human['status'] in ((10,) if previous else (0, 2))
            and 0 < human['generation'] <= result['contacts']['beast'][0]['generation']
            and result['rig']['leases'] == 1, 'Previous contact state changed or inactive')
    return human


def verify_reload(step, sex, count, result, world, state, *, fresh=False):
    """A successful new ledger alone cannot establish recovery of the saved player."""
    def returned(name):
        return step(name)['returned']

    saved, loaded = step('save_game')['save'], step('load_game')['lifecycle']
    transition = state['ownedLoadTransition']
    intent = transition['loadIntent']
    original = state['ownedSaves']['claw-nord']
    verify_load_events(transition, state['game'])
    require(saved['completed'] and saved['ownedByAttempt'] and transition['completed'] and intent['acknowledged']
            and transition['saveTag'] == intent['saveTag'] == 'claw-nord'
            and original['sourceGame'] == intent['game'] == state['game']
            and original['sourceWorldGeneration'] + 1 == transition['worldGeneration'] == world
            and original['stem'] == intent['stem'] == saved['stem'] and original['files'] == intent['files']
            and all(re.fullmatch('[a-f0-9]{64}', saved[k + 'Sha256'])
                    and saved[k + 'Sha256'] == original['files'][k]['sha256'] for k in ('ess', 'skse'))
            and loaded['worldReady'] and not loaded['pidChanged'] and loaded['generationChanged']
            and loaded['oldReferenceTagsInvalidated'] and loaded['worldGeneration'] == world
            and loaded['destinationCell']['editorId'] == saved['cell']['editorId'] == 'RealmLorkhan',
            'Unverified save pair or load boundary')
    require(returned('checkpoint input absent') == 0 and returned('checkpoint input returned') == returned('source') > 0,
            'Missing persisted morph input')
    if fresh:
        human = [contact_sample(sex, returned(n)) for n in ('fresh human bank', 'reloaded human bank')]
        require(all(row['ledger'] == 0 and row['status'] in (0, 2) for row in human)
                and human[0]['generation'] < human[1]['generation'] <= result['contacts']['beast'][0]['generation']
                and result['rig']['leases'] == 1, 'Unverified first activation from a human save')
        return dict(fresh=human[0], humanAfterLoad=human[1], world=world)
    require(returned('first morph') == returned('first applied') == result['morph']
            and result['rig']['leases'] == 2, 'Missing reactivation of the saved player')
    first = [returned(f'first bank {i}') for i in range(len(DIRECTIONS))]
    before = verify_contacts(sex, count, first + [returned('first bank restored')])
    dormant = verify_contacts(sex, count, first + [returned('reloaded human bank')])['human']
    if before['reserved']:
        require(dormant['status'] == 10
                and before['beast'][0]['generation'] < before['human']['generation']
                < dormant['generation'] <= result['contacts']['beast'][0]['generation'],
                'Saved reservations vanished or an old contact generation was reused')
    return dict(before=before, humanAfterLoad=dormant, world=world)


def player_records(state, records):
    records_by_name = {}
    for name, _, record in records:
        require(name not in records_by_name, 'Duplicate player observation')
        player_observation(state, record)
        records_by_name[name] = record
    return records_by_name


def tracked_pose(pose, observed):
    """Require actual tracking for all three devices, not just a published driver packet."""
    require(observed['originCode'] == pose['originCode'], 'Changed tracking origin')
    for key in ('left', 'right', 'hmd'):
        device = observed[key]
        require(device['connected'] and device['available'] and device['valid']
                and dist(device['matrix'], pose[key]['matrix']) < 1e-5, 'Unexpected pose for ' + key)
        if key != 'hmd':
            require(all(device['controller'][k] == v for k, v in pose[key]['controller'].items()),
                    'Unexpected controller input')


def check_stationary(positions):
    """Reject a moving actor when comparing the same floor between head turns."""
    positions = iter(positions)
    origin = next(positions)
    # Float32 world coordinates in this cell have steps of up to ~0.002 GU.
    require(len(origin) == 3 and all(len(point) == 3 and dist(origin, point) < .01 for point in positions),
            'Actor moved during the stationary view comparison')


def check_driver(step, move, ack, owner):
    """A held command can be renewed between the publish and status steps."""
    sent, receipt = step(move), step(ack)
    first, current = sent['publication'], receipt['publication']
    for item in (first, current):
        require(item['version'] == 2 and item['owner'] == owner
                and all(re.fullmatch('[0-9a-f]{32}', item[k]) for k in ('owner', 'command'))
                and 0 < item['sequence'] < 2**63
                and 0 < item['expiresTickMs'] - item['publishedTickMs'] <= 5000,
                'Invalid publication at ' + move)
    require(sent['published'] and sent['controlsNeutral'] and receipt['controlsNeutral']
            and receipt['acknowledgedByDriver'] and not receipt['expired']
            and receipt['protocolVersion'] == 2 and receipt['rolesUpdated'] == 7 and not receipt['errorRoles']
            and current['command'] == first['command'] == receipt['command']
            and current['sequence'] == receipt['sequence']
            and (current == first or current['sequence'] > first['sequence'])
            and first['publishedTickMs'] <= current['publishedTickMs'] <= receipt['acknowledgedTickMs']
            <= receipt['observedTickMs'] < current['expiresTickMs'], 'Unconfirmed pose at ' + move)


def check_reach(managed, manifest, state, step, commands, sex, actor, bank, touch):
    from probe_windows import player_holds
    records = ag.extension_records(managed, manifest, 'autotest.cbpc', touch.get('observerVersion', '1.0.0'), edition='vr',
                                   runtime_handle=actor['runtimeHandle'])
    samples = [(name, request, player_observation(state, record, provider='cbpc'))
               for name, request, record in records]
    holds = player_holds(samples, sex, touch)
    for i in range(len(holds) + 1):
        label = f'touch {i}' if i < len(holds) else 'release hands'
        pose = commands[label + ' move']['args']['frame']
        check_driver(step, label + ' move', label + ' ack', state['hardwareOwner'])
        tracked_pose(pose, step(label + ' first')['frame'])
        if i < len(holds):
            tracked_pose(pose, step(label + ' last')['frame'])
            sample = contact_sample(sex, step(label + ' bank')['returned'])
            require(sample['generation'] == bank['generation'] and sample['ledger'] == bank['ledger']
                    and sample['status'] in (4, 8), 'Player receivers changed during probe')
            holds[i]['status'] = sample['status']
    return dict(receiver=touch.get('receiver'), holds=holds), samples


def check_player_state(index, step):
    readings = []
    for name in index:
        if not name.startswith('guard ') or not name.endswith(' health'):
            continue
        prefix = name.removesuffix('health')
        world = step(prefix + 'world')
        require(world['playerLoaded'] is True and world['cell']['editorId'] == 'RealmLorkhan', 'Player left scene')
        health = step(name)['returned']
        require(type(health) in (int, float) and isfinite(health) and health >= .001, 'Invalid player health')
        require(step(prefix + 'IsDead')['returned'] is False and step(prefix + 'IsInCombat')['returned'] is False,
                'Dead player or combat during observation')
        readings.append(health)
    require(readings, 'Missing player checks')
    return dict(samples=len(readings), minHealth=min(readings))


def camera_readings(step, sample, sweep, camera_samples=True):
    from headset_pose import geometry_window
    poses = {'human': ['human meshes']}
    for key, _, _ in directions(sweep, camera_samples):
        poses[key] = [f'{key}-{i}' for i in CAMERA_SAMPLES]
    poses['restored'] = [f'return-{RETURN_SAMPLES - 1}']
    observations = {}
    previous, identity = 0, None
    for key, names in poses.items():
        frames, rejected, values = [], [], []
        for name in names:
            data = sample(name)
            current = data['actor'], data['lifecycleEpoch']
            frame = data['producerFrame']
            require(frame > previous and (identity is None or current == identity), 'Mixed camera samples')
            previous, identity = frame, current
            heading = step('heading ' + name)
            require(heading['called'] is True, 'Missing player heading')
            result = geometry_window(heading['returned'], step('camera before ' + name),
                                     data['geometry'], step('camera after ' + name))
            if result is None:
                rejected.append(frame)
            else:
                values.append(result)
                frames.append(frame)
        require(values, 'No stable camera bracket for ' + key)
        observations[key] = dict(frames=frames, rejected=rejected,
                                 medians={k: round(median(v[k] for v in values), 3) for k in values[0]})
    return observations


def journal_ini(run, index):
    """Autotest copies the original mtime along with each collected file."""
    path = run / 'evidence/output-000-vrik.ini'
    before = (run / f'step-{index-1:03}.json').stat().st_mtime_ns
    after = (run / f'step-{index+1:03}.json').stat().st_mtime_ns
    require(before < path.stat().st_mtime_ns < after, 'VRIK write outside the open Journal')
    return path.read_bytes()


def saved_calibration(data, human):
    """Compare the collected INI to the original human, before Autotest recovery."""
    names = {name.casefold(): name for name in human}
    fields = {}
    for line in data.decode('utf-8-sig').splitlines():
        key, _, value = line.partition('=')
        name = names.get(key.strip().casefold())
        if name:
            require(name not in fields, 'Duplicate VRIK value ' + name)
            fields[name] = float(value)
            require(fields[name] == human[name], 'Saved wolf value in ' + name)
    # Stock 0.8.8 does not include the runtime height lock in vrik.ini.
    require(set(human) - fields.keys() <= {'lockHeightToBody'}, 'Missing VRIK calibration')
    return fields


def verify_beast_view(steps, step):
    observed = {}
    phases = {'human-error', 'GetBeastWeight', 'input cleared'}
    for request in steps:
        name = request['name']
        if name in ('first active 0', 'first bank restored', 'reloaded status') or name.endswith(
                ('journal mesh during', 'journal mesh after')):
            phases.add(name)
        if not name.startswith('view '):
            continue
        phase, key = name[5:].rsplit(' ', 1)
        fields = observed.setdefault(phase, {})
        require(key not in fields, 'Duplicate VRIK measurement at ' + name)
        raw = step(name)
        want, = (check['equals'] for check in request['assert'] if check['path'] == 'returned')
        require(isinstance(raw, dict) and raw.get('called') is True
                and type(raw.get('returned')) in (int, float) and raw['returned'] == want,
                'Unexpected VRIK readback at ' + name)
        fields[key] = raw['returned']
    required = {'bodySize', 'headInFrontDistance', 'headAboveDistance', 'lockHeightToBody', 'playerHeight', 'vrScale'}
    require(phases == observed.keys()
            and all(fields.keys() == required for fields in observed.values()), 'Incomplete VRIK measurements')
    require(observed['human-error'] == observed['input cleared'], 'Human calibration did not return')
    return observed


def verify(managed, report, *, reload=False, fixture=None, touch=None, sweep=False, view=None, reach_probe=None,
           beast_view=False,
           guard_player=False, himbo_armor=False, journal=False, move_hands=False, vanilla=False,
           realm_spot=None, camera_samples=False, registration=False, morphbench=None, chest_ancestry=False,
           chest_coverage_only=False):
    require(not chest_coverage_only or camera_samples == 'chest', 'Coverage requires a chest sweep')
    require(reach_probe is None or touch is not None, 'Missing reach plan')
    sex = report['playerProfile']['sex']
    run = Path(ag.read(managed)['run'])
    state = ag.read(run / 'state.json')
    termination = ag.read(run / 'result.json')['gameTermination']
    require(state['id'] == run.name and state['done'] and state['restored'] and not state['restoreErrors']
            and termination['game'] == state['game'] and termination['kind'] == 'normal_close'
            and termination['identityVerified'] and termination['exitCode'] == 0
            and termination['forcedGameStop'] is False
            and ag.read(run / 'original-saves-final.json')['status'] == 'unchanged', 'Incomplete VR restoration')
    contact_count = report['installedProfile'].get('playerContactCount')
    expected = scenario(sex, contacts=contact_count is not None, reload=reload,
                        fixture=fixture, touch=touch, sweep=sweep, view=view, beast_view=beast_view, guard_player=guard_player,
                        himbo_armor=himbo_armor, journal=journal, move_hands=move_hands, vanilla=vanilla,
                        realm_spot=realm_spot, camera_samples=camera_samples, registration=registration,
                        chest_ancestry=chest_ancestry)
    require(ag.read(run / 'scenario.json') == expected, 'Unexpected player test')
    manifest, = [p for p in (run / 'test-extensions').glob('*.json') if ag.read(p)['id'] == ag.EXTENSION]
    records = player_records(state, ag.extension_records(
        managed, manifest, ag.EXTENSION, GEOMETRY_VERSION, edition='vr'))
    index = {s['name']: i for i, s in enumerate(expected['steps'])}

    def step(name):
        return ag.read(run / f'step-{index[name]:03}.json')

    def sample(name):
        return records[name]['result']

    holds = [f'{prefix}-{i}' for prefix, _, n in directions(sweep, camera_samples) for i in range(n)]
    result = compare(report, state, (records[name] for name in holds))
    if guard_player:
        result['playerChecks'] = check_player_state(index, step)
    if move_hands:
        for label in ('hands out', 'hands back'):
            move = 'gaze ' + label
            check_driver(step, move, 'ack ' + label, state['hardwareOwner'])
            command = expected['steps'][index[move]]['args']['frame']
            tracked_pose(command, step(label + ' observed')['frame'])
            if label == 'hands back':
                tracked_pose(command, step('tracked devices')['frame'])
        result['handMovementVerified'] = True
    if beast_view:
        result['beastView'] = verify_beast_view(expected['steps'], step)
    elif view:
        for phase in ('before', 'active', 'after'):
            values = [step(phase + ' ' + key)['returned'] for key in ('headInFrontDistance', 'headAboveDistance')]
            require(values == list(view), 'VRIK settings changed at ' + phase)
        result['view'] = list(view)
    if sweep:
        check_stationary(sample(name)['geometry']['rootWorld']['translation'] for name in holds)
        for label, pitch, count in directions(True, camera_samples)[1:]:
            key = label if label in LOOKS else pitch
            move = f'gaze {key}'
            check_driver(step, move, f'ack {key}', state['hardwareOwner'])
            pose = expected['steps'][index[move]]['args']['frame']
            for i in range(8, count):
                tracked_pose(pose, step(f'{label}-devices-{i}')['frame'])
        result['sweep'] = [label for label, _, _ in directions(True, camera_samples) if label in LOOKS]
    if camera_samples:
        result['camera'] = camera_readings(step, sample, sweep, camera_samples)
        if camera_samples == 'chest':
            from camera_skin import replay
            result['chestCoverage' if chest_coverage_only else 'chest'] = replay(
                morphbench, report, step, sample, result['camera'], coverage_only=chest_coverage_only)
            if chest_ancestry:
                from camera_skin import ancestry
                labels = ['human meshes', *holds, *(f'return-{i}' for i in range(RETURN_SAMPLES))]
                result['chestAncestry'] = ancestry((name, sample(name)) for name in labels)
    require(result['sizesComplete'], 'Unobserved player mesh sizes')
    if himbo_armor:
        result['humanTopology'] = armor_topology(sample, report['installedProfile']['vfs_pins'])
    result['return'] = restoration(sample('human meshes'),
        (sample(f'return-{i}') for i in range(RETURN_SAMPLES)), sex, armor=himbo_armor, vanilla=vanilla)
    verify_timer([step(f'return timer-{i}')['returned'] for i in range(RETURN_SAMPLES)])
    result['rig'] = verify_rig_log((run / 'evidence/CLAWDistribution.log').read_text(encoding='utf8').splitlines())
    if contact_count is not None:
        if registration:
            result['initialContacts'] = initial_contacts(sex, contact_count, step)
        names = [name for name, _, _ in DIRECTIONS] + ['restored']
        result['contacts'] = verify_contacts(sex, contact_count,
            [step('contacts ' + name)['returned'] for name in names])
        if journal:
            result['journal'] = verify_journal(sex, contact_count, step, sample,
                                               result['contacts']['beast'][0]['generation'], journal)
            if journal == 'save-vrik':
                reply = step('journal save VRIK')
                require(reply['called'] is True and reply['returned'] is None
                        and reply['returnedType'] == 'none', 'VRIK save call failed')
                ini = journal_ini(run, index['journal save VRIK'])
                result['savedView'] = saved_calibration(ini, result['beastView']['human-error'])
    if touch is not None:
        cbpc, = [p for p in (run / 'test-extensions').glob('*.json') if ag.read(p)['id'] == 'autotest.cbpc']
        bank = result['contacts']['beast'][-1]
        result['touch'], samples = check_reach(managed, cbpc, state, step, {s['name']: s for s in expected['steps']},
                                               sex, sample('mesh body')['actor'], bank, touch)
        if reach_probe is not None:
            result['touch']['diagnostic'] = reach_probe(samples, sex, bank, touch)
    result['meshes'] = {}
    for name, ids in PROBES.items():
        ref = report['playerProfile']['probes'][name]
        geometry = sample('mesh ' + name)['geometry']
        path = ag.verify_mesh(geometry, ref, allow_sparse=True)
        require(ref['indices'] == ids and geometry['matches'][0]['appCulled'] is False
                and all(any(row['path'] == path and row['name'].casefold() == name
                            for row in sample(label)['geometry']['matches']) for label in holds), 'Changed shape')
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
    if fixture is not None:
        marker = 0.0 if reload == 'preinstall' else INPUTS[sex][2]
        require(step('checkpoint input returned')['returned'] == marker, 'Wrong saved morph input')
        if contact_count is None:
            verify_fixture_load(state, fixture)
            require(reload == 'preinstall' and result['rig']['leases'] == 1, 'Unexpected body-only load')
        else:
            previous = 0 if reload in ('before', 'preinstall') else contact_count
            result['fixtureHuman'] = verify_fixture(state, fixture, sex, previous, step('reloaded human bank')['returned'], result)
    elif reload:
        world = state['ownedWorldGeneration']
        result['checkpoint'] = verify_reload(step, sex, contact_count, result, world, state, fresh=reload == 'before')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('managed', type=Path)
    parser.add_argument('reference', type=Path)
    parser.add_argument('--morphbench-root', type=Path, help='Installed MorphBench root for --camera-chest')
    parser.add_argument('--chest-coverage-only', action='store_true',
                        help='Report supported skin vertices and triangles without qualifying camera distances')
    reload_option(parser)
    args = parser.parse_args()
    print(json.dumps(verify(args.managed, ag.read(args.reference), reload=args.reload,
                            fixture=args.fixture, touch=args.touch_plan, sweep=args.sweep,
                            view=args.expect_view, beast_view=args.beast_view, guard_player=args.guard_player, himbo_armor=args.himbo_armor,
                            journal=args.journal, move_hands=args.move_hands, vanilla=args.vanilla,
                            realm_spot=args.realm_spot, camera_samples=args.camera_samples, registration=args.registration,
                            morphbench=args.morphbench_root, chest_ancestry=args.chest_ancestry,
                            chest_coverage_only=args.chest_coverage_only),
                     indent=2, allow_nan=False))
