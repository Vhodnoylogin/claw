"""Build the VR hand control from a resolved CreatureMotion plan. No live I/O."""
from copy import deepcopy
from math import isfinite


# Virtual Vive metres in the private RealmLorkhan scene. Taken from the
# median receiver positions in the calibration run, before measuring hits.
TARGETS = {
    12: ('Chest', 'left', (-2.142530296002993, 1.5229454268028, -1.0957871566009223)),
    8: ('Spine1', 'right', (-2.3386261695595287, 1.163113318906841, -0.9613558451461363)),
    112: ('TailBone03', 'right', (-2.19313825605546, 0.506685690699707, -0.4878328391987574)),
}


def controls():
    expected = {}
    for slot, (node, _, _) in TARGETS.items():
        expected[f'{slot} far events'] = None
        expected[f'{slot} held events'] = ('CBPCPlayerCollisionWithMaleEvent', f'CLAWContact{node}Receiver')
    expected['final listener'] = None
    return expected


def check_receivers(geometry, slots, nodes):
    """Require every used leaf and its real parent, allowing unused sex-specific nodes."""
    from profiles import HEAD, NOSE

    parents = {leaf: bone for bone, leaf in nodes.items()}
    parents[NOSE] = HEAD
    used = {NOSE if i == 20 else nodes[row[0]] for i, row in enumerate(slots) if row}
    seen = set()
    for row in geometry['nodes']:
        name = row['name']
        if (not row.get('world') or name in seen or name not in parents
                or row['parent']['name'] != parents[name]):
            raise ValueError('Missing, duplicate or misplaced receiver ' + name)
        seen.add(name)
    if not used or not used <= seen:
        raise ValueError('Missing active receivers')
    return dict(verifiedNodes=len(seen), activeReceiverNames=len(used))


def frame(hand=None, xyz=None):
    def pose(x, y, z):
        return dict(controller=dict(axes=[[0, 0]] * 5, touched=0, pressed=0),
                    matrix=[1, 0, 0, x, 0, 1, 0, y, 0, 0, 1, z])

    data = dict(hmd=pose(0, 1.65, 0), left=pose(-.57, 1.38, .2), right=pose(.57, 1.38, .2),
                originCode=1, seq=1, tMs=0)
    if hand:
        data[hand] = pose(*xyz)
    return data


def listener(name, actor, version='1.0.0'):
    if version not in ('1.0.0', '1.1.1'):
        raise ValueError('Unsupported CBPC observer')
    args = dict(extension='autotest.cbpc', version=version, operation='sample', request=dict(targetFormId=actor))
    checks = {'result.actor.form': actor, 'result.cbpc.sinkReady': True}
    if actor == 20:
        # The player's own forearms can fill the window. Verify every sequence
        # and the complete overlap in callback_batches after the run.
        checks.update({'result.cbpc.moduleLoaded': True, 'result.cbpc.contentionDropsSinceLoad': 0,
                       'result.cbpc.unattributed': 0})
    else:
        checks['result.cbpc.dropped'] = 0
    return dict(name=name, tool='test-extension', args=args, timeout=15,
                **{'assert': [dict(path=k, equals=v) for k, v in checks.items()]})


def wand_positions(plan):
    """Either collect a calibration or repeat a predeclared far / near test twice."""
    if (not isinstance(plan, dict) or set(plan) - {'positions', 'receiver', 'sampleAfterMove', 'observerVersion'}
            or plan.get('observerVersion', '1.0.0') not in ('1.0.0', '1.1.1')
            or type(plan.get('sampleAfterMove', False)) is not bool):
        raise ValueError('Invalid wand plan or CBPC observer version')
    poses = plan.get('positions')
    if (not isinstance(poses, list) or not poses
            or not all(isinstance(p, list) and len(p) == 3
                       and all(type(v) in (float, int) and isfinite(v) for v in p) for p in poses)):
        raise ValueError('Expected finite right wand coordinates in metres')
    if 'receiver' in plan:
        if (len(poses) != 5 or poses[0] == poses[1] or poses[2:] != [poses[0], poses[1], poses[0]]
                or plan['receiver'] not in ('CLAWContactChestReceiver', 'CLAWContactSpine1Receiver',
                                            'CLAWContactSpineReceiver', 'CLAWContactPelvisReceiver')):
            raise ValueError('Expected two identical torso probes bracketed by distant controls')
    return poses


def scenario(creatures, master, neutral, *, observe_holds=False):
    """Use only the isolated NPC, never move the ordinary wolf or a real follower."""
    scene = deepcopy(creatures)
    rows = {row['name']: row for row in scene['steps']}
    resolve, verify = rows['Resolve werewolf'], rows['Verify both witnesses']
    ref = verify['args']['refs'][1]
    actor = int(ref, 16)
    resolved = {a['path']: a['equals'] for a in resolve['assert']}
    if (scene['cell'] != 'RealmLorkhan' or scene['startMode'] != 'new-game'
            or len(rows) != len(scene['steps']) or not scene['requireSaveCustody']
            or actor & 0xFFFFFF != 0x901 or not 0 < actor >> 24 < 254
            or resolve['args']['args'] != [0x901, 'test_CLAW_CreatureMotion.esp']
            or resolved.get('returned.formId') != ref
            or rows['werewolf idle 0']['args']['request']['targetFormId'] != actor):
        raise ValueError('Expected the owned VR werewolf fixture')

    def read(name, *delay):
        action = dict(action='call', script='CLAWContactReadback', args=[dict(form=ref), *delay],
                      function='ReadNpc' if delay else 'PositionWitness', timeoutMs=12000)
        return dict(name=name, tool='papyrus', args=action, timeout=18, **{'assert': [dict(path='called', equals=True)]})

    def listen(name):
        return listener(name, actor)

    def move(label, pose):
        args = dict(action='publish', frame=pose, holdSeconds=20)
        yield dict(name=label+' pose', tool='driver', args=args, timeout=12,
                   **{'assert': [dict(path='published', equals=True)]})
        yield dict(rows['driver ready'], name=label+' ack')

    def hold(label, pose, reading, events):
        yield from move(label, pose)
        yield reading
        if observe_holds:
            # Sample the actual devices after the dwell, before reading the receiver.
            yield dict(deepcopy(rows['tracked devices']), name=label+' observed')
        yield listen(events)

    verify['name'] = 'Check owned witness'
    verify['args']['refs'] = [ref]
    verify['assert'] = [dict(v, path=v['path'].replace('refs.1.', 'refs.0.'))
                        for v in verify['assert'] if v['path'].startswith('refs.1.')]
    mesh = rows['werewolf idle 0']
    mesh.update(name='check model and receivers', observe=True)
    mesh.pop('assert')
    nodes = [line.split('=')[0] for line in master.splitlines() if '=CLAW_' in line]
    if len(nodes) != len(set(nodes)) or not all(v[1] in nodes for v in controls().values() if v):
        raise ValueError('Missing or duplicate target receivers')
    mesh['args']['request']['selection'].update(nodes=nodes, includeHavok=False)
    steps = [rows[k] for k in ('owned-world-readable', 'driver ready', 'tracked devices', 'Check world observer')]
    steps += [resolve, read('Place only owned werewolf'), read('Settle CBPC', 5.8), verify, listen('initial listener'), mesh]
    for slot, (_, hand, xyz) in TARGETS.items():
        for phase, pose, dwell in [('far', frame(), 1.6), ('held', frame(hand, xyz), 2.0)]:
            label = f'{slot} {phase}'
            steps.extend(hold(label, pose, read(label+' ledger', dwell), label+' events'))
    steps.extend(hold('end far', frame(), read('Clear final contact', 1.5), 'final listener'))
    steps.extend(move('restore', neutral))
    return dict(scene, name='CLAW | stock CBPC VR | isolated controllers', steps=steps)
